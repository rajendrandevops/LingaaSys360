"""Real loopback Vite/Uvicorn workflows with synthetic in-memory SQLite only.

Start Vite separately with its /api/v1 proxy set to 127.0.0.1:8017. No dotenv,
operational database, Agent, installer or remote service is used. This test is
not PostgreSQL, deployed HTTPS/cookie or native collector qualification.
"""

import argparse
import json
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "apps/api"), str(ROOT / "apps/api/tests")]

import conftest as fixtures
import uvicorn
from app.core.config import get_settings
from playwright.sync_api import expect, sync_playwright

ROUTES = [
    "dashboard",
    "devices",
    "devices?status=unassigned",
    "departments",
    "employees",
    "activity",
    "screenshots",
    "apps-urls",
    "usb-events",
    "attendance",
    "productivity",
    "live-view",
    "alerts",
    "policies",
    "reports",
    "agent-management",
    "audit-logs",
    "user-management",
    "roles-permissions",
    "settings",
    "account",
]


def run(args):
    origin = "http://127.0.0.1:5197"
    out = args.output.resolve()
    if out == ROOT or ROOT in out.parents:
        raise ValueError("Use a new external evidence directory")
    out.mkdir(parents=True, exist_ok=False)
    fixture = fixtures.api.__wrapped__()
    api = next(fixture)
    client, _sessions, authorization = fixtures.authenticated.__wrapped__(api)
    get_settings().allowed_origins = [origin]
    department = client.post(
        "/api/v1/departments",
        headers=authorization,
        json={
            "name": "Synthetic Quality Team",
            "code": "QUALITY",
            "status": "active",
        },
    )
    assert department.status_code == 201, department.status_code
    dep_id = department.json()["data"]["id"]
    employee = client.post(
        "/api/v1/employees",
        headers=authorization,
        json={
            "employee_code": "QUALITY-01",
            "display_name": "Synthetic Quality Employee",
            "department_id": dep_id,
            "category": "Employee",
        },
    )
    assert employee.status_code == 201, employee.status_code
    employee_id = employee.json()["data"]["id"]
    from app.models.entities import Alert, Device, utcnow

    with _sessions() as seed:
        device = Device(
            device_uid="quality-synthetic-device",
            hostname="QUALITY-PC",
            ip_address="192.0.2.10",
            last_seen_at=utcnow(),
        )
        seed.add(device)
        alert = Alert(
            severity="warning",
            rule_name="Synthetic quality review",
            event_summary="Disclosed synthetic stored observation",
            occurred_at=utcnow(),
        )
        seed.add(alert)
        seed.commit()
        device_id = str(device.id)
        alert_id = str(alert.id)
    server = uvicorn.Server(
        uvicorn.Config(
            client.app,
            host="127.0.0.1",
            port=8017,
            log_level="warning",
            access_log=False,
        )
    )
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    deadline = time.monotonic() + 15
    while not server.started and worker.is_alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started, "Synthetic localhost API did not start"
    checks, errors, requests = [], [], []

    def check(name, passed):
        checks.append({"check": name, "passed": bool(passed)})

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 1000})

            def local_only(route):
                url = urlsplit(route.request.url)
                if url.hostname != "127.0.0.1" or url.port != 5197:
                    errors.append("non-loopback browser request refused")
                    route.abort()
                else:
                    route.continue_()

            context.route("**/*", local_only)
            # Real password + one-use MFA recovery on synthetic fixture only.
            login = context.request.post(
                origin + "/api/v1/auth/login",
                data={
                    "username": "admin",
                    "password": "CorrectHorse!2345",
                },
                headers={"Origin": origin, "X-LingaaSys-Request": "browser"},
            )
            assert login.status == 200
            pending = login.json()["data"]["pending_token"]
            verified = context.request.post(
                origin + "/api/v1/auth/challenge/verify",
                data={
                    "pending_token": pending,
                    "code": client.fixture_recovery_codes.pop(),
                },
                headers={"Origin": origin, "X-LingaaSys-Request": "browser"},
            )
            assert verified.status == 200
            check("real HTTP password and one-use MFA authentication", True)
            check(
                "HttpOnly SameSite Strict session cookie",
                any(
                    c["name"] == "lingaasys_session"
                    and c["httpOnly"]
                    and c["sameSite"] == "Strict"
                    for c in context.cookies()
                ),
            )
            page = context.new_page()
            page.set_default_timeout(15000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "response",
                lambda r: (
                    requests.append(
                        {
                            "path": urlsplit(r.url).path,
                            "status": r.status,
                        }
                    )
                    if "/api/v1/" in r.url
                    else None
                ),
            )
            for theme in () if args.focused else ("light", "dark"):
                page.goto(origin)
                page.evaluate(
                    "theme => localStorage.setItem('lingaasys-theme',theme)", theme
                )
                page.reload()
                expect(page.locator("html")).to_have_attribute("data-theme", theme)
                for width in (390, 768, 1440):
                    page.set_viewport_size({"width": width, "height": 1000})
                    for destination in ROUTES:
                        page.goto(origin + "/#/" + destination)
                        expect(page.locator("#main-content h1")).to_be_visible(
                            timeout=15000
                        )
                        page.wait_for_timeout(220)
                        tag = destination.replace("?", "_") + f"-{theme}-{width}"
                        check(
                            tag + " document width",
                            page.evaluate(
                                "document.documentElement.scrollWidth <= innerWidth + 1"
                            ),
                        )
                        check(
                            tag + " single main heading",
                            page.locator("#main-content h1").count() == 1,
                        )
                        check(
                            tag + " no nested interactive controls",
                            page.locator(
                                "button a, button button, a button, a a"
                            ).count()
                            == 0,
                        )
                        if destination.startswith("devices"):
                            expect(
                                page.locator('[data-label="Last heartbeat"]')
                            ).to_contain_text("IST")
                            check(tag + " heartbeat has a qualified timestamp", True)
                        if width == 390 or destination in (
                            "departments",
                            "employees",
                            "devices",
                        ):
                            page.screenshot(
                                path=str(out / (tag + ".png")), full_page=True
                            )
            # Force a directory read failure after a confirmed successful page.
            page.set_viewport_size({"width": 390, "height": 1000})
            page.goto(origin + "/#/employees")
            expect(
                page.get_by_role("link", name="Synthetic Quality Employee", exact=True)
            ).to_be_visible()
            page.route(
                "**/api/v1/employees/directory**",
                lambda r: r.fulfill(
                    status=503,
                    json={
                        "error": {
                            "code": "synthetic_unavailable",
                            "message": "Synthetic directory unavailable",
                        }
                    },
                ),
            )
            page.get_by_role("searchbox", name="Search", exact=True).fill("will-fail")
            expect(
                page.get_by_role("button", name="Retry employees", exact=True)
            ).to_be_visible()
            page.screenshot(
                path=str(out / "employee-error-before-retry.png"), full_page=True
            )
            check(
                "failed employee read hides stale pagination",
                page.get_by_role("navigation", name="Employee pages").count() == 0,
            )
            check(
                "failed employee read hides stale summary",
                page.locator(".ops-metrics strong").all_inner_texts()
                == ["Unavailable", "Unavailable"],
            )
            page.unroute("**/api/v1/employees/directory**")
            page.get_by_role("button", name="Retry employees", exact=True).focus()
            page.keyboard.press("Enter")
            expect(
                page.get_by_role("button", name="Retry employees", exact=True)
            ).not_to_be_visible()
            check(
                "employee retry keeps keyboard focus",
                page.locator("#main-content h1").evaluate(
                    "e=>e===document.activeElement"
                ),
            )
            page.get_by_role("searchbox", name="Search", exact=True).fill("")
            expect(
                page.get_by_role("link", name="Synthetic Quality Employee", exact=True)
            ).to_be_visible()
            page.reload()
            expect(
                page.get_by_role("link", name="Synthetic Quality Employee", exact=True)
            ).to_be_visible()
            check("employee persisted through reload and real HTTP read", True)
            page.goto(origin + "/#/departments")
            expect(
                page.get_by_role("link", name="Synthetic Quality Team", exact=True)
            ).to_be_visible()
            page.route(
                "**/api/v1/departments/directory**",
                lambda r: r.fulfill(
                    status=503,
                    json={
                        "error": {
                            "code": "synthetic_unavailable",
                            "message": "Synthetic directory unavailable",
                        }
                    },
                ),
            )
            page.get_by_role("searchbox", name="Search departments", exact=True).fill(
                "will-fail"
            )
            retry = page.get_by_role("button", name="Retry departments", exact=True)
            expect(retry).to_be_visible()
            page.screenshot(
                path=str(out / "department-error-before-retry.png"), full_page=True
            )
            page.unroute("**/api/v1/departments/directory**")
            retry.focus()
            page.keyboard.press("Enter")
            expect(retry).not_to_be_visible()
            check(
                "department retry keeps keyboard focus",
                page.locator("#main-content h1").evaluate(
                    "e=>e===document.activeElement"
                ),
            )
            # UI mutations must survive reload and an independent real HTTP read.
            page.goto(origin + "/#/departments")
            page.get_by_role("searchbox", name="Search departments", exact=True).fill(
                ""
            )
            expect(
                page.get_by_role("link", name="Synthetic Quality Team", exact=True)
            ).to_be_visible()
            page.get_by_role("button", name="Add Department", exact=False).first.click()
            dialog = page.get_by_role("dialog", name="Add department", exact=True)
            dialog.get_by_label("Department name").fill("UI Quality Department")
            dialog.get_by_label("Department code (optional)").fill("UIQUALITY")
            dialog.get_by_role("button", name="Add Department", exact=True).click()
            expect(dialog).not_to_be_visible()
            row = page.get_by_role("row").filter(
                has=page.get_by_role("link", name="UI Quality Department", exact=True)
            )
            row.get_by_role("button", name="Edit", exact=True).click()
            edit = page.get_by_role("dialog", name="Edit department", exact=True)
            edit.get_by_label("Description (optional)").fill(
                "HTTP persisted quality edit"
            )
            edit.get_by_role("button", name="Save Changes", exact=True).click()
            expect(edit).not_to_be_visible()
            page.reload()
            expect(
                page.get_by_role("link", name="UI Quality Department", exact=True)
            ).to_be_visible()
            data = context.request.get(origin + "/api/v1/departments").json()["data"]
            check(
                "UI department create/edit persisted by real API",
                any(
                    d["name"] == "UI Quality Department"
                    and d["description"] == "HTTP persisted quality edit"
                    for d in data
                ),
            )
            created_department = next(
                d for d in data if d["name"] == "UI Quality Department"
            )
            row.get_by_role("button", name="Delete", exact=True).click()
            deletion = page.get_by_role(
                "dialog", name="Confirm department deletion", exact=True
            )
            deletion.get_by_role("button", name="Delete Department", exact=True).click()
            expect(deletion).not_to_be_visible()
            page.reload()
            expect(
                page.get_by_role("link", name="UI Quality Department", exact=True)
            ).to_have_count(0)
            deleted = context.request.get(
                origin + "/api/v1/departments/" + created_department["id"]
            )
            check(
                "UI department delete persisted after reload and independent API read",
                deleted.status == 404,
            )
            page.goto(origin + "/#/employees")
            page.get_by_role("button", name="Add Employee", exact=True).click()
            create = page.get_by_role("dialog", name="Create Employee", exact=True)
            create.get_by_label("Employee ID", exact=True).fill("UI-QUALITY")
            create.get_by_label("Display Name", exact=True).fill("UI Quality Employee")
            create.get_by_label("Category", exact=False).select_option("Employee")
            create.get_by_label("Department", exact=False).select_option(dep_id)
            page.screenshot(
                path=str(out / "employee-create-dialog.png"), full_page=True
            )
            create.get_by_role("button", name="Create Employee", exact=True).click()
            expect(create).not_to_be_visible()
            page.get_by_role("button", name="Edit Employee", exact=True).click()
            edit = page.get_by_role("dialog", name="Edit Employee", exact=True)
            edit.get_by_label("Employee name (optional)", exact=True).fill(
                "UI Quality Employee Edited"
            )
            edit.get_by_label("Status", exact=False).select_option("inactive")
            edit.get_by_role("button", name="Update Employee", exact=True).click()
            expect(edit).not_to_be_visible()
            page.reload()
            expect(page.locator("#main-content h1")).to_have_text(
                "UI Quality Employee Edited"
            )
            saved = context.request.get(
                origin + "/api/v1/employees/directory?q=UI-QUALITY"
            ).json()["data"]["items"]
            check(
                "UI employee create/edit/deactivate persisted by real API",
                len(saved) == 1
                and saved[0]["status"] == "inactive"
                and saved[0]["display_name"] == "UI Quality Employee Edited",
            )
            page.screenshot(
                path=str(out / "employee-persisted-edit.png"), full_page=True
            )
            page.goto(origin + "/#/devices")
            page.get_by_role("button", name="Assign", exact=True).click()
            assign = page.get_by_role(
                "dialog", name="Assign Managed Device", exact=True
            )
            assign.get_by_label("Department *", exact=True).select_option(dep_id)
            assign.get_by_label("Employee *", exact=True).select_option(employee_id)
            assign.get_by_role("checkbox").check()
            assign.get_by_role("button", name="Assign Device", exact=True).click()
            expect(assign).not_to_be_visible()
            page.reload()
            expect(
                page.get_by_role("button", name="Unassign", exact=True)
            ).to_be_visible()
            assigned = context.request.get(
                origin + "/api/v1/devices/" + device_id
            ).json()["data"]
            check(
                "UI device assignment persisted by real API",
                assigned["employee_id"] == employee_id
                and assigned["department_id"] == dep_id,
            )
            page.get_by_role("button", name="Unassign", exact=True).click()
            remove = page.get_by_role(
                "dialog", name="Confirm device unassignment", exact=True
            )
            remove.get_by_role("button", name="Unassign Device", exact=True).click()
            expect(remove).not_to_be_visible()
            unassigned = context.request.get(
                origin + "/api/v1/devices/" + device_id
            ).json()["data"]
            check(
                "UI device unassignment persisted by real API",
                unassigned["employee_id"] is None,
            )
            page.goto(origin + "/#/alerts")
            page.get_by_role("button", name="Acknowledge", exact=True).click()
            expect(
                page.get_by_role("button", name="Acknowledge", exact=True)
            ).not_to_be_visible()
            page.reload()
            alerts = context.request.get(origin + "/api/v1/governance/alerts").json()[
                "data"
            ]["items"]
            check(
                "UI alert acknowledgement persisted by real API",
                any(
                    a["id"] == alert_id and a["status"] == "acknowledged"
                    for a in alerts
                ),
            )
            page.goto(origin + "/#/reports")
            page.get_by_role(
                "combobox", name="Report dataset", exact=True
            ).select_option("inventory")
            with page.expect_download() as download:
                page.get_by_role(
                    "button", name="Export filtered CSV", exact=True
                ).click()
            csv = download.value
            csv.save_as(out / "synthetic-report.csv")
            check(
                "real authorized CSV download",
                "QUALITY-PC"
                in (out / "synthetic-report.csv").read_text(encoding="utf-8-sig")
                and csv.suggested_filename.endswith(".csv"),
            )
            page.goto(origin + "/#/settings?section=organization")
            page.get_by_label("Organization Name", exact=True).fill(
                "Synthetic Quality Organization"
            )
            page.get_by_role("button", name="Save Settings", exact=True).click()
            expect(
                page.locator("#main-content").get_by_text(
                    "Organization settings saved to the server.", exact=True
                )
            ).to_be_visible()
            page.reload()
            expect(page.get_by_label("Organization Name", exact=True)).to_have_value(
                "Synthetic Quality Organization"
            )
            check("UI organization settings persisted through reload", True)
            page.set_viewport_size({"width": 1440, "height": 1000})
            page.get_by_role("button", name="Account menu", exact=True).click()
            page.get_by_role("button", name="Sign Out", exact=True).click()
            expect(
                page.get_by_role("button", name="Sign in securely", exact=True)
            ).to_be_visible()
            check(
                "UI logout invalidated real server session",
                context.request.get(origin + "/api/v1/auth/me").status == 401,
            )
            check("no browser page errors", not errors)
            browser.close()
    finally:
        server.should_exit = True
        worker.join(timeout=10)
        next(fixture, None)
        (out / "results.json").write_text(
            json.dumps(
                {
                    "checks": checks,
                    "errors": errors,
                    "requests": requests,
                    "passed": sum(c["passed"] for c in checks),
                    "failed": sum(not c["passed"] for c in checks),
                    "database": "synthetic memory SQLite",
                    "transport": "real loopback Vite proxy / Uvicorn HTTP",
                    "tls_postgresql_native_agent_qualified": False,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    assert all(c["passed"] for c in checks), "See failed checks in results.json"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--focused", action="store_true")
    run(parser.parse_args())

"""Chrome -> actual FastAPI -> disposable SQLite; no live API/database access.

Uses the existing backend's normal bootstrap/password/MFA fixture workflow.
Only frontend test/report artifacts are written, under apps/web/dist.
"""

import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
OUTPUT = ROOT / "apps/web/dist/premium-integration"
for variable in tuple(os.environ):
    if variable.startswith(("LINGAASYS_", "PG")) or variable == "DATABASE_URL":
        del os.environ[variable]
sys.path[:0] = [str(ROOT / "apps/api"), str(ROOT / "apps/api/tests")]

from sqlalchemy import event
from sqlalchemy.engine import Engine


@event.listens_for(Engine, "do_connect")
def deny_external_connections(dialect, record, args, kwargs):
    if dialect.name != "sqlite" or args != [":memory:"]:
        raise RuntimeError("Only the disposable in-memory database is permitted")


import conftest as backend_fixtures
from playwright.sync_api import expect, sync_playwright
from test_agent_protocol import (
    agent_headers,
    consume_enrollment,
    create_enrollment_token,
    heartbeat_payload,
)

BASE = "http://127.0.0.1:5173"


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    fixture = backend_fixtures.api.__wrapped__()
    isolated_api = next(fixture)
    try:
        client, _sessions, authorization = backend_fixtures.authenticated.__wrapped__(
            isolated_api
        )
        enrolled = consume_enrollment(
            client, create_enrollment_token(client, authorization)
        )
        assert (
            client.post(
                "/api/v1/agent/heartbeat",
                headers=agent_headers(enrolled["agent_credential"]),
                json=heartbeat_payload(),
            ).status_code
            == 200
        )
        from app.core.config import get_settings

        assert not get_settings().monitoring_foundation_enabled
        assert not get_settings().windows_local_absolute_sessions
        source = (ROOT / "apps/web/src/navigation.ts").read_text(encoding="utf-8")
        routes = re.findall(
            r"^  '?([a-z-]+)'?: \{\s+label: '([^']+)'", source, re.MULTILINE
        )
        assert len(routes) == 20
        requests, errors, checks = [], [], []
        with ThreadPoolExecutor(max_workers=1) as executor, sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(
                viewport={"width": 1366, "height": 900},
                device_scale_factor=1,
                service_workers="block",
                reduced_motion="reduce",
            )

            def handle(route):
                request = route.request
                url = urlparse(request.url)
                if not url.path.startswith("/api/v1/"):
                    if request.url.startswith(BASE + "/"):
                        route.continue_()
                    else:
                        errors.append("External request blocked")
                        route.abort()
                    return
                headers = {**authorization}
                for name in ("content-type", "x-monitoring-access"):
                    if name in request.headers:
                        headers[name] = request.headers[name]
                response = executor.submit(
                    client.request,
                    request.method,
                    url.path + ("?" + url.query if url.query else ""),
                    headers=headers,
                    content=request.post_data_buffer,
                ).result(timeout=20)
                requests.append(
                    {
                        "method": request.method,
                        "path": url.path,
                        "query": url.query,
                        "status": response.status_code,
                    }
                )
                route.fulfill(
                    status=response.status_code,
                    content_type=response.headers.get(
                        "content-type", "application/json"
                    ),
                    body=response.content,
                )

            context.route("**/*", handle)
            page = context.new_page()
            page.on("pageerror", lambda _: errors.append("Browser runtime exception"))
            page.set_default_timeout(12000)

            def api_data(path):
                response = executor.submit(
                    client.get, path, headers=authorization
                ).result(timeout=20)
                assert response.status_code == 200
                return response.json()["data"]

            page.goto(BASE + "/#/departments")
            page.get_by_role("button", name="Add Department", exact=True).click()
            department_form = page.get_by_role("dialog", name="Add department")
            department_form.get_by_label("Department name", exact=False).fill(
                "Isolated Design QA"
            )
            department_form.get_by_role("button", name="Add Department").click()
            expect(department_form).not_to_be_visible()
            department = api_data("/api/v1/departments")[0]
            page.get_by_role("button", name="Edit", exact=True).click()
            department_form = page.get_by_role("dialog", name="Edit department")
            department_form.get_by_label("Description (optional)").fill(
                "Disposable browser integration fixture"
            )
            department_form.get_by_role("button", name="Save Changes").click()
            expect(department_form).not_to_be_visible()
            assert api_data("/api/v1/departments")[0]["description"] == (
                "Disposable browser integration fixture"
            )
            page.goto(BASE + "/#/employees")
            page.get_by_role("button", name="Add Employee", exact=True).click()
            employee_form = page.get_by_role("dialog", name="Create Employee")
            employee_form.get_by_label("Employee ID", exact=True).fill("QA-001")
            employee_form.get_by_label("Display Name", exact=True).fill("Design QA")
            employee_form.get_by_label("Department", exact=False).select_option(
                department["id"]
            )
            employee_form.get_by_role("button", name="Create Employee").click()
            expect(employee_form).not_to_be_visible()
            employee = api_data("/api/v1/employees")[0]
            page.goto(BASE + "/#/employees/" + employee["id"])
            page.get_by_role("button", name="Edit Employee", exact=True).click()
            employee_form = page.get_by_role("dialog", name="Edit Employee")
            employee_form.get_by_label("Employee name (optional)", exact=True).fill(
                "Design QA Updated"
            )
            employee_form.get_by_role(
                "button", name="Update Employee", exact=True
            ).click()
            expect(employee_form).not_to_be_visible()
            assert (
                api_data("/api/v1/employees")[0]["display_name"] == "Design QA Updated"
            )
            assert (
                len(
                    [
                        request
                        for request in requests
                        if request["path"] == "/api/v1/employees/id/" + employee["id"]
                        and request["method"] == "PATCH"
                    ]
                )
                == 1
            )
            checks.append(
                "Browser Department and Employee create/edit persist through actual APIs; one Employee PATCH"
            )
            page.goto(BASE + "/#/dashboard")
            expect(
                page.get_by_role("link", name="Open devices: 1", exact=True)
            ).to_be_visible()
            expect(
                page.get_by_role("link", name="Online devices: 1", exact=True)
            ).to_be_visible()
            expect(
                page.get_by_role("link", name="Employees: 1", exact=True)
            ).to_be_visible()
            expect(
                page.get_by_role("link", name="Departments: 1", exact=True)
            ).to_be_visible()
            previous = len(
                [r for r in requests if r["path"] == "/api/v1/monitoring/summary"]
            )
            page.get_by_label("From", exact=True).fill("2026-10-01")
            page.get_by_label("To", exact=True).fill("2026-10-17")
            assert previous == len(
                [r for r in requests if r["path"] == "/api/v1/monitoring/summary"]
            )
            page.get_by_role("button", name="Apply", exact=True).click()
            expect(
                page.get_by_text("2026-10-01 – 2026-10-17", exact=False)
            ).to_be_visible()
            expect(
                page.get_by_role("link", name="Online devices: 1", exact=True)
            ).to_be_visible()
            assert any(
                r["path"] == "/api/v1/monitoring/summary"
                and "date_from=2026-10-01" in r["query"]
                and "date_to=2026-10-17" in r["query"]
                and r["status"] == 200
                for r in requests
            )
            checks.append(
                "Actual backend counts; date draft does not request; Apply sends canonical UTC range"
            )

            page.goto(BASE + "/#/devices")
            page.locator(".devices-table").get_by_role(
                "button", name="Assign", exact=True
            ).click()
            dialog = page.get_by_role("dialog", name="Assign Managed Device")
            dialog.get_by_label("Department *", exact=True).select_option(
                department["id"]
            )
            dialog.get_by_label(
                "Search Employee ID, EC number or name", exact=True
            ).fill("QA-001")
            dialog.get_by_label("Employee *", exact=True).select_option(employee["id"])
            submit = dialog.get_by_role("button", name="Assign Device", exact=True)
            expect(submit).to_be_disabled()
            dialog.get_by_role("checkbox").check()
            submit.click()
            expect(dialog).not_to_be_visible()
            detail = (
                executor.submit(
                    client.get,
                    f"/api/v1/devices/{enrolled['device_id']}",
                    headers=authorization,
                )
                .result(timeout=20)
                .json()["data"]
            )
            assert (
                detail["employee_id"] == employee["id"]
                and detail["department_id"] == department["id"]
            )
            page.reload()
            expect(
                page.locator(".devices-table").get_by_text("QA-001", exact=True)
            ).to_be_visible()
            assert (
                len(
                    [
                        r
                        for r in requests
                        if r["path"].endswith("/assignment") and r["method"] == "POST"
                    ]
                )
                == 1
            )
            assert (
                executor.submit(
                    client.post,
                    "/api/v1/agent/heartbeat",
                    headers=agent_headers(enrolled["agent_credential"]),
                    json=heartbeat_payload(),
                )
                .result(timeout=20)
                .status_code
                == 200
            )
            checks.append(
                "Browser assignment persisted in isolated database after reload; exactly one POST; same credential heartbeat accepted"
            )

            if extension := globals().get("extra_checks"):
                extension(
                    page,
                    executor,
                    client,
                    authorization,
                    enrolled,
                    department,
                    employee,
                    requests,
                    checks,
                    BASE,
                    OUTPUT,
                )
            widths = (390,) if "--focus" in sys.argv else (1366, 1024, 390)
            selected_routes = (
                [
                    (route, title)
                    for route, title in routes
                    if route in {"agent-management", "settings", "account"}
                ]
                if "--focus" in sys.argv
                else routes
            )
            for width in widths:
                page.set_viewport_size({"width": width, "height": 900})
                for route, title in selected_routes:
                    page.goto(BASE + "/#/" + route)
                    expect(
                        page.get_by_role("heading", name=title, exact=True).first
                    ).to_be_visible()
                    page.wait_for_timeout(450)
                    if route == "agent-management" and width == 390:
                        region = page.get_by_role(
                            "region", name="Enrolled agent version summary"
                        )
                        expect(region).to_be_visible()
                        expect(
                            page.get_by_role(
                                "button", name="Authorize replacement", exact=True
                            )
                        ).to_have_count(0)
                        assert region.evaluate(
                            "el => el.scrollWidth <= el.clientWidth + 1"
                        )
                    page.screenshot(
                        path=str(OUTPUT / f"{route}-{width}.png"), full_page=True
                    )
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth + 1"
                    ), f"Overflow: {route} {width}: " + str(
                        page.evaluate(
                            "Array.from(document.querySelectorAll('main *, .ops *')).filter(el => el.getBoundingClientRect().right > innerWidth + 2).slice(0,10).map(el => [el.tagName,el.className,Math.round(el.getBoundingClientRect().width)])"
                        )
                    )
                checks.append(
                    f"{len(selected_routes)} registry routes at {width}px; no document overflow"
                )
            browser.close()
        assert not errors, errors
        unexpected = [r for r in requests if r["status"] >= 400]
        assert not unexpected, unexpected
        (OUTPUT / "results.json").write_text(
            json.dumps(
                {
                    "checks": checks,
                    "route_count": len(routes),
                    "requests": requests,
                    "errors": errors,
                    "database": "disposable SQLite memory; PostgreSQL never connected",
                    "auth": "isolated backend fixture bootstrap/password/MFA, supported bearer transport; no live credentials",
                    "monitoring": "disabled; unavailable responses preserved",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(
            f"{len(checks)} integration groups; {len(selected_routes)} routes at {len(widths)} widths; actual FastAPI responses"
        )
    finally:
        try:
            next(fixture)
        except StopIteration:
            pass


if __name__ == "__main__":
    main()

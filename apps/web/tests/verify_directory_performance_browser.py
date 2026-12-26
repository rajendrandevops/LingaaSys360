"""Actual React + memory FastAPI directory/assignment tests; synthetic data only."""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "apps/api"), str(ROOT / "apps/api/tests")]

import conftest as backend
from app.models.entities import Department, Device, DeviceAssignment, Employee, User
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import select

ORIGIN = "https://directory.test"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out, assets = args.output.resolve(), args.assets.resolve()
    assert ROOT not in out.parents and ROOT not in assets.parents
    out.mkdir(parents=True, exist_ok=False)
    checks, calls, errors = [], [], []

    def check(name, value):
        checks.append({"check": name, "passed": bool(value)})
        (out / "progress.json").write_text(
            json.dumps(checks, indent=2), encoding="utf-8"
        )
        assert value, name

    with ThreadPoolExecutor(max_workers=1) as worker:

        def setup():
            generator = backend.api.__wrapped__()
            fixture = next(generator)
            client, sessions, headers = backend.authenticated.__wrapped__(fixture)
            assert sessions.kw["bind"].url.get_backend_name() == "sqlite"
            assert sessions.kw["bind"].url.database == ":memory:"
            with sessions() as db:
                owner = db.scalar(select(User).where(User.is_super_admin.is_(True)))
                departments = [
                    Department(name=f"Department {i:03}", code=f"D{i:03}")
                    for i in range(120)
                ]
                db.add_all(departments)
                db.flush()
                employees = [
                    Employee(
                        employee_code=f"EMP-{i:04}",
                        ec_number=f"EC-{i:04}",
                        display_name=f"Member {i:04}",
                        department_id=departments[0].id,
                        category="Employee",
                    )
                    for i in range(1000)
                ]
                devices = [
                    Device(
                        device_uid=f"synthetic-uid-{i:04}",
                        hostname=f"Lab{i:04}",
                        ip_address=f"192.0.2.{i % 250 + 1}",
                        enrollment_status="assigned" if i < 500 else "unassigned",
                    )
                    for i in range(1000)
                ]
                db.add_all(employees + devices)
                db.flush()
                db.add_all(
                    [
                        DeviceAssignment(
                            device_id=devices[i].id,
                            employee_id=employees[i].id,
                            department_id=departments[0].id,
                            assigned_by_user_id=owner.id,
                        )
                        for i in range(500)
                    ]
                )
                db.commit()
                meta = {
                    "department": str(departments[0].id),
                    "employees": [str(e.id) for e in employees],
                }
            return generator, client, sessions, headers, meta

        generator, client, _sessions, headers, meta = worker.submit(setup).result()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    channel="chrome", headless=True, args=["--disable-gpu"]
                )
                for index, (theme, width) in enumerate(
                    (t, w)
                    for t in ["light", "dark"]
                    for w in [320, 390, 768, 1024, 1440]
                ):
                    tag = f"{theme}-{width}"
                    context = browser.new_context(
                        viewport={"width": width, "height": 1000},
                        service_workers="block",
                    )
                    context.add_init_script(
                        f"localStorage.setItem('lingaasys-theme','{theme}');"
                    )
                    start = len(calls)
                    held = []
                    category_failure = [index == 0]

                    def intercept(
                        route, *, held=held, category_failure=category_failure
                    ):
                        request = route.request
                        url = urlparse(request.url)
                        assert request.url.startswith(ORIGIN + "/")
                        if url.path.startswith("/api/v1/"):
                            if (
                                url.path == "/api/v1/employee-categories"
                                and category_failure[0]
                            ):
                                category_failure[0] = False
                                calls.append(
                                    {
                                        "path": url.path,
                                        "query": url.query,
                                        "method": "GET",
                                        "status": 503,
                                        "bytes": 0,
                                        "injected_failure": True,
                                    }
                                )
                                route.fulfill(
                                    status=503,
                                    content_type="application/json",
                                    body=json.dumps(
                                        {
                                            "error": {
                                                "code": "fixture_failure",
                                                "message": "Synthetic category failure",
                                            }
                                        }
                                    ),
                                )
                                return
                            method, body = request.method, request.post_data_buffer
                            forwarded = {
                                k: v
                                for k, v in request.headers.items()
                                if k
                                in {"content-type", "origin", "x-lingaasys-request"}
                            }
                            forwarded.update(headers)

                            def execute():
                                r = client.request(
                                    method,
                                    url.path + ("?" + url.query if url.query else ""),
                                    headers=forwarded,
                                    content=body,
                                )
                                return r.status_code, dict(r.headers), r.content

                            status, reply_headers, content = worker.submit(
                                execute
                            ).result()
                            calls.append(
                                {
                                    "path": url.path,
                                    "query": url.query,
                                    "method": method,
                                    "status": status,
                                    "bytes": len(content),
                                }
                            )
                            if parse_qs(url.query).get("q") == ["obsolete"]:
                                held.append((route, status, reply_headers, content))
                            else:
                                route.fulfill(
                                    status=status, headers=reply_headers, body=content
                                )
                        else:
                            file = (
                                assets / (unquote(url.path).lstrip("/") or "index.html")
                            ).resolve()
                            assert file.is_relative_to(assets) and file.is_file()
                            route.fulfill(path=file)

                    context.route("**/*", intercept)
                    page = context.new_page()
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(ORIGIN + "/#/departments")
                    expect(
                        page.locator(".org-dept__table-wrap tbody tr")
                    ).to_have_count(20)
                    initial = calls[start:]
                    check(
                        tag + " no full-list hydration",
                        not any(
                            c["path"]
                            in [
                                "/api/v1/employees",
                                "/api/v1/devices",
                                "/api/v1/departments",
                            ]
                            for c in initial
                        ),
                    )
                    check(
                        tag + " one initial department page",
                        sum(
                            c["path"] == "/api/v1/departments/directory"
                            for c in initial
                        )
                        == 1,
                    )
                    page.get_by_role(
                        "navigation", name="Department pages", exact=True
                    ).get_by_role("button", name="Next", exact=True).click()
                    expect(
                        page.locator(".org-dept__table-wrap tbody tr").first
                    ).to_contain_text("Department 020")
                    check(tag + " server department pagination", True)
                    page.evaluate(
                        "id=>location.hash=`#/departments?department=${id}&section=employees`",
                        meta["department"],
                    )
                    cards = page.locator("a.org-dept__employee-card")
                    if index == 0:
                        page.get_by_role(
                            "button", name="Retry employees", exact=True
                        ).click()
                    expect(cards).to_have_count(12)
                    if index == 0:
                        check(
                            tag + " failed category read is retried with real API",
                            any(
                                c["path"] == "/api/v1/employee-categories"
                                and c["status"] == 200
                                for c in calls[start:]
                            ),
                        )
                    check(
                        tag + " summary counts are server totals",
                        "1000" in page.locator(".org-dept__metrics").inner_text(),
                    )
                    first = cards.first.get_attribute("href")
                    page.get_by_role(
                        "navigation", name="Employee directory pages", exact=True
                    ).get_by_role("button", name="Next", exact=True).click()
                    expect(cards.first).not_to_have_attribute("href", first)
                    check(tag + " employee pages stay bounded", cards.count() == 12)
                    page.get_by_label("Device assignment").select_option("unassigned")
                    page.get_by_label("Search department employees", exact=True).fill(
                        f"EC-{999 - index:04}"
                    )
                    expect(cards).to_have_count(1)
                    check(
                        tag + " EC/filter maps exact employee UUID",
                        meta["employees"][999 - index]
                        in cards.first.get_attribute("href"),
                    )
                    page.get_by_role("tab", name="Devices", exact=True).click()
                    expect(cards).to_have_count(20)
                    page.get_by_role(
                        "navigation", name="Department device pages", exact=True
                    ).get_by_role("button", name="Next", exact=True).click()
                    expect(cards.first).to_contain_text("Lab0020")
                    check(tag + " department device pagination", True)

                    page.evaluate("location.hash='#/devices?status=unassigned'")
                    rows = page.locator(".devices-table tbody tr")
                    expect(rows).to_have_count(20)
                    search = page.get_by_label("Search devices", exact=True)
                    search.fill("obsolete")
                    page.wait_for_timeout(350)
                    check(tag + " stale request held", len(held) == 1)
                    search.fill("Lab0999")
                    expect(rows).to_have_count(1)
                    expect(rows.first).to_contain_text("Lab0999")
                    old, status, reply_headers, content = held.pop()
                    old.fulfill(status=status, headers=reply_headers, body=content)
                    page.wait_for_timeout(50)
                    expect(rows.first).to_contain_text("Lab0999")
                    check(
                        tag + " stale response cannot replace current result",
                        rows.count() == 1,
                    )
                    search.fill("")
                    expect(rows).to_have_count(20)
                    page.get_by_role("button", name="Assign", exact=True).first.click()
                    dialog = page.get_by_role(
                        "dialog", name="Assign Managed Device", exact=True
                    )
                    expect(dialog).to_be_visible()
                    department_select = dialog.get_by_label("Department *", exact=True)
                    expect(department_select.locator("option")).to_have_count(21)
                    if index == 0:

                        def create_department():
                            response = client.post(
                                "/api/v1/departments",
                                headers=headers,
                                json={
                                    "name": "Newly Created Department",
                                    "code": "NEWLY",
                                    "status": "active",
                                },
                            )
                            assert response.status_code == 201
                            return response.json()["data"]["id"]

                        new_department = worker.submit(create_department).result()
                        department_search = dialog.get_by_label(
                            "Search departments", exact=True
                        )
                        department_search.fill("Newly Created")
                        expect(
                            department_select.locator(
                                f'option[value="{new_department}"]'
                            )
                        ).to_have_count(1)
                        check(tag + " newly authorized department is searchable", True)
                        department_search.fill("")
                        expect(department_select.locator("option")).to_have_count(21)
                    department_select.select_option(meta["department"])
                    lookup = dialog.get_by_label(
                        "Search Employee ID, EC number or name", exact=True
                    )
                    lookup.fill(f"EC-{999 - index:04}")
                    employee_select = dialog.get_by_label("Employee *", exact=True)
                    expect(
                        employee_select.locator(
                            f'option[value="{meta["employees"][999 - index]}"]'
                        )
                    ).to_have_count(1)
                    employee_select.select_option(meta["employees"][999 - index])
                    expect(
                        dialog.get_by_text(
                            "Not provided by the employee directory", exact=True
                        )
                    ).to_be_visible()
                    submit = dialog.get_by_role(
                        "button", name="Assign Device", exact=True
                    )
                    expect(submit).to_be_disabled()
                    dialog.get_by_role("checkbox").check()
                    expect(submit).to_be_enabled()
                    submit.click()
                    expect(dialog).not_to_be_visible()
                    expect(
                        page.get_by_text("Assignment saved.", exact=False)
                    ).to_be_visible()
                    expect(
                        page.get_by_role("navigation", name="Device pages", exact=True)
                    ).to_contain_text(f"{499 - index} matching devices")
                    check(tag + " assignment refreshes Unassigned count", True)
                    check(
                        tag + " confirmed UUID assignment accepted by real API",
                        any(
                            c["method"] == "POST"
                            and c["path"].endswith("/assignment")
                            and c["status"] == 201
                            for c in calls[start:]
                        ),
                    )
                    check(
                        tag + " no document overflow",
                        page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth"
                        ),
                    )
                    page.evaluate("async()=>{await document.fonts.ready}")
                    page.screenshot(
                        path=str(out / (tag + ".png")),
                        full_page=True,
                        animations="disabled",
                    )
                    context.close()
                browser.close()
            check("no page errors", not errors)
        finally:
            worker.submit(generator.close).result()
    (out / "results.json").write_text(
        json.dumps(
            {
                "checks": checks,
                "calls": calls,
                "errors": errors,
                "real_API_memory_only": True,
                "native_network_TLS_or_PostgreSQL": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{len(checks)} real API directory browser checks passed")


if __name__ == "__main__":
    main()

"""Current enterprise build, existing isolated authentication/report/route suites."""

import json
import sys
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import verify_login_security as suite
from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1]
suite.BUILD = WEB / "dist/enterprise-reference-build"
suite.OUTPUT = WEB / "dist/enterprise-reference"


def inventory_edges():
    """Synthetic API responses exercise UI failure and paging states, never live requests."""

    class Inventory(suite.SecurityFixtures):
        def __init__(self):
            super().__init__()
            self.user.update(
                is_super_admin=False,
                permissions=["devices:view", "departments:view", "employees:view"],
            )
            self.records = [
                {
                    **self.device,
                    "id": f"fixture-{i}",
                    "hostname": f"QA-ENDPOINT-{i:02}",
                    "employee_id": None,
                }
                for i in range(25)
            ]
            self.failure = 0
            self.directory_queries = []

        def handle(self, route):
            url = urlparse(route.request.url)
            path = url.path.removeprefix("/api/v1")
            if path == "/devices/directory":
                query = parse_qs(url.query)
                self.directory_queries.append(query)
                page = int(query.get("page", ["1"])[0])
                q = query.get("q", [""])[0].lower()
                records = [
                    item for item in self.records if q in item["hostname"].lower()
                ]
                counts = {
                    key: len(records)
                    if key in {"All Devices", "Unassigned", "Offline"}
                    else 0
                    for key in [
                        "All Devices",
                        "Assigned",
                        "Unassigned",
                        "Online",
                        "Offline",
                        "Stale",
                        "Never Connected",
                        "Needs Attention",
                    ]
                }
                self.reply(
                    route,
                    {
                        "items": records[(page - 1) * 20 : page * 20],
                        "total": len(records),
                        "page": page,
                        "page_size": 20,
                        "counts": counts,
                        "as_of": "2026-10-22T00:00:00Z",
                    },
                )
            elif path.startswith("/devices/fixture-"):
                if self.failure:
                    self.reply(
                        route,
                        status=self.failure,
                        error={
                            "code": "fixture_denied"
                            if self.failure == 403
                            else "fixture_unavailable",
                            "message": "Isolated detail request unavailable",
                        },
                    )
                else:
                    self.reply(
                        route,
                        next(
                            item
                            for item in self.records
                            if path.endswith("/" + item["id"])
                        ),
                    )
            else:
                super().handle(route)

    output = suite.OUTPUT / "inventory-edges"
    output.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(suite.QuietHandler, directory=str(suite.BUILD))
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    checks, errors = [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(
                viewport={"width": 1366, "height": 900}, service_workers="block"
            )
            fixture = Inventory()

            def handle(route):
                if urlparse(route.request.url).path.startswith("/api/v1/"):
                    assert (
                        route.request.method == "GET"
                        or urlparse(route.request.url).path == "/api/v1/auth/activity"
                    ), "Read-only fixture attempted a write"
                    fixture.handle(route)
                elif route.request.url.startswith(base + "/"):
                    route.continue_()
                else:
                    errors.append("External request denied")
                    route.abort()

            context.route("**/*", handle)
            page = context.new_page()
            page.on("pageerror", lambda _: errors.append("Runtime exception"))
            page.goto(base + "/#/devices")
            expect(page.locator(".devices-table tbody tr")).to_have_count(20)
            expect(page.get_by_text("Agent UID:", exact=False).first).to_be_visible()
            for width in (1366, 1024, 390):
                page.set_viewport_size({"width": width, "height": 900})
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth + 1"
                ), f"device inventory overflow at {width}px"
                if width == 390:
                    expect(page.locator(".devices-table thead")).to_be_hidden()
                    expect(page.locator(".devices-table tbody tr").first).to_have_css(
                        "display", "grid"
                    )
                    expect(
                        page.locator(
                            '.devices-table tbody td[data-label="Assigned employee"]'
                        ).first
                    ).to_be_visible()
                page.screenshot(
                    path=str(output / f"inventory-{width}.png"),
                    full_page=True,
                    animations="disabled",
                )
            page.set_viewport_size({"width": 1366, "height": 900})
            page.get_by_role("button", name="Next", exact=True).click()
            expect(page.locator(".devices-table tbody tr")).to_have_count(5)
            page.locator(".devices-table tbody a").first.click()
            drawer = page.get_by_role("dialog", name="Device details", exact=True)
            expect(drawer).to_be_visible()
            expect(
                drawer.get_by_role("button", name="Assign to employee")
            ).to_have_count(0)
            drawer.get_by_role("tab", name="Security", exact=True).click()
            expect(
                drawer.get_by_role("button", name="Revoke Token", exact=True)
            ).to_have_count(0)
            expect(
                drawer.get_by_role(
                    "link",
                    name="Authorize replacement enrollment for this device",
                    exact=False,
                )
            ).to_have_count(0)
            expect(
                drawer.get_by_text(
                    "Only Super Admin can manage this device's credentials."
                )
            ).to_be_visible()
            drawer.get_by_role("button", name="Close device details").click()
            expect(
                page.get_by_text("25 matching devices - Page 2 of 2")
            ).to_be_visible()
            assert fixture.directory_queries[-1]["page"] == ["2"]
            checks.append(
                "Server pagination, drawer close preserves page 2, read-only role cannot assign or enter agent administration"
            )
            for status in (403, 404, 503):
                fixture.failure = status
                page.locator(".devices-table tbody a").first.click()
                expect(drawer.get_by_role("alert")).to_be_visible()
                expect(drawer.locator(".device-drawer-facts")).to_have_count(0)
                fixture.failure = 0
                drawer.get_by_role("button", name="Retry details").click()
                expect(
                    drawer.get_by_role("heading", name="QA-ENDPOINT-20", exact=True)
                ).to_be_visible()
                drawer.get_by_role("button", name="Close device details").click()
                expect(drawer).not_to_be_visible()
                page.wait_for_url(base + "/#/devices")
            checks.append(
                "403/404/503 detail errors hide previous data; explicit retry succeeds"
            )
            search = page.get_by_role("searchbox", name="Search devices")
            search.fill("QA-ENDPOINT-02")
            expect(page.locator(".devices-table tbody tr")).to_have_count(1)
            page.reload()
            expect(search).to_have_value("QA-ENDPOINT-02")
            expect(page.locator(".devices-table tbody tr")).to_have_count(1)
            search.fill("no-such-endpoint")
            expect(
                page.get_by_role("heading", name="No devices match these filters.")
            ).to_be_visible()
            checks.append(
                "Search resets pagination, survives reload, empty results have no fictional records"
            )
            page.goto(base + "/#/devices?assignment=unassigned")
            page.get_by_label("Connectivity", exact=True).select_option("Online")
            page.wait_for_function(
                "location.hash.includes('status=online') && !location.hash.includes('assignment=')"
            )
            expect(page.locator(".devices-table tbody tr")).to_have_count(20)
            checks.append(
                "Connectivity selection replaces the legacy assignment-view bookmark"
            )
            fixture.user.update(is_super_admin=True, two_factor_method="totp")
            contrasts = []
            for theme in ("light", "dark"):
                page.evaluate(
                    '(theme) => localStorage.setItem("lingaasys-theme", theme)', theme
                )
                page.goto(base + "/#/settings?section=security")
                page.reload()
                expect(
                    page.get_by_role("button", name="Replace authenticator", exact=True)
                ).to_be_visible()
                for selector in (
                    ".security-workspace .ops-primary",
                    ".security-status",
                    ".mfa-policy-note",
                    ".method-state",
                    ".nav-link--active",
                ):
                    ratios = page.locator(selector).first.evaluate(r"""el => {
                        const style=getComputedStyle(el);
                        const luminance=color=>color.match(/[\d.]+/g).slice(0,3).map(Number).map(n=>n/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4).reduce((sum,n,i)=>sum+n*[.2126,.7152,.0722][i],0);
                        const fg=luminance(style.color);
                        return (style.backgroundImage.match(/rgb\([^)]+\)/g)||[style.backgroundColor]).map(luminance).map(bg=>(Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05));
                    }""")
                    contrasts.append(
                        {"theme": theme, "selector": selector, "ratios": ratios}
                    )
                    assert min(ratios) >= 4.5, (theme, selector, ratios)
                page.screenshot(
                    path=str(output / f"security-{theme}-1366.png"), full_page=True
                )
            (output / "contrast.json").write_text(json.dumps(contrasts, indent=2))
            checks.append(
                "Security action, policy and status text meet 4.5:1 against their light/dark backgrounds"
            )
            assert not errors and not fixture.unknown, (errors, fixture.unknown)
            page.screenshot(
                path=str(output / "final-security-1366.png"), full_page=True
            )
            browser.close()
        (output / "results.json").write_text(
            json.dumps(
                {
                    "checks": checks,
                    "errors": errors,
                    "fixture": "synthetic read-only API; no backend forwarding",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"{len(checks)} inventory edge groups passed")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def device_workflows(
    page,
    executor,
    client,
    authorization,
    enrolled,
    department,
    employee,
    requests,
    checks,
    base,
    output,
):
    """Interactive writes go only through the existing disposable API fixture."""
    identity = enrolled["device_id"]
    drawer = page.get_by_role("dialog", name="Device details", exact=True)
    # Device details now open from the dedicated Devices inventory; Dashboard
    # no longer embeds a duplicate device table.
    page.goto(base + "/#/devices")
    host = page.locator(".devices-table tbody a").first
    expect(host).to_be_visible()
    host.click()
    expect(drawer).to_be_visible()
    assert "#/devices?device=" in page.url
    expect(drawer.get_by_text(identity, exact=True)).to_be_visible()
    for width in (1366, 1024, 390):
        page.set_viewport_size({"width": width, "height": 900})
        for tab in ("Overview", "Security", "Activity", "History"):
            drawer.get_by_role("tab", name=tab, exact=True).click()
            if tab == "Security":
                expect(
                    drawer.get_by_text("Tamper protection, EDR/MDR", exact=False)
                ).to_be_visible()
            if tab == "History":
                expect(drawer.get_by_text("QA-001", exact=False)).to_be_visible()
            assert drawer.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            page.screenshot(path=str(output / f"device-{tab.lower()}-{width}.png"))
        drawer.get_by_role("tab", name="Overview", exact=True).click()
    drawer.get_by_role("tab", name="Overview", exact=True).focus()
    page.keyboard.press("ArrowRight")
    expect(drawer.get_by_role("tab", name="Security", exact=True)).to_be_focused()
    page.keyboard.press("Escape")
    expect(drawer).not_to_be_visible()
    expect(host).to_be_focused()
    checks.append(
        "Devices inventory opens contextual drawer; four sections at three widths; keyboard tabs, Escape and focus return"
    )
    page.set_viewport_size({"width": 1366, "height": 900})
    page.goto(base + "/#/devices")
    page.get_by_label("Department", exact=True).select_option(department["id"])
    page.get_by_role("searchbox", name="Search devices").fill("QA-001")
    expect(page.locator(".devices-table tbody tr")).to_have_count(1)
    page.locator(".devices-table tbody a").first.click()
    page.reload()
    expect(drawer).to_be_visible()
    expect(drawer.get_by_text(identity, exact=True)).to_be_visible()
    drawer.get_by_role("button", name="Close device details").click()
    expect(page.get_by_role("searchbox", name="Search devices")).to_have_value("QA-001")
    expect(page.get_by_label("Department", exact=True)).to_have_value(department["id"])
    checks.append(
        "Device query/department filters survive drawer close and refresh; bookmarked detail restores"
    )
    # A second employee exists only in this guarded in-memory database.
    response = executor.submit(
        client.post,
        "/api/v1/employees",
        headers=authorization,
        json={
            "employee_code": "QA-002",
            "display_name": "Isolated reassignment",
            "department_id": department["id"],
            "category": "Employee",
        },
    ).result(timeout=20)
    assert response.status_code == 201
    second = response.json()["data"]
    page.goto(base + "/#/devices?device=" + identity)
    drawer.get_by_role("button", name="Manage Assignment").click()
    form = page.get_by_role("dialog", name="Assign Managed Device")
    form.get_by_label("Employee *", exact=True).select_option(second["id"])
    form.get_by_role("checkbox").check()
    form.get_by_role("button", name="Update Assignment", exact=True).click()
    expect(form).not_to_be_visible()
    expect(drawer.get_by_text("Isolated reassignment", exact=True)).to_be_visible()
    drawer.get_by_role("tab", name="History", exact=True).click()
    expect(drawer.locator(".device-history li")).to_have_count(2)
    drawer.get_by_role("tab", name="Overview", exact=True).click()
    drawer.get_by_role("button", name="Unassign Device", exact=True).click()
    confirm = page.get_by_role("dialog", name="Confirm device unassignment")
    confirm.get_by_role("button", name="Unassign Device", exact=True).click()
    expect(confirm).not_to_be_visible()
    expect(drawer.get_by_text("Unassigned — review", exact=False)).to_be_visible()
    drawer.get_by_role("button", name="Close device details").click()
    page.get_by_role("tab", name="Unassigned", exact=False).click()
    expect(page.locator(".devices-table tbody tr")).to_have_count(1)
    page.reload()
    expect(page.locator(".devices-table tbody tr")).to_have_count(1)
    stored = (
        executor.submit(
            client.get, "/api/v1/devices/" + identity, headers=authorization
        )
        .result()
        .json()["data"]
    )
    assert stored["employee_id"] is None and len(stored["assignment_history"]) == 2
    assert (
        len(
            [
                r
                for r in requests
                if r["path"].endswith("/assignment") and r["method"] == "PUT"
            ]
        )
        == 1
    )
    assert (
        len(
            [
                r
                for r in requests
                if r["path"].endswith("/assignment") and r["method"] == "DELETE"
            ]
        )
        == 1
    )
    checks.append(
        "Reassignment and unassignment through confirmed dialogs persist; two history records retained; no duplicate PUT/DELETE"
    )


if __name__ == "__main__":
    if sys.argv[1] == "edges":
        inventory_edges()
    elif sys.argv[1] == "routes":
        import verify_premium_integration

        verify_premium_integration.extra_checks = device_workflows
        suite.main()
    else:
        suite.main()

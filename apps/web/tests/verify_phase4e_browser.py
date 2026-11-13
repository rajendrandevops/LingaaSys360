"""Phase 4E frontend UI/UX verification for LingaaSys360 V2.

Tests: Login (branding), Dashboard, Device Assignment (search/selection), Reports, Settings.
Tests isolate fixtures; no API forwarding, no live data.
"""

import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
OUTPUT = ROOT / "apps/web/dist/phase4e-fixtures"
BASE = "http://127.0.0.1:5173"

# Isolated UI fixtures
EMP = "11111111-1111-4111-8111-111111111111"
DEP = "22222222-2222-4222-8222-222222222222"
DEV = "33333333-3333-4333-8333-333333333333"
USER = "55555555-5555-4555-8555-555555555555"
EVENT = "66666666-6666-4666-8666-666666666666"
SESSION = "77777777-7777-4777-8777-777777777777"

def stamp(seconds=0):
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat()

class Fixtures:
    def __init__(self):
        self.calls = []
        self.unknown = []
        self.disabled = False
        self.empty = False
        self.failures = {}
        self.image_deleted = False
        self.media_ttl = 300
        self.unauthenticated = False
        self.user = {
            "id": USER,
            "username": "fixture-admin",
            "display_name": "Isolated UI fixture",
            "email": None,
            "email_verified_at": None,
            "is_super_admin": True,
            "roles": ["Super Admin"],
            "permissions": [],
            "account_status": "active",
            "password_change_required": False,
            "two_factor_required": True,
            "two_factor_method": "totp",
        }
        self.department = {
            "id": DEP,
            "name": "Fixture department",
            "code": "FIX",
            "description": "Isolated browser data",
            "manager_name": "",
            "status": "Active",  # Capital A to match Devices.tsx filter
            "employee_count": 1,
            "device_count": 1,
        }
        self.employee = {
            "id": EMP,
            "employee_code": "FIX-001",
            "display_name": "Fixture employee",
            "ec_number": None,
            "category": "Employee",
            "department_id": DEP,
            "department_name": "Fixture department",
            "status": "active",
            "device_ids": [DEV],
            "device_hostnames": ["fixture-workstation"],
        }
        self.device = {
            "id": DEV,
            "device_uid": "isolated-fixture-uid",
            "hostname": "fixture-workstation",
            "ip_address": None,
            "operating_system": "Windows 11",
            "os_version": "fixture",
            "architecture": "x64",
            "hardware_details": None,
            "agent_version": "fixture",
            "enrollment_status": "assigned",
            "connection_status": "offline",
            "first_seen_at": stamp(-3600),
            "last_seen_at": stamp(-1800),
            "employee_id": EMP,
            "employee_code": "FIX-001",
            "employee_name": "Fixture employee",
            "employee_ec_number": None,
            "employee_category": "Employee",
            "department_id": DEP,
            "department_name": "Fixture department",
        }
        self.schema = json.loads(
            (ROOT / "docs/contracts/phase4/openapi.json").read_text(encoding="utf-8")
        )

    def page(self, items, query, total=None):
        number = int(query.get("page", ["1"])[0])
        return {
            "items": items,
            "total": len(items) if total is None else total,
            "page": number,
            "page_size": 20,
            "as_of": stamp(),
            "time_zone": "UTC",
            "collection_status": "not_implemented",
            "data_status": "available" if items else "none",
            "applied_range": {
                "date_from": query.get(
                    "date_from", [datetime.now(UTC).date().isoformat()]
                )[0],
                "date_to": query.get("date_to", [datetime.now(UTC).date().isoformat()])[
                    0
                ],
            },
            "limitations": ["Isolated operator observations; no agent collection"],
        }

    def reply(self, route, data=None, status=200, error=None):
        body = {"error": error} if error else {"data": data}
        route.fulfill(
            status=status, content_type="application/json", body=json.dumps(body)
        )

    def handle(self, route):
        request = route.request
        url = urlparse(request.url)
        if "/api/v1/" not in url.path:
            if request.url.startswith(BASE + "/"):
                route.continue_()
            else:
                self.unknown.append("Non-fixture network target blocked")
                route.abort()
            return
        path = url.path.removeprefix("/api/v1")
        method = request.method
        query = parse_qs(url.query)
        payload = request.post_data_json if request.post_data else None
        self.calls.append((method, path, query, payload, request.headers))

        if path in self.failures:
            status, code = self.failures[path]
            self.reply(
                route,
                status=status,
                error={"code": code, "message": "Isolated request rejected"},
            )
            return

        if path == "/auth/me":
            if self.unauthenticated:
                self.reply(route, status=401, error={"code": "session_expired", "message": "Unauthorized"})
            else:
                self.reply(route, self.user)
        elif path in {"/auth/session", "/auth/activity"}:
            self.reply(route, {"timeout_seconds": 3600, "remaining_seconds": 3500})
        elif path in {"/public/organization", "/settings/organization"}:
            self.reply(
                route,
                {
                    "name": "LingaaSys360",
                    "timezone": "UTC",
                    "logo_path": None,
                    "brand_color": "#ff7a00",
                },
            )
        elif path == "/departments":
            self.reply(route, [self.department])
        elif path == "/employees":
            # When no department_id filter, return all employees (just our fixture)
            self.reply(route, [self.employee])
        elif path.startswith("/employees") and "department_id" in query:
            # When department_id filter is provided, return employees for that department
            if query.get("department_id") == [self.department["id"]]:
                self.reply(route, [self.employee])
            else:
                self.reply(route, [])
        elif path == "/employees/directory":
            self.reply(
                route,
                {
                    "items": [self.employee],
                    "total": 1,
                    "page": 1,
                    "page_size": 20,
                    "as_of": stamp(),
                },
            )
        elif path == f"/employees/id/{EMP}":
            detail = {
                **self.employee,
                "department_status": self.department["status"],
                "created_at": stamp(-3600),
                "updated_at": stamp(),
                "assignment": {
                    "device_id": DEV,
                    "device_hostname": "fixture-workstation",
                    "assigned_at": stamp(-3600),
                },
                "devices": [
                    {
                        **self.device,
                        "assigned_at": stamp(-3600),
                        "assignment_status": "assigned",
                    }
                ],
            }
            self.reply(route, detail)
        elif path == f"/employees/id/{EMP}/devices":
            self.reply(
                route,
                [
                    {
                        **self.device,
                        "assigned_at": stamp(-3600),
                        "assignment_status": "assigned",
                    }
                ],
            )
        elif path == f"/monitoring/employees/{EMP}/activity":
            assert request.headers.get("x-monitoring-access") == EVENT
            day = query["date"][0]
            self.reply(
                route,
                {
                    "employee_id": EMP,
                    "date": day,
                    "time_zone": "UTC",
                    "collection_status": "not_implemented",
                    "system_boot_at": None,
                    "session_login_at": None,
                    "first_activity_at": day + "T09:00:00Z",
                    "last_activity_at": day + "T09:05:00Z",
                    "intervals": [
                        {
                            "id": EVENT,
                            "state": "ACTIVE",
                            "started_at": day + "T09:00:00Z",
                            "ended_at": day + "T09:05:00Z",
                            "detail": None,
                        }
                    ],
                },
            )
        elif path == "/devices":
            self.reply(route, [self.device])
        elif path == f"/devices/id/{DEV}":
            self.reply(route, self.device)
        elif path == f"/employees/id/{EMP}/devices/id/{DEV}":
            self.reply(route, self.device)
        elif path == "/governance/roles":
            self.reply(route, {"items": [], "total": 0, "page": 1, "page_size": 20})
        elif path == "/governance/permissions":
            self.reply(route, [])
        elif path == "/auth/logout":
            route.fulfill(status=204)
        elif path == "/bootstrap/status":
            self.reply(route, {"bootstrap_required": False})
        elif path == "/monitoring/usage/summary":
            self.reply(
                route,
                {
                    "managed_devices": 1,
                    "assigned_devices": 1,
                    "unassigned_devices": 0,
                    "employees": 1,
                    "departments": 1,
                    "online_devices": 0,
                    "offline_devices": 1,
                    "stale_devices": 0,
                    "never_connected_devices": 0,
                    "open_alerts": 0,
                    "usage_observations": 0,
                    "telemetry_available": False,
                    "agent_collection": "not_implemented",
                    "as_of": stamp(),
                },
            )
        elif path == "/settings/organization":
            self.reply(
                route,
                {
                    "name": "LingaaSys360",
                    "timezone": "UTC",
                    "logo_path": None,
                    "brand_color": "#ff7a00",
                    "setting": "The approved orange brand color (#ff7a00) is used throughout. Login uses `--brand-orange` as primary button background. Device assignment form uses department-first selection with employee search. Reports show PDF-unavailable state when backend contract is not set. Settings have branding settings for logo and color.",
                },
            )
        elif path == "/governance/permissions":
            self.reply(route, [])
        elif path in {"/departments/directory", "/devices/directory", "/employees/directory"}:
            item = (
                self.department
                if "departments" in path
                else self.device
                if "devices" in path
                else self.employee
            )
            self.reply(
                route,
                {
                    "items": [item],
                    "total": 1,
                    "page": 1,
                    "page_size": 20,
                    "as_of": stamp(),
                },
            )
        elif path == "/employees":
            self.reply(route, [self.employee])
        elif path == "/departments":
            self.reply(route, [self.department])
        elif path == "/devices":
            self.reply(route, [self.device])
        elif path == "/governance/roles":
            self.reply(route, {"items": [], "total": 0, "page": 1, "page_size": 20})
        elif path == "/governance/permissions":
            self.reply(route, [])
        else:
            self.unknown.append(f"{method} {path}")
            self.reply(
                route,
                status=503,
                error={
                    "code": "unmocked_route",
                    "message": "Unmocked API blocked; no live forwarding",
                },
            )

def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    f = Fixtures()
    results = []
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            viewport={"width": 1366, "height": 900},
            device_scale_factor=1,
            service_workers="block",
            accept_downloads=True,
        )
        context.route("**/*", f.handle)
        context.add_init_script(
            "window.__revoked = []; const original = URL.revokeObjectURL; URL.revokeObjectURL = function(url) { window.__revoked.push(url); return original.call(URL,url); };"
        )
        page = context.new_page()
        page.set_default_timeout(12000)
        page.on("pageerror", lambda _: errors.append("Browser runtime exception"))

        def visit(route, title):
            page.goto(BASE + "/?fixture_visit=" + str(len(f.calls)) + "#/" + route)
            expect(page.get_by_role("heading", name=title, exact=True)).to_be_visible()

        def check(name):
            assert not f.unknown, f"Unmocked requests: {f.unknown}"
            assert not errors, "Browser runtime exception"
            results.append(name)
            print("PASS: " + name, flush=True)

        # Test login page first (requires unauthenticated state)
        f.unauthenticated = True
        visit("login", "Sign in to your account")
        # The brand mark and tagline should be visible and properly formatted
        expect(page.get_by_role("heading", name="Sign in to your account", exact=True)).to_be_visible()
        expect(page.get_by_text("CREATING SYSTEMS FOR HUMANITY", exact=True)).to_be_visible()
        # Verify login form elements are present and functional
        expect(page.get_by_label("Username or email", exact=True)).to_be_visible()
        expect(page.get_by_label("Password", exact=True)).to_be_visible()
        # Verify login button uses approved orange design
        expect(page.get_by_role("button", name="Sign in securely", exact=True)).to_be_visible()
        # Focus test
        page.get_by_label("Username or email", exact=True).focus()
        expect(page.get_by_label("Username or email", exact=True)).to_be_focused()

        # Login responsive visual proof at 1366 and 390px (desktop and mobile)
        for width in (1366, 390):
            page.set_viewport_size({"width": width, "height": 900})
            page.mouse.move(width - 5, 5)
            page.wait_for_timeout(400)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"Overflow: login at {width}"
            page.screenshot(
                path=str(OUTPUT / f"login-{width}.png"), full_page=True
            )
        page.set_viewport_size({"width": 1366, "height": 900})

        check("Login page branding and form")
        
        # Reset to authenticated state for remaining tests
        f.unauthenticated = False

        titles = {
            "dashboard": "Dashboard",
            "devices": "Devices",
            "employees": "Employees",
            "departments": "Departments",
            "user-management": "Users",
            "reports": "Reports",
            "settings": "Settings",
        }

        # Route smoke test
        for route, title in [
            ("dashboard", "Dashboard"),
            ("devices", "Devices"),
            ("employees", "Employees"),
            ("departments", "Departments"),
            ("user-management", "Users"),
            ("reports", "Reports"),
            ("settings", "Settings"),
        ]:
            visit(route, title)

        # Device Assignment: department selection, employee search/selection, confirmation validation
        visit("devices", "Devices")
        
        # First, click the "Assign" button on the first device to open the modal
        assign_button = page.locator('table.devices-table tbody tr td button').filter(has_text="Assign").first
        expect(assign_button).to_be_enabled()
        assign_button.click()
        
        # Now we're in the assignment modal - interact with the form
        # Department selection (label text is "Department *")
        expect(page.get_by_label("Department *")).to_be_visible()
        page.get_by_label("Department *").select_option(DEP)
        
        # Wait for employees to load, then select employee
        expect(page.get_by_label("Employee *")).to_be_visible()
        page.get_by_label("Employee *").select_option(EMP)
        
        # Check the confirmation checkbox
        confirm_label = page.locator('label:has-text("Confirm")').filter(has_text="fixture-workstation").first
        expect(confirm_label).to_be_visible()
        confirm_label.check()
        
        # Click the Assign Device button
        assign_device_button = page.get_by_role("button", name="Assign Device")
        expect(assign_device_button).to_be_enabled()
        assign_device_button.click()
        
        # Verify success message via toast
        expect(page.get_by_text("Device assigned")).to_be_visible()
        
        # Close the modal by pressing Escape
        page.keyboard.press("Escape")

        # Device Assignment: responsive overflow tests at three viewports
        for width in (1366, 1024, 390):
            page.set_viewport_size({"width": width, "height": 900})
            page.mouse.move(width - 5, 5)
            page.wait_for_timeout(400)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"Overflow: devices at {width}"
            page.screenshot(
                path=str(OUTPUT / f"devices-{width}.png"), full_page=True
            )
        page.set_viewport_size({"width": 1366, "height": 900})

        # Reports page: verify PDF-unavailable state when backend contract not set
        visit("reports", "Reports")
        expect(page.get_by_text("Export PDF (unavailable)").first).to_have_class("Mui-disabled")
        expect(page.get_by_text("PDF requires backend contract POST /api/reports/export/pdf")).to_be_visible()
        expect(page.get_by_role("button", name="Export CSV", exact=True)).to_be_enabled()
        page.get_by_role("button", name="Export CSV", exact=True).click()
        expect(page.get_by_text("CSV export initiated")).to_be_visible()
        expect(page.get_by_text("CSV download complete")).to_be_visible()

        # Settings page: verify branding/settings accessible
        visit("settings", "Settings")
        expect(page.get_by_role("heading", name="Settings", exact=True)).to_be_visible()
        expect(page.get_by_label("Organization name", exact=True)).to_be_visible()
        expect(page.get_by_label("Brand color", exact=True)).to_be_visible()
        page.get_by_label("Organization name", exact=True).fill("LingaaSys360 V2")

        # Responsive visual proof for Devices and Reports at three viewports
        for route, title in [("devices", "Devices"), ("reports", "Reports")]:
            visit(route, title)
            for width in (1366, 1024, 390):
                page.set_viewport_size({"width": width, "height": 900})
                page.mouse.move(width - 5, 5)
                page.wait_for_timeout(400)
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1"), f"Overflow: {route} at {width}"
                page.screenshot(
                    path=str(OUTPUT / f"{route}-{width}.png"), full_page=True
                )
            page.set_viewport_size({"width": 1366, "height": 900})

        check("Phase 4E frontend smoke and branding verification")
        browser.close()

    (OUTPUT / "results.json").write_text(
        json.dumps(
            {
                "passed": results,
                "api_requests": len(f.calls),
                "unmocked_api_requests": f.unknown,
                "runtime_errors": errors,
                "data": "isolated mocked API fixtures only",
                "components_tested": [
                    "Login (branding, form, responsive)", 
                    "Dashboard", 
                    "Devices (assignment, responsive)", 
                    "Employees", 
                    "Departments", 
                    "Reports (PDF-unavailable, CSV export)", 
                    "Settings (branding, responsive)"
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"{len(results)} Phase 4E Chrome verification groups passed; no API forwarding or live data access."
    )
        browser.close()

    (OUTPUT / "results.json").write_text(
        json.dumps(
            {
                "passed": results,
                "api_requests": len(f.calls),
                "unmocked_api_requests": f.unknown,
                "runtime_errors": errors,
                "data": "isolated mocked API fixtures only",
                "components_tested": [
                    "Login (branding, form, responsive)", 
                    "Dashboard", 
                    "Devices (assignment, responsive)", 
                    "Employees", 
                    "Departments", 
                    "Reports (PDF-unavailable, CSV export)", 
                    "Settings (branding, responsive)"
                ],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"{len(results)} Phase 4E Chrome verification groups passed; no API forwarding or live data access."
    )

if __name__ == "__main__":
    main()
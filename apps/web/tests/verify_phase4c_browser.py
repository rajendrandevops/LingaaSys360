"""Chrome UI checks: every API request is fulfilled locally, never forwarded.

Run with the existing Vite server. No database imports, real credentials, agent,
browser profile, screenshot of real users, API forwarding or live writes.
"""

import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
OUTPUT = ROOT / "apps/web/dist/phase4c-fixtures"
BASE = "http://127.0.0.1:5173"
EMP = "11111111-1111-4111-8111-111111111111"
DEP = "22222222-2222-4222-8222-222222222222"
DEV = "33333333-3333-4333-8333-333333333333"
REC = "44444444-4444-4444-8444-444444444444"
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
            "status": "active",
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
        self.attendance = {
            "id": REC,
            "employee_id": EMP,
            "department_id": DEP,
            "work_date": datetime.now(UTC).date().isoformat(),
            "time_zone": "UTC",
            "clock_in_at": None,
            "clock_out_at": None,
            "status": "absent",
            "source": "manual",
            "revision": 1,
            "updated_at": stamp(),
        }
        self.live = None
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

    def observation(self, kind="activity"):
        return {
            "id": REC,
            "event_id": EVENT,
            "kind": kind,
            "device_id": DEV,
            "employee_id": EMP,
            "department_id": DEP,
            "occurred_at": stamp(-600),
            "ended_at": None if kind == "usb" else stamp(-300),
            "duration_seconds": 0 if kind == "usb" else 300,
            "state": "attached"
            if kind == "usb"
            else "ACTIVE"
            if kind == "activity"
            else None,
            "identity": "fixture.example"
            if kind == "domain"
            else "fixture app"
            if kind == "application"
            else None,
            "classification": "neutral",
            "rule_source": "system_default",
            "classification_version": "fixture-v1",
            "serial_display": "[redacted]" if kind == "usb" else None,
            "source": "operator_import",
            "expires_at": stamp(3600),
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
                    "brand_color": "#086a5f",
                },
            )
        elif path == "/departments":
            self.reply(route, [self.department])
        elif path == "/employees":
            self.reply(route, [self.employee])
        elif path == "/devices":
            self.reply(route, [self.device])
        elif path == f"/employees/id/{EMP}":
            detail = {
                **self.employee,
                "department_status": "active",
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
        elif path in {
            "/employees/directory",
            "/departments/directory",
            "/devices/directory",
        }:
            item = (
                self.employee
                if "employees" in path
                else self.department
                if "departments" in path
                else self.device
            )
            self.reply(
                route,
                {
                    "items": [item],
                    "total": 1,
                    "page": 1,
                    "page_size": 20,
                    "counts": {
                        "all": 1,
                        "assigned": 1,
                        "unassigned": 0,
                        "online": 0,
                        "offline": 1,
                        "active": 1,
                        "inactive": 0,
                        "total": 1,
                    },
                    "as_of": stamp(),
                },
            )
        elif path == "/employee-categories":
            self.reply(route, ["Employee"])
        elif path == "/monitoring/summary":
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
        elif path == "/monitoring/capabilities":
            permitted = {
                "attendance": "attendance:view",
                "activity": "activity:view",
                "usage": "apps_urls:view",
                "productivity": "productivity:view",
                "screenshots": "screenshots:view",
                "usb": "root-only",
            }
            modules = {
                key: {
                    "read_status": "disabled" if self.disabled else "available",
                    "collection_status": "not_implemented",
                    "retention_status": "business_policy_pending"
                    if key == "attendance"
                    else "read_expiry_enforced_purge_manual",
                    "reason": "no_agent_collection",
                    "requires_access_authorization": True,
                    "data_status": None
                    if self.disabled
                    else "none"
                    if self.empty
                    else "available",
                }
                for key, permission in permitted.items()
                if self.user["is_super_admin"] or permission in self.user["permissions"]
            }
            self.reply(
                route,
                {
                    "modules": modules,
                    "live_view": {
                        "control_status": "disabled" if self.disabled else "available",
                        "endpoint_consent": "not_implemented",
                        "streaming": "not_implemented",
                        "can_request": self.user["is_super_admin"]
                        and not self.disabled,
                    },
                    "schema_revision_required": "4b7e91a0c2d3",
                },
            )
        elif path == "/monitoring/access-grants":
            assert not self.disabled
            assert set(payload) == {"module", "action", "object_id", "reason"}
            self.reply(
                route,
                {
                    "id": EVENT,
                    "expires_at": stamp(
                        self.media_ttl if payload["action"] == "content" else 300
                    ),
                    **{k: payload[k] for k in ("module", "action", "object_id")},
                    "notice": "Isolated session-bound authorization",
                },
                201,
            )
        elif path == "/attendance/records" and method == "POST":
            assert set(payload) == {
                "employee_id",
                "work_date",
                "time_zone",
                "clock_in_at",
                "clock_out_at",
                "status",
                "correction_reason",
            }
            self.attendance.update(
                {k: v for k, v in payload.items() if k != "correction_reason"}
            )
            self.attendance["revision"] = 1
            self.reply(route, self.attendance, 201)
        elif path == f"/attendance/records/{REC}" and method == "PATCH":
            assert payload["expected_revision"] == self.attendance["revision"]
            assert (
                payload["employee_id"] == self.attendance["employee_id"]
                and payload["time_zone"] == self.attendance["time_zone"]
                and payload["work_date"] == self.attendance["work_date"]
            )
            self.attendance.update(
                {
                    k: v
                    for k, v in payload.items()
                    if k not in {"expected_revision", "correction_reason"}
                }
            )
            self.attendance["revision"] += 1
            self.reply(route, self.attendance)
        elif path == f"/attendance/records/{REC}/history":
            self.reply(
                route,
                self.page(
                    [
                        {
                            "revision": self.attendance["revision"],
                            "reason": "Fixture correction history",
                            "snapshot": self.attendance,
                            "created_at": stamp(),
                        }
                    ],
                    query,
                ),
            )
        elif path in {
            "/attendance/records",
            "/monitoring/activity",
            "/monitoring/usage/directory",
            "/monitoring/usb-events",
            "/monitoring/screenshots",
        }:
            assert "x-monitoring-access" in request.headers
            if path == "/attendance/records":
                item = copy.deepcopy(self.attendance)
            elif path == "/monitoring/screenshots":
                item = {
                    "id": REC,
                    "device_id": DEV,
                    "employee_id": EMP,
                    "department_id": DEP,
                    "captured_at": stamp(-500),
                    "expires_at": stamp(3600),
                    "byte_size": 77,
                    "width": 8,
                    "height": 8,
                    "content_type": "image/png",
                    "availability": "available",
                }
            else:
                item = self.observation(
                    "activity"
                    if path.endswith("activity")
                    else "usb"
                    if path.endswith("usb-events")
                    else "domain"
                )
            items = (
                []
                if self.empty or path.endswith("screenshots") and self.image_deleted
                else [item]
            )
            self.reply(
                route,
                self.page(
                    items, query, 25 if items and path.endswith("activity") else None
                ),
            )
        elif path in {"/monitoring/usage/summary", "/productivity/analytics"}:
            assert "x-monitoring-access" in request.headers and "device_id" not in query
            value = self.page(
                []
                if self.empty
                else [
                    {
                        "kind": "domain",
                        "identity": "fixture.example",
                        "observed_seconds": 300,
                    }
                ],
                query,
            )
            value.update(
                {
                    "matched_observations": 0 if self.empty else 1,
                    "observed_seconds": 0 if self.empty else 300,
                    "classification_seconds": {
                        "productive": 0,
                        "neutral": 0 if self.empty else 300,
                        "unproductive": 0,
                    },
                    "overlap_seconds": 0,
                    "coverage_percent": None,
                    "employee_productivity_score": None,
                    "classification_basis": "recorded_operator_observations",
                }
            )
            self.reply(route, value)
        elif path == f"/monitoring/screenshots/{REC}/content":
            assert request.headers.get("x-monitoring-access") == EVENT
            # Generated geometric 8x8 PNG, never an employee/desktop image.
            import io

            from PIL import Image

            data = io.BytesIO()
            Image.new("RGB", (8, 8), "#086a5f").save(data, format="PNG")
            route.fulfill(status=200, content_type="image/png", body=data.getvalue())
        elif path == f"/monitoring/screenshots/{REC}" and method == "DELETE":
            self.image_deleted = True
            route.fulfill(status=204)
        elif path.endswith("/export"):
            assert (
                request.headers.get("x-monitoring-access") == EVENT
                and "page" not in query
            )
            route.fulfill(
                status=200,
                content_type="text/csv",
                body="source,identity\noperator_import,fixture.example\n",
            )
        elif path == "/live-view/sessions" and method == "POST":
            assert set(payload) == {"request_id", "device_id", "purpose"}
            self.live = {
                "id": SESSION,
                "device_id": payload["device_id"],
                "department_id": DEP,
                "requester_id": USER,
                "purpose": payload["purpose"],
                "state": "pending_consent",
                "operator_approved": False,
                "endpoint_consent": "not_implemented",
                "streaming_status": "not_implemented",
                "expires_at": stamp(300),
                "ended_at": None,
                "end_reason": None,
            }
            self.reply(route, self.live, 201)
        elif path.startswith(f"/live-view/sessions/{SESSION}"):
            assert not path.endswith("/start")
            if path.endswith("/approval"):
                self.live["operator_approved"] = True
            elif path.endswith("/consent"):
                assert payload == {"consent": "deny"}
                self.live.update(
                    state="denied", ended_at=stamp(), end_reason="consent_withdrawn"
                )
            elif method == "DELETE":
                self.live.update(
                    state="ended", ended_at=stamp(), end_reason="operator_ended"
                )
                route.fulfill(status=204)
                return
            if (
                datetime.fromisoformat(self.live["expires_at"]) < datetime.now(UTC)
                and self.live["state"] == "pending_consent"
            ):
                self.live["state"] = "expired"
            self.reply(route, self.live)
        elif path in {
            "/productivity/categories",
            "/productivity/rules",
            "/admin/roles",
            "/admin/permissions",
        }:
            self.reply(route, [])
        elif path == "/admin/users/directory":
            self.reply(
                route, {"items": [self.user], "total": 1, "page": 1, "page_size": 20}
            )
        elif path == "/governance/roles":
            self.reply(route, {"items": [], "total": 0, "page": 1, "page_size": 20})
        elif path == "/governance/permissions":
            self.reply(route, [])
        elif path == "/auth/logout":
            route.fulfill(status=204)
        elif path == "/bootstrap/status":
            self.reply(route, {"bootstrap_required": False})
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
            # Different query forces a new document, not a same-document hash jump.
            page.goto(BASE + "/?fixture_visit=" + str(len(f.calls)) + "#/" + route)
            expect(page.get_by_role("heading", name=title, exact=True)).to_be_visible()

        def check(name):
            assert not f.unknown, f"Unmocked requests: {f.unknown}"
            assert not errors, "Browser runtime exception"
            results.append(name)
            print("PASS: " + name, flush=True)

        titles = {
            "attendance": "Attendance",
            "activity": "Activity",
            "apps-urls": "Apps & URLs",
            "productivity": "Productivity",
            "usb-events": "USB Events",
            "screenshots": "Screenshots",
            "live-view": "Live View",
        }
        # Disabled environments must never acquire grants or submit mutations.
        f.disabled = True
        for route, title in titles.items():
            visit(route, title)
            expect(
                page.get_by_role("heading", name="Monitoring foundation disabled")
            ).to_be_visible()
        assert not any(c[1] == "/monitoring/access-grants" for c in f.calls)
        check("all seven disabled modules load without data grants or mutations")
        f.disabled = False
        f.empty = True
        for route, title in titles.items():
            if route == "live-view":
                continue
            visit(route, title)
            expect(
                page.get_by_role("heading", name="No recorded", exact=False)
            ).to_be_visible()
        check("six data modules show truthful empty datasets and unavailable coverage")
        f.empty = False
        visit("attendance", "Attendance")
        expect(page.locator("tbody")).to_contain_text("Manual")
        page.get_by_role("button", name="Add manual attendance").click()
        editor = page.get_by_role("dialog", name="Add manual attendance")
        expect(editor).to_be_visible()
        page.keyboard.press("Tab")
        assert editor.evaluate("node => node.contains(document.activeElement)")
        expect(
            editor.get_by_role("button", name="Save manual attendance")
        ).to_be_disabled()
        editor.get_by_label("Select employee", exact=True).select_option(EMP)
        editor.get_by_label("IANA time zone", exact=True).fill("UTC")
        editor.get_by_label("Status", exact=True).select_option("absent")
        editor.get_by_label("Reason", exact=True).fill(
            "Authorized isolated manual record"
        )
        editor.get_by_role("checkbox").check()
        before = len(
            [c for c in f.calls if c[0] == "POST" and c[1] == "/attendance/records"]
        )
        editor.get_by_role("button", name="Save manual attendance").click()
        expect(editor).not_to_be_visible()
        assert (
            len(
                [c for c in f.calls if c[0] == "POST" and c[1] == "/attendance/records"]
            )
            == before + 1
        )
        expect(page.locator("tbody")).to_contain_text("revision 1")
        page.get_by_role("button", name="Correct", exact=True).click()
        editor = page.get_by_role("dialog", name="Correct manual attendance")
        assert (
            editor.get_by_label("Employee UUID", exact=True).get_attribute("readonly")
            is not None
        )
        editor.get_by_label("Status", exact=True).select_option("leave")
        editor.get_by_label("Reason", exact=True).fill("Authorized isolated correction")
        editor.get_by_role("checkbox").check()
        editor.get_by_role("button", name="Save manual attendance").click()
        expect(editor).not_to_be_visible()
        expect(page.locator("tbody")).to_contain_text("revision 2")
        assert len([c for c in f.calls if c[0] == "PATCH"]) == 1
        page.get_by_role("button", name="History", exact=True).click()
        history = page.get_by_role("dialog", name="Attendance correction history")
        expect(history).to_contain_text("Fixture correction history")
        page.keyboard.press("Escape")
        expect(history).not_to_be_visible()
        check(
            "manual create, atomic correction payload, single PATCH and immutable history"
        )
        visit("activity", "Activity")
        expect(page.get_by_role("list", name="Activity timeline")).to_contain_text(
            "ACTIVE"
        )
        pager = page.get_by_role("navigation", name="activity pages")
        pager.get_by_role("button", name="Next", exact=True).click()
        expect(pager).to_contain_text("Page 2 of 2")
        page.get_by_label("Department", exact=True).select_option(DEP)
        page.get_by_label("Employee UUID", exact=True).fill(EMP)
        page.get_by_label("Event state", exact=True).select_option("ACTIVE")
        page.get_by_role("button", name="Apply filters").click()
        expect(pager).to_contain_text("Page 1 of 2")
        assert any(
            c[1] == "/monitoring/activity"
            and c[2].get("department_id") == [DEP]
            and c[2].get("employee_id") == [EMP]
            and c[2].get("state") == ["ACTIVE"]
            for c in f.calls
        )
        page.get_by_role("button", name="Event details").click()
        expect(page.get_by_role("dialog", name="Observation details")).to_contain_text(
            "event"
        )
        page.keyboard.press("Escape")
        check("activity timeline, details, scoped filters and server pagination")
        visit("apps-urls", "Apps & URLs")
        expect(page.locator("tbody")).to_contain_text("fixture.example")
        page.get_by_label("Sort current page").select_option("duration")
        page.get_by_role("button", name="Observation records", exact=True).click()
        page.get_by_label("Record type", exact=True).select_option("domain")
        page.get_by_label("Search identity", exact=True).fill("fixture.example")
        with page.expect_response(
            lambda response: (
                "/monitoring/usage/directory?" in response.url
                and "kind=domain" in response.url
                and "q=fixture.example" in response.url
            )
        ):
            page.get_by_role("button", name="Apply filters").click()
        expect(page.locator("tbody")).to_contain_text("fixture.example")
        assert any(
            c[1] == "/monitoring/usage/directory"
            and c[2].get("kind") == ["domain"]
            and c[2].get("q") == ["fixture.example"]
            for c in f.calls
        )
        page.get_by_role("button", name="Export CSV", exact=True).click()
        with page.expect_download() as download:
            page.get_by_role("button", name="Confirm CSV export").click()
        assert download.value.suggested_filename.endswith(".csv")
        check(
            "application/domain aggregates, exact filters, current-page sorting and audited CSV"
        )
        visit("productivity", "Productivity")
        expect(
            page.get_by_text("No verified work denominator", exact=True)
        ).to_be_visible()
        expect(page.get_by_role("meter")).to_have_count(3)
        page.get_by_role("button", name="Classification rules", exact=True).click()
        expect(
            page.get_by_role("heading", name="No categories match these filters.")
        ).to_be_visible()
        check(
            "real aggregate visualizations, unavailable employee scores and preserved rule editor"
        )
        visit("usb-events", "USB Events")
        expect(page.locator("tbody")).to_contain_text("[redacted]")
        expect(page.locator("tbody")).to_contain_text("attached")
        check("root-only USB directory masks identifiers")
        visit("screenshots", "Screenshots")
        expect(page.get_by_role("button", name="View stored image")).to_be_visible()
        f.media_ttl = 2
        page.get_by_role("button", name="View stored image").click()
        viewer = page.get_by_role("dialog", name="Stored screenshot", exact=True)
        expect(viewer.get_by_role("img")).to_be_visible()
        expect(viewer.get_by_role("img")).to_have_count(0, timeout=6000)
        assert page.evaluate("window.__revoked.length") >= 1
        page.keyboard.press("Escape")
        f.media_ttl = 300
        page.get_by_role("button", name="View stored image").click()
        expect(page.get_by_role("dialog").get_by_role("img")).to_be_visible()
        page.keyboard.press("Escape")
        assert page.evaluate("window.__revoked.length") >= 2
        page.get_by_role("button", name="View stored image").click()
        expect(page.get_by_role("dialog").get_by_role("img")).to_be_visible()
        page.evaluate(
            "window.dispatchEvent(new CustomEvent('lingaasys-session-change', {detail:'logout'}))"
        )
        expect(page.get_by_role("dialog").get_by_role("img")).to_have_count(0)
        assert page.evaluate("window.__revoked.length") >= 3
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Delete stored image", exact=True).click()
        page.get_by_role("button", name="Confirm deletion").click()
        expect(
            page.get_by_role("heading", name="No recorded observations in this range")
        ).to_be_visible()
        check(
            "object-bound image view, expiry/close Blob revocation and confirmed deletion"
        )
        visit("live-view", "Live View")
        page.get_by_label("Select device", exact=True).select_option(DEV)
        page.get_by_label("Session purpose", exact=True).fill(
            "Authorized isolated session request"
        )
        page.get_by_role("checkbox").check()
        page.get_by_role("button", name="Request session", exact=True).click()
        expect(page.get_by_text("pending_consent", exact=True)).to_be_visible()
        page.get_by_role("button", name="Approve request", exact=True).click()
        page.get_by_role("button", name="Confirm approval", exact=True).click()
        expect(
            page.get_by_text(
                "Approved — endpoint consent still unavailable", exact=True
            )
        ).to_be_visible()
        assert page.locator("video,canvas,iframe").count() == 0
        page.get_by_role("button", name="Withdraw consent", exact=True).click()
        page.get_by_role("button", name="Confirm withdrawal", exact=True).click()
        expect(page.get_by_text("denied", exact=True)).to_be_visible()
        # Independent fixture requests exercise expiry and termination paths.
        page.get_by_label("Session purpose", exact=True).fill(
            "Second authorized fixture request"
        )
        page.get_by_role("button", name="Request session", exact=True).click()
        expect(page.get_by_text("pending_consent", exact=True)).to_be_visible()
        f.live["expires_at"] = stamp(-1)
        page.get_by_role("button", name="Refresh session status").click()
        expect(page.get_by_text("expired", exact=True)).to_be_visible()
        page.get_by_label("Session purpose", exact=True).fill(
            "Third authorized fixture request"
        )
        page.get_by_role("button", name="Request session", exact=True).click()
        page.get_by_role("button", name="End session", exact=True).click()
        page.get_by_role("button", name="Confirm termination", exact=True).click()
        expect(page.get_by_text("ended", exact=True)).to_be_visible()
        check(
            "Live View request, approval, denial, expiry and termination without streaming"
        )
        # Availability/API failures must not be interpreted as zero observations.
        for status, code, text in [
            (409, "migration_required", "approved database migration"),
            (403, "forbidden", "restricted"),
            (404, "not_found", "unavailable"),
            (422, "validation_error", "Isolated request rejected"),
            (503, "service_unavailable", "temporarily unavailable"),
        ]:
            f.failures["/monitoring/capabilities"] = (status, code)
            visit("activity", "Activity")
            expect(page.get_by_role("alert")).to_contain_text(text)
        f.failures.clear()
        f.failures["/monitoring/access-grants"] = (403, "fresh_mfa_required")
        visit("usb-events", "USB Events")
        expect(page.get_by_role("alert")).to_contain_text("sign in with MFA")
        f.failures.clear()
        check(
            "migration/permission/not-found/validation/service errors and fresh-MFA guidance"
        )
        # Responsive visual proof contains fixtures only.
        f.image_deleted = False
        for route, title in titles.items():
            visit(route, title)
            if route != "live-view":
                expect(
                    page.get_by_role("button", name="Refresh records")
                ).to_be_enabled()
            for width in (1366, 1024, 390):
                page.set_viewport_size({"width": width, "height": 900})
                page.mouse.move(width - 5, 5)
                page.wait_for_timeout(400)
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth + 1"
                ), f"Overflow: {route} at {width}"
                page.screenshot(
                    path=str(OUTPUT / f"{route}-{width}.png"), full_page=True
                )
            page.set_viewport_size({"width": 1366, "height": 900})
        page.evaluate("document.documentElement.dataset.theme='dark'")
        page.mouse.move(1350, 5)
        page.wait_for_timeout(600)
        page.screenshot(path=str(OUTPUT / "live-view-dark.png"), full_page=True)
        check("seven modules at 1366/1024/390 widths, 100% scale and dark theme")
        for route, title in [
            ("dashboard", "Dashboard"),
            ("devices", "Devices"),
            ("employees", "Employees"),
            ("departments", "Departments"),
            ("user-management", "Users"),
        ]:
            visit(route, title)
        check(
            "existing Dashboard, Devices, Employees, Departments and Users route smoke"
        )
        visit(f"employees/{EMP}/activity", "Fixture employee")
        expect(page.locator(".emp360__timeline-bar")).to_be_visible()
        assert any(
            c[1] == f"/monitoring/employees/{EMP}/activity"
            and c[4].get("x-monitoring-access") == EVENT
            for c in f.calls
        )
        f.disabled = True
        grant_count = len([c for c in f.calls if c[1] == "/monitoring/access-grants"])
        visit(f"employees/{EMP}/activity", "Fixture employee")
        expect(page.get_by_role("alert")).to_contain_text("disabled")
        assert (
            len([c for c in f.calls if c[1] == "/monitoring/access-grants"])
            == grant_count
        )
        f.disabled = False
        check(
            "Employee 360 activity preserves compatible DTO and requires feature/read authorization"
        )
        f.user.update(
            is_super_admin=False,
            roles=["Monitoring viewer"],
            permissions=[
                "attendance:view",
                "activity:view",
                "screenshots:view",
                "devices:view",
                "usb_events:view",
            ],
        )
        visit("attendance", "Attendance")
        expect(page.get_by_role("button", name="Refresh records")).to_be_enabled()
        expect(page.get_by_role("button", name="Add manual attendance")).to_have_count(
            0
        )
        expect(page.get_by_role("button", name="Correct", exact=True)).to_have_count(0)
        expect(page.get_by_role("button", name="Export CSV", exact=True)).to_have_count(
            0
        )
        visit("screenshots", "Screenshots")
        expect(page.get_by_role("button", name="View stored image")).to_be_visible()
        expect(page.get_by_role("button", name="Delete stored image")).to_have_count(0)
        visit("live-view", "Live View")
        expect(
            page.get_by_role("heading", name="Live View management is restricted")
        ).to_be_visible()
        page.goto(BASE + "/#/usb-events")
        expect(
            page.get_by_role("heading", name="Access restricted", exact=True)
        ).to_be_visible()
        check("view-only actions hidden; ordinary USB keys cannot grant root access")
        f.user.update(is_super_admin=True, roles=["Super Admin"], permissions=[])
        f.failures["/monitoring/capabilities"] = (401, "session_expired")
        f.failures["/auth/me"] = (401, "session_expired")
        page.goto(BASE + "/#/activity")
        expect(
            page.get_by_role("heading", name="Sign in to your account", exact=False)
        ).to_be_visible()
        check(
            "401 uses existing authentication expiry flow without submitting credentials"
        )
        assert not any(
            c[1].endswith("/start")
            or c[1] == "/monitoring/observations"
            or c[0] == "POST"
            and c[1] == "/monitoring/screenshots"
            for c in f.calls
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
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"{len(results)} Chrome verification groups passed; no API forwarding or live data access."
    )


if __name__ == "__main__":
    main()

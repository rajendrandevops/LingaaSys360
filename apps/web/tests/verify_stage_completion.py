"""Employee-bound Agent security and Agent Management UI checks using only synthetic API fixtures."""

import json
import threading
from datetime import UTC, datetime, timedelta
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from verify_branding_correction import QuietHandler
from verify_phase4c_browser import DEV, EMP, Fixtures

ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "apps/web"
OUTPUT = WEB / "dist/stage-completion-evidence"
BASE_BUILD = WEB / "dist"


class WorkflowFixtures(Fixtures):
    def __init__(self):
        super().__init__()
        self.signed_in = True
        self.employee_tokens = []
        self.uninstall_grants = []

    def handle(self, route):
        request = route.request
        path = urlparse(request.url).path.removeprefix("/api/v1")
        method = request.method
        if path.startswith(f"/employees/id/{EMP}/agent-") or path.startswith(
            f"/employees/id/{EMP}/devices/"
        ):
            payload = request.post_data_json if request.post_data else None
            self.calls.append((method, path, {}, payload, request.headers))
        if path == f"/devices/{DEV}":
            self.reply(route, self.device)
        elif path == f"/employees/id/{EMP}/agent-enrollments":
            if method == "GET":
                self.reply(route, self.employee_tokens)
            else:
                created_at = datetime.now(UTC)
                item = {
                    "id": "88888888-8888-4888-8888-888888888888",
                    "enrollment_token": "isolated-once-only-enrollment-secret",
                    "expires_at": (created_at + timedelta(minutes=20)).isoformat(),
                    "max_uses": 4,
                    "used_count": 0,
                    "remaining_uses": 4,
                }
                self.employee_tokens = [
                    {k: v for k, v in item.items() if k != "enrollment_token"}
                    | {"created_at": created_at.isoformat(), "status": "active"}
                ]
                self.reply(route, item, 201)
        elif path.startswith(
            f"/employees/id/{EMP}/agent-enrollments/"
        ) and path.endswith("/revoke"):
            self.employee_tokens[0]["status"] = "revoked"
            route.fulfill(status=204, body="")
        elif (
            path == f"/employees/id/{EMP}/devices/{DEV}/agent-uninstall-authorizations"
        ):
            if method == "GET":
                self.reply(route, self.uninstall_grants)
            else:
                created_at = datetime.now(UTC)
                item = {
                    "id": "99999999-9999-4999-8999-999999999999",
                    "authorization_code": "isolated-one-time-removal-code",
                    "expires_at": (created_at + timedelta(minutes=5)).isoformat(),
                    "warning": "Shown once; synthetic fixture only.",
                }
                self.uninstall_grants = [
                    {
                        "id": item["id"],
                        "created_at": created_at.isoformat(),
                        "expires_at": item["expires_at"],
                        "status": "active",
                    }
                ]
                self.reply(route, item, 201)
        elif path.startswith(
            f"/employees/id/{EMP}/devices/{DEV}/agent-uninstall-authorizations/"
        ) and path.endswith("/revoke"):
            self.uninstall_grants[0]["status"] = "revoked"
            route.fulfill(status=204, body="")
        elif path == "/agent-enrollments":
            self.reply(
                route,
                {
                    "enrollment_token": "isolated-replacement-token",
                    "expires_at": "2026-10-24T20:00:00Z",
                    "warning": "Synthetic fixture",
                },
                201,
            )
        elif path == "/agent-artifacts":
            self.reply(route, [])
        else:
            super().handle(route)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(QuietHandler, directory=str(BASE_BUILD))
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    fixture = WorkflowFixtures()
    failures = []
    screenshots = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(
                viewport={"width": 1366, "height": 900}, service_workers="block"
            )

            def intercept(route):
                if urlparse(route.request.url).path.startswith("/api/v1/"):
                    fixture.handle(route)
                elif route.request.url.startswith(base + "/"):
                    route.continue_()
                else:
                    failures.append("external request blocked")
                    route.abort()

            context.route("**/*", intercept)
            page = context.new_page()
            page.on(
                "pageerror", lambda _error: failures.append("browser runtime error")
            )
            page.on("dialog", lambda dialog: dialog.accept())

            for width in (1366, 1024, 390):
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(
                    base
                    + f"/#/employees/{EMP}/agent?department=22222222-2222-4222-8222-222222222222&device={DEV}"
                )
                expect(
                    page.get_by_role("region", name="Selected endpoint security")
                ).to_be_visible()
                expect(
                    page.get_by_role(
                        "region", name="Selected endpoint security"
                    ).get_by_text("fixture-workstation", exact=True)
                ).to_be_visible()
                expect(
                    page.get_by_role(
                        "button", name="Generate Employee Enrollment Credential"
                    )
                ).to_be_visible()
                page.get_by_role(
                    "button", name="Generate Employee Enrollment Credential"
                ).click()
                expect(
                    page.get_by_label("One-time employee enrollment credential")
                ).to_have_value("isolated-once-only-enrollment-secret")
                expect(page.get_by_text("4 permitted use(s)")).to_be_visible()
                expect(
                    page.get_by_text("active · 0/4 uses · 4 remaining", exact=False)
                ).to_be_visible()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth + 1"
                )
                shot = OUTPUT / f"employee-agent-enrollment-{width}.png"
                page.screenshot(path=str(shot), full_page=True, animations="disabled")
                screenshots.append(str(shot))

            page.get_by_role(
                "button", name="Issue Endpoint Removal Authorization"
            ).click()
            expect(
                page.get_by_label("One-time endpoint removal authorization")
            ).to_have_value("isolated-one-time-removal-code")
            expect(
                page.get_by_text(
                    "current MSI/Apps & Features uninstall path does not redeem this authorization",
                    exact=False,
                )
            ).to_be_visible()
            assert any(
                call[0] == "POST"
                and call[1]
                == f"/employees/id/{EMP}/devices/{DEV}/agent-uninstall-authorizations"
                for call in fixture.calls
            ), fixture.calls

            for width in (1366, 1024, 390):
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(base + "/#/agent-management")
                expect(
                    page.get_by_role(
                        "heading", name="Agent Inventory & Reported Versions"
                    )
                ).to_be_visible()
                expect(
                    page.get_by_role(
                        "button", name="Generate Enrollment Token", exact=True
                    )
                ).to_have_count(0)
                expect(
                    page.get_by_role("button", name="Authorize replacement", exact=True)
                ).to_have_count(0)
                expect(
                    page.get_by_role("columnheader", name="Workspace")
                ).to_be_visible()
                employee_link = page.get_by_role("link", name="Employee 360 security")
                expect(employee_link).to_be_visible()
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth + 1"
                )
                shot = OUTPUT / f"agent-management-{width}.png"
                page.screenshot(path=str(shot), full_page=True, animations="disabled")
                screenshots.append(str(shot))
                directory_reads_before_dashboard = sum(
                    call[0] == "GET" and call[1] == "/devices/directory"
                    for call in fixture.calls
                )
                page.goto(base + "/#/dashboard")
                expect(page.get_by_text("Managed Devices", exact=True)).to_be_visible()
                expect(
                    page.get_by_role("heading", name="Device Quick Access", exact=True)
                ).to_have_count(0)
                assert (
                    sum(
                        call[0] == "GET" and call[1] == "/devices/directory"
                        for call in fixture.calls
                    )
                    == directory_reads_before_dashboard
                )
                assert page.evaluate(
                    "document.documentElement.scrollWidth <= innerWidth + 1"
                )
                shot = OUTPUT / f"dashboard-{width}.png"
                page.screenshot(path=str(shot), full_page=True, animations="disabled")
                screenshots.append(str(shot))

            assert not failures, failures
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    result = {
        "screenshots": screenshots,
        "browser_errors": failures,
        "api_calls": len(fixture.calls),
        "employee_token_issuance": len(fixture.employee_tokens),
        "uninstall_grants": len(fixture.uninstall_grants),
    }
    (OUTPUT / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

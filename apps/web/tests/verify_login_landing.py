"""Isolated Chrome routing checks; every API response is a synthetic fixture."""

import json
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from verify_branding_correction import ROOT, QuietHandler
from verify_enterprise_visuals import VisualFixtures


class LoginFixtures(VisualFixtures):
    def handle(self, route):
        path = urlparse(route.request.url).path.removeprefix("/api/v1")
        if path == "/auth/login":
            self.reply(
                route,
                {
                    "authentication_state": "second_factor_required",
                    "pending_token": "isolated-routing-challenge",
                    "method": "totp",
                    "expires_in_seconds": 300,
                    "user": self.user,
                },
            )
        elif path == "/auth/challenge/verify":
            self.signed_in = True
            self.reply(
                route,
                {
                    "authentication_state": "authenticated",
                    "access_token": "isolated-routing-session",
                    "user": self.user,
                },
            )
        elif path == "/auth/logout":
            self.signed_in = False
            route.fulfill(status=204)
        else:
            super().handle(route)


BUILD = ROOT / "dist/four-groups-build"
OUTPUT = ROOT / "dist/four-groups/routing"


def main():
    output = OUTPUT
    output.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        partial(QuietHandler, directory=str(BUILD)),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    checks, errors = [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            fixture = LoginFixtures()
            context = browser.new_context(
                viewport={"width": 1366, "height": 900}, service_workers="block"
            )

            def handle(route):
                if urlparse(route.request.url).path.startswith("/api/v1/"):
                    fixture.handle(route)
                elif route.request.url.startswith(base + "/"):
                    route.continue_()
                else:
                    route.abort()
                    errors.append("External request blocked")

            context.route("**/*", handle)
            page = context.new_page()
            page.on("pageerror", lambda _: errors.append("Runtime exception"))

            def login(destination="dashboard"):
                expect(
                    page.get_by_role("heading", name="Sign in to your account")
                ).to_be_visible()
                page.get_by_label("Username or email", exact=True).fill(
                    "isolated-routing"
                )
                page.get_by_label("Password", exact=True).fill("synthetic-only")
                page.get_by_role("button", name="Sign in securely").click()
                expect(
                    page.get_by_role("heading", name="Verify your identity")
                ).to_be_visible()
                page.get_by_label("Six-digit code", exact=True).fill("000000")
                page.get_by_role("button", name="Verify and continue").click()
                expect(page).to_have_url(base + "/#/" + destination)
                expect(page.locator(".workspace")).to_be_visible()

            def logout():
                page.get_by_role("button", name="Account menu").click()
                page.get_by_role("button", name="Sign Out", exact=True).click()
                expect(page).to_have_url(base + "/#/login")

            page.goto(base + "/#/login")
            page.evaluate(
                "sessionStorage.setItem('lingaasys-return-route', '#/reports')"
            )
            login()
            checks.append(
                "Fresh password/MFA completion ignores stale Reports route and opens Dashboard"
            )
            for prior in ("reports", "devices"):
                page.goto(base + "/#/" + prior)
                expect(page.locator(".workspace")).to_be_visible()
                logout()
                login()
                checks.append(prior + " logout/password/MFA returns Dashboard")
            page.goto(base + "/#/reports")
            page.reload()
            expect(
                page.get_by_role("heading", name="Reports", exact=True)
            ).to_be_visible()
            checks.append("Authenticated refresh preserves Reports")
            fixture.signed_in = False
            page.goto(base + "/#/devices")
            page.reload()
            login("devices")
            checks.append(
                "Explicit unauthenticated Devices deep link restored after MFA"
            )
            logout()
            page.evaluate(
                "sessionStorage.setItem('lingaasys-return-route', '#/usb-events'); sessionStorage.setItem('lingaasys-return-intent', JSON.stringify({route:'#/usb-events',reason:'expired',createdAt:Date.now()}))"
            )
            fixture.user["is_super_admin"] = False
            fixture.user["permissions"] = ["dashboard:view"]
            login()
            checks.append("Unauthorized remembered route falls back to Dashboard")
            logout()
            page.evaluate(
                "sessionStorage.setItem('lingaasys-return-route', '#/reports'); sessionStorage.setItem('lingaasys-return-intent', JSON.stringify({route:'#/reports',reason:'expired',createdAt:Date.now()}))"
            )
            fixture.user["is_super_admin"] = True
            login("reports")
            checks.append(
                "Fresh session-expiry intent is restored after MFA and permission check"
            )
            page.screenshot(path=str(output / "restored-reports.png"), full_page=True)
            logout()
            page.evaluate(
                "sessionStorage.setItem('lingaasys-return-route', '#/reports'); sessionStorage.setItem('lingaasys-return-intent', JSON.stringify({route:'#/reports',reason:'deep-link',createdAt:Date.now()}))"
            )
            page.get_by_label("Username or email").fill("synthetic-admin")
            page.get_by_label("Password", exact=True).fill("synthetic-only")
            page.get_by_role("button", name="Sign in securely").click()
            page.get_by_role("link", name="Sign in with another account").click()
            login()
            checks.append("Switching account clears the previous return intent")
            assert not errors and not fixture.unknown
            browser.close()
        (output / "results.json").write_text(
            json.dumps(
                {
                    "checks": checks,
                    "errors": errors,
                    "scope": "synthetic API fixtures; backend MFA separately tested",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"{len(checks)} isolated Chrome login routing groups passed")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


if __name__ == "__main__":
    main()

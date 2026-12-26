"""Original branding and MFA rendering in isolated Chrome; all API calls intercepted."""

import json
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from verify_enterprise_visuals import BASE, VisualFixtures

OUTPUT = Path(__file__).resolve().parents[1] / "dist/branding-visuals"


class BrandingFixtures(VisualFixtures):
    def handle(self, route):
        path = urlparse(route.request.url).path.removeprefix("/api/v1")
        if path == "/auth/login":
            self.reply(
                route,
                {
                    "access_token": None,
                    "authentication_state": "second_factor_required",
                    "requires_second_factor": True,
                    "pending_token": "synthetic-branding-challenge",
                    "method": "totp",
                    "expires_in_seconds": 300,
                    "user": self.user,
                },
            )
        elif path in {"/auth/challenge/verify", "/auth/challenge/totp/verify"}:
            self.reply(
                route,
                status=422,
                error={
                    "code": "invalid_verification_code",
                    "message": "The verification code is incorrect.",
                },
            )
        else:
            super().handle(route)


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    fixture = BrandingFixtures()
    captures, errors, unexpected_console = [], [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            device_scale_factor=1, reduced_motion="reduce", service_workers="block"
        )

        # Public Vite resources only; never forward API calls or external requests.
        def route_request(route):
            if "/api/v1/" in urlparse(route.request.url).path:
                fixture.handle(route)
            elif route.request.url.startswith(BASE + "/"):
                route.continue_()
            else:
                errors.append("External resource blocked")
                route.abort()

        context.route("**/*", route_request)
        page = context.new_page()
        page.on("pageerror", lambda _: errors.append("Browser runtime exception"))
        page.on(
            "console",
            lambda message: (
                unexpected_console.append(message.text)
                if message.type == "error"
                and not any(code in message.text for code in ("401", "422"))
                else None
            ),
        )
        page.set_default_timeout(12000)

        def capture(name):
            images = page.locator(".brand-logo:visible > img")
            assert images.count() >= 1
            for img in images.all():
                expect(img).to_have_attribute("src", "/brand/lingaasys-infinity.png")
                expect(img).to_have_attribute(
                    "alt", "LingaaSys∞ — CREATING SYSTEMS FOR HUMANITY"
                )
                expect(img).to_have_js_property("naturalWidth", 2172)
                assert img.evaluate("el => el.complete && el.naturalHeight === 724")
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth + 1"
            ), name
            page.screenshot(path=str(OUTPUT / (name + ".png")), full_page=True)
            captures.append(name)

        for width in (1366, 1024, 390):
            page.set_viewport_size({"width": width, "height": 900})
            fixture.signed_in = False
            page.goto(BASE + "/#/login")
            expect(
                page.get_by_role("heading", name="Sign in to your account")
            ).to_be_visible()
            assert page.locator(".auth-story .brand-logo").count() == 0
            assert page.locator(".auth-card .brand-logo").count() == 1
            assert (
                page.locator(".auth-brand").evaluate(
                    "el => getComputedStyle(el).backgroundColor"
                )
                == "rgba(0, 0, 0, 0)"
            )
            assert (
                page.locator(".auth-card .brand-logo").evaluate(
                    "el => getComputedStyle(el).mixBlendMode"
                )
                == "normal"
            )
            capture(f"login-{width}")
            # Only synthetic values reach the intercepted fixture endpoint.
            page.get_by_label("Username or email", exact=True).fill(
                "isolated-branding-fixture"
            )
            page.get_by_label("Password", exact=True).fill("synthetic-only")
            page.get_by_role("button", name="Sign in securely", exact=True).click()
            expect(
                page.get_by_role("heading", name="Verify your identity")
            ).to_be_visible()
            capture(f"mfa-{width}")
            page.get_by_label("Six-digit code", exact=True).fill("000000")
            page.get_by_role("button", name="Verify and continue").click()
            expect(page.get_by_role("alert")).to_contain_text(
                "The verification code is incorrect."
            )
            capture(f"mfa-error-{width}")
            page.get_by_role("button", name="Use a recovery code").click()
            expect(page.get_by_label("Recovery code", exact=True)).to_be_visible()
            capture(f"recovery-{width}")
            # No recovery code is filled or submitted.
            fixture.signed_in = True
            page.goto(BASE + "/#/dashboard")
            expect(page.locator(".ops-metrics--dashboard")).to_be_visible()
            if width < 800:
                page.get_by_role("button", name="Open menu", exact=True).click()
            else:
                page.locator(".sidebar").hover()
            expect(page.locator(".sidebar__logo-full")).to_be_visible()
            capture(f"sidebar-expanded-{width}")
            if width >= 800:
                button = page.get_by_role("button", name="Unpin sidebar", exact=True)
                if button.count():
                    button.click()
                # The unpinned sidebar overlays the heading while hovered.
                # Move focus and pointer to an unobscured workspace location.
                page.mouse.click(width - 20, 100)
                page.mouse.move(width - 10, 850)
                expect(page.locator(".sidebar__logo-symbol")).to_be_visible()
                expect(page.locator(".sidebar__logo-full")).not_to_be_visible()
                capture(f"sidebar-collapsed-{width}")
                page.locator(".sidebar__logo-symbol").screenshot(
                    path=str(OUTPUT / f"symbol-{width}.png")
                )
        assert not errors, errors
        assert not unexpected_console, unexpected_console
        assert not fixture.unknown, fixture.unknown
        browser.close()
    (OUTPUT / "results.json").write_text(
        json.dumps(
            {
                "captures": captures,
                "runtime_errors": errors,
                "unexpected_console": unexpected_console,
                "viewports": [1366, 1024, 390],
                "scale": 1,
                "scope": "synthetic API only; no live credentials or records; recovery codes never submitted",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{len(captures)} original-logo/MFA/sidebar captures passed")


if __name__ == "__main__":
    main()

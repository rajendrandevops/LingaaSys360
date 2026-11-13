"""Private-build Chrome verification; no live API or database requests."""

import json
import sys
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from verify_branding_correction import QuietHandler
from verify_enterprise_visuals import VisualFixtures

WEB = Path(__file__).resolve().parents[1]
BUILD = WEB / "dist/login-security-build"
OUTPUT = WEB / "dist/login-security"


class SecurityFixtures(VisualFixtures):
    def __init__(self):
        super().__init__()
        self.signed_in = True
        self.user.update(is_super_admin=True, two_factor_required=True)
        self.enabled = False
        self.unavailable = False
        self.status = "enabled"
        self.security_calls = []

    def handle(self, route):
        path = urlparse(route.request.url).path.removeprefix("/api/v1")
        if path in {
            "/auth/totp/status",
            "/auth/two-factor/methods",
            "/settings/security",
        }:
            self.security_calls.append((route.request.method, path))
            if path == "/auth/totp/status":
                self.reply(route, {"status": self.status, "verified_at": None})
            elif path == "/settings/security":
                self.reply(
                    route, {"session_timeout_minutes": 15, "password_expiry_days": 90}
                )
            elif self.unavailable:
                self.reply(
                    route,
                    status=503,
                    error={"code": "unavailable", "message": "Fixture unavailable"},
                )
            else:
                self.reply(route, {"totp": True, "webauthn": self.enabled})
        elif path == "/auth/totp/start":
            self.security_calls.append((route.request.method, path))
            self.reply(
                route,
                status=403,
                error={
                    "code": "fresh_mfa_required",
                    "message": "Sign in again with MFA before changing security settings.",
                },
            )
        else:
            super().handle(route)


def security(base, *, before=False):
    folder = OUTPUT / ("security-before" if before else "security")
    folder.mkdir(parents=True, exist_ok=True)
    checks, captures, errors, typography = [], [], [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            device_scale_factor=1, reduced_motion="reduce", service_workers="block"
        )
        fixture = SecurityFixtures()

        def handle(route):
            if urlparse(route.request.url).path.startswith("/api/v1/"):
                fixture.handle(route)
            elif route.request.url.startswith(base + "/"):
                route.continue_()
            else:
                errors.append("External request blocked")
                route.abort()

        context.route("**/*", handle)
        page = context.new_page()
        page.on("pageerror", lambda _: errors.append("Runtime exception"))

        def visit():
            page.goto(base + "/#/settings?section=security")
            page.reload()
            expect(
                page.get_by_role(
                    "heading", name="Two-Factor Authentication", exact=True
                )
            ).to_be_visible()

        def capture(name):
            page.wait_for_function(
                "document.documentElement.scrollWidth <= innerWidth + 1"
            )
            page.screenshot(
                path=str(folder / (name + ".png")),
                full_page=True,
                animations="disabled",
            )
            captures.append(name)

        for width in (1366, 1024, 390):
            page.set_viewport_size({"width": width, "height": 900})
            visit()
            if not before:
                expect(
                    page.get_by_text("Required for Super Admin", exact=False)
                ).to_be_visible()
                expect(
                    page.get_by_role(
                        "button", name="Disable Authenticator App", exact=True
                    )
                ).to_have_count(0)
                expect(
                    page.get_by_role("group", name="Authenticator App", exact=True)
                ).to_have_count(1)
                expect(
                    page.get_by_text("Disabled by rollout configuration.", exact=False)
                ).to_be_visible()
                expect(
                    page.get_by_role("button", name="Switch to passkey", exact=True)
                ).to_have_count(0)
                page.get_by_role(
                    "button", name="Replace authenticator", exact=True
                ).focus()
                expect(
                    page.get_by_role("button", name="Replace authenticator", exact=True)
                ).to_be_focused()
                checks.append(
                    f"{width}: mandatory MFA explanation, one TOTP panel, gated passkeys, keyboard focus, no overflow"
                )
            capture(f"security-{width}")
            typography.append(
                page.locator(".product-form").first.evaluate("""el => ({
                width: innerWidth, dpr: devicePixelRatio, zoom: visualViewport.scale,
                font: getComputedStyle(el).fontFamily, loaded: document.fonts.status,
                ancestors: Array.from((function*(){for(let n=el;n;n=n.parentElement)yield n})()).map(n => ({
                    tag: n.tagName, transform: getComputedStyle(n).transform,
                    filter: getComputedStyle(n).filter, zoom: getComputedStyle(n).zoom,
                    shadow: getComputedStyle(n).textShadow
                }))})""")
            )
        if not before:
            fixture.user.update(is_super_admin=False, two_factor_required=True)
            visit()
            expect(
                page.get_by_text("Required by account policy", exact=False)
            ).to_be_visible()
            expect(
                page.get_by_role("button", name="Disable Authenticator App", exact=True)
            ).to_have_count(0)
            checks.append("Ordinary policy-protected account cannot disable MFA")
            fixture.user.update(two_factor_required=False)
            visit()
            page.get_by_role(
                "button", name="Disable Authenticator App", exact=True
            ).click()
            expect(page.get_by_label("Current code", exact=True)).to_be_visible()
            page.get_by_role("button", name="Cancel", exact=True).click()
            checks.append(
                "Optional MFA keeps existing code-confirmation flow; canceled without submission"
            )
            fixture.user.update(is_super_admin=True, two_factor_required=True)
            visit()
            page.get_by_role("button", name="Replace authenticator", exact=True).click()
            expect(
                page.get_by_text("Sign in again with MFA", exact=False).first
            ).to_be_visible()
            checks.append(
                "Stale-auth replacement error remains visible; no recovery bypass"
            )
            fixture.unavailable = True
            visit()
            expect(
                page.get_by_role("button", name="Retry availability check")
            ).to_be_visible()
            fixture.unavailable = False
            page.get_by_role("button", name="Retry availability check").click()
            expect(
                page.get_by_text("Disabled by rollout configuration.", exact=False)
            ).to_be_visible()
            checks.append(
                "Capability failure distinguished from disabled rollout; retry works"
            )
            fixture.enabled = True
            visit()
            expect(
                page.get_by_role("button", name="Switch to passkey", exact=True)
            ).to_be_visible()
            expect(
                page.get_by_label("Current authenticator or unused recovery code")
            ).to_be_visible()
            checks.append("Enabled alternative requires current-factor proof")
            fixture.user["two_factor_method"] = "webauthn"
            fixture.status = "disabled"
            visit()
            expect(
                page.get_by_role(
                    "heading", name="Current method: Passkey / Security Key"
                )
            ).to_be_visible()
            expect(
                page.get_by_role("button", name="Replace authenticator", exact=True)
            ).to_have_count(0)
            expect(
                page.get_by_role("button", name="Switch to Authenticator App")
            ).to_be_visible()
            capture("passkey-current-390")
            checks.append(
                "Passkey primary is correctly labeled; no competing direct TOTP setup"
            )
            fixture.enabled = False
            visit()
            expect(
                page.get_by_text("Passkey sign-in is unavailable", exact=False)
            ).to_be_visible()
            checks.append(
                "Active passkey with disabled rollout fails closed with recovery guidance"
            )
            fixture.user["two_factor_method"] = None
            fixture.status = "not_configured"
            fixture.enabled = True
            visit()
            expect(
                page.get_by_role("button", name="Enable Authenticator App")
            ).to_be_visible()
            expect(
                page.get_by_role("button", name="Switch to passkey", exact=True)
            ).to_have_count(0)
            checks.append(
                "Unconfigured account must verify initial TOTP before method switching"
            )
        assert not errors and not fixture.unknown, (errors, fixture.unknown)
        browser.close()
    (folder / "results.json").write_text(
        json.dumps(
            {
                "checks": checks,
                "captures": captures,
                "typography": typography,
                "errors": errors,
                "security_requests": fixture.security_calls,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"Security: {len(checks)} checks, {len(captures)} screenshots; isolated synthetic APIs"
    )


def main():
    mode = sys.argv[1]
    build = WEB / "dist/four-groups-build" if mode == "before" else BUILD
    if mode in {"routing", "passkeys", "pdf"}:
        module = __import__(
            {
                "routing": "verify_login_landing",
                "passkeys": "verify_passkey_integration",
                "pdf": "verify_pdf_integration",
            }[mode]
        )
        module.BUILD, module.OUTPUT = BUILD, OUTPUT / mode
        module.main()
        return
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(QuietHandler, directory=str(build))
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        if mode == "quality":
            quality(base)
        elif mode in {"security", "before"}:
            security(base, before=mode == "before")
        else:
            module = __import__(
                {
                    "branding": "verify_branding_visuals",
                    "routes": "verify_premium_integration",
                    "contrast": "verify_enterprise_visuals",
                }[mode]
            )
            module.BASE, module.OUTPUT = base, OUTPUT / mode
            if mode == "contrast":
                # The inherited fixture's static-resource allowlist uses its
                # defining module's origin, not the verifier's copied constant.
                import verify_phase4c_browser

                verify_phase4c_browser.BASE = base
            module.main()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def quality(base):
    """Inspect actual computed rendering, keyboard behavior and reduced motion."""
    folder = OUTPUT / "quality"
    folder.mkdir(parents=True, exist_ok=True)
    metrics = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        for scale in (1, 1.25):
            context = browser.new_context(
                device_scale_factor=scale, service_workers="block"
            )
            fixture = VisualFixtures()

            def handle(route, *, fixture=fixture):
                if urlparse(route.request.url).path.startswith("/api/v1/"):
                    fixture.handle(route)
                elif route.request.url.startswith(base + "/"):
                    route.continue_()
                else:
                    route.abort()
                    fixture.unknown.append("Blocked external request")

            context.route("**/*", handle)
            page = context.new_page()
            for width in (1366, 1024, 390):
                page.set_viewport_size({"width": width, "height": 900})
                page.goto(base + "/#/login")
                page.reload()
                username = page.get_by_label("Username or email", exact=True)
                password = page.get_by_label("Password", exact=True)
                expect(username).to_be_focused()
                expect(password).to_have_attribute("autocomplete", "current-password")
                expect(
                    page.get_by_role("heading", name="Sign in to your account")
                ).to_have_class("sr-only")
                expect(page.get_by_text("Welcome back", exact=True)).to_have_count(0)
                expect(
                    page.get_by_text(
                        "Sign in to the LingaaSys360 administration console.",
                        exact=True,
                    )
                ).to_have_count(0)
                page.keyboard.press("Tab")
                expect(password).to_be_focused()
                page.keyboard.press("Tab")
                expect(
                    page.get_by_role("button", name="Show password", exact=True)
                ).to_be_focused()
                page.keyboard.press("Enter")
                expect(password).to_have_attribute("type", "text")
                page.keyboard.press("Enter")
                expect(password).to_have_attribute("type", "password")
                page.wait_for_timeout(650)
                metric = page.locator(".auth-card label").first.evaluate("""el => {
                    const ancestors=[];
                    for(let n=el;n;n=n.parentElement){const s=getComputedStyle(n);ancestors.push({transform:s.transform,filter:s.filter,textShadow:s.textShadow,zoom:s.zoom});}
                    return {width:innerWidth,dpr:devicePixelRatio,viewportScale:visualViewport.scale,font:getComputedStyle(el).fontFamily,fontSize:getComputedStyle(el).fontSize,fontsLoaded:document.fonts.status,ancestors,
                    animation:getComputedStyle(document.querySelector('.auth-ambient span')).animationDuration,
                    brandAnimation:getComputedStyle(document.querySelector('.auth-brand')).animationName,
                    overflow:document.documentElement.scrollWidth>innerWidth+1};} """)
                (folder / "last-rendering-metrics.json").write_text(
                    json.dumps(metric, indent=2), encoding="utf-8"
                )
                assert not metric["overflow"] and metric["viewportScale"] == 1
                assert (
                    metric["fontsLoaded"] == "loaded"
                    and metric["brandAnimation"] == "none"
                )
                assert all(
                    a["transform"] == "none"
                    and a["filter"] == "none"
                    and a["textShadow"] == "none"
                    and a["zoom"] == "1"
                    for a in metric["ancestors"]
                )
                page.emulate_media(reduced_motion="reduce")
                assert (
                    page.locator(".auth-ambient span").first.evaluate(
                        "el=>getComputedStyle(el).animationName"
                    )
                    == "none"
                )
                page.screenshot(
                    path=str(folder / f"login-{width}-dpr-{scale}.png"),
                    full_page=True,
                    animations="disabled",
                )
                page.emulate_media(reduced_motion="no-preference")
                metrics.append(metric)
            assert not fixture.unknown, fixture.unknown
            context.close()
        browser.close()
    (folder / "results.json").write_text(
        json.dumps(metrics, indent=2), encoding="utf-8"
    )
    print(
        f"{len(metrics)} rendering/keyboard/motion checks passed at 100% zoom, DPR 1 and 1.25"
    )


if __name__ == "__main__":
    main()

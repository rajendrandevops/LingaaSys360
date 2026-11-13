"""Chrome visual checks using only an in-memory FastAPI backend.

Snapshots mask input values, QR codes and recovery codes. No live API traffic,
credentials, traces or browser console contents are recorded.
"""

import argparse
import json
import socket
import sys
import threading
import time
import traceback
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api/tests"))
sys.path.insert(0, str(ROOT / "apps/api"))
import conftest  # Installs the in-memory-only SQLAlchemy guard before app imports.
from app.core.security import reveal_secret
from app.domains.auth.service import _totp_code
from app.models.entities import TotpEnrollment
from sqlalchemy import select


def main(stage):
    output = ROOT / "dist/ui-phase0" / stage
    output.mkdir(parents=True, exist_ok=True)
    fixture = conftest.api.__wrapped__()
    client, sessions = next(fixture)
    listener = socket.socket()
    server = thread = None
    metrics = []
    try:
        assert (
            client.post(
                "/api/v1/bootstrap",
                json={
                    "username": "visual-fixture",
                    "display_name": "Visual Fixture",
                    "password": "CorrectHorse!2345",
                    "confirm_password": "CorrectHorse!2345",
                },
            ).status_code
            == 201
        )
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        target = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(client.app, log_level="critical", access_log=False)
        )
        thread = threading.Thread(
            target=lambda: server.run(sockets=[listener]), daemon=True
        )
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started:
            assert time.monotonic() < deadline
            time.sleep(0.05)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(
                viewport={"width": 1366, "height": 900}, device_scale_factor=1
            )

            def fixture_api(route):
                suffix = route.request.url.split("/api/v1/", 1)[1]
                response = route.fetch(url=target + "/api/v1/" + suffix)
                route.fulfill(response=response)

            context.route("**/api/v1/**", fixture_api)
            page = context.new_page()
            page.set_default_timeout(10000)

            def capture(name, widths=(1366, 390)):
                for width in widths:
                    page.set_viewport_size({"width": width, "height": 900})
                    page.wait_for_timeout(200)
                    data = page.evaluate("""() => ({
                        width: innerWidth, dpr: devicePixelRatio, viewportScale: visualViewport.scale,
                        documentWidth: document.documentElement.scrollWidth,
                        fontsLoaded: document.fonts.status,
                        elements: ['.auth-card', '.auth-card h1', '.auth-card label', '.auth-card input', '.auth-card .ops-primary'].map(selector => {
                            const node = document.querySelector(selector); if (!node) return null;
                            const s = getComputedStyle(node);
                            return {selector, font: s.fontFamily, size: s.fontSize, weight: s.fontWeight,
                                color: s.color, background: s.backgroundColor, transform: s.transform,
                                filter: s.filter, backdrop: s.backdropFilter, opacity: s.opacity, zoom: s.zoom};
                        }).filter(Boolean)
                    })""")
                    if stage == "after":
                        assert data["documentWidth"] <= width
                        assert data["viewportScale"] == 1
                    metrics.append({"screen": name, **data})
                    page.screenshot(
                        path=str(output / f"{name}-{width}.png"),
                        full_page=True,
                        mask=[
                            page.locator("input"),
                            page.locator(".auth-qr"),
                            page.locator(".auth-recovery code"),
                        ],
                    )
                page.set_viewport_size({"width": 1366, "height": 900})

            def login():
                page.goto("http://127.0.0.1:5173/#/login")
                page.get_by_label("Username or email", exact=True).fill(
                    "visual-fixture"
                )
                page.get_by_label("Password", exact=True).fill("CorrectHorse!2345")
                page.get_by_role("button", name="Sign in securely", exact=True).click()

            page.goto("http://127.0.0.1:5173/#/login")
            page.get_by_role("heading", name="Sign in to your account", exact=True).wait_for()
            capture("login", (1366, 1024, 768, 390, 360))
            cdp = context.new_cdp_session(page)
            cdp.send("DOM.enable")
            cdp.send("CSS.enable")
            root = cdp.send("DOM.getDocument")["root"]["nodeId"]
            node = cdp.send(
                "DOM.querySelector", {"nodeId": root, "selector": ".auth-card h1"}
            )["nodeId"]
            fonts = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": node})
            (output / "platform-fonts.json").write_text(
                json.dumps(fonts, indent=2), encoding="utf-8"
            )
            login()
            page.locator(".auth-qr").wait_for()
            capture("enrollment")
            with sessions() as db:
                enrollment = db.scalar(select(TotpEnrollment))
                secret = reveal_secret(enrollment.pending_secret_ciphertext)
            page.get_by_label("Six-digit code", exact=True).fill(
                _totp_code(secret, int(time.time()) // 30)
            )
            page.get_by_role("button", name="Verify and continue", exact=True).click()
            page.get_by_role(
                "heading", name="Save your recovery codes", exact=True
            ).wait_for()
            capture("save-recovery")
            page.get_by_role(
                "button", name="I have saved these codes", exact=True
            ).click()
            page.locator(".product-sidebar").wait_for()
            page.wait_for_load_state("networkidle")
            # Inspect shared typography without editing any page or account state.
            for route in (
                "dashboard",
                "departments",
                "employees",
                "devices",
                "account?section=password",
                "settings?section=security",
            ):
                page.goto("http://127.0.0.1:5173/#/" + route)
                heading = {
                    "dashboard": "Dashboard", "departments": "Departments",
                    "employees": "Employees", "devices": "Devices",
                    "account?section=password": "Account Security",
                    "settings?section=security": "Settings",
                }[route]
                page.get_by_role("heading", level=1, name=heading, exact=True).wait_for()
                if route == "account?section=password":
                    page.get_by_label("Current Password", exact=True).wait_for()
                page.wait_for_load_state("networkidle")
                metrics.append(
                    {
                        "module": route,
                        "typography": page.evaluate(
                            """() => ['h1', '.nav-link', '.ops button', '.product-form label', '.product-form input', '.ops-table th'].flatMap(selector => [...document.querySelectorAll(selector)].slice(0,2).map(n => { const s = getComputedStyle(n); return {selector, tag:n.tagName, font:s.fontFamily, size:s.fontSize, weight:s.fontWeight, transform:s.transform, filter:s.filter}; }))"""
                        ),
                    }
                )
            context.clear_cookies()
            login()
            page.get_by_label("Six-digit code", exact=True).wait_for()
            capture("mfa")
            page.get_by_role("button", name="Use a recovery code", exact=True).click()
            capture("recovery")
            page.get_by_label("Recovery code", exact=True).fill("FFFFFFFF-FFFFFFFF")
            held = []
            page.route(
                "**/api/v1/auth/challenge/verify", lambda route: held.append(route)
            )
            page.get_by_role("button", name="Verify and continue", exact=True).click()
            expect(
                page.get_by_role("button", name="Verifying…", exact=True)
            ).to_be_disabled()
            deadline = time.monotonic() + 5
            while not held and time.monotonic() < deadline:
                page.wait_for_timeout(25)
            assert len(held) == 1
            response = held[0].fetch(url=target + "/api/v1/auth/challenge/verify")
            held[0].fulfill(response=response)
            expect(page.get_by_role("alert")).to_contain_text(
                "verification code is incorrect"
            )
            capture("invalid-code")
            if stage == "after":
                expect(
                    page.get_by_role("heading", name="Verify your identity", exact=True)
                ).to_be_visible()
                expect(
                    page.get_by_role(
                        "link", name="Sign in with another account", exact=True
                    )
                ).to_be_visible()
                assert (
                    "Root administrators" not in page.locator(".auth-card").inner_text()
                )
                # Keyboard reaches every interactive control with visible focus.
                page.get_by_label("Recovery code", exact=True).focus()
                for tag in ("BUTTON", "BUTTON", "A"):
                    page.keyboard.press("Tab")
                    assert page.evaluate("document.activeElement.tagName") == tag
                    assert (
                        page.evaluate(
                            "getComputedStyle(document.activeElement).outlineStyle"
                        )
                        != "none"
                    )
                for width in (360, 390, 768, 1024, 1366):
                    page.set_viewport_size({"width": width, "height": 900})
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth"
                    )
                page.evaluate("document.documentElement.dataset.theme = 'dark'")
                capture("recovery-dark")
                hidpi = browser.new_context(
                    viewport={"width": 390, "height": 844}, device_scale_factor=2
                )
                hidpi.route("**/api/v1/**", fixture_api)
                hi_page = hidpi.new_page()
                hi_page.goto("http://127.0.0.1:5173/#/login")
                hi_page.get_by_role(
                    "heading", name="Sign in to your account", exact=True
                ).wait_for()
                assert hi_page.evaluate("devicePixelRatio") == 2
                assert hi_page.evaluate("visualViewport.scale") == 1
                hi_page.screenshot(
                    path=str(output / "login-390-dpr2.png"),
                    full_page=True,
                    mask=[hi_page.locator("input")],
                )
                hidpi.close()
            browser.close()
    finally:
        if server:
            server.should_exit = True
        if thread:
            thread.join(timeout=10)
        listener.close()
        fixture.close()
    (output / "rendering.json").write_text(
        json.dumps(metrics, indent=2), encoding="utf-8"
    )
    print(
        f"PASS: {stage} auth screenshots/typography and isolated enrollment, password-to-MFA, recovery and invalid-code flows. Live database was not used."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["before", "after"])
    try:
        main(parser.parse_args().stage)
    except Exception as exc:  # noqa: BLE001 -- redact inputs and response secrets
        frames = [
            f for f in traceback.extract_tb(exc.__traceback__) if f.filename == __file__
        ]
        raise SystemExit(
            f"Auth visual check failed ({type(exc).__name__}, line {frames[-1].lineno if frames else 0}); details withheld."
        ) from None

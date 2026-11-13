"""Real Account UI checks against an isolated in-memory FastAPI fixture only.

All API requests are intercepted. No live credentials, screenshots, traces,
console messages or request bodies are written to output.
"""

import argparse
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
import conftest  # Installs the in-memory-only connection guard before app imports.


def main(windows_local=False):
    fixture = conftest.api.__wrapped__()
    client, sessions = next(fixture)
    listener = socket.socket()
    server = None
    thread = None
    try:
        _, _, headers = conftest.authenticated.__wrapped__((client, sessions))
        roles = client.get("/api/v1/admin/roles", headers=headers).json()["data"]
        viewer = next(item for item in roles if item["name"] == "Auditor / Read Only")
        created = client.post(
            "/api/v1/admin/users",
            headers=headers,
            json={
                "username": "browser-fixture",
                "display_name": "Browser Fixture",
                "temporary_password": "zephyr",
                "role_ids": [viewer["id"]],
                "two_factor_required": False,
            },
        )
        assert created.status_code == 201
        if windows_local:
            from app.core.config import get_settings
            from app.core.security import windows_local_test_password_policy_enabled

            settings = get_settings()
            settings.windows_local_test_password_policy = True
            settings.environment = "development"
            settings.database_url = (
                "postgresql+psycopg://lingaasys360_app@127.0.0.1:5432/lingaasys360"
            )
            assert windows_local_test_password_policy_enabled()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        fixture_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(client.app, log_level="critical", access_log=False)
        )
        thread = threading.Thread(
            target=lambda: server.run(sockets=[listener]), daemon=True
        )
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started:
            if time.monotonic() >= deadline:
                raise RuntimeError("Fixture unavailable")
            time.sleep(0.05)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                context = browser.new_context()

                def fixture_api(route):
                    suffix = route.request.url.split("/api/v1/", 1)[1]
                    response = route.fetch(url=fixture_url + "/api/v1/" + suffix)
                    if windows_local and suffix == "auth/me" and response.status == 200:
                        # Deliberately stale login metadata must not dictate Account rules.
                        payload = response.json()
                        payload["data"]["password_policy"] = {
                            "min_length": 14,
                            "max_length": 128,
                            "require_categories": True,
                        }
                        route.fulfill(response=response, json=payload)
                        return
                    route.fulfill(response=response)

                context.route("**/api/v1/**", fixture_api)
                page = context.new_page()
                page.set_default_timeout(10000)

                def sign_in(username, password):
                    page.goto("http://127.0.0.1:5173/#/login")
                    page.get_by_label("Username or email", exact=True).fill(username)
                    page.get_by_label("Password", exact=True).fill(password)
                    page.get_by_role(
                        "button", name="Sign in securely", exact=True
                    ).click()

                # Required-change screen must carry the account's effective rules.
                sign_in("browser-fixture", "zephyr")
                expect(
                    page.get_by_text("Use 6 to 128 characters.", exact=False)
                ).to_be_visible()
                page.get_by_label("New password", exact=True).fill("cobalt")
                page.get_by_label("Confirm new password", exact=True).fill("cobalt")
                page.get_by_role(
                    "button", name="Update password and continue", exact=True
                ).click()
                page.locator(".product-sidebar").wait_for()
                page.goto("http://127.0.0.1:5173/#/account?section=password")
                expect(
                    page.get_by_text("Use 6 to 128 characters.", exact=False)
                ).to_be_visible()
                page.get_by_label("Current Password", exact=True).fill("cobalt")
                page.get_by_label("New Password", exact=True).fill("123456")
                page.get_by_label("Confirm New Password", exact=True).fill("123456")
                page.get_by_role("button", name="Change Password", exact=True).click()
                expect(
                    page.get_by_role("tabpanel", name="Change Password").get_by_role(
                        "alert"
                    )
                ).to_contain_text("commonly used")
                page.get_by_label("New Password", exact=True).fill("meadow")
                page.get_by_label("Confirm New Password", exact=True).fill("different")
                page.get_by_role("button", name="Change Password", exact=True).click()
                expect(
                    page.get_by_role("tabpanel", name="Change Password").get_by_role(
                        "alert"
                    )
                ).to_contain_text("Passwords do not match")
                page.get_by_label("Confirm New Password", exact=True).fill("meadow")
                page.get_by_label("Current Password", exact=True).fill(
                    "incorrect-fixture"
                )
                page.get_by_role("button", name="Change Password", exact=True).click()
                expect(
                    page.get_by_role("tabpanel", name="Change Password").get_by_role(
                        "alert"
                    )
                ).to_contain_text("Current password is incorrect")
                page.get_by_label("Current Password", exact=True).fill("cobalt")
                page.get_by_role("button", name="Change Password", exact=True).click()
                expect(
                    page.get_by_label("Username or email", exact=True)
                ).to_be_visible()
                sign_in("browser-fixture", "cobalt")
                expect(page.get_by_role("alert")).to_contain_text(
                    "Invalid username or password"
                )
                sign_in("browser-fixture", "meadow")
                page.locator(".product-sidebar").wait_for()
                print(
                    "PASS: ordinary required-change and Account policy hints, common-password rejection, confirmation, current-password verification, revoked-session redirect and new-password login."
                )
                # A separate root browser must still verify MFA.
                root_context = browser.new_context()
                root_context.route("**/api/v1/**", fixture_api)
                page = root_context.new_page()
                sign_in("admin", "CorrectHorse!2345")
                expect(page.get_by_label("Six-digit code", exact=True)).to_be_visible()
                page.get_by_role(
                    "button", name="Use a recovery code", exact=True
                ).click()
                page.get_by_label("Recovery code", exact=True).fill(
                    client.fixture_recovery_codes.pop()
                )
                page.get_by_role(
                    "button", name="Verify and continue", exact=True
                ).click()
                page.locator(".product-sidebar").wait_for()
                page.goto("http://127.0.0.1:5173/#/account?section=password")
                expect(
                    page.get_by_text(
                        f"Use {6 if windows_local else 14} to 128 characters.",
                        exact=False,
                    )
                ).to_be_visible()
                page.get_by_label("Current Password", exact=True).fill(
                    "CorrectHorse!2345"
                )
                page.get_by_label("New Password", exact=True).fill(
                    "short" if windows_local else "meadow"
                )
                page.get_by_label("Confirm New Password", exact=True).fill(
                    "short" if windows_local else "meadow"
                )
                page.get_by_role("button", name="Change Password", exact=True).click()
                expect(
                    page.get_by_role("tabpanel", name="Change Password").get_by_role(
                        "alert"
                    )
                ).to_contain_text(f"at least {6 if windows_local else 14} characters")
                if windows_local:
                    page.get_by_label("New Password", exact=True).fill("meadow")
                    page.get_by_label("Confirm New Password", exact=True).fill(
                        "different"
                    )
                    page.get_by_role(
                        "button", name="Change Password", exact=True
                    ).click()
                    expect(
                        page.get_by_role(
                            "tabpanel", name="Change Password"
                        ).get_by_role("alert")
                    ).to_contain_text("Passwords do not match")
                    page.get_by_label("Confirm New Password", exact=True).fill("meadow")
                    page.get_by_role(
                        "button", name="Change Password", exact=True
                    ).click()
                    expect(
                        page.get_by_label("Username or email", exact=True)
                    ).to_be_visible()
                    assert (
                        root_context.request.get(
                            fixture_url + "/api/v1/auth/me", headers=headers
                        ).status
                        == 401
                    )
                    sign_in("admin", "CorrectHorse!2345")
                    expect(page.get_by_role("alert")).to_contain_text(
                        "Invalid username or password"
                    )
                    sign_in("admin", "meadow")
                    expect(
                        page.get_by_label("Six-digit code", exact=True)
                    ).to_be_visible()
                    page.get_by_role(
                        "button", name="Use a recovery code", exact=True
                    ).click()
                    page.get_by_label("Recovery code", exact=True).fill(
                        client.fixture_recovery_codes.pop()
                    )
                    page.get_by_role(
                        "button", name="Verify and continue", exact=True
                    ).click()
                    page.locator(".product-sidebar").wait_for()
                    print(
                        "PASS: fixture Super Admin changed to a six-character password using fresh policy despite stale login metadata; confirmation, all-session revocation, old-password rejection and mandatory subsequent MFA verified. Live account unchanged."
                    )
                else:
                    print(
                        "PASS: opt-out Super Admin still requires MFA and stronger passwords. No Super Admin password changed."
                    )
                page.goto("http://127.0.0.1:5173/#/user-management")
                page.get_by_role("button", name="Create User", exact=True).click()
                dialog = page.get_by_role("dialog")
                dialog.get_by_role("combobox").select_option(viewer["id"])
                expect(
                    dialog.get_by_text("Use 6 to 128 characters.", exact=False)
                ).to_be_visible()
                administrator = next(
                    item for item in roles if item["name"] == "Administrator"
                )
                dialog.get_by_role("combobox").select_option(administrator["id"])
                expect(
                    dialog.get_by_text(
                        f"Use {6 if windows_local else 14} to 128 characters.",
                        exact=False,
                    )
                ).to_be_visible()
                dialog.get_by_role("button", name="Cancel", exact=True).click()
                page.get_by_role("button", name="Reset Password", exact=True).click()
                expect(
                    page.get_by_role("dialog").get_by_text(
                        "Use 6 to 128 characters.", exact=False
                    )
                ).to_be_visible()
                print(
                    "PASS: Create User hints follow the selected role; administrator reset shows the target user's effective policy."
                )
            finally:
                browser.close()
    finally:
        if server:
            server.should_exit = True
        if thread:
            thread.join(timeout=10)
        listener.close()
        fixture.close()


if __name__ == "__main__":
    try:
        parser = argparse.ArgumentParser()
        parser.add_argument("--windows-local-policy", action="store_true")
        main(parser.parse_args().windows_local_policy)
    except Exception as exc:  # noqa: BLE001 -- redact all request/browser exception contents
        frames = [
            frame
            for frame in traceback.extract_tb(exc.__traceback__)
            if frame.filename == __file__
        ]
        line = frames[-1].lineno if frames else 0
        raise SystemExit(
            f"Password fixture browser check failed ({type(exc).__name__}, script line {line}); sensitive details withheld. Live database was not used."
        ) from None

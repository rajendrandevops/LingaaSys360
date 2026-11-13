"""Headless installed-Chrome verification; no screenshots, traces or secret logs."""

import json

from playwright.sync_api import sync_playwright
from verify_windows_live import AUTH, BASE, totp


def main():
    credentials = json.loads(AUTH.read_text(encoding="utf-8"))
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            context = browser.new_context()
            page = context.new_page()
            page.goto("http://127.0.0.1:5173/#/login")
            page.get_by_label("Username or email", exact=True).fill(credentials["username"])
            page.get_by_label("Password", exact=True).fill(credentials["password"])
            page.get_by_role("button", name="Sign in securely", exact=True).click()
            page.get_by_label("Six-digit code", exact=True).wait_for()
            page.get_by_label("Six-digit code", exact=True).fill(totp(credentials))
            page.get_by_role("button", name="Verify and continue", exact=True).click()
            page.locator(".product-sidebar").wait_for()
            print("Browser password + MFA login passed.", flush=True)
            page.goto("http://127.0.0.1:5173/#/devices")
            result = page.evaluate("""async (base) => {
                const response = await fetch(base + '/devices', {credentials: 'include'});
                return {status: response.status, body: await response.json()};
            }""", BASE)
            assert result["status"] == 200
            device = next(item for item in result["body"]["data"]
                          if str(item["id"]) == credentials["device_id"])
            page.get_by_text(device["hostname"], exact=True).first.wait_for()
            print("Browser Devices page rendered the enrolled Windows device from the live API.", flush=True)
            page.reload()
            page.get_by_text(device["hostname"], exact=True).first.wait_for()
            print("Browser refresh restored the HttpOnly-cookie session.", flush=True)
            page.locator(".sidebar-account__trigger").click()
            page.get_by_role("button", name="Sign Out", exact=True).click()
            page.get_by_label("Username or email", exact=True).wait_for()
            status = page.evaluate("""async (base) =>
                (await fetch(base + '/auth/me', {credentials: 'include'})).status""", BASE)
            assert status == 401
            print("Browser logout returned to login and revoked API access.", flush=True)
        finally:
            browser.close()


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 -- suppress Playwright input values and response bodies
        raise SystemExit("Browser check failed; sensitive details withheld; no account/device removed.") from None

"""Production login/MFA navigation with fixed synthetic credentials only."""

import argparse
import json
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_search_navigation_browser import EXTRA_FETCH, FETCH

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://auth-quality.test"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assets, out = args.assets.resolve(), args.output.resolve()
    assert ROOT not in assets.parents and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=False)
    checks, errors = [], []

    def serve(route):
        assert route.request.url.startswith(ORIGIN + "/")
        file = (
            assets
            / (unquote(urlparse(route.request.url).path).lstrip("/") or "index.html")
        ).resolve()
        assert assets in file.parents and file.is_file()
        route.fulfill(path=str(file))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        for theme in ("light", "dark"):
            for width in (320, 390, 768, 1024, 1280, 1440, 1920):
                tag = f"{theme}-{width}"
                c = browser.new_context(
                    viewport={"width": width, "height": 1000}, service_workers="block"
                )
                c.add_init_script(
                    FETCH
                    + EXTRA_FETCH
                    + f"localStorage.setItem('lingaasys-theme','{theme}');"
                )
                c.route("**/*", serve)
                page = c.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(ORIGIN + "/?mfa=1#/login")
                expect(
                    page.get_by_role("button", name="Sign in securely", exact=True)
                ).to_be_visible()
                page.screenshot(
                    path=str(out / f"login-{tag}.png"), animations="disabled"
                )
                page.get_by_label("Username or email", exact=True).fill(
                    "synthetic.user"
                )
                page.get_by_label("Password", exact=True).fill("Synthetic!Pass48")
                page.get_by_role("button", name="Sign in securely", exact=True).click()
                expect(page.get_by_label("Six-digit code", exact=True)).to_be_visible()
                page.screenshot(path=str(out / f"mfa-{tag}.png"), animations="disabled")
                page.get_by_label("Six-digit code", exact=True).fill("123456")
                page.get_by_role(
                    "button", name="Verify and continue", exact=True
                ).click()
                expect(page.locator("#main-content h1")).to_have_text("Dashboard")
                checks.append({"check": tag + " login/MFA/dashboard", "passed": True})
                fits = page.evaluate(
                    "document.documentElement.scrollWidth<=innerWidth+1"
                )
                checks.append({"check": tag + " dashboard fits", "passed": fits})
                assert fits
                c.close()
        browser.close()
    checks.append({"check": "no page errors", "passed": not errors})
    (out / "results.json").write_text(
        json.dumps(
            {"checks": checks, "errors": errors, "synthetic_only": True}, indent=2
        ),
        encoding="utf-8",
    )
    assert not errors
    print(f"{len(checks)} production login/MFA checks passed")


if __name__ == "__main__":
    main()

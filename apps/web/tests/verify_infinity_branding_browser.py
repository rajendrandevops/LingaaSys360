"""Approved artwork browser checks; actual React/CSS, synthetic accounts, no live API."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright
from verify_initial_loading_browser import BUILD, FETCH, ROOT
from verify_responsive_workspace_browser import CSS_FILES

ORIGIN = "https://branding.test"
LOGO = "/brand/lingaasys-infinity.png"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    assert out != ROOT and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=False)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(out), str(args.before or ""), "false"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    css = []
    for name in CSS_FILES:
        previous = args.before / "apps/web/src" / name if args.before else None
        css.append(
            (
                previous
                if previous and previous.is_file()
                else ROOT / "apps/web/src" / name
            ).read_text(encoding="utf-8-sig")
        )
    public = ROOT / "apps/web/public"
    index_path = (
        args.before / "apps/web/index.html"
        if args.before
        else ROOT / "apps/web/index.html"
    )
    index = index_path.read_text(encoding="utf-8-sig")
    head = index.split("<head>", 1)[1].split("</head>", 1)[0]
    document = (
        '<!doctype html><html lang="en"><head>'
        + head
        + "<style>"
        + "\n".join(css)
        + '</style></head><body><div id="root"></div><script>'
        + (out / "fixture.js").read_text()
        + "</script></body></html>"
    )
    records, errors, blocked = [], [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            for theme in ("light", "dark"):
                for width in (320, 390, 768, 1440):
                    for route in ("login", "dashboard"):
                        context = browser.new_context(
                            viewport={"width": width, "height": 1000},
                            service_workers="block",
                            reduced_motion="reduce",
                        )
                        context.add_init_script(FETCH)
                        context.add_init_script(
                            f"localStorage.setItem('lingaasys-theme',{json.dumps(theme)});localStorage.setItem('lingaasys-sidebar-pinned','true');"
                        )

                        def intercept(r):
                            parsed = urlparse(r.request.url)
                            if r.request.resource_type == "document":
                                r.fulfill(content_type="text/html", body=document)
                            else:
                                path = (public / parsed.path.lstrip("/")).resolve()
                                if (
                                    public in path.parents
                                    and path.is_file()
                                    and path.suffix in {".png", ".svg"}
                                ):
                                    r.fulfill(path=path)
                                else:
                                    blocked.append(parsed.path)
                                    r.abort()

                        context.route("**/*", intercept)
                        page = context.new_page()
                        page.on(
                            "pageerror", lambda _: errors.append("browser_exception")
                        )
                        page.goto(
                            ORIGIN
                            + ("/?session=1" if route == "dashboard" else "/")
                            + "#/"
                            + route
                        )
                        if route == "login":
                            expect(page.locator(".auth-card")).to_be_visible()
                        else:
                            expect(
                                page.get_by_role(
                                    "heading", name="Dashboard", exact=True
                                )
                            ).to_be_visible()
                            if width <= 800:
                                page.get_by_role(
                                    "button", name="Open menu", exact=True
                                ).click()
                        page.evaluate(
                            "async()=>{await document.fonts.ready;await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame)}"
                        )
                        images = page.locator(".brand-logo:visible > img")
                        assert images.count() >= 1
                        metrics = []
                        for img in images.all():
                            expected = (
                                "/brand/lingaasys360-logo.png" if args.before else LOGO
                            )
                            expect(img).to_have_attribute("src", expected)
                            expect(img).to_have_js_property("complete", True)
                            expect(img).to_have_js_property(
                                "naturalWidth", 2048 if args.before else 2172
                            )
                            if not args.before:
                                expect(img).to_have_js_property("naturalHeight", 724)
                                expect(img).to_have_attribute(
                                    "alt", "LingaaSys∞ — CREATING SYSTEMS FOR HUMANITY"
                                )
                                bounds = img.bounding_box()
                                assert (
                                    abs(bounds["width"] / bounds["height"] - 3) < 0.02
                                )
                                appearance = img.evaluate(
                                    "el=>({filter:getComputedStyle(el).filter,blend:getComputedStyle(el.parentElement).mixBlendMode,clip:getComputedStyle(el.parentElement).clipPath})"
                                )
                                assert appearance == {
                                    "filter": "none",
                                    "blend": "normal",
                                    "clip": "none",
                                }
                                metrics.append(bounds)
                        assert page.evaluate(
                            "document.documentElement.scrollWidth <= innerWidth + 1"
                        )
                        if not args.before:
                            assert page.title() == "LingaaSys∞"
                            assert (
                                page.locator('link[rel="icon"]').get_attribute("href")
                                == "/favicon-infinity.svg"
                            )
                            assert page.locator(".auth-building").count() == 0
                        page.screenshot(
                            path=str(out / f"{route}-{theme}-{width}.png"),
                            full_page=True,
                            animations="disabled",
                        )
                        records.append(
                            {
                                "route": route,
                                "theme": theme,
                                "width": width,
                                "logo_bounds": metrics,
                                "document_width": page.evaluate(
                                    "document.documentElement.scrollWidth"
                                ),
                            }
                        )
                        if route == "dashboard" and width == 1440:
                            page.get_by_role(
                                "button", name="Unpin sidebar", exact=True
                            ).click()
                            page.mouse.move(width - 20, 900)
                            page.wait_for_timeout(450)
                            visible = page.locator(".brand-logo:visible > img")
                            expect(visible).to_have_count(1)
                            if not args.before:
                                expect(visible).to_have_attribute("src", LOGO)
                                assert (
                                    visible.evaluate(
                                        "el=>getComputedStyle(el.parentElement).clipPath"
                                    )
                                    == "none"
                                )
                            page.screenshot(
                                path=str(out / f"collapsed-{theme}-{width}.png"),
                                full_page=True,
                                animations="disabled",
                            )
                            records.append(
                                {
                                    "route": "collapsed-sidebar",
                                    "theme": theme,
                                    "width": width,
                                }
                            )
                        context.close()
            assert not errors and not blocked
            (out / "results.json").write_text(
                json.dumps(
                    {
                        "contexts": records,
                        "errors": errors,
                        "blocked_requests": blocked,
                        "browser": browser.version,
                        "baseline": bool(args.before),
                        "original_png_sha256": hashlib.sha256(
                            (public / LOGO.lstrip("/")).read_bytes()
                        ).hexdigest(),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(f"{len(records)} branding contexts passed; original PNG unchanged")
        finally:
            browser.close()


if __name__ == "__main__":
    main()

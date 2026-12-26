"""Offline workspace breakpoint regression and native screenshot evidence.

Reuses real App/client sources and synthetic fetch from the initial-loading harness.
No servers, database, normal profile or native network access. Output must be external.
"""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_initial_loading_browser import (
    BUILD,
    FETCH,
    ORIGIN,
    ROOT,
    capture_settled_screenshot,
)

WIDTHS = [320, 390, 768, 800, 801, 1024, 1440]
CSS_FILES = [
    "components/auth-preview.css",
    "components/toast.css",
    "styles.css",
    "dark.css",
    "components/operations.css",
    "product.css",
    "enterprise.css",
    "components/departments.css",
    "components/employee-detail.css",
    "components/monitoring/monitoring.css",
    "components/dashboard.css",
]
FRAMES = """async () => {
  const frames = [], start = performance.now();
  do {
    await new Promise(requestAnimationFrame);
    const e = document.querySelector('.workspace'), r = e.getBoundingClientRect(), s = getComputedStyle(e);
    frames.push({time: performance.now()-start, client:document.documentElement.clientWidth,
      scroll:document.documentElement.scrollWidth, x:r.x, width:r.width,
      margin:s.marginLeft, transition:s.transitionProperty, duration:s.transitionDuration});
  } while(performance.now()-start < 350);
  return frames;
}"""
STYLES = """() => [...document.querySelectorAll('h1,.auth-card h2,.auth-code,.dashboard-kpi__label,.breadcrumb')].slice(0,6).map(e=>{
  const ancestors=[];for(let a=e;a;a=a.parentElement){const s=getComputedStyle(a),r=a.getBoundingClientRect();
    ancestors.push({tag:a.tagName,class:a.className,x:r.x,y:r.y,font:s.fontFamily,size:s.fontSize,
      weight:s.fontWeight,lineHeight:s.lineHeight,transform:s.transform,scale:s.scale,
      filter:s.filter,backdropFilter:s.backdropFilter,opacity:s.opacity,zoom:s.zoom});}
  return {text:e.textContent,ancestors};
})"""


def settled(page):
    page.evaluate("async()=>{await document.fonts.ready}")
    page.wait_for_function("fixture.calls.every(c=>c.end!==null)")
    page.wait_for_function("""()=>document.getAnimations().every(a=>
      a.effect?.getComputedTiming().iterations===Infinity || (!a.pending&&a.playState!=='running'))""")
    page.evaluate(
        "async()=>{await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame)}"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stylesheet", type=Path)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    if output == ROOT or ROOT in output.parents:
        parser.error("Use external output")
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(output), "", "false"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=45,
    )
    css = "\n".join(
        (
            args.stylesheet
            if f == "product.css" and args.stylesheet
            else ROOT / "apps/web/src" / f
        ).read_text(encoding="utf-8-sig")
        for f in CSS_FILES
    )
    html = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
        + css
        + '</style><div id="root"></div><script>'
        + (output / "fixture.js").read_text(encoding="utf-8")
        + "</script></html>"
    )
    checks = []
    sequences = []
    screenshots = []
    styles = []
    fonts = []
    errors = []
    network = []

    def check(name, value):
        checks.append({"case": name, "passed": bool(value)})
        if not value:
            raise AssertionError(name)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        contexts = []

        def start(route="dashboard", pinned=True):
            c = browser.new_context(
                viewport={"width": 1440, "height": 1000},
                device_scale_factor=1,
                service_workers="block",
            )
            contexts.append(c)
            c.add_init_script(FETCH)
            if not pinned:
                c.add_init_script(
                    "localStorage.setItem('lingaasys-sidebar-pinned','false')"
                )

            def intercept(r):
                if r.request.resource_type == "document" and r.request.url.startswith(
                    ORIGIN + "/"
                ):
                    r.fulfill(status=200, content_type="text/html", body=html)
                elif r.request.url in [
                    ORIGIN + "/brand/lingaasys360-logo.png",
                    ORIGIN + "/brand/lingaasys-infinity.png",
                    ORIGIN + "/brand/lingaasys360-reference.png",
                ]:
                    r.fulfill(
                        status=200,
                        content_type="image/png",
                        body=(
                            ROOT
                            / "apps/web/public/brand"
                            / r.request.url.rsplit("/", 1)[-1]
                        ).read_bytes(),
                    )
                else:
                    network.append(r.request.url)
                    r.abort()

            c.route("**/*", intercept)
            page = c.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "console",
                lambda m: errors.append(m.text) if m.type == "error" else None,
            )
            query = "session=1" if route == "dashboard" else "mfa=1"
            page.goto(
                ORIGIN
                + "/?"
                + query
                + "#/"
                + ("login" if route == "verification" else route)
            )
            if route == "verification":
                page.get_by_label("Username or email", exact=True).fill("fixture.root")
                page.get_by_label("Password", exact=True).fill("Synthetic!Pass48")
                page.get_by_role("button", name="Sign in securely", exact=True).click()
                expect(page.get_by_label("Six-digit code", exact=True)).to_be_visible()
            elif route == "dashboard":
                expect(page.locator(".dashboard-kpi")).to_have_count(6)
            else:
                expect(
                    page.get_by_role("button", name="Sign in securely", exact=True)
                ).to_be_enabled()
            settled(page)
            return c, page

        try:
            for pinned in [True, False]:
                c, page = start(pinned=pinned)
                for theme in ["light", "dark"]:
                    page.set_viewport_size({"width": 1440, "height": 1000})
                    page.evaluate("t=>document.documentElement.dataset.theme=t", theme)
                    settled(page)
                    for direction, widths in [
                        ("down", [1024, 801, 800, 768, 390, 320]),
                        ("up", [390, 768, 800, 801, 1024, 1440]),
                        ("jump-down", [390]),
                        ("jump-up", [1440]),
                        ("small-down", [320]),
                        ("small-up", [1440]),
                    ]:
                        for width in widths:
                            page.set_viewport_size({"width": width, "height": 1000})
                            frames = page.evaluate(FRAMES)
                            sequences.append(
                                {
                                    "pinned": pinned,
                                    "theme": theme,
                                    "direction": direction,
                                    "target": width,
                                    "frames": frames,
                                }
                            )
                            if not args.baseline:
                                check(
                                    f"{pinned}/{theme}/{direction}/{width} every resize frame fits",
                                    all(f["scroll"] == f["client"] for f in frames),
                                )
                            settled(page)
                    check(
                        f"{pinned}/{theme} desktop workspace transition retained",
                        page.locator(".workspace").evaluate(
                            "e=>getComputedStyle(e).transitionProperty==='margin-left'&&getComputedStyle(e).transitionDuration==='0.26s'"
                        ),
                    )
                    check(
                        f"{pinned}/{theme} desktop sidebar transition retained",
                        page.locator(".sidebar").evaluate(
                            "e=>getComputedStyle(e).transitionProperty.includes('width')&&getComputedStyle(e).transitionDuration.includes('0.26s')"
                        ),
                    )
                if pinned:
                    page.get_by_role("button", name="Unpin sidebar", exact=True).click()
                    page.mouse.move(900, 500)
                    page.wait_for_timeout(600)
                    check(
                        "unpin persists and collapses workspace",
                        page.locator(".workspace").evaluate(
                            "e=>getComputedStyle(e).marginLeft==='76px'"
                        ),
                    )
                    page.get_by_role(
                        "button", name="Pin sidebar open", exact=True
                    ).click()
                    page.mouse.move(900, 500)
                    settled(page)
                    check(
                        "pin restores desktop workspace",
                        page.locator(".workspace").evaluate(
                            "e=>getComputedStyle(e).marginLeft==='260px'"
                        ),
                    )
                    page.set_viewport_size({"width": 390, "height": 1000})
                    settled(page)
                    page.get_by_role("button", name="Open menu", exact=True).click()
                    expect(page.locator(".sidebar")).to_have_class(
                        re.compile("sidebar--open")
                    )
                    check(
                        "mobile menu opens without document overflow",
                        page.evaluate(
                            "document.documentElement.scrollWidth===document.documentElement.clientWidth"
                        ),
                    )
                    page.get_by_role(
                        "button", name="Close navigation", exact=True
                    ).click(position={"x": 380, "y": 500})
                    settled(page)
                    check(
                        "mobile menu closes",
                        not page.locator(".sidebar").evaluate(
                            "e=>e.classList.contains('sidebar--open')"
                        ),
                    )
                c.close()
                contexts.remove(c)
            if args.baseline:
                check(
                    "baseline reproduces desktop to mobile overflow",
                    any(
                        f["scroll"] > f["client"]
                        for s in sequences
                        for f in s["frames"]
                    ),
                )
            for route in (
                ["dashboard"]
                if args.baseline
                else ["login", "verification", "dashboard"]
            ):
                c, page = start(route)
                for theme in ["light", "dark"]:
                    page.evaluate("t=>document.documentElement.dataset.theme=t", theme)
                    for width in [390, 1440] if args.baseline else WIDTHS:
                        page.set_viewport_size({"width": width, "height": 1000})
                        settled(page)
                        for full in [False, True]:
                            name = (
                                f"{route}-{theme}-{width}-"
                                + ("full" if full else "viewport")
                                + ".png"
                            )
                            screenshots.append(
                                capture_settled_screenshot(
                                    page, output / name, full_page=full
                                )
                            )
                        styles.append(
                            {
                                "route": route,
                                "theme": theme,
                                "width": width,
                                "values": page.evaluate(STYLES),
                            }
                        )
                        if route == "dashboard" and width in [390, 1440]:
                            for selector, key in [
                                ("h1", "heading"),
                                (".dashboard-kpi__label", "label"),
                            ]:
                                data = page.locator(selector).first.screenshot(
                                    path=str(
                                        output / f"{route}-{theme}-{width}-{key}.png"
                                    )
                                )
                                screenshots[-1][key + "_sha256"] = hashlib.sha256(
                                    data
                                ).hexdigest()
                        check(
                            f"{route}/{theme}/{width} settled screenshot fits",
                            screenshots[-1]["scrollWidth"] == width,
                        )
                cdp = c.new_cdp_session(page)
                cdp.send("DOM.enable")
                cdp.send("CSS.enable")
                doc = cdp.send("DOM.getDocument")["root"]["nodeId"]
                for selector in ["h1", "input", ".auth-code", ".dashboard-kpi__label"]:
                    node = cdp.send(
                        "DOM.querySelector", {"nodeId": doc, "selector": selector}
                    )["nodeId"]
                    if node:
                        fonts.append(
                            {
                                "route": route,
                                "selector": selector,
                                "fonts": cdp.send(
                                    "CSS.getPlatformFontsForNode", {"nodeId": node}
                                )["fonts"],
                            }
                        )
                c.close()
                contexts.remove(c)
            check("no unexpected native network", not network)
            check("no browser console/page errors", not errors)
        finally:
            (output / "results.json").write_text(
                json.dumps(
                    {
                        "baseline": args.baseline,
                        "checks": checks,
                        "sequences": sequences,
                        "screenshots": screenshots,
                        "styles": styles,
                        "fonts": fonts,
                        "errors": errors,
                        "network": network,
                        "browser": browser.version,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            for c in contexts:
                c.close()
            browser.close()
        print(
            json.dumps(
                {
                    "passed": sum(c["passed"] for c in checks),
                    "failed": sum(not c["passed"] for c in checks),
                    "sequences": len(sequences),
                    "screenshots": len(screenshots),
                    "overflow_frames": sum(
                        f["scroll"] > f["client"]
                        for s in sequences
                        for f in s["frames"]
                    ),
                }
            )
        )


if __name__ == "__main__":
    main()

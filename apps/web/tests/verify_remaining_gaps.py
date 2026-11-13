"""Read-only public-page diagnostics and isolated regression entry point."""

import json
import sys
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

WEB = Path(__file__).resolve().parents[1]
OUTPUT = WEB / "dist/remaining-gaps"


def public_rendering():
    """Fresh browser profile: no existing sessions, credentials, or write requests."""
    folder = OUTPUT / "live-public"
    folder.mkdir(parents=True, exist_ok=True)
    requests, metrics, blocked = [], [], []
    base = "http://127.0.0.1:5173"
    public_paths = {
        "/api/v1/public/organization",
        "/api/v1/bootstrap/status",
        "/api/v1/auth/me",
    }
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(device_scale_factor=1, service_workers="block")

        def handle(route):
            request = route.request
            url = urlparse(request.url)
            local = url.hostname == "127.0.0.1" and url.port in {5173, 8000}
            if (
                not local
                or request.method != "GET"
                or (url.path.startswith("/api/") and url.path not in public_paths)
                or request.headers.get("authorization")
                or request.headers.get("cookie")
            ):
                blocked.append({"method": request.method, "path": url.path})
                route.abort()
            else:
                route.continue_()

        context.route("**/*", handle)
        page = context.new_page()
        page.on(
            "response",
            lambda r: requests.append(
                {"path": urlparse(r.url).path, "status": r.status}
            ),
        )
        cdp = context.new_cdp_session(page)
        cdp.send("DOM.enable")
        cdp.send("CSS.enable")
        for width in (1366, 1024, 390):
            page.set_viewport_size({"width": width, "height": 900})
            page.goto(base + "/#/login")
            page.reload()
            expect(page.get_by_label("Username or email", exact=True)).to_be_visible()
            page.locator(".auth-card .brand-logo img").evaluate("img => img.decode()")
            page.locator(".auth-building img").evaluate("img => img.decode()")
            page.wait_for_timeout(650)
            document = cdp.send("DOM.getDocument")
            node = cdp.send(
                "DOM.querySelector",
                {"nodeId": document["root"]["nodeId"], "selector": ".auth-card label"},
            )
            fonts = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": node["nodeId"]})[
                "fonts"
            ]
            data = page.locator(".auth-card label").first.evaluate("""el => {
                const chain=[];
                for(let n=el;n;n=n.parentElement){const s=getComputedStyle(n);chain.push({tag:n.tagName,transform:s.transform,filter:s.filter,backdropFilter:s.backdropFilter,zoom:s.zoom,textShadow:s.textShadow});}
                const s=getComputedStyle(el),img=document.querySelector('.auth-card .brand-logo img');
                return {width:innerWidth,dpr:devicePixelRatio,viewportScale:visualViewport.scale,fontsStatus:document.fonts.status,
                font:s.fontFamily,size:s.fontSize,weight:s.fontWeight,lineHeight:s.lineHeight,ancestors:chain,
                logo:{width:img.naturalWidth,height:img.naturalHeight,renderedWidth:img.getBoundingClientRect().width},
                noOverflow:document.documentElement.scrollWidth<=innerWidth+1};} """)
            data["platform_fonts"] = fonts
            assert data["noOverflow"] and data["fontsStatus"] == "loaded"
            metrics.append(data)
            page.screenshot(
                path=str(folder / f"login-{width}.png"),
                full_page=True,
                animations="disabled",
            )
        assert not blocked, blocked
        browser.close()
    (folder / "results.json").write_text(
        json.dumps(
            {
                "metrics": metrics,
                "requests": requests,
                "blocked": blocked,
                "scope": "Fresh Chrome profile on actual Vite; public GET only, no credentials or live session",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        "3 actual Vite public Login captures and platform-font measurements passed; GET only"
    )


if __name__ == "__main__":
    if sys.argv[1] == "public":
        public_rendering()
    else:
        import verify_login_security as suite

        suite.BUILD = WEB / "dist/remaining-gaps-build"
        suite.OUTPUT = OUTPUT
        suite.main()

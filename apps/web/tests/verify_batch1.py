"""Batch 1 visual checks; delegates API writes only to existing isolated fixtures."""

import json
import sys
import threading
from functools import partial
from http.server import ThreadingHTTPServer

import verify_agent_workflow as actions
import verify_enterprise_reference as enterprise
from playwright.sync_api import expect


def layout(*values):
    page, _, _, _, _, _, _, _, checks, base, output = values
    metrics = []
    routes = (
        ("departments", "Departments"),
        ("employees", "Employees"),
        ("agent-management", "Agent Management"),
        ("settings?section=agent", "Settings"),
        ("settings?section=notifications", "Settings"),
        ("settings?section=retention", "Settings"),
        ("activity", "Activity"),
        ("reports", "Reports"),
    )
    for width in (1366, 1024, 390):
        page.set_viewport_size({"width": width, "height": 900})
        for route, title in routes:
            page.goto(base + "/#/" + route)
            heading = page.get_by_role("heading", name=title, exact=True).first
            expect(heading).to_be_visible()
            page.wait_for_timeout(250)
            metric = heading.evaluate("""el => {
              const s=getComputedStyle(el), panel=document.querySelector('[aria-label="Enrolled agent inventory"]') || document.querySelector('.ops-panel.product-form'), main=document.querySelector('main');
              return {route:location.hash,width:innerWidth,dpr:devicePixelRatio,zoom:visualViewport.scale,fonts:document.fonts.status,font:s.fontFamily,weight:s.fontWeight,lineHeight:s.lineHeight,letterSpacing:s.letterSpacing,outline:s.outlineStyle,focused:document.activeElement===el,focusVisible:el.matches(':focus-visible'),transform:s.transform,filter:s.filter,opacity:s.opacity,panelWidth:panel?.getBoundingClientRect().width,mainWidth:main?.getBoundingClientRect().width,overflow:document.documentElement.scrollWidth>innerWidth+1};
            }""")
            metrics.append(metric)
            assert not metric["overflow"], metric
            page.screenshot(
                path=str(
                    output / f"layout-{route.replace('?section=', '-')}-{width}.png"
                ),
                full_page=True,
            )
    checks.append(
        "Eight representative layouts and computed heading/font/zoom metrics at three widths"
    )
    (output / "layout-metrics.json").write_text(
        json.dumps(metrics, indent=2), encoding="utf-8"
    )
    page.set_viewport_size({"width": 1366, "height": 900})
    focus = []
    for method, route, title in (
        ("mouse", "employees", "Employees"),
        ("keyboard", "departments", "Departments"),
    ):
        link = page.locator(f'.sidebar a[href="#/{route}"]')
        if method == "mouse":
            link.click()
        else:
            link.focus()
            page.keyboard.press("Enter")
        heading = page.get_by_role("heading", name=title, exact=True).first
        expect(heading).to_be_visible()
        page.wait_for_timeout(250)
        focus.append(
            {
                "method": method,
                **heading.evaluate(
                    'el=>({focused:document.activeElement===el,visible:el.matches(":focus-visible"),outline:getComputedStyle(el).outlineStyle})'
                ),
            }
        )
        page.screenshot(path=str(output / f"focus-{method}.png"), full_page=True)
    (output / "focus.json").write_text(json.dumps(focus, indent=2), encoding="utf-8")
    if "before" not in output.parts:
        assert focus[0]["focused"] and focus[0]["outline"] == "none"
        assert focus[1]["focused"] and focus[1]["outline"] == "solid"
        page.keyboard.press("Tab")
        assert (
            page.evaluate("getComputedStyle(document.activeElement).outlineStyle")
            == "solid"
        )
        page.goto(base + "/#/agent-management")
        expect(page.get_by_role("heading", name="Enrolled agents")).to_be_visible()
        region = page.get_by_role("region", name="Enrolled agents table")
        assert region.bounding_box()["width"] > 900
        page.get_by_text("Deployment capabilities & limitations", exact=True).click()
        expect(page.get_by_text("Remote service control", exact=False)).to_be_visible()
        page.goto(base + "/#/dashboard")
        expect(page.get_by_role("heading", name="Device quick access")).to_have_count(0)
        expect(page.get_by_role("searchbox", name="Search devices")).to_have_count(0)
        expect(page.get_by_role("button", name="Refresh devices")).to_have_count(0)
        page.locator('.sidebar a[href="#/devices"]').click()
        expect(page.get_by_role("searchbox", name="Search devices")).to_be_visible()
        checks.append(
            "Mouse headings unoutlined; keyboard heading/control rings retained; Dashboard has no device preview and Devices inventory remains available"
        )
        for width in (1366, 1024, 390):
            page.set_viewport_size({"width": width, "height": 900})
            search = page.get_by_role(
                "searchbox", name="Global employee and device search"
            )
            search.focus()
            search.fill("WIN-AGENT")
            result = page.locator("#top-search-results a").first
            expect(result).to_be_visible()
            result.click()
            drawer = page.get_by_role("dialog", name="Device details", exact=True)
            expect(drawer).to_be_visible()
            page.keyboard.press("Escape")
            expect(drawer).not_to_be_visible()
        checks.append(
            "Header search opens actual scoped device context at all three widths; Escape closes drawer"
        )


def complete_workflows(*values):
    actions.workflows(*values)
    layout(*values)


if __name__ == "__main__":
    mode = sys.argv[1]
    enterprise.suite.OUTPUT = enterprise.WEB / "dist/batch1"
    enterprise.suite.BUILD = enterprise.WEB / (
        "dist/agent-workflow-build" if mode == "before" else "dist/batch1-build"
    )
    if mode == "before":
        enterprise.suite.OUTPUT /= "before"
        sys.argv[1] = "routes"
    if mode == "monitoring":
        import verify_phase4c_browser as monitoring

        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            partial(
                enterprise.suite.QuietHandler, directory=str(enterprise.suite.BUILD)
            ),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        monitoring.BASE = f"http://127.0.0.1:{server.server_port}"
        monitoring.OUTPUT = enterprise.suite.OUTPUT / "monitoring"
        try:
            monitoring.main()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        raise SystemExit(0)
    if sys.argv[1] == "routes":
        import verify_premium_integration

        verify_premium_integration.extra_checks = (
            layout if mode == "before" else complete_workflows
        )
    enterprise.suite.main()

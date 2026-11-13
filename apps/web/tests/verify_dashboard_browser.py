"""Dashboard-only Chrome fixtures. Every API request is intercepted; no API is contacted.

Use an independently started loopback Vite server and an ephemeral browser profile.
Screenshots and results go to the required external output directory.
"""

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dashboard synthetic fixture</title></head><body>
<main style="padding:24px;max-width:1440px;margin:auto" id="root"></main>
<script type="module">
import '/src/styles.css'; import '/src/dark.css';
import '/src/components/operations.css'; import '/src/product.css';
import '/src/enterprise.css';
import RefreshRuntime from '/@react-refresh';
RefreshRuntime.injectIntoGlobalHook(window);
window.$RefreshReg$ = () => {};
window.$RefreshSig$ = () => type => type;
window.__vite_plugin_react_preamble_installed__ = true;
const React = await import('/node_modules/.vite/deps/react.js');
const ReactDOM = await import('/node_modules/.vite/deps/react-dom_client.js');
const {createElement} = React.default ?? React;
const {createRoot} = ReactDOM.default ?? ReactDOM;
const {default: Dashboard} = await import('/src/components/Dashboard.tsx');
window.renderDashboard = (restricted = false) => createRoot(document.getElementById('root')).render(
  createElement(Dashboard, {headingRef: null, canNavigate: () => !restricted}));
window.renderDashboard(new URLSearchParams(location.search).has('restricted'));
</script></body></html>"""

SUMMARY = {
    "managed_devices": 10,
    "online_devices": 4,
    "offline_devices": 6,
    "stale_devices": 2,
    "never_connected_devices": 1,
    "assigned_devices": 7,
    "unassigned_devices": 3,
    "employees": 12,
    "departments": 3,
    "open_alerts": 0,
    "usage_observations": 0,
    "telemetry_available": False,
    "agent_collection": "not_implemented",
    "as_of": "2026-11-10T10:00:00Z",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    base = urlparse(args.base_url)
    if base.scheme != "http" or base.hostname != "127.0.0.1" or not base.port:
        parser.error("Use an explicit loopback Vite URL")
    output = args.output.resolve()
    if output.is_relative_to(Path(__file__).resolve().parents[3]):
        parser.error("Use an external evidence directory")
    output.mkdir(parents=True, exist_ok=True)
    mode = "hold"
    pending = []
    calls = []
    unexpected = []
    errors = []
    checks = []

    def response(route, payload=None, status=200):
        route.fulfill(status=status, json={"data": payload or SUMMARY})

    def intercept(route):
        request = route.request
        url = urlparse(request.url)
        if url.path.rstrip("/").endswith("/monitoring/summary"):
            calls.append({"method": request.method, "query": url.query})
            if request.method != "GET":
                unexpected.append(request.url)
                route.abort()
            elif mode == "hold":
                pending.append(route)
            elif mode == "error":
                route.fulfill(
                    status=503, json={"error": {"code": "service_unavailable"}}
                )
            elif mode == "malformed":
                response(route, {"managed_devices": 0})
            elif mode == "empty":
                empty = {
                    key: 0 if type(value) is int else value
                    for key, value in SUMMARY.items()
                }
                response(route, empty)
            elif mode == "large":
                response(
                    route, {**SUMMARY, "employees": 1234567890, "departments": 123456}
                )
            else:
                response(route)
        elif url.netloc != base.netloc or url.path.startswith("/api/"):
            unexpected.append(request.url)
            route.abort()
        elif url.path == "/__dashboard_fixture__":
            route.fulfill(content_type="text/html", body=HTML)
        else:
            route.continue_()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 1000},
            device_scale_factor=1,
            service_workers="block",
        )
        context.route("**/*", intercept)
        page = context.new_page()

        def record_error(error):
            errors.append(str(error))
            print("Synthetic browser error:", error)

        page.on("pageerror", record_error)
        page.clock.install()
        url = args.base_url.rstrip("/") + "/__dashboard_fixture__"
        page.goto(url, wait_until="domcontentloaded")
        expect(
            page.get_by_text("Loading dashboard summary…", exact=True)
        ).to_be_visible()
        expect(page.locator(".dashboard-kpi")).to_have_count(0)
        page.screenshot(path=str(output / "loading.png"), full_page=True)
        assert len(pending) == 1
        mode = "ready"
        response(pending.pop())
        expect(page.locator(".dashboard-kpi")).to_have_count(6)
        expect(
            page.locator(".dashboard-device-details > span").filter(
                has_text=re.compile("^Assigned")
            )
        ).to_be_visible()
        expect(
            page.locator(".dashboard-device-details > span").filter(
                has_text="Never connected"
            )
        ).to_be_visible()
        expect(page.get_by_text("Collection unavailable", exact=True)).to_be_visible()
        expect(
            page.get_by_text(
                "Unknown connectivity is not reported separately.", exact=False
            )
        ).to_be_visible()
        assert page.evaluate("window.visualViewport.scale") == 1
        page.screenshot(path=str(output / "desktop-light.png"), full_page=True)
        checks.append(
            "initial loading, persisted counts, visible breakdown and explicit unavailable telemetry"
        )

        # Delay refresh beyond a full polling period: cards stay present and requests do not overlap.
        mode = "hold"
        page.clock.run_for(30010)
        expect(page.get_by_text("· Refreshing…", exact=False)).to_be_visible()
        expect(page.locator(".dashboard-kpi")).to_have_count(6)
        page.clock.run_for(60000)
        assert len(pending) == 1 and len(calls) == 2
        mode = "ready"
        response(pending.pop())
        expect(page.get_by_text("· Refreshing…", exact=False)).to_have_count(0)
        checks.append(
            "background refresh preserves cards and prevents overlapping requests"
        )

        page.evaluate(
            "Object.defineProperty(document, 'visibilityState', {configurable:true,value:'hidden'})"
        )
        page.clock.run_for(30010)
        assert len(calls) == 2
        page.evaluate("delete document.visibilityState")
        checks.append("hidden pages do not request another summary")

        for width, theme in [
            (768, "light"),
            (390, "light"),
            (320, "light"),
            (390, "dark"),
        ]:
            page.set_viewport_size({"width": width, "height": 1000})
            page.evaluate(
                "theme => document.documentElement.dataset.theme = theme", theme
            )
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            expect(
                page.locator(".dashboard-device-details > span").filter(
                    has_text=re.compile("^Assigned")
                )
            ).to_be_visible()
            page.screenshot(
                path=str(output / f"dashboard-{width}-{theme}.png"), full_page=True
            )
        checks.append(
            "768/390/320 CSS-pixel layouts and dark theme without horizontal overflow"
        )

        page.get_by_label("From", exact=True).fill("2024-01-01")
        page.get_by_label("To", exact=True).fill("2025-01-02")
        expect(
            page.get_by_text("Choose a date range of at most 366 days.")
        ).to_be_visible()
        expect(page.get_by_role("button", name="Apply", exact=True)).to_be_disabled()
        assert len(calls) == 2
        page.get_by_label("From", exact=True).fill("2026-11-01")
        page.get_by_label("To", exact=True).fill("2026-11-10")
        page.get_by_role("button", name="Apply", exact=True).click()
        expect(page.locator(".dashboard-kpi")).to_have_count(6)
        assert calls[-1]["query"] == "date_from=2026-11-01&date_to=2026-11-10"
        checks.append(
            "oversized date range blocked locally; valid UTC filters preserved"
        )

        mode = "error"
        page.clock.run_for(30010)
        expect(page.get_by_role("alert")).to_contain_text(
            "Dashboard summary could not be loaded"
        )
        expect(page.locator(".dashboard-kpi")).to_have_count(0)
        page.screenshot(path=str(output / "api-error.png"), full_page=True)
        mode = "malformed"
        page.get_by_role("button", name="Retry summary").click()
        expect(page.get_by_role("alert")).to_be_visible()
        expect(page.locator(".dashboard-kpi")).to_have_count(0)
        mode = "empty"
        page.get_by_role("button", name="Retry summary").click()
        expect(
            page.get_by_text("No managed devices in your authorized scope.")
        ).to_be_visible()
        page.screenshot(path=str(output / "empty.png"), full_page=True)
        checks.append(
            "API failure, malformed response and retry to genuine empty state"
        )

        mode = "large"
        page.goto(url, wait_until="domcontentloaded")
        expect(
            page.get_by_role("link", name="Employees: 1234567890", exact=True)
        ).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=str(output / "large-counts.png"), full_page=True)
        page.goto(url + "?restricted=1", wait_until="domcontentloaded")
        expect(page.locator(".dashboard-kpi")).to_have_count(6)
        expect(page.locator(".dashboard-kpi a")).to_have_count(0)
        expect(page.locator("a.dashboard-kpi")).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.locator(".dashboard-kpi__restricted")).to_have_count(2)
        page.keyboard.press("Tab")
        assert page.get_by_label("From", exact=True).evaluate(
            "el => el === document.activeElement"
        )
        # Chrome's native date input tabs through internal date segments first.
        for _ in range(8):
            page.keyboard.press("Tab")
            if page.get_by_label("To", exact=True).evaluate(
                "el => el === document.activeElement"
            ):
                break
        assert page.get_by_label("To", exact=True).evaluate(
            "el => el === document.activeElement"
        )
        page.screenshot(
            path=str(output / "restricted-large-counts.png"), full_page=True
        )
        checks.append(
            "restricted destinations stay noninteractive; large counts fit; keyboard reaches date controls"
        )
        assert not unexpected, unexpected
        assert not errors, errors
        report = {
            "checks_passed": checks,
            "api_requests_intercepted": len(calls),
            "unexpected_requests": unexpected,
            "browser_errors": errors,
            "browser": browser.version,
            "platform": page.evaluate("navigator.platform"),
            "scope": "synthetic Dashboard component with existing shared CSS; no backend or authenticated shell",
            "zoom": "100%; device scale factor 1; physical display/RDP not evaluated",
        }
        (output / "results.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8"
        )
        print(json.dumps(report, indent=2))
        context.close()
        browser.close()


if __name__ == "__main__":
    main()

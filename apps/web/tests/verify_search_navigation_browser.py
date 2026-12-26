"""Production React navigation with intercepted synthetic reads; no live API."""

import argparse
import json
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_design_system_browser import EXTRA_FETCH
from verify_initial_loading_browser import FETCH

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://navigation.test"
READS = r"""
(() => {
const previous=window.fetch;
window.navigationWrites=[]; window.navigationSearch=[];
window.fetch=async(input,init={})=>{
 const u=new URL(input,location.href),path=u.pathname.replace('/api/v1','');
 if(init.method==='POST' && path==='/auth/activity')return new Response(JSON.stringify({data:{timeout_seconds:900,remaining_seconds:900}}),{headers:{'Content-Type':'application/json'}});
 if(init.method && init.method!=='GET') {window.navigationWrites.push(path);throw Error('No mutations in navigation tests')}
 let data;
 if(path==='/settings/organization')data={name:'Synthetic Organization',contact_email:null,timezone:'Asia/Kolkata',theme:'light',logo_url:null,updated_at:'2026-11-15T00:00:00Z'};
 else if(path==='/auth/password-policy')data={min_length:14,max_length:128,require_categories:true};
 else if(path==='/departments/dep-0')data=dep[0];
 else if(path==='/employees/directory' && u.searchParams.get('department_id')) {
  const records=emp.filter(e=>e.department_id===u.searchParams.get('department_id')); const page=Number(u.searchParams.get('page')||1), size=Number(u.searchParams.get('page_size')||20);
  data={items:records.slice((page-1)*size,page*size).map(e=>({...e,device_summary:{id:e.device_ids[0],hostname:e.device_hostnames[0],connection_status:'online'}})),total:records.length,page,page_size:size,counts:{total:records.length,active:records.length,inactive:0}};
 }
 else if(path==='/employees/id/employee-0')data={...emp[0],assignment:{device_id:'device-0',device_hostname:dev[0].hostname,assigned_at:'2026-11-01T00:00:00Z'},devices:[dev[0]],created_at:'2026-11-01T00:00:00Z'};
 else if(path==='/employees/id/employee-0/devices')data=[{...dev[0],agent_version:'synthetic',assigned_at:'2026-11-01T00:00:00Z',first_seen_at:'2026-11-01T00:00:00Z'}];
 else if(path==='/devices/device-0')data={...dev[0],assignment_history:[],local_ip_addresses:[],diagnostic_codes:[]};
 else if(path==='/devices/unassigned')data={...dev[0],id:'unassigned',device_uid:'synthetic-unassigned',employee_id:null,department_id:null,assignment_history:[],local_ip_addresses:[],diagnostic_codes:[],enrollment_status:'unassigned'};
 else if(path.endsWith('/directory') && u.searchParams.get('q')) {
  window.navigationSearch.push({path,query:u.search});
  const items=path==='/employees/directory'?[emp[0]]:path==='/departments/directory'?[dep[0]]:[dev[0],{...dev[1],id:'unassigned',hostname:'Synthetic Unassigned',employee_id:null,department_id:null}];
  data={items,total:items.length,page:1,page_size:20,counts:{total:items.length,active:items.length}};
 }
 if(data!==undefined)return new Response(JSON.stringify({data}),{headers:{'Content-Type':'application/json'}});
 return previous(input,init);
};
})();
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    out, assets = args.output.resolve(), args.assets.resolve()
    assert ROOT not in out.parents and ROOT not in assets.parents
    out.mkdir(parents=True, exist_ok=False)
    checks, errors, network = [], [], []

    def check(name, value):
        checks.append({"check": name, "passed": bool(value)})
        (out / "progress.json").write_text(
            json.dumps(checks, indent=2), encoding="utf-8"
        )
        assert value, name

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome", headless=True, args=["--disable-gpu"]
        )
        for theme in ["light", "dark"]:
            for width in [320, 390, 768, 1024, 1440]:
                tag = f"{theme}-{width}"
                context = browser.new_context(
                    viewport={"width": width, "height": 1000}, service_workers="block"
                )
                context.add_init_script(
                    FETCH
                    + EXTRA_FETCH
                    + READS
                    + f"localStorage.setItem('lingaasys-theme','{theme}');"
                )

                def intercept(route):
                    file = (
                        assets
                        / (
                            unquote(urlparse(route.request.url).path).lstrip("/")
                            or "index.html"
                        )
                    ).resolve()
                    if (
                        route.request.url.startswith(ORIGIN + "/")
                        and file.is_relative_to(assets)
                        and file.is_file()
                    ):
                        route.fulfill(path=file)
                    else:
                        network.append(route.request.url)
                        route.abort()

                context.route("**/*", intercept)
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(ORIGIN + "/?session=1#/dashboard")
                search = page.locator("#top-search")
                expect(search).to_be_visible()

                def results(query="synthetic", *, search=search, page=page):
                    search.fill(query)
                    links = page.locator(".topbar .global-search__results a")
                    expect(links).to_have_count(4)
                    return links

                links = results()
                search.press("Escape")
                expect(search).to_be_focused()
                expect(search).to_have_value("synthetic")
                expect(search).to_have_attribute("aria-expanded", "false")
                check(
                    tag + " Escape closes without focus/query loss",
                    page.locator(".topbar .global-search__results").count() == 0,
                )
                links = results("another")
                search.press("ArrowDown")
                expect(links.nth(0)).to_be_focused()
                links.nth(0).press("ArrowUp")
                expect(links.nth(3)).to_be_focused()
                links.nth(3).press("Escape")
                expect(search).to_be_focused()
                check(tag + " Arrow navigation and result Escape", True)
                links = results("tab-exit")
                links.nth(3).focus()
                links.nth(3).press("Tab")
                clear = page.get_by_role("button", name="Clear search", exact=True)
                expect(clear).to_be_focused()
                clear.press("Tab")
                check(
                    tag + " Tab leaves results without a trap",
                    page.evaluate(
                        "document.activeElement!==document.body && !document.activeElement.closest('.global-search')"
                    ),
                )
                links = results("third")
                search.press("Tab")
                expect(links.nth(0)).to_be_focused()
                check(
                    tag + " visible keyboard result focus",
                    links.nth(0).evaluate(
                        "e=>getComputedStyle(e).outlineStyle!=='none'"
                    ),
                )
                links.nth(0).press("Shift+Tab")
                expect(search).to_be_focused()
                page.get_by_role("button", name="Clear search", exact=True).click()
                expect(search).to_be_focused()
                expect(search).to_have_value("")
                check(tag + " natural Tab and clear control", True)

                links = results("employee")
                expected = links.nth(0).get_attribute("href")
                search.press("Enter")
                page.wait_for_function(
                    "expected=>location.hash===expected", arg=expected
                )
                expect(page.locator("#main-content h1")).to_contain_text(
                    "Synthetic Employee 0"
                )
                expect(
                    page.locator('.nav-link--active[href="#/employees"]')
                ).to_have_count(1)
                check(
                    tag + " Enter opens employee context",
                    "department=dep-0" in page.url,
                )
                links = results("same")
                search.press("ArrowDown")
                links.nth(0).press("Enter")
                expect(search).to_be_focused()
                check(tag + " same-route search retains usable focus", True)

                links = results("endpoint")
                assigned = links.nth(1)
                expected = assigned.get_attribute("href")
                assigned.focus()
                assigned.press("Enter")
                page.wait_for_function(
                    "expected=>location.hash===expected", arg=expected
                )
                check(
                    tag + " assigned endpoint retains employee/device/department",
                    all(
                        value in page.url
                        for value in [
                            "employee-0",
                            "device=device-0",
                            "department=dep-0",
                        ]
                    ),
                )
                links = results("unassigned")
                expected = links.nth(2).get_attribute("href")
                links.nth(2).click()
                page.wait_for_function(
                    "expected=>location.hash===expected", arg=expected
                )
                expect(page.get_by_role("dialog")).to_be_visible()
                check(
                    tag + " Unassigned result preserves device filter",
                    "status=unassigned" in page.url and "device=unassigned" in page.url,
                )
                page.keyboard.press("Escape")

                # Existing full-card anchors, never rewritten by this phase.
                page.evaluate("location.hash='#/dashboard'")
                cards = page.locator("a.dashboard-kpi")
                expect(cards).to_have_count(6)
                check(
                    tag + " KPI card has no nested control",
                    cards.locator("a,button,input").count() == 0,
                )
                if width == 390:
                    cards.first.hover()
                    check(
                        tag + " reduced-motion card hover",
                        cards.first.evaluate(
                            "e=>getComputedStyle(e).transform==='none'"
                        ),
                    )
                target = cards.first.get_attribute("href")
                cards.first.click(position={"x": 5, "y": 5})
                page.wait_for_function("expected=>location.hash===expected", arg=target)
                page.evaluate(
                    "location.hash='#/departments?department=dep-0&section=employees'"
                )
                employee_cards = page.locator("a.org-dept__employee-card")
                expect(employee_cards.first).to_be_visible()
                check(
                    tag + " employee card has no nested control",
                    employee_cards.locator("a,button,input").count() == 0,
                )
                employee_cards.first.focus()
                target = employee_cards.first.get_attribute("href")
                employee_cards.first.press("Enter")
                page.wait_for_function("expected=>location.hash===expected", arg=target)
                check(
                    tag + " employee card keyboard navigation",
                    "department=dep-0" in page.url,
                )

                # Real hash history and mobile/sidebar navigation through existing links.
                for route, heading in [
                    ("devices", "Devices"),
                    ("departments", "Departments"),
                    ("reports", "Reports"),
                    ("settings", "Settings"),
                ]:
                    if page.get_by_role(
                        "button", name="Open menu", exact=True
                    ).is_visible():
                        page.get_by_role("button", name="Open menu", exact=True).click()
                    link = page.locator(f'.sidebar .nav-link[href="#/{route}"]')
                    link.focus()
                    link.press("Enter")
                    expect(page.locator("#main-content h1")).to_contain_text(heading)
                    expect(link).to_have_class("nav-link nav-link--active")
                    check(tag + " sidebar " + route, True)
                page.go_back()
                expect(page.locator("#main-content h1")).to_contain_text("Reports")
                page.go_forward()
                expect(page.locator("#main-content h1")).to_contain_text("Settings")
                check(tag + " Back/Forward uses existing hash history", True)
                if page.get_by_role(
                    "button", name="Open menu", exact=True
                ).is_visible():
                    page.get_by_role("button", name="Open menu", exact=True).click()
                page.get_by_role("button", name="Account menu", exact=True).click()
                page.get_by_role("link", name="My Account", exact=True).click()
                expect(page.locator("#main-content h1")).to_contain_text(
                    "Account Security"
                )
                check(
                    tag + " My Account menu destination", page.url.endswith("#/account")
                )
                check(
                    tag + " no horizontal document overflow",
                    page.evaluate("document.documentElement.scrollWidth<=innerWidth"),
                )
                check(
                    tag + " no synthetic mutation",
                    page.evaluate("navigationWrites.length===0"),
                )
                check(
                    tag + " all fixture routes handled",
                    page.evaluate("fixture.unknown.length===0"),
                )
                page.evaluate("async()=>{await document.fonts.ready}")
                page.screenshot(
                    path=str(out / (tag + ".png")),
                    full_page=True,
                    animations="disabled",
                )
                context.close()
        context = browser.new_context(service_workers="block")
        context.add_init_script(FETCH + EXTRA_FETCH + READS)
        context.route("**/*", intercept)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(ORIGIN + "/?session=1&restricted=1#/dashboard")
        expect(page.locator(".topbar")).to_be_visible()
        check(
            "restricted user has no search control",
            page.locator("#top-search").count() == 0,
        )
        check(
            "restricted search makes no unauthorized directory request",
            page.evaluate("navigationSearch.length===0"),
        )
        context.close()
        browser.close()
    check("no page errors", not errors)
    check("no native network", not network)
    (out / "results.json").write_text(
        json.dumps(
            {
                "checks": checks,
                "errors": errors,
                "network": network,
                "synthetic_responses": True,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{len(checks)} navigation checks passed")


if __name__ == "__main__":
    main()

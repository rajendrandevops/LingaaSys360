"""Actual App shell and representative pages; synthetic APIs, no services/secrets."""

import argparse
import json
import re
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_initial_loading_browser import BUILD, FETCH, ORIGIN, ROOT
from verify_responsive_workspace_browser import CSS_FILES

EXTRA_FETCH = r"""
window.shellReads=[];window.shellWrites=[];
const coreFetch=window.fetch;
window.fetch=async(input,init={})=>{
const u=new URL(input,location.href),path=u.pathname.replace('/api/v1','');
const data={
'/admin/roles':[{id:'business-role',name:'Employee',description:'Synthetic business role',permission_keys:[],user_count:1,built_in:false}],
'/admin/users/directory':{items:[{id:'synthetic-managed',username:'fixture.employee',display_name:'Synthetic Managed Account',email:'fixture@example.test',roles:['Employee'],permissions:[],is_super_admin:false,is_active:true,two_factor_required:false,two_factor_method:'none',security_generation:1,account_status:'active',email_verified_at:null,last_login_at:null}],total:1,page:1,page_size:20,counts:{total:1,active:1,inactive:0}},
'/settings/security':{session_timeout_minutes:15,password_expiry_days:90},
'/auth/totp/status':{status:'enabled'},'/auth/two-factor/methods':{totp:true,webauthn:false},
'/governance/reports':{items:[{id:'synthetic-report',hostname:'Synthetic Endpoint',device_uid:'synthetic-device-identity',department_name:'Synthetic Department',connection_status:'online',last_seen_at:'2026-11-10T12:00:00Z'}],columns:['hostname','device_uid','department_name','connection_status','last_seen_at'],total:1,page:1,page_size:20,export_formats:['csv'],scope_notice:'Synthetic scope only.'}
};
if(path in data){if(init.method&&init.method!=='GET'){window.shellWrites.push(path);throw new Error('No mutations allowed in shell fixtures')}window.shellReads.push({path,query:u.search});return new Response(JSON.stringify({data:data[path]}),{headers:{'Content-Type':'application/json'}})}
return coreFetch(input,init);
};
"""


def contrast(a, b):
    def luminance(value):
        rgb = [float(v) / 255 for v in re.findall(r"[\d.]+", value)[:3]]
        rgb = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in rgb]
        return sum(v * w for v, w in zip(rgb, [0.2126, 0.7152, 0.0722]))

    low, high = sorted([luminance(a), luminance(b)])
    return (high + 0.05) / (low + 0.05)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    assert out != ROOT and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(out), str(args.before or ""), "false"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=60,
    )
    css = []
    for rel in CSS_FILES:
        original = args.before / "apps/web/src" / rel if args.before else None
        css.append(
            (
                original
                if original and original.exists()
                else ROOT / "apps/web/src" / rel
            ).read_text(encoding="utf-8-sig")
        )
    html = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
        + "\n".join(css)
        + '</style><div id="root"></div><script>'
        + (out / "fixture.js").read_text(encoding="utf8")
        + "</script></html>"
    )
    checks, records, errors, network = [], [], [], []

    def check(name, value):
        checks.append({"case": name, "passed": bool(value)})
        assert value, name

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        def start(route, theme, width, pinned=True, restricted=False):
            c = browser.new_context(
                viewport={"width": width, "height": 1000},
                device_scale_factor=1,
                service_workers="block",
            )
            c.add_init_script(
                FETCH
                + "\n"
                + EXTRA_FETCH
                + "\n"
                + "localStorage.setItem('lingaasys-theme',"
                + json.dumps(theme)
                + ");localStorage.setItem('lingaasys-sidebar-pinned',"
                + json.dumps(str(pinned).lower())
                + ");"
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
            page.goto(
                ORIGIN
                + "/?session=1"
                + ("&restricted=1" if restricted else "")
                + "#/"
                + route
            )
            expect(page.locator(".topbar")).to_be_visible()
            expect(page.locator("#main-content h1")).to_be_visible()
            if route == "dashboard":
                expect(page.locator(".dashboard-kpi")).to_have_count(6)
            elif route == "user-management":
                expect(
                    page.get_by_text("Synthetic Managed Account", exact=True)
                ).to_be_visible()
            elif route == "reports":
                expect(page.locator(".reports-table")).to_be_visible()
            elif route == "devices":
                expect(
                    page.locator(
                        ".device-category-grid,.devices-table,.ops-metrics--devices"
                    ).first
                ).to_be_visible()
            elif route.startswith("settings"):
                expect(
                    page.get_by_role("button", name="Replace authenticator", exact=True)
                ).to_be_visible()
            page.mouse.move(width - 10, 950)
            page.wait_for_timeout(400)
            page.evaluate(
                "async()=>{await document.fonts.ready;await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame)}"
            )
            return c, page

        def measure(page):
            return page.evaluate(
                """()=>{const rect=e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height,center:r.y+r.height/2}};const s=document.querySelector('#top-search'),t=document.querySelector('.theme-toggle'),side=document.querySelector('.sidebar'),nav=document.querySelector('.nav-link--active'),panel=document.querySelector('.ops-panel,.dashboard-kpi');return {width:innerWidth,scroll:document.documentElement.scrollWidth,header:rect(document.querySelector('.topbar')),search:s?rect(s):null,theme:rect(t),sidebar:rect(side),sidebarColor:getComputedStyle(side).color,sidebarBackground:getComputedStyle(side).backgroundColor,activeColor:getComputedStyle(nav).color,activeBackground:getComputedStyle(nav).backgroundColor,panelColor:panel?getComputedStyle(panel).color:null,panelBackground:panel?getComputedStyle(panel).backgroundColor:null,searchPosition:s?getComputedStyle(s).position:null,canvas:getComputedStyle(document.querySelector('.app-shell')).backgroundColor,dpr:devicePixelRatio,scale:visualViewport.scale,zoom:getComputedStyle(document.documentElement).zoom,visibleRoutes:[...document.querySelectorAll('.nav-link')].map(e=>e.getAttribute('href'))}}"""
            )

        try:
            for route in [
                "dashboard",
                "user-management",
                "settings?section=security",
                "devices",
                "reports",
            ]:
                for theme in ["light", "dark"]:
                    for width in [320, 390, 768, 1024, 1440]:
                        name = (
                            route.replace("?section=", "-")
                            + "-"
                            + theme
                            + "-"
                            + str(width)
                        )
                        c, page = start(route, theme, width)
                        row = measure(page)
                        if not args.before:
                            check(name + " document fits", row["scroll"] <= width)
                            check(
                                name + " matched header controls",
                                abs(row["search"]["center"] - row["theme"]["center"])
                                < 1
                                and abs(row["search"]["height"] - 42) < 1
                                and row["theme"]["height"] == 42,
                            )
                            check(
                                name + " sidebar text contrast",
                                contrast(row["sidebarColor"], row["sidebarBackground"])
                                >= 4.5,
                            )
                            check(
                                name + " active contrast",
                                contrast(row["activeColor"], row["activeBackground"])
                                >= 4.5,
                            )
                        check(
                            name + " no operational mutations",
                            page.evaluate(
                                "shellWrites.length===0&&fixture.unknown.length===0"
                            ),
                        )
                        page.screenshot(
                            path=str(out / (name + ".png")),
                            full_page=True,
                            animations="disabled",
                        )
                        records.append({"case": name, **row})
                        if route == "dashboard":
                            search = page.get_by_label(
                                "Global employee and device search", exact=True
                            )
                            search.focus()
                            page.wait_for_timeout(100)
                            focused = measure(page)
                            if not args.before:
                                check(
                                    name + " focus does not move header",
                                    abs(focused["search"]["x"] - row["search"]["x"]) < 1
                                    and abs(
                                        focused["search"]["width"]
                                        - row["search"]["width"]
                                    )
                                    < 1,
                                )
                                check(
                                    name + " search visible focus",
                                    search.evaluate(
                                        "e=>getComputedStyle(e).outlineStyle!=='none'"
                                    ),
                                )
                            search.fill("Synthetic")
                            expect(
                                page.locator("#top-search-results a").first
                            ).to_be_visible()
                            check(
                                name + " search semantics preserved",
                                page.evaluate(
                                    "fixture.calls.some(c=>c.path==='/employees/directory'&&new URLSearchParams(c.query).get('q')==='Synthetic')"
                                ),
                            )
                            search.fill("")
                            search.blur()
                            if not args.before and width == 1440:
                                pairs = page.evaluate(
                                    """()=>{const pairs=[['text','--ds-text','--ds-surface',4.5],['muted','--ds-text-secondary','--ds-surface',4.5],['disabled','--ds-text-disabled','--ds-surface-nested',4.5],['action','--ds-on-action','--ds-action',4.5],['success','--ds-success','--ds-success-bg',4.5],['warning','--ds-warning','--ds-warning-bg',4.5],['danger','--ds-danger','--ds-danger-bg',4.5],['info','--ds-info','--ds-info-bg',4.5],['focus','--ds-focus','--ds-surface',3],['control border','--ds-control-border','--ds-surface',3]];return pairs.map(([name,fg,bg,min])=>{const p=document.createElement('span');p.style.color=`var(${fg})`;p.style.backgroundColor=`var(${bg})`;document.body.append(p);const s=getComputedStyle(p),r={name,foreground:s.color,background:s.backgroundColor,min};p.remove();return r})}"""
                                )
                                for pair in pairs:
                                    pair["ratio"] = contrast(
                                        pair["foreground"], pair["background"]
                                    )
                                    check(
                                        theme + " palette " + pair["name"],
                                        pair["ratio"] >= pair["min"],
                                    )
                                (out / (theme + "-contrast.json")).write_text(
                                    json.dumps(pairs, indent=2), encoding="utf8"
                                )
                            toggle = page.get_by_role(
                                "button",
                                name="Switch to "
                                + ("dark" if theme == "light" else "light")
                                + " mode",
                                exact=True,
                            )
                            toggle.click()
                            expect(page.locator("html")).to_have_attribute(
                                "data-theme", "dark" if theme == "light" else "light"
                            )
                            page.get_by_role(
                                "button",
                                name="Switch to " + theme + " mode",
                                exact=True,
                            ).click()
                            check(
                                name + " theme callback retained",
                                page.locator("html").get_attribute("data-theme")
                                == theme,
                            )
                            if width <= 800:
                                opener = page.get_by_role(
                                    "button", name="Open menu", exact=True
                                )
                                opener.click()
                                expect(page.locator(".sidebar--open")).to_be_visible()
                                page.screenshot(
                                    path=str(out / (name + "-navigation.png")),
                                    full_page=True,
                                    animations="disabled",
                                )
                                page.keyboard.press("Escape")
                                expect(opener).to_be_focused()
                                check(
                                    name + " navigation dismissal",
                                    page.locator(".sidebar--open").count() == 0,
                                )
                        c.close()
            for theme in ["light", "dark"]:
                for width in [1024, 1440]:
                    c, page = start("dashboard", theme, width, pinned=False)
                    row = measure(page)
                    records.append({"case": f"collapsed-{theme}-{width}", **row})
                    page.screenshot(
                        path=str(out / f"collapsed-{theme}-{width}.png"),
                        full_page=True,
                        animations="disabled",
                    )
                    check(
                        f"collapsed-{theme}-{width} rail retained",
                        abs(row["sidebar"]["width"] - 76) < 1,
                    )
                    if not args.before:
                        check(
                            f"collapsed-{theme}-{width} centered icons",
                            page.locator(".nav-link svg").evaluate_all(
                                "es=>es.every(e=>{const r=e.getBoundingClientRect(),s=document.querySelector('.sidebar').getBoundingClientRect();return Math.abs(r.x+r.width/2-(s.x+s.width/2))<1&&r.width===20&&r.height===20})"
                            ),
                        )
                    page.locator(".nav-link").first.focus()
                    page.wait_for_timeout(350)
                    check(
                        f"collapsed-{theme}-{width} keyboard expansion",
                        page.locator(".sidebar").evaluate(
                            "e=>e.getBoundingClientRect().width>=259"
                        ),
                    )
                    c.close()
            c, page = start("dashboard", "light", 1440, restricted=True)
            check(
                "restricted navigation unchanged",
                page.locator(".nav-link").evaluate_all(
                    "es=>JSON.stringify(es.map(e=>e.getAttribute('href')))===JSON.stringify(['#/dashboard','#/settings'])"
                ),
            )
            c.close()
            check("no unexpected native network", not network)
            check("no page exceptions", not errors)
        finally:
            (out / "results.json").write_text(
                json.dumps(
                    {
                        "checks": checks,
                        "records": records,
                        "errors": errors,
                        "network": network,
                        "browser": browser.version,
                        "baseline": bool(args.before),
                    },
                    indent=2,
                ),
                encoding="utf8",
            )
            browser.close()
    print(json.dumps({"passed": len(checks), "contexts": len(records)}))


if __name__ == "__main__":
    main()

"""Actual Agent Management UI with synthetic read-only inventory; no endpoint I/O."""

import argparse
import json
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
from verify_responsive_workspace_browser import CSS_FILES

FIXTURE = r"""
const priorFetch=window.fetch,mode=params.get('mode')||'short';window.agentCalls=[];
window.fetch=async(input,init={})=>{
 const url=new URL(input,location.href),path=url.pathname.replace('/api/v1',''),method=init.method||'GET';
 window.agentCalls.push({path,query:url.search,method});
 const respond=(data,status=200)=>new Response(JSON.stringify(status>=400?{error:{code:'synthetic_unavailable',message:'Synthetic agent inventory unavailable'}}:{data}),{status,headers:{'Content-Type':'application/json'}});
 if(method!=='GET'&&path!=='/auth/activity')throw new Error('Unexpected agent write');
 if(path==='/agent-artifacts')return respond([]);
 if(path==='/devices/directory'){
  if(mode==='loading')return new Promise(()=>{});if(mode==='error')return respond(null,503);
  const long=mode==='long';const items=mode==='empty'?[]:[{id:'synthetic-device',hostname:long?'ENDPOINT-'+ 'H'.repeat(248):'Synthetic endpoint',device_uid:long?'synthetic-'+ 'I'.repeat(280):'synthetic-identity',enrollment_status:'assigned',connection_status:'offline',agent_version:long?'synthetic-version-'+ 'V'.repeat(240):'0.1.0',last_seen_at:'2026-11-13T00:00:00Z',agent_health:'unknown',service_status:'unknown',inventory_status:'unknown',employee_id:'synthetic-employee',department_id:'synthetic-department',employee_name:'Synthetic employee'}];
  return respond({items,total:items.length,page:1,page_size:20,counts:{}});
 }
 return priorFetch(input,init);
};
"""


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
    document = (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"><style>'
        + "\n".join(css)
        + '</style><div id="root"></div><script>'
        + (out / "fixture.js").read_text(encoding="utf-8")
        + "</script></html>"
    )
    checks, records, errors, network = [], [], [], []

    def check(label, value):
        checks.append({"case": label, "passed": bool(value)})
        assert value, label

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            for theme in ("light", "dark"):
                for width, mode in [
                    *[(w, m) for w in (320, 390, 768, 1440) for m in ("short", "long")],
                    (390, "empty"),
                    (390, "error"),
                    (390, "loading"),
                ]:
                    name = f"agents-{theme}-{width}-{mode}"
                    context = browser.new_context(
                        viewport={"width": width, "height": 1000},
                        service_workers="block",
                    )
                    context.add_init_script(
                        FETCH
                        + FIXTURE
                        + "localStorage.setItem('lingaasys-theme',"
                        + json.dumps(theme)
                        + ");localStorage.setItem('lingaasys-sidebar-pinned','true');"
                    )

                    def intercept(route):
                        if route.request.resource_type == "document":
                            route.fulfill(content_type="text/html", body=document)
                        elif route.request.url.endswith(
                            (
                                "/brand/lingaasys360-logo.png",
                                "/brand/lingaasys-infinity.png",
                            )
                        ):
                            route.fulfill(
                                content_type="image/png",
                                body=(
                                    ROOT
                                    / "apps/web/public/brand"
                                    / route.request.url.rsplit("/", 1)[-1]
                                ).read_bytes(),
                            )
                        else:
                            network.append(route.request.url)
                            route.abort()

                    context.route("**/*", intercept)
                    page = context.new_page()
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.goto(
                        ORIGIN + "/?session=1&mode=" + mode + "#/agent-management"
                    )
                    inventory = page.get_by_role(
                        "region", name="Agent inventory and version status"
                    )
                    expect(inventory).to_be_visible()
                    if mode in {"short", "long"}:
                        expect(inventory.locator("tbody tr")).to_have_count(1)
                    elif mode == "empty":
                        expect(
                            inventory.get_by_text(
                                "No enrolled endpoints match", exact=False
                            )
                        ).to_be_visible()
                    elif mode == "error":
                        expect(inventory.get_by_role("alert")).to_be_visible()
                    else:
                        expect(inventory.get_by_role("status")).to_be_visible()
                    if args.before:
                        page.evaluate(
                            "async()=>{await document.fonts.ready;document.getAnimations().filter(a=>a.effect?.getComputedTiming().iterations!==Infinity).forEach(a=>a.finish());await new Promise(requestAnimationFrame)}"
                        )
                        page.screenshot(path=str(out / (name + ".png")), full_page=True)
                    else:
                        capture_settled_screenshot(
                            page, out / (name + ".png"), full_page=True
                        )
                    dimensions = page.evaluate(
                        """() => ({document:document.documentElement.scrollWidth,viewport:innerWidth,
                        mainHeight:document.querySelector('#main-content').getBoundingClientRect().height,
                        tableWidth:document.querySelector('.agent-inventory-table table')?.getBoundingClientRect().width,
                        rowHeight:document.querySelector('.agent-inventory-table tbody tr')?.getBoundingClientRect().height})"""
                    )
                    records.append({"case": name, **dimensions})
                    if not args.before:
                        summary = page.locator(".agent-release-history summary")
                        summary.focus()
                        page.keyboard.press("Enter")
                        check(
                            name + " release help opens",
                            page.locator(".agent-release-history").evaluate(
                                "el=>el.open"
                            ),
                        )
                        check(
                            name + " help retains focus",
                            summary.evaluate("el=>el===document.activeElement"),
                        )
                        page.keyboard.press("Enter")
                        check(
                            name + " release help closes",
                            not page.locator(".agent-release-history").evaluate(
                                "el=>el.open"
                            ),
                        )
                        check(
                            name + " document fits", dimensions["document"] <= width + 1
                        )
                        expect(
                            page.get_by_role(
                                "heading", name="Endpoint protection limits"
                            )
                        ).to_be_visible()
                        check(
                            name + " no uninstall-code button",
                            page.get_by_role(
                                "button", name="uninstall", exact=False
                            ).count()
                            == 0,
                        )
                    if mode in {"short", "long"}:
                        scroller = page.get_by_role(
                            "region", name="Agent inventory table", exact=True
                        )
                        scroller.focus()
                        if not args.before:
                            check(
                                name + " visible table focus",
                                scroller.evaluate(
                                    "el=>getComputedStyle(el).outlineStyle!=='none'"
                                ),
                            )
                        scroller.evaluate("el=>el.scrollLeft=0")
                        page.keyboard.press("ArrowRight")
                        page.wait_for_timeout(180)
                        overflow = scroller.evaluate(
                            "el=>el.scrollWidth>el.clientWidth+1"
                        )
                        check(
                            name + " keyboard scroll",
                            not overflow or scroller.evaluate("el=>el.scrollLeft>0"),
                        )
                        field = inventory.get_by_label("Search endpoints")
                        field.fill("Synthetic query")
                        page.wait_for_function(
                            "agentCalls.some(c=>c.path==='/devices/directory'&&c.query.includes('Synthetic'))"
                        )
                        check(name + " search forwarded", True)
                        check(
                            name + " safe context link",
                            inventory.get_by_role("link", name="Employee 360 security")
                            .get_attribute("href")
                            .startswith("#/employees/"),
                        )
                    check(
                        name + " no mutations",
                        page.evaluate(
                            "agentCalls.every(c=>c.method==='GET'||c.path==='/auth/activity')"
                        ),
                    )
                    context.close()
            check("no page errors", not errors)
            check("no native network", not network)
            (out / "results.json").write_text(
                json.dumps(
                    {
                        "checks": checks,
                        "layouts": records,
                        "errors": errors,
                        "network": network,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(json.dumps({"checks": len(checks), "contexts": len(records)}))
        finally:
            browser.close()


if __name__ == "__main__":
    main()

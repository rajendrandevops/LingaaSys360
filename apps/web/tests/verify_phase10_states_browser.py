"""Production state/dialog captures and policy CRUD with synthetic responses only."""

import argparse
import json
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_search_navigation_browser import EXTRA_FETCH, FETCH, READS
from verify_ui_refinement_browser import EXTRA

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://states.test"
STATES = r"""
const qualityState=new URLSearchParams(location.search).get('quality-state');
const priorStateFetch=window.fetch;let savedPolicies=[];window.stateWrites=[];
window.fetch=async(input,init={})=>{
 const u=new URL(input,location.href),path=u.pathname.replace('/api/v1','');
 const reply=(data,status=200)=>new Response(JSON.stringify(status>=400?{error:{code:'synthetic_unavailable',message:'Synthetic service unavailable'}}:{data}),{status,headers:{'Content-Type':'application/json'}});
 if(path==='/auth/me'&&['readonly','denied'].includes(qualityState))return reply({...profile(),is_super_admin:false,permissions:qualityState==='denied'?['dashboard:view']:['devices:view','departments:view','employees:view','policies:view'],roles:['Synthetic restricted']});
 if(path==='/devices/directory'){
  if(qualityState==='loading')return new Promise(()=>{});
  if(qualityState==='error')return reply(null,503);
  if(qualityState==='bad-snapshot')return reply({items:dev.slice(0,3),total:3,page:1,page_size:20,as_of:'not-a-timestamp',counts:{'All Devices':3,Assigned:3,Unassigned:0,Online:3,Offline:0,Stale:0,'Never Connected':0,'Needs Attention':0}});
  if(qualityState==='empty')return reply({items:[],total:0,page:1,page_size:20,as_of:'2026-11-21T00:00:00Z',counts:{'All Devices':0,Assigned:0,Unassigned:0,Online:0,Offline:0,Stale:0,'Never Connected':0,'Needs Attention':0}});
 }
 if(path==='/policies/directory')return reply({items:savedPolicies,total:savedPolicies.length,page:1,page_size:20,counts:{total:savedPolicies.length,enabled:savedPolicies.length,disabled:0}});
 if(path==='/policies'&&init.method==='POST') {stateWrites.push('create');const row={...JSON.parse(init.body),id:'synthetic-policy',department_name:null,enforcement_status:'not_enforced',created_at:'2026-11-21T00:00:00Z'};savedPolicies=[row];return reply(row,201)}
 if(path==='/policies/synthetic-policy'&&init.method==='PUT'){stateWrites.push('edit');savedPolicies=[{...savedPolicies[0],...JSON.parse(init.body)}];return reply(savedPolicies[0]);}
 return priorStateFetch(input,init);
};
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assets, out = args.assets.resolve(), args.output.resolve()
    assert ROOT not in assets.parents and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=False)
    checks, errors = [], []

    def check(name, passed):
        checks.append({"check": name, "passed": bool(passed)})
        (out / "progress.json").write_text(
            json.dumps(checks, indent=2), encoding="utf-8"
        )
        assert passed, name

    def serve(route):
        assert route.request.url.startswith(ORIGIN + "/")
        file = (
            assets
            / (unquote(urlparse(route.request.url).path).lstrip("/") or "index.html")
        ).resolve()
        assert assets in file.parents and file.is_file()
        route.fulfill(path=str(file))

    with sync_playwright() as pw:
        b = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        for theme in ("light", "dark"):
            for width in (320, 390, 768, 1024, 1280, 1440, 1920):
                tag = f"{theme}-{width}"
                for state in (
                    "loading",
                    "error",
                    "empty",
                    "bad-snapshot",
                    "readonly",
                    "denied",
                    "normal",
                ):
                    c = b.new_context(
                        viewport={"width": width, "height": 1000},
                        service_workers="block",
                    )
                    c.add_init_script(
                        FETCH
                        + EXTRA_FETCH
                        + READS
                        + EXTRA
                        + STATES
                        + f"localStorage.setItem('lingaasys-theme','{theme}');"
                    )
                    c.route("**/*", serve)
                    page = c.new_page()
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.goto(
                        ORIGIN + "/?session=1&quality-state=" + state + "#/devices"
                    )
                    if state == "loading":
                        expect(
                            page.get_by_text("Loading device inventory", exact=False)
                        ).to_be_visible()
                    elif state == "error":
                        expect(page.get_by_role("alert")).to_contain_text("unavailable")
                    elif state == "empty":
                        expect(
                            page.get_by_role("heading", name="No enrolled devices.")
                        ).to_be_visible()
                    elif state == "denied":
                        expect(
                            page.get_by_role("heading", name="Access restricted")
                        ).to_be_visible()
                        check(
                            tag + " denied route makes no device read",
                            page.evaluate(
                                "!fixture.calls.some(c=>c.path==='/devices/directory')"
                            ),
                        )
                    else:
                        expect(
                            page.locator(".devices-table tbody tr").first
                        ).to_be_visible()
                    if state == "bad-snapshot":
                        expect(
                            page.locator(".devices-page > .ops-actions")
                        ).to_contain_text("time unavailable")
                        check(
                            tag + " malformed snapshot never shows Invalid Date",
                            "Invalid Date"
                            not in page.locator(".devices-page").inner_text(),
                        )
                    page.screenshot(
                        path=str(out / f"devices-{state}-{tag}.png"),
                        animations="disabled",
                    )
                    check(
                        tag + state + " fits",
                        page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth+1"
                        ),
                    )
                    if state == "readonly":
                        check(
                            tag + " readonly mutation denied",
                            all(
                                not e.is_enabled()
                                for e in page.get_by_role(
                                    "button", name="Manage", exact=True
                                ).all()
                            ),
                        )
                    if state == "normal":
                        page.locator(
                            'summary[aria-label="Filter by Department"]'
                        ).click()
                        expect(
                            page.get_by_role(
                                "searchbox", name="Search departments", exact=True
                            )
                        ).to_be_visible()
                        page.screenshot(
                            path=str(out / f"department-picker-{tag}.png"),
                            animations="disabled",
                        )
                        page.keyboard.press("Escape")
                        page.get_by_role(
                            "button", name="Manage", exact=True
                        ).first.click()
                        dialog = page.get_by_role(
                            "dialog", name="Assign Managed Device", exact=True
                        )
                        expect(dialog).to_be_visible()
                        check(
                            tag + " assignment dialog fits",
                            dialog.evaluate(
                                "e=>e.scrollWidth<=e.clientWidth+1 && e.getBoundingClientRect().height<=innerHeight"
                            ),
                        )
                        page.screenshot(
                            path=str(out / f"assignment-dialog-{tag}.png"),
                            animations="disabled",
                        )
                        dialog.get_by_role("button", name="Cancel", exact=True).click()
                        page.get_by_role(
                            "link",
                            name="Open endpoint details for Synthetic Endpoint 0",
                            exact=True,
                        ).click()
                        expect(page.get_by_role("dialog")).to_be_visible()
                        check(
                            tag + " drawer fits",
                            page.get_by_role("dialog").evaluate(
                                "e=>e.scrollWidth<=e.clientWidth+1 && e.getBoundingClientRect().height<=innerHeight"
                            ),
                        )
                        page.screenshot(
                            path=str(out / f"device-drawer-{tag}.png"),
                            animations="disabled",
                        )
                        page.keyboard.press("Escape")
                        page.goto(ORIGIN + "/?session=1&quality-state=normal#/policies")
                        page.get_by_role(
                            "button", name="Create Policy", exact=True
                        ).click()
                        dialog = page.get_by_role("dialog")
                        dialog.get_by_label("Policy Name", exact=True).fill(
                            "Synthetic reviewed policy"
                        )
                        dialog.get_by_label("Domain", exact=True).fill("example.test")
                        page.screenshot(
                            path=str(out / f"policy-create-{tag}.png"),
                            animations="disabled",
                        )
                        dialog.get_by_role(
                            "button", name="Save Policy", exact=True
                        ).click()
                        expect(page.locator("tbody")).to_contain_text(
                            "Synthetic reviewed policy"
                        )
                        page.get_by_role("button", name="Edit", exact=True).click()
                        dialog.get_by_label("Policy Name", exact=True).fill(
                            "Synthetic edited policy"
                        )
                        dialog.get_by_role(
                            "button", name="Save Policy", exact=True
                        ).click()
                        expect(page.locator("tbody")).to_contain_text(
                            "Synthetic edited policy"
                        )
                        check(
                            tag + " policy create/edit server-confirmed",
                            page.evaluate("stateWrites.join(',')==='create,edit'"),
                        )
                        check(
                            tag + " policy remains configuration only",
                            "Configuration only" in page.locator("tbody").inner_text(),
                        )
                        page.screenshot(
                            path=str(out / f"policy-saved-{tag}.png"),
                            animations="disabled",
                        )
                    c.close()
        b.close()
    check("no page errors", not errors)
    (out / "results.json").write_text(
        json.dumps(
            {"checks": checks, "errors": errors, "synthetic_only": True}, indent=2
        ),
        encoding="utf-8",
    )
    print(f"{len(checks)} state/dialog/policy checks passed")


if __name__ == "__main__":
    main()

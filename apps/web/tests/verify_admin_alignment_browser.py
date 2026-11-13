"""Actual React administrative pages, synthetic APIs, no servers or native network."""

import argparse
import json
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_responsive_workspace_browser import CSS_FILES, ROOT

BUILD = r"""
const fs=require('fs'),path=require('path');
const root=process.argv[1],out=process.argv[2],originals=process.argv[3];
const src=path.join(root,'apps/web/src');
const mock=`
const policy={min_length:14,max_length:128,require_categories:true};
const person={id:'synthetic-user',username:'fixture.operator',display_name:window.mode==='long'?'LongSyntheticName'.repeat(12):'Synthetic Operator',email:null,roles:['Operator'],is_super_admin:false,account_status:'active',two_factor_method:'totp',two_factor_required:true,password_policy:policy,last_login_at:null,email_verified_at:null};
const role={id:'synthetic-role',name:'Synthetic Custom Role',description:window.mode==='long'?'LongDescription'.repeat(25):'Reviewed business permissions',user_count:0,permission_keys:['users:view'],built_in:false};
const users=window.mode==='empty'?[]:[person];window.fixtureCalls=[];
const read=async value=>{if(window.mode==='loading')return new Promise(()=>{});if(window.mode==='error')throw new Error('Synthetic request unavailable');return value};
export const api={adminRoles:()=>read([{id:'operator-role',name:'Operator',password_policy:policy}]),adminUserDirectory:()=>read({items:users,total:users.length,page:1,page_size:20}),governanceDirectory:()=>read({items:window.mode==='empty'?[]:[role],total:window.mode==='empty'?0:1,page:1,page_size:20}),permissionCatalog:async()=>[{key:'users:view',label:'View users',description:'Read the directory',category:'Users'}]};
for(const name of ['writeRole','deleteRole','createAdminUser','updateAdminUser','resetAdminPassword','resetAdminTotp','disableAdminTotp','forceAdminPasswordChange','deleteAdminUser'])api[name]=async()=>{window.fixtureCalls.push(name);return person};
export const apiErrorMessage=e=>e.message;
`;
require(path.join(root,'node_modules/esbuild')).build({stdin:{contents:`
import React from 'react';import{createRoot}from'react-dom/client';
import AdministrationPage from ${JSON.stringify(path.join(src,'components/AdministrationPage.tsx'))};
import GovernancePage from ${JSON.stringify(path.join(src,'components/GovernancePage.tsx'))};
import{ToastProvider}from ${JSON.stringify(path.join(src,'components/Toast.tsx'))};
function Fixture(){const[root,setRoot]=React.useState(window.rootActor);window.setRoot=setRoot;const user={id:'synthetic-actor',username:'fixture.actor',display_name:'Synthetic Actor',roles:['Super Admin'],is_super_admin:root,permissions:['users:view','users:edit','users:delete','users:administer','users:create','roles:view','roles:create','roles:edit','roles:delete']};return React.createElement(ToastProvider,null,window.section==='users'?React.createElement(AdministrationPage,{page:'user-management',currentUser:user,headingRef:React.createRef(),onSessionsRevoked:()=>{}}):React.createElement(GovernancePage,{section:'roles',currentUser:user,headingRef:React.createRef()}));}
createRoot(document.getElementById('root')).render(React.createElement(Fixture));
`,resolveDir:root,loader:'tsx'},bundle:true,format:'iife',jsx:'automatic',outfile:path.join(out,'fixture.js'),plugins:[{name:'synthetic-only',setup(b){
b.onResolve({filter:/\/lib\/api\/client$/},()=>({path:'client',namespace:'fixture'}));b.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:mock,loader:'js'}));
b.onResolve({filter:/\.css$/},()=>({path:'css',namespace:'empty'}));b.onResolve({filter:/^\.\/PasskeySecurity$|^\.\/AgentInventory$/},()=>({path:'child',namespace:'empty'}));b.onLoad({filter:/.*/,namespace:'empty'},()=>({contents:'export default ()=>null',loader:'js'}));
if(originals)b.onLoad({filter:/(AdministrationPage|GovernancePage)\.tsx$/},args=>({contents:fs.readFileSync(path.join(originals,'apps/web/src/components',path.basename(args.path)),'utf8'),loader:'tsx',resolveDir:path.dirname(args.path)}));
}}]}).catch(()=>process.exit(1));
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--originals", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    assert out != ROOT and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(out), str(args.originals or "")],
        cwd=ROOT,
        capture_output=True,
        check=True,
        timeout=45,
    )
    styles = []
    for name in CSS_FILES:
        original = args.originals / "apps/web/src" / name if args.originals else None
        source = (
            original if original and original.exists() else ROOT / "apps/web/src" / name
        )
        styles.append(source.read_text(encoding="utf-8-sig"))
    checks, records, errors, network = [], [], [], []

    def check(name, value):
        checks.append({"case": name, "passed": bool(value)})
        assert value, name

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            cases = [
                (section, root, theme, width, "normal")
                for section in ["users", "roles"]
                for root in [True, False]
                for theme in ["light", "dark"]
                for width in [320, 390, 768, 1440]
            ]
            cases += [
                (section, True, theme, 390, state)
                for section in ["users", "roles"]
                for theme in ["light", "dark"]
                for state in ["loading", "empty", "error", "long"]
            ]
            for section, root, theme, width, state in cases:
                name = (
                    f"{section}-{'root' if root else 'nonroot'}-{theme}-{width}-{state}"
                )
                context = browser.new_context(
                    viewport={"width": width, "height": 900},
                    device_scale_factor=1,
                    service_workers="block",
                )
                context.route(
                    "**/*", lambda r: (network.append(r.request.url), r.abort())
                )
                page = context.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_content(
                    '<!doctype html><html lang="en" data-theme="' + theme + '">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    "<style>" + "\n".join(styles) + "</style>"
                    '<main class="page product-page" id="root"></main></html>'
                )
                page.evaluate(
                    "([section,root,mode])=>{window.section=section;window.rootActor=root;window.mode=mode}",
                    [section, root, state],
                )
                page.add_script_tag(
                    content=(out / "fixture.js").read_text(encoding="utf-8")
                )
                expect(page.get_by_role("heading", level=1)).to_be_visible()
                if state in {"normal", "long"}:
                    expect(page.locator("table")).to_be_visible()
                elif state == "error":
                    expect(page.get_by_role("alert").first).to_be_visible()
                elif state == "empty":
                    expect(
                        page.get_by_text("No users match this search.")
                        if section == "users"
                        else page.get_by_text(
                            "No roles & permissions records match these filters."
                        )
                    ).to_be_visible()
                page.evaluate(
                    "async()=>{await document.fonts.ready;await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame)}"
                )
                page.wait_for_timeout(300)
                layout = page.evaluate("""()=>({viewport:innerWidth,scroll:document.documentElement.scrollWidth,
                  rowHeight:document.querySelector('tbody tr')?.getBoundingClientRect().height,
                  tableWidth:document.querySelector('table')?.getBoundingClientRect().width,
                  panelWidth:document.querySelector('.ops-panel')?.getBoundingClientRect().width,
                  dpr:devicePixelRatio,zoom:getComputedStyle(document.documentElement).zoom,
                  scale:visualViewport.scale})""")
                check(name + " document width", layout["scroll"] <= width)
                page.screenshot(path=str(out / (name + ".png")), full_page=True)
                if not args.originals and state == "normal":
                    region = page.locator(".ops-table")
                    region.focus()
                    if region.evaluate("e=>e.scrollWidth>e.clientWidth"):
                        page.keyboard.press("ArrowRight")
                        page.wait_for_timeout(120)
                        check(
                            name + " keyboard table scroll",
                            region.evaluate("e=>e.scrollLeft>0"),
                        )
                    if section == "users":
                        if root:
                            summary = page.locator(".ops-action-menu > summary")
                            summary.focus()
                            page.keyboard.press("Enter")
                            expect(
                                page.get_by_role("button", name="Delete", exact=True)
                            ).to_be_visible()
                            check(
                                name + " keyboard disclosure",
                                page.locator("details[open]").count() == 1,
                            )
                        for label in [
                            "View / Edit",
                            "Delete",
                            "Reset Password",
                            "Reset 2FA",
                            "Disable factor",
                            "Force Password Change",
                            "Disable",
                        ]:
                            check(
                                name + " " + label,
                                page.get_by_role(
                                    "button", name=label, exact=True
                                ).count()
                                == int(root),
                            )
                        check(
                            name + " creation keeps existing permission contract",
                            page.get_by_role(
                                "button", name="Create User", exact=True
                            ).count()
                            == 1,
                        )
                        if root:
                            page.get_by_role(
                                "button", name="View / Edit", exact=True
                            ).click()
                            expect(page.locator("dialog[open]")).to_be_visible()
                            page.evaluate("window.setRoot(false)")
                            expect(page.locator("dialog[open]")).to_have_count(0)
                            check(
                                name + " revoked root user editor closes",
                                page.locator("dialog[open]").count() == 0,
                            )
                    else:
                        for label in ["Create Role", "Edit Role", "Delete Role"]:
                            check(
                                name + " " + label,
                                page.get_by_role(
                                    "button", name=label, exact=True
                                ).count()
                                == int(root),
                            )
                        if root:
                            page.get_by_role(
                                "button", name="Edit Role", exact=True
                            ).click()
                            expect(page.get_by_role("dialog")).to_be_visible()
                            page.screenshot(
                                path=str(out / (name + "-dialog.png")), full_page=True
                            )
                            page.evaluate("window.setRoot(false)")
                            expect(page.locator("dialog[open]")).to_have_count(0)
                            check(
                                name + " revoked root editor closes",
                                page.locator("dialog[open]").count() == 0,
                            )
                    check(
                        name + " no write on render/authority loss",
                        page.evaluate("fixtureCalls.length") == 0,
                    )
                records.append({"case": name, **layout})
                context.close()
            check("no native network", not network)
            check("no browser exceptions", not errors)
        finally:
            (out / "results.json").write_text(
                json.dumps(
                    {
                        "checks": checks,
                        "records": records,
                        "errors": errors,
                        "network": network,
                        "browser": browser.version,
                        "baseline": bool(args.originals),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            browser.close()
    print(json.dumps({"passed": len(checks), "cases": len(records)}))


if __name__ == "__main__":
    main()

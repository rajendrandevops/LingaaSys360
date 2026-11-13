"""Actual AdministrationPage with synthetic API modules and all network blocked.

No application server, database, authentication or normal browser profile is used.
Build output, measurements and screenshots must go to --output outside the repo.
"""

import argparse
import json
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
BUILD = r"""
const fs=require('fs'),path=require('path');
const root=process.argv[1],out=process.argv[2],source=process.argv[3];
const esbuild=require(path.join(root,'node_modules/esbuild'));
const component=path.join(root,'apps/web/src/components/AdministrationPage.tsx');
const mock=`
const policy={min_length:14,max_length:128,require_categories:true};
const person={id:'synthetic-user',username:'fixture.operator',display_name:'Synthetic Operator',email:null,roles:['Operator'],is_super_admin:false,account_status:'active',two_factor_method:'totp',two_factor_required:true,password_policy:policy,last_login_at:null,email_verified_at:null};
let users=[person];window.fixtureCalls=[];
const writes={createAdminUser:(_payload)=>person,updateAdminUser:()=>person,resetAdminPassword:()=>null,setAdminUserDepartments:()=>null,resetAdminTotp:()=>null,disableAdminTotp:()=>null,forceAdminPasswordChange:()=>null,deleteAdminUser:()=>{users=[];return null;}};
export const api={
adminRoles:async()=>[{id:'operator-role',name:'Operator',password_policy:policy}],
adminUserDirectory:async()=>({items:users,total:users.length,page:1,page_size:20}),
departments:async()=>[{id:'synthetic-dept',name:'Synthetic Department',status:'active'}],
adminUserDepartments:async()=>({department_ids:[]}),
adminUserActivity:async()=>({summary:{last_successful_login_at:null,last_logout_at:null,active_session_count:0,two_factor_method:'totp',two_factor_required:true},sessions:[],events:[]}),
};
for(const [name,run] of Object.entries(writes))api[name]=async(...args)=>{window.fixtureCalls.push(name);if(window.fixtureReject)throw new Error('Synthetic save rejected');return run(...args);};
export const apiErrorMessage=(error)=>error.message;
`;
esbuild.buildSync({stdin:{contents:`
import React from 'react';import {createRoot} from 'react-dom/client';
import AdministrationPage from ${JSON.stringify(component)};
import {ToastProvider} from ${JSON.stringify(path.join(root,'apps/web/src/components/Toast.tsx'))};
const user={id:'synthetic-root',username:'fixture.root',display_name:'Synthetic Root',is_super_admin:true,permissions:[]};
createRoot(document.getElementById('root')).render(React.createElement(ToastProvider,null,React.createElement(AdministrationPage,{page:'user-management',currentUser:user,headingRef:React.createRef(),onSessionsRevoked:()=>{throw new Error('Unexpected session operation');}})));
`,resolveDir:root,loader:'tsx'},bundle:true,format:'iife',jsx:'automatic',outfile:path.join(out,'fixture.js'),plugins:[]});
"""
# esbuild's synchronous API cannot use plugins. Build through its async API.
BUILD = BUILD.replace("esbuild.buildSync({", "esbuild.build({").replace(
    "plugins:[]});",
    r"""plugins:[{name:'isolated-fixtures',setup(build){
build.onResolve({filter:/\/lib\/api\/client$/},()=>({path:'client',namespace:'fixture'}));
build.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:mock,loader:'js'}));
build.onResolve({filter:/\.css$/},()=>({path:'css',namespace:'empty'}));
build.onResolve({filter:/^\.\/PasskeySecurity$|^\.\/AgentInventory$/},()=>({path:'child',namespace:'empty'}));
build.onLoad({filter:/.*/,namespace:'empty'},()=>({contents:'export default ()=>null',loader:'js'}));
if(source)build.onLoad({filter:/AdministrationPage\.tsx$/},()=>({contents:fs.readFileSync(source,'utf8'),loader:'tsx',resolveDir:path.dirname(component)}));
}}]}).catch(()=>process.exit(1));""",
)

CASES = [
    ("Create User", "Create Administrative User", False),
    ("View / Edit", "Edit Synthetic Operator", False),
    ("Department Access", "Department access for Synthetic Operator", True),
    ("Reset Password", "Reset Synthetic Operator’s password", True),
    ("View Activity", "Synthetic Operator account activity", False),
    ("Delete", "Delete account?", True),
    ("Reset 2FA", "Reset two-factor authentication?", True),
    ("Disable factor", "Disable enrolled factor?", True),
    ("Force Password Change", "Force password change?", True),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument(
        "--source", type=Path, help="Optional backed-up baseline component"
    )
    args = parser.parse_args()
    output = args.output.resolve()
    if output == ROOT or ROOT in output.parents:
        parser.error("Use an external evidence directory")
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(output), str(args.source or "")],
        cwd=ROOT,
        check=True,
        timeout=40,
        capture_output=True,
    )
    css = "\n".join(
        (ROOT / "apps/web/src" / file).read_text(encoding="utf-8-sig")
        for file in [
            "styles.css",
            "dark.css",
            "components/operations.css",
            "product.css",
            "enterprise.css",
        ]
    )
    checks, observations, errors, requests = [], [], [], []

    def check(name, value):
        checks.append({"case": name, "passed": bool(value)})
        if not value:
            raise AssertionError(name)

    def start(page):
        page.set_content(
            '<html lang="en"><style>'
            + css
            + '</style><main class="page product-page" id="root"></main></html>'
        )
        page.add_script_tag(content=(output / "fixture.js").read_text(encoding="utf-8"))
        expect(
            page.get_by_role("button", name="Create User", exact=True)
        ).to_be_enabled()
        if not args.source:
            expect(page.locator(".ops-action-menu > summary")).to_be_visible()
            page.locator(".ops-action-menu > summary").click()
        expect(
            page.get_by_role("button", name="View / Edit", exact=True)
        ).to_be_visible()

    def open_dialog(page, name):
        opener = page.locator(".ops__heading, .users-table").get_by_role(
            "button", name=name, exact=True
        )
        opener.click()
        dialog = page.locator("dialog[open]")
        expect(dialog).to_be_visible()
        return opener, dialog

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 1000},
            device_scale_factor=1,
            service_workers="block",
        )
        context.route(
            "**/*", lambda route: (requests.append(route.request.url), route.abort())
        )
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            start(page)
            for trigger, title, described in CASES:
                opener, dialog = open_dialog(page, trigger)
                name = dialog.get_attribute("aria-labelledby")
                description = dialog.get_attribute("aria-describedby")
                observations.append(
                    {
                        "trigger": trigger,
                        "heading": dialog.locator("h2").inner_text(),
                        "labelledby": name,
                        "describedby": description,
                    }
                )
                if not args.baseline:
                    expect(dialog).to_have_accessible_name(title)
                    check(
                        title + " has connected visible title",
                        bool(name)
                        and dialog.locator('[id="' + name + '"]').count() == 1,
                    )
                    if described:
                        check(title + " has description", bool(description))
                        expect(dialog).to_have_accessible_description(
                            dialog.locator('[id="' + description + '"]').inner_text()
                        )
                    else:
                        check(
                            title + " omits complex or absent description",
                            description is None,
                        )
                check(
                    title + " enters native modal",
                    dialog.evaluate(
                        "e=>e.matches(':modal') && e.contains(document.activeElement)"
                    ),
                )
                opener.evaluate("e=>e.focus()")
                check(
                    title + " prevents background focus",
                    dialog.evaluate("e=>e.contains(document.activeElement)"),
                )
                for key in ["Tab", "Shift+Tab"]:
                    # Include a complete wrap; native browser chrome may receive
                    # focus at an edge, but inert background controls must not.
                    for step in range(
                        dialog.locator("button, input, select").count() + 3
                    ):
                        page.keyboard.press(key)
                        check(
                            title
                            + " "
                            + key
                            + f" step {step} does not focus background controls",
                            page.evaluate(
                                "document.activeElement===document.body || !!document.activeElement.closest('dialog[open]')"
                            ),
                        )
                page.keyboard.press("Escape")
                expect(dialog).to_have_count(0)
                check(
                    title + " Escape restores opener",
                    opener.evaluate("e=>document.activeElement===e"),
                )
                opener, dialog = open_dialog(page, trigger)
                close = dialog.get_by_role(
                    "button",
                    name="Close" if trigger == "View Activity" else "Cancel",
                    exact=True,
                )
                close.click()
                expect(dialog).to_have_count(0)
                check(
                    title + " Close/Cancel restores opener",
                    opener.evaluate("e=>document.activeElement===e"),
                )

            _, dialog = open_dialog(page, "Create User")
            dialog.get_by_role("button", name="Save User", exact=True).click()
            expect(dialog.get_by_role("alert")).to_contain_text("Enter a display name")
            check(
                "invalid form does not call mutation API",
                page.evaluate("fixtureCalls.length===0"),
            )
            dialog.get_by_label("Username", exact=True).fill("synthetic.new")
            dialog.get_by_label("Display Name", exact=True).fill("Synthetic New")
            dialog.get_by_label("Role", exact=True).select_option("operator-role")
            dialog.get_by_label("Initial Password", exact=False).fill(
                "Strong!48FixturePassword"
            )
            dialog.get_by_label("Confirm Temporary Password", exact=True).fill(
                "Strong!48FixturePassword"
            )
            page.evaluate("window.fixtureReject=true")
            dialog.get_by_role("button", name="Save User", exact=True).click()
            expect(dialog.get_by_role("alert")).to_have_text("Synthetic save rejected")
            expect(dialog.get_by_label("Username", exact=True)).to_have_value(
                "synthetic.new"
            )
            check("rejected submission preserves form state", True)
            page.evaluate("window.fixtureReject=false")
            dialog.get_by_role("button", name="Save User", exact=True).click()
            expect(page.locator("dialog[open]")).to_have_count(0)
            check(
                "valid form submits through existing handler",
                page.evaluate(
                    "fixtureCalls.filter(n=>n==='createAdminUser').length===2"
                ),
            )
            check(
                "successful submission restores existing opener",
                page.get_by_role("button", name="Create User", exact=True).evaluate(
                    "e=>document.activeElement===e"
                ),
            )

            for theme, width in [
                ("light", 1440),
                ("dark", 1440),
                ("light", 390),
                ("dark", 390),
            ]:
                page.set_viewport_size({"width": width, "height": 1000})
                page.evaluate("v=>document.documentElement.dataset.theme=v", theme)
                _, dialog = open_dialog(page, "Create User")
                page.wait_for_timeout(300)
                check(
                    f"{theme} {width} dialog fits viewport",
                    dialog.evaluate(
                        "e=>{let r=e.getBoundingClientRect();return r.width<=innerWidth && r.left>=0 && r.right<=innerWidth}"
                    ),
                )
                page.screenshot(
                    path=str(output / f"create-{theme}-{width}.png"), full_page=True
                )
                dialog.get_by_role("button", name="Cancel", exact=True).click()
            check("all fixture network requests blocked / none attempted", not requests)
            check("no browser exceptions", not errors)
        finally:
            result = {
                "baseline": args.baseline,
                "checks": checks,
                "observations": observations,
                "errors": errors,
                "network_attempts": len(requests),
                "browser": browser.version,
                "screenshots": sorted(p.name for p in output.glob("*.png")),
            }
            (output / "results.json").write_text(
                json.dumps(result, indent=2), encoding="utf-8"
            )
            context.close()
            browser.close()
            print(
                json.dumps(
                    {
                        "passed": sum(c["passed"] for c in checks),
                        "failed": sum(not c["passed"] for c in checks),
                        "named_dialogs": sum(
                            bool(o["labelledby"]) for o in observations
                        ),
                    }
                )
            )


if __name__ == "__main__":
    main()

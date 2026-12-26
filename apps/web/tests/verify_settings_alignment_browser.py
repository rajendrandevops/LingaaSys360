"""Settings/account presentation only. No credentials, auth success or real API."""

import argparse
import json
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_responsive_workspace_browser import CSS_FILES, ROOT

CSS_FILES = [*CSS_FILES, "components/organization-logo.css"]

BUILD = r"""
const fs=require('fs'),path=require('path');const root=process.argv[1],out=process.argv[2],before=process.argv[3];
const fixture=`
window.fixtureCalls=[];const long=window.content==='long';
export const actor={id:'synthetic-account',username:long?'synthetic.account.'.repeat(4)+'user':'fixture.account',display_name:long?'AccountName'.repeat(10):'Synthetic Account',email:long?'synthetic.email.'.repeat(5)+'@example.test':'fixture@example.test',roles:long?['SyntheticRole'.repeat(12)]:['Synthetic role'],is_super_admin:window.mode!=='optional'&&window.mode!=='readonly',permissions:['organization_settings:view','security_settings:view','notification_settings:view'],two_factor_method:window.mode==='passkey'?'webauthn':'totp',two_factor_required:window.mode!=='optional'};
const read=async value=>{if(window.mode==='loading')return new Promise(()=>{});if(window.mode==='error')throw new Error('Synthetic settings unavailable');return value};
export const apiErrorMessage=e=>e.message;export const assetUrl=value=>value;export const clearAccessToken=()=>{throw new Error('Unexpected credential/session change')};
export const api={updateProfile:async payload=>{window.fixtureCalls.push('updateProfile');if(window.rejectProfile)throw new Error('Synthetic profile update rejected');return {user:{...actor,...payload},sessions_revoked:false}},organization:()=>read({name:long?'OrganizationName'.repeat(7):'Synthetic Organization',contact_email:actor.email,timezone:'Asia/Kolkata'}),privacy:()=>read({monitoring_enabled:false,screenshots_enabled:false,domains_enabled:false,usb_enabled:false,retention_days:90}),securitySettings:()=>read({session_timeout_minutes:15,password_expiry_days:90}),totpStatus:()=>read({status:'enabled'}),twoFactorMethods:()=>read({totp:true,webauthn:window.mode!=='disabled'}),passwordPolicy:()=>read({min_length:14,max_length:128,require_categories:true}),emailConfiguration:()=>read({source:'database',configured:true,host:long?'synthetic.smtp.'.repeat(8)+'example.test':'smtp.example.test',port:587,security_mode:'starttls',sender_address:actor.email,sender_display_name:actor.display_name,test_recipient:actor.email,timeout_seconds:10,is_enabled:false,authentication_configured:false,last_test_at:null}),startTotp:async()=>{window.fixtureCalls.push('startTotp');return {status:'verification_required',otpauth_uri:'SYNTHETIC LAYOUT ONLY - NOT A TOTP SECRET OR OTPAUTH URI'}},verifyTotp:async()=>{window.fixtureCalls.push('verifyTotpRejected');throw new Error('Synthetic verification rejected')},cancelTotp:async()=>{window.fixtureCalls.push('cancelTotp');return {status:'enabled'}},passkeyProof:async()=>{window.fixtureCalls.push('passkeyProofRejected');throw new Error('Synthetic current-method verification rejected')}};
for(const method of ['passkeyProofOptions','passkeyProofVerify','passkeyRegisterOptions','passkeyRegisterVerify','passkeySwitchTotp','disableTotp','changePassword','logout','saveEmailConfiguration','testEmailConfiguration'])api[method]=async()=>{throw new Error('Forbidden authentication or transport operation in presentation fixture')};
export const ApiError=Error;
`;
require(path.join(root,'node_modules/esbuild')).build({stdin:{contents:`
import React from 'react';import{createRoot}from'react-dom/client';
import Settings from ${JSON.stringify(path.join(root,'apps/web/src/components/Settings.tsx'))};
import AdministrationPage from ${JSON.stringify(path.join(root,'apps/web/src/components/AdministrationPage.tsx'))};
import{ToastProvider}from ${JSON.stringify(path.join(root,'apps/web/src/components/Toast.tsx'))};
import{actor}from 'layout-fixture';
const forbidden=()=>{throw new Error('No verified authentication/session result is allowed')};
const component=window.fixtureScreen.startsWith('account-')?React.createElement(AdministrationPage,{page:'account',currentUser:actor,headingRef:null,onSessionsRevoked:forbidden}):React.createElement(Settings,{currentUser:actor,headingRef:null,onOrganizationNameChange:()=>{},theme:document.documentElement.dataset.theme,onThemeChange:()=>{},onSessionsRevoked:forbidden});
function FixtureRoute(){const[hash,setHash]=React.useState(location.hash);React.useEffect(()=>{const onHash=()=>setHash(location.hash);addEventListener('hashchange',onHash);return()=>removeEventListener('hashchange',onHash)},[]);return React.createElement(ToastProvider,null,React.cloneElement(component,{key:hash}));}createRoot(document.getElementById('root')).render(React.createElement(FixtureRoute));
window.showRedactedLayout=()=>{const host=document.createElement('div');document.querySelector('.ops-panel.product-form').append(host);createRoot(host).render(React.createElement('section',{'aria-label':'Redacted layout specimen; no recovery codes'},React.createElement('p',null,'REDACTED LAYOUT ONLY - NO RECOVERY CODES'),React.createElement('div',{className:'recovery-code-grid'},[0,1].map(i=>React.createElement('code',{key:i},'REDACTEDLAYOUTONLY'.repeat(8))))));};
`,resolveDir:root,loader:'tsx'},bundle:true,format:'iife',jsx:'automatic',define:{'import.meta.env.VITE_API_BASE_URL':JSON.stringify('/api/v1'),'import.meta.env.DEV':'false'},outfile:path.join(out,'fixture.js'),plugins:[{name:'presentation-fixture',setup(b){
b.onResolve({filter:/layout-fixture|\/lib\/api\/client$/},()=>({path:'fixture',namespace:'fixture'}));b.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:fixture,loader:'js'}));b.onResolve({filter:/\.css$/},()=>({path:'empty',namespace:'empty'}));b.onResolve({filter:/^\.\/AgentInventory$/},()=>({path:'empty',namespace:'empty'}));b.onLoad({filter:/.*/,namespace:'empty'},()=>({contents:'export default ()=>null',loader:'js'}));
if(before)b.onLoad({filter:/(Settings|AdministrationPage|PasskeySecurity)\.tsx$/},args=>({contents:fs.readFileSync(path.join(before,'apps/web/src/components',path.basename(args.path)),'utf8'),loader:'tsx',resolveDir:path.dirname(args.path)}));
}}]}).catch(e=>{console.error(e.message);process.exit(1)});
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--samples-only", action="store_true")
    parser.add_argument("--interactions-only", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    assert out != ROOT and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(out), str(args.before or "")],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=45,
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
    checks, records, errors, network = [], [], [], []

    def check(name, value):
        checks.append({"case": name, "passed": bool(value)})
        assert value, name

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        def open_case(screen, theme, width, content="short", mode="normal"):
            context = browser.new_context(
                viewport={"width": width, "height": 800},
                device_scale_factor=1,
                service_workers="block",
            )
            html = (
                '<!doctype html><html lang="en" data-theme="'
                + theme
                + '"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
                + "\n".join(css)
                + '</style><main class="page product-page" id="root"></main></html>'
            )

            def route(r):
                if r.request.resource_type == "document" and r.request.url.startswith(
                    "https://settings-ui.test/"
                ):
                    r.fulfill(status=200, content_type="text/html", body=html)
                else:
                    network.append(r.request.url)
                    r.abort()

            context.route("**/*", route)
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("https://settings-ui.test/")
            page.evaluate(
                "([screen,content,mode])=>{window.fixtureScreen=screen;window.content=content;window.mode=mode;location.hash=screen.startsWith('account-')?'#/account?section='+screen.slice(8):'#/settings?section='+screen}",
                [screen, content, mode],
            )
            page.add_script_tag(
                content=(out / "fixture.js").read_text(encoding="utf-8")
            )
            expect(page.get_by_role("heading", level=1)).to_be_visible()
            if mode not in {"loading", "error"}:
                expect(page.locator(".product-form").first).to_be_visible()
            page.wait_for_timeout(350)
            page.evaluate(
                "async()=>{await document.fonts.ready;await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame)}"
            )
            return context, page

        try:
            screens = [
                "organization",
                "security",
                "privacy",
                "notifications",
                "retention",
                "account-profile",
                "account-password",
                "account-security",
            ]
            cases = [
                (s, t, w, c, "normal")
                for s in screens
                for t in ["light", "dark"]
                for w in [320, 390, 768, 1440]
                for c in ["short", "long"]
            ]
            cases += [
                (s, t, 390, "short", m)
                for s in ["organization", "security", "account-security"]
                for t in ["light", "dark"]
                for m in ["loading", "error"]
            ]
            cases += [
                ("security", t, 390, "short", m)
                for t in ["light", "dark"]
                for m in ["disabled", "passkey", "optional"]
            ]
            for screen, theme, width, content, mode in (
                [] if args.samples_only or args.interactions_only else cases
            ):
                name = f"{screen}-{theme}-{width}-{content}-{mode}"
                context, page = open_case(screen, theme, width, content, mode)
                row = page.evaluate("""()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,
                  mainWidth:document.querySelector('.product-settings__content,.ops-panel.product-form')?.getBoundingClientRect().width,
                  dpr:devicePixelRatio,zoom:getComputedStyle(document.documentElement).zoom,scale:visualViewport.scale})""")
                if not args.before:
                    check(name + " document fits", row["scroll"] <= width)
                check(
                    name + " no write/auth success",
                    page.evaluate("fixtureCalls.length") == 0,
                )
                page.screenshot(path=str(out / (name + ".png")), full_page=True)
                records.append({"case": name, **row})
                context.close()
            for theme in (
                [] if args.samples_only or args.interactions_only else ["light", "dark"]
            ):
                for width in [320, 390, 768, 1440]:
                    context, page = open_case("security", theme, width, "short")
                    page.get_by_role(
                        "button", name="Replace authenticator", exact=True
                    ).click()
                    expect(
                        page.get_by_alt_text("Authenticator setup QR code", exact=True)
                    ).to_be_visible()
                    qr = page.get_by_alt_text("Authenticator setup QR code", exact=True)
                    info = qr.evaluate(
                        "e=>({width:e.getBoundingClientRect().width,height:e.getBoundingClientRect().height})"
                    )
                    if not args.before:
                        check(
                            f"{theme}-{width} QR fits",
                            page.evaluate(
                                "document.documentElement.scrollWidth<=innerWidth"
                            ),
                        )
                        check(
                            f"{theme}-{width} QR square",
                            abs(info["width"] - info["height"]) < 1,
                        )
                    page.screenshot(
                        path=str(out / f"totp-{theme}-{width}.png"), full_page=True
                    )
                    page.get_by_role(
                        "button", name="Verify and Enable", exact=True
                    ).click()
                    expect(
                        page.get_by_text(
                            "Enter the six-digit code from your authenticator app.",
                            exact=True,
                        ).first
                    ).to_be_visible()
                    page.get_by_label("6-digit code", exact=True).fill("000000")
                    page.get_by_role(
                        "button", name="Verify and Enable", exact=True
                    ).click()
                    expect(
                        page.get_by_text(
                            "Synthetic verification rejected", exact=True
                        ).first
                    ).to_be_visible()
                    page.get_by_label("6-digit code", exact=True).fill("")
                    check(
                        f"{theme}-{width} no verification success",
                        page.evaluate("fixtureCalls.includes('verifyTotpRejected')"),
                    )
                    page.get_by_role("button", name="Cancel Setup", exact=True).click()
                    expect(qr).to_have_count(0)
                    check(
                        f"{theme}-{width} current factor retained",
                        page.get_by_role(
                            "button", name="Replace authenticator", exact=True
                        ).count()
                        == 1,
                    )
                    context.close()
            if not args.before and not args.samples_only:
                context, page = open_case("security", "light", 390, mode="optional")
                page.get_by_role(
                    "button", name="Disable Authenticator App", exact=True
                ).click()
                expect(page.get_by_label("Current code", exact=True)).to_be_visible()
                page.get_by_role("button", name="Cancel", exact=True).click()
                expect(page.get_by_label("Current code", exact=True)).to_have_count(0)
                check(
                    "disable confirmation cancel no operation",
                    page.evaluate("fixtureCalls.length") == 0,
                )
                context.close()
                context, page = open_case("account-security", "dark", 390)
                button = page.get_by_role(
                    "button", name="Switch to passkey", exact=True
                )
                if button.is_enabled():
                    button.click()
                    expect(
                        page.get_by_role("alert").filter(has_text="Verification failed")
                    ).to_be_visible()
                    check(
                        "passkey proof rejected before ceremony",
                        page.evaluate(
                            "fixtureCalls.join(',')==='passkeyProofRejected'"
                        ),
                    )
                else:
                    check(
                        "unsupported browser keeps passkey unavailable",
                        not button.is_enabled(),
                    )
                context.close()
            if not args.before and not args.samples_only:
                context, page = open_case("notifications", "light", 390)
                confirmations = []
                page.on("dialog", lambda d: (confirmations.append(d.type), d.dismiss()))
                page.get_by_role(
                    "button", name="Save email transport", exact=True
                ).click()
                check("native confirmation cancellation", confirmations == ["confirm"])
                check(
                    "no transport save after cancel",
                    page.evaluate("fixtureCalls.length") == 0,
                )
                context.close()
                context, page = open_case("account-profile", "dark", 390)
                page.get_by_label("Edit Display Name", exact=True).fill("X")
                page.get_by_role("button", name="Save Changes", exact=True).click()
                expect(page.get_by_role("alert").first).to_be_visible()
                check(
                    "invalid profile no operation",
                    page.evaluate("fixtureCalls.length") == 0,
                )
                page.get_by_label("Edit Display Name", exact=True).fill(
                    "Synthetic display update"
                )
                page.evaluate("window.rejectProfile=true")
                page.get_by_role("button", name="Save Changes", exact=True).click()
                expect(
                    page.get_by_role("tabpanel", name="Profile").get_by_text(
                        "Synthetic profile update rejected", exact=True
                    )
                ).to_be_visible()
                page.screenshot(path=str(out / "profile-error.png"), full_page=True)
                page.evaluate("window.rejectProfile=false")
                page.get_by_role("button", name="Save Changes", exact=True).click()
                expect(page.get_by_text("Profile saved.", exact=True)).to_be_visible()
                page.screenshot(path=str(out / "profile-saved.png"), full_page=True)
                check(
                    "profile update is display-only",
                    page.evaluate(
                        "fixtureCalls.join(',')==='updateProfile,updateProfile'"
                    ),
                )
                context.close()
            if not args.before and not args.samples_only:
                for theme in ["light", "dark"]:
                    for width in [320, 390, 768, 1440]:
                        context, page = open_case("organization", theme, width)
                        links = page.get_by_role(
                            "navigation", name="Settings sections"
                        ).get_by_role("link")
                        check(
                            f"{theme}-{width} all settings links fit",
                            links.evaluate_all(
                                "es=>es.length===6&&es.every(e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.height>=42})"
                            ),
                        )
                        links.first.focus()
                        page.keyboard.press("Tab")
                        expect(links.nth(1)).to_be_focused()
                        check(
                            f"{theme}-{width} settings keyboard focus",
                            links.nth(1).evaluate(
                                "e=>getComputedStyle(e).outlineStyle!=='none'"
                            ),
                        )
                        context.close()
                        context, page = open_case("account-profile", theme, width)
                        profile = page.get_by_role("tab", name="Profile", exact=True)
                        profile.focus()
                        page.keyboard.press("ArrowRight")
                        expect(
                            page.get_by_role("tab", name="Change Password", exact=True)
                        ).to_be_focused()
                        page.keyboard.press("Enter")
                        expect(
                            page.get_by_role(
                                "tabpanel", name="Change Password", exact=True
                            )
                        ).to_be_visible()
                        check(
                            f"{theme}-{width} account tabs keyboard and no calls",
                            page.evaluate(
                                "fixtureCalls.length===0&&document.documentElement.scrollWidth<=innerWidth"
                            ),
                        )
                        context.close()
                context, page = open_case("organization", "dark", 320, mode="readonly")
                expect(
                    page.get_by_text(
                        "You have view-only access to this configuration.", exact=True
                    )
                ).to_be_visible()
                expect(
                    page.get_by_label("Organization Name", exact=True)
                ).to_be_disabled()
                check(
                    "view-only fieldset disabled",
                    page.locator("fieldset").first.evaluate("e=>e.disabled"),
                )
                check(
                    "view-only no operation", page.evaluate("fixtureCalls.length") == 0
                )
                context.close()
            for theme in [] if args.interactions_only else ["light", "dark"]:
                for width in [320, 390, 768, 1440]:
                    context, page = open_case("account-security", theme, width)
                    page.evaluate("window.showRedactedLayout()")
                    sample = page.get_by_role(
                        "region", name="Redacted layout specimen; no recovery codes"
                    )
                    expect(sample).to_be_visible()
                    row = sample.evaluate(
                        "e=>({width:innerWidth,scroll:document.documentElement.scrollWidth,sampleClient:e.clientWidth,sampleScroll:e.scrollWidth})"
                    )
                    if not args.before:
                        check(
                            f"redacted-{theme}-{width} layout fits",
                            row["width"] == row["scroll"]
                            and row["sampleScroll"] <= row["sampleClient"],
                        )
                    page.screenshot(
                        path=str(out / f"redacted-layout-{theme}-{width}.png"),
                        full_page=True,
                    )
                    records.append(
                        {
                            "case": f"redacted-{theme}-{width}",
                            "redacted_specimen": True,
                            **row,
                        }
                    )
                    check(
                        f"redacted-{theme}-{width} no auth operation",
                        page.evaluate("fixtureCalls.length") == 0,
                    )
                    context.close()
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
                        "qr_payload": "Plain synthetic layout text, not an otpauth URI; no recovery codes supplied",
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            browser.close()
    print(json.dumps({"passed": len(checks), "cases": len(records)}))


if __name__ == "__main__":
    main()

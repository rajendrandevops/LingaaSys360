"""Production React account/settings regressions; intercepted synthetic API only."""

import argparse
import json
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_search_navigation_browser import EXTRA_FETCH, FETCH, READS

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://account-ux.test"
FIXTURE = r"""
(() => {
const previous=window.fetch;
const profile={id:'synthetic-root',username:'fixture.root',display_name:'Synthetic Root',roles:['Super Admin'],permissions:[],is_super_admin:true,two_factor_required:true,two_factor_method:'totp'};
let organization={name:'Synthetic Organization',contact_email:null,timezone:'Asia/Kolkata',theme:'light',logo_url:null};
window.phase7={passwordCalls:0,profileCalls:0,organizationWrites:0,policyCalls:0,policyFail:false,profileFail:false,expired:false,logoutCalls:0};
window.fetch=async(input,init={})=>{
const path=new URL(input,location.href).pathname.replace('/api/v1','');
const reply=(data,status=200)=>new Response(JSON.stringify(status===200?{data}:{error:{code:'synthetic_rejection',message:'Synthetic rejection'}}),{status,headers:{'Content-Type':'application/json'}});
if(path==='/auth/me') return phase7.expired?reply(null,401):reply(profile);
if(path==='/auth/session'&&phase7.expired)return reply(null,401);
if(path==='/auth/logout'){phase7.logoutCalls++;phase7.expired=true;return new Response(null,{status:204})}
if(path==='/auth/password-policy'){phase7.policyCalls++;return phase7.policyFail?reply(null,503):reply({min_length:14,max_length:128,require_categories:true})}
if(path==='/auth/password'&&init.method==='POST'){phase7.passwordCalls++;return new Promise(resolve=>{window.finishPassword=(success=false)=>{if(success)phase7.expired=true;resolve(reply({password_changed:true},success?200:422))}})}
if(path==='/auth/profile'&&init.method==='PATCH'){
phase7.profileCalls++;if(phase7.profileFail)return reply(null,422);
const payload=JSON.parse(init.body);const revoked=payload.username!==profile.username;profile.username=payload.username;profile.display_name=payload.display_name;
return reply({user:profile,sessions_revoked:revoked});}
if(path==='/settings/organization'){
if(init.method==='PUT'){phase7.organizationWrites++;organization={...organization,...JSON.parse(init.body)}}return reply(organization)}
if(path==='/settings/notifications/email')return reply({configured:true,source:'database',host:'smtp.example.invalid',port:587,security_mode:'starttls',sender_address:'synthetic@example.invalid',sender_display_name:'Synthetic',authentication_configured:true,password_configured:true,test_recipient:null,timeout_seconds:10,is_enabled:false,test_status:'not_tested',last_tested_at:null});
return previous(input,init);
};})();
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

    def check(name, condition):
        checks.append({"check": name, "passed": bool(condition)})
        (out / "progress.json").write_text(
            json.dumps(checks, indent=2), encoding="utf-8"
        )
        assert condition, name

    def route(request):
        url = request.request.url
        assert url.startswith(ORIGIN + "/"), url
        file = (
            assets / (unquote(urlparse(url).path).lstrip("/") or "index.html")
        ).resolve()
        assert assets in file.parents and file.is_file()
        request.fulfill(path=str(file))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        for theme in ["light", "dark"]:
            for width in [320, 390, 768, 1024, 1440]:
                context = browser.new_context(
                    viewport={"width": width, "height": 1000}, service_workers="block"
                )
                context.add_init_script(
                    FETCH
                    + EXTRA_FETCH
                    + READS
                    + FIXTURE
                    + f"localStorage.setItem('lingaasys-theme','{theme}');"
                )
                context.route("**/*", route)
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                tag = f"{theme}-{width}"
                page.goto(ORIGIN + "/?session=1#/account")
                name = page.get_by_label("Edit Display Name", exact=True)
                expect(name).to_be_visible()
                name.fill("Unsaved synthetic name")
                page.get_by_role("button", name="Cancel profile changes").click()
                check(tag + " profile cancel", name.input_value() == "Synthetic Root")
                name.fill("Confirmed synthetic name")
                page.get_by_role("button", name="Save Changes", exact=True).click()
                expect(
                    page.get_by_role("status").filter(has_text="Profile saved.")
                ).to_be_visible()
                check(
                    tag + " server-confirmed profile",
                    page.evaluate("phase7.profileCalls===1"),
                )
                page.get_by_role("tab", name="Change Password", exact=True).click()
                current = page.get_by_label("Current Password", exact=True)
                new = page.get_by_label("New Password", exact=True)
                confirmation = page.get_by_label("Confirm New Password", exact=True)
                current.fill("SYNTHETIC_CURRENT")
                new.fill("XvQ!47_NonOperational")
                confirmation.fill("XvQ!47_NonOperational")
                page.get_by_role("button", name="Cancel password changes").click()
                check(
                    tag + " password cancel",
                    not any(x.input_value() for x in [current, new, confirmation]),
                )
                current.fill("SYNTHETIC_CURRENT")
                new.fill("XvQ!47_NonOperational")
                confirmation.fill("XvQ!47_NonOperational")
                page.get_by_role("button", name="Change Password", exact=True).click()
                expect(
                    page.get_by_role("button", name="Changing password…")
                ).to_be_disabled()
                page.locator("form").evaluate(
                    "e=>e.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))"
                )
                check(
                    tag + " one pending request",
                    page.evaluate("phase7.passwordCalls===1"),
                )
                check(
                    tag + " pending fields locked",
                    current.is_disabled() and new.is_disabled(),
                )
                page.evaluate("finishPassword()")
                expect(
                    page.get_by_role("alert").filter(has_text="Synthetic rejection")
                ).to_be_visible()
                check(
                    tag + " rejected save stays on account",
                    "#/account" in page.url and current.is_enabled(),
                )
                page.get_by_role("button", name="Cancel password changes").click()
                page.evaluate("phase7.policyFail=true")
                page.goto(ORIGIN + "/?session=1#/dashboard")
                expect(page.locator("#main-content h1")).to_have_text("Dashboard")
                page.goto(ORIGIN + "/?session=1#/account?section=password")
                retry = page.get_by_role("button", name="Retry password requirements")
                expect(retry).to_be_visible()
                page.evaluate("phase7.policyFail=false")
                retry.click()
                expect(
                    page.get_by_role("button", name="Change Password", exact=True)
                ).to_be_enabled()
                check(tag + " policy retry", page.evaluate("phase7.policyCalls>=3"))
                page.goto(ORIGIN + "/?session=1#/settings?section=organization")
                org = page.get_by_label("Organization Name", exact=True)
                expect(org).to_be_visible()
                org.fill("Unsaved organization")
                page.get_by_role("button", name="Cancel organization edits").click()
                check(
                    tag + " organization cancel",
                    org.input_value() == "Synthetic Organization",
                )
                check(
                    tag + " cancel sends no save",
                    page.evaluate("phase7.organizationWrites===0"),
                )
                page.goto(ORIGIN + "/?session=1#/settings?section=notifications")
                host = page.get_by_label("SMTP host", exact=True)
                expect(host).to_be_visible()
                host.fill("edited.invalid")
                page.get_by_label("Authentication username", exact=True).fill(
                    "SYNTHETIC_USER"
                )
                secret = page.get_by_label("New SMTP password (optional)", exact=True)
                secret.fill("SYNTHETIC_SECRET")
                page.get_by_role("button", name="Cancel email edits").click()
                check(
                    tag + " email cancel",
                    host.input_value() == "smtp.example.invalid"
                    and secret.input_value() == "",
                )
                check(
                    tag + " no credential browser storage",
                    page.evaluate(
                        "![...Object.values(localStorage),...Object.values(sessionStorage)].some(v=>/SYNTHETIC_SECRET|SYNTHETIC_CURRENT/.test(v))"
                    ),
                )
                check(
                    tag + " fits",
                    page.evaluate("document.documentElement.scrollWidth<=innerWidth"),
                )
                if width in [390, 1440]:
                    page.screenshot(
                        path=str(out / f"notifications-{tag}.png"),
                        full_page=True,
                        animations="disabled",
                    )
                context.close()
        for scenario in ["password-success", "logout", "expired"]:
            context = browser.new_context(
                viewport={"width": 390, "height": 1000}, service_workers="block"
            )
            context.add_init_script(FETCH + EXTRA_FETCH + READS + FIXTURE)
            context.route("**/*", route)
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(ORIGIN + "/?session=1#/account?section=password")
            expect(page.get_by_label("Current Password", exact=True)).to_be_visible()
            if scenario == "password-success":
                page.get_by_label("Current Password", exact=True).fill(
                    "SYNTHETIC_CURRENT"
                )
                page.get_by_label("New Password", exact=True).fill(
                    "XvQ!47_NonOperational"
                )
                page.get_by_label("Confirm New Password", exact=True).fill(
                    "XvQ!47_NonOperational"
                )
                page.get_by_role("button", name="Change Password", exact=True).click()
                expect(
                    page.get_by_role("button", name="Changing password…")
                ).to_be_disabled()
                page.evaluate("finishPassword(true)")
            elif scenario == "logout":
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.get_by_role("button", name="Account menu", exact=False).click()
                page.get_by_role("button", name="Sign Out", exact=True).click()
            else:
                page.evaluate(
                    "phase7.expired=true;window.dispatchEvent(new CustomEvent('lingaasys-session-change',{detail:'policy'}))"
                )
            expect(
                page.get_by_role("textbox", name="Username or email", exact=True)
            ).to_be_visible()
            check(scenario + " returns to login", "#/login" in page.url)
            context.close()
        browser.close()
    check("no page errors", not errors)
    (out / "results.json").write_text(
        json.dumps(
            {"checks": checks, "errors": errors, "synthetic_only": True}, indent=2
        ),
        encoding="utf-8",
    )
    print(f"{len(checks)} account/settings browser checks passed")


if __name__ == "__main__":
    main()

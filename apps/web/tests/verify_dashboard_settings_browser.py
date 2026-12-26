"""Dashboard/Security IA with real App and synthetic APIs; never real credentials."""

import argparse
import json
import re
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_initial_loading_browser import BUILD, FETCH, ROOT
from verify_responsive_workspace_browser import CSS_FILES

ORIGIN = "https://ia-ui.test"
FIXTURE = r"""
window.iaCalls=[];window.iaWrites=[];
const baseFetch=window.fetch, mode=params.get('mode')||'normal';
const actor={id:'synthetic-account',username:'fixture.account',display_name:'Synthetic Account',email:'fixture@example.test',roles:['Synthetic role'],permissions:['dashboard:view','security_settings:view','organization_settings:view'],is_super_admin:!['optional','readonly'].includes(mode),two_factor_required:mode!=='optional',two_factor_method:mode==='passkey'?'webauthn':'totp'};
window.fetch=async(input,init={})=>{
const u=new URL(input,location.href),path=u.pathname.replace('/api/v1',''),method=init.method||'GET';window.iaCalls.push({path,query:u.search,method});
const respond=(data,status=200)=>Promise.resolve(new Response(JSON.stringify(status>=400?{error:{code:'synthetic_unavailable',message:data}}:{data}),{status,headers:{'Content-Type':'application/json'}}));
if(path==='/auth/me')return respond(actor);
if(path==='/auth/password-policy')return respond({min_length:14,max_length:128,require_categories:true});
if(path==='/auth/two-factor/methods')return mode==='capability-error'?respond('Synthetic method availability unavailable',503):respond({totp:true,webauthn:['enabled','passkey'].includes(mode)});
if(path==='/settings/security')return mode==='loading'?new Promise(()=>{}):mode==='error'?respond('Synthetic settings unavailable',503):respond({session_timeout_minutes:15,password_expiry_days:90});
if(path==='/auth/totp/status')return respond({status:'enabled'});
if(path==='/auth/totp/start'){window.iaWrites.push(path);return respond({status:'verification_required',otpauth_uri:'SYNTHETIC LAYOUT ONLY - NOT AN OTPAUTH URI OR SECRET'})}
if(path==='/auth/totp/verify'){window.iaWrites.push(path);return respond('Synthetic verification rejected',400)}
if(path==='/auth/totp/cancel'){window.iaWrites.push(path);return respond({status:'enabled'})}
if(path==='/auth/webauthn/proof/code'){window.iaWrites.push(path);return respond('Synthetic proof rejected',400)}
if(path==='/monitoring/summary'){
 if(mode==='loading')return new Promise(()=>{});if(mode==='error')return respond('Synthetic dashboard unavailable',503);
 const zero=mode==='empty';return respond({managed_devices:zero?0:160,assigned_devices:zero?0:120,unassigned_devices:zero?0:40,online_devices:zero?0:100,offline_devices:zero?0:60,stale_devices:zero?0:20,never_connected_devices:zero?0:10,employees:zero?0:mode==='large'?1234567890:160,departments:zero?0:mode==='large'?123456:80,open_alerts:zero?0:3,usage_observations:0,as_of:'2026-11-13T00:00:00Z',telemetry_available:false,agent_collection:'not_implemented'});
}
if(method!=='GET'&&path!=='/auth/activity'){window.iaWrites.push(path);throw new Error('Unapproved operation in presentation fixture')}
return baseFetch(input,init);
};
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--interactions-only", action="store_true")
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

        def start(route, theme, width, mode="normal"):
            c = browser.new_context(
                viewport={"width": width, "height": 1000},
                device_scale_factor=1,
                service_workers="block",
            )
            c.add_init_script(
                FETCH
                + "\n"
                + FIXTURE
                + "localStorage.setItem('lingaasys-theme',"
                + json.dumps(theme)
                + ");localStorage.setItem('lingaasys-sidebar-pinned','true');"
            )

            def intercept(r):
                if r.request.resource_type == "document" and r.request.url.startswith(
                    ORIGIN + "/"
                ):
                    r.fulfill(content_type="text/html", body=html)
                elif r.request.url.endswith(
                    ("/brand/lingaasys360-logo.png", "/brand/lingaasys-infinity.png")
                ):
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
            page.goto(ORIGIN + "/?session=1&mode=" + mode + "#/" + route)
            expect(page.locator("#main-content h1")).to_be_visible()
            if route == "dashboard" and mode not in ["loading", "error"]:
                expect(page.locator(".dashboard-kpi")).to_have_count(6)
            elif route.startswith("settings") and mode not in [
                "loading",
                "error",
                "passkey",
            ]:
                expect(
                    page.get_by_role("button", name="Replace authenticator", exact=True)
                ).to_be_visible()
            elif route.startswith("account"):
                expect(
                    page.get_by_role("region", name="Passkey security", exact=True)
                ).to_be_visible()
            page.mouse.move(width - 10, 950)
            page.wait_for_timeout(400)
            page.evaluate(
                "async()=>{await document.fonts.ready;await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame)}"
            )
            return c, page

        try:
            pages = [
                "dashboard",
                "settings?section=security",
                "account?section=security",
            ]
            cases = [
                (r, t, w, "normal")
                for r in pages
                for t in ["light", "dark"]
                for w in [320, 390, 768, 1024, 1440]
            ]
            cases += [
                ("dashboard", t, w, "large")
                for t in ["light", "dark"]
                for w in [320, 390, 768, 1024, 1440]
            ]
            cases += [
                ("dashboard", t, w, m)
                for t in ["light", "dark"]
                for w in [390, 1440]
                for m in ["loading", "empty", "error"]
            ]
            cases += [
                ("settings?section=security", t, 390, m)
                for t in ["light", "dark"]
                for m in [
                    "loading",
                    "error",
                    "optional",
                    "readonly",
                    "enabled",
                    "passkey",
                    "capability-error",
                ]
            ]
            cases += [
                ("account?section=security", t, 390, m)
                for t in ["light", "dark"]
                for m in ["enabled", "passkey", "capability-error"]
            ]
            for route, theme, width, mode in [] if args.interactions_only else cases:
                name = (
                    route.replace("?section=", "-")
                    + "-"
                    + theme
                    + "-"
                    + str(width)
                    + "-"
                    + mode
                )
                c, page = start(route, theme, width, mode)
                row = page.evaluate(
                    """()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,mainHeight:document.querySelector('#main-content').getBoundingClientRect().height,cardHeights:[...document.querySelectorAll('.dashboard-kpi')].map(e=>e.getBoundingClientRect().height),cardValues:[...document.querySelectorAll('.dashboard-kpi strong')].map(e=>e.textContent),links:[...document.querySelectorAll('.dashboard-kpi[href]')].map(e=>e.getAttribute('href')),search:document.querySelector('#top-search')?.getBoundingClientRect().height,theme:document.querySelector('.theme-toggle').getBoundingClientRect().height,dpr:devicePixelRatio,scale:visualViewport.scale})"""
                )
                if not args.before:
                    check(name + " document fits", row["scroll"] <= width)
                check(
                    name + " no operational writes on render",
                    page.evaluate("iaWrites.length===0&&fixture.unknown.length===0"),
                )
                page.screenshot(
                    path=str(out / (name + ".png")),
                    full_page=True,
                    animations="disabled",
                )
                records.append({"case": name, **row})
                c.close()
            if not args.before:
                for theme in ["light", "dark"]:
                    for width in [320, 390, 768, 1024, 1440]:
                        c, page = start("settings?section=security", theme, width)
                        check(
                            f"{theme}-{width} mandatory MFA preserved",
                            page.get_by_role(
                                "button", name="Disable Authenticator App", exact=True
                            ).count()
                            == 0,
                        )
                        summary = page.locator(".method-switching summary")
                        summary.focus()
                        page.keyboard.press("Enter")
                        expect(page.locator(".method-switching")).to_have_attribute(
                            "open", ""
                        )
                        page.keyboard.press("Enter")
                        expect(page.locator(".method-switching")).not_to_have_attribute(
                            "open", ""
                        )
                        expect(summary).to_be_focused()
                        check(
                            f"{theme}-{width} help keyboard and no calls",
                            page.evaluate("iaWrites.length") == 0,
                        )
                        page.get_by_role(
                            "button", name="Replace authenticator", exact=True
                        ).click()
                        qr = page.get_by_alt_text(
                            "Authenticator setup QR code", exact=True
                        )
                        expect(qr).to_be_visible()
                        page.screenshot(
                            path=str(out / f"totp-layout-{theme}-{width}.png"),
                            full_page=True,
                            animations="disabled",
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
                                "Synthetic verification rejected", exact=False
                            ).first
                        ).to_be_visible()
                        page.get_by_label("6-digit code", exact=True).fill("")
                        page.get_by_role(
                            "button", name="Cancel Setup", exact=True
                        ).click()
                        expect(qr).to_have_count(0)
                        check(
                            f"{theme}-{width} setup rejection and cancel only",
                            page.evaluate(
                                "JSON.stringify(iaWrites)===JSON.stringify(['/auth/totp/start','/auth/totp/verify','/auth/totp/cancel'])"
                            ),
                        )
                        c.close()
                c, page = start("settings?section=security", "dark", 390, "optional")
                page.get_by_role(
                    "button", name="Disable Authenticator App", exact=True
                ).click()
                expect(page.get_by_label("Current code", exact=True)).to_be_visible()
                page.get_by_role("button", name="Cancel", exact=True).click()
                check(
                    "optional disabling cancel no request",
                    page.evaluate("iaWrites.length") == 0,
                )
                c.close()
                c, page = start("settings?section=security", "light", 390, "readonly")
                expect(
                    page.get_by_role(
                        "button", name="Save Security Settings", exact=True
                    )
                ).to_be_disabled()
                check(
                    "global configure remains disabled",
                    page.evaluate("iaWrites.length") == 0,
                )
                c.close()
                c, page = start("account?section=security", "light", 390, "enabled")
                button = page.get_by_role(
                    "button", name="Switch to passkey", exact=True
                )
                if button.is_enabled():
                    button.click()
                    expect(
                        page.get_by_role("alert").filter(has_text="Verification failed")
                    ).to_be_visible()
                    check(
                        "proof rejection before native ceremony",
                        page.evaluate(
                            "iaWrites.length===1&&iaWrites[0]==='/auth/webauthn/proof/code'"
                        ),
                    )
                else:
                    check(
                        "unsupported native browser remains unavailable",
                        not button.is_enabled(),
                    )
                c.close()
                c, page = start("dashboard", "light", 1440)
                page.get_by_label("From", exact=True).fill("2026-11-01")
                page.get_by_label("To", exact=True).fill("2026-11-10")
                page.get_by_role("button", name="Apply", exact=True).click()
                expect(page.locator(".dashboard-kpi")).to_have_count(6)
                check(
                    "UTC date filters preserved",
                    page.evaluate(
                        "iaCalls.some(c=>c.path==='/monitoring/summary'&&new URLSearchParams(c.query).get('date_from')==='2026-11-01'&&new URLSearchParams(c.query).get('date_to')==='2026-11-10')"
                    ),
                )
                check(
                    "Dashboard real destinations",
                    page.locator(".dashboard-kpi[href]").evaluate_all(
                        "es=>JSON.stringify(es.map(e=>e.getAttribute('href')))===JSON.stringify(['#/devices','#/devices?status=online','#/devices?status=offline','#/employees','#/departments','#/alerts?status=open'])"
                    ),
                )
                page.get_by_role("link", name="Employees: 160", exact=True).click()
                expect(page).to_have_url(re.compile(r"#/employees$"))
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
                        "qr_payload": "Plain synthetic layout text only; no recovery codes or successful verification returned",
                    },
                    indent=2,
                ),
                encoding="utf8",
            )
            browser.close()
    print(json.dumps({"passed": len(checks), "contexts": len(records)}))


if __name__ == "__main__":
    main()

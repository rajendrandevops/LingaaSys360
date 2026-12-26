"""Real React workflow presentation; synthetic accounts and inert display values only."""

import argparse
import json
import subprocess

from playwright.sync_api import expect, sync_playwright
from verify_dashboard_settings_browser import FIXTURE as SETTINGS
from verify_initial_loading_browser import BUILD, FETCH, ROOT
from verify_responsive_workspace_browser import CSS_FILES

FIXTURE = r"""
const previous=window.fetch;window.workflowWrites=[];
const count=Number(params.get('count')||1),long=params.has('long');
const people=Array.from({length:count},(_,i)=>({...emp[i%emp.length],id:'employee-'+i,department_id:'dep-0',department_name:'Synthetic Department 0',display_name:long?'Synthetic Employee '+ 'N'.repeat(100):'Synthetic Employee '+i}));
const endpoint={...dev[0],agent_version:'0.1.0',service_status:'running',device_uid:long?'SYNTHETIC-'+ 'I'.repeat(150):'synthetic-0'};
window.fetch=async(input,init={})=>{
 const u=new URL(input,location.href),path=u.pathname.replace('/api/v1',''),method=init.method||'GET';
 const respond=(data)=>Promise.resolve(new Response(JSON.stringify({data}),{status:200,headers:{'Content-Type':'application/json'}}));
 if(!params.has('session')&&path==='/auth/me')return new Response(JSON.stringify({error:{code:'session_expired',message:'Synthetic signed-out state'}}),{status:401,headers:{'Content-Type':'application/json'}});
 if(path==='/departments')return respond([{...dep[0],employee_count:count,device_count:1}]);
 if(path==='/departments/directory')return respond({items:[{...dep[0],employee_count:count,device_count:1}],total:1,page:1,page_size:20,counts:{total:1,active:1,inactive:0}});
 if(path==='/devices')return respond([endpoint]);
 if(path==='/employees')return respond(people);
 if(path==='/employees/id/employee-0')return respond(people[0]);
 if(path==='/employees/id/employee-0/devices')return respond([endpoint]);
 if(path==='/devices/device-0')return respond(endpoint);
 if(path.endsWith('/agent-enrollments'))return respond([]);
 if(path.includes('/agent-uninstall-authorizations')){
   if(method==='POST'){
     window.workflowWrites.push(path);
     return respond({authorization_code:'SYNTHETIC-DISPLAY-ONLY-NOT-A-VALID-CODE',expires_at:new Date(Date.now()+240000).toISOString(),warning:'Synthetic presentation fixture only'});
   }
   return respond([]);
 }
 return previous(input,init);
};
"""


def main():
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--department-details", action="store_true")
    parser.add_argument("--all-contexts", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    assert ROOT not in out.parents and out != ROOT
    out.mkdir(parents=True, exist_ok=False)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(out), str(args.before or ""), "false"],
        cwd=ROOT,
        capture_output=True,
        check=True,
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
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<style>"
        + "\n".join(css)
        + '</style><div id="root"></div><script>'
        + (out / "fixture.js").read_text(encoding="utf-8")
        + "</script></html>"
    )
    records, errors, checks = [], [], []

    def check(label, value):
        checks.append({"check": label, "passed": bool(value)})
        assert value, label

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome", headless=True, args=["--disable-gpu"]
        )
        try:
            for theme in ("light", "dark"):
                for width in (320, 390, 768, 1440):
                    for name, route, options in (
                        (
                            "department-one",
                            "departments?department=dep-0&section=employees",
                            "count=1",
                        ),
                        (
                            "department-five",
                            "departments?department=dep-0&section=employees",
                            "count=5",
                        ),
                        (
                            "department-many",
                            "departments?department=dep-0&section=employees",
                            "count=50",
                        ),
                        (
                            "overview",
                            "employees/employee-0/overview?department=dep-0&device=device-0",
                            "long=1",
                        ),
                        (
                            "endpoint",
                            "employees/employee-0/agent?department=dep-0&device=device-0",
                            "long=1",
                        ),
                        (
                            "department-overview",
                            "departments?department=dep-0&section=overview",
                            "count=5",
                        ),
                        (
                            "department-devices",
                            "departments?department=dep-0&section=devices",
                            "count=5",
                        ),
                        (
                            "department-large",
                            "departments?department=dep-0&section=employees",
                            "count=1001",
                        ),
                        ("settings", "settings?section=security", ""),
                        ("login", "login", ""),
                    ):
                        supplemental = name in (
                            "department-overview",
                            "department-devices",
                            "department-large",
                        )
                        if (
                            not args.all_contexts
                            and supplemental != args.department_details
                        ):
                            continue
                        context = browser.new_context(
                            viewport={"width": width, "height": 900},
                            service_workers="block",
                        )
                        context.add_init_script(
                            FETCH
                            + SETTINGS
                            + FIXTURE
                            + f"localStorage.setItem('lingaasys-theme','{theme}');localStorage.setItem('lingaasys-sidebar-pinned','true');"
                        )
                        page = context.new_page()
                        page.on("pageerror", lambda e: errors.append(str(e)))

                        def intercept(r):
                            if r.request.resource_type == "document":
                                r.fulfill(content_type="text/html", body=document)
                            elif "/brand/" in r.request.url:
                                asset = (
                                    ROOT
                                    / "apps/web/public"
                                    / r.request.url.split("/", 3)[-1]
                                )
                                if asset.is_file():
                                    r.fulfill(path=str(asset))
                                else:
                                    r.abort()
                            else:
                                r.abort()

                        page.route("**/*", intercept)
                        page.goto(
                            f"https://workflow.test/?{'session&' if name != 'login' else ''}{options}#/{route}"
                        )
                        selector = (
                            ".auth-page"
                            if name == "login"
                            else ".employee-security-workspace"
                            if name == "endpoint"
                            else ".org-dept__detail"
                            if name in ("department-overview", "department-devices")
                            else ".org-dept__employee-grid"
                            if name.startswith("department")
                            else ".emp360__overview"
                            if name == "overview"
                            else ".authentication-methods"
                        )
                        page.locator(selector).wait_for()
                        page.wait_for_timeout(350)
                        page.evaluate("async()=>{await document.fonts.ready}")
                        page.wait_for_function(
                            "() => document.getAnimations().every(a => a.effect?.getComputedTiming().iterations === Infinity || (!a.pending && a.playState !== 'running'))"
                        )
                        page.evaluate(
                            "async()=>{await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame)}"
                        )
                        metrics = page.evaluate(
                            """() => ({width:innerWidth,document:document.documentElement.scrollWidth,height:document.documentElement.scrollHeight,securityHeight:document.querySelector('.employee-security-workspace')?.getBoundingClientRect().height,cardWidth:document.querySelector('.org-dept__employee-card')?.getBoundingClientRect().width,cards:document.querySelectorAll('.org-dept__employee-card').length,animation:document.querySelector('.auth-ambient span')?getComputedStyle(document.querySelector('.auth-ambient span')).animationName:null})"""
                        )
                        check(
                            f"{name}-{theme}-{width}: document fits",
                            metrics["document"] == width,
                        )
                        if name.startswith("department") and name not in (
                            "department-overview",
                            "department-devices",
                        ):
                            check(
                                "bounded employee page",
                                metrics["cards"] == min(int(options.split("=")[1]), 12),
                            )
                        if name == "endpoint":
                            expect(
                                page.get_by_text("Enforcement limitation:")
                            ).to_be_visible()
                            check(
                                "no authorization before issuance",
                                page.get_by_role(
                                    "textbox",
                                    name="One-time endpoint removal authorization",
                                ).count()
                                == 0,
                            )
                            page.on("dialog", lambda d: d.accept())
                            page.get_by_role(
                                "button",
                                name="Issue Endpoint Removal Authorization",
                                exact=True,
                            ).click()
                            expect(
                                page.get_by_role(
                                    "textbox",
                                    name="One-time endpoint removal authorization",
                                )
                            ).to_have_value("SYNTHETIC-DISPLAY-ONLY-NOT-A-VALID-CODE")
                            check(
                                "one deliberate fixture issuance",
                                page.evaluate("workflowWrites.length===1"),
                            )
                        if name == "endpoint" and not args.before:
                            help_toggle = page.get_by_text(
                                "Enrollment limits and replacement", exact=True
                            )
                            help_toggle.focus()
                            page.keyboard.press("Enter")
                            check(
                                "keyboard help opens",
                                help_toggle.evaluate("e=>e.parentElement.open"),
                            )
                            page.keyboard.press("Enter")
                            check(
                                "help focus retained",
                                help_toggle.evaluate("e=>e===document.activeElement"),
                            )
                        if name == "login":
                            element = page.locator(".auth-ambient span").first
                            first_transform = element.evaluate(
                                "e=>getComputedStyle(e).transform"
                            )
                            page.wait_for_timeout(250)
                            check(
                                "floating transform changes",
                                first_transform
                                != element.evaluate("e=>getComputedStyle(e).transform"),
                            )
                            check(
                                "normal motion exists",
                                metrics["animation"] == "auth-float",
                            )
                            page.emulate_media(reduced_motion="reduce")
                            check(
                                "reduced motion respected",
                                page.locator(".auth-ambient span").first.evaluate(
                                    "e=>getComputedStyle(e).animationName"
                                )
                                == "none",
                            )
                            page.emulate_media(reduced_motion="no-preference")
                        page.evaluate(
                            "async()=>{scrollTo(0,0);await new Promise(requestAnimationFrame)}"
                        )
                        page.screenshot(
                            path=str(out / f"{name}-{theme}-{width}.png"),
                            full_page=True,
                            animations="disabled",
                        )
                        records.append({"name": name, "theme": theme, **metrics})
                        context.close()
        finally:
            browser.close()
    check("no page errors", not errors)
    (out / "results.json").write_text(
        json.dumps({"records": records, "checks": checks, "errors": errors}, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps({"contexts": len(records), "checks": len(checks), "errors": errors})
    )


if __name__ == "__main__":
    main()

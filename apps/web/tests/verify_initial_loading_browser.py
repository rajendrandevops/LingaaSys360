"""App/auth/client/session and real pages against concurrent synthetic fetch APIs.

All native network is intercepted. No servers, database or normal profile are used.
Timings describe the controlled fixture, not production network or Web Vitals.
"""

import argparse
import json
import statistics
import struct
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "http://ui-fix04.test"
BUILD = r"""
const fs=require('fs'),path=require('path');
const root=process.argv[1],out=process.argv[2],before=process.argv[3],strict=process.argv[4]==='true';
require(path.join(root,'node_modules/esbuild')).build({stdin:{contents:`
import React from 'react';import{createRoot}from'react-dom/client';import App from ${JSON.stringify(path.join(root,'apps/web/src/App.tsx'))};import{ToastProvider}from ${JSON.stringify(path.join(root,'apps/web/src/components/Toast.tsx'))};
const app=React.createElement(ToastProvider,null,React.createElement(App));createRoot(document.getElementById('root')).render(${strict?'React.createElement(React.StrictMode,null,app)':'app'});
`,resolveDir:root,loader:'tsx'},bundle:true,format:'iife',jsx:'automatic',outfile:path.join(out,'fixture.js'),define:{'process.env.NODE_ENV':JSON.stringify(strict?'development':'production'),'import.meta.env.DEV':String(strict),'import.meta.env.VITE_API_BASE_URL':JSON.stringify('/api/v1')},plugins:[{name:'offline-css-and-baseline',setup(build){
build.onResolve({filter:/\.css$/},()=>({path:'css',namespace:'empty'}));build.onLoad({filter:/.*/,namespace:'empty'},()=>({contents:'',loader:'js'}));
if(before)build.onLoad({filter:/\.tsx?$/},args=>{let original=path.join(before,path.relative(root,args.path));if(fs.existsSync(original))return{contents:fs.readFileSync(original,'utf8'),loader:args.path.endsWith('.tsx')?'tsx':'ts',resolveDir:path.dirname(args.path)}});
}}]}).catch(e=>{console.error(e.message);process.exit(1)});
"""
FETCH = r"""
const params=new URLSearchParams(location.search);
window.fixture={auth:params.has('session'),restricted:params.has('restricted'),mfa:params.has('mfa'),fullFailure:params.has('full-failure'),summaryFailure:false,empty:params.has('empty'),calls:[],unknown:[]};
const f=window.fixture;
f.shellReady=null;
new MutationObserver(()=>{const link=document.querySelector('.nav-link[href="#/dashboard"]');if(f.auth && f.shellReady===null && link && link.getClientRects().length)f.shellReady=performance.now();}).observe(document,{subtree:true,childList:true,attributes:true});
const dep=Array.from({length:80},(_,i)=>({id:'dep-'+i,name:'Synthetic Department '+i,code:'SYN'+i,description:'Synthetic fixture only',manager_name:'',status:'active',employee_count:2,device_count:2}));
const emp=Array.from({length:160},(_,i)=>({id:'employee-'+i,employee_code:'SYN-'+i,display_name:'Synthetic Employee '+i,ec_number:null,category:'Employee',department_id:'dep-'+(i%80),department_name:dep[i%80].name,status:'active',device_ids:['device-'+i],device_hostnames:['Synthetic Endpoint '+i]}));
const dev=emp.map((e,i)=>({id:'device-'+i,device_uid:'synthetic-'+i,hostname:'Synthetic Endpoint '+i,ip_address:'127.0.0.2',operating_system:'Windows',connection_status:'online',agent_health:'healthy',inventory_status:'current',enrollment_status:'assigned',last_seen_at:new Date().toISOString(),employee_id:e.id,employee_code:e.employee_code,employee_name:e.display_name,department_id:e.department_id,employee_category:'Employee',department_name:e.department_name}));
const profile=()=>({id:'synthetic-root',username:'fixture.root',display_name:'Synthetic Root',roles:[f.restricted?'Dashboard only':'Super Admin'],permissions:f.restricted?['dashboard:view']:[],is_super_admin:!f.restricted,two_factor_required:true,two_factor_method:'totp'});
window.fetch=async(input,init={})=>{
 const u=new URL(input,location.href),path=u.pathname.replace('/api/v1',''),method=init.method||'GET',body=init.body?JSON.parse(init.body):{};
 const row={path,query:u.search,method,start:performance.now(),end:null,bytes:0,status:0};f.calls.push(row);
 const full=['/departments','/employees','/devices'].includes(path);
 await new Promise(resolve=>setTimeout(resolve,full?350:25));
 let data,status=200,code='';
 if(path==='/public/organization')data={name:'Synthetic Organization',logo_url:null,timezone:'Asia/Kolkata',updated_at:'2026-11-11T00:00:00Z'};
 else if(path==='/bootstrap/status')data={bootstrap_required:false};
 else if(path==='/auth/login'){
  if(body.password!=='Synthetic!Pass48'){status=401;code='invalid_credentials'}
  else if(f.mfa)data={authentication_state:'second_factor_required',pending_token:'synthetic-pending',expires_in_seconds:300,method:'totp',user:profile()};
  else{f.auth=true;data={authentication_state:'authenticated',access_token:'synthetic-only',user:profile()};}
 }else if(path==='/auth/challenge/verify'){
  if(body.code!=='123456'){status=400;code='invalid_code'}else{f.auth=true;data={authentication_state:'authenticated',access_token:'synthetic-only',user:profile()};}
 }else if(!f.auth){status=401;code='session_expired'}
 else if(path==='/auth/me')data=profile();
 else if(path==='/auth/session'||path==='/auth/activity')data={timeout_seconds:900,remaining_seconds:900};
 else if(path==='/auth/logout'){f.auth=false;status=204;}
 else if(full&&(f.fullFailure||f.restricted)){status=f.restricted?403:503;code='service_unavailable';}
 else if(path==='/departments')data=f.empty?[]:dep;
 else if(path==='/employees')data=f.empty?[]:emp;
 else if(path==='/devices')data=f.empty?[]:dev;
 else if(path==='/departments/directory')data={items:f.empty?[]:dep.slice(0,20),total:f.empty?0:80,page:1,page_size:20,counts:{total:f.empty?0:80,active:f.empty?0:80,inactive:0}};
 else if(path==='/employees/directory')data={items:f.empty?[]:emp.slice(0,20),total:f.empty?0:160,page:1,page_size:20,counts:{total:f.empty?0:160,active:f.empty?0:160,inactive:0,assigned_devices:f.empty?0:160}};
 else if(path==='/devices/directory')data={items:f.empty?[]:dev.slice(0,20),total:f.empty?0:160,page:1,page_size:20,counts:{'All Devices':f.empty?0:160,Assigned:f.empty?0:160,Unassigned:0,Online:f.empty?0:160,Offline:0,Stale:0,'Never Connected':0,'Needs Attention':0,Unknown:0}};
 else if(path==='/employee-categories')data=['Employee'];
 else if(path==='/monitoring/summary'){
  if(f.summaryFailure){status=503;code='service_unavailable'}else data={managed_devices:f.empty?0:160,assigned_devices:f.empty?0:160,unassigned_devices:0,online_devices:f.empty?0:160,offline_devices:0,stale_devices:0,never_connected_devices:0,employees:f.empty?0:160,departments:f.empty?0:80,open_alerts:0,usage_observations:0,as_of:new Date().toISOString(),telemetry_available:false,agent_collection:'not_implemented'};
 }else if(path==='/monitoring/capabilities')data={modules:{productivity:{read_status:'disabled',collection_status:'not_implemented'}},live_view:{control_status:'disabled'},schema_revision:'synthetic'};
 else if(path==='/productivity/categories')data=[{id:'category',label:'Synthetic Category',kind:'application'}];
 else if(path==='/productivity/rules')data=[];
 else{f.unknown.push(path);console.error('Unexpected fixture endpoint '+path);status=500;code='unexpected_fixture_request'}
 const payload=status>=400?{error:{code,message:'Synthetic '+code}}:{data};
 const text=status===204?'':JSON.stringify(payload);row.bytes=new TextEncoder().encode(text).length;row.status=status;row.end=performance.now();
 return new Response(text||null,{status,headers:{'Content-Type':'application/json'}});
};
"""


def capture_settled_screenshot(page, path: Path, *, full_page: bool):
    """Capture only settled synthetic content and retain native PNG dimensions."""
    page.evaluate("async () => { await document.fonts.ready; }")
    page.wait_for_function("fixture.calls.every(c => c.end !== null)")
    page.wait_for_function(
        """() => document.getAnimations().every(a => {
          const timing = a.effect?.getComputedTiming();
          return timing?.iterations === Infinity ||
            (!a.pending && a.playState !== 'running');
        })"""
    )
    page.evaluate(
        "async () => { await new Promise(requestAnimationFrame); "
        "await new Promise(requestAnimationFrame); }"
    )
    evidence = page.evaluate(
        """() => ({
          viewportWidth: innerWidth,
          clientWidth: document.documentElement.clientWidth,
          scrollWidth: document.documentElement.scrollWidth,
          devicePixelRatio,
          visualViewportScale: visualViewport.scale,
          cssZoom: getComputedStyle(document.documentElement).zoom,
          compatMode: document.compatMode,
          fontsStatus: document.fonts.status
        })"""
    )
    assert evidence["compatMode"] == "CSS1Compat", evidence
    assert evidence["viewportWidth"] == page.viewport_size["width"], evidence
    assert evidence["scrollWidth"] == evidence["clientWidth"], evidence
    session = page.context.new_cdp_session(page)
    try:
        metrics = session.send("Page.getLayoutMetrics")
        browser_zoom = metrics["cssVisualViewport"].get("zoom")
    finally:
        session.detach()
    assert browser_zoom == 1, {"browserZoom": browser_zoom, **evidence}
    data = page.screenshot(path=str(path), full_page=full_page)
    width, height = struct.unpack(">II", data[16:24])
    assert width == evidence["viewportWidth"], evidence
    return {
        **evidence,
        "path": str(path),
        "captureType": "full-page" if full_page else "viewport",
        "pngWidth": width,
        "pngHeight": height,
        "browserZoom": browser_zoom,
        "browserZoomSource": "CDP Page.getLayoutMetrics cssVisualViewport.zoom",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--measure-only", action="store_true")
    args = parser.parse_args()
    output = args.output.resolve()
    if output == ROOT or ROOT in output.parents:
        parser.error("Use external output")
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "node",
            "-e",
            BUILD,
            str(ROOT),
            str(output),
            str(args.before or ""),
            str(args.strict).lower(),
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=45,
    )
    css = "\n".join(
        (ROOT / "apps/web/src" / f).read_text(encoding="utf-8-sig")
        for f in [
            "components/auth-preview.css",
            "components/toast.css",
            "styles.css",
            "dark.css",
            "components/operations.css",
            "product.css",
            "enterprise.css",
            "components/departments.css",
            "components/employee-detail.css",
            "components/monitoring/monitoring.css",
            "components/dashboard.css",
        ]
    )
    html = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
        + css
        + '</style><div id="root"></div><script>'
        + (output / "fixture.js").read_text(encoding="utf-8")
        + "</script></html>"
    )
    checks, samples, phases, errors, network = [], [], [], [], []
    screenshots = []

    def check(name, value):
        checks.append({"case": name, "passed": bool(value)})
        if not value:
            raise AssertionError(name)

    def idle(page):
        page.wait_for_function("fixture.calls.every(c=>c.end!==null)")

    def calls(page):
        return page.evaluate("fixture.calls")

    def stats(rows):
        counts = {}
        for row in rows:
            counts[row["method"] + " " + row["path"]] = (
                counts.get(row["method"] + " " + row["path"], 0) + 1
            )
        return {
            "counts": counts,
            "payload_bytes": sum(r["bytes"] for r in rows),
            "list_requests": sum(
                r["path"] in ["/departments", "/employees", "/devices"] for r in rows
            ),
        }

    def log_phase(page, name, offset, start):
        elapsed = page.evaluate("performance.now()") - start
        idle(page)
        result = {"phase": name, "usable_ms": elapsed, **stats(calls(page)[offset:])}
        if name == "login-dashboard":
            result["navigation_ready_ms"] = page.evaluate("fixture.shellReady") - start
        phases.append(result)
        return result

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        contexts = []

        def start(query="", route="login"):
            context = browser.new_context(
                viewport={"width": 1440, "height": 1000},
                device_scale_factor=1,
                service_workers="block",
            )
            contexts.append(context)
            context.add_init_script(FETCH)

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
                        status=200,
                        content_type="image/png",
                        body=(
                            ROOT
                            / "apps/web/public/brand"
                            / r.request.url.rsplit("/", 1)[1]
                        ).read_bytes(),
                    )
                else:
                    network.append(r.request.url)
                    r.abort()

            context.route("**/*", intercept)
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "console",
                lambda message: (
                    errors.append(message.text) if message.type == "error" else None
                ),
            )
            page.goto(
                ORIGIN + "/?" + query + "#/" + route, wait_until="domcontentloaded"
            )
            return context, page

        def login(page, password="Synthetic!Pass48"):
            page.get_by_label("Username or email", exact=True).fill("fixture.root")
            page.get_by_label("Password", exact=True).fill(password)
            page.get_by_role("button", name="Sign in securely", exact=True).click()

        try:
            for index in range(3):
                context, page = start()
                expect(
                    page.get_by_role("button", name="Sign in securely", exact=True)
                ).to_be_enabled()
                idle(page)
                page.get_by_label("Username or email", exact=True).fill("fixture.root")
                page.get_by_label("Password", exact=True).fill("Synthetic!Pass48")
                offset = len(calls(page))
                anchor = page.evaluate("performance.now()")
                page.get_by_role(
                    "button", name="Sign in securely", exact=True
                ).evaluate(
                    "e=>e.form.addEventListener('submit',()=>window.fixtureActionStart=performance.now(),{once:true})"
                )
                page.get_by_role("button", name="Sign in securely", exact=True).click()
                expect(page.locator(".dashboard-kpi")).to_have_count(6)
                anchor = page.evaluate("window.fixtureActionStart")
                result = log_phase(page, "login-dashboard", offset, anchor)
                samples.append(result)
                if index == 0:
                    for route, ready in [
                        ("departments", ".org-dept__table-wrap tbody tr"),
                        ("employees", ".employees-table tbody tr"),
                        ("devices", ".devices-table tbody tr"),
                    ]:
                        offset = len(calls(page))
                        anchor = page.evaluate("performance.now()")
                        page.get_by_role(
                            "link", name=route.title(), exact=True
                        ).evaluate(
                            "e=>e.addEventListener('click',()=>window.fixtureActionStart=performance.now(),{once:true})"
                        )
                        page.get_by_role("link", name=route.title(), exact=True).click()
                        if route == "employees":
                            expect(
                                page.get_by_role(
                                    "heading", name="Employees", exact=True
                                )
                            ).to_be_visible()
                            page.wait_for_function(
                                "document.querySelectorAll('tbody tr').length>0"
                            )
                        else:
                            page.wait_for_function(
                                "(selector)=>document.querySelectorAll(selector).length>0",
                                arg=ready,
                            )
                        log_phase(
                            page,
                            route,
                            offset,
                            page.evaluate("window.fixtureActionStart"),
                        )
                    page.go_back()
                    expect(
                        page.get_by_role("heading", name="Employees", exact=True)
                    ).to_be_visible()
                    page.go_forward()
                    expect(
                        page.get_by_role("heading", name="Devices", exact=True)
                    ).to_be_visible()
                    check("browser back/forward navigates directories", True)
                    idle(page)
                context.close()
                contexts.remove(context)
            if not args.measure_only:
                context, page = start("mfa=1")
                login(page, "wrong")
                expect(page.get_by_role("alert")).to_contain_text(
                    "Synthetic invalid_credentials"
                )
                check(
                    "invalid login does not preload inventory",
                    not any(
                        c["path"] in ["/departments", "/employees", "/devices"]
                        for c in calls(page)
                    ),
                )
                login(page)
                expect(page.get_by_label("Six-digit code", exact=True)).to_be_visible()
                check(
                    "MFA challenge cannot preload inventory",
                    not any(
                        c["path"] in ["/departments", "/employees", "/devices"]
                        for c in calls(page)
                    ),
                )
                page.get_by_label("Six-digit code", exact=True).fill("000000")
                page.get_by_role(
                    "button", name="Verify and continue", exact=True
                ).click()
                expect(page.get_by_role("alert")).to_be_visible()
                page.get_by_label("Six-digit code", exact=True).fill("123456")
                page.get_by_role(
                    "button", name="Verify and continue", exact=True
                ).click()
                expect(page.locator(".dashboard-kpi")).to_have_count(6)
                check("valid synthetic MFA completes through original UI", True)
                page.evaluate("fixture.summaryFailure=true;location.hash='#/devices'")
                expect(
                    page.get_by_role("heading", name="Devices", exact=True)
                ).to_be_visible()
                page.get_by_role("link", name="Dashboard", exact=True).click()
                expect(
                    page.get_by_role("button", name="Retry summary", exact=True)
                ).to_be_visible()
                page.evaluate("fixture.summaryFailure=false")
                page.get_by_role("button", name="Retry summary", exact=True).click()
                expect(page.locator(".dashboard-kpi")).to_have_count(6)
                check("Dashboard API error and retry", True)
                context.close()
                contexts.remove(context)
                context, page = start("session=1&restricted=1", route="dashboard")
                expect(page.locator(".dashboard-kpi")).to_have_count(6)
                page.evaluate("location.hash='#/employees'")
                expect(
                    page.get_by_role("heading", name="Access restricted")
                ).to_be_visible()
                check(
                    "restricted route has no directory request",
                    not any(
                        c["path"].startswith(("/departments", "/employees", "/devices"))
                        for c in calls(page)
                    ),
                )
                page.evaluate(
                    "fixture.auth=false;dispatchEvent(new CustomEvent('lingaasys-session-change',{detail:'policy'}))"
                )
                expect(
                    page.get_by_role("button", name="Sign in securely", exact=True)
                ).to_be_visible()
                check("session expiry returns to login", True)
                context.close()
                contexts.remove(context)
                context, page = start("session=1&full-failure=1", route="dashboard")
                if args.before:
                    expect(
                        page.get_by_role("button", name="Retry connection")
                    ).to_be_visible()
                    check("baseline inventory outage blocks app bootstrap", True)
                else:
                    expect(page.locator(".dashboard-kpi")).to_have_count(6)
                    check("unrelated inventory outage does not block Dashboard", True)
                    page.get_by_role("link", name="Departments", exact=True).click()
                    expect(
                        page.get_by_role("button", name="Retry departments", exact=True)
                    ).to_be_visible()
                    page.evaluate("fixture.fullFailure=false")
                    page.get_by_role(
                        "button", name="Retry departments", exact=True
                    ).click()
                    page.wait_for_function(
                        "document.querySelectorAll('.org-dept__table-wrap tbody tr').length>0"
                    )
                    check("department error retries locally", True)
                context.close()
                contexts.remove(context)
                context, page = start("session=1&empty=1", route="dashboard")
                expect(page.locator(".dashboard-kpi")).to_have_count(6)
                expect(page.locator(".dashboard-kpi strong").first).to_have_text("0")
                check("empty summary remains supported", True)
                for theme, width in [("light", 1440), ("dark", 390)]:
                    page.set_viewport_size({"width": width, "height": 1000})
                    page.evaluate("v=>document.documentElement.dataset.theme=v", theme)
                    screenshots.append(
                        capture_settled_screenshot(
                            page,
                            output / f"dashboard-{theme}-{width}.png",
                            full_page=True,
                        )
                    )
                for route, message in [
                    ("departments", "No departments match this search."),
                    ("employees", "No matching employee or device found."),
                    ("devices", "No enrolled devices."),
                ]:
                    page.evaluate('route=>location.hash="#/"+route', route)
                    expect(page.get_by_text(message, exact=True)).to_be_visible()
                    check(route + " empty-data state", True)
                page.set_viewport_size({"width": 1440, "height": 1000})
                page.get_by_role("button", name="Account menu", exact=False).click()
                page.get_by_role("button", name="Sign Out", exact=True).click()
                expect(
                    page.get_by_role("button", name="Sign in securely", exact=True)
                ).to_be_visible()
                check("logout returns to login", True)
                context.close()
                contexts.remove(context)
                for route in ["employees", "devices"]:
                    context, page = start("session=1", route=route)
                    page.wait_for_function(
                        "document.querySelectorAll('tbody tr').length>0"
                    )
                    idle(page)
                    if route == "employees":
                        expect(
                            page.locator("tbody tr").first.locator("td").nth(2)
                        ).to_have_text("1")
                        check(
                            "cold employee device count comes from directory contract",
                            True,
                        )
                    else:
                        expect(
                            page.get_by_label("Department", exact=True).locator(
                                "option"
                            )
                        ).to_have_count(81)
                        expect(
                            page.get_by_label("Employee", exact=True).locator("option")
                        ).to_have_count(161)
                        check("cold Device filter lists load on its own screen", True)
                    if not args.before:
                        check(
                            route + " does not fetch full device inventory",
                            not any(c["path"] == "/devices" for c in calls(page)),
                        )
                    context.close()
                    contexts.remove(context)
                context, page = start(
                    "session=1", route="departments?department=dep-0&section=employees"
                )
                expect(
                    page.get_by_role(
                        "heading", name="Synthetic Department 0", exact=True
                    )
                ).to_be_visible()
                expect(page.locator(".org-dept__employee-card")).to_have_count(2)
                check(
                    "cold department workspace has assignment-backed employee/device data",
                    True,
                )
                idle(page)
                if not args.before:
                    check(
                        "department full lists fetched once each",
                        all(
                            sum(c["path"] == path for c in calls(page)) == 1
                            for path in ["/departments", "/devices", "/employees"]
                        ),
                    )
                context.close()
                contexts.remove(context)
                context, page = start("session=1", route="productivity")
                page.get_by_role(
                    "button", name="Classification rules", exact=True
                ).click()
                scope = page.get_by_label("Rule scope", exact=False)
                expect(scope.locator("option")).to_have_count(81)
                count = sum(c["path"] == "/departments" for c in calls(page))
                scope.select_option("dep-0")
                idle(page)
                check(
                    "classification department options survive deferred loading", True
                )
                check(
                    "scope changes do not refetch department list",
                    sum(c["path"] == "/departments" for c in calls(page)) == count,
                )
                context.close()
                contexts.remove(context)
                if not args.before:
                    context, page = start(
                        "session=1&full-failure=1", route="productivity"
                    )
                    page.get_by_role(
                        "button", name="Classification rules", exact=True
                    ).click()
                    retry = page.get_by_role(
                        "button", name="Retry classification data", exact=True
                    )
                    expect(retry).to_be_visible()
                    page.evaluate("fixture.fullFailure=false")
                    retry.click()
                    expect(
                        page.get_by_label("Rule scope", exact=False).locator("option")
                    ).to_have_count(81)
                    check("classification dependency error retries locally", True)
                    context.close()
                    contexts.remove(context)
            check("no native network outside fixture documents/assets", not network)
            check("no browser rendering exceptions", not errors)
        finally:
            result = {
                "strict": args.strict,
                "baseline": bool(args.before),
                "samples": samples,
                "median_login_usable_ms": statistics.median(
                    s["usable_ms"] for s in samples
                )
                if samples
                else None,
                "phases": phases,
                "checks": checks,
                "errors": errors,
                "network": network,
                "browser": browser.version,
                "screenshots": screenshots,
                "timing_scope": "Controlled concurrent synthetic fetch: full lists 350ms; other endpoints 25ms. API JSON body bytes only, not compressed network size. Production/development React bundles are local fixture builds.",
            }
            (output / "results.json").write_text(
                json.dumps(result, indent=2), encoding="utf-8"
            )
            for context in contexts:
                context.close()
            browser.close()
            print(
                json.dumps(
                    {
                        "passed": sum(c["passed"] for c in checks),
                        "failed": sum(not c["passed"] for c in checks),
                        "median_ms": result["median_login_usable_ms"],
                        "phases": phases,
                        "errors": errors,
                    }
                )
            )


if __name__ == "__main__":
    main()

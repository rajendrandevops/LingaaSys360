"""Real Device inventory/drawer with synthetic modules; no servers or telemetry."""

import argparse
import json
import re
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_responsive_workspace_browser import CSS_FILES, ROOT

BUILD = r"""
const fs=require('fs'),path=require('path');const root=process.argv[1],out=process.argv[2],before=process.argv[3];
const fixture=`
const long=window.content==='long';
const department={id:'dep',name:long?'SyntheticDepartment'.repeat(6):'Synthetic Department',status:'Active'};
const employee={id:'employee',employee_code:'SYN-001',display_name:long?'EmployeeName'.repeat(10):'Synthetic Employee',department_id:'dep',status:'active',category:'Employee'};
const rows=[0,1,2].map(i=>({id:i?'device-'+i:'device',device_uid:long?'HARDWARE-UID-'.repeat(24):'synthetic-uid-'+i,hostname:long&&i===0?'SyntheticHostname'.repeat(15):'Synthetic Endpoint '+i,ip_address:long?'2001:0db8:1234:5678:90ab:cdef:1234:5678':'127.0.0.2',observed_source_ip:'127.0.0.2',local_ip_addresses:['127.0.0.2','2001:db8::1'],operating_system:long?'OperatingSystem'.repeat(14):'Windows',os_version:'Synthetic version',architecture:'AMD64',agent_version:'synthetic',agent_health:'healthy',inventory_status:'current',connection_status:i===2?'offline':'online',enrollment_status:i===1?'enrolled':'assigned',service_status:'running',policy_sync_status:'not_supported',diagnostic_codes:long?['DIAGNOSTIC-'.repeat(30)]:[],queue_depth:0,employee_id:i===1?null:'employee',employee_name:employee.display_name,employee_code:employee.employee_code,department_id:i===1?null:'dep',department_name:department.name,first_seen_at:'2026-11-12T00:00:00Z',last_seen_at:'2026-11-12T00:00:00Z',assignment_history:[{id:'synthetic-history',employee_name:employee.display_name,employee_code:employee.employee_code,department_name:department.name,assigned_at:'2026-11-12T00:00:00Z',unassigned_at:null}]}));
window.fixtureCalls=[];window.directoryReads=[];
const map=v=>({id:v.id,deviceUid:v.device_uid,hostname:v.hostname,ipAddress:v.ip_address,os:v.operating_system,osVersion:v.os_version,agentVersion:v.agent_version,agentHealth:v.agent_health,enrollmentStatus:v.enrollment_status,inventoryStatus:v.inventory_status,lastSeen:'Synthetic timestamp',connectionStatus:v.connection_status==='online'?'Online':'Offline',observedSessions:[],assignment:v.employee_id?{employeeId:v.employee_id,employeeCode:v.employee_code,displayName:v.employee_name,departmentId:v.department_id,departmentName:v.department_name,category:'Employee'}:null});
export const getManagedDevices=()=>[],getOperationalDepartments=()=>[department],getOperationalEmployees=()=>[{id:employee.id,name:employee.display_name,employeeCode:employee.employee_code,departmentId:'dep'}];
export const mapApiDevice=map,mapApiDepartment=v=>v,setManagedDevices=()=>{};
export class ApiError extends Error {}
export const apiErrorMessage=e=>e.message;
export const api={departments:async()=>[department],employees:async()=>[employee],deviceDirectory:async o=>{window.directoryReads.push(o);if(window.state==='loading')return new Promise(()=>{});if(window.state==='error')throw new Error('Synthetic inventory unavailable');const pool=rows.filter(d=>(!o.departmentId||d.department_id===o.departmentId)&&(!o.employeeId||d.employee_id===o.employeeId)&&(!o.q||[d.hostname,d.device_uid,d.employee_name].join(' ').toLowerCase().includes(o.q.toLowerCase())));let items=window.state==='empty'?[]:pool.filter(d=>o.view==='Assigned'?d.employee_id:o.view==='Unassigned'?!d.employee_id:o.view==='Offline'?d.connection_status==='offline':true);return {items,total:items.length,page:o.page,page_size:20,as_of:'2026-11-12T00:00:00Z',counts:{'All Devices':3,Assigned:2,Unassigned:1,Online:2,Offline:1,Stale:0,'Never Connected':0,'Needs Attention':0,Unknown:0}}},deviceById:async id=>{if(window.detailState==='loading')return new Promise(()=>{});if(window.detailState==='error')throw new Error('Synthetic details unavailable');return rows.find(d=>d.id===id)}};
api.departmentDirectory=async o=>({items:[{...department,status:'active'}],total:1,page:o.page||1,page_size:20,counts:{}});
api.departmentById=async()=>({...department,status:'active'});
api.employeeDirectory=async o=>({items:[employee],total:1,page:o.page||1,page_size:20,counts:{}});
api.getEmployeeById=async()=>({...employee,devices:[]});
for(const method of ['assignDevice','unassignDevice','revokeAgentCredential'])api[method]=async(...args)=>{window.fixtureCalls.push({method,args});throw new Error('Synthetic write not permitted in layout fixtures')};
`;
require(path.join(root,'node_modules/esbuild')).build({stdin:{contents:`
import React from 'react';import{createRoot}from'react-dom/client';
import Devices from ${JSON.stringify(path.join(root,'apps/web/src/components/Devices.tsx'))};
import{ToastProvider}from ${JSON.stringify(path.join(root,'apps/web/src/components/Toast.tsx'))};
const can=k=>k!=='super-admin'&&(!window.readOnly||k.endsWith(':view'));
createRoot(document.getElementById('root')).render(React.createElement(ToastProvider,null,React.createElement(Devices,{headingRef:null,can})));
`,resolveDir:root,loader:'tsx'},bundle:true,format:'iife',jsx:'automatic',outfile:path.join(out,'fixture.js'),plugins:[{name:'synthetic-devices',setup(b){
b.onResolve({filter:/\/lib\/api\/client$|\/data\/operational$/},()=>({path:'fixture',namespace:'fixture'}));b.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:fixture,loader:'js'}));b.onResolve({filter:/\.css$/},()=>({path:'empty',namespace:'empty'}));b.onLoad({filter:/.*/,namespace:'empty'},()=>({contents:'',loader:'js'}));
if(before)b.onLoad({filter:/Devices\.tsx$/},args=>({contents:fs.readFileSync(path.join(before,'apps/web/src/components/Devices.tsx'),'utf8'),loader:'tsx',resolveDir:path.dirname(args.path)}));
}}]}).catch(e=>{console.error(e.message);process.exit(1)});
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    assert out != ROOT and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(out), str(args.before or "")],
        capture_output=True,
        check=True,
        cwd=ROOT,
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
    records, checks, errors, network = [], [], [], []

    def check(name, value):
        checks.append({"case": name, "passed": bool(value)})
        assert value, name

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        def open_case(
            theme,
            width,
            content="short",
            state="normal",
            detail_state="normal",
            read_only=False,
        ):
            context = browser.new_context(
                viewport={"width": width, "height": 780},
                device_scale_factor=1,
                service_workers="block",
            )
            context.route("**/*", lambda r: (network.append(r.request.url), r.abort()))
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.set_content(
                '<!doctype html><html lang="en" data-theme="' + theme + '">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                "<style>"
                + "\n".join(css)
                + '</style><main class="page product-page" id="root"></main></html>'
            )
            page.evaluate(
                "([c,s,d,r])=>{window.content=c;window.state=s;window.detailState=d;window.readOnly=r;location.hash='#/devices'}",
                [content, state, detail_state, read_only],
            )
            page.add_script_tag(
                content=(out / "fixture.js").read_text(encoding="utf-8")
            )
            expect(page.get_by_role("heading", level=1)).to_be_visible()
            if state == "normal":
                expect(page.locator("tbody tr")).to_have_count(3)
            page.wait_for_timeout(400)
            page.evaluate(
                "async()=>{await document.fonts.ready;await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame)}"
            )
            return context, page

        try:
            cases = [
                (t, w, c, "normal")
                for t in ["light", "dark"]
                for w in [320, 390, 768, 1440]
                for c in ["short", "long"]
            ]
            cases += [
                (t, 390, "short", s)
                for t in ["light", "dark"]
                for s in ["loading", "empty", "error"]
            ]
            for theme, width, content, state in cases:
                name = f"devices-{theme}-{width}-{content}-{state}"
                context, page = open_case(theme, width, content, state)
                row = page.evaluate("""()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,
                  tableWidth:document.querySelector('table')?.getBoundingClientRect().width,
                  cards:[...document.querySelectorAll('.ops-metric-button')].map(e=>({top:e.getBoundingClientRect().top,height:e.getBoundingClientRect().height})),
                  dpr:devicePixelRatio,zoom:getComputedStyle(document.documentElement).zoom,scale:visualViewport.scale})""")
                if not args.before:
                    check(name + " document fits", row["scroll"] <= width)
                    grouped = {}
                    for card in row["cards"]:
                        grouped.setdefault(round(card["top"]), []).append(
                            card["height"]
                        )
                    check(
                        name + " comparable cards align",
                        all(max(v) - min(v) < 1 for v in grouped.values()),
                    )
                    if state == "loading":
                        expect(
                            page.get_by_text(re.compile(r"^Loading device inventory"))
                        ).to_be_visible()
                    elif state == "empty":
                        expect(
                            page.get_by_role(
                                "heading", name="No enrolled devices.", exact=True
                            )
                        ).to_be_visible()
                    elif state == "error":
                        expect(page.get_by_role("alert").first).to_be_visible()

                    table = page.locator(".devices-table")
                    if table.count():
                        check(
                            name + " named scroll region",
                            table.get_attribute("role") == "region",
                        )
                        if content == "long":
                            check(
                                name + " identifiers not ellipsized",
                                table.locator("tbody tr")
                                .first.locator("td")
                                .first.evaluate(
                                    "e=>[...e.querySelectorAll('a,small')].every(n=>getComputedStyle(n).whiteSpace==='normal'&&getComputedStyle(n).textOverflow!=='ellipsis')"
                                ),
                            )
                        table.focus()
                        if table.evaluate("e=>e.scrollWidth>e.clientWidth"):
                            page.keyboard.press("ArrowRight")
                            page.wait_for_timeout(100)
                            check(
                                name + " keyboard scroll",
                                table.evaluate("e=>e.scrollLeft>0"),
                            )
                        table.evaluate("e=>e.scrollLeft=0")
                        page.evaluate("document.activeElement?.blur()")
                page.screenshot(path=str(out / (name + ".png")), full_page=True)
                records.append({"case": name, **row})
                if state == "normal":
                    opener = page.locator("tbody tr").first.get_by_role("link").first
                    opener.click()
                    drawer = page.get_by_role(
                        "dialog", name="Device details", exact=True
                    )
                    expect(drawer).to_be_visible()
                    expect(
                        drawer.get_by_role(
                            "heading", name="Device information", exact=True
                        )
                    ).to_be_visible()
                    for section in ["Overview", "Security", "Activity", "History"]:
                        drawer.get_by_role("tab", name=section, exact=True).click()
                        info = drawer.evaluate("""e=>({width:e.getBoundingClientRect().width,client:e.clientWidth,scroll:e.scrollWidth,
                          closeWidth:e.querySelector('.device-drawer-close').getBoundingClientRect().width,
                          closeScroll:e.querySelector('.device-drawer-close').scrollWidth,closeClient:e.querySelector('.device-drawer-close').clientWidth})""")
                        if not args.before:
                            check(
                                name + " " + section + " drawer fits",
                                info["scroll"] <= info["client"] + 1
                                and info["width"] <= width,
                            )
                            check(
                                name + " " + section + " close label fits",
                                info["closeScroll"] <= info["closeClient"],
                            )
                        if section in {"Overview", "History"}:
                            page.screenshot(
                                path=str(
                                    out / (name + "-drawer-" + section.lower() + ".png")
                                ),
                                full_page=True,
                            )
                        records.append({"case": name + "-" + section, **info})
                    if not args.before:
                        check(
                            name + " focus in drawer",
                            drawer.evaluate("e=>e.contains(document.activeElement)"),
                        )
                    page.keyboard.press("Escape")
                    expect(page.locator("dialog[open]")).to_have_count(0)
                    if not args.before:
                        check(
                            name + " opener focus restored",
                            opener.evaluate("e=>e===document.activeElement"),
                        )
                check(name + " no writes", page.evaluate("fixtureCalls.length") == 0)
                context.close()
            if not args.before:
                for theme in ["light", "dark"]:
                    for width in [320, 390, 768, 1440]:
                        context, page = open_case(theme, width, "long")
                        page.get_by_role("button", name="Assign", exact=True).click()
                        dialog = page.get_by_role(
                            "dialog", name="Assign Managed Device", exact=True
                        )
                        expect(dialog).to_be_visible()
                        check(
                            f"assignment-{theme}-{width} fits",
                            dialog.evaluate(
                                "e=>e.scrollWidth<=e.clientWidth+1 && e.getBoundingClientRect().width<=innerWidth"
                            ),
                        )
                        page.screenshot(
                            path=str(out / f"assignment-{theme}-{width}.png"),
                            full_page=True,
                        )
                        page.keyboard.press("Escape")
                        expect(page.locator("dialog[open]")).to_have_count(0)
                        page.get_by_role(
                            "button", name="Unassign", exact=True
                        ).first.click()
                        expect(
                            page.get_by_role(
                                "dialog", name="Confirm device unassignment"
                            )
                        ).to_be_visible()
                        page.keyboard.press("Escape")
                        expect(page.locator("dialog[open]")).to_have_count(0)
                        check(
                            f"assignment-{theme}-{width} cancel no writes",
                            page.evaluate("fixtureCalls.length") == 0,
                        )
                        context.close()
                for theme in ["light", "dark"]:
                    for detail_state in ["loading", "error"]:
                        context, page = open_case(theme, 390, detail_state=detail_state)
                        page.locator("tbody tr").first.get_by_role("link").first.click()
                        drawer = page.get_by_role(
                            "dialog", name="Device details", exact=True
                        )
                        expect(drawer).to_be_visible()
                        expect(
                            drawer.get_by_role("status")
                            if detail_state == "loading"
                            else drawer.get_by_role("alert")
                        ).to_be_visible()
                        check(
                            theme + detail_state + " drawer state fits",
                            drawer.evaluate("e=>e.scrollWidth<=e.clientWidth+1"),
                        )
                        page.screenshot(
                            path=str(out / f"drawer-{theme}-{detail_state}.png"),
                            full_page=True,
                        )
                        page.keyboard.press("Escape")
                        expect(page.locator("dialog[open]")).to_have_count(0)
                        context.close()
                context, page = open_case("light", 768)
                page.get_by_role("button", name=re.compile(r"^Assigned:")).click()
                expect(page.locator("tbody tr")).to_have_count(2)
                check(
                    "assigned group requests existing view",
                    page.evaluate("directoryReads.at(-1).view==='Assigned'"),
                )
                page.get_by_role("button", name=re.compile(r"^Unassigned ")).click()
                expect(page.locator("tbody tr")).to_have_count(1)
                check(
                    "unassigned group has no employee",
                    page.locator("tbody").get_by_text("Unassigned", exact=True).count()
                    == 1,
                )
                page.get_by_role("searchbox", name="Search devices", exact=True).fill(
                    "Synthetic"
                )
                page.wait_for_function("directoryReads.some(o=>o.q==='Synthetic')")
                page.get_by_role("combobox", name="Department", exact=True).focus()
                page.get_by_role(
                    "combobox", name="Department", exact=True
                ).select_option("dep")
                page.get_by_role("combobox", name="Employee", exact=True).focus()
                page.get_by_role("combobox", name="Employee", exact=True).select_option(
                    "employee"
                )
                page.wait_for_function(
                    "directoryReads.some(o=>o.departmentId==='dep'&&o.employeeId==='employee')"
                )
                check(
                    "independent filters preserved",
                    page.evaluate(
                        "location.hash.includes('department=dep')&&location.hash.includes('employee=employee')"
                    ),
                )
                page.get_by_role(
                    "combobox", name="Connectivity", exact=True
                ).select_option("Offline")
                page.wait_for_function("directoryReads.at(-1).view==='Offline'")
                expect(page.locator("tbody tr")).to_have_count(1)
                count = page.evaluate("directoryReads.length")
                expect(
                    page.get_by_role("button", name="Refresh devices", exact=True)
                ).to_be_enabled()
                page.get_by_role("button", name="Refresh devices", exact=True).click()
                page.wait_for_function("n=>directoryReads.length>n", arg=count)
                check(
                    "refresh preserves view and filters",
                    page.evaluate(
                        "directoryReads.at(-1).view==='Offline'&&directoryReads.at(-1).departmentId==='dep'&&directoryReads.at(-1).employeeId==='employee'"
                    ),
                )
                check(
                    "filter and refresh cause no writes",
                    page.evaluate("fixtureCalls.length") == 0,
                )
                context.close()
                context, page = open_case("light", 390, read_only=True)
                check(
                    "read-only mutation controls disabled",
                    all(
                        not b.is_enabled()
                        for b in page.get_by_role(
                            "button", name="Assign", exact=True
                        ).all()
                    ),
                )
                for label in ["Manage", "Unassign"]:
                    check(
                        "read-only " + label + " disabled",
                        all(
                            not b.is_enabled()
                            for b in page.get_by_role(
                                "button", name=label, exact=True
                            ).all()
                        ),
                    )
                check("read-only no writes", page.evaluate("fixtureCalls.length") == 0)
                context.close()
            check("no native network", not network)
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
                encoding="utf-8",
            )
            browser.close()
    print(json.dumps({"passed": len(checks), "records": len(records)}))


if __name__ == "__main__":
    main()

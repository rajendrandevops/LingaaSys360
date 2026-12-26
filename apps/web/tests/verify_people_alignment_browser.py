"""Department/Employee source rendering and interactions; synthetic modules only."""

import argparse
import json
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_responsive_workspace_browser import CSS_FILES, ROOT

BUILD = r"""
const fs=require('fs'),path=require('path');const root=process.argv[1],out=process.argv[2],before=process.argv[3];
const fixture=`
const long=window.content==='long',empty=window.state==='empty';
const dep={id:'dep',name:long?'DepartmentName'.repeat(8):'Synthetic Department',code:long?'SYNTHETICCODE12345678':'SYN',description:long?'DepartmentDescription'.repeat(20):'Synthetic department description',manager:long?'ManagerName'.repeat(10):'Synthetic Manager',status:'Active',employeeCount:3,deviceCount:1};
const device={id:'device',hostname:long?'SyntheticHost'.repeat(15):'Synthetic Endpoint',ipAddress:'127.0.0.2',os:'Windows',agentVersion:'test',lastSeen:'Not reported',connectionStatus:'Online',observedSessions:[],assignment:{employeeId:'employee',employeeCode:'SYN-1',displayName:'Synthetic Employee',departmentId:'dep',category:'Employee'}};
const employees=empty?[]:[0,1,2].map(i=>({id:i?'employee-'+i:'employee',employeeCode:long?'EMPLOYEEID'.repeat(4):'SYN-'+(i+1),displayName:long&&i===0?'EmployeeName'.repeat(10):'Synthetic Employee '+i,name:long&&i===0?'EmployeeName'.repeat(10):'Synthetic Employee '+i,departmentId:'dep',category:'Employee',status:'active',devices:i?[]:[device]}));
const raw=employees.map(e=>({id:e.id,employee_code:e.employeeCode,display_name:e.name,department_id:'dep',department_name:dep.name,category:e.category,status:'active',device_ids:e.devices.map(d=>d.id)}));
window.fixtureCalls=[];window.directoryReads=[];
const read=async(value,options)=>{window.directoryReads.push(options);if(window.state==='loading')return new Promise(()=>{});if(window.state==='error')throw new Error('Synthetic directory unavailable');return value};
export const getOperationalDepartments=()=>empty?[]:[dep],getManagedDevices=()=>empty?[]:[device],getOperationalEmployees=()=>employees;
export const mapApiDepartment=v=>v,mapApiDevice=v=>v;
export const setOperationalDepartments=()=>{},setManagedDevices=()=>{},addOperationalEmployee=()=>{};
export const hydrateOperationalData=async()=>({departments:empty?[]:[dep],devices:empty?[]:[device]});
export const updateOperationalEmployee=async(id,payload)=>{window.fixtureCalls.push({method:'updateEmployee',payload});if(window.rejectWrite)throw new Error('Synthetic save rejected');return raw[0]};
export class ApiError extends Error {}
export const monitoringTransport=()=>{throw new Error("Unexpected monitoring request in overview fixture")};
export const cacheOperationalEmployee=()=>{};
export const apiErrorMessage=e=>e.message;
export const api={getEmployeeById:async()=>({...raw[0],assignment:null,created_at:null}),employeeDevicesById:async()=>[],departments:async()=>empty?[]:[dep],employeeCategories:async()=>['Employee'],employeeDirectory:o=>read({items:raw,total:raw.length,page:o.page,page_size:20,counts:{total:raw.length,assigned_devices:empty?0:1}},o),departmentDirectory:o=>read({items:empty?[]:[dep],total:empty?0:1,page:o.page,page_size:20,counts:{total:empty?0:1,active:empty?0:1,inactive:0}},o),departmentDependencies:async()=>({dependencies:[{name:'employees',count:3},{name:'devices',count:1}],can_delete:false})};
api.departmentById=async()=>read(dep,{detail:true});
api.employeeDirectory=o=>{const filtered=raw.filter(e=>(!o.departmentId||o.departmentId==='all'||e.department_id===o.departmentId)&&(!o.q||[e.display_name,e.employee_code,e.category].join(' ').toLowerCase().includes(o.q.toLowerCase())));const size=o.pageSize||20;return read({items:filtered.slice(((o.page||1)-1)*size,(o.page||1)*size).map(e=>({...e,device_hostnames:e.device_ids.map(()=>device.hostname),device_summary:e.device_ids.length?{id:device.id,hostname:device.hostname,connection_status:'online'}:null})),total:filtered.length,page:o.page||1,page_size:size,counts:{total:raw.length,assigned_devices:empty?0:1}},o)};
api.deviceDirectory=o=>read({items:empty?[]:[device],total:empty?0:1,page:o.page||1,page_size:20,counts:{}},o);
for(const method of ['createDepartment','updateDepartment','createEmployee','assignDeviceEmployee','unassignDeviceEmployee'])api[method]=async(...args)=>{window.fixtureCalls.push({method,payload:args.at(-1)});if(window.rejectWrite)throw new Error('Synthetic save rejected');return method.includes('Department')?dep:raw[0]};
`;
require(path.join(root,'node_modules/esbuild')).build({stdin:{contents:`
import React from 'react';import{createRoot}from'react-dom/client';
import Departments from ${JSON.stringify(path.join(root,'apps/web/src/components/Departments.tsx'))};
import Employees from ${JSON.stringify(path.join(root,'apps/web/src/components/Employees.tsx'))};
import EmployeeDetail from ${JSON.stringify(path.join(root,'apps/web/src/components/EmployeeDetail.tsx'))};
import{ToastProvider}from ${JSON.stringify(path.join(root,'apps/web/src/components/Toast.tsx'))};
const can=key=>!window.readOnly||key.endsWith(':view');
createRoot(document.getElementById('root')).render(React.createElement(ToastProvider,null,window.section==='profile'?React.createElement(EmployeeDetail,{employeeId:'employee',currentUser:{id:'synthetic',is_super_admin:true,permissions:[]},headingRef:null}):window.section==='departments'?React.createElement(Departments,{can,headingRef:null}):React.createElement(Employees,{can,isSuperAdmin:!window.readOnly,headingRef:null})));
`,resolveDir:root,loader:'tsx'},bundle:true,format:'iife',jsx:'automatic',define:{'import.meta.env.VITE_API_BASE_URL':JSON.stringify('/api/v1'),'import.meta.env.DEV':'false'},outfile:path.join(out,'fixture.js'),plugins:[{name:'synthetic-people',setup(b){
b.onResolve({filter:/\/lib\/api\/client$|\/data\/operational$|^\.\/client$/},()=>({path:'fixture',namespace:'fixture'}));b.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:fixture,loader:'js'}));b.onResolve({filter:/\.css$/},()=>({path:'empty',namespace:'empty'}));b.onLoad({filter:/.*/,namespace:'empty'},()=>({contents:'',loader:'js'}));
if(before)b.onLoad({filter:/(Departments|Employees)\.tsx$/},args=>({contents:fs.readFileSync(path.join(before,'apps/web/src/components',path.basename(args.path)),'utf8'),loader:'tsx',resolveDir:path.dirname(args.path)}));
}}]}).catch(e=>{console.error(e.message);process.exit(1)});
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--interactions-only", action="store_true")
    parser.add_argument("--profile-only", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    assert out != ROOT and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(out), str(args.before or "")],
        check=True,
        capture_output=True,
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
    checks, records, errors, network = [], [], [], []

    def check(name, value):
        checks.append({"case": name, "passed": bool(value)})
        assert value, name

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        def open_case(
            section,
            theme,
            width,
            content="short",
            state="normal",
            detail=False,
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
                "([s,c,state,detail,readOnly])=>{window.section=s;window.content=c;window.state=state;window.readOnly=readOnly;location.hash='#/'+s+(detail?(s==='departments'?'?department=dep&section=employees':'?employee=employee'):'')}",
                [section, content, state, detail, read_only],
            )
            page.add_script_tag(
                content=(out / "fixture.js").read_text(encoding="utf-8")
            )
            expect(page.get_by_role("heading", level=1)).to_be_visible()
            if state == "normal" and not detail and section != "profile":
                expect(page.locator("table")).to_be_visible()
            page.wait_for_timeout(400)
            page.evaluate(
                "async()=>{await document.fonts.ready;await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame)}"
            )
            return context, page

        try:
            cases = [
                (s, t, w, c, "normal", detail)
                for s in ["departments", "employees"]
                for t in ["light", "dark"]
                for w in [320, 390, 768, 1440]
                for c in ["short", "long"]
                for detail in [False, True]
            ]
            cases += [
                (s, t, 390, "short", state, False)
                for s in ["departments", "employees"]
                for t in ["light", "dark"]
                for state in ["loading", "empty", "error"]
            ]
            profiles = [
                ("profile", t, w, c, "normal", False)
                for t in ["light", "dark"]
                for w in [320, 390, 768, 1440]
                for c in ["short", "long"]
            ]
            if not args.before:
                cases += profiles
            if args.profile_only:
                cases = profiles
            for section, theme, width, content, state, detail in (
                [] if args.interactions_only else cases
            ):
                name = f"{section}-{theme}-{width}-{content}-{state}-{'detail' if detail else 'directory'}"
                context, page = open_case(section, theme, width, content, state, detail)
                layout = page.evaluate("""()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,
                  tableWidth:document.querySelector('table')?.getBoundingClientRect().width,
                  rowHeight:document.querySelector('tbody tr')?.getBoundingClientRect().height,
                  cards:[...document.querySelectorAll('.org-dept__employee-card')].map(e=>({top:e.getBoundingClientRect().top,height:e.getBoundingClientRect().height})),
                  dpr:devicePixelRatio,zoom:getComputedStyle(document.documentElement).zoom,scale:visualViewport.scale})""")
                if not args.before:
                    check(name + " document width", layout["scroll"] <= width)
                    region = page.locator("[data-directory-scroll]")
                    if region.count():
                        check(
                            name + " named table region",
                            region.get_attribute("role") == "region"
                            and bool(region.get_attribute("aria-label")),
                        )
                        region.focus()
                        if region.evaluate("e=>e.scrollWidth>e.clientWidth"):
                            page.keyboard.press("ArrowRight")
                            page.wait_for_timeout(120)
                            check(
                                name + " keyboard scroll",
                                region.evaluate("e=>e.scrollLeft>0"),
                            )
                    if state == "error":
                        check(
                            name + " error visible",
                            page.get_by_role("alert").count() > 0,
                        )
                    if (
                        content == "long"
                        and not detail
                        and state == "normal"
                        and section != "profile"
                    ):
                        if width > 1000:
                            check(
                                name + " readable long table",
                                layout["tableWidth"] >= 700,
                            )
                        else:
                            region = page.locator("[data-directory-scroll]")
                            check(
                                name + " readable long cards",
                                region.evaluate(
                                    "e=>e.scrollWidth<=e.clientWidth+1 && [...e.querySelectorAll('tbody th,tbody td')].every(n=>n.getClientRects().length && getComputedStyle(n).textOverflow!=='ellipsis')"
                                ),
                            )
                check(
                    name + " no render writes",
                    page.evaluate("fixtureCalls.length") == 0,
                )
                page.evaluate(
                    "()=>{document.activeElement?.blur();for(const e of document.querySelectorAll('[data-directory-scroll]'))e.scrollLeft=0}"
                )
                page.screenshot(path=str(out / (name + ".png")), full_page=True)
                if not args.before:
                    by_row = {}
                    for card in layout["cards"]:
                        by_row.setdefault(round(card["top"]), []).append(card["height"])
                    check(
                        name + " comparable card rows align",
                        all(max(row) - min(row) < 1 for row in by_row.values()),
                    )
                records.append({"case": name, **layout})
                context.close()
            if not args.before and not args.profile_only:
                for section in ["departments", "employees"]:
                    for theme in ["light", "dark"]:
                        for width in [320, 390, 768, 1440]:
                            context, page = open_case(section, theme, width)
                            trigger = page.get_by_role(
                                "button",
                                name="Add Department"
                                if section == "departments"
                                else "Add Employee",
                                exact=True,
                            )
                            trigger.click()
                            dialog = page.locator("dialog[open]")
                            expect(dialog).to_be_visible()
                            check(
                                f"{section}-{theme}-{width} focus inside dialog",
                                dialog.evaluate(
                                    "e=>e.contains(document.activeElement)"
                                ),
                            )
                            check(
                                f"{section}-{theme}-{width} dialog fits",
                                dialog.evaluate(
                                    "e=>e.scrollWidth<=e.clientWidth+1 && e.getBoundingClientRect().width<=innerWidth"
                                ),
                            )
                            page.screenshot(
                                path=str(out / f"{section}-{theme}-{width}-create.png"),
                                full_page=True,
                            )
                            page.keyboard.press("Escape")
                            expect(dialog).to_have_count(0)
                            check(
                                f"{section}-{theme}-{width} focus restored",
                                trigger.evaluate("e=>e===document.activeElement"),
                            )
                            context.close()
                            context, page = open_case(
                                section,
                                theme,
                                width,
                                content="long",
                                detail=section == "employees",
                            )
                            editor = page.get_by_role(
                                "button",
                                name="Edit"
                                if section == "departments"
                                else "Edit Employee",
                                exact=True,
                            ).first
                            editor.click()
                            dialog = page.locator("dialog[open]")
                            expect(dialog).to_be_visible()
                            check(
                                f"{section}-{theme}-{width} long edit fits",
                                dialog.evaluate(
                                    "e=>e.scrollWidth<=e.clientWidth+1 && e.getBoundingClientRect().width<=innerWidth"
                                ),
                            )
                            page.screenshot(
                                path=str(
                                    out / f"{section}-{theme}-{width}-edit-long.png"
                                ),
                                full_page=True,
                            )
                            page.keyboard.press("Escape")
                            expect(dialog).to_have_count(0)
                            check(
                                f"{section}-{theme}-{width} edit focus restored",
                                editor.evaluate("e=>e===document.activeElement"),
                            )
                            if section == "departments":
                                page.get_by_role(
                                    "button", name="Delete", exact=True
                                ).first.click()
                            else:
                                page.get_by_role(
                                    "button", name="Manage Assignment", exact=True
                                ).click()
                            expect(page.locator("dialog[open]")).to_be_visible()
                            check(
                                f"{section}-{theme}-{width} related dialog fits",
                                page.locator("dialog[open]").evaluate(
                                    "e=>e.scrollWidth<=e.clientWidth+1"
                                ),
                            )
                            page.keyboard.press("Escape")
                            expect(page.locator("dialog[open]")).to_have_count(0)
                            check(
                                f"{section}-{theme}-{width} no cancel writes",
                                page.evaluate("fixtureCalls.length") == 0,
                            )
                            context.close()
                    context, page = open_case(section, "light", 390, read_only=True)
                    check(
                        section + " read-only create unavailable",
                        page.get_by_role(
                            "button",
                            name="Add Department"
                            if section == "departments"
                            else "Add Employee",
                            exact=True,
                        ).count()
                        == 0
                        or page.get_by_role(
                            "button",
                            name="Add Department"
                            if section == "departments"
                            else "Add Employee",
                            exact=True,
                        ).is_disabled(),
                    )
                    check(
                        section + " read-only no writes",
                        page.evaluate("fixtureCalls.length") == 0,
                    )
                    context.close()
                for section in ["departments", "employees"]:
                    context, page = open_case(section, "light", 390)
                    search = page.get_by_label(
                        "Search departments" if section == "departments" else "Search",
                        exact=True,
                    )
                    search.fill("Synthetic")
                    page.wait_for_function("directoryReads.some(o=>o?.q==='Synthetic')")
                    check(
                        section + " search forwarded",
                        page.evaluate("directoryReads.some(o=>o?.q==='Synthetic')"),
                    )
                    search.fill("")
                    page.get_by_role(
                        "button",
                        name="Add Department"
                        if section == "departments"
                        else "Add Employee",
                        exact=True,
                    ).click()
                    dialog = page.locator("dialog[open]")
                    submit = dialog.get_by_role(
                        "button",
                        name="Add Department"
                        if section == "departments"
                        else "Create Employee",
                        exact=True,
                    )
                    submit.click()
                    expect(dialog.get_by_role("alert").first).to_be_visible()
                    check(
                        section + " invalid form no write",
                        page.evaluate("fixtureCalls.length") == 0,
                    )
                    if section == "departments":
                        dialog.locator("input").first.fill("Fixture Created")
                    else:
                        dialog.get_by_label("Employee ID", exact=True).fill("SYN-NEW")
                        dialog.get_by_label("Display Name", exact=True).fill(
                            "Fixture Created"
                        )
                        dialog.locator("select").nth(0).select_option("Employee")
                        dialog.locator("select").nth(1).select_option("dep")
                    page.evaluate("window.rejectWrite=true")
                    submit.click()
                    expect(
                        page.get_by_text("Synthetic save rejected", exact=True)
                    ).to_be_visible()
                    check(section + " failed save stays open", dialog.count() == 1)
                    page.evaluate("window.rejectWrite=false")
                    submit.click()
                    expect(page.locator("dialog[open]")).to_have_count(0)
                    check(
                        section + " successful synthetic create",
                        page.evaluate("fixtureCalls.length") == 2,
                    )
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
    print(json.dumps({"passed": len(checks), "cases": len(records)}))


if __name__ == "__main__":
    main()

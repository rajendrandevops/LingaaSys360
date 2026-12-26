"""Real tab components and shared hook; synthetic modules, no servers or network."""

import argparse
import json
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
BUILD = r"""
const fs=require('fs'),path=require('path');
const root=process.argv[1],out=process.argv[2],before=process.argv[3];
const esbuild=require(path.join(root,'node_modules/esbuild'));
const fixture=`
const dep={id:'dep',name:'Synthetic Department',code:'SYN',description:'',manager:'',status:'Active',employeeCount:1,deviceCount:1};
const device={id:'device',hostname:'Synthetic Endpoint',ipAddress:'127.0.0.2',os:'Windows',agentVersion:'test',lastSeen:'Not reported',connectionStatus:'Online',observedSessions:[],assignment:{employeeId:'employee',employeeCode:'SYN-1',displayName:'Synthetic Employee',departmentId:'dep',category:'Employee'}};
const employee={id:'employee',employeeCode:'SYN-1',displayName:'Synthetic Employee',name:'Synthetic Employee',departmentId:'dep',category:'Employee',devices:[device]};
export const getOperationalDepartments=()=>[dep],getManagedDevices=()=>[device],getOperationalEmployees=()=>[employee];
export const mapApiDepartment=()=>dep,mapApiDevice=()=>device;
export const setOperationalDepartments=()=>{},setOperationalEmployees=()=>{},setManagedDevices=()=>{},addOperationalEmployee=()=>{},updateOperationalEmployee=()=>{throw new Error('No mutations permitted')};
export const hydrateOperationalData=async()=>({departments:[dep],devices:[device]});
const rawEmployee={id:'employee',employee_code:'SYN-1',display_name:'Synthetic Employee',department_id:'dep',department_name:dep.name,category:'Employee',status:'active'};
const rawDevice={id:'device',device_uid:'synthetic-device',hostname:device.hostname,connection_status:'online',enrollment_status:'assigned',assignment_history:[],local_ip_addresses:[],diagnostic_codes:[],employee_id:'employee',department_id:'dep',employee_name:employee.name,department_name:dep.name};
export class ApiError extends Error {}
export const apiErrorMessage=e=>e.message;
export const api={departments:async()=>[dep],employees:async()=>[rawEmployee],employeeCategories:async()=>['Employee'],employeeDirectory:async()=>({items:[rawEmployee],total:1,page:1,page_size:20}),departmentDirectory:async()=>({items:[dep],total:1,page:1,page_size:20,counts:{total:1,active:1}}),deviceById:async()=>rawDevice,deviceDirectory:async q=>{window.requests.push(q);return {items:[],total:0,page:1,page_size:20,counts:Object.fromEntries(['All Devices','Assigned','Unassigned','Online','Offline','Stale','Never Connected','Needs Attention','Unknown'].map(v=>[v,0]))}},passwordPolicy:async()=>({min_length:14,max_length:128,require_categories:true})};
api.departmentById=async()=>dep;

`;
const c=n=>JSON.stringify(path.join(root,'apps/web/src/components',n+'.tsx'));
const entry=`
import React,{useState,useEffect} from 'react';import {createRoot} from 'react-dom/client';
import Departments from ${c('Departments')};import Employees from ${c('Employees')};import AdministrationPage from ${c('AdministrationPage')};import DeviceDetailsDrawer from ${c('DeviceDetailsDrawer')};import Devices from ${c('Devices')};
import {ToastProvider} from ${c('Toast')};import {useTabs} from ${JSON.stringify(path.join(root,'apps/web/src/lib/tabs.ts'))};
window.requests=[];
const rootUser={id:'synthetic-root',username:'synthetic.root',display_name:'Synthetic Root',roles:[],permissions:[],is_super_admin:true};
function AccountRoute(){const[hash,setHash]=useState(location.hash);useEffect(()=>{let h=()=>setHash(location.hash);addEventListener('hashchange',h);return()=>removeEventListener('hashchange',h)},[]);return <AdministrationPage key={hash} page="account" currentUser={rootUser} headingRef={null} onSessionsRevoked={()=>{throw new Error('No security operation permitted')}}/>}
function Demo({orientation='horizontal'}){const[selected,setSelected]=useState('one');const[options,setOptions]=useState([{value:'one'},{value:'disabled',disabled:true},{value:'hidden',hidden:true},{value:'two'},{value:'three'}]);const[count,setCount]=useState(0);const t=useTabs(selected,options,setSelected,{orientation});window.updateDemo=(v)=>v==='remove'?setOptions(options.filter(o=>o.value!==selected)):setCount(n=>n+1);return <><div {...t.listProps} aria-label={'Demo '+orientation}>{options.map(o=><button key={o.value} {...t.getTabProps(o.value)}>{o.value}</button>)}</div><section {...t.panelProps}>{selected} {count}</section></>}
let mounted;
window.renderCase=(name)=>{if(mounted)mounted.unmount();document.getElementById('root').innerHTML='';location.hash=name==='departments'?'#/departments?department=dep&section=overview':name==='employees'?'#/employees?employee=employee':name==='account'?'#/account':'#/devices';let content=name==='departments'?<Departments can={()=>true} headingRef={null}/>:name==='employees'?<Employees can={()=>true} isSuperAdmin={true} headingRef={null}/>:name==='account'?<AccountRoute/>:name==='drawer'?<DeviceDetailsDrawer deviceId="device" revision={0} can={()=>false} onClose={()=>{}} onAssign={()=>{}} onUnassign={()=>{}} onChanged={()=>{}}/>:name==='devices'?<Devices can={()=>false} headingRef={null}/>:name==='vertical'?<Demo orientation="vertical"/>:name==='unique'?<><Demo/><Demo orientation="vertical"/></>:<Demo/>;mounted=createRoot(document.getElementById('root'));mounted.render(<ToastProvider>{content}</ToastProvider>);};
`;
esbuild.build({stdin:{contents:entry,resolveDir:root,loader:'tsx'},bundle:true,format:'iife',jsx:'automatic',outfile:path.join(out,'fixture.js'),plugins:[{name:'safe-mocks',setup(build){
build.onResolve({filter:/\/lib\/api\/client$|\/data\/operational$/},()=>({path:'fixture',namespace:'fixture'}));
build.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:fixture,loader:'js'}));
build.onResolve({filter:/\.css$|^\.\/PasskeySecurity$|^\.\/AgentInventory$/},()=>({path:'empty',namespace:'empty'}));
build.onLoad({filter:/.*/,namespace:'empty'},()=>({contents:'export default ()=>null',loader:'js'}));
if(before)build.onLoad({filter:/\.tsx$/},args=>{const relative=path.relative(root,args.path),backup=path.join(before,relative);if(fs.existsSync(backup))return {contents:fs.readFileSync(backup,'utf8'),loader:'tsx',resolveDir:path.dirname(args.path)}});
}}]}).catch(e=>{console.error(e.message);process.exit(1)});
"""

LABELS = {
    "departments": "Department details",
    "employees": "Monitoring profile sections",
    "account": "My Account sections",
    "drawer": "Device detail sections",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", type=Path, help="External originals directory")
    args = parser.parse_args()
    output = args.output.resolve()
    if output == ROOT or ROOT in output.parents:
        parser.error("Output must be external")
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(output), str(args.before or "")],
        cwd=ROOT,
        capture_output=True,
        check=True,
        timeout=40,
    )
    css = "\n".join(
        (
            (args.before / "apps/web/src" / f)
            if args.before and (args.before / "apps/web/src" / f).exists()
            else ROOT / "apps/web/src" / f
        ).read_text(encoding="utf-8-sig")
        for f in [
            "styles.css",
            "dark.css",
            "components/operations.css",
            "product.css",
            "enterprise.css",
            "components/departments.css",
        ]
    )
    checks, observations, errors, network = [], [], [], []

    def check(name, value):
        checks.append({"case": name, "passed": bool(value)})
        if not value:
            raise AssertionError(name)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 1000},
            device_scale_factor=1,
            service_workers="block",
        )
        context.route(
            "**/*", lambda route: (network.append(route.request.url), route.abort())
        )
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "console",
            lambda message: (
                errors.append(message.text) if message.type == "error" else None
            ),
        )
        page.set_content(
            '<html lang="en"><style>'
            + css
            + '</style><main class="page product-page" id="root"></main></html>'
        )
        page.add_script_tag(content=(output / "fixture.js").read_text(encoding="utf-8"))

        def render(name):
            page.evaluate("name=>window.renderCase(name)", name)

        def relationships(label):
            group = page.get_by_role("tablist", name=label, exact=True)
            expect(group.get_by_role("tab", selected=True)).to_have_count(1)
            check(
                label + " has one roving stop",
                group.locator('[role="tab"][tabindex="0"]').count() == 1,
            )
            selected = group.get_by_role("tab", selected=True)
            panel = page.locator(
                '[id="' + selected.get_attribute("aria-controls") + '"]'
            )
            expect(panel).to_have_attribute("role", "tabpanel")
            check(
                label + " panel names selected tab",
                panel.get_attribute("aria-labelledby") == selected.get_attribute("id"),
            )
            for tab in group.get_by_role("tab").all():
                check(
                    label + " tab controls mounted panel",
                    tab.get_attribute("aria-controls") == panel.get_attribute("id"),
                )
            return group, panel

        try:
            for name, label in LABELS.items():
                render(name)
                group = page.get_by_role("tablist", name=label, exact=True)
                expect(group).to_be_visible()
                tabs = group.get_by_role("tab")
                first = tabs.first
                first.focus()
                page.keyboard.press("ArrowRight")
                if args.before:
                    observations.append(
                        {
                            "interface": name,
                            "tab_ids": tabs.evaluate_all("es=>es.map(e=>e.id)"),
                            "normal_tab_stops": tabs.evaluate_all(
                                "es=>es.filter(e=>e.tabIndex===0).length"
                            ),
                            "arrow_moved": tabs.nth(1).evaluate(
                                "e=>document.activeElement===e"
                            ),
                        }
                    )
                    tabs.nth(1).click()
                    expect(group.get_by_role("tab").nth(1)).to_have_attribute(
                        "aria-selected", "true"
                    )
                    observations[-1]["mouse_activation_kept_focus"] = (
                        group.get_by_role("tab")
                        .nth(1)
                        .evaluate("e=>document.activeElement===e")
                    )
                    continue
                check(
                    name + " Right moves focus",
                    tabs.nth(1).evaluate("e=>document.activeElement===e"),
                )
                if name != "drawer":
                    expect(first).to_have_attribute("aria-selected", "true")
                    page.keyboard.press("Enter")
                expect(group.get_by_role("tab").nth(1)).to_have_attribute(
                    "aria-selected", "true"
                )
                check(
                    name + " activation/remount preserves focus",
                    group.get_by_role("tab")
                    .nth(1)
                    .evaluate("e=>document.activeElement===e"),
                )
                group, _panel = relationships(label)
                page.keyboard.press("End")
                expect(group.get_by_role("tab").last).to_be_focused()
                if name != "drawer":
                    page.keyboard.press("Space")
                expect(group.get_by_role("tab").last).to_have_attribute(
                    "aria-selected", "true"
                )
                page.keyboard.press("Tab")
                expect(page.get_by_role("tabpanel")).to_be_focused()
                page.keyboard.press("Shift+Tab")
                expect(group.get_by_role("tab").last).to_be_focused()
                page.keyboard.press("Home")
                expect(group.get_by_role("tab").first).to_be_focused()
                if name != "drawer":
                    page.keyboard.press("Enter")
                expect(group.get_by_role("tab").first).to_have_attribute(
                    "aria-selected", "true"
                )
                page.keyboard.press("ArrowLeft")
                expect(group.get_by_role("tab").last).to_be_focused()
                group.get_by_role("tab").nth(1).click()
                expect(group.get_by_role("tab").nth(1)).to_have_attribute(
                    "aria-selected", "true"
                )
                relationships(label)
                if name == "account":
                    page.get_by_label("Current Password", exact=True).fill(
                        "Synthetic draft only"
                    )
                    group.get_by_role("tab").first.click()
                    group.get_by_role("tab").nth(1).click()
                    expect(
                        page.get_by_label("Current Password", exact=True)
                    ).to_have_value("")
                    check(
                        "account keeps existing private draft reset on section remount",
                        True,
                    )
                check(
                    name
                    + " mouse, wrap, Home/End, Tab/Shift+Tab and native activation",
                    True,
                )
                for theme, width in [
                    ("light", 390),
                    ("dark", 390),
                    ("light", 1440),
                    ("dark", 1440),
                ]:
                    page.set_viewport_size({"width": width, "height": 1000})
                    page.evaluate("v=>document.documentElement.dataset.theme=v", theme)
                    page.wait_for_timeout(200)
                    expect(group).to_be_visible()
                    if width == 390:
                        group.get_by_role("tab", selected=True).focus()
                        page.keyboard.press("End")
                        expect(group.get_by_role("tab").last).to_be_focused()
                        page.wait_for_timeout(300)
                        check(
                            f"{name} {theme} narrow focused tab scrolls into view",
                            group.get_by_role("tab").last.evaluate(
                                "e=>{let r=e.getBoundingClientRect(),g=e.parentElement.getBoundingClientRect();return document.activeElement===e && r.left>=g.left-1 && r.right<=g.right+1}"
                            ),
                        )
                    check(
                        f"{name} {theme} {width} association",
                        page.get_by_role("tabpanel").get_attribute("aria-labelledby")
                        == group.get_by_role("tab", selected=True).get_attribute("id"),
                    )
                    page.screenshot(
                        path=str(output / f"{name}-{theme}-{width}.png"), full_page=True
                    )
                page.set_viewport_size({"width": 1440, "height": 1000})
            if not args.before:
                render("devices")
                filters = page.get_by_role(
                    "group", name="Device inventory views", exact=True
                )
                expect(filters).to_be_visible()
                check(
                    "Device inventory filters are ordinary buttons",
                    filters.get_by_role("tab").count() == 0
                    and filters.locator('button[tabindex="-1"]').count() == 0,
                )
                filters.get_by_role("button", name="Unassigned", exact=False).click()
                expect(
                    filters.get_by_role("button", name="Unassigned", exact=False)
                ).to_have_attribute("aria-pressed", "true")
                page.wait_for_timeout(300)
                check(
                    "Device filter preserves API view argument",
                    page.evaluate("window.requests.some(q=>q.view==='Unassigned')"),
                )
                for theme in ["light", "dark"]:
                    page.evaluate("v=>document.documentElement.dataset.theme=v", theme)
                    page.wait_for_timeout(250)
                    selected = filters.locator("button[aria-pressed=true]")
                    check(
                        theme + " Device filter retains on-action token",
                        selected.evaluate(
                            "e=>{let s=getComputedStyle(e),r=getComputedStyle(document.documentElement);let p=document.createElement('span');p.style.color=r.getPropertyValue('--brand-on-action');document.body.append(p);let expected=getComputedStyle(p).color;p.remove();return s.color===expected && s.backgroundImage.includes('gradient')}"
                        ),
                    )
                for name, forward, backward in [
                    ("demo", "ArrowRight", "ArrowLeft"),
                    ("vertical", "ArrowDown", "ArrowUp"),
                ]:
                    render(name)
                    group = page.get_by_role("tablist")
                    group.get_by_role("tab", name="one", exact=True).focus()
                    page.keyboard.press(forward)
                    expect(
                        group.get_by_role("tab", name="two", exact=True)
                    ).to_be_focused()
                    check(name + " skips hidden and disabled", True)
                    page.keyboard.press("Enter")
                    page.evaluate("window.updateDemo('rerender')")
                    expect(
                        group.get_by_role("tab", name="two", exact=True)
                    ).to_be_focused()
                    page.evaluate("window.updateDemo('remove')")
                    expect(
                        group.get_by_role("tab", name="one", exact=True)
                    ).to_be_focused()
                    expect(
                        group.get_by_role("tab", name="one", exact=True)
                    ).to_have_attribute("aria-selected", "true")
                    group.locator("button:disabled").evaluate("e=>e.click()")
                    expect(
                        group.get_by_role("tab", name="one", exact=True)
                    ).to_have_attribute("aria-selected", "true")
                    page.keyboard.press(backward)
                    expect(
                        group.get_by_role("tab", name="three", exact=True)
                    ).to_be_focused()
                    check(name + " rerender/removal fallback/disabled/wrap", True)
                render("unique")
                expect(page.get_by_role("tablist")).to_have_count(2)
                check(
                    "multiple instances have unique IDs",
                    page.locator("[role=tab],[role=tabpanel]").evaluate_all(
                        "es=>new Set(es.map(e=>e.id)).size===es.length"
                    ),
                )
                check("no network attempted", not network)
                check("no browser console/page errors", not errors)
        finally:
            result = {
                "baseline": bool(args.before),
                "checks": checks,
                "observations": observations,
                "errors": errors,
                "network_attempts": len(network),
                "browser": browser.version,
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
                        "observations": observations,
                        "errors": errors,
                    }
                )
            )


if __name__ == "__main__":
    main()

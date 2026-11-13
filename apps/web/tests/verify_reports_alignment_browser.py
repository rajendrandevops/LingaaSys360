"""Actual Reports/Analytics presentation with synthetic read fixtures; no services."""

import argparse
import json
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_responsive_workspace_browser import CSS_FILES, ROOT

BUILD = r"""
const fs=require('fs'),path=require('path');const root=process.argv[1],out=process.argv[2],before=process.argv[3];
const fixture=`
window.requests=[];window.exports=[];const long=window.content==='long';
const read=value=>window.mode==='loading'?new Promise(()=>{}):window.mode==='error'?Promise.reject(new Error('Synthetic reporting unavailable')):Promise.resolve(value);
const range={date_from:'2026-11-01',date_to:'2026-11-10'};
const base={items:[],total:0,page:1,page_size:20,as_of:'2026-11-10T12:00:00Z',time_zone:'UTC',collection_status:'not_implemented',data_status:'available',applied_range:range,limitations:['Synthetic observations only. Missing records do not establish inactivity.']};
const identity=long?'synthetic-label'.repeat(25):'Synthetic browser';
const aggregate={kind:'application',identity,observed_seconds:3600};
const result={...base,items:window.mode==='empty'?[]:[aggregate,{kind:'domain',identity:'example.test',observed_seconds:1800}],total:window.mode==='empty'?0:2,matched_observations:3,observed_seconds:5400,overlap_seconds:60,classification_seconds:{productive:3600,neutral:1800,unproductive:0}};
export const addAuthExpiredListener=()=>()=>{};
export const actor={id:'synthetic-reader',username:'fixture',display_name:'Synthetic Reader',roles:[],permissions:['reports:view',...(window.mode==='readonly'?[]:['reports:export']),'productivity:view','apps_urls:view','apps_urls:export','departments:view'],is_super_admin:false};
export class ApiError extends Error {} export const apiErrorMessage=e=>e.message;
export const api={departments:async()=>[{id:'11111111-1111-4111-8111-111111111111',name:long?'Department'.repeat(20):'Synthetic Department'}],governanceDirectory:async(section,q)=>{window.requests.push({section,...q});const columns=q.kind==='assignments'?['id','employee_name','department_name','device_uid','started_at','ended_at']:q.kind==='alerts'?['id','rule_name','event_summary','severity','status','occurred_at']:['id','hostname','device_uid','department_name','connection_status','last_seen_at','operating_system'];const item=Object.fromEntries(columns.map(k=>[k,k.endsWith('_at')?'2026-11-10T12:00:00Z':k==='id'?'synthetic-1':long?('Synthetic'+k).repeat(15):'Synthetic '+k]));return read({items:window.mode==='empty'?[]:[item],total:window.mode==='empty'?0:1,page:Number(q.page),page_size:20,columns,export_formats:window.mode==='unavailable'?['csv']:['csv','pdf'],scope_notice:'Synthetic authorized scope only.',date_basis:'UTC event dates.'})},exportReport:async q=>{window.exports.push({format:'csv',...q});throw new Error('Synthetic export unavailable')},exportPdfReport:async q=>{window.exports.push({format:'pdf',...q});throw new Error('Synthetic export unavailable')}};
export const moduleForPage=p=>p==='apps-urls'?'usage':p;
export class MonitoringClient {dispose(){} capabilities(){return read({modules:{productivity:{read_status:window.mode==='unavailable'?'disabled':'available'},usage:{read_status:window.mode==='unavailable'?'disabled':'available'}}})} analytics(module,q){window.requests.push({module,...q});return read(result)} directory(module,q){window.requests.push({module,...q});return read({...base,items:window.mode==='empty'?[]:[{id:'synthetic-observation',kind:'application',identity,employee_id:'11111111-1111-4111-8111-111111111111',department_id:'11111111-1111-4111-8111-111111111111',device_id:'11111111-1111-4111-8111-111111111111',occurred_at:'2026-11-10T12:00:00Z',ended_at:'2026-11-10T13:00:00Z',duration_seconds:3600,classification:'neutral',source:'manual',payload:{}}],total:window.mode==='empty'?0:1})} export(module,q){window.exports.push({module,...q});return Promise.reject(new Error('Synthetic export unavailable'))} }
`;
require(path.join(root,'node_modules/esbuild')).build({stdin:{contents:`
import React from 'react';import{createRoot}from'react-dom/client';
import GovernancePage from ${JSON.stringify(path.join(root,'apps/web/src/components/GovernancePage.tsx'))};
import Productivity from ${JSON.stringify(path.join(root,'apps/web/src/components/Productivity.tsx'))};
import MonitoringPage from ${JSON.stringify(path.join(root,'apps/web/src/components/MonitoringPage.tsx'))};
import {ToastProvider} from ${JSON.stringify(path.join(root,'apps/web/src/components/Toast.tsx'))};import {actor}from 'layout-fixture';
const component=window.fixtureScreen==='reports'?<GovernancePage section="reports" currentUser={actor} headingRef={null}/>:window.fixtureScreen==='analytics'?<Productivity currentUser={actor} isSuperAdmin={false} can={k=>actor.permissions.includes(k)} headingRef={null}/>:<MonitoringPage page="apps-urls" currentUser={actor} headingRef={null}/>;
createRoot(document.getElementById('root')).render(<ToastProvider>{component}</ToastProvider>);
`,resolveDir:root,loader:'tsx'},bundle:true,format:'iife',jsx:'automatic',outfile:path.join(out,'fixture.js'),plugins:[{name:'read-fixtures',setup(b){b.onResolve({filter:/layout-fixture|\/api\/(client|monitoring)$/},()=>({path:'fixture',namespace:'fixture'}));b.onLoad({filter:/.*/,namespace:'fixture'},()=>({contents:fixture,loader:'js'}));b.onResolve({filter:/\.css$/},()=>({path:'empty',namespace:'empty'}));b.onLoad({filter:/.*/,namespace:'empty'},()=>({contents:'',loader:'js'}));if(before)b.onLoad({filter:/\.tsx$/},args=>{const backup=path.join(before,path.relative(root,args.path));if(fs.existsSync(backup))return {contents:fs.readFileSync(backup,'utf8'),resolveDir:path.dirname(args.path),loader:'tsx'}})}}]}).catch(e=>{console.error(e.message);process.exit(1)});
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
        ["node", "-e", BUILD, str(ROOT), str(out), str(args.before or "")],
        cwd=ROOT,
        capture_output=True,
        check=True,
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
                viewport={"width": width, "height": 900},
                device_scale_factor=1,
                service_workers="block",
            )
            html = (
                '<!doctype html><html lang="en" data-theme="'
                + theme
                + '"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
                + "\n".join(css)
                + '</style><main id="root" class="page product-page"></main></html>'
            )

            def route(r):
                if r.request.resource_type == "document" and r.request.url.startswith(
                    "https://reports-ui.test/"
                ):
                    r.fulfill(status=200, content_type="text/html", body=html)
                else:
                    network.append(r.request.url)
                    r.abort()

            context.route("**/*", route)
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("https://reports-ui.test/")
            page.evaluate(
                "([s,c,m])=>{window.fixtureScreen=s;window.content=c;window.mode=m}",
                [screen, content, mode],
            )
            page.add_script_tag(content=(out / "fixture.js").read_text(encoding="utf8"))
            expect(page.get_by_role("heading", level=1)).to_be_visible()
            if mode not in {"loading", "error", "unavailable"}:
                expect(
                    page.locator("table")
                    if mode != "empty"
                    else page.get_by_text(
                        "No reports records match these filters.", exact=True
                    )
                    if screen == "reports"
                    else page.get_by_role("heading", level=2)
                ).to_be_visible()
            page.wait_for_timeout(350)
            page.evaluate(
                "async()=>{await document.fonts.ready;await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame)}"
            )
            return context, page

        try:
            cases = [
                (s, t, w, c, "normal")
                for s in ["reports", "analytics", "usage"]
                for t in ["light", "dark"]
                for w in [320, 390, 768, 1440]
                for c in ["short", "long"]
            ]
            cases += [
                (s, t, 390, "short", m)
                for s in ["reports", "analytics"]
                for t in ["light", "dark"]
                for m in ["empty", "loading", "error", "unavailable"]
            ]
            for screen, theme, width, content, mode in (
                [] if args.interactions_only else cases
            ):
                name = f"{screen}-{theme}-{width}-{content}-{mode}"
                context, page = open_case(screen, theme, width, content, mode)
                row = page.evaluate(
                    """()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,tableWidth:document.querySelector('table')?.getBoundingClientRect().width,rowHeight:document.querySelector('tbody tr')?.getBoundingClientRect().height,metricHeights:[...document.querySelectorAll('.ops-metrics>div')].map(e=>e.getBoundingClientRect().height),meterValues:[...document.querySelectorAll('meter')].map(e=>[e.value,e.max]),dpr:devicePixelRatio,scale:visualViewport.scale})"""
                )
                if not args.before:
                    check(name + " document fits", row["scroll"] <= width)
                check(
                    name + " no export on render", page.evaluate("exports.length") == 0
                )
                page.screenshot(path=str(out / (name + ".png")), full_page=True)
                records.append({"case": name, **row})
                context.close()
            if not args.before:
                for theme in ["light", "dark"]:
                    for width in [320, 390, 768, 1440]:
                        context, page = open_case("reports", theme, width, "long")
                        region = page.get_by_role(
                            "region",
                            name="Report results, scroll horizontally for more columns",
                        )
                        region.focus()
                        page.keyboard.press("ArrowRight")
                        page.wait_for_timeout(100)
                        check(
                            f"{theme}-{width} report scrolling",
                            region.evaluate(
                                "e=>e.scrollWidth<=e.clientWidth||e.scrollLeft>0"
                            ),
                        )
                        check(
                            f"{theme}-{width} report focus",
                            region.evaluate(
                                "e=>getComputedStyle(e).outlineStyle!=='none'"
                            ),
                        )
                        page.get_by_label("Report dataset").select_option("assignments")
                        page.get_by_label("Search Reports", exact=True).fill(
                            "Synthetic search"
                        )
                        page.get_by_label("From (UTC)", exact=True).fill("2026-11-01")
                        page.get_by_label("Through (UTC)", exact=True).fill(
                            "2026-11-10"
                        )
                        page.wait_for_timeout(550)
                        check(
                            f"{theme}-{width} report filters",
                            page.evaluate(
                                "requests.at(-1).kind==='assignments'&&requests.at(-1).q==='Synthetic search'&&requests.at(-1).date_from==='2026-11-01'&&requests.at(-1).date_to==='2026-11-10'"
                            ),
                        )
                        page.get_by_role(
                            "button", name="Export filtered CSV", exact=True
                        ).click()
                        expect(
                            page.get_by_role("alert").filter(
                                has_text="Synthetic export unavailable"
                            )
                        ).to_be_visible()
                        check(
                            f"{theme}-{width} export exact filters",
                            page.evaluate(
                                "exports.length===1&&exports[0].format==='csv'&&exports[0].kind==='assignments'&&exports[0].q==='Synthetic search'&&exports[0].date_to==='2026-11-10'"
                            ),
                        )
                        context.close()
                        context, page = open_case("analytics", theme, width, "long")
                        views = page.get_by_role(
                            "navigation", name="Productivity views"
                        ).get_by_role("button")
                        check(
                            f"{theme}-{width} productivity view labels fit",
                            views.evaluate_all(
                                "es=>es.length===2&&es.every(e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.height>=42})"
                            ),
                        )
                        region = page.get_by_role(
                            "region",
                            name="Observation aggregates, scroll horizontally for more columns",
                        )
                        region.focus()
                        page.keyboard.press("ArrowRight")
                        page.wait_for_timeout(100)
                        check(
                            f"{theme}-{width} analytics scrolling",
                            region.evaluate(
                                "e=>e.scrollWidth<=e.clientWidth||e.scrollLeft>0"
                            ),
                        )
                        check(
                            f"{theme}-{width} unchanged meters",
                            page.locator("meter").evaluate_all(
                                "es=>JSON.stringify(es.map(e=>[e.value,e.max]))===JSON.stringify([[3600,5400],[1800,5400],[0,5400]])"
                            ),
                        )
                        page.get_by_role(
                            "combobox", name="Sort current page"
                        ).select_option("name")
                        expect(page.locator("tbody tr").first).to_contain_text(
                            "example.test"
                        )
                        check(
                            f"{theme}-{width} no analytics export",
                            page.evaluate("exports.length") == 0,
                        )
                        context.close()
                context, page = open_case("reports", "light", 390)
                page.get_by_role("button", name="Export PDF", exact=True).click()
                expect(
                    page.get_by_role("alert").filter(
                        has_text="Synthetic export unavailable"
                    )
                ).to_be_visible()
                check(
                    "PDF request retains format and dataset",
                    page.evaluate(
                        "exports.length===1&&exports[0].format==='pdf'&&exports[0].kind==='inventory'"
                    ),
                )
                context.close()
                context, page = open_case("reports", "dark", 390, mode="unavailable")
                expect(
                    page.get_by_role(
                        "button", name="Export PDF (unavailable)", exact=True
                    )
                ).to_be_disabled()
                check(
                    "unavailable PDF no fabricated result",
                    page.evaluate("exports.length") == 0,
                )
                context.close()
                context, page = open_case("analytics", "light", 390)
                page.get_by_label("From (UTC)", exact=True).fill("2026-11-01")
                page.get_by_label("To (UTC)", exact=True).fill("2026-11-10")
                page.get_by_label("Department", exact=True).select_option(
                    "11111111-1111-4111-8111-111111111111"
                )
                page.get_by_label("Employee UUID", exact=True).fill(
                    "11111111-1111-4111-8111-111111111111"
                )
                page.get_by_role("button", name="Apply filters", exact=True).click()
                page.wait_for_timeout(400)
                check(
                    "analytics applied scope and UTC dates unchanged",
                    page.evaluate(
                        "requests.at(-1).module==='productivity'&&requests.at(-1).department_id==='11111111-1111-4111-8111-111111111111'&&requests.at(-1).employee_id==='11111111-1111-4111-8111-111111111111'&&requests.at(-1).date_from==='2026-11-01'&&requests.at(-1).date_to==='2026-11-10'"
                    ),
                )
                context.close()
                context, page = open_case("reports", "dark", 390, mode="readonly")
                check(
                    "read-only no export controls",
                    page.get_by_role(
                        "button", name="Export filtered CSV", exact=True
                    ).count()
                    == 0,
                )
                context.close()
                for theme in ["light", "dark"]:
                    for width in [320, 390, 768, 1440]:
                        context, page = open_case("usage", theme, width)
                        page.get_by_role(
                            "button", name="Observation records", exact=True
                        ).click()
                        expect(
                            page.get_by_role("button", name="Export CSV", exact=True)
                        ).to_be_enabled()
                        opener = page.get_by_role(
                            "button", name="Export CSV", exact=True
                        )
                        opener.click()
                        dialog = page.get_by_role("dialog")
                        expect(dialog).to_be_visible()
                        check(
                            f"{theme}-{width} dialog focus inside",
                            dialog.evaluate("e=>e.contains(document.activeElement)"),
                        )
                        check(
                            f"{theme}-{width} dialog fits",
                            dialog.evaluate(
                                "e=>e.getBoundingClientRect().width<=innerWidth&&e.scrollWidth<=e.clientWidth"
                            ),
                        )
                        page.screenshot(
                            path=str(out / f"export-confirm-{theme}-{width}.png"),
                            full_page=True,
                        )
                        page.keyboard.press("Escape")
                        expect(dialog).to_have_count(0)
                        expect(opener).to_be_focused()
                        check(
                            f"{theme}-{width} confirmation cancel no export",
                            page.evaluate("exports.length") == 0,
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
                encoding="utf8",
            )
            browser.close()
    print(json.dumps({"passed": len(checks), "cases": len(records)}))


if __name__ == "__main__":
    main()

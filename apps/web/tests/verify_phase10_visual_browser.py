"""Phase 10 native production screenshots; synthetic fixtures, no forwarded requests."""

import argparse
import json
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_search_navigation_browser import EXTRA_FETCH, FETCH, READS
from verify_ui_refinement_browser import EXTRA

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://phase10.test"
ROUTES = [
    "dashboard",
    "departments",
    "departments?department=dep-0&section=employees",
    "employees",
    "employees/employee-0/overview?department=dep-0",
    "devices",
    "devices?status=unassigned",
    "agent-management",
    "activity",
    "live-view",
    "screenshots",
    "usb-events",
    "apps-urls",
    "attendance",
    "productivity",
    "reports",
    "alerts",
    "policies",
    "audit-logs",
    "user-management",
    "roles-permissions",
    "settings?section=organization",
    "settings?section=security",
    "settings?section=notifications",
    "settings?section=retention",
    "account",
]

DIRECTORY_FIXTURE = r"""
for(let i=155;i<160;i++) {
 Object.assign(dev[i],{employee_id:null,employee_code:null,employee_name:null,department_id:null,department_name:null,enrollment_status:'unassigned'});
 emp[i].device_ids=[];emp[i].device_hostnames=[];
}
for(const d of dep)d.device_count=dev.filter(v=>v.department_id===d.id).length;
const scopeFetch=window.fetch;
window.fetch=async(input,init={})=>{
 const u=new URL(input,location.href),path=u.pathname.replace('/api/v1','');
 const reply=data=>new Response(JSON.stringify({data}),{headers:{'Content-Type':'application/json'}});
 if(path==='/monitoring/capabilities')return reply({modules:Object.fromEntries(['attendance','activity','usage','productivity','screenshots','usb'].map(key=>[key,{read_status:'disabled',collection_status:'not_implemented',retention_status:'read_expiry_enforced_purge_manual',reason:'feature_disabled',requires_access_authorization:true,data_status:null}])),live_view:{control_status:'disabled',endpoint_consent:'not_implemented',streaming:'not_implemented',can_request:false},schema_revision_required:'4b7e91a0c2d3'});
 if(path==='/devices/directory') {
  const q=(u.searchParams.get('q')||'').toLowerCase();
  const scope=dev.filter(d=>(!u.searchParams.get('department_id')||d.department_id===u.searchParams.get('department_id'))&&(!u.searchParams.get('employee_id')||d.employee_id===u.searchParams.get('employee_id'))&&[d.hostname,d.ip_address,d.id,d.device_uid,d.employee_name,d.employee_code].join(' ').toLowerCase().includes(q));
  const matches=(d,view)=>view==='Assigned'?!!d.employee_id:view==='Unassigned'?!d.employee_id:view==='Online'?d.connection_status==='online':view==='Offline'?d.connection_status!=='online':view==='Stale'?d.connection_status==='stale':view==='Never Connected'?!d.last_seen_at:view==='Needs Attention'?d.agent_health==='error'||d.agent_health==='degraded':true;
  const counts=Object.fromEntries(['All Devices','Assigned','Unassigned','Online','Offline','Stale','Never Connected','Needs Attention'].map(v=>[v,scope.filter(d=>matches(d,v)).length]));
  const selected=scope.filter(d=>matches(d,u.searchParams.get('view')||'All Devices')),page=Number(u.searchParams.get('page')||1),size=20;
  return reply({items:selected.slice((page-1)*size,page*size),total:selected.length,page,page_size:size,counts,as_of:'2026-11-21T00:00:00Z'});
 }
 if(path==='/monitoring/summary') {
  const response=await scopeFetch(input,init),body=await response.json();
  return reply({...body.data,assigned_devices:155,unassigned_devices:5});
 }
 return scopeFetch(input,init);
};
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--widths", default="320,390,768,1024,1280,1440,1920")
    args = parser.parse_args()
    assets, out = args.assets.resolve(), args.output.resolve()
    assert ROOT not in assets.parents and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=False)
    checks, captures, errors = [], [], []

    def check(name, passed):
        checks.append({"check": name, "passed": bool(passed)})

    def serve(route):
        url = route.request.url
        assert url.startswith(ORIGIN + "/"), url
        file = (
            assets / (unquote(urlparse(url).path).lstrip("/") or "index.html")
        ).resolve()
        assert assets in file.parents and file.is_file(), str(file)
        route.fulfill(path=str(file))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        for theme in ("light", "dark"):
            for width in map(int, args.widths.split(",")):
                for destination in ROUTES:
                    tag = f"{destination.replace('/', '_').replace('?', '_').replace('&', '_')}-{theme}-{width}"
                    c = browser.new_context(
                        viewport={"width": width, "height": 1000},
                        service_workers="block",
                    )
                    c.add_init_script(
                        FETCH
                        + EXTRA_FETCH
                        + READS
                        + EXTRA
                        + DIRECTORY_FIXTURE
                        + f"localStorage.setItem('lingaasys-theme','{theme}');"
                    )
                    c.route("**/*", serve)
                    page = c.new_page()
                    page.on(
                        "pageerror",
                        lambda e, case=tag: errors.append(
                            {"case": case, "error": str(e)}
                        ),
                    )
                    page.goto(ORIGIN + "/?session=1#/" + destination)
                    expect(page.locator("#main-content h1")).to_be_visible()
                    page.wait_for_timeout(250)
                    page.screenshot(
                        path=str(out / (tag + "-initial.png")), animations="disabled"
                    )
                    captures.append(
                        {
                            "case": tag,
                            "file": tag + "-initial.png",
                            "state": "initial",
                            "route": destination,
                            "theme": theme,
                            "width": width,
                        }
                    )
                    check(
                        tag + " document fits",
                        page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth+1"
                        ),
                    )
                    check(
                        tag + " one heading",
                        page.locator("#main-content h1").count() == 1,
                    )
                    check(
                        tag + " no nested actions",
                        page.locator("a a,a button,button a,button button").count()
                        == 0,
                    )
                    check(
                        tag + " no business mutations",
                        page.evaluate("visualWrites.length===0"),
                    )
                    if destination.startswith("devices"):
                        check(
                            tag + " one status group",
                            page.get_by_role(
                                "group", name="Device inventory views", exact=True
                            ).count()
                            == 1
                            and page.locator(".ops-metrics--devices").count() == 0,
                        )
                        check(
                            tag + " inventory fits",
                            page.locator(".devices-table").evaluate(
                                "e=>e.scrollWidth<=e.clientWidth+1"
                            ),
                        )
                        check(
                            tag + " every fact visible",
                            all(
                                cell.is_visible()
                                for cell in page.locator(".devices-table tbody tr")
                                .first.locator("td")
                                .all()
                            ),
                        )
                    if destination in ("departments", "employees"):
                        if width <= 1199:
                            check(
                                tag + " narrow directory uses readable cards",
                                page.locator(
                                    "[data-directory-scroll] tbody tr"
                                ).first.evaluate(
                                    "e=>getComputedStyle(e).display==='grid'"
                                ),
                            )
                        check(
                            tag + " directory fits",
                            page.locator("[data-directory-scroll]").evaluate(
                                "e=>e.scrollWidth<=e.clientWidth+1"
                            ),
                        )
                    if page.evaluate(
                        "document.documentElement.scrollHeight>innerHeight+80"
                    ):
                        page.evaluate(
                            "window.scrollTo(0,document.documentElement.scrollHeight)"
                        )
                        page.screenshot(
                            path=str(out / (tag + "-scrolled.png")),
                            animations="disabled",
                        )
                        captures.append(
                            {
                                "case": tag,
                                "file": tag + "-scrolled.png",
                                "state": "scrolled",
                                "route": destination,
                                "theme": theme,
                                "width": width,
                            }
                        )
                    if destination in ("devices", "reports") and width in (390, 1280):
                        page.screenshot(
                            path=str(out / (tag + "-full.png")),
                            full_page=True,
                            animations="disabled",
                        )
                    c.close()
                    (out / "progress.json").write_text(
                        json.dumps(
                            {"checks": checks, "captures": captures, "errors": errors},
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
        browser.close()
    check("no page exceptions", not errors)
    (out / "results.json").write_text(
        json.dumps(
            {
                "checks": checks,
                "captures": captures,
                "errors": errors,
                "synthetic_only": True,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    failed = sum(not c["passed"] for c in checks)
    print(
        f"{len(checks) - failed}/{len(checks)} checks; {len(captures)} captures; {len(errors)} page errors"
    )
    if not args.baseline:
        assert not failed


if __name__ == "__main__":
    main()

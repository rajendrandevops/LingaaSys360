"""Built React capability/empty-state regressions, synthetic intercepted APIs."""

import argparse
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_search_navigation_browser import EXTRA_FETCH, FETCH, READS

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://modules.test"
FIXTURE = r"""
(() => {
const previous=window.fetch;window.phase9={reads:[],writes:[]};
window.fetch=async(input,init={})=>{
 const path=new URL(input,location.href).pathname.replace('/api/v1','');
 phase9.reads.push(path);
 if(init.method&&init.method!=='GET'&&path!=='/auth/activity')phase9.writes.push(path);
 const reply=data=>new Response(JSON.stringify({data}),{headers:{'Content-Type':'application/json'}});
 if(path==='/auth/me'&&new URLSearchParams(location.search).has('phase9-nonroot'))return reply({id:'synthetic-nonroot',username:'fixture.reader',display_name:'Synthetic Reader',roles:['Reader'],permissions:['dashboard:view','devices:view','usb_events:view'],is_super_admin:false,two_factor_method:'totp',two_factor_required:true});
 if(path==='/departments/dep-0')return reply({...dep[0],employee_count:0,device_count:0});
 if(path==='/employees/directory'&&new URL(input,location.href).searchParams.has('department_id'))return reply({items:[],total:0,page:1,page_size:20,counts:{total:0,active:0,inactive:0,assigned_devices:0}});
 if(path==='/monitoring/capabilities')return reply({modules:Object.fromEntries(['activity','screenshots','usage','usb','attendance','productivity'].map(k=>[k,{read_status:'disabled',collection_status:'not_implemented',retention_status:'not_enforced',reason:'no_agent_collection',requires_access_authorization:true,data_status:null}])),live_view:{control_status:'disabled',endpoint_consent:'not_implemented',streaming:'not_implemented',can_request:false},schema_revision_required:'synthetic'});
 return previous(input,init);
};})();
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    assets, out = args.assets.resolve(), args.output.resolve()
    assert ROOT not in assets.parents and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=False)
    checks, errors = [], []
    policy = re.search(
        r'add_header Content-Security-Policy "([^"]+)" always;',
        (ROOT / "deploy/docker/proxy/nginx.conf.template").read_text(encoding="utf-8"),
    ).group(1)

    def check(name, condition):
        checks.append({"check": name, "passed": bool(condition)})
        (out / "progress.json").write_text(
            json.dumps(checks, indent=2), encoding="utf-8"
        )
        if not args.baseline:
            assert condition, name

    def route(request):
        url = request.request.url
        assert url.startswith(ORIGIN + "/"), url
        file = (
            assets / (unquote(urlparse(url).path).lstrip("/") or "index.html")
        ).resolve()
        assert assets in file.parents and file.is_file()
        request.fulfill(path=str(file), headers={"Content-Security-Policy": policy})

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
                page.goto(
                    ORIGIN
                    + "/?session=1#/departments?department=dep-0&section=employees"
                )
                expect(
                    page.get_by_text(
                        "No employees are assigned to this department.", exact=True
                    )
                ).to_be_visible()
                link = page.locator(".org-dept__filter-empty a")
                destination = link.get_attribute("href")
                check(
                    tag + " empty department links to employees",
                    destination == "#/employees?department=dep-0",
                )
                if destination == "#/employees?department=dep-0":
                    link.focus()
                    link.press("Enter")
                    expect(page.locator("#main-content h1")).to_have_text("Employees")
                    expect(
                        page.get_by_role("combobox", name="Department", exact=True)
                    ).to_have_value("dep-0")
                    check(tag + " department UUID preserved", True)
                for module in [
                    "live-view",
                    "activity",
                    "screenshots",
                    "apps-urls",
                    "usb-events",
                    "attendance",
                    "productivity",
                ]:
                    page.goto(ORIGIN + "/?session=1#/" + module)
                    expect(
                        page.get_by_role(
                            "heading", name="Monitoring foundation disabled", exact=True
                        )
                    ).to_be_visible()
                    check(
                        tag + " " + module + " not an empty collected dataset",
                        page.get_by_text(
                            "This is not an empty collected dataset.", exact=False
                        ).count()
                        == 1,
                    )
                    check(
                        tag + " " + module + " fits",
                        page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth"
                        ),
                    )
                check(
                    tag + " no data collection request",
                    page.evaluate(
                        "!phase9.reads.some(p=>p!=='/monitoring/capabilities'&&/^\\/(monitoring|attendance|live-view)\\//.test(p))"
                    ),
                )
                check(
                    tag + " no business mutation",
                    page.evaluate("phase9.writes.length===0"),
                )
                if width in [390, 1440]:
                    page.evaluate("window.scrollTo(0,0)")
                    page.screenshot(
                        path=str(out / f"unavailable-{tag}.png"),
                        full_page=True,
                        animations="disabled",
                    )
                context.close()
        for destination in ["usb-events", "user-management", "audit-logs"]:
            context = browser.new_context(
                viewport={"width": 1440, "height": 1000}, service_workers="block"
            )
            context.add_init_script(FETCH + EXTRA_FETCH + READS + FIXTURE)
            context.route("**/*", route)
            page = context.new_page()
            page.goto(ORIGIN + "/?session=1&phase9-nonroot=1#/" + destination)
            expect(
                page.get_by_role("heading", name="Access restricted", exact=True)
            ).to_be_visible()
            check(
                destination + " ordinary permission cannot bypass route guard",
                page.evaluate(
                    "!phase9.reads.some(p=>p==='/monitoring/capabilities'||p.startsWith('/admin/')||p.startsWith('/governance/'))"
                ),
            )
            context.close()
        browser.close()
    check("no page errors", not errors)
    (out / "results.json").write_text(
        json.dumps(
            {"checks": checks, "errors": errors, "synthetic_only": True}, indent=2
        ),
        encoding="utf-8",
    )
    print(
        f"{sum(x['passed'] for x in checks)}/{len(checks)} module capability/navigation checks passed"
    )


if __name__ == "__main__":
    main()

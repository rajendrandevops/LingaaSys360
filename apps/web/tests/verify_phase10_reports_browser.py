"""Actual report projections and keyboard scroll; synthetic responses only."""

import argparse
import json
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_search_navigation_browser import EXTRA_FETCH, FETCH, READS

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://report-layout.test"
FIXTURE = r"""
const reportColumns={inventory:['id','hostname','device_uid','agent_version','connection_status','last_seen_at','employee_id','department_id'],assignments:['id','device_id','employee_id','department_id','assigned_at','unassigned_at'],alerts:['id','rule_name','event_summary','severity','status','device_id','department_id','occurred_at']};
window.reportReads=[];const previousReportFetch=window.fetch;
window.fetch=async(input,init={})=>{
 const u=new URL(input,location.href);
 if(u.pathname==='/api/v1/governance/reports'){
  const kind=u.searchParams.get('kind')||'inventory';reportReads.push(u.search);
  const item={id:'00000000-0000-4000-8000-000000000001',hostname:'FINANCE-LAPTOP-01',device_uid:'test-stable-device-identity',agent_version:'0.1.0',connection_status:'online',last_seen_at:'2026-11-21T00:00:00Z',employee_id:'11111111-1111-4111-8111-111111111111',department_id:'22222222-2222-4222-8222-222222222222',device_id:'33333333-3333-4333-8333-333333333333',assigned_at:'2026-11-20T00:00:00Z',unassigned_at:null,rule_name:'Synthetic stored alert',event_summary:'Stored review record; no endpoint detection claim.',severity:'warning',status:'open',occurred_at:'2026-11-20T00:00:00Z'};
  return new Response(JSON.stringify({data:{items:[item],columns:reportColumns[kind],total:1,page:1,page_size:20,export_formats:['csv','pdf']}}),{headers:{'Content-Type':'application/json'}});
 }
 return previousReportFetch(input,init);
};
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--widths", default="320,390,768,1024,1280,1440,1920")
    args = parser.parse_args()
    out, assets = args.output.resolve(), args.assets.resolve()
    assert ROOT not in out.parents and ROOT not in assets.parents
    out.mkdir(parents=True, exist_ok=False)
    checks, errors = [], []

    def check(name, passed):
        checks.append({"check": name, "passed": bool(passed)})

    def serve(route):
        assert route.request.url.startswith(ORIGIN + "/")
        file = (
            assets
            / (unquote(urlparse(route.request.url).path).lstrip("/") or "index.html")
        ).resolve()
        assert assets in file.parents and file.is_file()
        route.fulfill(path=str(file))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        for theme in ("light", "dark"):
            for width in map(int, args.widths.split(",")):
                c = browser.new_context(
                    viewport={"width": width, "height": 1000}, service_workers="block"
                )
                c.add_init_script(
                    FETCH
                    + EXTRA_FETCH
                    + READS
                    + FIXTURE
                    + f"localStorage.setItem('lingaasys-theme','{theme}');"
                )
                c.route("**/*", serve)
                page = c.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(ORIGIN + "/?session=1#/reports")
                for kind, first, count in [
                    ("inventory", "Hostname", 8),
                    ("assignments", "Employee ID", 6),
                    ("alerts", "Rule name", 8),
                ]:
                    tag = f"{kind}-{theme}-{width}"
                    page.get_by_role("combobox", name="Report dataset").select_option(
                        kind
                    )
                    table = page.locator(".reports-table")
                    expect(table.locator("th")).to_have_count(count)
                    page.wait_for_timeout(100)
                    check(
                        tag + " essential identity first",
                        table.locator("th").first.inner_text() == first,
                    )
                    check(
                        tag + " all server columns retained",
                        table.locator("td").count() == count,
                    )
                    check(
                        tag + " document fits",
                        page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth+1"
                        ),
                    )
                    page.screenshot(
                        path=str(out / (tag + "-initial.png")),
                        full_page=True,
                        animations="disabled",
                    )
                    x = table.locator("td").first.bounding_box()["x"]
                    if table.evaluate("e=>e.scrollWidth>e.clientWidth+1"):
                        table.focus()
                        page.keyboard.press("End")
                        page.keyboard.press("ArrowRight")
                        page.wait_for_timeout(250)
                        check(
                            tag + " native keyboard scroll",
                            table.evaluate("e=>e.scrollLeft>0"),
                        )
                        check(
                            tag + " row identity remains visible",
                            abs(table.locator("td").first.bounding_box()["x"] - x) < 2,
                        )
                        page.screenshot(
                            path=str(out / (tag + "-scrolled.png")),
                            full_page=True,
                            animations="disabled",
                        )
                        table.evaluate("e=>e.scrollLeft=0")
                    else:
                        check(tag + " wide screen fits naturally", width >= 1280)
                c.close()
        browser.close()
    check("no page errors", not errors)
    (out / "results.json").write_text(
        json.dumps(
            {"checks": checks, "errors": errors, "synthetic_only": True}, indent=2
        ),
        encoding="utf-8",
    )
    failed = sum(not c["passed"] for c in checks)
    print(f"{len(checks) - failed}/{len(checks)} report checks passed")
    if not args.baseline:
        assert not failed


if __name__ == "__main__":
    main()

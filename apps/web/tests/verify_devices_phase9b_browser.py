"""Native production-React captures; all data/network synthetic and intercepted."""

import argparse
import json
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_search_navigation_browser import EXTRA_FETCH, FETCH, READS

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://devices-layout.test"
FIXTURE = r"""
dev[0].hostname='FINANCE-LAPTOP-01';
dev[0].device_uid='d440c0a7-1234-4123-8123-123456789012';
dev[0].employee_name='Alexandra Catherine Montgomery';
dev[0].department_name='Finance and Business Operations';
dev[1].hostname='RECEPTION-DESKTOP-02';dev[1].employee_id=null;dev[1].employee_name=null;dev[1].department_id=null;dev[1].enrollment_status='unassigned';
dev[2].hostname='ENGINEERING-WORKSTATION-03';dev[2].connection_status='offline';
window.layoutCalls=[];
const layoutPrevious=window.fetch;
window.fetch=async(input,init={})=>{
 const u=new URL(input,location.href),path=u.pathname.replace('/api/v1','');
 window.layoutCalls.push({path,query:u.search,method:init.method||'GET'});
 if(path==='/devices/directory') {
  const page=Number(u.searchParams.get('page')||1);
  const data={items:dev.slice(0,3),total:24,page,page_size:3,as_of:'2026-11-20T06:00:00Z',counts:{'All Devices':24,Assigned:18,Unassigned:6,Online:20,Offline:4,Stale:1,'Never Connected':1,'Needs Attention':2}};
  return new Response(JSON.stringify({data}),{headers:{'Content-Type':'application/json'}});
 }
 return layoutPrevious(input,init);
};
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--review", action="store_true")
    args = parser.parse_args()
    assets, out = args.assets.resolve(), args.output.resolve()
    assert ROOT not in out.parents and ROOT not in assets.parents
    out.mkdir(parents=True, exist_ok=False)
    checks, measurements, errors = [], [], []

    def check(name, passed):
        checks.append({"check": name, "passed": bool(passed)})
        (out / "progress.json").write_text(
            json.dumps(checks, indent=2), encoding="utf-8"
        )
        if not args.baseline:
            assert passed, name

    def route(request):
        url = request.request.url
        assert url.startswith(ORIGIN + "/"), url
        file = (
            assets / (unquote(urlparse(url).path).lstrip("/") or "index.html")
        ).resolve()
        assert assets in file.parents and file.is_file(), str(file)
        request.fulfill(path=str(file))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        for theme in ("light", "dark"):
            for width in (390, 768, 1280, 1440):
                tag = f"{theme}-{width}"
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
                page.goto(ORIGIN + "/?session=1#/devices")
                expect(
                    page.get_by_role(
                        "link",
                        name="Open endpoint details for FINANCE-LAPTOP-01",
                        exact=True,
                    )
                ).to_be_visible()
                page.screenshot(
                    path=str(out / f"devices-{tag}.png"),
                    full_page=True,
                    animations="disabled",
                )
                metrics = page.evaluate("""() => {
                  const area=document.querySelector('.devices-page'),filters=area.querySelector('.ops-filters'),table=area.querySelector('.devices-table');
                  const rect=e=>({x:e.getBoundingClientRect().x,y:e.getBoundingClientRect().y,width:e.getBoundingClientRect().width,height:e.getBoundingClientRect().height});
                  return {documentWidth:document.documentElement.scrollWidth,viewport:innerWidth,filters:rect(filters),table:{...rect(table),scroll:table.scrollWidth},summaries:area.querySelectorAll('.ops-metrics--devices').length,headers:[...table.querySelectorAll('th')].map(e=>e.textContent),row:table.querySelector('tbody tr').innerText,visibleFacts:[...table.querySelector('tbody tr').querySelectorAll('td')].every(e=>e.getClientRects().length>0),controls:[filters.querySelector('.search-input__field'),filters.querySelector('select'),...filters.querySelectorAll('summary')].map(rect)};
                }""")
                measurements.append({"case": tag, **metrics})
                check(
                    tag + " one primary status group, no duplicate summaries",
                    metrics["summaries"] == 0
                    and page.get_by_role(
                        "group", name="Device inventory views", exact=True
                    ).count()
                    == 1,
                )
                check(
                    tag + " no table or document horizontal overflow",
                    metrics["documentWidth"] <= width + 1
                    and metrics["table"]["scroll"] <= metrics["table"]["width"] + 1,
                )
                check(
                    tag + " clean seven-column inventory",
                    metrics["headers"]
                    == [
                        "Hostname",
                        "IP address",
                        "Assigned employee",
                        "Department",
                        "Connectivity",
                        "Last heartbeat",
                        "Actions",
                    ],
                )
                check(
                    tag + " technical identifiers stay out of default rows",
                    "Agent UID:" not in metrics["row"]
                    and "device-0" not in metrics["row"]
                    and "Enrollment:" not in metrics["row"],
                )
                check(
                    tag + " compact filter area",
                    metrics["filters"]["height"] < (360 if width < 600 else 190),
                )
                check(
                    tag + " all six default facts and actions visible",
                    metrics["visibleFacts"],
                )
                if len(metrics["controls"]) == 4:
                    boxes = metrics["controls"]
                    aligned = (
                        (max(b["y"] for b in boxes) - min(b["y"] for b in boxes) < 3)
                        if width > 1100
                        else (
                            abs(boxes[0]["y"] - boxes[1]["y"]) < 3
                            and abs(boxes[2]["y"] - boxes[3]["y"]) < 3
                        )
                        if width >= 600
                        else max(b["x"] for b in boxes) - min(b["x"] for b in boxes) < 3
                    )
                    check(tag + " filter grid alignment", aligned)
                if not args.baseline:
                    for label in ("Department", "Employee"):
                        panel = (
                            page.locator(".directory-filter")
                            .filter(has=page.locator("summary", has_text=label))
                            .first
                        )
                        summary = panel.locator("summary")
                        summary.focus()
                        page.keyboard.press("Enter")
                        expect(panel.get_by_role("searchbox")).to_be_visible()
                        expect(
                            panel.get_by_role("combobox").locator("option").nth(1)
                        ).to_be_attached()
                        expect(panel.get_by_role("navigation")).to_be_visible()
                        check(
                            tag + label + " pagination belongs inside its picker",
                            panel.get_by_role("navigation").count() == 1,
                        )
                        page.screenshot(
                            path=str(out / f"picker-{label.lower()}-{tag}.png"),
                            full_page=True,
                            animations="disabled",
                        )
                        page.keyboard.press("Escape")
                        expect(summary).to_be_focused()
                        check(
                            tag + label + " Escape closes picker",
                            panel.get_attribute("open") is None,
                        )
                    page.get_by_role(
                        "searchbox", name="Search devices", exact=True
                    ).fill("FINANCE")
                    page.wait_for_timeout(300)
                    check(
                        tag + " search preserved",
                        page.evaluate(
                            "layoutCalls.some(c=>c.path==='/devices/directory'&&new URLSearchParams(c.query).get('q')==='FINANCE')"
                        ),
                    )
                    page.get_by_role("button", name="Next", exact=True).click()
                    page.wait_for_timeout(300)
                    check(
                        tag + " device pagination preserved",
                        page.evaluate(
                            "layoutCalls.some(c=>c.path==='/devices/directory'&&new URLSearchParams(c.query).get('page')==='2')"
                        ),
                    )
                    page.get_by_role(
                        "link",
                        name="Open endpoint details for FINANCE-LAPTOP-01",
                        exact=True,
                    ).click()
                    expect(page.get_by_role("dialog")).to_be_visible()
                    check(
                        tag + " details retain technical UID",
                        "d440c0a7-1234-4123-8123-123456789012"
                        in page.get_by_role("dialog").inner_text(),
                    )
                if args.review:
                    for module in (
                        "departments",
                        "employees",
                        "reports",
                        "settings",
                        "account",
                    ):
                        page.goto(ORIGIN + "/?session=1#/" + module)
                        expect(page.locator("#main-content h1")).to_be_visible()
                        page.wait_for_timeout(350)
                        page.screenshot(
                            path=str(out / f"{module}-{tag}.png"),
                            full_page=True,
                            animations="disabled",
                        )
                        check(
                            tag + module + " no page overflow",
                            page.evaluate(
                                "document.documentElement.scrollWidth<=innerWidth+1"
                            ),
                        )
                        if module == "departments" and width == 390:
                            check(
                                tag + " compact Department counts",
                                page.locator(".org-dept__summary").bounding_box()[
                                    "height"
                                ]
                                < 130,
                            )
                        if module in ("departments", "employees"):
                            region = page.locator("[data-directory-scroll]")
                            check(
                                tag + module + " no directory horizontal scroll",
                                region.evaluate("e=>e.scrollWidth<=e.clientWidth+1"),
                            )
                            cells = region.locator("tbody tr").first.locator("th,td")
                            check(
                                tag + module + " every directory fact visible",
                                all(cell.is_visible() for cell in cells.all()),
                            )
                context.close()
        browser.close()
    check("no page errors", not errors)
    (out / "results.json").write_text(
        json.dumps(
            {
                "checks": checks,
                "measurements": measurements,
                "errors": errors,
                "synthetic_only": True,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{sum(c['passed'] for c in checks)}/{len(checks)} passed")


if __name__ == "__main__":
    main()

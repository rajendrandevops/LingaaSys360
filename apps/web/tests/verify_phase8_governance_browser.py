"""Production governance UI under packaged CSP; synthetic intercepted data only."""

import argparse
import base64
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_search_navigation_browser import EXTRA_FETCH, FETCH, READS

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://governance-ui.test"
FIXTURE = r"""
(() => {const prior=window.fetch;window.phase8={fail:true,writes:0,reads:0};window.cspViolations=[];
document.addEventListener('securitypolicyviolation',e=>cspViolations.push({directive:e.effectiveDirective,uri:e.blockedURI}));
let policies=[];
window.fetch=async(input,init={})=>{
const u=new URL(input,location.href),path=u.pathname.replace('/api/v1','');
const reply=(data,status=200)=>new Response(JSON.stringify(status<400?{data}:{error:{code:'synthetic_failure',message:'Synthetic directory unavailable'}}),{status,headers:{'Content-Type':'application/json'}});
if(path==='/policies/directory'){phase8.reads++;return phase8.fail?reply(null,503):reply({items:policies,total:policies.length,page:1,page_size:20,counts:{total:policies.length,enabled:policies.length,disabled:0}})}
if(path==='/policies'&&init.method==='POST'){phase8.writes++;const row={...JSON.parse(init.body),id:'synthetic-policy',department_name:null,enforcement_status:'not_enforced',created_at:'2026-11-15T00:00:00Z'};policies=[row];return reply(row,201)}
if(path==='/governance/reports/pdf')return new Response(Uint8Array.from(atob('__PDF_B64__'),c=>c.charCodeAt(0)),{headers:{'Content-Type':'application/pdf','Content-Disposition':'attachment; filename="lingaasys360-inventory.pdf"'}});
if(path==='/governance/reports'&&u.searchParams.get('format')==='csv_data')return reply({csv:'hostname\r\nSynthetic endpoint\r\n',filename:'lingaasys360-inventory.csv'});
if(path.startsWith('/governance/'))return reply({items:[],columns:['hostname'],total:0,page:1,page_size:20,export_formats:['csv','pdf']});
return prior(input,init);
};})();
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--proxy-template", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    out, assets = args.output.resolve(), args.assets.resolve()
    assert ROOT not in out.parents and ROOT not in assets.parents
    out.mkdir(parents=True, exist_ok=False)
    match = re.search(
        r'add_header Content-Security-Policy "([^"]+)" always;',
        args.proxy_template.read_text(encoding="utf-8"),
    )
    policy = match.group(1) if match else ""
    # The real local renderer creates an empty synthetic projection. API
    # authorization is tested separately; no database or remote resource here.
    sys.path.insert(0, str(ROOT / "apps/api"))
    from app.domains.governance.pdf import render_pdf

    pdf = render_pdf(
        kind="inventory",
        rows=[],
        columns=["hostname"],
        filters=SimpleNamespace(q="", date_from=None, date_to=None),
        basis="Synthetic fixture",
        generated_at=datetime.now(UTC),
    )
    fixture = FIXTURE.replace("__PDF_B64__", base64.b64encode(pdf).decode("ascii"))
    checks, errors, violations = [], [], []

    def check(name, result):
        checks.append({"check": name, "passed": bool(result)})
        (out / "progress.json").write_text(
            json.dumps(checks, indent=2), encoding="utf-8"
        )
        if not args.baseline:
            assert result, name

    check("packaged CSP is present", bool(policy))

    def route(request):
        url = request.request.url
        assert url.startswith(ORIGIN + "/"), url
        file = (
            assets / (unquote(urlparse(url).path).lstrip("/") or "index.html")
        ).resolve()
        assert assets in file.parents and file.is_file()
        headers = {"Content-Security-Policy": policy} if policy else {}
        request.fulfill(path=str(file), headers=headers)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        for theme in ["light", "dark"]:
            for width in [320, 390, 768, 1024, 1440]:
                context = browser.new_context(
                    viewport={"width": width, "height": 1000},
                    service_workers="block",
                    accept_downloads=True,
                )
                context.add_init_script(
                    FETCH
                    + EXTRA_FETCH
                    + READS
                    + fixture
                    + f"localStorage.setItem('lingaasys-theme','{theme}');"
                )
                context.route("**/*", route)
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append(str(error)))
                tag = f"{theme}-{width}"
                page.goto(ORIGIN + "/?session=1#/policies")
                expect(
                    page.get_by_role("alert").filter(has_text="temporarily unavailable")
                ).to_be_visible()
                retry = page.get_by_role("button", name="Retry policies", exact=True)
                check(tag + " failure offers retry", retry.count() == 1)
                check(
                    tag + " failure is not empty",
                    page.get_by_role("heading", name=re.compile("No policies")).count()
                    == 0,
                )
                if retry.count():
                    page.evaluate("phase8.fail=false")
                    retry.focus()
                    retry.press("Enter")
                    expect(
                        page.get_by_role("heading", name=re.compile("No policies"))
                    ).to_be_visible()
                    check(tag + " successful retry", page.evaluate("phase8.reads>=2"))
                    check(
                        tag + " retry focus",
                        page.evaluate("document.activeElement.tagName==='H1'"),
                    )
                    page.get_by_role("button", name="Create Policy", exact=True).click()
                    dialog = page.get_by_role("dialog", name="Policy editor")
                    expect(dialog).to_be_visible()
                    dialog.get_by_label("Policy Name", exact=True).fill(
                        "Synthetic discarded"
                    )
                    dialog.get_by_role("button", name="Cancel", exact=True).click()
                    check(
                        tag + " cancel sends no write",
                        page.evaluate("phase8.writes===0"),
                    )
                for destination in [
                    "alerts",
                    "audit-logs",
                    "roles-permissions",
                    "reports",
                ]:
                    page.goto(ORIGIN + "/?session=1#/" + destination)
                    expect(page.locator("#main-content h1")).to_be_visible()
                    check(
                        tag + " " + destination + " fits",
                        page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth"
                        ),
                    )
                with page.expect_download() as csv_download:
                    page.get_by_role(
                        "button", name="Export filtered CSV", exact=True
                    ).click()
                csv = csv_download.value
                csv_path = out / f"{tag}-inventory.csv"
                csv.save_as(csv_path)
                check(
                    tag + " CSV download",
                    csv.suggested_filename == "lingaasys360-inventory.csv"
                    and "Synthetic endpoint"
                    in csv_path.read_text(encoding="utf-8-sig"),
                )
                with page.expect_download() as pdf_download:
                    page.get_by_role("button", name="Export PDF", exact=True).click()
                downloaded = pdf_download.value
                pdf_path = out / f"{tag}-inventory.pdf"
                downloaded.save_as(pdf_path)
                check(
                    tag + " PDF download",
                    downloaded.suggested_filename == "lingaasys360-inventory.pdf"
                    and pdf_path.read_bytes() == pdf,
                )
                violations.extend(page.evaluate("cspViolations"))
                if width in [390, 1440]:
                    page.evaluate("window.scrollTo(0,0)")
                    page.screenshot(
                        path=str(out / f"reports-{tag}.png"),
                        full_page=True,
                        animations="disabled",
                    )
                context.close()
        # Separate negative context: blocked inline script is expected here only.
        context = browser.new_context(service_workers="block")
        context.add_init_script(
            FETCH
            + "window.cspViolations=[];document.addEventListener('securitypolicyviolation',e=>cspViolations.push(e.effectiveDirective));"
        )
        context.route("**/*", route)
        page = context.new_page()
        page.goto(ORIGIN + "/#/login")
        expect(
            page.get_by_role("textbox", name="Username or email", exact=True)
        ).to_be_visible()
        page.evaluate(
            "(()=>{const s=document.createElement('script');s.textContent='window.untrustedInlineRan=true';document.body.appendChild(s)})()"
        )
        page.wait_for_timeout(100)
        check(
            "inline script is blocked",
            page.evaluate("window.untrustedInlineRan!==true"),
        )
        check(
            "inline violation observed",
            page.evaluate("cspViolations.includes('script-src-elem')"),
        )
        context.close()
        browser.close()
    check("legitimate UI has no CSP violations", not violations)
    check("no page errors", not errors)
    (out / "results.json").write_text(
        json.dumps(
            {
                "checks": checks,
                "errors": errors,
                "csp_violations": violations,
                "policy": policy,
                "synthetic_only": True,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"{sum(x['passed'] for x in checks)}/{len(checks)} governance/CSP checks passed"
    )


if __name__ == "__main__":
    main()

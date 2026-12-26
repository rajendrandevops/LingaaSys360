"""Production React with intercepted synthetic release bytes; no real installer/API."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_phase10_visual_browser import (
    DIRECTORY_FIXTURE,
    EXTRA,
    EXTRA_FETCH,
    FETCH,
    READS,
)

ORIGIN = "https://phase2i.test"
BODY = b"SYNTHETIC DOWNLOAD FIXTURE - NOT AN INSTALLER"
SHA = hashlib.sha256(BODY).hexdigest()
FIXTURE = (
    r"""
window.releaseCalls=[];window.releaseFixture=MODE;
const priorReleaseFetch=window.fetch;
window.fetch=async(input,init={})=>{
 const path=new URL(input,location.href).pathname.replace('/api/v1','');releaseCalls.push(path);
 if(path==='/auth/me'&&releaseFixture==='denied') {const r=await priorReleaseFetch(input,init);const v=await r.json();v.data.is_super_admin=false;v.data.permissions=['dashboard:view'];return new Response(JSON.stringify(v),{headers:{'Content-Type':'application/json'}});}
 if(path==='/agent-artifacts'){
  if(releaseFixture==='error')return new Response(JSON.stringify({error:{code:'synthetic',message:'Synthetic unavailable'}}),{status:503,headers:{'Content-Type':'application/json'}});
  const item={id:'synthetic',platform:'windows',architecture:'x64',version:'0.1.0-SYNTHETIC',filename:'Synthetic-LAB.msi',size:SIZE,sha256:'SHA',status:'published',release_approved:releaseFixture==='approved'||releaseFixture==='corrupt',created_at:null,published_at:null};
  return new Response(JSON.stringify({data:releaseFixture==='empty'?[]:[item]}),{headers:{'Content-Type':'application/json'}});
 }
 if(path==='/agent-artifacts/synthetic/download')return new Response(releaseFixture==='corrupt'?'CORRUPT':BODY,{headers:{'X-LingaaSys360-Agent-SHA256':'SHA'}});
 return priorReleaseFetch(input,init);
};
""".replace("SIZE", str(len(BODY)))
    .replace("'SHA'", "'" + SHA + "'")
    .replace("BODY", json.dumps(BODY.decode()))
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    a = parser.parse_args()
    out = a.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    assets = a.assets.resolve()
    checks = []
    errors = []

    def check(name, value):
        checks.append({"check": name, "passed": bool(value)})

    def serve(route):
        u = urlparse(route.request.url)
        assert u.scheme + "://" + u.netloc == ORIGIN
        f = (assets / (unquote(u.path).lstrip("/") or "index.html")).resolve()
        assert f.is_relative_to(assets) and f.is_file()
        route.fulfill(path=str(f))

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", args=["--disable-gpu"])
        for theme in ("light", "dark"):
            for width in (390, 768, 1280, 1440):
                for mode in (
                    ("unqualified",)
                    if a.baseline
                    else (
                        "empty",
                        "unqualified",
                        "error",
                        "approved",
                        "corrupt",
                        "denied",
                    )
                ):
                    tag = f"{mode}-{theme}-{width}"
                    c = browser.new_context(
                        viewport={"width": width, "height": 1000},
                        accept_downloads=True,
                        service_workers="block",
                    )
                    c.add_init_script(
                        FETCH
                        + EXTRA_FETCH
                        + READS
                        + EXTRA
                        + DIRECTORY_FIXTURE
                        + FIXTURE.replace("MODE", json.dumps(mode))
                        + f"localStorage.setItem('lingaasys-theme','{theme}');"
                    )
                    c.route("**/*", serve)
                    page = c.new_page()
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.goto(ORIGIN + "/?session=1#/agent-management")
                    if mode == "denied" and not a.baseline:
                        expect(
                            page.get_by_role("heading", name="Access restricted")
                        ).to_be_visible()
                    else:
                        expect(page.locator("#main-content h1")).to_be_visible()
                    page.wait_for_timeout(350)
                    if not a.baseline:
                        if mode == "denied":
                            check(
                                tag + " no artifact fetch",
                                not page.evaluate(
                                    "releaseCalls.includes('/agent-artifacts')"
                                ),
                            )
                        else:
                            check(
                                tag + " no inventory fetch",
                                not page.evaluate(
                                    "releaseCalls.some(p=>p.startsWith('/devices')||p.startsWith('/employees')||p.startsWith('/departments'))"
                                ),
                            )
                            check(
                                tag + " one download action",
                                page.get_by_role(
                                    "button", name="Download Windows Agent", exact=True
                                ).count()
                                == (0 if mode == "error" else 1),
                            )
                            if mode in ("empty", "unqualified"):
                                expect(
                                    page.get_by_role(
                                        "button",
                                        name="Download Windows Agent",
                                        exact=True,
                                    )
                                ).to_be_disabled()
                                expect(
                                    page.get_by_text(
                                        "Windows installer unavailable", exact=True
                                    )
                                ).to_be_visible()
                            if mode == "error":
                                page.evaluate("releaseFixture='empty'")
                                page.get_by_role(
                                    "button", name="Retry release lookup"
                                ).click()
                                expect(
                                    page.get_by_text(
                                        "Windows installer unavailable", exact=True
                                    )
                                ).to_be_visible()
                                check(tag + " retry recovers", True)
                            if mode == "approved":
                                with page.expect_download() as d:
                                    page.get_by_role(
                                        "button",
                                        name="Download Windows Agent",
                                        exact=True,
                                    ).click()
                                file = Path(d.value.path())
                                check(
                                    tag + " exact fixture bytes",
                                    file.read_bytes() == BODY,
                                )
                                check(
                                    tag + " safe filename",
                                    d.value.suggested_filename == "Synthetic-LAB.msi",
                                )
                            if mode == "corrupt":
                                downloads = []
                                page.on(
                                    "download",
                                    lambda d, target=downloads: target.append(d),
                                )
                                page.get_by_role(
                                    "button", name="Download Windows Agent", exact=True
                                ).click()
                                expect(page.get_by_role("alert")).to_contain_text(
                                    "integrity"
                                )
                                check(tag + " corrupt bytes not saved", not downloads)
                        check(
                            tag + " fits",
                            page.evaluate(
                                "document.documentElement.scrollWidth<=innerWidth+1"
                            ),
                        )
                    page.screenshot(
                        path=str(out / (tag + ".png")),
                        full_page=True,
                        animations="disabled",
                    )
                    c.close()
        browser.close()
    check("no page errors", not errors)
    (out / "results.json").write_text(
        json.dumps(
            {"checks": checks, "errors": errors, "synthetic_only": True}, indent=2
        ),
        encoding="utf-8",
    )
    print(f"{sum(c['passed'] for c in checks)}/{len(checks)} checks")
    assert all(c["passed"] for c in checks)


if __name__ == "__main__":
    main()

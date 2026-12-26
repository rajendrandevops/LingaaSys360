"""Synthetic real-App request lifecycle checks; no services, database or normal profile."""

import argparse
import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright
from verify_initial_loading_browser import BUILD, FETCH, ORIGIN, ROOT
from verify_responsive_workspace_browser import CSS_FILES

CONTROL = r"""
window.life={rows:[],active:0,max:0,delay:25,status:200,offline:false,hang:false};
const underlyingFetch=window.fetch;
window.fetch=(input,init={})=>{
 const path=new URL(input,location.href).pathname.replace('/api/v1','');
 if(!['/devices/directory','/monitoring/summary'].includes(path))return underlyingFetch(input,init);
 const row={path,start:performance.now(),end:null,aborted:false,status:life.status};life.rows.push(row);life.active++;life.max=Math.max(life.max,life.active);
 const delay=life.delay,status=life.status,offline=life.offline,hang=life.hang;
 return new Promise((resolve,reject)=>{
  let done=false,timer;
  const finish=(value,error)=>{if(done)return;done=true;clearTimeout(timer);init.signal?.removeEventListener('abort',abort);row.end=performance.now();life.active--;error?reject(error):resolve(value)};
  const abort=()=>{row.aborted=true;finish(null,new DOMException('Cancelled','AbortError'))};
  if(init.signal?.aborted){abort();return}init.signal?.addEventListener('abort',abort,{once:true});
  if(!hang)timer=setTimeout(async()=>{if(offline)finish(null,new TypeError('Synthetic offline'));else if(status>=400){if(status===401)fixture.auth=false;finish(new Response(JSON.stringify({error:{code:'http_'+status,message:'Synthetic service error'}}),{status,headers:{'Content-Type':'application/json'}}));}else{try{finish(await underlyingFetch(input,init))}catch(e){finish(null,e)}}},delay);
 });
};
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output == ROOT or ROOT in output.parents:
        parser.error("Use external output")
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(output), str(args.before or ""), "false"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=45,
    )
    html = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
        + "\n".join(
            (ROOT / "apps/web/src" / f).read_text(encoding="utf-8-sig")
            for f in CSS_FILES
        )
        + '</style><div id="root"></div><script>'
        + (output / "fixture.js").read_text(encoding="utf-8")
        + "</script></html>"
    )
    checks = []
    measurements = []
    errors = []
    network = []

    def check(case, value):
        checks.append({"case": case, "passed": bool(value)})
        if not value:
            raise AssertionError(case)

    def tick(page, ms=500):
        page.clock.fast_forward(ms)
        page.wait_for_timeout(35)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        contexts = []

        def start(route, script=""):
            c = browser.new_context(
                viewport={"width": 1440, "height": 1000},
                device_scale_factor=1,
                service_workers="block",
            )
            contexts.append(c)
            c.add_init_script(FETCH)
            c.add_init_script(CONTROL + "\n" + script)

            def intercept(r):
                if r.request.resource_type == "document" and r.request.url.startswith(
                    ORIGIN + "/"
                ):
                    r.fulfill(status=200, content_type="text/html", body=html)
                elif r.request.url in [
                    ORIGIN + "/brand/lingaasys360-logo.png",
                    ORIGIN + "/brand/lingaasys-infinity.png",
                    ORIGIN + "/brand/lingaasys360-reference.png",
                ]:
                    r.fulfill(
                        status=200,
                        content_type="image/png",
                        body=(
                            ROOT
                            / "apps/web/public/brand"
                            / r.request.url.rsplit("/", 1)[-1]
                        ).read_bytes(),
                    )
                else:
                    network.append(r.request.url)
                    r.abort()

            c.route("**/*", intercept)
            page = c.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            now = datetime(2026, 11, 11, tzinfo=UTC)
            page.clock.install(time=now)
            page.clock.pause_at(now + timedelta(seconds=1))
            page.goto(ORIGIN + "/?session=1#/" + route)
            for _ in range(6):
                tick(page)
            return c, page

        def close(c):
            c.close()
            contexts.remove(c)

        try:
            for route in ["devices", "dashboard"]:
                c, page = start(route, "life.hang=true;")
                for _ in range(2):
                    tick(page, 30000)
                    tick(page, 250)
                before = page.evaluate("JSON.parse(JSON.stringify(life))")
                page.evaluate("location.hash='#/settings'")
                tick(page)
                tick(page)
                after = page.evaluate("JSON.parse(JSON.stringify(life))")
                measurements.append(
                    {"route": route, "before_unmount": before, "after_unmount": after}
                )
                if not args.before:
                    check(route + " maximum one active read", before["max"] == 1)
                    check(
                        route + " deadline abort occurred",
                        any(r["aborted"] for r in before["rows"]),
                    )
                    check(route + " unmount leaves no owned read", after["active"] == 0)
                    check(route + " bounded read count", len(before["rows"]) <= 3)
                close(c)
            c, page = start("devices", "life.hang=true;")
            page.evaluate(
                "Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});document.dispatchEvent(new Event('visibilitychange'))"
            )
            tick(page)
            hidden = page.evaluate("life.active")
            count = page.evaluate("life.rows.length")
            tick(page, 90000)
            tick(page)
            if not args.before:
                check("hidden aborts active device read", hidden == 0)
                check(
                    "hidden stops nonessential reads",
                    page.evaluate("life.rows.length") == count,
                )
            page.evaluate(
                "life.hang=false;Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'});document.dispatchEvent(new Event('visibilitychange'))"
            )
            for _ in range(5):
                tick(page, 250)
            if not args.before:
                check(
                    "visible resumes one successful device read",
                    page.evaluate("life.rows.length") == count + 1
                    and page.evaluate("life.active") == 0,
                )
            measurements.append(
                {
                    "route": "hidden-visible",
                    "hidden_active": hidden,
                    "rows": page.evaluate("life.rows"),
                }
            )
            close(c)
            if not args.before:
                c, page = start("dashboard", "life.hang=true;")
                page.evaluate(
                    "Object.defineProperty(document,'visibilityState',{configurable:true,value:'hidden'});document.dispatchEvent(new Event('visibilitychange'))"
                )
                tick(page)
                check("hidden aborts Dashboard read", page.evaluate("life.active") == 0)
                count = page.evaluate("life.rows.length")
                tick(page, 90000)
                check(
                    "hidden stops Dashboard polling",
                    page.evaluate("life.rows.length") == count,
                )
                page.evaluate(
                    "life.hang=false;Object.defineProperty(document,'visibilityState',{configurable:true,value:'visible'});document.dispatchEvent(new Event('visibilitychange'))"
                )
                for _ in range(5):
                    tick(page, 250)
                check(
                    "visible resumes Dashboard once",
                    page.evaluate("life.rows.length") == count + 1
                    and page.locator(".dashboard-kpi").count() == 6,
                )
                close(c)
                for status in [403, 429, 503]:
                    c, page = start("dashboard", f"life.status={status};")
                    check(
                        str(status) + " is displayed",
                        page.locator(".dashboard-summary-error").count() > 0
                        or page.get_by_role(
                            "button", name="Retry summary", exact=True
                        ).count()
                        > 0,
                    )
                    count = page.evaluate("life.rows.length")
                    tick(page, 31000)
                    tick(page)
                    check(
                        str(status) + " automatic read policy",
                        page.evaluate("life.rows.length")
                        == (count if status in [403, 429] else count + 1),
                    )
                    page.evaluate("life.status=200")
                    page.get_by_role("button", name="Retry summary", exact=True).click()
                    for _ in range(5):
                        tick(page, 250)
                    check(
                        str(status) + " explicit retry recovers",
                        page.locator(".dashboard-kpi").count() == 6,
                    )
                    close(c)
                c, page = start("dashboard", "life.offline=true;")
                check(
                    "network error remains visible",
                    page.get_by_role("button", name="Retry summary", exact=True).count()
                    == 1,
                )
                page.evaluate("life.offline=false")
                tick(page, 31000)
                for _ in range(5):
                    tick(page, 250)
                check(
                    "network recovery on next scheduled read",
                    page.locator(".dashboard-kpi").count() == 6,
                )
                close(c)
                c, page = start("dashboard", "life.status=401;")
                check(
                    "401 preserves normal authentication redirect", "login" in page.url
                )
                close(c)
                c, page = start("devices", "life.delay=5000;")
                page.evaluate("location.hash='#/dashboard'")
                tick(page)
                tick(page)
                check(
                    "rapid navigation cancels old directory read",
                    page.evaluate(
                        "life.rows.filter(r=>r.path==='/devices/directory').every(r=>r.aborted)"
                    ),
                )
                close(c)
            check("no native network beyond fixture assets", not network)
            check("no browser exceptions", not errors)
        finally:
            (output / "results.json").write_text(
                json.dumps(
                    {
                        "baseline": bool(args.before),
                        "checks": checks,
                        "measurements": measurements,
                        "errors": errors,
                        "network": network,
                        "browser": browser.version,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            for c in contexts:
                c.close()
            browser.close()
        print(
            json.dumps(
                {
                    "passed": sum(c["passed"] for c in checks),
                    "failed": sum(not c["passed"] for c in checks),
                    "measurements": measurements,
                }
            )
        )


if __name__ == "__main__":
    main()

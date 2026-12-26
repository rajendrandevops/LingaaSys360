"""Actual enrollment UI with QR containing plain synthetic text, never a TOTP URI."""

import argparse
import json
import re
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_initial_loading_browser import (
    BUILD,
    FETCH,
    ORIGIN,
    ROOT,
    capture_settled_screenshot,
)
from verify_responsive_workspace_browser import CSS_FILES, settled

PAYLOAD = "SYNTHETIC LAYOUT FIXTURE - NOT AN AUTHENTICATOR SECRET"
ENROLLMENT_FETCH = FETCH.replace(
    "authentication_state:'second_factor_required'",
    "authentication_state:'two_factor_enrollment_required'",
)
ENROLLMENT_FETCH = ENROLLMENT_FETCH.replace(
    "}else if(!f.auth)",
    """}else if(path==='/auth/challenge/totp/start'||path==='/auth/challenge/totp/restart')data={status:'verification_required',issuer:'Synthetic Layout',account_name:'fixture.enrollment',otpauth_uri:'SYNTHETIC LAYOUT FIXTURE - NOT AN AUTHENTICATOR SECRET'};
 else if(path==='/auth/challenge/totp/verify'){
   if(body.code!=='123456'){status=400;code='invalid_code'}else{f.auth=true;data={authentication_state:'authenticated',access_token:'synthetic-only',user:profile()};}
 }else if(!f.auth)""",
)
ENROLLMENT_FETCH += """
if(params.has('setup-failure')) {
 const normalFetch=window.fetch;
 window.fetch=(input,init)=>new URL(input,location.href).pathname.endsWith('/auth/challenge/totp/start')
  ? Promise.resolve(new Response(JSON.stringify({error:{code:'setup_unavailable',message:'Synthetic setup unavailable'}}),{status:503,headers:{'Content-Type':'application/json'}}))
  : normalFetch(input,init);
}
"""
MEASURE = """() => {
 const card=document.querySelector('.auth-card'),heading=card.querySelector('h1'),qr=document.querySelector('.auth-qr'),input=document.querySelector('.auth-code');
 const rect=e=>{let r=e.getBoundingClientRect();return {top:r.top,bottom:r.bottom,left:r.left,right:r.right,width:r.width,height:r.height}};
 const ancestors=[];for(let e=heading;e;e=e.parentElement){let s=getComputedStyle(e);ancestors.push({tag:e.tagName,class:e.className,overflow:s.overflow,height:s.height,maxHeight:s.maxHeight,display:s.display,alignItems:s.alignItems,transform:s.transform,font:s.fontFamily,fontWeight:s.fontWeight})}
 const secondary=[...document.querySelectorAll('.auth-card .ops-actions button')].map(e=>{let s=getComputedStyle(e);return {name:e.textContent,foreground:s.color,background:s.backgroundColor,disabled:e.disabled}});
 return {secondary, mainScroll:document.querySelector('.auth-page').scrollTop, viewport:{width:innerWidth,height:innerHeight},client:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,pageScroll:scrollY,card:rect(card),cardScrollTop:card.scrollTop,cardScrollHeight:card.scrollHeight,cardClientHeight:card.clientHeight,heading:rect(heading),qr:qr?rect(qr):null,input:input?rect(input):null,active:document.activeElement?.className,ancestors};
}"""


def contrast(foreground, background):
    def luminance(color):
        channels = [int(n) / 255 for n in re.findall(r"\d+", color)[:3]]
        linear = [
            n / 12.92 if n <= 0.04045 else ((n + 0.055) / 1.055) ** 2.4
            for n in channels
        ]
        return sum(n * weight for n, weight in zip(linear, [0.2126, 0.7152, 0.0722]))

    lower, upper = sorted([luminance(foreground), luminance(background)])
    return (upper + 0.05) / (lower + 0.05)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--stylesheet", type=Path)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    if out == ROOT or ROOT in out.parents:
        parser.error("Use external output")
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "node",
            "-e",
            BUILD,
            str(ROOT),
            str(out),
            str(args.stylesheet.parents[4])
            if args.baseline and args.stylesheet
            else "",
            "false",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=45,
    )
    css = "\n".join(
        (
            args.stylesheet
            if f == "components/auth-preview.css" and args.stylesheet
            else ROOT / "apps/web/src" / f
        ).read_text(encoding="utf-8-sig")
        for f in CSS_FILES
    )
    html = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
        + css
        + '</style><div id="root"></div><script>'
        + (out / "fixture.js").read_text(encoding="utf-8")
        + "</script></html>"
    )
    checks = []
    measurements = []
    screenshots = []
    network = []
    errors = []

    def check(case, value):
        checks.append({"case": case, "passed": bool(value)})
        if not value:
            raise AssertionError(case)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        contexts = []
        try:
            for theme in ["light", "dark"]:
                for width, height in [
                    (1820, 1011),
                    (1440, 900),
                    (1366, 768),
                    (1280, 720),
                    (1024, 600),
                    (768, 600),
                    (390, 844),
                    (320, 568),
                ]:
                    c = browser.new_context(
                        viewport={"width": width, "height": height},
                        device_scale_factor=1,
                        service_workers="block",
                    )
                    contexts.append(c)
                    c.add_init_script(ENROLLMENT_FETCH)

                    def intercept(r):
                        if (
                            r.request.resource_type == "document"
                            and r.request.url.startswith(ORIGIN + "/")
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
                    page.goto(ORIGIN + "/?mfa=1#/login")
                    page.get_by_label("Username or email", exact=True).fill(
                        "fixture.root"
                    )
                    page.get_by_label("Password", exact=True).fill("Synthetic!Pass48")
                    page.get_by_role(
                        "button", name="Sign in securely", exact=True
                    ).click()
                    expect(page.locator(".auth-qr")).to_be_visible()
                    settled(page)
                    page.evaluate("t=>document.documentElement.dataset.theme=t", theme)
                    initial = page.evaluate(MEASURE)
                    # A keyboard user focuses the code and submit; record resulting native scrolling.
                    page.get_by_label("Six-digit code", exact=True).focus()
                    page.get_by_label("Six-digit code", exact=True).fill("123456")
                    page.keyboard.press("Tab")
                    settled(page)
                    focused = page.evaluate(MEASURE)
                    measurements.append(
                        {
                            "theme": theme,
                            "width": width,
                            "height": height,
                            "initial": initial,
                            "focused": focused,
                            "secondary_contrast": [
                                contrast(b["foreground"], b["background"])
                                for b in focused["secondary"]
                            ],
                        }
                    )
                    screenshots.append(
                        capture_settled_screenshot(
                            page,
                            out
                            / f"enrollment-{theme}-{width}x{height}-focused-viewport.png",
                            full_page=False,
                        )
                    )
                    if not args.baseline:
                        check(
                            f"{theme}/{width} secondary action text contrast",
                            all(
                                contrast(b["foreground"], b["background"]) >= 4.5
                                for b in focused["secondary"]
                                if not b["disabled"]
                            ),
                        )
                        check(
                            f"{theme}/{width} no card scroll area",
                            focused["cardScrollHeight"]
                            <= focused["cardClientHeight"] + 1,
                        )
                        check(
                            f"{theme}/{width} no horizontal overflow",
                            focused["scroll"] == width,
                        )
                        check(
                            f"{theme}/{width} heading remains in natural card flow",
                            focused["heading"]["top"] >= focused["card"]["top"],
                        )
                        page.locator(".auth-card h1").evaluate(
                            "e=>e.scrollIntoView({block:'center',inline:'nearest'})"
                        )
                        expect(page.locator(".auth-card h1")).to_be_in_viewport(ratio=1)
                        check(f"{theme}/{width} heading reachable", True)
                        page.locator(".auth-qr").evaluate(
                            "e=>e.scrollIntoView({block:'center',inline:'nearest'})"
                        )
                        expect(page.locator(".auth-qr")).to_be_in_viewport(ratio=1)
                        check(f"{theme}/{width} complete QR reachable", True)
                        page.get_by_role(
                            "button", name="Verify and continue", exact=True
                        ).evaluate(
                            "e=>e.scrollIntoView({block:'center',inline:'nearest'})"
                        )
                        expect(
                            page.get_by_role(
                                "button", name="Verify and continue", exact=True
                            )
                        ).to_be_in_viewport(ratio=1)
                        check(f"{theme}/{width} verification action reachable", True)
                    page.evaluate(
                        'window.scrollTo(0,0);document.querySelector(".auth-card").scrollTop=0'
                    )
                    if not args.baseline:
                        after_scroll = page.evaluate(MEASURE)
                        check(
                            f"{theme}/{width} page is sole scroll owner",
                            after_scroll["mainScroll"] == 0,
                        )
                        check(
                            f"{theme}/{width} card top visible at document start",
                            after_scroll["card"]["top"] >= 0,
                        )

                    for full in [False, True]:
                        name = f"enrollment-{theme}-{width}x{height}-" + (
                            "full.png" if full else "viewport.png"
                        )
                        screenshots.append(
                            capture_settled_screenshot(page, out / name, full_page=full)
                        )
                    if not args.baseline and width == 1366 and theme == "light":
                        page.get_by_label("Six-digit code", exact=True).fill("000000")
                        page.get_by_role(
                            "button", name="Verify and continue", exact=True
                        ).click()
                        expect(page.get_by_role("alert")).to_be_visible()
                        check(
                            "invalid synthetic code retains enrollment",
                            page.locator(".auth-qr").count() == 1,
                        )
                        page.get_by_label("Six-digit code", exact=True).fill("123456")
                        page.get_by_role(
                            "button", name="Verify and continue", exact=True
                        ).click()
                        expect(page.locator(".dashboard-kpi")).to_have_count(6)
                        check("valid synthetic enrollment continues normally", True)
                    c.close()
                    contexts.remove(c)
            if not args.baseline:
                for theme in ["light", "dark"]:
                    c = browser.new_context(
                        viewport={"width": 390, "height": 568},
                        device_scale_factor=1,
                        service_workers="block",
                    )
                    contexts.append(c)
                    c.add_init_script(ENROLLMENT_FETCH)
                    c.route("**/*", intercept)
                    page = c.new_page()
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.goto(ORIGIN + "/?mfa=1&setup-failure=1#/login")
                    page.get_by_label("Username or email", exact=True).fill(
                        "fixture.root"
                    )
                    page.get_by_label("Password", exact=True).fill("Synthetic!Pass48")
                    page.get_by_role(
                        "button", name="Sign in securely", exact=True
                    ).click()
                    expect(page.get_by_role("alert")).to_be_visible()
                    settled(page)
                    page.evaluate("t=>document.documentElement.dataset.theme=t", theme)
                    value = page.evaluate(MEASURE)
                    check(
                        theme + " setup failure retains enrollment layout",
                        page.locator(".auth-page--enrollment").count() == 1,
                    )
                    check(
                        theme + " setup failure has no internal card scroll",
                        value["cardScrollHeight"] <= value["cardClientHeight"] + 1,
                    )
                    check(
                        theme + " missing QR keeps verify disabled",
                        page.get_by_role(
                            "button", name="Verify and continue", exact=True
                        ).is_disabled(),
                    )
                    c.close()
                    contexts.remove(c)
            check("no unexpected native network", not network)
            check("no browser exceptions", not errors)
        finally:
            (out / "results.json").write_text(
                json.dumps(
                    {
                        "baseline": args.baseline,
                        "qr_payload_kind": "plain synthetic text; no otpauth URI or secret",
                        "measurements": measurements,
                        "screenshots": screenshots,
                        "checks": checks,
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
                    "nested_scroll_cases": sum(
                        r["initial"]["cardScrollHeight"]
                        > r["initial"]["cardClientHeight"] + 1
                        for r in measurements
                    ),
                    "clipped_heading_after_focus": sum(
                        r["focused"]["heading"]["top"] < r["focused"]["card"]["top"]
                        for r in measurements
                    ),
                }
            )
        )


if __name__ == "__main__":
    main()

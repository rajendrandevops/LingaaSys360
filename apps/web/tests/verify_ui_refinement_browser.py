"""Computed-style and interaction evidence; intercepted synthetic fixtures only."""

import argparse
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_search_navigation_browser import EXTRA_FETCH, FETCH, READS

ROOT = Path(__file__).resolve().parents[3]
ORIGIN = "https://refinement.test"
EXTRA = r"""
(() => {const prior=window.fetch; window.visualWrites=[];
window.fetch=async(input,init={})=>{const path=new URL(input,location.href).pathname.replace('/api/v1','');let data;
if(init.method && init.method!=='GET' && path!=='/auth/activity'){visualWrites.push(path);throw Error('No business mutation in visual fixtures')}
if(['/policies','/agent-artifacts','/admin/permissions','/admin/audit'].includes(path))data=[];
else if(path.startsWith('/governance/') && path!=='/governance/reports')data={items:[],columns:[],total:0,page:1,page_size:20,export_formats:[]};
else if(path==='/policies/directory')data={items:[],total:0,page:1,page_size:20,counts:{total:0,active:0,inactive:0}};
else if(path==='/settings/notifications/email')data={configured:false,source:'server',host:'',port:587,security_mode:'starttls',sender_address:'',sender_display_name:'',authentication_configured:false,password_configured:false,test_recipient:null,timeout_seconds:10,is_enabled:false,test_status:'not_tested',last_tested_at:null};
else if(path==='/settings/notifications')data={};
else if(path==='/settings/privacy')data={monitoring_enabled:false,screenshots_enabled:false,domains_enabled:false,usb_enabled:false,retention_days:90};
if(data!==undefined)return new Response(JSON.stringify({data}),{headers:{'Content-Type':'application/json'}});return prior(input,init)};})();
"""
BUILD_TOAST = r"""
const fs=require('fs'),path=require('path'),root=process.argv[1],out=process.argv[2];
const src=n=>JSON.stringify(path.join(root,'apps/web/src',n));
const entry=`import React from 'react';import{createRoot}from'react-dom/client';import{ToastProvider,useToast}from ${src('components/Toast.tsx')};
${['styles.css','dark.css','components/operations.css','product.css','enterprise.css'].map(n=>'import '+src(n)+';').join('\n')}
function Demo(){const notify=useToast();return <main className="ops"><h1>Synthetic notification fixture</h1><button onClick={()=>notify('Synthetic notice: saved fixture only')}>Show success</button><button onClick={()=>notify('Synthetic notice: rejected fixture only','error')}>Show error</button><button onClick={()=>notify('Synthetic long identifier: '+ 'SYNTHETICKEY'.repeat(24))}>Show long</button><label>Outside input<input/></label></main>}
createRoot(document.getElementById('root')).render(<div className="app-shell"><ToastProvider><Demo/></ToastProvider></div>);`;
require(path.join(root,'node_modules/esbuild')).build({stdin:{contents:entry,resolveDir:root,loader:'tsx'},bundle:true,format:'iife',jsx:'automatic',outfile:path.join(out,'toast.js')}).catch(e=>{console.error(e.message);process.exit(1)});
"""


def contrast(fg, bg):
    def rgb(value):
        return [float(v) for v in re.findall(r"[\d.]+", value)[:4]]

    fore, back = rgb(fg), rgb(bg)
    alpha = fore[3] if len(fore) == 4 else 1
    fore = [fore[i] * alpha + back[i] * (1 - alpha) for i in range(3)]

    def lum(values):
        values = [v / 255 for v in values[:3]]
        return sum(
            (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) * w
            for v, w in zip(values, [0.2126, 0.7152, 0.0722])
        )

    a, b = sorted([lum(fore), lum(back)])
    return (b + 0.05) / (a + 0.05)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--audit", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    assets = args.assets.resolve()
    assert ROOT not in out.parents and ROOT not in assets.parents
    out.mkdir(parents=True, exist_ok=False)
    subprocess.run(
        ["node", "-e", BUILD_TOAST, str(args.workspace.resolve()), str(out)],
        check=True,
        capture_output=True,
        timeout=60,
    )
    checks, facts, errors = [], [], []

    def check(name, value):
        checks.append({"check": name, "passed": bool(value)})
        (out / "progress.json").write_text(
            json.dumps({"checks": checks, "facts": facts, "errors": errors}, indent=2),
            encoding="utf-8",
        )
        if not args.baseline:
            assert value, name

    def route(r):
        u = urlparse(r.request.url)
        assert r.request.url.startswith(ORIGIN + "/"), r.request.url
        if u.path == "/__toast":
            r.fulfill(
                content_type="text/html",
                body='<html><head><link rel="stylesheet" href="/toast.css"></head><body><div id="root"></div><script src="/toast.js"></script></body></html>',
            )
        else:
            file = (
                (out / u.path.lstrip("/"))
                if u.path in ["/toast.js", "/toast.css"]
                else (assets / (unquote(u.path).lstrip("/") or "index.html")).resolve()
            )
            assert file.is_file()
            r.fulfill(path=file)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            channel="chrome", headless=True, args=["--disable-gpu"]
        )
        for theme in ["light", "dark"]:
            for width in [320, 390, 768, 1024, 1440]:
                tag = f"{theme}-{width}"
                c = browser.new_context(
                    viewport={"width": width, "height": 1000}, service_workers="block"
                )
                c.add_init_script(
                    f"document.addEventListener('DOMContentLoaded',()=>document.documentElement.dataset.theme='{theme}')"
                )
                c.route("**/*", route)
                page = c.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.clock.install()
                page.goto(ORIGIN + "/__toast")
                page.get_by_role("button", name="Show success", exact=True).click()
                symbol = page.locator(".toast__symbol")
                expect(symbol).to_have_count(1)
                colors = symbol.evaluate(
                    "e=>({foreground:getComputedStyle(e).color,background:getComputedStyle(e).backgroundColor})"
                )
                ratio = contrast(colors["foreground"], colors["background"])
                facts.append({"case": tag, "success_symbol": colors, "ratio": ratio})
                check(tag + " success glyph contrast", ratio >= 4.5)
                dismiss = page.get_by_role(
                    "button", name="Dismiss notification", exact=True
                )
                check(
                    tag + " dismiss target",
                    dismiss.evaluate(
                        "e=>e.getBoundingClientRect().width>=24&&e.getBoundingClientRect().height>=24"
                    ),
                )
                if width in [390, 1440]:
                    page.screenshot(
                        path=str(out / f"toast-{tag}.png"),
                        full_page=True,
                        animations="disabled",
                    )
                dismiss.focus()
                page.clock.run_for(5000)
                check(
                    tag + " focused toast remains", page.locator(".toast").count() == 1
                )
                if page.locator(".toast").count():
                    expect(dismiss).to_be_focused()
                    page.get_by_label("Outside input").focus()
                    page.clock.run_for(4600)
                check(
                    tag + " unfocused toast expires",
                    page.locator(".toast").count() == 0,
                )
                page.get_by_role("button", name="Show error", exact=True).click()
                colors = page.locator(".toast__symbol").evaluate(
                    "e=>({foreground:getComputedStyle(e).color,background:getComputedStyle(e).backgroundColor})"
                )
                ratio = contrast(colors["foreground"], colors["background"])
                facts.append({"case": tag, "error_symbol": colors, "ratio": ratio})
                check(tag + " error glyph contrast", ratio >= 4.5)
                page.locator(".toast").hover()
                page.clock.run_for(5000)
                check(
                    tag + " pointer reading pauses expiry",
                    page.locator(".toast").count() == 1,
                )
                if page.locator(".toast").count():
                    page.get_by_role(
                        "button", name="Dismiss notification", exact=True
                    ).click()
                page.get_by_role("button", name="Show long", exact=True).click()
                expect(page.locator(".toast")).to_have_count(1)
                check(
                    tag + " long notice fits",
                    page.locator(".toast").evaluate("e=>e.scrollWidth<=e.clientWidth")
                    and page.get_by_role(
                        "button", name="Dismiss notification", exact=True
                    ).evaluate("e=>e.getBoundingClientRect().right<=innerWidth"),
                )
                if width in [390, 1440]:
                    page.screenshot(
                        path=str(out / f"toast-long-{tag}.png"),
                        full_page=True,
                        animations="disabled",
                    )
                c.close()

        routes = (
            [
                "dashboard",
                "departments",
                "departments?department=dep-0&section=employees",
                "employees",
                "employees/employee-0/overview?department=dep-0",
                "devices",
                "devices?status=unassigned",
                "activity",
                "screenshots",
                "apps-urls",
                "usb-events",
                "attendance",
                "productivity",
                "live-view",
                "alerts",
                "policies",
                "reports",
                "user-management",
                "roles-permissions",
                "audit-logs",
                "agent-management",
                "settings?section=organization",
                "settings?section=security",
                "settings?section=notifications",
                "settings?section=retention",
                "account",
            ]
            if args.audit
            else ["devices"]
        )
        for theme in ["light", "dark"]:
            for width in [320, 390, 768, 1024, 1440]:
                for destination in routes:
                    c = browser.new_context(
                        viewport={"width": width, "height": 1000},
                        service_workers="block",
                    )
                    c.add_init_script(
                        FETCH
                        + EXTRA_FETCH
                        + READS
                        + EXTRA
                        + f"localStorage.setItem('lingaasys-theme','{theme}');"
                    )
                    c.route("**/*", route)
                    page = c.new_page()
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.goto(ORIGIN + "/?session=1#/" + destination)
                    expect(page.locator("#main-content h1")).to_be_visible()
                    page.wait_for_timeout(450)
                    tag = f"{destination}-{theme}-{width}"
                    check(
                        tag + " fits",
                        page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth"
                        ),
                    )
                    check(
                        tag + " one main heading",
                        page.locator("#main-content h1").count() == 1,
                    )
                    if destination == "settings?section=organization":
                        check(
                            tag + " logo has a level-two heading",
                            page.locator(".organization-logo-form h2").count() == 1,
                        )
                        if width in [390, 1440]:
                            page.locator(".organization-logo-form").screenshot(
                                path=str(out / f"logo-heading-{theme}-{width}.png"),
                                animations="disabled",
                            )
                    check(
                        tag + " no nested interactive markup",
                        page.locator("a a,a button,button a,button button").count()
                        == 0,
                    )
                    check(
                        tag + " no business writes",
                        page.evaluate("visualWrites.length===0"),
                    )
                    placeholders = page.locator("input[placeholder]").evaluate_all(
                        "nodes=>nodes.filter(e=>e.getClientRects().length && !e.disabled).map(e=>({label:e.getAttribute('aria-label')||e.id,foreground:getComputedStyle(e,'::placeholder').color,background:getComputedStyle(e).backgroundColor}))"
                    )
                    for row in placeholders:
                        if row["background"] != "rgba(0, 0, 0, 0)":
                            ratio = contrast(row["foreground"], row["background"])
                            facts.append(
                                {"case": tag, "placeholder": row, "ratio": ratio}
                            )
                            check(tag + " placeholder " + row["label"], ratio >= 4.5)
                    if width in [390, 1440] and destination == "devices":
                        page.screenshot(
                            path=str(out / f"forms-{theme}-{width}.png"),
                            full_page=True,
                            animations="disabled",
                        )
                    facts.append(
                        {
                            "case": tag,
                            "headings": page.locator("h1,h2,h3").evaluate_all(
                                "nodes=>nodes.map(e=>({level:Number(e.tagName.slice(1)),text:e.textContent.trim()}))"
                            ),
                            "unhandled_fixture": page.evaluate("fixture.unknown"),
                        }
                    )
                    c.close()

        for theme in ["light", "dark"]:
            for motion in ["no-preference", "reduce"]:
                c = browser.new_context(
                    viewport={"width": 390, "height": 900},
                    service_workers="block",
                    reduced_motion=motion,
                )
                c.add_init_script(
                    FETCH + f"localStorage.setItem('lingaasys-theme','{theme}');"
                )
                c.route("**/*", route)
                page = c.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(ORIGIN + "/#/login")
                field = page.get_by_role(
                    "textbox", name="Username or email", exact=True
                )
                expect(field).to_be_visible()
                field.focus()
                row = field.evaluate(
                    "e=>{const s=getComputedStyle(e);return {outline:s.outlineColor,border:s.borderTopColor,background:s.backgroundImage,width:s.outlineWidth}}"
                )
                stops = re.findall(r"rgb\([^)]*\)", row["background"]) or [
                    "rgb(255,255,255)"
                ]
                ratio = min(contrast(row["outline"], stop) for stop in stops)
                facts.append(
                    {"case": theme + " auth focus", "styles": row, "ratio": ratio}
                )
                check(theme + " auth focus contrast", ratio >= 3)
                check(
                    theme + " auth control border contrast",
                    min(contrast(row["border"], stop) for stop in stops) >= 3,
                )
                float_node = page.locator(".auth-ambient span").first
                a = float_node.evaluate("e=>getComputedStyle(e).transform")
                page.wait_for_timeout(180)
                b = float_node.evaluate("e=>getComputedStyle(e).transform")
                check(
                    theme + " " + motion + " floating behavior",
                    a != b
                    if motion == "no-preference"
                    else float_node.evaluate(
                        "e=>getComputedStyle(e).animationName==='none'"
                    ),
                )
                if motion == "no-preference":
                    page.screenshot(
                        path=str(out / f"login-{theme}.png"),
                        full_page=True,
                        animations="disabled",
                    )
                c.close()
        browser.close()
    check("no page errors", not errors)
    (out / "results.json").write_text(
        json.dumps(
            {
                "checks": checks,
                "facts": facts,
                "errors": errors,
                "synthetic_only": True,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{sum(x['passed'] for x in checks)}/{len(checks)} UI checks passed")


if __name__ == "__main__":
    main()

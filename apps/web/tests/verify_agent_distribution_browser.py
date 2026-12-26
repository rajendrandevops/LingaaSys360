"""Actual portal download presentation; inert bytes, no installer or enrollment."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_device_alignment_browser import BUILD as DEVICE_BUILD
from verify_initial_loading_browser import BUILD, FETCH, ORIGIN, ROOT
from verify_responsive_workspace_browser import CSS_FILES

CONTENT = b"SYNTHETIC DOWNLOAD FIXTURE - NOT AN INSTALLER"
FIXTURE = r"""
const previous=window.fetch; window.distributionWrites=[];
window.fetch=async(input,init={})=>{
 const path=new URL(input,location.href).pathname.replace('/api/v1','');
 if(path==='/agent-artifacts')return new Response(JSON.stringify({data:[{
 id:'synthetic-only',platform:'windows',architecture:'x64',version:'SYNTHETIC-TEST',
 filename:'SYNTHETIC-NOT-AN-INSTALLER.bin',size:__SIZE__,sha256:__DIGEST__,status:'published',
 published_at:'2026-11-14T00:00:00Z'}]}),{headers:{'Content-Type':'application/json'}});
 if(path==='/agent-artifacts/synthetic-only/download')return new Response('SYNTHETIC DOWNLOAD FIXTURE - NOT AN INSTALLER',{
 headers:{'Content-Disposition':"attachment; filename*=UTF-8''SYNTHETIC-NOT-AN-INSTALLER.bin"}});
 if((init.method||'GET')!=='GET'&&path!=='/auth/activity')window.distributionWrites.push(path);
 return previous(input,init);
};
""".replace("__SIZE__", str(len(CONTENT))).replace(
    "__DIGEST__", json.dumps(hashlib.sha256(CONTENT).hexdigest())
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    assert out != ROOT and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=False)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(out), "", "false"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=60,
    )
    css = "\n".join(
        (ROOT / "apps/web/src" / name).read_text(encoding="utf-8-sig")
        for name in CSS_FILES
    )
    document = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
        + css
        + '</style><div id="root"></div><script>'
        + (out / "fixture.js").read_text(encoding="utf-8")
        + "</script></html>"
    )
    checks, errors, network = [], [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            for theme in ("light", "dark"):
                for width in (320, 390, 768, 1440):
                    context = browser.new_context(
                        viewport={"width": width, "height": 900},
                        service_workers="block",
                        accept_downloads=True,
                    )
                    context.add_init_script(
                        FETCH
                        + FIXTURE
                        + f"localStorage.setItem('lingaasys-theme',{json.dumps(theme)});"
                    )

                    def intercept(route):
                        if route.request.resource_type == "document":
                            route.fulfill(content_type="text/html", body=document)
                        elif route.request.url.endswith(
                            "/brand/lingaasys-infinity.png"
                        ):
                            route.fulfill(
                                content_type="image/png",
                                body=(
                                    ROOT
                                    / "apps/web/public/brand/lingaasys-infinity.png"
                                ).read_bytes(),
                            )
                        else:
                            network.append(route.request.url)
                            route.abort()

                    context.route("**/*", intercept)
                    page = context.new_page()
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(ORIGIN + "/?session=1#/agent-management")
                    panel = page.get_by_role("region", name="Windows Agent releases")
                    expect(
                        panel.get_by_role("heading", name="Downloads", exact=True)
                    ).to_be_visible()
                    expect(
                        panel.get_by_text(f"{len(CONTENT)} bytes", exact=True)
                    ).to_be_visible()
                    expect(
                        panel.get_by_text(
                            "Not attested by the release catalog", exact=True
                        )
                    ).to_be_visible()
                    expect(
                        panel.get_by_text(
                            "Supported Windows versions: not qualified", exact=True
                        )
                    ).to_be_visible()
                    page.evaluate(
                        "async()=>{window.scrollTo(0,0);await document.fonts.ready;document.getAnimations().filter(a=>a.effect?.getComputedTiming().iterations!==Infinity).forEach(a=>a.finish());await new Promise(requestAnimationFrame)}"
                    )
                    page.screenshot(
                        path=str(out / f"downloads-{theme}-{width}.png"), full_page=True
                    )
                    with page.expect_download() as download:
                        panel.get_by_role(
                            "button", name="Download Windows Agent", exact=True
                        ).click()
                    actual = download.value
                    saved = out / f"fixture-{theme}-{width}.bin"
                    actual.save_as(saved)
                    assert actual.suggested_filename == "SYNTHETIC-NOT-AN-INSTALLER.bin"
                    assert saved.read_bytes() == CONTENT
                    page.evaluate(
                        "async()=>{await document.fonts.ready;document.getAnimations().filter(a=>a.effect?.getComputedTiming().iterations!==Infinity).forEach(a=>a.finish());await new Promise(requestAnimationFrame)}"
                    )
                    assert page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth+1"
                    )
                    assert page.evaluate("distributionWrites.length===0")
                    checks.append(
                        {
                            "theme": theme,
                            "width": width,
                            "download_sha256": hashlib.sha256(
                                saved.read_bytes()
                            ).hexdigest(),
                            "passed": True,
                        }
                    )
                    context.close()
            device_out = out / "device-fixture"
            device_out.mkdir()
            subprocess.run(
                ["node", "-e", DEVICE_BUILD, str(ROOT), str(device_out), ""],
                cwd=ROOT,
                check=True,
                capture_output=True,
                timeout=60,
            )
            for theme in ("light", "dark"):
                for width in (320, 390, 768, 1440):
                    context = browser.new_context(
                        viewport={"width": width, "height": 900},
                        service_workers="block",
                    )
                    context.route(
                        "**/*",
                        lambda route: (
                            network.append(route.request.url),
                            route.abort(),
                        ),
                    )
                    page = context.new_page()
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.set_content(
                        '<!doctype html><html lang="en" data-theme="'
                        + theme
                        + '"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
                        + css
                        + '</style><main class="page product-page" id="root"></main></html>'
                    )
                    page.evaluate(
                        "()=>{window.content='short';window.state='normal';window.detailState='normal';window.readOnly=false;location.hash='#/devices'}"
                    )
                    page.add_script_tag(path=str(device_out / "fixture.js"))
                    page.get_by_role("button", name="Assign", exact=True).click()
                    dialog = page.get_by_role("dialog", name="Assign Managed Device")
                    dialog.locator("#device-assignment-department").select_option("dep")
                    expect(
                        dialog.locator(
                            '#device-assignment-employee option[value="employee"]'
                        )
                    ).to_have_count(1)
                    dialog.locator("#device-assignment-employee").select_option(
                        "employee"
                    )
                    expect(
                        dialog.get_by_text("Employee category", exact=True)
                    ).to_be_visible()
                    expect(
                        dialog.get_by_text(
                            "Not provided by the employee directory", exact=True
                        )
                    ).to_be_visible()
                    confirmation = dialog.get_by_role("checkbox")
                    expect(confirmation).not_to_be_checked()
                    save = dialog.get_by_role(
                        "button", name="Assign Device", exact=True
                    )
                    expect(save).to_be_disabled()
                    confirmation.check()
                    expect(save).to_be_enabled()
                    assert dialog.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
                    page.screenshot(
                        path=str(out / f"assignment-{theme}-{width}.png"),
                        full_page=True,
                    )
                    page.keyboard.press("Escape")
                    assert page.evaluate("fixtureCalls.length===0")
                    checks.append(
                        {
                            "theme": theme,
                            "width": width,
                            "assignment_confirmation_no_write": True,
                        }
                    )
                    context.close()
            assert not errors and not network, (errors, network)
            (out / "results.json").write_text(
                json.dumps(
                    {"cases": checks, "errors": errors, "network": network}, indent=2
                )
            )
            print(
                json.dumps(
                    {"passed_cases": len(checks), "bytes_are_inert_test_fixture": True}
                )
            )
        finally:
            browser.close()


if __name__ == "__main__":
    main()

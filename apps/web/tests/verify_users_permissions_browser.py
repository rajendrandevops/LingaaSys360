"""Actual Users controls with source-derived synthetic role profiles; no mutations."""

import argparse
import json
import subprocess
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from verify_administration_dialog_browser import BUILD, ROOT
from verify_responsive_workspace_browser import CSS_FILES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--roles", type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    if out == ROOT or ROOT in out.parents:
        parser.error("Use external output")
    out.mkdir(parents=True, exist_ok=True)
    profiles = [json.loads(p.read_text()) for p in sorted(args.roles.glob("*.json"))]
    assert len(profiles) == 6
    profiles += [
        {
            "role": "Administrator label with view-only permissions",
            "display_roles": ["Administrator"],
            "is_super_admin": False,
            "permissions": ["users:view"],
        },
        {
            "role": "Auditor label with administrator permissions",
            "display_roles": ["Auditor / Read Only"],
            "is_super_admin": False,
            "permissions": [
                "users:view",
                "users:edit",
                "users:administer",
                "users:delete",
            ],
        },
        {
            "role": "Custom administer-only",
            "is_super_admin": False,
            "permissions": ["users:view", "users:administer"],
        },
    ]
    checks = []
    records = []
    errors = []
    network = []

    def check(case, value):
        checks.append({"case": case, "passed": bool(value)})
        if not value:
            raise AssertionError(case)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            for index, profile in enumerate(profiles):

                def can(key, role=profile):
                    return role["is_super_admin"] or key in role["permissions"]

                actor = {
                    "id": "synthetic-actor",
                    "username": "fixture.actor",
                    "display_name": "Synthetic Actor",
                    "roles": profile.get("display_roles", [profile["role"]]),
                    "is_super_admin": profile["is_super_admin"],
                    "permissions": profile["permissions"],
                }
                build = BUILD.replace(
                    "const user={id:'synthetic-root',username:'fixture.root',display_name:'Synthetic Root',is_super_admin:true,permissions:[]};",
                    "const user=" + json.dumps(actor) + ";",
                )
                old = "adminUserDirectory:async()=>({items:users,total:users.length,page:1,page_size:20}),"
                new = (
                    "adminUserDirectory:async()=>{if(!"
                    + str(can("users:view")).lower()
                    + ')throw new Error("Synthetic permission denied");return {items:users,total:users.length,page:1,page_size:20}},'
                )
                assert old in build
                build = build.replace(old, new)
                folder = out / str(index)
                folder.mkdir(exist_ok=True)
                subprocess.run(
                    ["node", "-e", build, str(ROOT), str(folder), ""],
                    cwd=ROOT,
                    check=True,
                    capture_output=True,
                    timeout=45,
                )
                css = "\n".join(
                    (ROOT / "apps/web/src" / f).read_text(encoding="utf-8-sig")
                    for f in CSS_FILES
                )
                html = (
                    '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
                    + css
                    + '</style><div id="root"></div><script>'
                    + (folder / "fixture.js").read_text(encoding="utf-8")
                    + "</script></html>"
                )
                c = browser.new_context(
                    viewport={"width": 1440, "height": 1000}, service_workers="block"
                )
                c.route("**/*", lambda r: (network.append(r.request.url), r.abort()))
                page = c.new_page()
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_content(html)
                if profile["is_super_admin"]:
                    expect(page.locator(".ops-action-menu > summary")).to_be_visible()
                    page.locator(".ops-action-menu > summary").click()
                if can("users:view"):
                    expect(
                        page.get_by_role("button", name="View / Edit", exact=True)
                        if profile["is_super_admin"]
                        else page.get_by_text("Synthetic Operator", exact=True).first
                    ).to_be_visible()
                else:
                    expect(page.get_by_role("alert")).to_be_visible()
                expected = {
                    "Create User": can("users:create")
                    and can("users:administer")
                    and can("roles:view"),
                    "View / Edit": can("users:view") and profile["is_super_admin"],
                    "Disable": can("users:view") and profile["is_super_admin"],
                    "Reset Password": can("users:view") and profile["is_super_admin"],
                    "Reset 2FA": can("users:view") and profile["is_super_admin"],
                    "Disable factor": can("users:view") and profile["is_super_admin"],
                    "Force Password Change": can("users:view")
                    and profile["is_super_admin"],
                    "Delete": can("users:view") and profile["is_super_admin"],
                    "Department Access": bool(profile["is_super_admin"]),
                    "View Activity": bool(profile["is_super_admin"]),
                }
                observed = {}
                for name, allowed in expected.items():
                    visible = (
                        page.get_by_role("button", name=name, exact=True).count() > 0
                    )
                    observed[name] = visible
                    check(profile["role"] + "/" + name, visible == allowed)
                check(
                    profile["role"] + " no mutation invoked",
                    page.evaluate("fixtureCalls.length") == 0,
                )
                records.append(
                    {
                        "role": profile["role"],
                        "is_super_admin": profile["is_super_admin"],
                        "permissions": profile["permissions"],
                        "controls": observed,
                    }
                )
                c.close()
            check("no native network", not network)
            check("no browser exceptions", not errors)
        finally:
            (out / "results.json").write_text(
                json.dumps(
                    {
                        "checks": checks,
                        "roles": records,
                        "errors": errors,
                        "network": network,
                        "browser": browser.version,
                        "scope": "component rendering; no live account, normal DB, security mutation or App route bypass test",
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            browser.close()
    print(
        json.dumps(
            {
                "passed": sum(c["passed"] for c in checks),
                "failed": sum(not c["passed"] for c in checks),
                "profiles": len(records),
            }
        )
    )


if __name__ == "__main__":
    main()

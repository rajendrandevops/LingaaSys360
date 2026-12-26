"""Actual App routes against real in-memory FastAPI; no live staging connection.

Successful API JSON is always from the real ASGI app. Only an explicit failure
probe injects a 503. This does not qualify cookies/TLS/PostgreSQL/native Windows.
"""

import argparse
import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

import pytest
from playwright.sync_api import expect, sync_playwright
from verify_agent_core_integration import (
    BUILD,
    CSS_FILES,
    ROOT,
    AgentServiceRuntime,
    backend_fixtures,
    core_fixture,
)

ORIGIN = "https://stabilization.test"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--built-assets",
        type=Path,
        help="Use a verified external Vite production output",
    )
    args = parser.parse_args()
    out = args.output.resolve()
    if out == ROOT or ROOT in out.parents:
        raise ValueError("Use a new external output directory")
    out.mkdir(parents=True, exist_ok=False)
    if args.built_assets:
        built = args.built_assets.resolve()
        assert built != ROOT and ROOT not in built.parents
        document = (built / "index.html").read_text(encoding="utf-8")
    else:
        subprocess.run(
            ["node", "-e", BUILD, str(ROOT), str(out), "", "false"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            timeout=90,
        )
        document = (
            '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
            + "\n".join(
                (ROOT / "apps/web/src" / name).read_text(encoding="utf-8-sig")
                for name in CSS_FILES
            )
            + '</style><div id="root"></div><script>'
            + (out / "fixture.js").read_text()
            + "</script></html>"
        )
    routes = re.findall(
        r"^  '?([a-z-]+)'?: \{\s+label: '([^']+)'",
        (ROOT / "apps/web/src/navigation.ts").read_text(),
        re.MULTILINE,
    )
    assert len(routes) == 20
    fixture = backend_fixtures.api.__wrapped__()
    api = next(fixture)
    patch = pytest.MonkeyPatch()
    checks, requests, errors = [], [], []
    failure = [False]
    injected_failure = [False]
    console_errors = []
    try:
        authenticated = backend_fixtures.authenticated.__wrapped__(api)
        with tempfile.TemporaryDirectory(dir=out, prefix="synthetic-agent-") as folder:
            core = core_fixture(authenticated, Path(folder), patch)
            client, authorization = core["client"], core["headers"]
            runtime = AgentServiceRuntime(
                config=core["config"],
                state=core["state"].load(),
                state_store=core["state"],
                credential_store=core["credentials"],
                transport_factory=lambda: core["transport"],
                logger=lambda _: None,
                sleeper=lambda _: None,
            )
            assert runtime.run_once()
            with (
                ThreadPoolExecutor(max_workers=1) as executor,
                sync_playwright() as playwright,
            ):
                browser = playwright.chromium.launch(channel="chrome", headless=True)
                context = browser.new_context(
                    viewport={"width": 1440, "height": 1000},
                    service_workers="block",
                    reduced_motion="reduce",
                )

                def intercept(route):
                    request = route.request
                    parsed = urlparse(request.url)
                    if parsed.path.startswith("/api/v1/"):
                        if failure[0] and parsed.path.startswith("/api/v1/departments"):
                            injected_failure[0] = True
                            route.fulfill(
                                status=503,
                                content_type="application/json",
                                body=json.dumps(
                                    {
                                        "error": {
                                            "code": "synthetic_failure",
                                            "message": "Synthetic unavailable response for error-state qualification.",
                                        }
                                    }
                                ),
                            )
                            return
                        response = executor.submit(
                            client.request,
                            request.method,
                            parsed.path + ("?" + parsed.query if parsed.query else ""),
                            headers={
                                **authorization,
                                "Content-Type": "application/json",
                                "Origin": ORIGIN,
                                "X-LingaaSys-Request": "browser",
                            },
                            content=request.post_data_buffer,
                        ).result(timeout=30)
                        requests.append(
                            {
                                "method": request.method,
                                "path": parsed.path,
                                "status": response.status_code,
                            }
                        )
                        route.fulfill(
                            status=response.status_code,
                            headers={
                                k: v
                                for k, v in response.headers.items()
                                if k.lower()
                                not in {
                                    "content-length",
                                    "content-encoding",
                                    "set-cookie",
                                }
                            },
                            body=response.content,
                        )
                    elif request.resource_type == "document":
                        route.fulfill(content_type="text/html", body=document)
                    else:
                        public = (
                            args.built_assets.resolve()
                            if args.built_assets
                            else ROOT / "apps/web/public"
                        )
                        path = (public / parsed.path.lstrip("/")).resolve()
                        if (
                            public in path.parents
                            and path.is_file()
                            and path.suffix in {".png", ".svg", ".js", ".css", ".woff2"}
                        ):
                            route.fulfill(path=path)
                        else:
                            route.abort()

                context.route("**/*", intercept)
                page = context.new_page()
                page.on(
                    "pageerror", lambda _: errors.append("unhandled_browser_exception")
                )
                page.on(
                    "console",
                    lambda message: (
                        console_errors.append("unexpected_console_error")
                        if message.type == "error"
                        and not (injected_failure[0] and "503" in message.text)
                        else None
                    ),
                )
                page.set_default_timeout(15000)
                for route, label in routes:
                    page.goto(ORIGIN + "/#/" + route)
                    main = page.locator("#main-content")
                    expect(main).to_be_visible()
                    expect(main.get_by_role("heading").first).to_be_visible()
                    expect(
                        main.get_by_role("region", name="Loading page", exact=True)
                    ).to_have_count(0)
                    page.wait_for_timeout(180)
                    text = main.inner_text()
                    assert len(text.strip()) > 30, route
                    assert not errors, route
                    metrics = page.evaluate(
                        "({width:innerWidth,document:document.documentElement.scrollWidth})"
                    )
                    checks.append(
                        {
                            "route": route,
                            "label": label,
                            "body_chars": len(text),
                            "dimensions": metrics,
                            "rendered": True,
                        }
                    )
                    if route in {
                        "dashboard",
                        "agent-management",
                        "settings",
                        "devices",
                    }:
                        page.screenshot(
                            path=str(out / (route + ".png")), full_page=True
                        )
                failure[0] = True
                page.goto(ORIGIN + "/#/departments")
                expect(
                    page.get_by_text(
                        "The service is temporarily unavailable. Please try again shortly."
                    ).first
                ).to_be_visible()
                checks.append({"route": "departments", "injected_error_visible": True})
                failure[0] = False
                page.reload()
                expect(
                    page.get_by_role("button", name="Add Department", exact=True)
                ).to_be_visible()
                # Real synthetic Department writes, not fixture success JSON.
                page.get_by_role("button", name="Add Department", exact=True).click()
                dialog = page.get_by_role("dialog", name="Add department", exact=True)
                dialog.get_by_label("Department name", exact=False).fill(
                    "Stabilization Synthetic Department"
                )
                dialog.get_by_role("button", name="Add Department", exact=True).click()
                expect(dialog).not_to_be_visible()
                row = page.locator("table tbody tr").filter(
                    has_text="Stabilization Synthetic Department"
                )
                expect(row).to_have_count(1)
                records = executor.submit(
                    client.get, "/api/v1/departments", headers=authorization
                ).result(timeout=30)
                assert records.status_code == 200
                created = next(
                    item
                    for item in records.json()["data"]
                    if item["name"] == "Stabilization Synthetic Department"
                )
                checks.append(
                    {"workflow": "department-create", "persisted_by_real_api": True}
                )
                row.get_by_role("button", name="Edit", exact=True).click()
                dialog = page.get_by_role("dialog", name="Edit department", exact=True)
                dialog.get_by_label("Description (optional)").fill(
                    "Synthetic persisted edit"
                )
                dialog.get_by_role("button", name="Save Changes", exact=True).click()
                expect(dialog).not_to_be_visible()
                records = executor.submit(
                    client.get, "/api/v1/departments", headers=authorization
                ).result(timeout=30)
                assert (
                    next(
                        item
                        for item in records.json()["data"]
                        if item["id"] == created["id"]
                    )["description"]
                    == "Synthetic persisted edit"
                )
                checks.append(
                    {"workflow": "department-edit", "persisted_by_real_api": True}
                )
                row.get_by_role("button", name="Delete", exact=True).click()
                dialog = page.get_by_role(
                    "dialog", name="Confirm department deletion", exact=True
                )
                dialog.get_by_role(
                    "button", name="Delete Department", exact=True
                ).click()
                expect(dialog).not_to_be_visible()
                records = executor.submit(
                    client.get, "/api/v1/departments", headers=authorization
                ).result(timeout=30)
                assert not any(
                    item["id"] == created["id"] for item in records.json()["data"]
                )
                checks.append(
                    {"workflow": "department-delete", "persisted_by_real_api": True}
                )
                assert not errors
                assert not console_errors
                assert all(item["status"] < 400 for item in requests)
                version = browser.version
                browser.close()
            (out / "results.json").write_text(
                json.dumps(
                    {
                        "checks": checks,
                        "requests": requests,
                        "browser_errors": errors,
                        "unexpected_console_errors": console_errors,
                        "expected_failure_probe": injected_failure[0],
                        "browser": version,
                        "successful_responses": "real in-memory ASGI app",
                        "failure_probe": "explicit synthetic 503 only",
                        "database": "memory SQLite",
                        "transport": "ASGI relay; no real TLS/cookies/server",
                        "native_service": False,
                        "production_vite_assets": bool(args.built_assets),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(
                f"{len(checks)} actual-API route/error checks passed; no browser exceptions"
            )
    finally:
        patch.undo()
        try:
            next(fixture)
        except StopIteration:
            pass


if __name__ == "__main__":
    main()

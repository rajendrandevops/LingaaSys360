"""Real React -> real ASGI API -> memory DB, with real agent enrollment/heartbeats.

No API success responses are fabricated. OS inventory is synthetic, transport
is in-process, and service runtime is NOT a registered Windows service.
"""

# ruff: noqa: I001 (guarded fixture bootstrap before application imports)
import argparse
import json
import sys
import tempfile
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from verify_premium_integration import ROOT, backend_fixtures

import pytest
from agent_core_helpers import core_fixture
from app.core.config import get_settings
from app.domains.devices import service
from lingaasys_agent.service_runtime import AgentServiceRuntime
from playwright.sync_api import expect, sync_playwright
from verify_initial_loading_browser import BUILD
from verify_responsive_workspace_browser import CSS_FILES
import subprocess

ORIGIN = "https://core-ui.test"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--before", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    assert ROOT not in out.parents and out != ROOT
    out.mkdir(parents=True, exist_ok=False)
    subprocess.run(
        ["node", "-e", BUILD, str(ROOT), str(out), str(args.before or ""), "false"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=60,
    )
    css = []
    for rel in CSS_FILES:
        original = args.before / "apps/web/src" / rel if args.before else None
        css.append(
            (
                original
                if original and original.exists()
                else ROOT / "apps/web/src" / rel
            ).read_text(encoding="utf-8-sig")
        )
    document = (
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>'
        + "\n".join(css)
        + '</style><div id="root"></div><script>'
        + (out / "fixture.js").read_text(encoding="utf-8")
        + "</script></html>"
    )
    fixture = backend_fixtures.api.__wrapped__()
    api = next(fixture)
    patch = pytest.MonkeyPatch()
    checks, requests, errors = [], [], []
    try:
        authenticated = backend_fixtures.authenticated.__wrapped__(api)
        with tempfile.TemporaryDirectory(
            dir=out, prefix="synthetic-state-"
        ) as state_path:
            core = core_fixture(authenticated, Path(state_path), patch)
            client, headers = core["client"], core["headers"]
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
            device_id, employee_id = core["device_id"], core["employee"]["id"]
            checks.append(
                "Actual agent enrollment and service-runtime heartbeat accepted by real API"
            )

            class Clock:
                offset = 0

                @classmethod
                def now(cls, tz=None):
                    return datetime.now(tz or UTC) + timedelta(seconds=cls.offset)

            patch.setattr(service, "datetime", Clock)
            with ThreadPoolExecutor(max_workers=1) as executor, sync_playwright() as p:
                browser = p.chromium.launch(channel="chrome", headless=True)
                try:
                    context = browser.new_context(
                        viewport={"width": 1440, "height": 1000},
                        service_workers="block",
                    )

                    def intercept(route):
                        request = route.request
                        parsed = urlparse(request.url)
                        if parsed.path.startswith("/api/v1/"):
                            response = executor.submit(
                                client.request,
                                request.method,
                                parsed.path
                                + ("?" + parsed.query if parsed.query else ""),
                                headers={
                                    **headers,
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
                        elif parsed.path in {
                            "/brand/lingaasys360-logo.png",
                            "/brand/lingaasys-infinity.png",
                        }:
                            route.fulfill(
                                content_type="image/png",
                                body=(
                                    ROOT
                                    / "apps/web/public/brand"
                                    / parsed.path.rsplit("/", 1)[-1]
                                ).read_bytes(),
                            )
                        else:
                            route.abort()

                    context.route("**/*", intercept)
                    page = context.new_page()
                    page.on("pageerror", lambda _: errors.append("page_error"))
                    page.goto(ORIGIN + "/#/devices")
                    row = page.locator(".devices-table tbody tr").filter(
                        has_text="Synthetic Core Endpoint"
                    )
                    expect(row).to_have_count(1)
                    expect(row).to_contain_text("Online")
                    expect(row).to_contain_text(device_id)
                    expect(row).to_contain_text(core["state"].load().device_uid)
                    page.screenshot(
                        path=str(out / "inventory-online.png"), full_page=True
                    )
                    checks.append(
                        "Real Device Inventory renders actual API device online"
                    )
                    row.get_by_role(
                        "link",
                        name="Open endpoint details for Synthetic Core Endpoint",
                        exact=True,
                    ).click()
                    drawer = page.get_by_role(
                        "dialog", name="Device details", exact=True
                    )
                    expect(drawer).to_be_visible()
                    employee_link = drawer.locator(
                        f'a[href^="#/employees/{employee_id}/overview"]'
                    )
                    assert f"device={device_id}" in employee_link.get_attribute("href")
                    employee_link.click()
                    checks.append(
                        "Actual inventory/drawer employee link carries the same stable device context"
                    )
                    expect(
                        page.get_by_role(
                            "heading", name="Connectivity and agent status"
                        )
                    ).to_be_visible()
                    facts = page.locator(".emp360__overview-facts").last
                    expect(facts).to_contain_text("Online")
                    expect(page.locator(".emp360__device-list")).to_contain_text(
                        core["state"].load().device_uid
                    )
                    page.screenshot(
                        path=str(out / "employee-online.png"), full_page=True
                    )
                    checks.append(
                        "Same enrolled ID/UID and assignment appear in Employee 360"
                    )
                    page.goto(
                        ORIGIN + f"/#/employees/{employee_id}/agent?device={device_id}"
                    )
                    selected = page.get_by_role(
                        "region", name="Selected endpoint security"
                    )
                    expect(selected).to_contain_text(device_id)
                    expect(selected).to_contain_text(core["state"].load().device_uid)
                    expect(selected).to_contain_text("online")
                    if not args.before:
                        assert (
                            page.get_by_role(
                                "button", name="Refresh device status"
                            ).count()
                            == 0
                        )
                    page.screenshot(
                        path=str(out / "employee-agent-identity.png"), full_page=True
                    )
                    checks.append(
                        "Employee Agent tab verifies the same ID/UID through its real endpoint API"
                    )
                    page.goto(
                        ORIGIN
                        + f"/#/employees/{employee_id}/overview?device={device_id}"
                    )
                    expect(
                        page.locator(".emp360__overview-facts").last
                    ).to_contain_text("Online")
                    Clock.offset = (
                        get_settings().agent_offline_threshold_seconds * 2 + 1
                    )
                    response = executor.submit(
                        client.get,
                        f"/api/v1/employees/id/{employee_id}/devices",
                        headers=headers,
                    ).result(timeout=30)
                    assert response.status_code == 200
                    assert response.json()["data"][0]["id"] == device_id
                    assert response.json()["data"][0]["connection_status"] == "offline"
                    expect(facts).to_contain_text("Online")
                    if args.before:
                        assert (
                            page.get_by_role(
                                "button", name="Refresh device status"
                            ).count()
                            == 0
                        )
                        page.screenshot(
                            path=str(out / "employee-stale-snapshot.png"),
                            full_page=True,
                        )
                        checks.append(
                            "Original Employee snapshot remains online while real API is offline; no refresh control"
                        )
                    else:
                        page.get_by_role("button", name="Refresh device status").click()
                        expect(
                            page.locator(".emp360__overview-facts").last
                        ).to_contain_text("Offline")
                        expect(
                            page.get_by_text(
                                "not a live connectivity test", exact=False
                            )
                        ).to_be_visible()
                        page.screenshot(
                            path=str(out / "employee-offline-refreshed.png"),
                            full_page=True,
                        )
                        checks.append(
                            "Manual Employee refresh retrieves real offline state at controlled server time"
                        )
                        assert executor.submit(runtime.run_once).result(timeout=30)
                        page.get_by_role("button", name="Refresh device status").click()
                        expect(
                            page.locator(".emp360__overview-facts").last
                        ).to_contain_text("Online")
                        checks.append(
                            "Real reconnect heartbeat and refresh restore online for same assigned device"
                        )
                    page.goto(ORIGIN + "/#/devices")
                    expect(page.locator(".devices-table tbody tr")).to_have_count(1)
                    assert not errors
                    version = browser.version
                finally:
                    browser.close()
            (out / "results.json").write_text(
                json.dumps(
                    {
                        "checks": checks,
                        "requests": requests,
                        "page_errors": errors,
                        "browser": version,
                        "device_id": device_id,
                        "employee_id": employee_id,
                        "database": "memory SQLite",
                        "network": "ASGI relay, no real HTTP/TLS/server",
                        "service": "AgentServiceRuntime in-process, NOT SCM",
                        "offline": "controlled devices-service clock; no persistent timestamp edits",
                        "real_api_responses": True,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(f"{len(checks)} actual agent/API/React workflow groups passed")
    finally:
        patch.undo()
        try:
            next(fixture)
        except StopIteration:
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 (never emit credential-bearing exception text)
        print("Integration failed: " + type(exc).__name__)
        for frame in traceback.extract_tb(exc.__traceback__):
            print(f"{Path(frame.filename).name}:{frame.lineno}")
        sys.exit(1)

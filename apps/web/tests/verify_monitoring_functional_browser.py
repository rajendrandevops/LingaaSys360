"""Synthetic session -> outbox -> real loopback HTTP -> encrypted/scoped UI.

Uses existing fixtures only. No desktop capture, installed state, PG connection,
deployment or operational credential is accessed. Run isolated Vite on :5197
with /api/v1 proxy to :8017; both bind 127.0.0.1 only.
"""

import argparse
import json
import os
import sys
import threading
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [
    str(ROOT / "apps/api"),
    str(ROOT / "apps/api/tests"),
    str(ROOT / "apps/agent/src"),
]
import conftest as fixtures
from app.core.config import get_settings
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from lingaasys_agent.delivery_queue import (
    AtomicQueueStorage,
    DurableUploadQueue,
    QueueBinding,
    TelemetryUploader,
)
from lingaasys_agent.monitoring_runtime import (
    MonitoringChannel,
    ServiceMonitoringReceiver,
    UserSessionMonitoring,
)
from lingaasys_agent.screenshot_capture import (
    CaptureContext,
    CapturePolicy,
    PixelFrame,
    ScreenshotCollector,
    SessionNotice,
    WindowTarget,
)
from lingaasys_agent.telemetry_foundation import (
    Policy,
    Session,
)
from lingaasys_agent.transport import HttpResponse, TransportError
from lingaasys_agent.windows.session_collection import (
    SessionSample,
    WindowsActivityCollector,
)
from test_device_monitoring_functional import telemetry
from test_phase4b_monitoring import scoped_user


def run(out, focused=False):
    out = out.resolve()
    assert ROOT not in out.parents and out != ROOT
    out.mkdir(parents=True, exist_ok=False)
    origin = "http://127.0.0.1:5197"
    fixture = fixtures.api.__wrapped__()
    api = next(fixture)
    patch = pytest.MonkeyPatch()
    t = telemetry.__wrapped__(fixtures.authenticated.__wrapped__(api), patch)
    scoped = scoped_user(t["client"], t["sessions"], t["root"], t["south"])
    get_settings().allowed_origins = [origin]
    patch.setattr(get_settings(), "monitoring_import_enabled", True)
    server = uvicorn.Server(
        uvicorn.Config(
            api[0].app,
            host="127.0.0.1",
            port=8017,
            log_level="warning",
            access_log=False,
        )
    )
    worker = threading.Thread(target=server.run, daemon=True)
    worker.start()
    deadline = time.monotonic() + 15
    while not server.started and worker.is_alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert server.started
    checks = []
    errors = []

    def check(name, passed):
        checks.append({"check": name, "passed": bool(passed)})

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 1000})

            def loopback_only(route):
                u = urlsplit(route.request.url)
                if u.hostname == "127.0.0.1" and u.port == 5197:
                    route.continue_()
                else:
                    errors.append("non-loopback request refused")
                    route.abort()

            context.route("**/*", loopback_only)
            headers = {"Origin": origin, "X-LingaaSys-Request": "browser"}
            result = context.request.post(
                origin + "/api/v1/auth/login",
                data={"username": "admin", "password": "CorrectHorse!2345"},
                headers=headers,
            )
            assert result.status == 200
            verified = context.request.post(
                origin + "/api/v1/auth/challenge/verify",
                data={
                    "pending_token": result.json()["data"]["pending_token"],
                    "code": t["client"].fixture_recovery_codes.pop(),
                },
                headers=headers,
            )
            assert verified.status == 200
            session = Session(1, "S-1-5-21-1-2-3-1001", 1)
            policy = Policy(1, enabled=True, disclosed=True)
            start = int(time.time()) - 300

            class Sessions:
                index = -1
                current = SessionSample(session, start, 1_000_000, 1_000_000)

                def sample(self):
                    self.index += 1
                    self.current = SessionSample(
                        replace(session, unlocked=self.index != 2),
                        start + 60 * self.index,
                        1_000_000 + 60_000 * self.index,
                        460_000 if self.index == 1 else 1_000_000 + 60_000 * self.index,
                    )
                    return self.current

            native = Sessions()

            class Pixels:
                def context(self):
                    return CaptureContext(
                        native.current,
                        WindowTarget(
                            1,
                            2,
                            1,
                            session.user_sid,
                            "synthetic.exe",
                            (0, 0, 32, 24),
                            100,
                        ),
                        "Default",
                        "WinSta0",
                        False,
                    )

                def capture(self, target):
                    return PixelFrame(32, 24, bytes([128, 0, 0, 255]) * (32 * 24))

            pixels = Pixels()
            capture_policy = CapturePolicy(
                policy,
                frozenset({session.user_sid}),
                "synthetic-notice-v1",
                frozenset({"synthetic.exe"}),
                enabled=True,
                interval_seconds=60,
            )
            notice = SessionNotice(lambda p: True)
            notice.present(pixels.context(), capture_policy)
            helper = UserSessionMonitoring(
                activity=WindowsActivityCollector(
                    device_uid=t["uid"], policy=policy, api=native
                ),
                screenshots=ScreenshotCollector(
                    policy=capture_policy, api=pixels, notice=notice
                ),
            )
            binding = QueueBinding(
                t["uid"],
                t["device_id"],
                origin + "/api/v1",
                1,
                allow_loopback_http=True,
            )

            class Protection:
                aes = AESGCM(
                    b"b" * 32
                )  # Synthetic test-only key, never a deployment key.

                def seal(self, plain, aad):
                    nonce = os.urandom(12)
                    return nonce + self.aes.encrypt(nonce, plain, aad)

                def open(self, cipher, aad):
                    return self.aes.decrypt(cipher[:12], cipher[12:], aad)

            directory = out / "synthetic-endpoint"
            directory.mkdir()

            def verify(path):
                assert path == directory or directory in path.parents

            with AtomicQueueStorage(directory, verify=verify) as storage:
                protector = Protection()
                queue = DurableUploadQueue(
                    binding=binding,
                    storage=storage,
                    protector=protector,
                    now=int(time.time()),
                )
                channel = MonitoringChannel(
                    key=b"c" * 32, binding=binding, session=session, policy=policy
                )
                receiver = ServiceMonitoringReceiver(queue=queue, channel=channel)
                bodies = []
                for _ in range(4):
                    for kind, payload in helper.poll():
                        data, mac = channel.encode(kind, payload, now=int(time.time()))
                        receiver.accept(
                            data,
                            mac,
                            session=native.current.session,
                            policy=policy,
                            now=int(time.time()),
                        )
                        if kind == "activity":
                            bodies.append(payload)
                assert len(queue.items) == 4 and len(bodies) == 3
                body = bodies[0]

                class Http:
                    base_url = binding.server_url
                    interrupt = True

                    def post_json(self, path, payload, *, credential):
                        response = context.request.post(
                            binding.server_url + path,
                            headers={
                                "Authorization": "LingaaSys360-Agent " + credential
                            },
                            data=payload,
                        )
                        assert response.status == 200
                        if self.interrupt:
                            self.interrupt = False
                            raise TransportError("Synthetic disconnect after commit")
                        return HttpResponse(response.status, response.json())

                transport = Http()
                state = SimpleNamespace(
                    load=lambda: SimpleNamespace(
                        device_uid=binding.device_uid,
                        device_id=binding.device_id,
                        server_url=binding.server_url,
                        allow_loopback_http=True,
                    )
                )
                credentials = SimpleNamespace(
                    load_device_credential=lambda: t["headers"]["Authorization"].split(
                        " ", 1
                    )[1]
                )
                uploader = TelemetryUploader(
                    queue=queue,
                    state_store=state,
                    credential_store=credentials,
                    transport=transport,
                )
                now = int(time.time())
                assert (
                    uploader.run_once(now=now) == "retry_pending"
                    and len(queue.items) == 4
                )
                queue = DurableUploadQueue(
                    binding=binding, storage=storage, protector=protector, now=now
                )
                uploader = TelemetryUploader(
                    queue=queue,
                    state_store=state,
                    credential_store=credentials,
                    transport=transport,
                )
                for _ in range(4):
                    assert uploader.run_once(now=now + 2) == "accepted"
                check(
                    "injected Windows adapters/authenticated frames/encrypted restart/real HTTP acknowledgement",
                    not queue.items and "user_sid" not in str(body),
                )
            # Separate disclosed operator fixture for the existing usage-derived
            # Productivity view; not fabricated application collection.
            sample = {
                "event_id": str(__import__("uuid").uuid4()),
                "device_id": t["device_id"],
                "kind": "application",
                "identity": "synthetic.exe",
                "occurred_at": body["events"][0]["occurred_at"],
                "ended_at": body["events"][0]["ended_at"],
            }
            imported = context.request.post(
                origin + "/api/v1/monitoring/observations",
                headers=headers,
                data={
                    "observations": [sample],
                    "reason": "Explicit synthetic operator fixture",
                },
            )
            assert imported.status == 201
            page = context.new_page()
            page.set_default_timeout(15000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            for theme in () if focused else ("light", "dark"):
                page.goto(origin)
                page.evaluate('v=>localStorage.setItem("lingaasys-theme",v)', theme)
                page.reload()
                expect(page.locator("html")).to_have_attribute("data-theme", theme)
                for width in (390, 768, 1440):
                    page.set_viewport_size({"width": width, "height": 1000})
                    page.mouse.move(width - 10, 80)
                    for destination in ("activity", "productivity", "screenshots"):
                        page.goto(origin + "/#/" + destination)
                        expect(page.locator("#main-content h1")).to_be_visible()
                        if destination == "activity":
                            expect(
                                page.get_by_role(
                                    "list", name="Activity timeline"
                                ).get_by_role("heading", name="LOCKED", exact=False)
                            ).to_be_visible()
                            expect(
                                page.get_by_text(
                                    "Source: Device submission", exact=False
                                ).first
                            ).to_be_visible()
                        elif destination == "productivity":
                            expect(
                                page.get_by_role(
                                    "rowheader", name="synthetic.exe", exact=True
                                )
                            ).to_be_visible()
                        else:
                            opener = page.get_by_role(
                                "button", name="View stored image", exact=True
                            )
                            opener.focus()
                            opener.press("Enter")
                            dialog = page.get_by_role(
                                "dialog", name="Stored screenshot", exact=True
                            )
                            expect(dialog.get_by_role("img")).to_be_visible()
                            check(
                                f"{theme}-{width} private image decoded",
                                dialog.get_by_role("img").evaluate(
                                    "e=>e.complete&&e.naturalWidth===32"
                                ),
                            )
                            page.screenshot(
                                path=str(out / f"viewer-{theme}-{width}.png"),
                                animations="disabled",
                            )
                            page.keyboard.press("Escape")
                            expect(dialog).not_to_be_visible()
                            expect(opener).to_be_focused()
                        tag = f"{destination}-{theme}-{width}"
                        check(
                            tag + " document fits",
                            page.evaluate(
                                "document.documentElement.scrollWidth<=innerWidth+1"
                            ),
                        )
                        check(
                            tag + " one main heading",
                            page.locator("#main-content h1").count() == 1,
                        )
                        page.evaluate("window.scrollTo(0, 0)")
                        page.screenshot(
                            path=str(out / (tag + ".png")),
                            full_page=True,
                            animations="disabled",
                        )
            # A real error recovery probe, without replacing successful data.
            page.route(
                "**/api/v1/monitoring/activity?*",
                lambda r: r.fulfill(
                    status=503,
                    json={
                        "error": {
                            "code": "synthetic_unavailable",
                            "message": "Synthetic service unavailable",
                        }
                    },
                ),
            )
            page.goto(origin + "/#/activity")
            expect(page.locator('#main-content [role="alert"]')).to_be_visible()
            expect(page.locator('#main-content [role="alert"]')).to_be_focused()
            check(
                "failed activity read hides stale rows",
                page.locator(".monitoring-timeline li").count() == 0,
            )
            page.unroute("**/api/v1/monitoring/activity?*")
            page.get_by_role("button", name="Refresh records", exact=True).click()
            expect(page.get_by_role("list", name="Activity timeline")).to_be_visible()
            check("activity error recovery uses actual API data", True)

            # Hold one real read to inspect loading before allowing the actual API
            # response through. No successful record data is fabricated.
            def inspect_loading(route):
                expect(
                    page.get_by_text("Loading authorized records…", exact=True)
                ).to_be_visible()
                check(
                    "loading hides stale rows and pagination",
                    page.locator(".monitoring-timeline li").count() == 0
                    and page.locator('nav[aria-label="Activity pages"]').count() == 0,
                )
                page.screenshot(path=str(out / "activity-loading.png"), full_page=True)
                route.continue_()

            page.route("**/api/v1/monitoring/activity?*", inspect_loading)
            with page.expect_response(
                lambda r: "/api/v1/monitoring/activity?" in r.url
            ):
                page.get_by_role("button", name="Refresh records", exact=True).click()
            expect(page.get_by_role("list", name="Activity timeline")).to_be_visible()
            page.unroute("**/api/v1/monitoring/activity?*")

            yesterday = (datetime.now(UTC) - timedelta(days=1)).date().isoformat()
            page.get_by_label("From (UTC)", exact=True).fill(yesterday)
            page.get_by_label("To (UTC)", exact=True).fill(yesterday)
            page.get_by_role("button", name="Apply filters", exact=True).click()
            expect(
                page.get_by_role(
                    "heading", name="No recorded observations in this range", exact=True
                )
            ).to_be_visible()
            check(
                "empty range from real API has no timeline",
                page.locator(".monitoring-timeline li").count() == 0,
            )
            page.screenshot(path=str(out / "activity-empty.png"), full_page=True)

            restricted = browser.new_context(
                viewport={"width": 390, "height": 1000}, extra_http_headers=scoped
            )
            restricted.route("**/*", loopback_only)
            denied_page = restricted.new_page()
            denied_page.on("pageerror", lambda e: errors.append(str(e)))
            denied_page.goto(origin + "/#/screenshots")
            expect(denied_page.locator('#main-content [role="alert"]')).to_be_visible()
            check(
                "password-only scoped account cannot acquire private media",
                denied_page.get_by_role(
                    "button", name="View stored image", exact=True
                ).count()
                == 0
                and denied_page.get_by_role("dialog").count() == 0,
            )
            denied_page.screenshot(
                path=str(out / "screenshots-restricted.png"), full_page=True
            )
            restricted.close()
            check("no page errors", not errors)
            browser.close()
    finally:
        server.should_exit = True
        worker.join(timeout=10)
        patch.undo()
        next(fixture, None)
        (out / "results.json").write_text(
            json.dumps(
                {
                    "checks": checks,
                    "errors": errors,
                    "passed": sum(c["passed"] for c in checks),
                    "failed": sum(not c["passed"] for c in checks),
                    "database": "synthetic memory SQLite",
                    "transport": "real loopback HTTP/Vite/Uvicorn",
                    "native_windows_capture": False,
                    "production_qualified": False,
                },
                indent=2,
            )
        )
    assert all(c["passed"] for c in checks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--focused",
        action="store_true",
        help="Run recovery/state probes after an existing viewport matrix",
    )
    args = parser.parse_args()
    run(args.output, args.focused)

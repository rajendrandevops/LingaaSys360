"""Local browser regression harness; synthetic SQLite only, never primary PostgreSQL.

Run using apps/api/.venv/bin/python -B scripts/verify_session_ui.py.
Requires installed Chrome and existing runtime/test dependencies; installs nothing.
"""

import base64
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "apps/api/.venv-test"
os.umask(63)
sys.dont_write_bytecode = True
for key in tuple(os.environ):
    if key.startswith(("PG", "LINGAASYS_", "VITE_")) or key in {
        "DATABASE_URL",
        "PYTHONPATH",
    }:
        del os.environ[key]


def server(folder):
    folder = folder.resolve()
    if (
        folder.parent != WORK.resolve()
        or not folder.name.startswith("session-ui-")
        or (folder / "synthetic.sqlite").exists()
    ):
        raise RuntimeError("Expected a fresh private test workspace")
    conf = json.loads((folder / "private.json").read_text())
    database = str(folder / "synthetic.sqlite")
    sys.path.insert(0, str(ROOT / "apps/api"))
    import psycopg

    def blocked(*args, **kwargs):
        raise RuntimeError("PostgreSQL forbidden in browser audit")

    psycopg.connect = blocked
    from pydantic_settings.sources import DotEnvSettingsSource

    def no_dotenv(self):
        assert self.env_file is None
        return {}

    DotEnvSettingsSource._read_env_files = no_dotenv
    from app.core.config import Settings

    Settings.model_config["env_file"] = None
    os.environ.update(
        LINGAASYS_DATABASE_URL="sqlite+pysqlite:///" + database,
        LINGAASYS_SECRET_ENCRYPTION_KEY=base64.urlsafe_b64encode(
            os.urandom(32)
        ).decode(),
        LINGAASYS_ALLOWED_ORIGINS=json.dumps([f"http://127.0.0.1:{conf['web']}"]),
    )
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    @event.listens_for(Engine, "do_connect")
    def guard(dialect, record, args, kwargs):
        assert dialect.name == "sqlite" and args[0] == database

    from app.core.database import Base, SessionLocal, engine
    from app.domains.auth.service import bootstrap_admin
    from app.main import app
    from app.models.entities import (
        AuthSession,
        Department,
        Device,
        Employee,
        OrganizationProfile,
        SystemSetting,
    )

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        bootstrap_admin(
            db,
            username="qa_admin",
            display_name="Synthetic QA Administrator",
            email=None,
            password=conf["password"],
            source_ip=None,
        )
        department = Department(name="QA Engineering", code="QA-ENG")
        db.add(department)
        db.flush()
        db.add(
            Employee(
                employee_code="QA-UNASSIGNED",
                display_name="Synthetic Unassigned Employee",
                department_id=department.id,
            )
        )
        db.add(
            Device(
                device_uid="QA-SYNTHETIC-DEVICE",
                hostname="QA Windows Fixture",
                operating_system="Windows test fixture",
            )
        )
        db.add(OrganizationProfile(name="LingaaSys360 QA isolated audit"))
        db.add(
            SystemSetting(
                key="security",
                value_json={"session_timeout_minutes": 5, "password_expiry_days": 90},
            )
        )
        db.commit()

    @app.middleware("http")
    async def marker(request, call_next):
        import asyncio
        from datetime import UTC, datetime, timedelta

        from fastapi.responses import JSONResponse

        control_path = folder / "control.json"
        control = json.loads(control_path.read_text()) if control_path.exists() else {}
        if control.get("age_sessions"):
            with SessionLocal() as db:
                for session in db.query(AuthSession):
                    session.last_activity_at = datetime.now(UTC) - timedelta(
                        seconds=240
                    )
                    session.expires_at = datetime.now(UTC) + timedelta(seconds=60)
                db.commit()
            control_path.write_text("{}")
        if control.get("expire_sessions"):
            with SessionLocal() as db:
                for session in db.query(AuthSession):
                    session.expires_at = datetime.now(UTC) - timedelta(seconds=1)
                db.commit()
            control_path.write_text("{}")
        if request.url.path == control.get("path") and request.method == control.get(
            "method", "GET"
        ):
            if control.get("delay"):
                await asyncio.sleep(control["delay"])
            if control.get("fail"):
                return JSONResponse(
                    status_code=503,
                    headers={
                        "Access-Control-Allow-Origin": f"http://127.0.0.1:{conf['web']}",
                        "Access-Control-Allow-Credentials": "true",
                        "X-QA-Run": conf["marker"],
                    },
                    content={
                        "error": {
                            "code": "qa_failure",
                            "message": "Synthetic service interruption",
                        }
                    },
                )
        response = await call_next(request)
        response.headers["X-QA-Run"] = conf["marker"]
        return response

    import uvicorn

    uvicorn.run(
        app, host="127.0.0.1", port=conf["api"], access_log=False, log_level="critical"
    )


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run():
    from websockets.exceptions import ConnectionClosed
    from websockets.sync.client import connect

    folder = Path(tempfile.mkdtemp(prefix="session-ui-", dir=WORK))
    conf = {
        "api": free_port(),
        "web": free_port(),
        "chrome": free_port(),
        "marker": secrets.token_hex(12),
        "password": secrets.token_urlsafe(32) + "Aa!9",
    }
    (folder / "private.json").write_text(json.dumps(conf))
    children = []
    browser_connections = ExitStack()
    results = {
        "isolation": "synthetic SQLite only; PostgreSQL and dotenv blocked",
        "checks": [],
        "screenshots": [],
    }
    stage = "startup"

    def start(args, env=None, cwd=ROOT):
        stream = (folder / f"process-{len(children)}.log").open("wb")
        child = subprocess.Popen(args, cwd=cwd, env=env, stdout=stream, stderr=stream)
        stream.close()
        children.append(child)
        return child

    def get(url):
        assert url.startswith(
            tuple(
                f"http://127.0.0.1:{p}/"
                for p in [conf["api"], conf["web"], conf["chrome"]]
            )
        )
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
            url, timeout=2
        ) as response:
            return (response.headers, response.read())

    def wait_get(url):
        for _ in range(100):
            try:
                return get(url)
            except (OSError, urllib.error.URLError):
                time.sleep(0.2)
        raise RuntimeError("isolated endpoint startup timeout")

    try:
        start([sys.executable, "-B", __file__, "server", str(folder)])
        headers, _ = wait_get(f"http://127.0.0.1:{conf['api']}/api/v1/health")
        assert headers["X-QA-Run"] == conf["marker"]
        env = os.environ.copy()
        env["VITE_API_BASE_URL"] = "/api/v1"
        # Keep Vite's dotenv search inside the private workspace and proxy only
        # to this run's verified API, never the real port 8000.
        vite_config = folder / "vite.config.mjs"
        vite_config.write_text(
            "import { defineConfig } from 'vite'; import react from '@vitejs/plugin-react';\n"
            + "export default defineConfig("
            + json.dumps(
                {
                    "envDir": str(folder),
                    "server": {"proxy": {"/api/v1": f"http://127.0.0.1:{conf['api']}"}},
                }
            ).replace('"envDir":', '"plugins": [react()], "envDir":')
            + ");\n"
        )
        start(
            [
                "node",
                str(ROOT / "node_modules/vite/bin/vite.js"),
                "--config",
                str(vite_config),
                "--host",
                "127.0.0.1",
                "--port",
                str(conf["web"]),
                "--strictPort",
            ],
            env=env,
            cwd=ROOT / "apps/web",
        )
        wait_get(f"http://127.0.0.1:{conf['web']}/")
        start(
            [
                "google-chrome",
                "--headless=new",
                "--disable-gpu",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-networking",
                "--disable-component-update",
                "--disable-sync",
                "--disable-default-apps",
                "--proxy-server=http://127.0.0.1:9",
                "--proxy-bypass-list=127.0.0.1;localhost",
                f"--user-data-dir={folder / 'browser-profile'}",
                f"--remote-debugging-port={conf['chrome']}",
                "--remote-debugging-address=127.0.0.1",
                "about:blank",
            ]
        )
        _, body = wait_get(f"http://127.0.0.1:{conf['chrome']}/json")
        target = next(t for t in json.loads(body) if t["type"] == "page")
        ws = browser_connections.enter_context(
            connect(
                target["webSocketDebuggerUrl"],
                open_timeout=5,
                max_size=16 * 1024 * 1024,
                proxy=None,
                legacy=True,
            )
        )
        serial = 0
        runtime_errors = []
        console_errors = []
        http_failures = []

        def call(method, params=None):
            nonlocal serial
            serial += 1
            command = serial
            ws.send(
                json.dumps({"id": command, "method": method, "params": params or {}})
            )
            while True:
                message = json.loads(ws.recv(timeout=15))
                if (
                    message.get("method") == "Runtime.consoleAPICalled"
                    and message.get("params", {}).get("type") == "error"
                ):
                    console_errors.append("console error")
                if message.get("method") == "Network.responseReceived":
                    response = message["params"]["response"]
                    if response.get("status", 200) >= 400:
                        http_failures.append(int(response["status"]))
                if message.get("method") == "Runtime.exceptionThrown":
                    runtime_errors.append("uncaught browser exception")
                if message.get("id") == command:
                    if "error" in message:
                        raise RuntimeError("CDP command rejected")
                    return message.get("result", {})

        def js(expression):
            result = call(
                "Runtime.evaluate",
                {"expression": expression, "returnByValue": True, "awaitPromise": True},
            )
            if result.get("exceptionDetails"):
                raise RuntimeError("browser assertion failed")
            return result.get("result", {}).get("value")

        def wait(expression):
            for _ in range(75):
                if js("Boolean(" + expression + ")"):
                    return
                time.sleep(0.2)
            raise RuntimeError("browser condition timeout")

        def screenshot(name):
            data = call("Page.captureScreenshot", {"format": "png"})["data"]
            (folder / f"{name}.png").write_bytes(base64.b64decode(data))
            results["screenshots"].append(name + ".png")

        def route(path):
            js("window.location.hash=" + json.dumps("#/" + path))
            time.sleep(0.8)

        def fill(selector, value):
            js(
                "(()=>{const e=document.querySelector("
                + json.dumps(selector)
                + ");if(!e)throw Error('missing control');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,"
                + json.dumps(value)
                + ");e.dispatchEvent(new Event('input',{bubbles:true}));return true})()"
            )

        def click(text):
            return js(
                "(()=>{const b=[...document.querySelectorAll('button,a')].find(e=>e.getClientRects().length&&e.textContent.trim().endsWith("
                + json.dumps(text)
                + "));if(!b) return false;b.click();return true})()"
            )

        call("Page.enable")
        call("Runtime.enable")
        call("Network.enable")
        call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1440, "height": 1000, "deviceScaleFactor": 1, "mobile": False},
        )
        call("Page.navigate", {"url": f"http://127.0.0.1:{conf['web']}/#/login"})
        stage = "login"
        wait(
            "document.querySelector('input[type=password]') && !document.querySelector('button[type=submit]').disabled"
        )
        screenshot("login-desktop")
        assert "WORKFORCE OPERATIONS · INDIA" not in js("document.body.innerText")
        assert "Administration, policy, and monitoring controls designed around" not in js(
            "document.body.innerText"
        )
        call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True},
        )
        assert not js("document.documentElement.scrollWidth>innerWidth+1")
        screenshot("login-mobile")
        results["checks"].append({"mobile login avoids page overflow": "PASS"})
        call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1440, "height": 1000, "deviceScaleFactor": 1, "mobile": False},
        )
        results["login_button_style"] = js(
            "(()=>{const s=getComputedStyle(document.querySelector('button[type=submit]'));return {foreground:s.color,background:s.backgroundColor,radius:s.borderRadius}})()"
        )
        fill("input[autocomplete=username]", "qa_admin")
        fill("input[type=password]", conf["password"])
        js("document.querySelector('form').requestSubmit();true")
        wait(
            "window.location.hash==='#/dashboard' && document.querySelector('h1')?.textContent==='Dashboard'"
        )
        time.sleep(0.8)
        screenshot("dashboard-desktop")
        results["checks"].append({"login_dashboard": "PASS"})

        def control(**value):
            (folder / "control.json").write_text(json.dumps(value))

        def check(name, condition):
            assert condition, name
            results["checks"].append({name: "PASS"})

        check(
            "header omits API connection indicator",
            "API connected" not in js("document.querySelector('.topbar').innerText"),
        )
        stage = "independent employee workflow"
        route("employees")
        wait("document.querySelector('.ops-table')")
        check(
            "unassigned employee appears in directory",
            "Synthetic Unassigned Employee" in js("document.querySelector('.ops-table').innerText"),
        )
        assert click("Add Employee")
        wait("document.querySelector('dialog[aria-label=\"Add Employee\"][open]')")
        fill('dialog[aria-label="Add Employee"] label:nth-of-type(1) input', "QA-NEW-001")
        fill(
            'dialog[aria-label="Add Employee"] label:nth-of-type(2) input',
            "Synthetic New Employee",
        )
        js(
            "(()=>{const e=document.querySelector('dialog[aria-label=\"Add Employee\"] select');"
            "e.value=e.options[1].value;e.dispatchEvent(new Event('change',{bubbles:true}));return true})()"
        )
        js("document.querySelector('dialog[aria-label=\"Add Employee\"] form').requestSubmit();true")
        wait("location.hash.startsWith('#/employees/') && document.body.innerText.includes('Synthetic New Employee')")
        check(
            "employee profile shows selected department",
            "QA Engineering" in js("document.querySelector('main').innerText"),
        )
        route("employees")
        wait("document.querySelector('.ops-table')")
        check(
            "new employee remains in directory",
            "Synthetic New Employee" in js("document.querySelector('.ops-table').innerText"),
        )
        call("Page.reload")
        wait("document.querySelector('.ops-table')?.innerText.includes('Synthetic New Employee')")
        check("employee remains after browser refresh", True)
        route("departments")
        wait("document.querySelector('.org-dept__directory')")
        check(
            "department directory shows two employees",
            js(
                "(()=>{const r=[...document.querySelectorAll('.org-dept__table-wrap tbody tr')]"
                ".find(e=>e.innerText.includes('QA Engineering'));return r?.cells[3]?.textContent.trim()})()"
            ) == "2",
        )
        call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 390, "height": 844, "deviceScaleFactor": 1, "mobile": True},
        )
        route("employees")
        check(
            "mobile employee directory avoids page overflow",
            not js("document.documentElement.scrollWidth>innerWidth+1"),
        )
        assert click("Add Employee")
        wait("document.querySelector('dialog[aria-label=\"Add Employee\"][open]')")
        check(
            "mobile employee dialog fits viewport",
            js(
                "(()=>{const r=document.querySelector('dialog[aria-label=\"Add Employee\"]').getBoundingClientRect();"
                "return r.left>=0 && r.right<=innerWidth && !(document.documentElement.scrollWidth>innerWidth+1)})()"
            ),
        )
        screenshot("employee-dialog-mobile")
        assert click("Cancel")
        call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1440, "height": 1000, "deviceScaleFactor": 1, "mobile": False},
        )

        def reload_ready(hash_value):
            call("Page.reload")
            wait(
                "document.querySelector('main h1')?.textContent==='"
                + ("Dashboard" if hash_value == "#/dashboard" else "Settings")
                + "'"
            )
            if hash_value.startswith("#/settings"):
                wait("document.querySelector('.settings-fields')")
            time.sleep(0.3)
            check(
                "reload " + hash_value,
                js("location.hash") == hash_value
                and js("Boolean(document.querySelector('.sidebar-account'))"),
            )

        route("dashboard")
        reload_ready("#/dashboard")
        stage = "settings and security persistence"
        for path in ["settings?section=organization", "settings?section=security"]:
            route(path)
            wait("document.querySelector('.settings-fields:not([disabled])')")
            reload_ready("#/" + path)
        check(
            "saved custom five-minute value loads",
            js("document.querySelector('input[type=number]')?.value") == "5",
        )
        for minutes in ["12", "5"]:
            fill("input[type=number]", minutes)
            assert click("Save Security Settings")
            wait("document.querySelector('.settings-feedback--success')")
            check(
                "saved timeout " + minutes,
                js(
                    "(async()=>{const r=await fetch("
                    + json.dumps(f"http://127.0.0.1:{conf['api']}/api/v1/auth/session")
                    + ",{credentials:'include'});return (await r.json()).data.timeout_seconds})()"
                )
                == int(minutes) * 60,
            )
            reload_ready("#/settings?section=security")
            check(
                "custom value persists " + minutes,
                js("document.querySelector('input[type=number]')?.value") == minutes,
            )
        screenshot("security-persisted")
        stage = "settings contrast and navigation"
        for path in ["agent", "notifications", "retention"]:
            route("settings?section=" + path)
            wait("document.querySelector('.settings-section-head .ops-primary')")
            check(
                "primary link white text " + path,
                js(
                    "getComputedStyle(document.querySelector('.settings-section-head .ops-primary')).color"
                )
                == "rgb(255, 255, 255)",
            )
            screenshot("settings-" + path)
        js(
            "document.querySelector('[aria-label=\"Switch to dark mode\"]').click();true"
        )
        route("settings?section=agent")
        wait("document.querySelector('.settings-section-head .ops-primary')")
        check(
            "primary link contrast preserved in dark theme",
            js(
                "getComputedStyle(document.querySelector('.settings-section-head .ops-primary')).color"
            )
            == "rgb(255, 255, 255)",
        )
        screenshot("settings-agent-dark")
        js(
            "document.querySelector('[aria-label=\"Switch to light mode\"]').click();true"
        )
        stage = "organization save"
        route("settings?section=organization")
        wait("document.querySelector('.product-form input')")
        fill(".product-form input", "LingaaSys360 Synthetic Saved")
        assert click("Save Settings")
        wait("document.querySelector('.settings-feedback--success')")
        reload_ready("#/settings?section=organization")
        check(
            "organization persisted",
            js("document.querySelector('.product-form input').value")
            == "LingaaSys360 Synthetic Saved",
        )
        stage = "settings error recovery"
        control(path="/api/v1/settings/security", fail=True)
        route("settings?section=security")
        wait("document.querySelector('.product-settings__content [role=alert]')")
        check(
            "load error hides editable defaults",
            not js("Boolean(document.querySelector('input[type=number]'))"),
        )
        control()
        assert click("Retry settings")
        wait("document.querySelector('input[type=number]')")
        control(path="/api/v1/settings/security", method="PUT", fail=True, delay=1)
        assert click("Save Security Settings")
        time.sleep(0.2)
        check(
            "save pending disables controls",
            js(
                "document.querySelector('input[type=number]').disabled || Boolean(document.querySelector('input[type=number]').closest('fieldset[disabled]'))"
            ),
        )
        wait("document.querySelector('.settings-feedback--error')")
        control()
        assert click("Save Security Settings")
        wait("document.querySelector('.settings-feedback--success')")
        check("save error retry succeeds", True)
        stage = "delayed auth initialization"
        control(path="/api/v1/auth/me", delay=1.5)
        call("Page.reload")
        time.sleep(0.25)
        check(
            "slow initialization preserves route",
            js("location.hash") == "#/settings?section=security",
        )
        wait("document.querySelector('input[type=number]')")
        control()
        stage = "auth service failure"
        control(path="/api/v1/auth/me", fail=True)
        call("Page.reload")
        wait("document.querySelector('.integration-state--error')")
        check(
            "service failure does not log out",
            js("location.hash") == "#/settings?section=security",
        )
        control()
        assert click("Retry connection")
        wait("document.querySelector('input[type=number]')")
        check("auth error retry restores page", True)
        stage = "responsive settings"
        for width, height in [(1440, 1000), (820, 1180), (390, 844)]:
            call(
                "Emulation.setDeviceMetricsOverride",
                {
                    "width": width,
                    "height": height,
                    "deviceScaleFactor": 1,
                    "mobile": width < 600,
                },
            )
            for path in [
                "dashboard",
                "settings?section=agent",
                "settings?section=notifications",
                "settings?section=retention",
                "settings?section=security",
            ]:
                route(path)
                check(
                    "no page overflow " + str(width) + " " + path,
                    not js("document.documentElement.scrollWidth>innerWidth+1"),
                )
            screenshot("settings-" + str(width))
        call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1440, "height": 1000, "deviceScaleFactor": 1, "mobile": False},
        )
        stage = "nested route restoration"
        employee_href = js(
            "(async()=>{const r=await fetch("
            + json.dumps(
                f"http://127.0.0.1:{conf['api']}/api/v1/search?q=QA-UNASSIGNED"
            )
            + ",{credentials:'include'});return (await r.json()).data.find(e=>e.kind==='employee').href})()"
        )
        route(employee_href.lstrip("/") + "/overview")
        call("Page.reload")
        wait("document.body.innerText.includes('Synthetic Unassigned Employee')")
        check(
            "valid nested employee route restores",
            js("location.hash") == "#" + employee_href + "/overview",
        )
        route("employees/%E0%A4%A")
        call("Page.reload")
        wait("document.querySelector('.sidebar-account')")
        check(
            "malformed nested route survives reload",
            js("location.hash") == "#/employees/%E0%A4%A",
        )
        stage = "private session cookie"
        route("dashboard")
        wait("document.querySelector('main h1')?.textContent==='Dashboard'")
        cookies = call(
            "Network.getCookies",
            {"urls": [f"http://127.0.0.1:{conf['api']}/api/v1/auth/me"]},
        )["cookies"]
        cookie = next(c for c in cookies if c["name"] == "lingaasys_session")
        check(
            "cookie HttpOnly and SameSite Strict",
            cookie["httpOnly"] and cookie["sameSite"] == "Strict",
        )
        check(
            "cookie inaccessible to JavaScript",
            not js("document.cookie.includes('lingaasys_session')"),
        )
        del cookies, cookie
        stage = "multi-tab logout"
        primary_ws = ws
        target_id = call(
            "Target.createTarget",
            {"url": f"http://127.0.0.1:{conf['web']}/#/settings?section=security"},
        )["targetId"]
        _, body = get(f"http://127.0.0.1:{conf['chrome']}/json")
        second = next(t for t in json.loads(body) if t["id"] == target_id)
        second_ws = browser_connections.enter_context(
            connect(
                second["webSocketDebuggerUrl"],
                open_timeout=5,
                max_size=16 * 1024 * 1024,
                proxy=None,
                legacy=True,
            )
        )
        ws = second_ws
        call("Runtime.enable")
        wait("document.querySelector('input[type=number]')")
        check(
            "second tab restores session",
            js("location.hash") == "#/settings?section=security",
        )
        control(age_sessions=True)
        metadata_url = json.dumps(f"http://127.0.0.1:{conf['api']}/api/v1/auth/session")
        read_remaining = (
            "(async()=>{const r=await fetch("
            + metadata_url
            + ",{credentials:'include'});return (await r.json()).data.remaining_seconds})()"
        )
        check(
            "synthetic shared session aged without expiry", 0 < js(read_remaining) <= 60
        )
        call(
            "Input.dispatchKeyEvent",
            {
                "type": "keyDown",
                "key": "ArrowDown",
                "code": "ArrowDown",
                "windowsVirtualKeyCode": 40,
            },
        )
        call(
            "Input.dispatchKeyEvent",
            {
                "type": "keyUp",
                "key": "ArrowDown",
                "code": "ArrowDown",
                "windowsVirtualKeyCode": 40,
            },
        )
        for _ in range(30):
            if js(read_remaining) > 280:
                break
            time.sleep(0.1)
        check(
            "other-tab trusted activity renews shared server deadline",
            js(read_remaining) > 280,
        )
        ws = primary_ws
        js("document.querySelector('.sidebar-account__trigger').click();true")
        assert click("Sign Out")
        wait("location.hash==='#/login'")
        ws = second_ws
        wait("location.hash==='#/login'")
        check("logout reaches other tab", True)
        call("Page.reload")
        wait("document.querySelector('input[type=password]')")
        check("logout remains after reload", js("location.hash") == "#/login")
        js("history.back();true")
        time.sleep(0.5)
        wait("location.hash==='#/login'")
        check(
            "browser back cannot restore logged-out protected content",
            not js("Boolean(document.querySelector('.sidebar-account'))"),
        )
        route("settings?section=security")
        wait("location.hash==='#/login'")
        check("protected route rejects logged-out browser", True)
        second_ws.close()
        ws = primary_ws
        stage = "return route and expiration"
        route("settings?section=security")
        wait("location.hash==='#/login'")
        fill("input[autocomplete=username]", "qa_admin")
        fill("input[type=password]", conf["password"])
        js("document.querySelector('form').requestSubmit();true")
        wait(
            "location.hash==='#/settings?section=security' && document.querySelector('input[type=number]')"
        )
        check("login restores intended settings route", True)
        control(expire_sessions=True)
        code = js(
            "(async()=>{const r=await fetch("
            + json.dumps(f"http://127.0.0.1:{conf['api']}/api/v1/auth/me")
            + ",{credentials:'include'});return r.status})()"
        )
        check("expired API rejected", code == 401)
        call("Page.reload")
        wait(
            "location.hash==='#/login' && document.querySelector('input[type=password]')"
        )
        check("expired session cannot restore protected page", True)
        check(
            "expiration message visible",
            js("document.body.innerText.includes('Session expired')"),
        )
        results["uncaught_browser_exceptions"] = len(runtime_errors)
        results["console_errors"] = len(console_errors)
        results["http_failures_during_injected_failure_and_expiry_tests"] = (
            http_failures
        )
        check("no console.error calls", not console_errors)
        check("no uncaught browser exceptions", not runtime_errors)
        results["completed"] = True
        try:
            call("Browser.close")
        except ConnectionClosed:
            results["browser_close_connection_ended"] = True
        ws.close()
    except Exception as exc:  # noqa: BLE001 -- retain only exception type, never secret-bearing values
        results["completed"] = False
        results["failure_stage"] = stage
        results["error_type"] = type(exc).__name__
        if isinstance(exc, ConnectionClosed):
            results["websocket_received_close_code"] = (
                exc.rcvd.code if exc.rcvd else None
            )
            results["websocket_sent_close_code"] = exc.sent.code if exc.sent else None
        try:
            results["diagnostic"] = js(
                "({hash:location.hash,heading:document.querySelector('h1')?.textContent,alerts:[...document.querySelectorAll('[role=alert]')].map(e=>e.textContent)})"
            )
            screenshot("failure")
        except Exception:  # noqa: BLE001 -- diagnostics must not prevent owned-process cleanup
            results["diagnostic_unavailable"] = True
    finally:
        browser_connections.close()
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)
        results["owned_processes_stopped"] = all(
            child.poll() is not None for child in children
        )
        (folder / "private.json").unlink(missing_ok=True)
        (folder / "results.json").write_text(json.dumps(results, indent=2))
        print("Private audit evidence:", folder)
        print(json.dumps(results, indent=2))
    return bool(results.get("completed"))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "server":
        server(Path(sys.argv[2]))
    else:
        raise SystemExit(0 if run() else 1)

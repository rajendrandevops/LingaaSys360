"""Authorized local recovery-account and foreground-agent HTTP verification.

Retains the test administrator and device. Never resets credentials or drops data.
Secrets are saved only in ACL-restricted, ignored .local-recovery/admin.json.
"""

import importlib.util
import json
import secrets
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))
from app.domains.auth.service import _totp_code
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import WindowsDpapiCredentialStore
from lingaasys_agent.enrollment import enroll
from lingaasys_agent.heartbeat import HeartbeatLoop, send_heartbeat
from lingaasys_agent.state import StateStore
from lingaasys_agent.transport import UrlLibTransport

BASE = "http://127.0.0.1:8000/api/v1"
LOCAL = ROOT / ".local-recovery"
AUTH = LOCAL / "admin.json"
STAGE = "preflight"


def stage(value):
    global STAGE
    STAGE = value
    print(f"Live check: {value}", flush=True)


def request(client, method, route, *, expected=200, **kwargs):
    response = client.request(method, BASE + route, **kwargs)
    if response.status_code != expected:
        raise RuntimeError(f"HTTP {response.status_code} at {route}; response suppressed")
    return response


def save(credentials):
    AUTH.write_text(json.dumps(credentials), encoding="utf-8")


def totp(credentials):
    # Respect anti-replay; wait for the next real timestep, never change the clock.
    last_step = credentials.get("last_totp_step", -1)
    while int(time.time()) // 30 <= last_step:
        time.sleep(0.25)
    step = int(time.time()) // 30
    credentials["last_totp_step"] = step
    save(credentials)
    return _totp_code(credentials["totp_secret"], step)


def login(client, credentials):
    data = request(client, "POST", "/auth/login", json={
        "username": credentials["username"], "password": credentials["password"],
    }).json()["data"]
    if data["authentication_state"] == "second_factor_required":
        pending = data["pending_token"]
        request(client, "GET", "/auth/me", expected=401,
                headers={"Authorization": f"Bearer {pending}"})
        data = request(client, "POST", "/auth/challenge/verify", json={
            "pending_token": pending, "code": totp(credentials),
        }).json()["data"]
    if data["authentication_state"] != "authenticated":
        raise RuntimeError("Unexpected authentication state; no security override attempted")
    return data


def main():
    if subprocess.run(["git", "check-ignore", "-q", str(AUTH)], cwd=ROOT, check=False).returncode:
        raise RuntimeError("Secret storage is not Git-ignored")
    spec = importlib.util.spec_from_file_location("setup_windows", ROOT / "scripts/setup-windows-database.py")
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    headers = {"Origin": "http://127.0.0.1:5173", "X-LingaaSys-Request": "browser"}
    with httpx.Client(headers=headers, timeout=10) as client:
        status = request(client, "GET", "/bootstrap/status").json()["data"]
        if not AUTH.exists():
            if not status["bootstrap_required"]:
                raise RuntimeError("Bootstrap closed and no recovery credentials; refusing duplicate account")
            LOCAL.mkdir(exist_ok=True)
            sid = subprocess.check_output([
                "powershell.exe", "-NoProfile", "-Command",
                "[Security.Principal.WindowsIdentity]::GetCurrent().User.Value",
            ], text=True).strip()
            if not sid.startswith("S-1-"):
                raise RuntimeError("Windows identity lookup failed")
            subprocess.run([
                "icacls.exe", str(LOCAL), "/inheritance:r", "/grant:r",
                f"*{sid}:(OI)(CI)(F)", "*S-1-5-18:(OI)(CI)(F)",
                "*S-1-5-32-544:(OI)(CI)(F)",
            ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            with AUTH.open("x", encoding="utf-8"):
                pass
            helper.protect_file(AUTH)
            credentials = {"username": "local-recovery-" + secrets.token_hex(6),
                           "password": "Lr!7" + secrets.token_urlsafe(36)}
            save(credentials)
        else:
            credentials = json.loads(AUTH.read_text(encoding="utf-8"))
        if status["bootstrap_required"]:
            stage("normal administrator bootstrap")
            request(client, "POST", "/bootstrap", expected=201, json={
                "username": credentials["username"], "display_name": "Local Recovery Test Administrator",
                "password": credentials["password"], "confirm_password": credentials["password"],
            })
            assert not request(client, "GET", "/bootstrap/status").json()["data"]["bootstrap_required"]
        stage("normal login and MFA enrollment")
        login(client, credentials)
        if "recovery_codes" not in credentials:
            setup = request(client, "POST", "/auth/totp/start").json()["data"]
            credentials["totp_secret"] = parse_qs(urlparse(setup["otpauth_uri"]).query)["secret"][0]
            save(credentials)
            result = request(client, "POST", "/auth/totp/verify", json={
                "code": totp(credentials),
            }).json()["data"]
            credentials["recovery_codes"] = result["recovery_codes"]
            save(credentials)
        client.cookies.clear()
        stage("MFA login, browser cookie, session metadata")
        session = login(client, credentials)
        request(client, "GET", "/auth/me")
        metadata = request(client, "GET", "/auth/session").json()["data"]
        assert 0 < metadata["remaining_seconds"] <= metadata["timeout_seconds"]
        cookie = next(cookie for cookie in client.cookies.jar if cookie.name == "lingaasys_session")
        assert cookie.has_nonstandard_attr("HttpOnly") and cookie.get_nonstandard_attr("SameSite") == "strict"
        stage("session timeout flow invalidates cookie and bearer")
        request(client, "POST", "/auth/session-timeout", expected=204)
        request(client, "GET", "/auth/me", expected=401)
        request(client, "GET", "/auth/me", expected=401,
                headers={"Authorization": "Bearer " + session["access_token"]})
        client.cookies.clear()
        stage("fresh MFA login and authorized device enrollment")
        session = login(client, credentials)
        config = AgentConfig(server_url=BASE, allow_loopback_http=True, state_dir=LOCAL / "agent")
        config.state_dir.mkdir(exist_ok=True)
        store = StateStore(config.state_dir)
        credential_store = WindowsDpapiCredentialStore(config.state_dir)
        transport = UrlLibTransport(base_url=BASE, agent_version=config.agent_version, allow_loopback_http=True)
        if not store.load().enrolled:
            token = request(client, "POST", "/agent-enrollments", expected=201).json()["data"]["enrollment_token"]
            enrolled = enroll(config=config, token=token, state_store=store,
                              credential_store=credential_store, transport=transport)
            credentials["device_id"] = enrolled.device_id
            save(credentials)
        state = store.load()
        heartbeat = send_heartbeat(config=config, state=state, credential_store=credential_store, transport=transport)
        assert heartbeat.accepted
        stage("native inventory, Devices API, unassigned dashboard contract")
        device = request(client, "GET", f"/devices/{state.device_id}").json()["data"]
        assert device["connection_status"] == "online" and device["last_seen_at"]
        assert device["hostname"] and device["operating_system"] and device["os_version"]
        assert device["inventory_status"] in {"current", "partial"}
        devices = request(client, "GET", "/devices").json()["data"]
        assert sum(str(item["id"]) == state.device_id for item in devices) == 1
        for route in ("/employees", "/departments", "/policies"):
            request(client, "GET", route)
        stage("unreachable loopback endpoint and real HTTP reconnection")
        messages = []
        delays = []
        loop = HeartbeatLoop(config=config, state=state, credential_store=credential_store,
                             transport=UrlLibTransport(base_url="http://127.0.0.1:18099/api/v1",
                                                       agent_version=config.agent_version,
                                                       timeout_seconds=1, allow_loopback_http=True),
                             logger=messages.append, sleeper=delays.append)
        assert not loop.run_once()
        loop.transport = transport
        assert loop.run_once()
        (LOCAL / "agent-diagnostics.log").write_text("\n".join(messages) + "\n", encoding="utf-8")
        assert store.load().device_id == state.device_id
        stage("logout invalidates browser and bearer session")
        request(client, "POST", "/auth/logout", expected=204)
        request(client, "GET", "/auth/me", expected=401,
                headers={"Authorization": "Bearer " + session["access_token"]})
        print("Live authentication, timeout, logout, native DPAPI agent and Devices checks passed.")
        print("Natural idle deadline was not waited out; no clock or policy was changed.")
        print("Recovery administrator/device retained; secrets remain in restricted ignored storage.")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 -- never expose response bodies or credentials in tracebacks
        raise SystemExit(f"Live verification failed at {STAGE}; sensitive details withheld. Resources retained.") from None

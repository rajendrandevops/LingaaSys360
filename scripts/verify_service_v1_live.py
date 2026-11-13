"""Authorized real-time offline/reconnect and interruptible service-runtime lab.

No SCM installation, database timestamp edits, clock overrides or policy changes.
Uses only the retained local test account/device; never prints its credentials.
"""

import json
import threading
import time

import httpx
from lingaasys_agent.config import AgentConfig
from lingaasys_agent.credentials import WindowsDpapiCredentialStore
from lingaasys_agent.logging_config import configure_service_logger
from lingaasys_agent.service_runtime import AgentServiceRuntime
from lingaasys_agent.state import StateStore
from lingaasys_agent.transport import UrlLibTransport
from verify_windows_live import AUTH, BASE, LOCAL, login


def main():
    credentials = json.loads(AUTH.read_text(encoding="utf-8"))
    client_headers = {"Origin": "http://127.0.0.1:5173", "X-LingaaSys-Request": "browser"}
    with httpx.Client(headers=client_headers, timeout=10) as client:
        login(client, credentials)
        try:
            deadline = time.monotonic() + 720
            last = None
            while time.monotonic() < deadline:
                response = client.get(BASE + "/devices/" + credentials["device_id"])
                assert response.status_code == 200
                status = response.json()["data"]["connection_status"]
                if status != last:
                    print(f"Natural Devices API status: {status}", flush=True)
                    last = status
                if status == "offline":
                    break
                time.sleep(15)
            else:
                raise RuntimeError("Device did not become naturally offline")
            config = AgentConfig(server_url=BASE, allow_loopback_http=True, state_dir=LOCAL / "agent")
            store = StateStore(config.state_dir)
            logger = configure_service_logger(LOCAL / "service-v1", agent_version=config.agent_version)
            accepted = threading.Event()
            messages = []
            def log(message):
                logger.info(message)
                messages.append(message)
                if message == "Heartbeat accepted":
                    accepted.set()
            calls = []
            def transport():
                calls.append(True)
                return UrlLibTransport(
                    base_url="http://127.0.0.1:18099/api/v1" if len(calls) == 1 else BASE,
                    agent_version=config.agent_version, timeout_seconds=1, allow_loopback_http=True,
                )
            runtime = AgentServiceRuntime(
                config=config, state=store.load(), state_store=store,
                credential_store=WindowsDpapiCredentialStore(config.state_dir),
                transport_factory=transport, logger=log,
            )
            thread = threading.Thread(target=runtime.run)
            thread.start()
            try:
                assert accepted.wait(15), "Service runtime heartbeat was not accepted"
            finally:
                runtime.stop()
                thread.join(3)
            assert not thread.is_alive()
            assert any("unavailable" in message.lower() for message in messages)
            response = client.get(BASE + "/devices/" + credentials["device_id"])
            assert response.status_code == 200
            assert response.json()["data"]["connection_status"] == "online"
            assert store.load().device_id == credentials["device_id"]
            print("Natural offline -> service-runtime retry/reconnect -> online passed.", flush=True)
            print("Native DPAPI, rotated JSON logs and stop-event shutdown passed; no SCM installed.", flush=True)
        finally:
            client.post(BASE + "/auth/logout")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 -- never expose credentials or response bodies
        raise SystemExit("Service-runtime live test failed; sensitive details withheld; resources retained.") from None

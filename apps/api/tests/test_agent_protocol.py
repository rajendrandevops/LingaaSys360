from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password, hash_token
from app.domains.auth.service import BASE_PERMISSIONS, utc_aware
from app.models.entities import AgentEnrollment, AgentHeartbeat, Device, Permission, Role, User

PASSWORD = "AgentProtocol!Passphrase91"


def create_role_user(db, *, username: str, keys: set[str]) -> User:
    permissions = {item.key: item for item in db.scalars(select(Permission)).all()}
    for key in keys:
        if key not in permissions:
            permissions[key] = Permission(key=key, description=BASE_PERMISSIONS[key])
            db.add(permissions[key])
    role = Role(name=f"{username} role", permissions=[permissions[key] for key in keys])
    user = User(
        username=username,
        display_name=username.title(),
        email=f"{username}@example.com",
        password_hash=hash_password(PASSWORD),
        roles=[role],
    )
    db.add(user)
    db.commit()
    return user


def login_headers(client, username: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


def create_enrollment_token(client, headers) -> str:
    response = client.post("/api/v1/agent-enrollments", headers=headers)
    assert response.status_code == 201
    token = response.json()["data"]["enrollment_token"]
    assert token
    return token


def consume_enrollment(
    client,
    token: str,
    *,
    uid: str = "agent-device-001",
    hostname: str = "WIN-AGENT-001",
    operating_system: str = "Windows 11 Pro",
    agent_version: str = "0.1.0",
):
    response = client.post(
        "/api/v1/agent-enrollments/consume",
        json={
            "enrollment_token": token,
            "device_uid": uid,
            "hostname": hostname,
            "ip_address": "10.20.30.40",
            "operating_system": operating_system,
            "agent_version": agent_version,
        },
    )
    assert response.status_code == 201
    return response.json()["data"]


def heartbeat_payload(**overrides):
    payload = {
        "device_uid": "agent-device-001",
        "hostname": "WIN-AGENT-001",
        "operating_system": "Windows 11 Pro",
        "os_version": "23H2",
        "architecture": "x86_64",
        "agent_version": "0.1.0",
    }
    payload.update(overrides)
    return payload


def agent_headers(credential: str) -> dict[str, str]:
    return {"Authorization": f"LingaaSys360-Agent {credential}"}


def test_authorized_admin_can_create_enrollment_token(authenticated):
    client, session_factory, headers = authenticated
    token = create_enrollment_token(client, headers)

    with session_factory() as db:
        enrollment = db.scalar(select(AgentEnrollment))
        assert enrollment is not None
        assert enrollment.token_hash == hash_token(token)
        assert enrollment.token_hash != token
        assert token not in str(enrollment.__dict__)


def test_unauthorized_user_cannot_create_enrollment_token(api):
    client, session_factory = api
    with session_factory() as db:
        create_role_user(db, username="device-viewer", keys={"devices:view"})

    response = client.post(
        "/api/v1/agent-enrollments",
        headers=login_headers(client, "device-viewer"),
    )
    assert response.status_code == 403


def test_enrollment_token_expiration_enforced(authenticated):
    client, session_factory, headers = authenticated
    token = create_enrollment_token(client, headers)
    with session_factory() as db:
        enrollment = db.scalar(select(AgentEnrollment))
        enrollment.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()

    response = client.post(
        "/api/v1/agent-enrollments/consume",
        json={
            "enrollment_token": token,
            "device_uid": "expired-device",
            "hostname": "expired-device",
        },
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "enrollment_invalid"


def test_enrollment_token_consumed_once_and_returns_credential_once(authenticated):
    client, session_factory, headers = authenticated
    token = create_enrollment_token(client, headers)
    consumed = consume_enrollment(client, token)

    assert consumed["device_id"]
    assert consumed["agent_credential"]
    assert consumed["enrollment_status"] == "unassigned"

    reused = client.post(
        "/api/v1/agent-enrollments/consume",
        json={
            "enrollment_token": token,
            "device_uid": "agent-device-reuse",
            "hostname": "reuse-host",
        },
    )
    assert reused.status_code == 400

    with session_factory() as db:
        device = db.scalar(select(Device))
        enrollment = db.scalar(select(AgentEnrollment))
        assert enrollment.consumed_at is not None
        assert enrollment.device_id == device.id
        assert device.agent_credential_hash == hash_token(consumed["agent_credential"])
        assert device.agent_credential_hash != consumed["agent_credential"]
        assert device.enrollment_status == "unassigned"

    listed = client.get("/api/v1/devices", headers=headers).json()["data"]
    assert "agent_credential" not in listed[0]
    assert "agent_credential_hash" not in listed[0]
    assert token not in str(listed)
    assert consumed["agent_credential"] not in str(listed)


def test_replacement_uses_same_device_and_revokes_previous_credential(authenticated):
    client, session_factory, headers = authenticated
    original = consume_enrollment(client, create_enrollment_token(client, headers))
    unauthorized_reenrollment = client.post(
        "/api/v1/agent-enrollments/consume",
        json={
            "enrollment_token": create_enrollment_token(client, headers),
            "device_uid": "agent-device-001",
            "hostname": "same-host",
        },
    )
    assert unauthorized_reenrollment.status_code == 409
    created = client.post(
        "/api/v1/agent-enrollments",
        headers=headers,
        json={"replacement_device_id": original["device_id"]},
    )
    assert created.status_code == 201
    replacement = consume_enrollment(
        client, created.json()["data"]["enrollment_token"], hostname="renamed-host"
    )
    assert replacement["device_id"] == original["device_id"]
    assert replacement["agent_credential"] != original["agent_credential"]
    assert (
        client.post(
            "/api/v1/agent/heartbeat",
            headers=agent_headers(original["agent_credential"]),
            json=heartbeat_payload(),
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/agent/heartbeat",
            headers=agent_headers(replacement["agent_credential"]),
            json=heartbeat_payload(),
        ).status_code
        == 200
    )
    with session_factory() as db:
        assert db.scalar(select(Device).where(Device.device_uid == "agent-device-001")).id == UUID(
            original["device_id"]
        )
        assert len(db.scalars(select(Device)).all()) == 1

    assert (
        client.post(
            f"/api/v1/devices/{original['device_id']}/agent-credential/revoke", headers=headers
        ).status_code
        == 204
    )
    assert (
        client.post(
            "/api/v1/agent/heartbeat",
            headers=agent_headers(replacement["agent_credential"]),
            json=heartbeat_payload(),
        ).status_code
        == 401
    )
    detail = client.get(f"/api/v1/devices/{original['device_id']}", headers=headers).json()["data"]
    assert detail["enrollment_status"] == "needs_attention"


def test_heartbeat_requires_agent_credential(authenticated):
    client, _, headers = authenticated
    token = create_enrollment_token(client, headers)
    consume_enrollment(client, token)

    assert client.post("/api/v1/agent/heartbeat", json=heartbeat_payload()).status_code == 401
    assert (
        client.post(
            "/api/v1/agent/heartbeat",
            headers=agent_headers("invalid-agent-credential"),
            json=heartbeat_payload(),
        ).status_code
        == 401
    )


def test_valid_heartbeat_updates_server_authoritative_device_state(authenticated):
    client, session_factory, headers = authenticated
    token = create_enrollment_token(client, headers)
    consumed = consume_enrollment(client, token)
    before = datetime.now(UTC)

    response = client.post(
        "/api/v1/agent/heartbeat",
        headers=agent_headers(consumed["agent_credential"]),
        json=heartbeat_payload(
            hostname="WIN-AGENT-001-RENAMED",
            operating_system="Windows 11 Enterprise",
            agent_version="0.1.1",
            employee_id="not-allowed",
            department_id="not-allowed",
            connection_status="offline",
            last_seen_at="2001-01-01T00:00:00Z",
        ),
    )
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["device_id"] == consumed["device_id"]
    assert data["connection_status"] == "online"
    assert data["next_heartbeat_seconds"] == 60

    with session_factory() as db:
        device = db.get(Device, UUID(consumed["device_id"]))
        assert device.hostname == "WIN-AGENT-001-RENAMED"
        assert device.operating_system == "Windows 11 Enterprise"
        assert device.agent_version == "0.1.1"
        assert device.connection_status == "online"
        assert utc_aware(device.last_seen_at) >= before
        assert device.assignments == []
        heartbeat = db.scalar(select(AgentHeartbeat))
        assert heartbeat is not None
        assert heartbeat.safe_metadata["os_version"] == "23H2"
        assert heartbeat.safe_metadata["architecture"] == "x86_64"
        assert heartbeat.health_status == "unknown"

    device_api = client.get(f"/api/v1/devices/{consumed['device_id']}", headers=headers).json()[
        "data"
    ]
    assert device_api["employee_id"] is None
    assert device_api["department_id"] is None


def test_heartbeat_health_requires_explicit_diagnostics_and_inventory_is_distinct(authenticated):
    client, session_factory, headers = authenticated
    consumed = consume_enrollment(client, create_enrollment_token(client, headers))
    agent = agent_headers(consumed["agent_credential"])
    payload = heartbeat_payload(
        local_ip_addresses=["10.20.30.40", "fd00::1"],
        inventory_status="current",
        service_status="running",
        policy_sync_status="not_supported",
        queue_depth=0,
    )
    assert client.post("/api/v1/agent/heartbeat", headers=agent, json=payload).status_code == 200
    detail = client.get(f"/api/v1/devices/{consumed['device_id']}", headers=headers).json()["data"]
    assert detail["agent_health"] == "healthy"
    assert detail["local_ip_addresses"] == ["10.20.30.40", "fd00::1"]
    assert detail["inventory_updated_at"] is not None
    assert detail["observed_source_ip"] not in detail["local_ip_addresses"]
    assert detail["connection_status"] == "online"
    with session_factory() as db:
        heartbeat = db.scalar(select(AgentHeartbeat).order_by(AgentHeartbeat.received_at.desc()))
        assert heartbeat.health_status == "healthy"

    payload["queue_depth"] = 12
    payload["diagnostic_codes"] = ["queue_backlog"]
    assert client.post("/api/v1/agent/heartbeat", headers=agent, json=payload).status_code == 200
    detail = client.get(f"/api/v1/devices/{consumed['device_id']}", headers=headers).json()["data"]
    assert detail["agent_health"] == "degraded"
    assert detail["queue_depth"] == 12

    payload["inventory_status"] = "error"
    payload["diagnostic_codes"] = ["inventory_unavailable"]
    assert client.post("/api/v1/agent/heartbeat", headers=agent, json=payload).status_code == 200
    detail = client.get(f"/api/v1/devices/{consumed['device_id']}", headers=headers).json()["data"]
    assert detail["agent_health"] == "error"


def test_legacy_heartbeat_without_diagnostics_is_not_reported_healthy(authenticated):
    client, session_factory, headers = authenticated
    consumed = consume_enrollment(client, create_enrollment_token(client, headers))
    with session_factory() as db:
        db.add(
            AgentHeartbeat(
                device_id=UUID(consumed["device_id"]),
                agent_version="legacy",
                health_status="healthy",
                safe_metadata={"hostname": "legacy-host"},
            )
        )
        db.commit()
    detail = client.get(f"/api/v1/devices/{consumed['device_id']}", headers=headers).json()["data"]
    assert detail["agent_health"] == "unknown"
    assert detail["inventory_status"] == "unknown"


def test_heartbeat_rejects_unbounded_or_invalid_inventory(authenticated):
    client, _, headers = authenticated
    consumed = consume_enrollment(client, create_enrollment_token(client, headers))
    agent = agent_headers(consumed["agent_credential"])
    for invalid in (
        {"local_ip_addresses": ["not-an-ip"]},
        {"local_ip_addresses": ["10.0.0.1"] * 33},
        {"diagnostic_codes": ["private-secret-value"]},
        {"queue_depth": -1},
    ):
        response = client.post(
            "/api/v1/agent/heartbeat", headers=agent, json=heartbeat_payload(**invalid)
        )
        assert response.status_code == 422
        assert "private-secret-value" not in response.text


def test_device_credential_cannot_act_as_another_device(authenticated):
    client, _, headers = authenticated
    token_a = create_enrollment_token(client, headers)
    device_a = consume_enrollment(client, token_a, uid="agent-device-a", hostname="host-a")
    token_b = create_enrollment_token(client, headers)
    consume_enrollment(client, token_b, uid="agent-device-b", hostname="host-b")

    response = client.post(
        "/api/v1/agent/heartbeat",
        headers=agent_headers(device_a["agent_credential"]),
        json=heartbeat_payload(device_uid="agent-device-b", hostname="host-b"),
    )
    assert response.status_code == 401


def test_online_offline_status_uses_server_last_seen(authenticated):
    client, session_factory, headers = authenticated
    token = create_enrollment_token(client, headers)
    consumed = consume_enrollment(client, token)

    heartbeat = client.post(
        "/api/v1/agent/heartbeat",
        headers=agent_headers(consumed["agent_credential"]),
        json=heartbeat_payload(),
    )
    assert heartbeat.status_code == 200
    recent = client.get(f"/api/v1/devices/{consumed['device_id']}", headers=headers)
    assert recent.json()["data"]["connection_status"] == "online"

    with session_factory() as db:
        device = db.get(Device, UUID(consumed["device_id"]))
        # Stay beyond the offline boundary instead of depending on clock jitter
        # around exactly two configured threshold windows.
        device.last_seen_at = datetime.now(UTC) - timedelta(
            seconds=2 * get_settings().agent_offline_threshold_seconds + 60
        )
        device.connection_status = "online"
        db.commit()

    stale = client.get(f"/api/v1/devices/{consumed['device_id']}", headers=headers)
    assert stale.json()["data"]["connection_status"] == "offline"

    back_online = client.post(
        "/api/v1/agent/heartbeat",
        headers=agent_headers(consumed["agent_credential"]),
        json=heartbeat_payload(),
    )
    assert back_online.status_code == 200
    refreshed = client.get(f"/api/v1/devices/{consumed['device_id']}", headers=headers)
    assert refreshed.json()["data"]["connection_status"] == "online"


def test_same_clock_tick_heartbeats_preserve_latest_health(authenticated, monkeypatch):
    from app.domains.devices import service

    client, sessions, headers = authenticated
    consumed = consume_enrollment(client, create_enrollment_token(client, headers))
    fixed = datetime.now(UTC)

    class FixedClock:
        @staticmethod
        def now(tz):
            return fixed

    monkeypatch.setattr(service, "datetime", FixedClock)
    payload = heartbeat_payload(inventory_status="current", service_status="running",
                                policy_sync_status="not_supported", queue_depth=0)
    agent = agent_headers(consumed["agent_credential"])
    assert client.post("/api/v1/agent/heartbeat", headers=agent, json=payload).status_code == 200
    payload["inventory_status"] = "error"
    assert client.post("/api/v1/agent/heartbeat", headers=agent, json=payload).status_code == 200
    with sessions() as db:
        receipts = list(db.scalars(select(AgentHeartbeat).order_by(AgentHeartbeat.received_at)))
        assert len(receipts) == 2 and receipts[1].received_at > receipts[0].received_at
    detail = client.get(f"/api/v1/devices/{consumed['device_id']}", headers=headers)
    assert detail.json()["data"]["agent_health"] == "error"


def test_device_reads_do_not_write_status_and_distinguish_missing_heartbeat(authenticated):
    client, session_factory, headers = authenticated
    consumed = consume_enrollment(client, create_enrollment_token(client, headers))
    device_id = UUID(consumed["device_id"])

    first = client.get(f"/api/v1/devices/{device_id}", headers=headers)
    assert first.status_code == 200
    assert first.json()["data"]["connection_status"] == "never_connected"
    summary = client.get("/api/v1/monitoring/summary", headers=headers)
    assert summary.status_code == 200
    assert summary.json()["data"]["never_connected_devices"] == 1
    # The Offline card consistently includes every non-online device, including never connected.
    assert summary.json()["data"]["offline_devices"] == 1

    with session_factory() as db:
        device = db.get(Device, device_id)
        device.last_seen_at = datetime.now(UTC) - timedelta(minutes=7)
        device.connection_status = "online"
        db.commit()

    stale = client.get(f"/api/v1/devices/{device_id}", headers=headers)
    assert stale.json()["data"]["connection_status"] == "stale"
    with session_factory() as db:
        assert db.get(Device, device_id).connection_status == "online"


def test_platform_metadata_supports_windows_without_blocking_future_platforms(authenticated):
    client, session_factory, headers = authenticated
    windows = consume_enrollment(
        client,
        create_enrollment_token(client, headers),
        uid="agent-windows",
        hostname="win-host",
        operating_system="Windows 11",
    )
    macos = consume_enrollment(
        client,
        create_enrollment_token(client, headers),
        uid="agent-macos",
        hostname="mac-host",
        operating_system="macOS 15",
    )
    linux = consume_enrollment(
        client,
        create_enrollment_token(client, headers),
        uid="agent-linux",
        hostname="linux-host",
        operating_system="Ubuntu 24.04",
    )

    assert windows["device_id"] != macos["device_id"] != linux["device_id"]
    with session_factory() as db:
        systems = {item.operating_system for item in db.scalars(select(Device)).all()}
    assert {"Windows 11", "macOS 15", "Ubuntu 24.04"}.issubset(systems)


def test_heartbeat_rate_limiting_per_device(authenticated):
    """Per-device heartbeat rate limiting allows burst but enforces limit."""
    client, _, headers = authenticated
    token = create_enrollment_token(client, headers)
    consumed = consume_enrollment(client, token)
    device_uid = consumed["device_uid"]
    agent_cred = consumed["agent_credential"]
    agent_h = agent_headers(agent_cred)

    # Normal heartbeat should succeed
    for i in range(3):
        resp = client.post(
            "/api/v1/agent/heartbeat",
            headers=agent_h,
            json=heartbeat_payload(device_uid=device_uid),
        )
        assert resp.status_code == 200, f"Heartbeat {i} failed: {resp.text}"

    # Exceed rate limit (HEARTBEAT_RATE_LIMIT_MAX = 5 per 30s window)
    # We've done 3, need 2 more to hit limit (5 total)
    for i in range(2):
        resp = client.post(
            "/api/v1/agent/heartbeat",
            headers=agent_h,
            json=heartbeat_payload(device_uid=device_uid),
        )
        assert resp.status_code == 200, f"Heartbeat burst {i} failed: {resp.text}"

    # Next should be rate limited
    resp = client.post(
        "/api/v1/agent/heartbeat", headers=agent_h, json=heartbeat_payload(device_uid=device_uid)
    )
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "heartbeat_rate_limited"
    assert "Retry-After" in resp.headers


def test_heartbeat_rate_limit_is_per_device_not_global(authenticated):
    """Rate limit is per-device, not global across all devices."""
    client, _, headers = authenticated

    # Create two devices
    token1 = create_enrollment_token(client, headers)
    dev1 = consume_enrollment(client, token1, uid="device-rate-1", hostname="host-1")
    token2 = create_enrollment_token(client, headers)
    dev2 = consume_enrollment(client, token2, uid="device-rate-2", hostname="host-2")

    agent_h1 = agent_headers(dev1["agent_credential"])
    agent_h2 = agent_headers(dev2["agent_credential"])

    # Exhaust device 1's quota
    for _ in range(5):
        assert (
            client.post(
                "/api/v1/agent/heartbeat",
                headers=agent_h1,
                json=heartbeat_payload(device_uid=dev1["device_uid"]),
            ).status_code
            == 200
        )
    assert (
        client.post(
            "/api/v1/agent/heartbeat",
            headers=agent_h1,
            json=heartbeat_payload(device_uid=dev1["device_uid"]),
        ).status_code
        == 429
    )

    # Device 2 should still work
    for _ in range(5):
        assert (
            client.post(
                "/api/v1/agent/heartbeat",
                headers=agent_h2,
                json=heartbeat_payload(device_uid=dev2["device_uid"]),
            ).status_code
            == 200
        )

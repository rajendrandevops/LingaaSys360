from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select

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

    device_api = client.get(
        f"/api/v1/devices/{consumed['device_id']}", headers=headers
    ).json()["data"]
    assert device_api["employee_id"] is None
    assert device_api["department_id"] is None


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
        device.last_seen_at = datetime.now(UTC) - timedelta(minutes=10)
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

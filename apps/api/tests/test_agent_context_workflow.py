"""Isolated lifecycle lookup and contextual security regression checks."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from test_agent_protocol import (
    agent_headers,
    consume_enrollment,
    create_enrollment_token,
    heartbeat_payload,
)
from test_department_scope import fixture_user

from app.domains.devices.directory import inventory_filters
from app.models.entities import AgentHeartbeat, AuditLog, AuthSession, Device


def test_latest_local_ip_lookup_is_exact_scoped_and_read_only(authenticated):
    client, sessions, headers = authenticated
    enrolled = consume_enrollment(
        client, create_enrollment_token(client, headers), uid="context-ip-lookup"
    )
    identity = uuid.UUID(enrolled["device_id"])
    with sessions() as db:
        for index, addresses in enumerate((["10.20.30.1"], ["10.20.30.10", "fd00::1"])):
            db.add(
                AgentHeartbeat(
                    device_id=identity,
                    agent_version="fixture-1",
                    health_status="healthy",
                    received_at=datetime.now(UTC) - timedelta(minutes=2 - index),
                    safe_metadata={"local_ip_addresses": addresses},
                )
            )
        db.commit()
        before = (
            len(list(db.scalars(select(AuditLog)))),
            len(list(db.scalars(select(AgentHeartbeat)))),
        )
    for query, expected in (
        ("10.20.30.10", 1),
        ("fd00:0:0:0:0:0:0:1", 1),
        ("10.20.30.1", 0),
        ("192.0.2.9", 0),
    ):
        response = client.get("/api/v1/devices/directory", headers=headers, params={"q": query})
        assert response.status_code == 200
        assert response.json()["data"]["total"] == expected
        assert response.json()["data"]["counts"]["Unassigned"] == expected
    with sessions() as db:
        assert list(db.scalars(select(Device).where(*inventory_filters([], q="10.20.30.10")))) == []
        assert (
            list(
                db.scalars(
                    select(Device).where(*inventory_filters([uuid.uuid4()], q="10.20.30.10"))
                )
            )
            == []
        )
        assert before == (
            len(list(db.scalars(select(AuditLog)))),
            len(list(db.scalars(select(AgentHeartbeat)))),
        )


def test_context_revocation_rejects_stale_mfa_without_mutation(authenticated):
    client, sessions, headers = authenticated
    enrolled = consume_enrollment(client, create_enrollment_token(client, headers))
    with sessions() as db:
        for session in db.scalars(
            select(AuthSession).where(AuthSession.authentication_strength == "mfa")
        ):
            session.created_at = datetime.now(UTC) - timedelta(minutes=6)
        db.commit()
    response = client.post(
        f"/api/v1/devices/{enrolled['device_id']}/agent-credential/revoke", headers=headers
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "fresh_mfa_required"
    assert (
        client.post(
            "/api/v1/agent/heartbeat",
            headers=agent_headers(enrolled["agent_credential"]),
            json=heartbeat_payload(),
        ).status_code
        == 200
    )
    with sessions() as db:
        assert not db.scalar(select(AuditLog).where(AuditLog.action == "agent.credential_revoked"))


def test_context_revocation_denies_unprivileged_user_and_audits_root(authenticated):
    client, sessions, root = authenticated
    enrolled = consume_enrollment(client, create_enrollment_token(client, root))
    manager_id, manager = fixture_user(
        client, sessions, username="context-manager", role_name="Department Manager"
    )
    path = f"/api/v1/devices/{enrolled['device_id']}/agent-credential/revoke"
    assert client.post(path, headers=manager).status_code == 403
    # Separate role enforcement from the fresh-MFA gate in this isolated fixture.
    with sessions() as db:
        for session in db.scalars(
            select(AuthSession).where(AuthSession.user_id == uuid.UUID(manager_id))
        ):
            session.authentication_strength = "mfa"
        db.commit()
    assert client.post(path, headers=manager).status_code == 403
    assert client.post(path, headers=root).status_code == 204
    assert (
        client.post(
            "/api/v1/agent/heartbeat",
            headers=agent_headers(enrolled["agent_credential"]),
            json=heartbeat_payload(),
        ).status_code
        == 401
    )
    with sessions() as db:
        device = db.get(Device, uuid.UUID(enrolled["device_id"]))
        assert device is not None and device.agent_credential_hash is None
        events = list(
            db.scalars(select(AuditLog).where(AuditLog.action == "agent.credential_revoked"))
        )
        assert len(events) == 1 and events[0].target_id == enrolled["device_id"]

"""Actual legacy API correction; not qualification of durable MSI transactions."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from test_agent_protocol import agent_headers, consume_enrollment
from test_employee_agent_security import make_employee

from app.models.entities import AgentUninstallAuthorization, AuditLog, User


@pytest.mark.parametrize("change", ["demoted", "inactive", "deleted", "password_reset"])
def test_issuer_authority_loss_retires_pending_removal_grant(authenticated, change):
    client, sessions, headers = authenticated
    _, employee = make_employee(client, headers)
    token = client.post(
        f"/api/v1/employees/id/{employee['id']}/agent-enrollments", headers=headers
    ).json()["data"]["enrollment_token"]
    device = consume_enrollment(client, token)
    issued = client.post(
        f"/api/v1/employees/id/{employee['id']}/devices/{device['device_id']}/agent-uninstall-authorizations",
        headers=headers,
    )
    assert issued.status_code == 201
    code = issued.json()["data"]["authorization_code"]
    with sessions() as db:
        user = db.scalar(select(User).where(User.is_super_admin.is_(True)))
        issuer_id = user.id
        if change == "demoted":
            user.is_super_admin = False
        elif change == "inactive":
            user.is_active = False
        elif change == "deleted":
            user.deleted_at = datetime.now(UTC)
        else:
            user.password_change_required = True
        db.commit()
    request = dict(
        headers=agent_headers(device["agent_credential"]),
        json={"authorization_code": code},
    )
    result = client.post("/api/v1/agent/uninstall-authorizations/consume", **request)
    assert result.status_code == 401
    assert code not in result.text
    with sessions() as db:
        grant = db.scalar(select(AgentUninstallAuthorization))
        assert grant.used_at is None and grant.revoked_at is not None
        assert (
            db.scalar(
                select(AuditLog).where(AuditLog.action == "agent.uninstall_authorization_rejected")
            )
            is not None
        )
        # Restoring authority must not resurrect a code already rejected/retired.
        user = db.get(User, issuer_id)
        user.is_super_admin = user.is_active = True
        user.deleted_at = None
        user.password_change_required = False
        db.commit()
    assert (
        client.post("/api/v1/agent/uninstall-authorizations/consume", **request).status_code == 401
    )

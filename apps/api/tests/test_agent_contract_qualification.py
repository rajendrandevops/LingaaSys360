"""Existing issuance authority must fail before creating any uninstall grant."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from test_agent_protocol import consume_enrollment
from test_employee_agent_security import make_employee

from app.models.entities import AgentUninstallAuthorization, AuthSession, User


@pytest.mark.parametrize("reason", ["nonroot", "stale_mfa"])
def test_uninstall_issuance_requires_current_root_and_fresh_mfa(authenticated, reason):
    client, sessions, headers = authenticated
    _, employee = make_employee(client, headers)
    enrollment = client.post(
        f"/api/v1/employees/id/{employee['id']}/agent-enrollments", headers=headers
    )
    assert enrollment.status_code == 201
    device = consume_enrollment(client, enrollment.json()["data"]["enrollment_token"])
    with sessions() as db:
        if reason == "nonroot":
            db.scalar(select(User).where(User.is_super_admin.is_(True))).is_super_admin = False
        else:
            db.scalar(select(AuthSession)).created_at = datetime.now(UTC) - timedelta(minutes=6)
        db.commit()
    result = client.post(
        f"/api/v1/employees/id/{employee['id']}/devices/{device['device_id']}/agent-uninstall-authorizations",
        headers=headers,
    )
    assert result.status_code == 403
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(AgentUninstallAuthorization)) == 0

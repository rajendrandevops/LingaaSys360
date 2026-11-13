"""Dashboard, inventory and user directory contracts against isolated fixtures."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from test_department_scope import fixture_department, fixture_device, fixture_employee, fixture_user

from app.core.config import get_settings
from app.domains.devices.directory import inventory_counts
from app.domains.devices.service import observed_connection_status
from app.models.entities import AgentHeartbeat, Alert, Device, Role, User


def test_dashboard_device_categories_match_directory_and_transitions(authenticated):
    client, sessions, headers = authenticated
    now = datetime.now(UTC)
    threshold = get_settings().agent_offline_threshold_seconds
    with sessions() as db:
        for index, factor in enumerate((None, 0, 1.5, 3, -3)):
            db.add(
                Device(
                    device_uid=f"fixture-{index}",
                    hostname=f"Fixture {index}",
                    last_seen_at=None
                    if factor is None
                    else now - timedelta(seconds=threshold * factor),
                )
            )
        db.commit()
    summary = client.get("/api/v1/monitoring/summary", headers=headers).json()["data"]
    for key, view in (
        ("managed_devices", "All Devices"),
        ("online_devices", "Online"),
        ("offline_devices", "Offline"),
        ("stale_devices", "Stale"),
        ("never_connected_devices", "Never Connected"),
        ("unassigned_devices", "Unassigned"),
    ):
        result = client.get("/api/v1/devices/directory", params={"view": view}, headers=headers)
        assert result.status_code == 200
        data = result.json()["data"]
        assert summary[key] == data["total"] == len(data["items"]) == data["counts"][view]
    assert summary["online_devices"] == 1 and summary["offline_devices"] == 4
    with sessions() as db:
        device = db.scalar(select(Device).where(Device.device_uid == "fixture-1"))
        device.last_seen_at = now - timedelta(seconds=threshold * 3)
        db.commit()
    assert (
        client.get("/api/v1/monitoring/summary", headers=headers).json()["data"]["online_devices"]
        == 0
    )
    assert (
        client.get("/api/v1/devices/directory?view=Offline", headers=headers).json()["data"][
            "total"
        ]
        == 5
    )


def test_assignment_totals_agree_across_department_employee_dashboard_and_devices(authenticated):
    client, _, headers = authenticated
    department = fixture_department(client, headers, "Counts")
    employee = fixture_employee(client, headers, department["id"], "COUNT-01")
    device_id = fixture_device(client, headers, "COUNT-PC", employee["id"])

    def totals():
        return [
            client.get("/api/v1/departments/directory", headers=headers).json()["data"]["items"][0][
                "device_count"
            ],
            client.get("/api/v1/employees/directory", headers=headers).json()["data"]["counts"][
                "assigned_devices"
            ],
            client.get("/api/v1/monitoring/summary", headers=headers).json()["data"][
                "assigned_devices"
            ],
            client.get("/api/v1/devices/directory", headers=headers).json()["data"]["counts"][
                "Assigned"
            ],
        ]

    assert totals() == [1, 1, 1, 1]
    assert (
        client.delete(f"/api/v1/devices/{device_id}/assignment", headers=headers).status_code == 204
    )
    assert totals() == [0, 0, 0, 0]


def test_exact_category_boundaries_match_observed_status(authenticated):
    _, sessions, _ = authenticated
    now = datetime.now(UTC)
    threshold = get_settings().agent_offline_threshold_seconds
    with sessions() as db:
        for index, factor in enumerate((-2, -1, 0, 1, 2, 3)):
            device = Device(
                device_uid=f"boundary-{index}",
                hostname="Boundary",
                last_seen_at=now - timedelta(seconds=threshold * factor),
            )
            db.add(device)
        db.commit()
        counts = inventory_counts(db, [], now)
        rows = list(db.scalars(select(Device)))
        assert counts["Online"] == sum(
            observed_connection_status(item, now=now) == "online" for item in rows
        )
        assert counts["Stale"] == sum(
            observed_connection_status(item, now=now) == "stale" for item in rows
        )
        assert counts["Offline"] == len(rows) - counts["Online"]


def test_device_paging_search_health_and_limits(authenticated):
    client, sessions, headers = authenticated
    with sessions() as db:
        for index in range(25):
            db.add(Device(device_uid=f"page-{index:02}", hostname=f"Page {index:02}"))
        db.flush()
        item = db.scalar(select(Device).where(Device.device_uid == "page-00"))
        db.add(
            AgentHeartbeat(
                device_id=item.id,
                agent_version="fixture-1",
                health_status="error",
                safe_metadata={"inventory_status": "error", "service_status": "error"},
            )
        )
        db.commit()
    first = client.get("/api/v1/devices/directory", headers=headers).json()["data"]
    second = client.get("/api/v1/devices/directory?page=2", headers=headers).json()["data"]
    assert len(first["items"]) == 20 and len(second["items"]) == 5 and first["total"] == 25
    assert not {row["id"] for row in first["items"]} & {row["id"] for row in second["items"]}
    assert (
        client.get("/api/v1/devices/directory?q=%25", headers=headers).json()["data"]["total"] == 0
    )
    unhealthy = client.get(
        "/api/v1/devices/directory?view=Needs%20Attention", headers=headers
    ).json()["data"]
    assert unhealthy["total"] == 1 and unhealthy["items"][0]["service_status"] == "error"
    assert first["items"][1]["agent_health"] == "unknown"
    for query in ("page=0", "page_size=101", "view=Invented"):
        assert client.get("/api/v1/devices/directory?" + query, headers=headers).status_code == 422


def test_summary_organization_scope_and_date_validation(authenticated):
    client, sessions, root = authenticated
    north = fixture_department(client, root, "North")
    south = fixture_department(client, root, "South")
    fixture_employee(client, root, north["id"], "N-01")
    fixture_employee(client, root, south["id"], "S-01")
    identity, _ = fixture_user(
        client, sessions, username="phase2-scope", role_name="Department Manager"
    )
    assert (
        client.put(
            f"/api/v1/admin/users/{identity}/departments",
            headers=root,
            json={"department_ids": [north["id"]]},
        ).status_code
        == 200
    )
    login = client.post(
        "/api/v1/auth/login", json={"username": "phase2-scope", "password": "Fixture!Password42"}
    )
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    summary = client.get("/api/v1/monitoring/summary", headers=headers).json()["data"]
    assert summary["departments"] == summary["employees"] == 1
    assert (
        client.get(
            f"/api/v1/devices/directory?department_id={south['id']}", headers=headers
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/monitoring/summary?date_from=2026-10-16&date_to=2026-10-15", headers=root
        ).status_code
        == 422
    )
    assert (
        client.get("/api/v1/monitoring/summary?date_from=invalid", headers=root).status_code == 422
    )
    assert (
        client.get(
            "/api/v1/monitoring/summary?date_from=2026-10-01&date_to=2026-10-15", headers=root
        ).status_code
        == 200
    )


def test_dashboard_record_dates_use_event_time_and_inclusive_utc_days(authenticated):
    client, sessions, headers = authenticated
    with sessions() as db:
        for instant in (
            datetime(2026, 10, 14, 23, 59, tzinfo=UTC),
            datetime(2026, 10, 15, tzinfo=UTC),
            datetime(2026, 10, 15, 23, 59, 59, tzinfo=UTC),
            datetime(2026, 10, 16, tzinfo=UTC),
        ):
            db.add(
                Alert(
                    severity="info",
                    rule_name="Fixture rule",
                    event_summary="Private date fixture",
                    occurred_at=instant,
                )
            )
        db.commit()
    result = client.get(
        "/api/v1/monitoring/summary?date_from=2026-10-15&date_to=2026-10-15", headers=headers
    ).json()["data"]
    assert result["open_alerts"] == 2
    assert (
        client.get("/api/v1/monitoring/summary", headers=headers).json()["data"]["open_alerts"] == 4
    )
    assert (
        client.get("/api/v1/monitoring/summary?date_to=9999-12-31", headers=headers).status_code
        == 422
    )


def test_role_catalog_reads_do_not_change_grants_or_commit(authenticated):
    client, sessions, headers = authenticated
    with sessions() as db:
        role = db.scalar(select(Role).where(Role.name == "Administrator"))
        role.permissions = []
        db.commit()
        identity = role.id
    for path in ("/api/v1/admin/roles", "/api/v1/admin/permissions"):
        assert client.get(path, headers=headers).status_code == 200
    with sessions() as db:
        assert db.get(Role, identity).permissions == []


def test_user_directory_and_security_mutations_preserve_root(authenticated):
    client, sessions, headers = authenticated
    role = next(
        item
        for item in client.get("/api/v1/admin/roles", headers=headers).json()["data"]
        if item["name"] == "Auditor / Read Only"
    )
    with sessions() as db:
        actor = db.scalar(select(User).where(User.is_super_admin.is_(True)))
        # Fixture hashes are never used to authenticate these pagination-only records.
        for index in range(22):
            db.add(
                User(
                    username=f"fixture-user-{index:02}",
                    display_name=f"Fixture {index:02}",
                    password_hash=actor.password_hash,
                    roles=[db.get(Role, uuid.UUID(role["id"]))],
                )
            )
        db.commit()
    result = client.get("/api/v1/admin/users/directory", headers=headers).json()["data"]
    assert result["total"] == 22 and len(result["items"]) == 20
    assert all(not row["is_super_admin"] for row in result["items"])
    assert (
        len(
            client.get("/api/v1/admin/users/directory?page=2", headers=headers).json()["data"][
                "items"
            ]
        )
        == 2
    )
    target = result["items"][0]
    assert (
        client.patch(
            f"/api/v1/admin/users/{target['id']}", headers=headers, json={"is_active": False}
        ).status_code
        == 200
    )
    assert (
        client.get("/api/v1/admin/users/directory?status=disabled", headers=headers).json()["data"][
            "total"
        ]
        == 1
    )
    assert (
        client.get("/api/v1/admin/users/directory?q=%25", headers=headers).json()["data"]["total"]
        == 0
    )
    assert (
        client.get(
            "/api/v1/admin/users/directory", params={"role_id": role["id"]}, headers=headers
        ).json()["data"]["total"]
        == 22
    )
    assert (
        client.patch(
            f"/api/v1/admin/users/{actor.id}", headers=headers, json={"is_active": False}
        ).status_code
        == 409
    )
    assert client.get("/api/v1/admin/users/directory").status_code == 401


@pytest.mark.parametrize(
    "payload",
    [{"display_name": " "}, {"display_name": None}, {"role_ids": []}, {"is_active": None}],
)
def test_invalid_user_update_is_rejected(authenticated, payload):
    client, sessions, root = authenticated
    identity, _ = fixture_user(
        client, sessions, username="phase2-invalid", role_name="Department Manager"
    )
    assert (
        client.patch(f"/api/v1/admin/users/{identity}", headers=root, json=payload).status_code
        == 422
    )

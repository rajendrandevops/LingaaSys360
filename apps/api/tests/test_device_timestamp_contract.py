"""Persisted device timestamps must remain usable by the strict timezone UI."""

from datetime import UTC, datetime

from app.models.entities import Device


def test_persisted_timestamps_are_timezone_qualified_across_device_views(authenticated):
    client, sessions, headers = authenticated
    with sessions() as db:
        device = Device(
            device_uid="synthetic-timestamp-contract",
            hostname="TIMESTAMP-TEST",
            first_seen_at=datetime(2026, 1, 1, 10, 30),
            last_seen_at=datetime(2026, 1, 2, 11, 45),
        )
        db.add(device)
        db.commit()
        device_id = str(device.id)
    department = client.post(
        "/api/v1/departments", headers=headers, json={"name": "Timestamp Team"}
    )
    assert department.status_code == 201
    employee = client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "employee_code": "TIME-01",
            "display_name": "Synthetic Timestamp Employee",
            "category": "Employee",
            "department_id": department.json()["data"]["id"],
        },
    )
    assert employee.status_code == 201
    employee_id = employee.json()["data"]["id"]
    assigned = client.post(
        f"/api/v1/devices/{device_id}/assignment",
        headers=headers,
        json={"employee_id": employee_id},
    )
    assert assigned.status_code == 201
    detail = client.get(f"/api/v1/devices/{device_id}", headers=headers).json()["data"]
    directory = client.get("/api/v1/devices/directory", headers=headers).json()["data"]["items"][0]
    employee_device = client.get(f"/api/v1/employees/id/{employee_id}", headers=headers).json()[
        "data"
    ]["devices"][0]
    for view in (assigned.json()["data"], detail, directory, employee_device):
        for field, expected in (
            ("first_seen_at", datetime(2026, 1, 1, 10, 30, tzinfo=UTC)),
            ("last_seen_at", datetime(2026, 1, 2, 11, 45, tzinfo=UTC)),
        ):
            observed = datetime.fromisoformat(view[field].replace("Z", "+00:00"))
            assert observed.tzinfo is not None
            assert observed == expected
    with sessions() as db:
        db.get(Device, device.id).last_seen_at = None
        db.commit()
    assert (
        client.get(f"/api/v1/devices/{device_id}", headers=headers).json()["data"]["last_seen_at"]
        is None
    )

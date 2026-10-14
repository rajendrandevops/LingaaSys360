"""Employee identifiers and categories use the isolated SQLite fixture only."""

from app.models.entities import Department


def test_optional_name_ec_number_and_category_are_persisted(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        department = Department(name="Fixture Tech Infra")
        db.add(department)
        db.commit()
        department_id = str(department.id)

    categories = client.get("/api/v1/employee-categories", headers=headers)
    assert categories.status_code == 200
    assert {"Employee", "L1", "L2", "L3", "Manager", "HR"}.issubset(set(categories.json()["data"]))
    created = client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "employee_code": "70192",
            "ec_number": "EC-70192",
            "category": "L2",
            "department_id": department_id,
        },
    )
    assert created.status_code == 201
    record = created.json()["data"]
    assert record["display_name"] is None
    assert record["employee_code"] == "70192"
    assert record["ec_number"] == "EC-70192"
    assert record["category"] == "L2"
    assert record["device_ids"] == []

    profile = client.get(f"/api/v1/employees/id/{record['id']}", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["data"]["display_name"] is None
    search = client.get("/api/v1/search", headers=headers, params={"q": "EC-70192"})
    assert search.status_code == 200
    assert any(
        item["id"] == record["id"] and item["title"] == "70192" for item in search.json()["data"]
    )

    enrollment = client.post("/api/v1/agent-enrollments", headers=headers)
    consumed = client.post(
        "/api/v1/agent-enrollments/consume",
        json={
            "enrollment_token": enrollment.json()["data"]["enrollment_token"],
            "device_uid": "fixture-agent-70192",
            "hostname": "FIXTURE-PC",
            "agent_version": "fixture-1",
        },
    )
    assert consumed.status_code == 201
    device_id = consumed.json()["data"]["device_id"]
    assigned = client.post(
        f"/api/v1/devices/{device_id}/assignment",
        headers=headers,
        json={"employee_id": record["id"]},
    )
    assert assigned.status_code == 201
    assert assigned.json()["data"]["employee_code"] == "70192"
    assert assigned.json()["data"]["employee_name"] is None
    assert assigned.json()["data"]["employee_ec_number"] == "EC-70192"
    assert assigned.json()["data"]["employee_category"] == "L2"
    inventory = client.get("/api/v1/devices", headers=headers, params={"q": "EC-70192"})
    assert inventory.status_code == 200
    assert [item["id"] for item in inventory.json()["data"]] == [device_id]


def test_category_configuration_and_identifier_validation(authenticated):
    client, session_factory, headers = authenticated
    with session_factory() as db:
        department = Department(name="Fixture HR")
        db.add(department)
        db.commit()
        department_id = str(department.id)
    base = {"employee_code": "EMP-101", "department_id": department_id}
    assert (
        client.post(
            "/api/v1/employees", headers=headers, json={**base, "category": "Unknown"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/employees", headers=headers, json={**base, "ec_number": "bad ec"}
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/v1/employee-categories", headers=headers, json={"values": ["L2"]}
        ).status_code
        == 422
    )
    updated = client.put(
        "/api/v1/employee-categories",
        headers=headers,
        json={"values": ["Employee", "L2", "Contractor"]},
    )
    assert updated.status_code == 200
    assert "Contractor" in client.get("/api/v1/employee-categories", headers=headers).json()["data"]
    created = client.post(
        "/api/v1/employees",
        headers=headers,
        json={**base, "category": "Contractor", "display_name": "  "},
    )
    assert created.status_code == 201
    assert created.json()["data"]["display_name"] is None
    assert (
        client.put(
            "/api/v1/employee-categories", headers=headers, json={"values": ["Employee"]}
        ).status_code
        == 409
    )
    duplicate = client.post(
        "/api/v1/employees",
        headers=headers,
        json={**base, "employee_code": "EMP-102", "ec_number": "EC-102"},
    )
    assert duplicate.status_code == 201
    assert (
        client.post(
            "/api/v1/employees",
            headers=headers,
            json={**base, "employee_code": "EMP-103", "ec_number": "EC-102"},
        ).status_code
        == 409
    )

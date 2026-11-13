"""Department authorization regression cases use only in-memory SQLite fixtures."""

from sqlalchemy import select

from app.core.security import hash_password
from app.models.entities import Permission, Role, User


def fixture_user(client, session_factory, *, username: str, role_name: str):
    with session_factory() as db:
        role = db.scalar(select(Role).where(Role.name == role_name))
        user = User(
            username=username,
            display_name=username,
            password_hash=hash_password("Fixture!Password42"),
            roles=[role],
        )
        db.add(user)
        db.commit()
        user_id = str(user.id)
    login = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "Fixture!Password42"},
    )
    assert login.status_code == 200
    return user_id, {"Authorization": f"Bearer {login.json()['data']['access_token']}"}


def fixture_department(client, headers, name: str):
    response = client.post(
        "/api/v1/departments",
        headers=headers,
        json={"name": name, "code": name[:3].upper(), "status": "active"},
    )
    assert response.status_code == 201
    return response.json()["data"]


def fixture_employee(client, headers, department_id: str, code: str):
    response = client.post(
        "/api/v1/employees",
        headers=headers,
        json={"employee_code": code, "department_id": department_id},
    )
    assert response.status_code == 201
    return response.json()["data"]


def fixture_device(client, headers, uid: str, employee_id: str):
    token = client.post("/api/v1/agent-enrollments", headers=headers)
    assert token.status_code == 201
    enrolled = client.post(
        "/api/v1/agent-enrollments/consume",
        json={
            "enrollment_token": token.json()["data"]["enrollment_token"],
            "device_uid": uid,
            "hostname": uid,
            "agent_version": "fixture-1",
        },
    )
    assert enrolled.status_code == 201
    device_id = enrolled.json()["data"]["device_id"]
    assigned = client.post(
        f"/api/v1/devices/{device_id}/assignment",
        headers=headers,
        json={"employee_id": employee_id},
    )
    assert assigned.status_code == 201
    return device_id


def test_manager_scope_filters_lists_objects_search_and_summary(authenticated):
    client, session_factory, root = authenticated
    assert client.get("/api/v1/admin/roles", headers=root).status_code == 200
    north = fixture_department(client, root, "North")
    south = fixture_department(client, root, "South")
    alice = fixture_employee(client, root, north["id"], "NORTH-1")
    bob = fixture_employee(client, root, south["id"], "SOUTH-1")
    north_device = fixture_device(client, root, "NORTH-PC", alice["id"])
    south_device = fixture_device(client, root, "SOUTH-PC", bob["id"])
    manager_id, manager = fixture_user(
        client, session_factory, username="north-manager", role_name="Department Manager"
    )

    assert client.get("/api/v1/departments", headers=manager).json()["data"] == []
    assert client.get("/api/v1/employees", headers=manager).json()["data"] == []
    assert client.get("/api/v1/devices", headers=manager).json()["data"] == []
    assert client.get(f"/api/v1/departments/{north['id']}", headers=manager).status_code == 404

    access = client.put(
        f"/api/v1/admin/users/{manager_id}/departments",
        headers=root,
        json={"department_ids": [north["id"]]},
    )
    assert access.status_code == 200
    assert client.get("/api/v1/departments", headers=manager).status_code == 401
    _, manager = fixture_login(client, "north-manager")

    assert [item["id"] for item in client.get("/api/v1/departments", headers=manager).json()["data"]] == [north["id"]]
    assert [item["id"] for item in client.get("/api/v1/employees", headers=manager).json()["data"]] == [alice["id"]]
    assert [item["id"] for item in client.get("/api/v1/devices", headers=manager).json()["data"]] == [north_device]
    assert client.get(f"/api/v1/departments/{south['id']}", headers=manager).status_code == 404
    assert client.get(f"/api/v1/employees/id/{bob['id']}", headers=manager).status_code == 404
    assert client.get(f"/api/v1/employees/id/{bob['id']}/devices", headers=manager).status_code == 404
    assert client.get(f"/api/v1/devices/{south_device}", headers=manager).status_code == 404
    assert client.get(f"/api/v1/monitoring/employees/{bob['id']}/activity?date=2026-10-12", headers=manager).status_code == 404
    assert client.get("/api/v1/search?q=SOUTH", headers=manager).json()["data"] == []
    assert client.get("/api/v1/admin/audit", headers=manager).status_code == 403
    _, auditor = fixture_user(
        client, session_factory, username="scope-auditor", role_name="Auditor / Read Only"
    )
    assert client.get("/api/v1/admin/audit", headers=auditor).status_code == 403
    summary = client.get("/api/v1/monitoring/summary", headers=manager).json()["data"]
    assert summary["managed_devices"] == 1
    assert client.get("/api/v1/departments", headers=root).status_code == 200


def fixture_login(client, username: str):
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "Fixture!Password42"},
    )
    assert response.status_code == 200
    return response.json()["data"], {
        "Authorization": f"Bearer {response.json()['data']['access_token']}"
    }


def test_reassignment_history_and_unassigned_devices_do_not_leak(authenticated):
    client, session_factory, root = authenticated
    assert client.get("/api/v1/admin/roles", headers=root).status_code == 200
    north = fixture_department(client, root, "North")
    south = fixture_department(client, root, "South")
    alice = fixture_employee(client, root, north["id"], "NORTH-1")
    bob = fixture_employee(client, root, south["id"], "SOUTH-1")
    device_id = fixture_device(client, root, "MOVING-PC", alice["id"])
    north_id, _ = fixture_user(client, session_factory, username="north-reader", role_name="Department Manager")
    south_id, _ = fixture_user(client, session_factory, username="south-reader", role_name="Department Manager")
    for user_id, department_id in ((north_id, north["id"]), (south_id, south["id"])):
        assert client.put(
            f"/api/v1/admin/users/{user_id}/departments",
            headers=root,
            json={"department_ids": [department_id]},
        ).status_code == 200
    _, north_headers = fixture_login(client, "north-reader")
    _, south_headers = fixture_login(client, "south-reader")
    assert client.get(f"/api/v1/devices/{device_id}", headers=north_headers).status_code == 200
    assert client.get(f"/api/v1/devices/{device_id}", headers=south_headers).status_code == 404

    moved = client.put(
        f"/api/v1/devices/{device_id}/assignment",
        headers=root,
        json={"employee_id": bob["id"]},
    )
    assert moved.status_code == 200
    assert client.get(f"/api/v1/devices/{device_id}", headers=north_headers).status_code == 404
    current = client.get(f"/api/v1/devices/{device_id}", headers=south_headers)
    assert current.status_code == 200
    assert {item["department_id"] for item in current.json()["data"]["assignment_history"]} == {south["id"]}
    assert client.get("/api/v1/search?q=MOVING", headers=north_headers).json()["data"] == []
    assert client.delete(f"/api/v1/devices/{device_id}/assignment", headers=root).status_code == 204
    assert client.get(f"/api/v1/devices/{device_id}", headers=south_headers).status_code == 404
    assert client.get(f"/api/v1/devices/{device_id}", headers=root).status_code == 200


def test_scoped_editor_cannot_reassign_across_departments(authenticated):
    client, session_factory, root = authenticated
    assert client.get("/api/v1/admin/roles", headers=root).status_code == 200
    north = fixture_department(client, root, "North")
    south = fixture_department(client, root, "South")
    alice = fixture_employee(client, root, north["id"], "NORTH-1")
    bob = fixture_employee(client, root, south["id"], "SOUTH-1")
    device_id = fixture_device(client, root, "NORTH-PC", alice["id"])
    with session_factory() as db:
        keys = {"devices:view", "devices:edit", "employees:view", "departments:view"}
        permissions = list(db.scalars(select(Permission).where(Permission.key.in_(keys))).all())
        db.add(Role(name="Scoped Device Editor", permissions=permissions))
        db.commit()
    editor_id, _ = fixture_user(
        client, session_factory, username="scoped-editor", role_name="Scoped Device Editor"
    )
    assert client.put(
        f"/api/v1/admin/users/{editor_id}/departments",
        headers=root,
        json={"department_ids": [north["id"]]},
    ).status_code == 200
    _, editor = fixture_login(client, "scoped-editor")
    denied = client.put(
        f"/api/v1/devices/{device_id}/assignment",
        headers=editor,
        json={"employee_id": bob["id"]},
    )
    assert denied.status_code == 404
    assert client.get(f"/api/v1/devices/{device_id}", headers=root).json()["data"]["employee_id"] == alice["id"]
    assert client.post(
        "/api/v1/employees", headers=editor, json={"employee_code": "NORTH-2", "department_id": north["id"]}
    ).status_code == 403
    assert client.put(
        f"/api/v1/admin/users/{editor_id}/departments",
        headers=editor,
        json={"department_ids": [south["id"]]},
    ).status_code == 403


def test_policy_and_productivity_scope_is_enforced(authenticated):
    client, session_factory, root = authenticated
    assert client.get("/api/v1/admin/roles", headers=root).status_code == 200
    north = fixture_department(client, root, "North")
    south = fixture_department(client, root, "South")
    keys = {
        "policies:view", "policies:create", "policies:edit", "policies:delete",
        "productivity:view", "productivity:configure", "departments:view",
    }
    with session_factory() as db:
        permissions = list(db.scalars(select(Permission).where(Permission.key.in_(keys))).all())
        db.add(Role(name="Scoped Policy Editor", permissions=permissions))
        db.commit()
    editor_id, _ = fixture_user(
        client, session_factory, username="policy-editor", role_name="Scoped Policy Editor"
    )
    assert client.put(
        f"/api/v1/admin/users/{editor_id}/departments",
        headers=root,
        json={"department_ids": [north["id"]]},
    ).status_code == 200
    _, editor = fixture_login(client, "policy-editor")
    from urllib.parse import parse_qs, urlparse

    from app.domains.auth.service import _totp_code

    setup = client.post("/api/v1/auth/totp/start", headers=editor)
    secret = parse_qs(urlparse(setup.json()["data"]["otpauth_uri"]).query)["secret"][0]
    assert client.post("/api/v1/auth/totp/verify", headers=editor, json={
        "code": _totp_code(secret, int(__import__("time").time()) // 30),
    }).status_code == 200

    def policy_payload(name, department_id):
        return {
            "name": name, "policy_type": "application", "target": "fixture-app",
            "action": "monitor", "scope_type": "department",
            "department_id": department_id,
        }

    south_policy = client.post(
        "/api/v1/policies", headers=root,
        json=policy_payload("South policy", south["id"]),
    )
    assert south_policy.status_code == 201
    assert client.get("/api/v1/policies", headers=editor).json()["data"] == []
    assert client.put(
        f"/api/v1/policies/{south_policy.json()['data']['id']}",
        headers=editor, json=policy_payload("Changed policy", north["id"]),
    ).status_code == 404
    assert client.post(
        "/api/v1/policies", headers=editor,
        json=policy_payload("Forbidden policy", south["id"]),
    ).status_code == 404
    assert client.post(
        "/api/v1/policies", headers=editor,
        json={**policy_payload("Global policy", north["id"]), "scope_type": "organization", "department_id": None},
    ).status_code == 403
    north_policy = client.post(
        "/api/v1/policies", headers=editor,
        json=policy_payload("North policy", north["id"]),
    )
    assert north_policy.status_code == 201
    assert len(client.get("/api/v1/policies", headers=editor).json()["data"]) == 1

    category = client.get("/api/v1/productivity/categories", headers=root).json()["data"][0]
    assert client.get(
        f"/api/v1/productivity/rules?department_id={south['id']}", headers=editor
    ).status_code == 404
    assert client.put(
        f"/api/v1/productivity/rules/{category['id']}", headers=editor,
        json={"department_id": south["id"], "classification": "productive"},
    ).status_code == 404
    assert client.put(
        f"/api/v1/productivity/rules/{category['id']}", headers=editor,
        json={"department_id": north["id"], "classification": "productive"},
    ).status_code == 200

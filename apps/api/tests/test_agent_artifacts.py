from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.domains.auth.service import BASE_PERMISSIONS
from app.models.entities import Permission, Role, User

PASSWORD = "ArtifactTests!Passphrase91"


def create_user_with_permissions(db, *, username: str, keys: set[str]):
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


def configure_artifacts(monkeypatch, tmp_path: Path, records: list[dict]):
    root = tmp_path / "releases"
    root.mkdir()
    manifest = root / "manifest.json"
    manifest.write_text(json.dumps({"artifacts": records}), encoding="utf-8")
    monkeypatch.setenv("LINGAASYS_AGENT_ARTIFACT_STORAGE_ROOT", str(root))
    monkeypatch.setenv("LINGAASYS_AGENT_ARTIFACT_MANIFEST_PATH", str(manifest))
    get_settings.cache_clear()
    return root


def published_record(filename="LingaaSys360Agent-0.1.0-x64.msi", **overrides):
    record = {
        "id": "windows-x64-0.1.0-msi",
        "platform": "windows",
        "architecture": "x64",
        "version": "0.1.0",
        "filename": filename,
        "status": "published",
        "created_at": datetime.now(UTC).isoformat(),
        "published_at": datetime.now(UTC).isoformat(),
    }
    record.update(overrides)
    return record


def test_unauthenticated_artifact_listing_and_download_blocked(api, monkeypatch, tmp_path):
    client, _ = api
    configure_artifacts(monkeypatch, tmp_path, [published_record()])
    assert client.get("/api/v1/agent-artifacts").status_code == 401
    assert client.get("/api/v1/agent-artifacts/windows-x64-0.1.0-msi/download").status_code == 401


def test_unauthorized_role_blocked(api, monkeypatch, tmp_path):
    client, session_factory = api
    configure_artifacts(monkeypatch, tmp_path, [published_record()])
    with session_factory() as db:
        create_user_with_permissions(db, username="no-agent-access", keys={"devices:view"})
    headers = login_headers(client, "no-agent-access")
    assert client.get("/api/v1/agent-artifacts", headers=headers).status_code == 403


def test_authorized_admin_can_list_published_artifacts(authenticated, monkeypatch, tmp_path):
    client, _, headers = authenticated
    root = configure_artifacts(monkeypatch, tmp_path, [published_record()])
    content = b"test artifact bytes"
    (root / "LingaaSys360Agent-0.1.0-x64.msi").write_bytes(content)
    from test_release_approval_phase2i import approve_synthetic_release
    approve_synthetic_release(monkeypatch, root)
    response = client.get("/api/v1/agent-artifacts", headers=headers)
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data) == 1
    item = data[0]
    assert item["platform"] == "windows"
    assert item["architecture"] == "x64"
    assert item["version"] == "0.1.0"
    assert item["filename"] == "LingaaSys360Agent-0.1.0-x64.msi"
    assert item["sha256"] == hashlib.sha256(content).hexdigest()
    assert item["size"] == len(content)
    assert "path" not in item
    assert "enrollment_token" not in str(item)
    assert "agent_credential" not in str(item)


def test_unpublished_and_missing_artifacts_cannot_be_downloaded(authenticated, monkeypatch, tmp_path):
    client, _, headers = authenticated
    root = configure_artifacts(
        monkeypatch,
        tmp_path,
        [published_record(status="draft"), published_record(id="missing", filename="missing.msi")],
    )
    (root / "LingaaSys360Agent-0.1.0-x64.msi").write_bytes(b"draft")
    assert client.get("/api/v1/agent-artifacts", headers=headers).json()["data"] == []
    assert client.get("/api/v1/agent-artifacts/windows-x64-0.1.0-msi/download", headers=headers).status_code == 404
    assert client.get("/api/v1/agent-artifacts/missing/download", headers=headers).status_code == 404


def test_arbitrary_filesystem_path_cannot_be_requested(authenticated, monkeypatch, tmp_path):
    client, _, headers = authenticated
    configure_artifacts(
        monkeypatch,
        tmp_path,
        [published_record(id="path-traversal", filename="../../etc/passwd")],
    )
    assert client.get("/api/v1/agent-artifacts/path-traversal/download", headers=headers).status_code == 404
    assert client.get("/api/v1/agent-artifacts?file=/etc/passwd", headers=headers).status_code == 200
    assert client.get("/api/v1/agent-artifacts?file=/etc/passwd", headers=headers).json()["data"] == []


def test_download_uses_authoritative_filename_checksum_and_safe_headers(authenticated, monkeypatch, tmp_path):
    client, _, headers = authenticated
    root = configure_artifacts(monkeypatch, tmp_path, [published_record()])
    content = b"real test artifact bytes"
    (root / "LingaaSys360Agent-0.1.0-x64.msi").write_bytes(content)
    from test_release_approval_phase2i import approve_synthetic_release
    approve_synthetic_release(monkeypatch, root)
    response = client.get("/api/v1/agent-artifacts/windows-x64-0.1.0-msi/download", headers=headers)
    assert response.status_code == 200
    assert response.content == content
    assert "LingaaSys360Agent-0.1.0-x64.msi" in response.headers["content-disposition"]
    assert response.headers["x-lingaasys360-agent-sha256"] == hashlib.sha256(content).hexdigest()
    assert response.headers["x-lingaasys360-agent-version"] == "0.1.0"
    assert "agent_credential" not in response.text
    assert "enrollment_token" not in response.text


def test_only_expected_platform_architecture_metadata_returned(authenticated, monkeypatch, tmp_path):
    client, _, headers = authenticated
    root = configure_artifacts(
        monkeypatch,
        tmp_path,
        [
            published_record(id="windows", filename="LingaaSys360Agent-0.1.0-x64.msi"),
            published_record(id="bad-platform", filename="bad.msi", platform="solaris"),
            published_record(id="bad-arch", filename="bad2.msi", architecture="mips"),
        ],
    )
    (root / "LingaaSys360Agent-0.1.0-x64.msi").write_bytes(b"ok")
    (root / "bad.msi").write_bytes(b"bad")
    (root / "bad2.msi").write_bytes(b"bad")
    data = client.get("/api/v1/agent-artifacts", headers=headers).json()["data"]
    assert [item["id"] for item in data] == ["windows"]
    assert set(data[0]).issubset(
        {"id", "platform", "architecture", "version", "filename", "size", "sha256", "status", "created_at", "published_at", "release_approved"}
    )

"""Synthetic release authority/key/bytes. No actual installer qualification."""

import base64
import copy
import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from test_agent_artifacts import configure_artifacts, published_record

from app.core.config import get_settings
from app.domains.agent_artifacts import release_policy, service


def approve_synthetic_release(monkeypatch, root, record=None):
    """Test-only fake approval: generated key stays in memory, no native claim."""
    record = copy.deepcopy(record or published_record())
    content = (root / record["filename"]).read_bytes()
    private = ec.generate_private_key(ec.SECP256R1())
    public = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    key = root / "synthetic-approver-public.pem"
    key.write_bytes(public)
    monkeypatch.setenv("LINGAASYS_AGENT_RELEASE_APPROVER_KEY_FILE", str(key))
    monkeypatch.setenv(
        "LINGAASYS_AGENT_RELEASE_APPROVER_KEY_SHA256", hashlib.sha256(public).hexdigest()
    )
    get_settings.cache_clear()
    now = datetime.now(UTC)
    payload = dict(
        schema=1,
        approval_id=str(uuid.uuid4()),
        artifact_id=record["id"],
        platform=record["platform"],
        architecture=record["architecture"],
        version=record["version"],
        filename=record["filename"],
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        format="msi",
        signer_certificate_sha256="1" * 64,
        evidence_sha256="2" * 64,
        gates=dict.fromkeys(release_policy.GATES, True),
        issued_at=(now - timedelta(minutes=1)).isoformat(),
        expires_at=(now + timedelta(hours=1)).isoformat(),
    )
    record["release_approval"] = dict(
        payload=payload,
        signature=base64.b64encode(
            private.sign(release_policy.canonical(payload), ec.ECDSA(hashes.SHA256()))
        ).decode(),
    )
    (root / "manifest.json").write_text(json.dumps({"artifacts": [record]}))
    return record


def test_legacy_publication_is_not_release_approval(authenticated, monkeypatch, tmp_path):
    client, _, headers = authenticated
    record = published_record()
    root = configure_artifacts(monkeypatch, tmp_path, [record])
    (root / record["filename"]).write_bytes(b"SYNTHETIC NOT INSTALLER")
    assert (
        client.get("/api/v1/agent-artifacts", headers=headers).json()["data"][0]["release_approved"]
        is False
    )
    assert (
        client.get(f"/api/v1/agent-artifacts/{record['id']}/download", headers=headers).status_code
        == 404
    )
    approve_synthetic_release(monkeypatch, root, record)
    assert (
        client.get(f"/api/v1/agent-artifacts/{record['id']}/download", headers=headers).content
        == b"SYNTHETIC NOT INSTALLER"
    )


@pytest.mark.parametrize(
    "change",
    [
        "native",
        "issuer",
        "digest",
        "version",
        "expiry",
        "signature",
        "keypin",
        "unknown",
        "boolschema",
        "format",
    ],
)
def test_release_approval_tamper_or_missing_gate_refused(monkeypatch, tmp_path, change):
    record = published_record()
    root = configure_artifacts(monkeypatch, tmp_path, [record])
    (root / record["filename"]).write_bytes(b"SYNTHETIC")
    record = approve_synthetic_release(monkeypatch, root, record)
    a = record["release_approval"]
    p = a["payload"]
    if change == "native":
        p["gates"]["native_installation"] = False
    elif change == "issuer":
        monkeypatch.setenv("LINGAASYS_AGENT_RELEASE_APPROVER_KEY_FILE", "")
        get_settings.cache_clear()
    elif change == "digest":
        p["sha256"] = "3" * 64
    elif change == "version":
        p["version"] = "999.0.0"
    elif change == "expiry":
        p["expires_at"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    elif change == "signature":
        a["signature"] = "invalid"
    elif change == "keypin":
        monkeypatch.setenv("LINGAASYS_AGENT_RELEASE_APPROVER_KEY_SHA256", "4" * 64)
        get_settings.cache_clear()
    elif change == "unknown":
        p["caller_approved"] = True
    elif change == "boolschema":
        p["schema"] = True
    else:
        p["format"] = "service-exe"
    assert service.normalize_record(record, root).release_approved is False

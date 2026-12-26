"""Offline synthetic lab plans; no SCM, VM, network or installed-state access."""

import copy
import hashlib
import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "native_lab", ROOT / "apps/agent/scripts/native_lab.py"
)
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)
NOW = datetime(2026, 11, 21, 7, 0, tzinfo=UTC)
EXAMPLE = ROOT / "apps/agent/packaging/windows/lab/lab-manifest.example.json"


@pytest.fixture
def manifest():
    m = lab.load(EXAMPLE)
    m["owner"] = "Synthetic lab owner"
    m["approval"] = {
        "approved": True,
        "reference": "SYNTHETIC-REVIEW-1",
        "issued_utc": (NOW - timedelta(hours=1)).isoformat(),
        "expires_utc": (NOW + timedelta(hours=1)).isoformat(),
    }
    m["target"].update(
        hostname="SYNTHETIC-GUEST",
        machine_fingerprint="1" * 64,
        vm_or_machine_id="synthetic-vm-1",
        recovery_id="synthetic-clean-snapshot",
    )
    m["backend"].update(
        postgres_system_identifier="7410000000000000001",
        isolation_approved=True,
        tls_qualified=True,
    )
    m["artifact"]["unsigned_lab_exception_reference"] = "SYNTHETIC-POLICY-1"
    return m


def context(m):
    return {
        k: m["target"][k] for k in ("hostname", "machine_fingerprint", "operator_sid")
    }


def evidence(m):
    e = {
        "schema": 1,
        "lab_id": m["lab_id"],
        "context": context(m),
        "artifact_sha256": m["artifact"]["sha256"],
        "device_id": "f4cd48de-3fea-4b83-9b66-1d19de3c898d",
        "device_uid": "synthetic-device-only",
        "records": [],
        "synthetic": True,
    }
    for stage in lab.STAGES:
        e["records"].append(
            {
                "stage": stage,
                "status": "PASS",
                "observed_utc": (NOW - timedelta(minutes=10)).isoformat(),
                "device_id": e["device_id"],
                "device_uid": e["device_uid"],
                "artifact_sha256": e["artifact_sha256"],
                "collection_id": "synthetic-collection-1",
            }
        )
    return e


def test_template_only_plans_and_never_authorizes():
    m = lab.load(EXAMPLE)
    result = lab.plan(m, NOW)
    assert len(result["stages"]) == 10
    assert all(v["status"] == "NOT_RUN" for v in result["stages"])
    assert result["blockers"] and not result["operations_executed"]
    with pytest.raises(lab.LabRefused):
        lab.authorize_collection(m, context(m), NOW)


def test_matching_synthetic_guest_permits_readonly_collection_only(manifest):
    assert lab.blockers(manifest, NOW) == []
    assert lab.authorize_collection(manifest, context(manifest), NOW) is None


@pytest.mark.parametrize("key", ["hostname", "machine_fingerprint", "operator_sid"])
def test_different_machine_or_operator_denied(manifest, key):
    c = context(manifest)
    c[key] = "SYNTHETIC-OTHER"
    with pytest.raises(lab.LabRefused):
        lab.authorize_collection(manifest, c, NOW)


def test_protected_workstation_denied_even_with_approved_record(manifest):
    c = context(manifest)
    c["machine_fingerprint"] = manifest["protected_hosts"][0]
    with pytest.raises(lab.LabRefused, match="PROTECTED_HOST"):
        lab.authorize_collection(manifest, c, NOW)
    manifest["target"]["machine_fingerprint"] = c["machine_fingerprint"]
    assert "LAB_TARGET_NOT_DISPOSABLE" in lab.blockers(manifest, NOW)


@pytest.mark.parametrize(
    "reason", ["expired", "future", "long", "missing", "string_bool"]
)
def test_approval_refusals(manifest, reason):
    a = manifest["approval"]
    if reason == "expired":
        a["expires_utc"] = (NOW - timedelta(seconds=1)).isoformat()
    elif reason == "future":
        a["issued_utc"] = (NOW + timedelta(minutes=1)).isoformat()
    elif reason == "long":
        a["expires_utc"] = (NOW + timedelta(days=2)).isoformat()
    elif reason == "missing":
        a["reference"] = ""
    else:
        a["approved"] = "true"
    with pytest.raises(lab.LabRefused):
        lab.authorize_collection(manifest, context(manifest), NOW)


@pytest.mark.parametrize(
    "url",
    [
        "https://172.16.49.59/api/v1",
        "http://192.168.247.10/api/v1",
        "https://user:secret@192.168.247.10/api/v1",
        "https://192.168.247.10/api/v1?token=SYNTHETIC",
        "https://192.168.247.10/api/v1#fragment",
        "https://192.168.247.10/api",
        "https://192.168.247.0/api/v1",
    ],
)
def test_backend_route_and_isolation_refusals(manifest, url):
    manifest["backend"]["api_base_url"] = url
    with pytest.raises(lab.LabRefused):
        lab.validate_manifest(manifest)


def test_overlapping_protected_network_denied(manifest):
    manifest["backend"].update(
        api_base_url="https://172.16.49.59/api/v1", network_cidr="172.16.49.0/24"
    )
    with pytest.raises(lab.LabRefused):
        lab.validate_manifest(manifest)


@pytest.mark.parametrize(
    "key", ["synthetic_only", "isolation_approved", "tls_qualified"]
)
def test_unqualified_backend_never_permits_collection(manifest, key):
    manifest["backend"][key] = False
    with pytest.raises(lab.LabRefused):
        lab.authorize_collection(manifest, context(manifest), NOW)


def test_unknown_credential_field_rejected_without_echo(tmp_path, manifest, capsys):
    manifest["enrollment_token"] = "SYNTHETIC-SECRET-MUST-NOT-ECHO"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    assert lab.main(["plan", "--manifest", str(path)]) == 2
    assert "SYNTHETIC-SECRET" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "arguments",
    [
        ["plan", "--manifest", "missing.json", "--token", "SYNTHETIC-SECRET"],
        ["SYNTHETIC-SECRET", "--manifest", "missing.json"],
    ],
)
def test_invalid_arguments_never_echo_values(arguments, capsys):
    assert lab.main(arguments) == 2
    captured = capsys.readouterr()
    assert "SYNTHETIC-SECRET" not in captured.out + captured.err
    assert "LAB_CHECK_REFUSED" in captured.out


@pytest.mark.parametrize(
    "payload",
    ['{"a":1,"a":2}', '{"a":NaN}', '"' + "x" * 131073 + '"'],
    ids=["duplicate", "nonfinite", "oversized"],
)
def test_bounded_duplicate_and_nonfinite_json_refused(tmp_path, payload):
    path = tmp_path / "input.json"
    path.write_text(payload)
    with pytest.raises(lab.LabRefused):
        lab.load(path)


def test_manifest_snapshot_pin_refuses_changed_bytes(tmp_path, manifest):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest))
    pin = hashlib.sha256(path.read_bytes()).hexdigest()
    assert lab.load(path, pin) == manifest
    path.write_text(json.dumps(manifest) + " ")
    with pytest.raises(lab.LabRefused, match="INPUT_CHANGED"):
        lab.load(path, pin)


def test_synthetic_success_never_reports_native_or_install_success(manifest):
    result = lab.validate_evidence(manifest, evidence(manifest), NOW)
    assert result["consistent"] and result["all_operator_records_pass"]
    assert result["synthetic"]
    assert not result["installation_succeeded"] and not result["production_ready"]
    assert result["native_qualification"] == "NOT_ATTESTED_BY_OFFLINE_VALIDATOR"


@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "duplicate",
        "order",
        "identity",
        "hash",
        "future",
        "preapproval",
        "extra",
        "false_result",
    ],
)
def test_evidence_consistency_and_negative_results(manifest, change):
    e = evidence(manifest)
    if change == "missing":
        e["records"].pop()
    elif change == "duplicate":
        e["records"][1] = copy.deepcopy(e["records"][0])
    elif change == "order":
        e["records"][0], e["records"][1] = e["records"][1], e["records"][0]
    elif change == "identity":
        e["records"][4]["device_uid"] = "synthetic-other-device"
    elif change == "hash":
        e["artifact_sha256"] = "2" * 64
    elif change == "future":
        e["records"][-1]["observed_utc"] = (NOW + timedelta(seconds=1)).isoformat()
    elif change == "preapproval":
        e["records"][0]["observed_utc"] = (NOW - timedelta(days=1)).isoformat()
    elif change == "extra":
        e["untrusted_success"] = True
    else:
        e["records"][0]["status"] = "FAIL"
        assert not lab.validate_evidence(manifest, e, NOW)["all_operator_records_pass"]
        return
    with pytest.raises(lab.LabRefused):
        lab.validate_evidence(manifest, e, NOW)

"""Offline pilot boundary tests. No Docker, PG, network, keys on disk or native work."""

import importlib.util
import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pilot_lab", HERE / "pilot_lab.py")
lab = importlib.util.module_from_spec(spec)
spec.loader.exec_module(lab)


def manifest():
    return json.loads((HERE / "lab.example.json").read_text())


def test_default_plan_cannot_authorize_native_or_deployment():
    result = lab.plan(manifest())
    assert result["deployment_executed"] is False
    assert result["production_ready"] is False
    assert result["approved"] is False
    with pytest.raises(lab.LabRefused):
        lab.validate(manifest(), execution=True)


@pytest.mark.parametrize(
    "field,value",
    [
        ("bind_ip", "172.16.49.59"),
        ("bind_ip", "172.16.50.93"),
        ("bind_ip", "0.0.0.0"),
        ("bind_ip", "127.0.0.1"),
        ("api_network", "172.16.48.0/21"),
        ("api_network", "0.0.0.0/0"),
        ("api_network", "192.168.247.0/24"),
        ("origin", "http://lab.example.test"),
        ("origin", "https://lab.example.test/"),
        ("origin", "https://user:password@lab.example.test"),
        ("origin", "https://192.168.247.10"),
        ("root", "/srv/production"),
        ("endpoints", 11),
        ("ram_gib", 8),
        ("disk_gb", 100),
        ("schema_target", "a2n2026112301"),
        ("approved", "true"),
    ],
)
def test_unsafe_or_unqualified_targets_fail_closed(field, value):
    data = manifest()
    data[field] = value
    with pytest.raises(lab.LabRefused):
        lab.validate(data)


def test_unknown_secret_field_and_duplicate_keys_refused(tmp_path):
    data = manifest()
    data["enrollment_token"] = "SYNTHETIC_REJECTED"
    with pytest.raises(lab.LabRefused):
        lab.validate(data)
    path = tmp_path / "manifest.json"
    path.write_text('{"schema":1,"schema":1}')
    with pytest.raises(lab.LabRefused, match="DUPLICATE"):
        lab.load(path)


def test_approved_metadata_cannot_target_a_different_machine():
    data = manifest()
    data.update(
        approved=True,
        owner="synthetic-owner",
        recovery_id="clean-snapshot",
        origin="https://lab.example.test",
    )
    lab.validate(data, execution=True, actual_hostname=data["hostname"])
    with pytest.raises(lab.LabRefused):
        lab.validate(data, execution=True, actual_hostname="enrolled-workstation")


def test_secrets_and_receipt_identities_are_fresh_and_never_logged():
    a, b = lab.secret_material(), lab.secret_material()
    assert set(a) == set(b)
    assert all(a[k] != b[k] for k in a if k != "smtp_password")
    assert len(a["app_encryption_key"]) == 44
    assert b"PRIVATE KEY" in a["lab_receipt_private.pem"]
    assert a["smtp_password"] == b""
    assert "private" not in json.dumps(lab.plan(manifest()))


def test_capacity_is_bounded_without_claiming_capture():
    estimate = lab.capacity()
    assert estimate["images_per_day_estimate"] == 960
    assert estimate["retained_gib_estimate"] == 0.769
    assert estimate["capture_enabled"] is False
    with pytest.raises(lab.LabRefused):
        lab.capacity(interval_seconds=1)


def test_provisioning_refuses_before_filesystem_access(monkeypatch):
    monkeypatch.setattr(Path, "mkdir", lambda *a, **k: pytest.fail("must refuse first"))
    with pytest.raises(lab.LabRefused):
        lab.provision(manifest())


def test_existing_staging_and_installer_gates_remain_disabled():
    source = (HERE / "compose.yaml").read_text()
    assert "service: backend" in source
    assert "ports: !override" in source
    assert "qualification_data:/var/lib/postgresql" in source
    assert "LINGAASYS_MONITORING_FOUNDATION_ENABLED: 'false'" in source
    assert "LINGAASYS_MONITORING_IMPORT_ENABLED: 'false'" in source
    assert "LINGAASYS_WEBAUTHN_ENABLED: 'false'" in source
    assert "172.16.49.59" not in source
    assert "external: true" not in source


def test_environment_binding_and_real_image_pins(tmp_path):
    data = manifest()
    raw = (HERE / "pilot.example.env").read_text().replace("0" * 64, "a1" * 32)
    target = tmp_path / "pilot.env"
    target.write_text(raw)
    assert lab.validate_env(data, target)["environment_binding_valid"]
    for wrong in (
        raw.replace("HTTPS_BIND_IP=192.168.247.10", "HTTPS_BIND_IP=172.16.49.59"),
        raw.replace(
            "APPROVED_SCHEMA_REVISION=e6b4a92f7c31",
            "APPROVED_SCHEMA_REVISION=a2n2026112301",
        ),
        raw + "\nSMTP_PASSWORD=SYNTHETIC_REJECTED\n",
        raw + "\nLAB_ID=another-lab\n",
        raw.replace("a1" * 32, "0" * 64),
    ):
        target.write_text(wrong)
        with pytest.raises(lab.LabRefused):
            lab.validate_env(data, target)


def test_low_disk_read_only_signal_does_not_activate_capture(monkeypatch):
    from types import SimpleNamespace

    data = manifest()
    monkeypatch.setattr(lab, "validate", lambda *a, **k: data)
    monkeypatch.setattr(
        lab.os,
        "statvfs",
        lambda path: SimpleNamespace(
            f_blocks=250_000_000,
            f_frsize=1000,
            f_bavail=10_000_000,
        ),
        raising=False,
    )
    result = lab.disk_status(data)
    assert result["stop_optional_writes"] is True
    assert result["capture_enabled"] is False

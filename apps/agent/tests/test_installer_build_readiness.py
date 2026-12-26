"""Build-input/refusal tests only; no compiler, MSI, SCM or signing operation."""

import importlib.util
import json
import struct
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    "installer_build_candidate",
    ROOT / "apps/agent/scripts/build_installer_candidate.py",
)
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


def test_current_authoring_is_explicitly_blocked_for_production():
    facts = builder.inspect_authoring()
    assert facts["production_release_ready"] is False
    assert facts["format"] == "MSI source, not a Setup EXE/bootstrapper"
    assert any(item["Remove"] == "uninstall" for item in facts["standard_removal"])
    assert any("not grant-gated" in text for text in facts["blockers"])
    assert facts["service_name"] == "LingaaSys360Agent"


def test_directory_resources_have_stable_explicit_component_identities():
    tree = ET.parse(builder.AUTHORING)
    expected = {
        "AgentStateDirectory": (
            "D064D98A-ADB9-5BA3-9B93-03A26520078F",
            "AgentStateAcl",
        ),
        "AgentLogDirectory": ("E7EF9AE7-760C-55C9-A4F4-46AD288574A4", "AgentLogAcl"),
    }
    for name, (guid, acl) in expected.items():
        component = tree.find(f".//w:Component[@Id='{name}']", builder.NS)
        assert component.get("Guid") == guid
        assert uuid.UUID(guid).int != 0
        assert component.get("KeyPath") == component.get("Permanent") == "yes"
        assert component.find("w:File", builder.NS) is None
        assert component.find("w:RegistryValue", builder.NS) is None
        permission = component.find("w:CreateFolder/w:PermissionEx", builder.NS)
        assert permission.get("Id") == acl
        assert (
            permission.get("Sddl")
            == "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1301bf;;;LS)"
        )
    executable = tree.find(".//w:Component[@Id='AgentExecutable']", builder.NS)
    assert executable.get("Guid") == "*" and executable.get("KeyPath") is None
    assert executable.find("w:File", builder.NS).get("KeyPath") == "yes"


@pytest.mark.parametrize("name", ["AgentStateDirectory", "AgentLogDirectory"])
def test_directory_auto_guid_regression_rejected_before_compilation(tmp_path, name):
    source = tmp_path / "regressed.wxs"
    tree = ET.parse(builder.AUTHORING)
    tree.find(f".//w:Component[@Id='{name}']", builder.NS).set("Guid", "*")
    tree.write(source, encoding="utf-8")
    with pytest.raises(ValueError, match="WIX0230"):
        builder.inspect_authoring(source)


def test_directory_guid_collision_rejected(tmp_path):
    source = tmp_path / "collision.wxs"
    tree = ET.parse(builder.AUTHORING)
    state = tree.find(".//w:Component[@Id='AgentStateDirectory']", builder.NS)
    tree.find(".//w:Component[@Id='AgentLogDirectory']", builder.NS).set(
        "Guid", state.get("Guid")
    )
    tree.write(source, encoding="utf-8")
    with pytest.raises(ValueError, match="unique"):
        builder.inspect_authoring(source)


def test_lab_acknowledgement_required_before_any_input_read_or_process():
    with pytest.raises(ValueError, match="acknowledgement"):
        builder.build_lab(SimpleNamespace(acknowledge_unsafe_lab_only=False))


def test_missing_inputs_never_invoke_compiler(monkeypatch, capsys):
    monkeypatch.setattr(
        builder, "run_tool", lambda *args, **kwargs: pytest.fail("Compiler invoked")
    )
    assert builder.main(["--build-lab-msi", "--acknowledge-unsafe-lab-only"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "BLOCKED"


def test_inspect_is_read_only_and_never_invokes_build(monkeypatch, capsys):
    monkeypatch.setattr(builder, "build_lab", lambda _: pytest.fail("Build invoked"))
    assert builder.main(["--inspect"]) == 0
    assert json.loads(capsys.readouterr().out)["production_release_ready"] is False


def test_unknown_enrollment_argument_is_not_echoed(capsys):
    with pytest.raises(SystemExit) as error:
        builder.main(
            ["--build-lab-msi", "--enrollment-token", "SYNTHETIC-MUST-NOT-PRINT"]
        )
    assert error.value.code == 2
    output = capsys.readouterr()
    assert "SYNTHETIC-MUST-NOT-PRINT" not in output.out + output.err


@pytest.mark.parametrize("digest", ["", "not-a-hash", "0" * 64])
def test_pin_mismatch_refused_without_modifying_input(tmp_path, digest):
    file = tmp_path / "synthetic-payload.bin"
    file.write_bytes(b"SYNTHETIC LAYOUT, NOT AN AGENT")
    before = file.read_bytes()
    with pytest.raises(ValueError, match="checksum mismatch"):
        builder.pinned_file(file, digest)
    assert file.read_bytes() == before


def test_verified_file_pin_and_pe_architecture(tmp_path):
    file = tmp_path / "synthetic-header.exe"
    data = bytearray(128)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 64)
    data[64:68] = b"PE\0\0"
    struct.pack_into("<H", data, 68, 0x8664)
    file.write_bytes(data)
    assert builder.pinned_file(file, builder.sha256(file)) == file.resolve()
    builder.check_agent(file)  # Header parsing only, never executable qualification.
    struct.pack_into("<H", data, 68, 0x14C)
    file.write_bytes(data)
    with pytest.raises(ValueError, match="AMD64"):
        builder.check_agent(file)


@pytest.mark.parametrize("payload", [b"", b"NOT AN EXECUTABLE", b"MZ" + b"\0" * 62])
def test_invalid_agent_header_refused(tmp_path, payload):
    file = tmp_path / "not-an-agent.exe"
    file.write_bytes(payload)
    with pytest.raises(ValueError):
        builder.check_agent(file)


@pytest.mark.parametrize(
    "version", ["256.0.0", "0.256.0", "0.0.65536", "0.1.0.1", "0.1.0-test", "--token"]
)
def test_unsafe_or_non_msi_version_refused_before_input_reads(monkeypatch, version):
    monkeypatch.setattr(builder.sys, "platform", "win32")
    args = SimpleNamespace(
        acknowledge_unsafe_lab_only=True, candidate_id="phase2d.1", version=version
    )
    with pytest.raises(ValueError, match="version"):
        builder.build_lab(args)


def test_changed_service_account_is_not_silently_packaged(tmp_path):
    source = tmp_path / "changed.wxs"
    source.write_bytes(
        builder.AUTHORING.read_bytes().replace(b"LocalService", b"LocalSystem")
    )
    with pytest.raises(ValueError, match="LocalService"):
        builder.inspect_authoring(source)


def test_changed_payload_contract_requires_review(tmp_path):
    source = tmp_path / "changed.wxs"
    source.write_bytes(
        builder.AUTHORING.read_bytes().replace(
            b"$(var.AgentExePath)", b"unexpected.exe"
        )
    )
    with pytest.raises(ValueError, match="contract changed"):
        builder.inspect_authoring(source)


@pytest.mark.parametrize("destination", ["repository", "existing", "system"])
def test_output_refusal_happens_before_any_tool_process(
    tmp_path, monkeypatch, destination
):
    monkeypatch.setattr(builder.sys, "platform", "win32")
    monkeypatch.setattr(
        builder, "run_tool", lambda *args, **kwargs: pytest.fail("Tool executed")
    )
    agent = tmp_path / "synthetic-agent.exe"
    data = bytearray(128)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 64)
    data[64:68] = b"PE\0\0"
    struct.pack_into("<H", data, 68, 0x8664)
    agent.write_bytes(data)
    wix, dotnet = tmp_path / "wix.exe", tmp_path / "dotnet.exe"
    wix.write_bytes(b"NOT A COMPILER")
    dotnet.write_bytes(b"NOT A SDK")
    system = tmp_path / "synthetic-system"
    monkeypatch.setenv("ProgramData", str(system))
    output = {
        "repository": ROOT / "never-create-installer-output",
        "existing": tmp_path,
        "system": system / "never-create",
    }[destination]
    args = SimpleNamespace(
        acknowledge_unsafe_lab_only=True,
        candidate_id="phase2d.1",
        version="0.1.0",
        agent_exe=agent,
        agent_sha256=builder.sha256(agent),
        authoring_sha256=builder.sha256(builder.AUTHORING),
        wix=wix,
        wix_sha256=builder.sha256(wix),
        dotnet=dotnet,
        dotnet_sha256=builder.sha256(dotnet),
        wix_version="4.0.0",
        dotnet_sdk="8.0.100",
        output=output,
    )
    with pytest.raises(ValueError, match="Output"):
        builder.build_lab(args)
    assert not (ROOT / "never-create-installer-output").exists()
    assert not system.exists()


def test_no_installer_execution_or_dependency_install_entry_points():
    source = Path(builder.__file__).read_text()
    assert "msilib.MSIDBOPEN_READONLY" in source
    assert "msiexec" not in source.lower()
    assert "pip install" not in source.lower()
    assert "shell=True" not in source

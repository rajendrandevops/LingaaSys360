import importlib.util
import time
import uuid
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from lingaasys_agent.msi_native_contract import (
    NativeContext,
    PermitBinding,
    decode_request,
    encode_signature,
    payload,
    verify_permit,
)


def binding(kind="install"):
    return PermitBinding(
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4(),
        uuid.uuid4() if kind != "install" else None,
        str(uuid.uuid4()) if kind != "install" else None,
        "a" * 64,
        1,
    )


def context(kind="install", stage="begin"):
    return NativeContext(stage, "{" + str(uuid.uuid4()) + "}", "a" * 64, kind)


def signed(ctx, bind, *, issued=None):
    key = ec.generate_private_key(ec.SECP256R1())
    now = int(time.time()) if issued is None else issued
    raw = payload(ctx, bind, issued_at=now, expires_at=now + 30)
    return encode_signature(raw, key.sign(raw, ec.ECDSA(hashes.SHA256()))), key


@pytest.mark.parametrize(
    "kind,code", [("install", "i"), ("remove", "r"), ("repair", "p"), ("feature", "f")]
)
def test_native_context_and_signed_layout(kind, code):
    ctx, bind = context(kind), binding(kind)
    raw = ("b|N1|" + ctx.product_code + "|" + ctx.nonce + "|" + code + "|").encode(
        "utf-16-le"
    )
    assert len(raw) == 222 and decode_request(raw) == ctx
    permit, key = signed(ctx, bind)
    assert len(permit) == 276
    assert verify_permit(
        permit, context=ctx, binding=bind, key=key.public_key(), now=int(time.time())
    ) == {"signature_valid": True, "execution_allowed": False}


@pytest.mark.parametrize(
    "damage", ["short", "extra", "json", "upper", "secret", "url", "surrogate"]
)
def test_native_frame_rejects_unsupported_input(damage):
    ctx = context()
    raw = ("b|N1|" + ctx.product_code + "|" + ctx.nonce + "|i|").encode("utf-16-le")
    if damage == "short":
        raw = raw[:-1]
    if damage == "extra":
        raw += b"\0\0"
    if damage == "json":
        raw = b'{"success":true}'
    if damage == "upper":
        raw = raw.decode("utf-16-le").replace("a" * 64, "A" * 64).encode("utf-16-le")
    if damage == "secret":
        raw += ("|credential=NEVER_FORWARD").encode("utf-16-le")
    if damage == "url":
        raw = (
            raw.decode("utf-16-le")
            .replace("a" * 64, "https://staging.invalid")
            .encode("utf-16-le")
        )
    if damage == "surrogate":
        raw = b"\0\xd8" + raw[2:]
    with pytest.raises(ValueError):
        decode_request(raw)


@pytest.mark.parametrize(
    "damage",
    [
        "signature",
        "nonce",
        "product",
        "package",
        "device",
        "expired",
        "future",
        "reserved",
        "authority_json",
    ],
)
def test_signed_permit_context_confusion_and_replay_scope_denied(damage):
    from dataclasses import replace

    ctx, bind = context("remove"), binding("remove")
    permit, key = signed(ctx, bind)
    if damage == "signature":
        permit = permit[:-1] + bytes([permit[-1] ^ 1])
    if damage == "nonce":
        ctx = replace(ctx, nonce="b" * 64)
    if damage == "product":
        ctx = replace(ctx, product_code="{" + str(uuid.uuid4()) + "}")
    if damage == "package":
        bind = replace(bind, package_sha256="b" * 64)
    if damage == "device":
        bind = replace(bind, device_id=uuid.uuid4())
    if damage == "expired":
        permit, key = signed(ctx, bind, issued=int(time.time()) - 60)
    if damage == "future":
        permit, key = signed(ctx, bind, issued=int(time.time()) + 60)
    if damage == "reserved":
        permit = permit[:10] + b"\x01" + permit[11:]
    if damage == "authority_json":
        permit = b'{"signature":"looks-signed","success":true}'
    with pytest.raises((ValueError, InvalidSignature)):
        verify_permit(
            permit,
            context=ctx,
            binding=bind,
            key=key.public_key(),
            now=int(time.time()),
        )


def load_builder():
    path = Path(__file__).resolve().parents[1] / "scripts/build_native_msi_candidate.py"
    import sys

    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("native_candidate_builder_2n", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_native_candidate_requires_real_dll_and_preserves_root_authoring(tmp_path):
    builder = load_builder()
    root = Path(__file__).resolve().parents[1] / "packaging/windows"
    original = (root / "LingaaSys360Agent.wxs").read_bytes()
    frozen = builder.freeze_authoring(
        tmp_path / "Agent.exe", tmp_path / "native.dll", tmp_path
    )
    assert (root / "LingaaSys360Agent.wxs").read_bytes() == original
    import xml.etree.ElementTree as ET

    ns = {"w": "http://wixtoolset.org/schemas/v4/wxs"}
    tree = ET.parse(frozen)
    assert tree.find(".//w:MajorUpgrade", ns).get("Schedule") == "afterInstallExecute"
    # WiX owns the special MSI property; Hidden generates its compiled row.
    # The real candidate builder separately checks that compiled privacy row.
    assert tree.find(".//w:Property[@Id='MsiHiddenProperties']", ns) is None
    for name in (
        "ManagedLifecycleBegin",
        "ManagedLifecycleRecovery",
        "ManagedLifecycleOutcome",
    ):
        assert tree.find(f".//w:Property[@Id='{name}']", ns).get("Hidden") == "yes"
    bad = tmp_path / "not-a-dll.bin"
    bad.write_bytes(b"NOT A NATIVE DLL")
    with pytest.raises(ValueError):
        builder.exports(bad)


def test_native_source_exports_and_fail_closed_release_policy():
    root = Path(__file__).resolve().parents[1] / "packaging/windows/native"
    names = {
        line.strip()
        for line in (root / "ManagedLifecycleCA.def").read_text().splitlines()[2:]
        if line.strip()
    }
    assert names == {
        "PrepareManagedLifecycle",
        "BeginManagedLifecycle",
        "RecordManagedRecovery",
        "RecordManagedOutcome",
    }
    policy = (root / "NativeTrustPolicy.h").read_text()
    assert "enabled = false" in policy and 'broker_sha256[] = L""' in policy
    source = (root / "ManagedLifecycleCA.cpp").read_text()
    assert (
        'L"CustomActionData"' in source
        and "MSIRUNMODE_ROLLBACK" in source
        and "MSIRUNMODE_COMMIT" in source
    )
    for dangerous in (
        'L"PASSWORD"',
        'L"AUTHORIZATION"',
        'L"REMOVE"',
        'L"REINSTALL"',
        "CreateProcess",
        "ShellExecute",
    ):
        assert dangerous not in source
    assert "/DEPENDENTLOADFLAG:0x800" in (root / "CMakeLists.txt").read_text()
    peer = (root / "NativePeer.cpp").read_text()
    assert (
        "GetNamedPipeServerProcessId" in peer
        and "WinVerifyTrust" in peer
        and "SECURITY_IDENTIFICATION" in peer
    )


def test_windows_installer_database_stream_export_without_execution(tmp_path):
    """Real MSI metadata API only. NOT a CA/DLL/native installation test."""
    import _msi

    metadata = tmp_path / "metadata-only-not-installable.msi"
    fixture = tmp_path / "synthetic-stream.bin"
    content = b"SYNTHETIC STREAM ONLY - NOT A DLL OR INSTALLER"
    fixture.write_bytes(content)
    db = _msi.OpenDatabase(str(metadata), _msi.MSIDBOPEN_CREATE)
    view = db.OpenView(
        "CREATE TABLE `Binary` (`Name` CHAR(72) NOT NULL, `Data` OBJECT NOT NULL PRIMARY KEY `Name`)"
    )
    view.Execute(None)
    view.Close()
    view = db.OpenView("INSERT INTO `Binary` (`Name`,`Data`) VALUES (?,?)")
    record = _msi.CreateRecord(2)
    record.SetString(1, "QualifiedLifecycleCa")
    record.SetStream(2, str(fixture))
    view.Execute(record)
    view.Close()
    db.Commit()
    del view, record, db
    read = _msi.OpenDatabase(str(metadata), _msi.MSIDBOPEN_READONLY)
    output = tmp_path / "stream-export"
    output.mkdir()
    del read
    load_builder().export_binary_table(metadata, output)
    assert any(p.is_file() and p.read_bytes() == content for p in output.rglob("*"))


@pytest.mark.parametrize("damage", ["target", "source"])
def test_candidate_cannot_wire_begin_to_commit_or_foreign_binary(damage):
    from lingaasys_agent.msi_execute_authorization import validate_execute_sequence
    from test_lifecycle_backend_phase2m import sequence

    rows, actions = sequence()
    targets = {
        "ManagedLifecyclePrepare": ("QualifiedLifecycleCa", "PrepareManagedLifecycle"),
        "ManagedLifecycleBegin": ("QualifiedLifecycleCa", "BeginManagedLifecycle"),
        "ManagedLifecycleRecovery": ("QualifiedLifecycleCa", "RecordManagedRecovery"),
        "ManagedLifecycleOutcome": ("QualifiedLifecycleCa", "RecordManagedOutcome"),
    }
    if damage == "target":
        targets["ManagedLifecycleBegin"] = (
            "QualifiedLifecycleCa",
            "RecordManagedOutcome",
        )
    if damage == "source":
        targets["ManagedLifecycleBegin"] = ("UntrustedBinary", "BeginManagedLifecycle")
    with pytest.raises(ValueError, match="ENTRYPOINT_REJECTED"):
        validate_execute_sequence(rows, actions, targets=targets)


def test_preflight_names_missing_native_sdk_and_linker_without_output(
    tmp_path, monkeypatch
):
    import json
    from types import SimpleNamespace

    builder = load_builder()
    compiler = tmp_path / "vc/bin/Hostx64/x64/cl.exe"
    vc, sdk = tmp_path / "vc", tmp_path / "sdk"
    tools = {
        "cl": str(compiler),
        "cl_sha256": "0" * 64,
        "vc_root": str(vc),
        "sdk_root": str(sdk),
        "sdk_version": "10.0.26100.0",
        "wix": str(tmp_path / "wix.exe"),
        "wix_sha256": "0" * 64,
    }
    manifest = tmp_path / "tools.json"
    manifest.write_text(json.dumps(tools))
    output = tmp_path / "not-created"
    monkeypatch.setattr(
        builder,
        "pinned_file",
        lambda *args: pytest.fail("Pin/file read occurred before layout preflight"),
    )
    monkeypatch.setattr(
        builder,
        "run_tool",
        lambda *args, **kw: pytest.fail("Compiler/MSI tool executed"),
    )
    with pytest.raises(builder.NativeToolchainIncomplete) as error:
        builder.build(SimpleNamespace(tools=manifest, output=output))
    assert {
        "MSVC cl.exe",
        "MSVC link.exe",
        "Windows SDK header msi.h",
        "Windows SDK x64 msi.lib",
    }.issubset(error.value.components)
    assert not output.exists()
    assert str(tmp_path) not in str(error.value)


def test_sdk_directories_without_real_components_are_not_a_toolchain(tmp_path):
    builder = load_builder()
    vc, sdk = tmp_path / "vc", tmp_path / "sdk"
    for path in [
        vc / "include",
        vc / "lib/x64",
        sdk / "Include/10.0.26100.0/um",
        sdk / "Lib/10.0.26100.0/um/x64",
    ]:
        path.mkdir(parents=True)
    with pytest.raises(builder.NativeToolchainIncomplete) as error:
        builder.require_toolchain_layout(vc / "bin/cl.exe", vc, sdk, "10.0.26100.0")
    assert "MSVC x64 libcmt.lib" in error.value.components
    assert "Windows SDK UCRT corecrt.h" in error.value.components


def test_mocked_component_layout_check_does_not_build_or_approve(tmp_path, monkeypatch):
    builder = load_builder()
    vc, sdk = tmp_path / "vc", tmp_path / "sdk"
    compiler = vc / "bin/Hostx64/x64/cl.exe"
    required = set(
        builder.toolchain_requirements(compiler, vc, sdk, "10.0.26100.0").values()
    )
    # Mock file metadata only: never create/execute a stand-in compiler or DLL.
    monkeypatch.setattr(Path, "is_file", lambda path: path in required)
    assert builder.require_toolchain_layout(compiler, vc, sdk, "10.0.26100.0") is None
    assert not any(tmp_path.iterdir())


def test_sdk_crypto_header_uses_shared_directory(tmp_path):
    builder = load_builder()
    vc, sdk = tmp_path / "vc", tmp_path / "sdk"
    required = builder.toolchain_requirements(
        vc / "bin/cl.exe", vc, sdk, "10.0.26100.0"
    )
    assert (
        required["Windows SDK shared bcrypt.h"]
        == sdk / "Include/10.0.26100.0/shared/bcrypt.h"
    )
    assert sdk / "Include/10.0.26100.0/um/bcrypt.h" not in required.values()

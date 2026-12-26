import json
import uuid
from xml.etree import ElementTree

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from lingaasys_agent.lifecycle_backend import (
    DurableInstallerAuthority,
    LifecycleBackend,
    LifecycleBinding,
)
from lingaasys_agent.msi_execute_authorization import (
    ManagedExecutionBoundary,
    validate_execute_sequence,
)
from lingaasys_agent.msi_lifecycle import ComponentAction, InstallState


def backend(transport):
    binding = LifecycleBinding(
        uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "install", "a" * 64
    )
    key = ec.generate_private_key(ec.SECP256R1())
    return LifecycleBackend(
        binding,
        sign=lambda raw: key.sign(raw, ec.ECDSA(hashes.SHA256())),
        transport=transport,
    )


def reply(binding, **changes):
    data = {
        "operation_id": str(binding.operation_id),
        "machine_id": str(binding.machine_id),
        "package_sha256": binding.package_sha256,
        "kind": binding.kind,
        "state": "started",
        "version": 1,
        "device_id": None,
        "device_uid": None,
        "expires_at": "2099-01-01T00:00:00+00:00",
        "execution_allowed": False,
        "installation_success": False,
    }
    data.update(changes)
    return {"data": data}


def test_client_signs_bound_request_and_clears_secret_frame():
    seen = []
    frames = []
    client = backend(
        lambda action, body: (
            frames.append(body),
            seen.append(json.loads(json.dumps(body))),
            reply(client.binding),
        )[-1]
    )
    result = client.request("start", credential="SYNTHETIC_ONLY")
    assert result["execution_allowed"] is False
    assert frames == [{}]
    assert seen[0]["device_credential"] == "SYNTHETIC_ONLY"
    assert seen[0]["message"]["operation_id"] == str(client.binding.operation_id)


@pytest.mark.parametrize(
    "change",
    [
        {"execution_allowed": True},
        {"installation_success": True},
        {"machine_id": str(uuid.uuid4())},
        {"kind": "remove"},
        {"version": True},
        {"extra": "not-authority"},
    ],
)
def test_untrusted_or_completion_response_cannot_activate(change):
    client = backend(lambda action, body: reply(client.binding, **change))
    with pytest.raises(RuntimeError, match="REPLY_REJECTED"):
        client.request("start")


def test_transport_error_redacts_arbitrary_exception_and_does_not_retry():
    calls = []

    def fail(action, body):
        calls.append(action)
        raise RuntimeError("DO_NOT_ECHO_CREDENTIAL")

    with pytest.raises(RuntimeError) as exc:
        backend(fail).request("start")
    assert "DO_NOT_ECHO" not in str(exc.value)
    assert calls == ["start"]


def test_authority_and_msi_boundary_remain_disabled_without_calls():
    client = backend(lambda *args: pytest.fail("Unexpected transport/native operation"))

    with pytest.raises(RuntimeError, match="QUALIFICATION_REQUIRED"):
        DurableInstallerAuthority(client).require(None, "msi")
    with pytest.raises(RuntimeError, match="EXECUTE_HOST_REQUIRED"):
        ManagedExecutionBoundary(client).before_mutation(
            (ComponentAction(InstallState.ABSENT, InstallState.LOCAL),)
        )


def test_https_transport_uses_existing_verified_contract_only():
    from lingaasys_agent.lifecycle_backend import HttpsLifecycleTransport
    from lingaasys_agent.transport import HttpResponse, UrlLibTransport

    native = object.__new__(UrlLibTransport)
    native.base_url = "https://synthetic.invalid/api/v1"
    calls = []
    native.post_json = lambda path, body: (
        calls.append(path),
        HttpResponse(200, {"data": {}}),
    )[-1]
    transport = HttpsLifecycleTransport(native, approved_api=native.base_url)
    assert transport("status", {}) == {"data": {}}
    assert calls == ["installer-lifecycle/status"]
    with pytest.raises(ValueError):
        HttpsLifecycleTransport(native, approved_api="https://wrong.invalid/api/v1")
    with pytest.raises(ValueError):
        HttpsLifecycleTransport(native, approved_api="http://synthetic.invalid/api/v1")
    native.base_url = "https://changed.invalid/api/v1"
    with pytest.raises(RuntimeError, match="SERVER_CHANGED"):
        transport("status", {})
    assert calls == ["installer-lifecycle/status"]


def sequence():
    rows = [
        ("ManagedLifecyclePrepare", "1", 1400),
        ("InstallInitialize", None, 1500),
        ("ManagedLifecycleRecovery", "1", 1510),
        ("ManagedLifecycleBegin", "1", 1520),
        ("ProcessComponents", None, 1600),
        ("StopServices", None, 1900),
        ("InstallFiles", None, 4000),
        ("ManagedLifecycleOutcome", "1", 6500),
        ("InstallFinalize", None, 6600),
    ]
    actions = {
        "ManagedLifecyclePrepare": 1,
        "ManagedLifecycleBegin": 3073 | 8192,
        "ManagedLifecycleRecovery": 3329 | 8192,
        "ManagedLifecycleOutcome": 3585 | 8192,
    }
    return rows, actions


def test_sequence_requires_before_first_mutation_and_never_authorizes():
    assert validate_execute_sequence(*sequence()) == {
        "static_sequence_valid": True,
        "execution_allowed": False,
    }


@pytest.mark.parametrize(
    "defect",
    [
        "missing",
        "conditional",
        "continue",
        "after_mutation",
        "upgrade_early",
        "rollback_order",
        "duplicate",
    ],
)
def test_sequence_defects_fail_closed(defect):
    rows, actions = sequence()
    if defect == "missing":
        actions.pop("ManagedLifecycleBegin")
    if defect == "conditional":
        rows[3] = ("ManagedLifecycleBegin", "NOT REMOVE", 1520)
    if defect == "continue":
        actions["ManagedLifecycleBegin"] |= 64
    if defect == "after_mutation":
        rows[3] = ("ManagedLifecycleBegin", "1", 2000)
    if defect == "upgrade_early":
        rows.append(("RemoveExistingProducts", None, 1490))
    if defect == "rollback_order":
        rows[2] = ("ManagedLifecycleRecovery", "1", 1530)
    if defect == "duplicate":
        rows.append(rows[0])
    with pytest.raises(ValueError):
        validate_execute_sequence(rows, actions)


def test_fragment_requires_external_qualified_dll_and_does_not_change_lab():
    from pathlib import Path

    packaging = Path(__file__).resolve().parents[1] / "packaging/windows"
    tree = ElementTree.parse(packaging / "ManagedLifecycleGate.wxs")
    ns = {"w": "http://wixtoolset.org/schemas/v4/wxs"}
    assert (
        tree.find(".//w:Binary", ns).attrib["SourceFile"]
        == "$(var.QualifiedLifecycleCaDll)"
    )
    actions = tree.findall(".//w:CustomAction", ns)
    assert len(actions) == 4 and all(a.attrib["Return"] == "check" for a in actions)
    lab = (packaging / "LingaaSys360Agent.wxs").read_text()
    assert 'Start="demand"' in lab and "CustomAction" not in lab

"""Private worker dispatch with actual coordinator backend and fake native calls."""

import json
from uuid import uuid4

import pytest
from lingaasys_agent.installer_backend import InstallerBackend
from lingaasys_agent.operational_worker import OperationalWorker
from lingaasys_agent.setup_enrollment import APPROVED_API
from lingaasys_agent.setup_installation import InstallRequest
from test_installer_backend_phase2l import journal
from test_native_setup_phase2l import Authority
from test_service_proof_phase2l import make_proof


def frame(request, session_nonce, sequence=1, operation="start", **changes):
    value = {
        "protocol": 3,
        "operation": operation,
        "attempt_id": str(request.attempt_id),
        "request_id": uuid4().hex,
        "nonce": session_nonce,
        "sequence": sequence,
        "issued_at": 1000,
        "expires_at": 1030,
    }
    if operation == "start":
        value["authorization"] = "SYNTHETIC_" + "x" * 32
    value.update(changes)
    return json.dumps(value).encode()


def test_unqualified_worker_cannot_forward_any_frame():
    request = InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API)
    worker = OperationalWorker(request=request, nonce="b" * 32, backend=None)
    with pytest.raises(RuntimeError, match="QUALIFICATION_REQUIRED"):
        worker.dispatch(frame(request, "b" * 32))


@pytest.mark.parametrize(
    "change",
    [
        {"sequence": True},
        {"nonce": "wrong"},
        {"attempt_id": str(uuid4())},
        {"expires_at": 1000},
        {"issued_at": 1010},
        {"operation": "uninstall"},
        {"elevated": True},
        {"package_path": "C:/unsafe.msi"},
        {"protocol": True},
    ],
)
def test_host_binding_and_allowlist_refusals(change):
    request = InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API)
    worker = OperationalWorker(
        request=request,
        nonce="b" * 32,
        backend=None,
        authority=Authority(),
        clock=lambda: 1000,
    )
    with pytest.raises(ValueError):
        worker.dispatch(frame(request, "b" * 32, **change))


@pytest.mark.parametrize("exit_code", [0, 3010])
def test_worker_runs_concrete_backend_and_refuses_replay(tmp_path, exit_code):
    import test_native_setup_phase2l as native_cases

    provider, calls, identity = native_cases.composition.__wrapped__(tmp_path)
    if exit_code == 3010:

        def needs_reboot(*args):
            calls.append("install")
            return 3010

        provider.native.install = needs_reboot
    request = InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API)
    provider.proof = make_proof(request, identity)[0]
    backend = InstallerBackend(
        operations=provider, journal_factory=journal, authority=Authority()
    )
    worker = OperationalWorker(
        request=request,
        nonce="b" * 32,
        backend=backend,
        authority=Authority(),
        clock=lambda: 1000,
    )
    try:
        raw = frame(request, "b" * 32)
        worker.dispatch(raw)
        backend.future.result(timeout=5)
        response = worker.dispatch(frame(request, "b" * 32, 2, "status"))
        assert (
            response["phase"]
            == ("reboot_required" if exit_code == 3010 else "evidence_pending")
            and not response["installation_succeeded"]
        )
        assert "authorization" not in response
        with pytest.raises(ValueError):
            worker.dispatch(raw)
        with pytest.raises(RuntimeError):
            worker.dispatch(frame(request, "b" * 32, 3))
        assert calls.count("install") == 1
    finally:
        backend.close()

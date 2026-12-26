"""Real coordinator/backend with synthetic native dependencies and signed claims."""

import sqlite3
from contextlib import contextmanager
from threading import Event
from uuid import uuid4

import pytest
import test_native_setup_phase2l as native_cases
from lingaasys_agent.installer_backend import InstallerBackend
from lingaasys_agent.setup_enrollment import APPROVED_API
from lingaasys_agent.setup_installation import InstallJournal, InstallRequest
from test_native_setup_phase2l import Authority
from test_service_proof_phase2l import make_proof


@pytest.fixture
def composition(tmp_path):
    return native_cases.composition.__wrapped__(tmp_path)


@contextmanager
def journal(request):
    db = sqlite3.connect(":memory:", isolation_level=None)
    try:
        yield InstallJournal(db)
    finally:
        db.close()


def test_concrete_provider_backend_coordinator_proof_and_auto(composition):
    provider, calls, identity = composition
    request = InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API)
    provider.proof = make_proof(request, identity)[0]
    backend = InstallerBackend(
        operations=provider, journal_factory=journal, authority=Authority()
    )
    try:
        backend.start(request, "SYNTHETIC_" + "x" * 32)
        backend.future.result(timeout=5)
        result = backend.status(request)
        assert (
            result["phase"] == "evidence_pending"
            and not result["installation_succeeded"]
        )
        assert calls == [
            "lease",
            "install",
            "acl",
            "acl",
            "configure",
            "start",
            "automatic",
            "close",
        ]
        with pytest.raises(RuntimeError):
            backend.start(request, "SYNTHETIC_" + "x" * 32)
    finally:
        backend.close()


def test_unsigned_default_backend_does_not_create_thread_or_journal(composition):
    provider, _, _ = composition
    backend = InstallerBackend(
        operations=provider, journal_factory=lambda r: pytest.fail("journal opened")
    )
    request = InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API)
    with pytest.raises(RuntimeError, match="QUALIFICATION_REQUIRED"):
        backend.start(request, "SYNTHETIC_" + "x" * 32)
    assert backend.executor is None and backend.request is None


def test_disconnect_cancel_does_not_kill_active_native_call(composition):
    provider, calls, _ = composition
    entered, release = Event(), Event()

    def install(request, package):
        entered.set()
        assert release.wait(5)
        calls.append("install")
        return 0

    provider.native.install = install
    backend = InstallerBackend(
        operations=provider, journal_factory=journal, authority=Authority()
    )
    request = InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API)
    try:
        backend.start(request, "SYNTHETIC_" + "x" * 32)
        assert entered.wait(5)
        backend.cancel(request)
        release.set()
        backend.future.result(timeout=5)
        assert backend.status(request)["phase"] == "recovery_required"
        assert "start" not in calls and "automatic" not in calls
        with pytest.raises(ValueError):
            backend.status(InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API))
    finally:
        release.set()
        backend.close()

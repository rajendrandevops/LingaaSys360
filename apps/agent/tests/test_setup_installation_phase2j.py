"""Synthetic callbacks and isolated caller-owned SQLite only; no SCM/MSI/network."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4

import pytest
from lingaasys_agent.setup_enrollment import APPROVED_API
from lingaasys_agent.setup_installation import (
    STEPS,
    EnrollmentIdentity,
    InstallJournal,
    InstallRequest,
    run_installation,
)

TOKEN = "SYNTHETIC_" + "X" * 40


@pytest.fixture
def request_data():
    return InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API)


@pytest.fixture
def journal():
    connection = sqlite3.connect(":memory:", isolation_level=None)
    yield InstallJournal(connection)
    connection.close()


class SyntheticOperations:
    def __init__(self, journal, fail=None, exit_code=0):
        self.journal, self.fail, self.exit_code = journal, fail, exit_code
        self.calls = []

    def preflight(self, request):
        self.calls.append("preflight")
        if self.fail == "preflight":
            raise RuntimeError(TOKEN)

    def install_msi(self, request):
        self.check(request, "msi")
        return self.exit_code

    def check(self, request, step):
        assert self.journal.state(request) == step + "_intent"
        self.calls.append(step)
        if self.fail == step:
            raise RuntimeError(TOKEN)

    def enroll(self, request, authorization):
        assert authorization == TOKEN
        self.check(request, "enrollment")
        self.identity = EnrollmentIdentity(uuid4(), uuid4().hex)
        return self.identity

    def configure_service(self, request):
        self.check(request, "service_configuration")

    def start_service(self, request):
        self.check(request, "service_start")

    def verify_evidence(self, request, identity):
        assert identity == self.identity
        self.check(request, "evidence")

    def enable_automatic_start(self, request, identity):
        assert identity == self.identity
        self.check(request, "automatic_start")


def run(request_data, journal, operations=None):
    return run_installation(
        request=request_data,
        authorization=TOKEN,
        journal=journal,
        operations=operations,
    )


def test_default_blocks_without_reservation_or_grant_use(request_data, journal):
    assert run(request_data, journal).state == "blocked"
    assert journal.state(request_data) is None


def test_trust_rejection_precedes_reservation(request_data, journal):
    operations = SyntheticOperations(journal, "preflight")
    assert run(request_data, journal, operations).state == "blocked"
    assert journal.state(request_data) is None
    assert operations.calls == ["preflight"]


def test_ordered_effects_never_claim_installation_success(request_data, journal):
    operations = SyntheticOperations(journal)
    result = run(request_data, journal, operations)
    assert result.state == "evidence_pending"
    assert not result.installation_succeeded
    assert operations.calls == ["preflight", *STEPS]
    assert journal.db.execute(
        "SELECT device_id,device_uid FROM install_attempt"
    ).fetchone() == (str(operations.identity.device_id), operations.identity.device_uid)
    assert TOKEN not in str(
        journal.db.execute("SELECT * FROM install_event").fetchall()
    )


@pytest.mark.parametrize("step", STEPS)
def test_partial_failures_preserve_attempt_and_never_retry(request_data, journal, step):
    operations = SyntheticOperations(journal, step)
    result = run(request_data, journal, operations)
    assert result.state == "recovery_required"
    assert TOKEN not in repr(result)
    assert journal.state(request_data) == "recovery_required"
    calls = list(operations.calls)
    assert run(request_data, journal, operations).state == "recovery_required"
    assert operations.calls == calls + ["preflight"]


@pytest.mark.parametrize("code", [3010, 1603, 1641, True, None, "0"])
def test_msi_failure_reboot_and_malformed_exit_never_consume_grant(
    request_data, journal, code
):
    operations = SyntheticOperations(journal, exit_code=code)
    result = run(request_data, journal, operations)
    assert result.state == (
        "reboot_required" if type(code) is int and code == 3010 else "recovery_required"
    )
    assert operations.calls == ["preflight", "msi"]


def test_atomic_event_failure_rolls_back_state(request_data, journal):
    journal.reserve(request_data)
    journal.db.execute(
        "CREATE TRIGGER fail_event BEFORE INSERT ON install_event "
        "BEGIN SELECT RAISE(ABORT, 'synthetic'); END"
    )
    with pytest.raises(RuntimeError, match="SETUP_JOURNAL_FAILED"):
        journal.transition(request_data, "reserved", "msi_intent")
    assert journal.state(request_data) == "reserved"


def test_identity_package_conflict_and_transition_order(request_data, journal):
    journal.reserve(request_data)
    with pytest.raises(RuntimeError):
        journal.reserve(replace(request_data, attempt_id=uuid4()))
    with pytest.raises(RuntimeError):
        journal.transition(
            replace(request_data, package_sha256="b" * 64), "reserved", "msi_intent"
        )
    with pytest.raises(ValueError):
        journal.transition(request_data, "reserved", "enrollment_intent")
    assert journal.state(request_data) == "reserved"


def test_reopen_after_intent_does_not_reexecute(request_data, tmp_path):
    path = tmp_path / "synthetic-install.sqlite"
    with sqlite3.connect(path, isolation_level=None) as db:
        journal = InstallJournal(db)
        journal.reserve(request_data)
        journal.transition(request_data, "reserved", "msi_intent")
    with sqlite3.connect(path, isolation_level=None) as db:
        journal = InstallJournal(db)
        operations = SyntheticOperations(journal)
        assert run(request_data, journal, operations).state == "recovery_required"
        assert operations.calls == ["preflight"]
        assert journal.state(request_data) == "msi_intent"


def test_concurrent_reservation_has_one_winner(request_data, tmp_path):
    path = tmp_path / "synthetic-concurrent.sqlite"
    db = sqlite3.connect(path, isolation_level=None)
    InstallJournal(db)
    db.close()

    def reserve(_):
        db = sqlite3.connect(path, isolation_level=None)
        try:
            journal = InstallJournal(db)
            journal.reserve(replace(request_data, attempt_id=uuid4()))
            return True
        except RuntimeError:
            return False
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=4) as executor:
        assert sum(executor.map(reserve, range(4))) == 1


def test_journal_write_failure_prevents_side_effect(request_data, journal):
    operations = SyntheticOperations(journal)
    original = journal.transition

    def fail(request, expected, state):
        if state == "enrollment_intent":
            raise RuntimeError(TOKEN)
        original(request, expected, state)

    journal.transition = fail
    result = run(request_data, journal, operations)
    assert result.code == "SETUP_JOURNAL_FAILED"
    assert operations.calls == ["preflight", "msi"]
    assert journal.state(request_data) == "msi_completed"


def test_missing_enrollment_identity_requires_recovery(request_data, journal):
    operations = SyntheticOperations(journal)
    operations.enroll = lambda request, authorization: None
    result = run(request_data, journal, operations)
    assert result.state == "recovery_required"
    assert "service_configuration" not in operations.calls


def test_identity_binding_failure_retains_uncertain_enrollment(request_data, journal):
    operations = SyntheticOperations(journal)
    journal.db.execute(
        "CREATE TRIGGER fail_identity BEFORE UPDATE OF device_id ON install_attempt "
        "BEGIN SELECT RAISE(ABORT, 'synthetic'); END"
    )
    result = run(request_data, journal, operations)
    assert result.state == "recovery_required"
    assert operations.calls == ["preflight", "msi", "enrollment"]
    assert journal.db.execute("SELECT device_id FROM install_attempt").fetchone() == (
        None,
    )


def test_bound_identity_cannot_be_replaced(request_data, journal):
    journal.reserve(request_data)
    journal.transition(request_data, "reserved", "msi_intent")
    journal.transition(request_data, "msi_intent", "msi_completed")
    journal.transition(request_data, "msi_completed", "enrollment_intent")
    identity = EnrollmentIdentity(uuid4(), uuid4().hex)
    journal.bind_identity(request_data, identity)
    with pytest.raises(RuntimeError):
        journal.bind_identity(request_data, EnrollmentIdentity(uuid4(), uuid4().hex))
    assert journal.db.execute(
        "SELECT device_id,device_uid FROM install_attempt"
    ).fetchone() == (str(identity.device_id), identity.device_uid)

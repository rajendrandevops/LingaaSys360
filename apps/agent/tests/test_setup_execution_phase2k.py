"""Offline contracts and caller-owned journals; no installation or real identity."""

import json
import sqlite3
from threading import Event
from uuid import uuid4

import pytest
from lingaasys_agent.setup_enrollment import APPROVED_API
from lingaasys_agent.setup_execution import (
    PreparationSession,
    PrepareRequest,
    coordinator_preparation,
    decode_frame,
)
from lingaasys_agent.setup_installation import (
    InstallJournal,
    InstallRequest,
    run_installation,
)
from test_setup_installation_phase2j import TOKEN, SyntheticOperations


def message(**change):
    return dict(
        protocol=2,
        operation="prepare_install",
        request_id="a" * 32,
        attempt_id=str(uuid4()),
        nonce="b" * 32,
        api_base=APPROVED_API,
        package_sha256="c" * 64,
        issued_at=1000,
        expires_at=1030,
        **change,
    )


def test_real_bridge_enters_coordinator_default_refusal_without_journal_or_credential():
    request = PrepareRequest.parse(message(), 1000)
    result = coordinator_preparation(request, machine_id=uuid4())
    assert result.code == "SETUP_QUALIFIED_BROKER_REQUIRED"
    assert not result.installation_succeeded
    assert coordinator_preparation(request).code == "SETUP_NATIVE_HOST_REQUIRED"


def test_native_channel_preparation_is_correlated_secret_free_and_one_shot():
    session = PreparationSession()
    data = message()
    response = session.dispatch(decode_frame(json.dumps(data).encode()), now=1000)
    assert (
        response["attempt_id"] == data["attempt_id"]
        and response["nonce"] == data["nonce"]
    )
    assert response["request_id"] == data["request_id"]
    assert response["state"] == "blocked" and not response["installation_succeeded"]
    assert not response["enrollment_performed"]
    with pytest.raises(ValueError, match="REPLAYED"):
        session.dispatch(message(), now=1000)


@pytest.mark.parametrize(
    "key,value",
    [
        ("protocol", True),
        ("protocol", 2.0),
        ("operation", "install"),
        ("operation", "uninstall"),
        ("api_base", "https://attacker.invalid/api/v1"),
        ("api_base", "http://127.0.0.1/api/v1"),
        ("request_id", "unsafe"),
        ("nonce", "B" * 32),
        ("attempt_id", str(uuid4()).upper()),
        ("issued_at", True),
        ("issued_at", 1006),
        ("expires_at", 1000),
        ("expires_at", 1031),
        ("expires_at", 999),
        ("package_sha256", "c" * 63),
    ],
)
def test_malformed_or_stale_preparation_rejected(key, value):
    data = message()
    data[key] = value
    with pytest.raises(ValueError):
        PreparationSession().dispatch(data, now=1000)


@pytest.mark.parametrize(
    "name",
    ["authorization", "operations", "machine_id", "release_approved", "elevated"],
)
def test_caller_cannot_supply_authority_or_secrets(name):
    data = message()
    data[name] = TOKEN
    with pytest.raises(ValueError) as error:
        PreparationSession().dispatch(data, now=1000)
    assert TOKEN not in str(error.value)


@pytest.mark.parametrize(
    "raw",
    [
        b'{"protocol":2,"protocol":1}',
        b'{"x":NaN}',
        b"[]",
        b"null",
        b"\xff",
        b"",
        b" " * 4097,
        b'{"x":Infinity}',
    ],
)
def test_strict_bounded_decoder(raw):
    with pytest.raises(ValueError):
        decode_frame(raw)


@pytest.fixture
def workflow():
    db = sqlite3.connect(":memory:", isolation_level=None)
    journal = InstallJournal(db)
    request = InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API)
    yield request, journal, SyntheticOperations(journal)
    db.close()


def run(workflow, event, progress=None):
    request, journal, operations = workflow
    return run_installation(
        request=request,
        authorization=TOKEN,
        journal=journal,
        operations=operations,
        cancellation=event,
        progress=progress,
    )


def test_precancel_does_not_reserve_or_call_provider(workflow):
    event = Event()
    event.set()
    assert run(workflow, event).state == "cancelled"
    assert workflow[1].state(workflow[0]) is None
    assert not workflow[2].calls


def test_cancel_after_msi_does_not_consume_enrollment(workflow):
    event = Event()
    operations = workflow[2]
    original = operations.install_msi

    def msi(request):
        result = original(request)
        event.set()
        return result

    operations.install_msi = msi
    assert run(workflow, event).state == "recovery_required"
    assert operations.calls == ["preflight", "msi"]
    event.clear()
    assert run(workflow, event).code == "SETUP_ATTEMPT_REQUIRES_REVIEW"


def test_cancel_after_enrollment_keeps_bound_identity(workflow):
    event = Event()
    operations = workflow[2]
    original = operations.enroll

    def enrollment(request, authorization):
        result = original(request, authorization)
        event.set()
        return result

    operations.enroll = enrollment
    assert run(workflow, event).state == "recovery_required"
    assert "service_configuration" not in operations.calls
    assert workflow[1].db.execute("SELECT device_id FROM install_attempt").fetchone()[0]


def test_progress_is_sanitized_non_authoritative_observation(workflow):
    updates = []

    def observe(state):
        updates.append(state)
        raise RuntimeError(TOKEN)

    result = run(workflow, Event(), observe)
    assert result.state == "evidence_pending" and not result.installation_succeeded
    assert updates == [
        s + "_intent"
        for s in (
            "msi",
            "enrollment",
            "service_configuration",
            "service_start",
            "evidence",
            "automatic_start",
        )
    ]
    assert TOKEN not in repr(updates)


def test_failed_service_backend_evidence_cannot_enable_automatic_start(workflow):
    workflow[2].fail = "evidence"
    result = run(workflow, Event())
    assert result.state == "recovery_required"
    assert "automatic_start" not in workflow[2].calls


def test_automatic_start_follows_enrollment_service_start_and_evidence(workflow):
    result = run(workflow, Event())
    assert result.state == "evidence_pending" and not result.installation_succeeded
    calls = workflow[2].calls
    assert (
        calls.index("enrollment")
        < calls.index("service_start")
        < calls.index("evidence")
        < calls.index("automatic_start")
    )

"""Mock-only MSI foundation tests. No Windows API or operational store is used.

QualifiedClient/Journal/Completion are synthetic future providers, NOT proof of
current backend issuer checks, durable storage or authenticated receipt support.
"""

from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from lingaasys_agent.installer_boundary import (
    Acknowledgement,
    Attempt,
    Authorization,
    ExistingGrantClient,
    Operation,
    Phase,
    run_removal,
)
from lingaasys_agent.transport import (
    AuthenticationRejected,
    HttpResponse,
    TransportError,
)
from test_authorized_uninstall import enrolled_endpoint

SYNTHETIC_CODE = "synthetic-opaque-one-use-code"


class Journal:
    """Memory simulation of a future exclusive durable store."""

    def __init__(self, events):
        self.events = events
        self.reserved = set()
        self.active = set()
        self.fail_phase = None

    def reserve(self, attempt):
        target = (attempt.device_id, attempt.product_id)
        if attempt.attempt_id in self.reserved or target in self.active:
            raise RuntimeError("duplicate")
        self.reserved.add(attempt.attempt_id)
        self.active.add(target)
        self.events.append("reserved")

    def record(self, attempt, phase, code):
        if phase is self.fail_phase:
            raise RuntimeError(SYNTHETIC_CODE)
        self.events.append((phase.value, code))
        if phase in {Phase.CONFIRMED, Phase.DENIED}:
            self.active.discard((attempt.device_id, attempt.product_id))


class Transport:
    def __init__(self, events):
        self.events = events
        self.failure = None
        self.used = False

    def post_json(self, path, payload, *, credential=None):
        assert path == "agent/uninstall-authorizations/consume"
        assert credential == "endpoint-bound-device-credential"
        assert payload == {"authorization_code": SYNTHETIC_CODE}
        self.events.append("online_redemption")
        if self.failure == "offline":
            raise TransportError(SYNTHETIC_CODE)
        if self.failure or self.used:
            raise AuthenticationRejected(SYNTHETIC_CODE)
        self.used = True
        return HttpResponse(200, {"data": {"authorized": True}})


class QualifiedClient(ExistingGrantClient):
    """TEST ONLY: simulates atomic current-issuer validation missing on server."""

    def ready(self):
        return True

    def redeem(self, attempt, authorization_code):
        authorization = super().redeem(attempt, authorization_code)
        return replace(authorization, issuer_policy_current=True)


class Completion:
    """TEST ONLY: memory receipt channel; performs no authentication or I/O."""

    def __init__(self, events):
        self.events = events
        self.fail = False
        self.wrong_binding = False
        self.receipts = {}

    def prepare(self, attempt):
        self.events.append("completion_prepared")

    def report(self, attempt, phase, code):
        if self.fail:
            raise RuntimeError(SYNTHETIC_CODE)
        key = (attempt.attempt_id, phase)
        acknowledgement = self.receipts.setdefault(
            key, Acknowledgement(attempt.attempt_id, attempt.device_id, phase)
        )
        self.events.append("outcome_reported")
        if self.wrong_binding:
            return replace(acknowledgement, device_id=uuid4())
        return acknowledgement


class Actions:
    def __init__(self, events):
        self.events = events
        self.fail_stage = None

    def perform(self, stage):
        assert (Phase.ACTION_STARTED.value, "installer_started") in self.events
        self.events.append(stage)
        if stage == self.fail_stage:
            raise OSError(SYNTHETIC_CODE)

    def stop_service(self):
        self.perform("stop")

    def remove_product(self):
        self.perform("remove")

    def clear_local_identity(self):
        self.perform("clear")


@pytest.fixture
def fixture(tmp_path):
    state, credentials = enrolled_endpoint(tmp_path)
    attempt = Attempt(
        uuid4(),
        UUID(state.load().device_id),
        "stable-endpoint-uid",
        uuid4(),
        Operation.REMOVE,
    )
    events = []
    transport = Transport(events)
    return {
        "attempt": attempt,
        "authorization_code": SYNTHETIC_CODE,
        "state_store": state,
        "grant_client": QualifiedClient(state, credentials, transport),
        "journal": Journal(events),
        "completion": Completion(events),
        "actions": Actions(events),
    }


def test_mock_installer_requires_online_redemption_and_durable_order(fixture):
    result = run_removal(**fixture)
    events = fixture["actions"].events
    assert result.phase is Phase.CONFIRMED
    assert (
        events.index("reserved")
        < events.index("online_redemption")
        < events.index("stop")
    )
    assert events.index("stop") < events.index("remove") < events.index("clear")
    assert events.index("clear") < events.index("outcome_reported")
    assert SYNTHETIC_CODE not in repr(result) + repr(events)


def test_current_server_contract_blocks_without_consuming_grant(fixture):
    fake = fixture["grant_client"]
    fixture["grant_client"] = ExistingGrantClient(
        fake.state, fake.credentials, fake.transport
    )
    result = run_removal(**fixture)
    assert result.phase is Phase.BLOCKED
    assert result.code == "issuer_policy_contract_required"
    assert fixture["actions"].events == []


@pytest.mark.parametrize("provider", ["journal", "completion"])
def test_missing_durable_provider_blocks_before_authorization(fixture, provider):
    fixture[provider] = None
    assert run_removal(**fixture).phase is Phase.BLOCKED
    assert fixture["actions"].events == []


@pytest.mark.parametrize("field", ["device_id", "device_uid"])
def test_exact_local_identity_required_before_redemption(fixture, field):
    value = uuid4() if field == "device_id" else "another-device"
    fixture["attempt"] = replace(fixture["attempt"], **{field: value})
    assert run_removal(**fixture).phase is Phase.DENIED
    assert fixture["actions"].events == []


@pytest.mark.parametrize(
    "reason", ["invalid_code", "wrong_device", "expired", "revoked", "rotated"]
)
def test_mock_server_rejections_prevent_local_actions(fixture, reason):
    fixture["grant_client"].transport.failure = reason
    assert run_removal(**fixture).phase is Phase.DENIED
    assert not any(
        stage in fixture["actions"].events for stage in ("stop", "remove", "clear")
    )


def test_missing_connectivity_is_uncertain_not_offline_permission(fixture):
    fixture["grant_client"].transport.failure = "offline"
    result = run_removal(**fixture)
    assert result.phase is Phase.RECOVERY_REQUIRED
    assert result.code == "redemption_uncertain"
    assert "stop" not in fixture["actions"].events


def test_replay_cannot_restart_installer_or_redeem_used_code(fixture):
    assert run_removal(**fixture).phase is Phase.CONFIRMED
    before = list(fixture["actions"].events)
    assert run_removal(**fixture).phase is Phase.RECOVERY_REQUIRED
    assert before == fixture["actions"].events
    fixture["attempt"] = replace(fixture["attempt"], attempt_id=uuid4())
    assert run_removal(**fixture).phase is Phase.DENIED
    assert fixture["actions"].events.count("stop") == 1


@pytest.mark.parametrize(
    "stage,code",
    [
        ("stop", "service_stop_failed"),
        ("remove", "product_removal_failed"),
        ("clear", "identity_cleanup_failed"),
    ],
)
def test_partial_failure_retained_without_automatic_cleanup(fixture, stage, code):
    fixture["actions"].fail_stage = stage
    result = run_removal(**fixture)
    assert result.phase is Phase.RECOVERY_REQUIRED and result.code == code
    assert SYNTHETIC_CODE not in repr(result) + repr(fixture["actions"].events)
    assert (
        fixture["state_store"].load().enrolled
    )  # Fake actions never touch local state.
    if stage == "stop":
        assert "remove" not in fixture["actions"].events
    if stage != "clear":
        assert "clear" not in fixture["actions"].events


def test_primary_service_failure_survives_journal_and_reporting_failures(fixture):
    fixture["actions"].fail_stage = "stop"
    fixture["journal"].fail_phase = Phase.RECOVERY_REQUIRED
    fixture["completion"].fail = True
    result = run_removal(**fixture)
    assert result.code == "service_stop_failed"
    assert result.secondary_codes == ("journal_failed", "failure_report_failed")


@pytest.mark.parametrize("phase", [Phase.AUTHORIZED, Phase.ACTION_STARTED])
def test_failed_durable_write_prevents_destructive_callbacks(fixture, phase):
    fixture["journal"].fail_phase = phase
    assert run_removal(**fixture).phase is Phase.RECOVERY_REQUIRED
    assert "stop" not in fixture["actions"].events


@pytest.mark.parametrize(
    "operation", [Operation.UPGRADE, Operation.REPAIR, Operation.ROLLBACK, "remove"]
)
def test_msi_properties_or_other_operations_do_not_authorize_removal(
    fixture, operation
):
    fixture["attempt"] = replace(fixture["attempt"], operation=operation)
    assert run_removal(**fixture).phase is Phase.BLOCKED
    assert fixture["actions"].events == []


def test_completion_loss_does_not_reexecute_removal_or_claim_success(fixture):
    fixture["completion"].fail = True
    assert run_removal(**fixture).phase is Phase.COMPLETION_PENDING
    assert fixture["actions"].events.count("remove") == 1
    assert (Phase.COMPLETION_PENDING.value, "completion_unconfirmed") in fixture[
        "actions"
    ].events


def test_completion_must_match_device_and_attempt(fixture):
    fixture["completion"].wrong_binding = True
    assert run_removal(**fixture).phase is Phase.COMPLETION_PENDING


def test_specification_duplicate_ack_is_idempotent_not_new_removal(fixture):
    """Memory fake specification only; no receipt endpoint exists on server."""
    attempt, channel = fixture["attempt"], fixture["completion"]
    first = channel.report(attempt, Phase.LOCAL_COMPLETE, "local_removal_finished")
    assert (
        channel.report(attempt, Phase.LOCAL_COMPLETE, "local_removal_finished") == first
    )
    assert len(channel.receipts) == 1
    assert "remove" not in fixture["actions"].events


def test_specification_issuer_loss_refuses_atomic_redemption(fixture):
    """Future provider requirement, NOT implemented current-server enforcement."""

    class RevokedIssuer(QualifiedClient):
        def redeem(self, attempt, authorization_code):
            return Authorization(attempt.attempt_id, attempt.device_id, False, False)

    old = fixture["grant_client"]
    fixture["grant_client"] = RevokedIssuer(old.state, old.credentials, old.transport)
    assert run_removal(**fixture).phase is Phase.DENIED
    assert "online_redemption" not in fixture["actions"].events
    assert "stop" not in fixture["actions"].events


@pytest.mark.parametrize("field", ["attempt_id", "device_id", "issuer_policy_current"])
def test_unverified_authorization_binding_never_starts_installer(
    fixture, field, monkeypatch
):
    original = fixture["grant_client"].redeem

    def mismatch(attempt, code):
        reply = original(attempt, code)
        return replace(
            reply, **{field: False if field == "issuer_policy_current" else uuid4()}
        )

    monkeypatch.setattr(fixture["grant_client"], "redeem", mismatch)
    assert run_removal(**fixture).phase is Phase.RECOVERY_REQUIRED
    assert "stop" not in fixture["actions"].events


def test_malformed_redemption_result_is_sanitized(fixture, monkeypatch):
    monkeypatch.setattr(fixture["grant_client"], "redeem", lambda *args: None)
    result = run_removal(**fixture)
    assert result.code == "authorization_result_invalid"
    assert "stop" not in fixture["actions"].events


def test_identity_change_after_redemption_never_starts_installer(fixture, monkeypatch):
    original = fixture["grant_client"].redeem

    def change_identity(attempt, code):
        reply = original(attempt, code)
        state = fixture["state_store"].load()
        state.device_id = str(uuid4())
        fixture["state_store"].save(state)
        return reply

    monkeypatch.setattr(fixture["grant_client"], "redeem", change_identity)
    assert run_removal(**fixture).code == "local_identity_changed"
    assert "stop" not in fixture["actions"].events


def test_completion_preparation_failure_prevents_redemption(fixture, monkeypatch):
    def unavailable(attempt):
        raise OSError(SYNTHETIC_CODE)

    monkeypatch.setattr(fixture["completion"], "prepare", unavailable)
    assert run_removal(**fixture).code == "attempt_preparation_uncertain"
    assert "online_redemption" not in fixture["actions"].events


def test_pending_attempt_excludes_another_removal(fixture):
    fixture["completion"].fail = True
    assert run_removal(**fixture).phase is Phase.COMPLETION_PENDING
    fixture["attempt"] = replace(fixture["attempt"], attempt_id=uuid4())
    assert run_removal(**fixture).phase is Phase.RECOVERY_REQUIRED
    assert fixture["actions"].events.count("stop") == 1


def test_no_secret_reaches_diagnostics_or_installer_callbacks(fixture, capsys):
    fixture["actions"].fail_stage = "stop"
    result = run_removal(**fixture)
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""
    assert SYNTHETIC_CODE not in repr(result) + repr(fixture["actions"].events)
    # Installer callbacks take no code, credential, command-line or MSI property.
    assert fixture["actions"].events[-1] == "outcome_reported"


def test_pending_record_failure_preserves_primary_unconfirmed_result(fixture):
    fixture["completion"].fail = True
    fixture["journal"].fail_phase = Phase.COMPLETION_PENDING
    result = run_removal(**fixture)
    assert result.phase is Phase.COMPLETION_PENDING
    assert result.code == "completion_unconfirmed"
    assert result.secondary_codes == ("pending_record_failed",)

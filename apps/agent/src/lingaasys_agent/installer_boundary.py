"""Detached installer sequencing foundation; NOT an MSI custom action or tamper protection.

No native callbacks, storage, receipt endpoint or trusted broker are supplied.
Production integration must supply reviewed durable/authenticated providers.
The existing grant client deliberately fails readiness: its server contract
cannot prove current issuer/policy validity. Tests substitute explicit fakes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol
from uuid import UUID

from .credentials import CredentialStore
from .state import StateStore
from .transport import AgentTransport, AuthenticationRejected
from .uninstall import authorize_removal


class Operation(Enum):
    REMOVE = "remove"
    REPAIR = "repair"
    UPGRADE = "upgrade"
    ROLLBACK = "rollback"


class Phase(Enum):
    BLOCKED = "blocked"
    REQUESTED = "requested"
    AUTHORIZED = "authorized"
    ACTION_STARTED = "action_started"
    LOCAL_COMPLETE = "local_complete"
    DENIED = "denied"
    RECOVERY_REQUIRED = "recovery_required"
    COMPLETION_PENDING = "completion_pending"
    CONFIRMED = "confirmed"


@dataclass(frozen=True)
class Attempt:
    attempt_id: UUID
    device_id: UUID
    device_uid: str
    product_id: UUID
    operation: Operation

    def __post_init__(self) -> None:
        if any(
            type(value) is not UUID
            for value in (self.attempt_id, self.device_id, self.product_id)
        ):
            raise ValueError("Attempt requires explicit UUID identities")
        if not isinstance(self.device_uid, str) or not 0 < len(self.device_uid) <= 256:
            raise ValueError("Attempt requires a bounded device identity")


@dataclass(frozen=True)
class Authorization:
    attempt_id: UUID
    device_id: UUID
    authorized: bool
    issuer_policy_current: bool


@dataclass(frozen=True)
class Acknowledgement:
    """Result of a trusted authenticated channel, not a client-supplied JSON flag."""

    attempt_id: UUID
    device_id: UUID
    phase: Phase


@dataclass(frozen=True)
class Result:
    attempt_id: UUID
    device_id: UUID
    phase: Phase
    code: str
    secondary_codes: tuple[str, ...] = ()


class AttemptJournal(Protocol):
    """Future provider: exclusive reservation and durable, ordered writes.

    reserve must also exclude another open attempt for this device/product.
    A caller boolean or ordinary MSI property cannot implement this contract.
    """

    def reserve(self, attempt: Attempt) -> None: ...

    def record(self, attempt: Attempt, phase: Phase, code: str) -> None: ...


class GrantClient(Protocol):
    """Issuer/policy checks must be atomic WITH the existing grant redemption."""

    def ready(self) -> bool: ...

    def redeem(self, attempt: Attempt, authorization_code: str) -> Authorization: ...


class CompletionChannel(Protocol):
    """Future authenticated, attempt-bound, idempotent outcome channel.

    prepare must durably arrange reporting after local credential clearing;
    it must not depend on a credential that removal will destroy. No such
    operational provider exists in this foundation.
    """

    def prepare(self, attempt: Attempt) -> None: ...

    def report(self, attempt: Attempt, phase: Phase, code: str) -> Acknowledgement: ...


class InstallerActions(Protocol):
    """Trusted future broker callbacks; NEVER infer authorization from MSI properties."""

    def stop_service(self) -> None: ...

    def remove_product(self) -> None: ...

    def clear_local_identity(self) -> None: ...


class ExistingGrantClient:
    """Reuse existing online redemption, without pretending its missing checks exist."""

    def __init__(
        self, state: StateStore, credentials: CredentialStore, transport: AgentTransport
    ):
        self.state = state
        self.credentials = credentials
        self.transport = transport

    def ready(self) -> bool:
        # Current wire response is only authorized=True. No current-issuer /
        # policy-epoch check or attempt-bound authorization receipt exists.
        return False

    def redeem(self, attempt: Attempt, authorization_code: str) -> Authorization:
        state = authorize_removal(
            authorization_code=authorization_code,
            state_store=self.state,
            credential_store=self.credentials,
            transport=self.transport,
        )
        return Authorization(attempt.attempt_id, UUID(state.device_id), True, False)


def run_removal(
    *,
    attempt: Attempt,
    authorization_code: str,
    state_store: StateStore,
    grant_client: GrantClient,
    journal: AttemptJournal | None,
    completion: CompletionChannel | None,
    actions: InstallerActions,
) -> Result:
    """One invocation, no retry, no native operations and no exception-body logging.

    This is sequencing around injected providers, NOT verification of those
    providers or an OS protection boundary. Missing production prerequisites
    block before a grant can be consumed. Repair/upgrade/rollback must use
    separately reviewed lifecycles and cannot silently become product removal.
    """

    def result(phase: Phase, code: str, secondary: tuple[str, ...] = ()) -> Result:
        return Result(attempt.attempt_id, attempt.device_id, phase, code, secondary)

    if attempt.operation is not Operation.REMOVE:
        return result(Phase.BLOCKED, "separate_lifecycle_required")
    if journal is None or completion is None:
        return result(Phase.BLOCKED, "durable_providers_required")
    try:
        if grant_client.ready() is not True:
            return result(Phase.BLOCKED, "issuer_policy_contract_required")
        state = state_store.load()
        if (
            not state.enrolled
            or str(attempt.device_id) != state.device_id
            or not attempt.device_uid
            or attempt.device_uid != state.device_uid
        ):
            return result(Phase.DENIED, "device_identity_mismatch")
        binding = (state.device_id, state.device_uid, state.server_url)
        if not authorization_code or len(authorization_code) > 256:
            return result(Phase.DENIED, "authorization_input_invalid")
    except Exception:  # noqa: BLE001 (provider diagnostics can contain secrets)
        return result(Phase.BLOCKED, "preflight_failed")
    try:
        journal.reserve(attempt)
        journal.record(attempt, Phase.REQUESTED, "authorization_requested")
        completion.prepare(attempt)
    except Exception:  # noqa: BLE001
        # Reservation/preparation may have partially persisted. Never replay it.
        return result(Phase.RECOVERY_REQUIRED, "attempt_preparation_uncertain")

    def failed(code: str) -> Result:
        secondary = []
        try:
            journal.record(attempt, Phase.RECOVERY_REQUIRED, code)
        except Exception:  # noqa: BLE001
            secondary.append("journal_failed")
        try:
            completion.report(attempt, Phase.RECOVERY_REQUIRED, code)
        except Exception:  # noqa: BLE001
            secondary.append("failure_report_failed")
        return result(Phase.RECOVERY_REQUIRED, code, tuple(secondary))

    def pending(code: str) -> Result:
        try:
            journal.record(attempt, Phase.COMPLETION_PENDING, code)
        except Exception:  # noqa: BLE001
            return result(Phase.COMPLETION_PENDING, code, ("pending_record_failed",))
        return result(Phase.COMPLETION_PENDING, code)

    try:
        authorization = grant_client.redeem(attempt, authorization_code)
    except AuthenticationRejected:
        try:
            journal.record(attempt, Phase.DENIED, "authorization_denied")
        except Exception:  # noqa: BLE001
            return failed("denial_record_failed")
        return result(Phase.DENIED, "authorization_denied")
    except Exception:  # noqa: BLE001
        # A network failure cannot prove the server did not consume the grant.
        return failed("redemption_uncertain")
    if type(authorization) is not Authorization:
        return failed("authorization_result_invalid")
    if (
        type(authorization.device_id) is not UUID
        or type(authorization.attempt_id) is not UUID
    ):
        return failed("authorization_result_invalid")
    if authorization.authorized is not True:
        try:
            journal.record(attempt, Phase.DENIED, "authorization_denied")
        except Exception:  # noqa: BLE001
            return failed("denial_record_failed")
        return result(Phase.DENIED, "authorization_denied")
    if (
        authorization.device_id != attempt.device_id
        or authorization.attempt_id != attempt.attempt_id
        or authorization.issuer_policy_current is not True
    ):
        return failed("authorization_binding_unverified")
    try:
        current = state_store.load()
        if binding != (current.device_id, current.device_uid, current.server_url):
            return failed("local_identity_changed")
        journal.record(attempt, Phase.AUTHORIZED, "grant_redeemed")
        journal.record(attempt, Phase.ACTION_STARTED, "installer_started")
    except Exception:  # noqa: BLE001
        return failed("authorized_record_failed")
    for stage, method in (
        ("service_stop_failed", "stop_service"),
        ("product_removal_failed", "remove_product"),
        ("identity_cleanup_failed", "clear_local_identity"),
    ):
        try:
            getattr(actions, method)()
        except Exception:  # noqa: BLE001
            return failed(stage)
    try:
        journal.record(attempt, Phase.LOCAL_COMPLETE, "local_removal_finished")
        acknowledgement = completion.report(
            attempt, Phase.LOCAL_COMPLETE, "local_removal_finished"
        )
        if acknowledgement != Acknowledgement(
            attempt.attempt_id, attempt.device_id, Phase.LOCAL_COMPLETE
        ):
            return pending("completion_binding_unverified")
        journal.record(attempt, Phase.CONFIRMED, "completion_acknowledged")
    except Exception:  # noqa: BLE001
        return pending("completion_unconfirmed")
    return result(Phase.CONFIRMED, "completion_acknowledged")

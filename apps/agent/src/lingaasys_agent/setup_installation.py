"""Crash-aware installer integration; not exposed by preview IPC.

No qualified operational provider is installed. SQLite is a local journal,
not backend removal persistence or a replacement for protected broker hosting.
"""

import re
import sqlite3
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from .enrollment import enroll
from .setup_enrollment import APPROVED_API, validate_authorization


@dataclass(frozen=True)
class InstallRequest:
    attempt_id: UUID
    machine_id: UUID
    package_sha256: str
    api_base: str

    def __post_init__(self):
        if (
            type(self.attempt_id) is not UUID
            or type(self.machine_id) is not UUID
            or not isinstance(self.package_sha256, str)
            or re.fullmatch("[0-9a-f]{64}", self.package_sha256) is None
            or self.api_base != APPROVED_API
        ):
            raise ValueError("SETUP_REQUEST_REJECTED")


STEPS = (
    "msi",
    "enrollment",
    "service_configuration",
    "service_start",
    "evidence",
    "automatic_start",
)


@dataclass(frozen=True)
class EnrollmentIdentity:
    device_id: UUID
    device_uid: str

    def __post_init__(self):
        if (
            type(self.device_id) is not UUID
            or not isinstance(self.device_uid, str)
            or len(self.device_uid) not in (32, 36)
        ):
            raise ValueError("SETUP_DEVICE_BINDING_REJECTED")
        try:
            UUID(self.device_uid)
        except ValueError:
            raise ValueError("SETUP_DEVICE_BINDING_REJECTED") from None


class InstallJournal:
    """Atomic local reservation/CAS and event writes on caller-owned SQLite.

    Requires a dedicated protected autocommit connection, not the API database.
    synchronous FULL is used. Placement/ACL/anti-tamper are NOT attested here.
    One attempt ever per machine: recovery must reconcile before new authority.
    No method deletes attempts, resets identities or stores authorization bytes.
    """

    def __init__(self, connection: sqlite3.Connection):
        if connection.in_transaction or connection.isolation_level is not None:
            raise ValueError("SETUP_JOURNAL_CONNECTION_REJECTED")
        self.db = connection
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS install_attempt (
                id TEXT PRIMARY KEY, machine TEXT NOT NULL UNIQUE,
                package TEXT NOT NULL, api TEXT NOT NULL, state TEXT NOT NULL,
                version INTEGER NOT NULL, device_id TEXT UNIQUE, device_uid TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS install_event (
                attempt TEXT NOT NULL REFERENCES install_attempt(id),
                sequence INTEGER NOT NULL, state TEXT NOT NULL,
                created_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                PRIMARY KEY(attempt, sequence));
        """)

    def reserve(self, request: InstallRequest):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute(
                "INSERT INTO install_attempt (id,machine,package,api,state,version) VALUES (?, ?, ?, ?, ?, 0)",
                (
                    str(request.attempt_id),
                    str(request.machine_id),
                    request.package_sha256,
                    request.api_base,
                    "reserved",
                ),
            )
            self.db.execute(
                "INSERT INTO install_event (attempt,sequence,state) VALUES (?, 0, ?)",
                (str(request.attempt_id), "reserved"),
            )
            self.db.commit()
        except Exception:  # noqa: BLE001 - fixed diagnostics at journal/provider boundaries
            self.db.rollback()
            raise RuntimeError("SETUP_ATTEMPT_REQUIRES_REVIEW") from None

    def transition(self, request: InstallRequest, expected: str, state: str):
        allowed = {("reserved", "msi_intent")}
        allowed.add(("reserved", "cancelled"))
        for index, step in enumerate(STEPS):
            allowed.add((f"{step}_intent", f"{step}_completed"))
            allowed.add((f"{step}_intent", "recovery_required"))
            allowed.add((f"{step}_completed", "recovery_required"))
            if index + 1 < len(STEPS):
                allowed.add((f"{step}_completed", f"{STEPS[index + 1]}_intent"))
        allowed.update(
            {
                ("msi_intent", "reboot_required"),
                ("automatic_start_completed", "evidence_pending"),
            }
        )
        if (expected, state) not in allowed:
            raise ValueError("SETUP_TRANSITION_REJECTED")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "UPDATE install_attempt SET state=?, version=version+1 "
                "WHERE id=? AND machine=? AND package=? AND api=? AND state=? "
                "RETURNING version",
                (
                    state,
                    str(request.attempt_id),
                    str(request.machine_id),
                    request.package_sha256,
                    request.api_base,
                    expected,
                ),
            ).fetchone()
            if row is None:
                raise RuntimeError("SETUP_TRANSITION_CONFLICT")
            self.db.execute(
                "INSERT INTO install_event (attempt,sequence,state) VALUES (?, ?, ?)",
                (str(request.attempt_id), row[0], state),
            )
            self.db.commit()
        except Exception:  # noqa: BLE001 - fixed diagnostics at journal/provider boundaries
            self.db.rollback()
            raise RuntimeError("SETUP_JOURNAL_FAILED") from None

    def state(self, request: InstallRequest):
        row = self.db.execute(
            "SELECT state FROM install_attempt WHERE id=? AND machine=? "
            "AND package=? AND api=?",
            (
                str(request.attempt_id),
                str(request.machine_id),
                request.package_sha256,
                request.api_base,
            ),
        ).fetchone()
        return row[0] if row else None

    def bind_identity(self, request: InstallRequest, identity: EnrollmentIdentity):
        if type(identity) is not EnrollmentIdentity:
            raise ValueError("SETUP_DEVICE_BINDING_REJECTED")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row = self.db.execute(
                "UPDATE install_attempt SET device_id=?, device_uid=?, version=version+1 "
                "WHERE id=? AND machine=? AND package=? AND api=? "
                "AND state='enrollment_intent' AND device_id IS NULL AND device_uid IS NULL "
                "RETURNING version",
                (
                    str(identity.device_id),
                    identity.device_uid,
                    str(request.attempt_id),
                    str(request.machine_id),
                    request.package_sha256,
                    request.api_base,
                ),
            ).fetchone()
            if row is None:
                raise RuntimeError("SETUP_DEVICE_BINDING_CONFLICT")
            self.db.execute(
                "INSERT INTO install_event (attempt,sequence,state) VALUES (?, ?, 'identity_bound')",
                (str(request.attempt_id), row[0]),
            )
            self.db.commit()
        except Exception:  # noqa: BLE001 - sanitize storage errors
            self.db.rollback()
            raise RuntimeError("SETUP_DEVICE_BINDING_FAILED") from None


class QualifiedBrokerOperations(Protocol):
    """Trusted in-process providers, NEVER supplied by IPC or request flags.

    preflight checks publisher/paths/elevation/peer/session/TLS/policy/backend
    audit and holds package/dependency handles through execution. MSI execution
    rechecks current authority at start. Enrollment uses fresh protected stores
    and existing enroll/DPAPI/TLS contracts. Evidence requires actual service
    and backend claims; a broker's own heartbeat is insufficient.
    These providers and their native trust host are not implemented here.
    """

    def preflight(self, request: InstallRequest) -> None: ...
    def install_msi(self, request: InstallRequest) -> int: ...
    def enroll(
        self, request: InstallRequest, authorization: str
    ) -> EnrollmentIdentity: ...
    def configure_service(self, request: InstallRequest) -> None: ...
    def start_service(self, request: InstallRequest) -> None: ...
    def verify_evidence(
        self, request: InstallRequest, identity: EnrollmentIdentity
    ) -> None: ...
    def enable_automatic_start(
        self, request: InstallRequest, identity: EnrollmentIdentity
    ) -> None: ...


class ExistingEnrollmentStep:
    """Call existing enrollment once with explicitly provisioned stores/transport.

    Does not substitute a broker heartbeat for real service-account proof.
    Trusted embedding must attest fresh target, DPAPI/ACL and verified TLS;
    accepting these Python objects is not a trust boundary or RPC activation.
    """

    def __init__(self, *, config, state_store, credential_store, transport):
        self.config = config
        self.state_store = state_store
        self.credential_store = credential_store
        self.transport = transport

    def enroll(self, request: InstallRequest, authorization: str):
        self.config.validate()
        if (
            self.config.server_url != request.api_base
            or self.config.allow_loopback_http
            or not validate_authorization(authorization)
        ):
            raise ValueError("SETUP_INPUT_REJECTED")
        state = self.state_store.load()
        # Partial credentials/UID are recovery state too, never fresh installation.
        if (
            state.device_uid
            or state.device_id
            or state.server_url
            or self.credential_store.load_device_credential()
        ):
            raise ValueError("SETUP_EXISTING_IDENTITY_REQUIRES_REVIEW")
        result = enroll(
            config=self.config,
            token=authorization,
            state_store=self.state_store,
            credential_store=self.credential_store,
            transport=self.transport,
        )
        return EnrollmentIdentity(UUID(result.device_id), result.device_uid)


@dataclass(frozen=True)
class InstallResult:
    state: str
    code: str
    installation_succeeded: bool = False


def run_installation(
    *,
    request,
    authorization,
    journal,
    operations=None,
    cancellation=None,
    progress=None,
):
    """Record intent before effects; never retry enrollment or compensate removal.

    Default blocks before token use/reservation. Injected callbacks test ordering,
    not trust. Even all callbacks returning cannot produce installation success.
    Crash/exception after intent requires authorized reconciliation, not resume.
    """
    if type(request) is not InstallRequest:
        return InstallResult("blocked", "SETUP_INPUT_REJECTED")
    if operations is None:
        return InstallResult("blocked", "SETUP_QUALIFIED_BROKER_REQUIRED")
    if not validate_authorization(authorization):
        return InstallResult("blocked", "SETUP_INPUT_REJECTED")

    def cancelled():
        return cancellation is not None and cancellation.is_set()

    def notify(state):
        if progress is not None:
            try:
                progress(state)
            except Exception:  # noqa: BLE001, S110 - observer exception text must not expose secrets
                pass

    if cancelled():
        return InstallResult("cancelled", "SETUP_CANCELLED_BEFORE_START")
    try:
        operations.preflight(request)
    except Exception:  # noqa: BLE001 - fixed diagnostics at journal/provider boundaries
        return InstallResult("blocked", "SETUP_TRUST_OR_POLICY_REJECTED")
    try:
        journal.reserve(request)
    except Exception:  # noqa: BLE001 - fixed diagnostics at journal/provider boundaries
        return InstallResult("recovery_required", "SETUP_ATTEMPT_REQUIRES_REVIEW")
    previous = "reserved"
    identity = None
    for step in STEPS:
        if cancelled():
            target = "cancelled" if previous == "reserved" else "recovery_required"
            try:
                journal.transition(request, previous, target)
            except Exception:  # noqa: BLE001 - preserve intent and fixed diagnostic
                return InstallResult("recovery_required", "SETUP_JOURNAL_FAILED")
            notify(target)
            return InstallResult(target, "SETUP_CANCELLED_REVIEW_REQUIRED")
        intent = f"{step}_intent"
        try:
            journal.transition(request, previous, intent)
        except Exception:  # noqa: BLE001 - fixed diagnostics at journal/provider boundaries
            return InstallResult("recovery_required", "SETUP_JOURNAL_FAILED")
        notify(intent)
        try:
            if step == "msi":
                code = operations.install_msi(request)
                if type(code) is not int or code not in (0, 3010):
                    raise RuntimeError("SETUP_MSI_FAILED")
                if code == 3010:
                    journal.transition(request, intent, "reboot_required")
                    return InstallResult(
                        "reboot_required", "SETUP_REBOOT_REVIEW_REQUIRED"
                    )
            elif step == "enrollment":
                identity = operations.enroll(request, authorization)
                journal.bind_identity(request, identity)
            elif step == "service_configuration":
                operations.configure_service(request)
            elif step == "service_start":
                operations.start_service(request)
            elif step == "evidence":
                operations.verify_evidence(request, identity)
            else:
                operations.enable_automatic_start(request, identity)
        except Exception:  # noqa: BLE001 - fixed diagnostics at journal/provider boundaries
            try:
                journal.transition(request, intent, "recovery_required")
            except Exception:  # noqa: BLE001 - fixed diagnostics at journal/provider boundaries
                return InstallResult("recovery_required", "SETUP_JOURNAL_FAILED")
            return InstallResult("recovery_required", "SETUP_OPERATION_UNCERTAIN")
        previous = f"{step}_completed"
        try:
            journal.transition(request, intent, previous)
        except Exception:  # noqa: BLE001 - fixed diagnostics at journal/provider boundaries
            return InstallResult("recovery_required", "SETUP_JOURNAL_FAILED")
    try:
        journal.transition(request, previous, "evidence_pending")
    except Exception:  # noqa: BLE001 - fixed diagnostics at journal/provider boundaries
        return InstallResult("recovery_required", "SETUP_JOURNAL_FAILED")
    return InstallResult("evidence_pending", "SETUP_NATIVE_BACKEND_CLAIM_REQUIRED")

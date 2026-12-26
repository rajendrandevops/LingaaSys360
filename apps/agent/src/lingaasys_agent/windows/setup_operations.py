"""Concrete coordinator providers. No production composition/activation exists.

All native entry points require an independently supplied trusted authority.
Python injection is not a security boundary. The signed native host must own
policy, machine/peer attestation and durable server start claims, never pipe flags.
"""

import ctypes
import hashlib
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..setup_installation import ExistingEnrollmentStep
from .security import verify_service_directory


class UnqualifiedAuthority:
    def require(self, request, operation):
        raise RuntimeError("SETUP_NATIVE_QUALIFICATION_REQUIRED")


def verify_provisioning_descriptor(descriptor):
    import win32security

    owner = descriptor.GetSecurityDescriptorOwner()
    if (
        owner is None
        or win32security.ConvertSidToStringSid(owner)
        not in {"S-1-5-18", "S-1-5-32-544"}
        or not descriptor.GetSecurityDescriptorControl()[0] & 0x1000
    ):
        raise RuntimeError("SETUP_STATE_OWNER_OR_DACL_REJECTED")


def verify_provisioning_directory(path):
    import win32security

    verify_service_directory(path)
    descriptor = win32security.GetNamedSecurityInfo(
        str(path),
        win32security.SE_FILE_OBJECT,
        win32security.OWNER_SECURITY_INFORMATION
        | win32security.DACL_SECURITY_INFORMATION,
    )
    verify_provisioning_descriptor(descriptor)


@dataclass(frozen=True)
class ServiceObservation:
    binary: str
    account: str
    start_type: int
    service_type: int
    state: int


class WindowsNativeOperations:
    """Lazy Win32 adapters; construction has no OS/service/state side effects."""

    def __init__(self, authority=None, *, scm=None, msi=None, files=None):
        self.authority = authority or UnqualifiedAuthority()
        self._scm, self._msi, self._files = scm, msi, files

    def _service(self, request, rights):
        self.authority.require(request, "service_access")
        if self._scm is None:
            import win32service

            self._scm = win32service
        scm = self._scm
        manager = scm.OpenSCManager(None, None, 1)
        try:
            handle = scm.OpenService(manager, "LingaaSys360Agent", rights)
        except Exception:  # noqa: BLE001 - close handles, never emit native error text
            scm.CloseServiceHandle(manager)
            raise RuntimeError("SETUP_SERVICE_ACCESS_FAILED") from None
        return scm, manager, handle

    def inspect(self, request):
        scm, manager, handle = self._service(request, 1 | 4)
        try:
            config, status = (
                scm.QueryServiceConfig(handle),
                scm.QueryServiceStatus(handle),
            )
            return ServiceObservation(
                config[3], config[7], config[1], config[0], status[1]
            )
        finally:
            scm.CloseServiceHandle(handle)
            scm.CloseServiceHandle(manager)

    def configure(self, request):
        scm, manager, handle = self._service(request, 1 | 2)
        try:
            actions = [(1, delay) for delay in (60000, 120000, 300000)]
            scm.ChangeServiceConfig2(
                handle,
                2,
                {
                    "ResetPeriod": 3600,
                    "RebootMsg": "",
                    "Command": "",
                    "Actions": actions,
                },
            )
            scm.ChangeServiceConfig2(handle, 4, True)
            actual = scm.QueryServiceConfig2(handle, 2)
            if (
                actual["ResetPeriod"] != 3600
                or list(actual["Actions"]) != actions
                or actual.get("Command")
                or not scm.QueryServiceConfig2(handle, 4)
            ):
                raise RuntimeError("SETUP_RECOVERY_READBACK_FAILED")
        finally:
            scm.CloseServiceHandle(handle)
            scm.CloseServiceHandle(manager)

    def start(self, request):
        scm, manager, handle = self._service(request, 4 | 16)
        try:
            if scm.QueryServiceStatus(handle)[1] != 1:
                raise RuntimeError("SETUP_FRESH_SERVICE_REQUIRED")
            scm.StartService(handle, None)
            deadline = time.monotonic() + 30
            while scm.QueryServiceStatus(handle)[1] != 4:
                if time.monotonic() >= deadline:
                    raise RuntimeError("SETUP_SERVICE_START_UNCERTAIN")
                time.sleep(0.1)
        finally:
            scm.CloseServiceHandle(handle)
            scm.CloseServiceHandle(manager)

    def automatic(self, request):
        scm, manager, handle = self._service(request, 1 | 2)
        try:
            # No account, binary, password or dependencies are replaced.
            scm.ChangeServiceConfig(
                handle, 0xFFFFFFFF, 2, 0xFFFFFFFF, None, None, 0, None, None, None, None
            )
            if scm.QueryServiceConfig(handle)[1] != 2:
                raise RuntimeError("SETUP_AUTO_START_READBACK_FAILED")
        finally:
            scm.CloseServiceHandle(handle)
            scm.CloseServiceHandle(manager)

    def package_lease(self, request, path, digest):
        self.authority.require(request, "package_publisher_placement")
        if self._files is None:
            import win32file

            self._files = win32file
        files = self._files
        handle = files.CreateFile(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
        try:
            size = files.GetFileSize(handle)
            if not 0 < size <= 256 * 1024 * 1024:
                raise RuntimeError("SETUP_PACKAGE_SIZE_REJECTED")
            hashed = hashlib.sha256()
            remaining = size
            while remaining:
                _, chunk = files.ReadFile(handle, min(65536, remaining))
                if not chunk:
                    raise RuntimeError("SETUP_PACKAGE_READ_FAILED")
                hashed.update(chunk)
                remaining -= len(chunk)
            if hashed.hexdigest() != digest:
                raise RuntimeError("SETUP_PACKAGE_HASH_REJECTED")
            return handle
        except Exception:  # noqa: BLE001 - no path/body in diagnostics
            handle.Close()
            raise RuntimeError("SETUP_PACKAGE_REJECTED") from None

    def install(self, request, package):
        # A fresh server start claim AND qualified MSI gate are required here,
        # not merely during UI/preflight. Default authority refuses before DLL load.
        self.authority.require(request, "durable_install_start_and_msi_gate")
        msi = self._msi
        if msi is None:
            msi = ctypes.WinDLL("msi.dll", use_last_error=True, winmode=0x00000800)
            msi.MsiInstallProductW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
            msi.MsiInstallProductW.restype = ctypes.c_uint
            msi.MsiSetInternalUI.argtypes = [ctypes.c_uint, ctypes.c_void_p]
            msi.MsiSetInternalUI.restype = ctypes.c_uint
        previous = msi.MsiSetInternalUI(2, None)
        try:
            # Fixed non-secret properties; never authorization or token values.
            return int(
                msi.MsiInstallProductW(str(package), "ALLUSERS=1 REBOOT=ReallySuppress")
            )
        finally:
            msi.MsiSetInternalUI(previous, None)


class NativeSetupOperations:
    """QualifiedBrokerOperations implementation with caller-owned dependencies.

    paths/config/stores/transport/trust are trusted host composition, not JSON.
    No callback or arbitrary response boolean establishes evidence. Native trust
    qualification remains absent; default authority blocks every public stage.
    """

    def __init__(
        self,
        *,
        package,
        executable,
        layout,
        enrollment: ExistingEnrollmentStep,
        proof,
        native=None,
        authority=None,
        directory_check=verify_provisioning_directory,
    ):
        self.package, self.executable = Path(package), Path(executable)
        self.layout, self.enrollment, self.proof = layout, enrollment, proof
        self.authority = authority or UnqualifiedAuthority()
        self.native = native or WindowsNativeOperations(self.authority)
        self.directory_check = directory_check
        self.lease = None
        self.binding = None
        self.identity = None
        self.evidence = None

    def _require(self, request, operation):
        self.authority.require(request, operation)
        if self.binding is None and operation != "preflight":
            raise RuntimeError("SETUP_PREFLIGHT_REQUIRED")
        if self.binding is not None and request != self.binding:
            raise RuntimeError("SETUP_ATTEMPT_BINDING_CHANGED")

    def preflight(self, request):
        self._require(request, "preflight")
        from ..credentials import WindowsDpapiCredentialStore
        from ..service_installation_proof import SignedServiceEvidence

        if type(self.proof) is not SignedServiceEvidence:
            raise RuntimeError("SETUP_SIGNED_EVIDENCE_REQUIRED")
        if type(self.enrollment.credential_store) is not WindowsDpapiCredentialStore:
            raise RuntimeError("SETUP_DPAPI_STORE_REQUIRED")
        if any(
            Path(path) != Path(self.layout.state_dir)
            for path in (
                self.enrollment.config.state_dir,
                self.enrollment.state_store.state_dir,
                self.enrollment.credential_store.state_dir,
            )
        ):
            raise RuntimeError("SETUP_STATE_PATH_BINDING_REJECTED")
        if self.binding is not None or self.lease is not None:
            raise RuntimeError("SETUP_OPERATION_ALREADY_USED")
        if (
            self.enrollment.config.server_url != request.api_base
            or self.enrollment.config.allow_loopback_http
        ):
            raise RuntimeError("SETUP_SERVER_POLICY_REJECTED")
        # Inspecting fresh state is permitted only AFTER trusted target attestation.
        if self.enrollment.credential_store.path.exists():
            raise RuntimeError("SETUP_EXISTING_IDENTITY_REQUIRES_REVIEW")
        state = self.enrollment.state_store.load()
        if state.device_uid or state.device_id or state.server_url:
            raise RuntimeError("SETUP_EXISTING_IDENTITY_REQUIRES_REVIEW")
        self.lease = self.native.package_lease(
            request, self.package, request.package_sha256
        )
        self.binding = request

    def install_msi(self, request):
        self._require(request, "install")
        if self.binding != request or self.lease is None:
            raise RuntimeError("SETUP_PACKAGE_LEASE_REQUIRED")
        return self.native.install(request, self.package)

    def enroll(self, request, authorization):
        self._require(request, "provision_dpapi")
        if self.enrollment.credential_store.path.exists():
            raise RuntimeError("SETUP_EXISTING_IDENTITY_REQUIRES_REVIEW")
        self.directory_check(self.layout.state_dir)
        self.directory_check(self.layout.log_dir)
        # Production authority must attest the DPAPI store/transport and TLS policy.
        self.identity = self.enrollment.enroll(request, authorization)
        return self.identity

    def _service(self, request, *, automatic=False, running=False):
        result = self.native.inspect(request)
        if (
            type(result) is not ServiceObservation
            or result.binary
            not in (str(self.executable), '"' + str(self.executable) + '"')
            or result.account.casefold() != r"nt authority\localservice"
            or result.service_type != 16
            or result.start_type != (2 if automatic else 3)
            or result.state != (4 if running else 1)
        ):
            raise RuntimeError("SETUP_SERVICE_BINDING_REJECTED")

    def _identity_current(self, request):
        state = self.enrollment.state_store.load()
        if (
            self.identity is None
            or state.device_id != str(self.identity.device_id)
            or state.device_uid != self.identity.device_uid
            or state.server_url != request.api_base
            or not self.enrollment.credential_store.load_device_credential()
        ):
            raise RuntimeError("SETUP_ENROLLED_BINDING_CHANGED")

    def configure_service(self, request):
        self._require(request, "configure_service")
        self._identity_current(request)
        self._service(request)
        self.native.configure(request)
        self._service(request)

    def start_service(self, request):
        self._require(request, "manual_start")
        self._identity_current(request)
        if self.identity is None:
            raise RuntimeError("SETUP_ENROLLMENT_REQUIRED")
        self._service(request)
        self.native.start(request)
        self._service(request, running=True)

    def verify_evidence(self, request, identity):
        self._require(request, "qualified_service_backend_proof")
        self._identity_current(request)
        from ..service_installation_proof import SignedServiceEvidence

        if type(self.proof) is not SignedServiceEvidence:
            raise RuntimeError("SETUP_SIGNED_EVIDENCE_REQUIRED")
        if identity != self.identity or identity is None:
            raise RuntimeError("SETUP_DEVICE_BINDING_REJECTED")
        self._service(request, running=True)
        self.evidence = self.proof.verify(request, identity)

    def enable_automatic_start(self, request, identity):
        self._require(request, "automatic_start")
        self._identity_current(request)
        from ..service_installation_proof import SignedServiceEvidence

        if type(self.proof) is not SignedServiceEvidence:
            raise RuntimeError("SETUP_SIGNED_EVIDENCE_REQUIRED")
        if identity != self.identity or self.evidence is None:
            raise RuntimeError("SETUP_EVIDENCE_REQUIRED")
        # Reverify signed freshness/identity immediately before the mutation.
        self.proof.recheck(self.evidence, request, identity)
        self._service(request, running=True)
        self.native.automatic(request)
        self._service(request, automatic=True, running=True)

    def close(self):
        if self.lease is not None:
            self.lease.Close()
            self.lease = None


def compose_native_operations(
    *, request, package, executable, layout, proof, authority=None
):
    """Real DPAPI/verified-HTTPS composition; no live activation is supplied.

    All paths, authority and proof trust are native-host policy, not wire fields.
    Default refuses before creating a TLS context, reading state or opening SCM.
    """
    gate = authority or UnqualifiedAuthority()
    gate.require(request, "qualified_native_composition")
    from ..config import AgentConfig
    from ..credentials import WindowsDpapiCredentialStore
    from ..state import StateStore
    from ..transport import UrlLibTransport

    config = AgentConfig(server_url=request.api_base, state_dir=layout.state_dir)
    config.validate()
    enrollment = ExistingEnrollmentStep(
        config=config,
        state_store=StateStore(layout.state_dir),
        credential_store=WindowsDpapiCredentialStore(layout.state_dir),
        transport=UrlLibTransport(
            base_url=request.api_base, agent_version=config.agent_version
        ),
    )
    return NativeSetupOperations(
        package=package,
        executable=executable,
        layout=layout,
        enrollment=enrollment,
        proof=proof,
        authority=gate,
    )


@contextmanager
def protected_install_journal(*, request, path, authority=None):
    """Dedicated broker SQLite, never API/PG persistence. Bootstrap owns ACLs.

    Authority must hold/prove the journal directory/ancestors for the lifetime.
    Unknown/existing unversioned databases are refused, not stamped or migrated.
    """
    gate = authority or UnqualifiedAuthority()
    gate.require(request, "protected_journal_path_and_handles")
    from ..setup_installation import InstallJournal

    path = Path(path)
    if not path.is_absolute() or path.name != "install-attempts.sqlite":
        raise ValueError("SETUP_JOURNAL_PATH_REJECTED")
    for ancestor in (path, *path.parents):
        if ancestor.is_symlink() or ancestor.is_junction():
            raise ValueError("SETUP_JOURNAL_PATH_REJECTED")
    db = sqlite3.connect(path, isolation_level=None)
    try:
        tables = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if (tables and version != 1) or version not in (0, 1):
            raise RuntimeError("SETUP_JOURNAL_REVIEW_REQUIRED")
        journal = InstallJournal(db)
        if not tables:
            db.execute("PRAGMA user_version=1")
        yield journal
    finally:
        db.close()

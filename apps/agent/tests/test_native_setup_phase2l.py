"""Native adapter calls intercepted; no MSI/SCM or installed-state access."""

from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from lingaasys_agent.setup_enrollment import APPROVED_API
from lingaasys_agent.setup_installation import EnrollmentIdentity, InstallRequest
from lingaasys_agent.windows.setup_operations import (
    NativeSetupOperations,
    ServiceObservation,
    WindowsNativeOperations,
)


class Authority:
    def __init__(self):
        self.calls = []

    def require(self, request, operation):
        self.calls.append(operation)


@pytest.fixture
def request_data():
    return InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API)


@pytest.mark.parametrize(
    "method,args",
    [
        ("inspect", ()),
        ("configure", ()),
        ("start", ()),
        ("automatic", ()),
        ("install", ("not-an-msi",)),
        ("package_lease", ("not-an-msi", "a" * 64)),
    ],
)
def test_default_native_gate_precedes_all_os_access(request_data, method, args):
    with pytest.raises(RuntimeError, match="QUALIFICATION_REQUIRED"):
        getattr(WindowsNativeOperations(), method)(request_data, *args)


def test_msi_adapter_fixed_properties_restores_ui_and_never_passes_secret(request_data):
    calls = []

    class MSI:
        def MsiSetInternalUI(self, level, owner):
            calls.append(("ui", level))
            return 5

        def MsiInstallProductW(self, path, properties):
            calls.append((path, properties))
            return 3010

    adapter = WindowsNativeOperations(Authority(), msi=MSI())
    assert adapter.install(request_data, "synthetic-package.msi") == 3010
    assert calls == [
        ("ui", 2),
        ("synthetic-package.msi", "ALLUSERS=1 REBOOT=ReallySuppress"),
        ("ui", 5),
    ]


def test_msi_native_failure_still_restores_ui(request_data):
    levels = []

    class MSI:
        def MsiSetInternalUI(self, level, owner):
            levels.append(level)
            return 5

        def MsiInstallProductW(self, *args):
            raise OSError("SYNTHETIC")

    with pytest.raises(OSError):
        WindowsNativeOperations(Authority(), msi=MSI()).install(
            request_data, "synthetic.msi"
        )
    assert levels == [2, 5]


@pytest.fixture
def composition(tmp_path):
    from lingaasys_agent.credentials import WindowsDpapiCredentialStore
    from test_service_proof_phase2l import make_proof

    credentials = WindowsDpapiCredentialStore(tmp_path / "state")
    credentials.load_device_credential = lambda: None
    calls = []
    authority = Authority()
    identity = EnrollmentIdentity(uuid4(), uuid4().hex)
    state = SimpleNamespace(device_uid=None, device_id=None, server_url=None)

    def enrolled(*args):
        state.device_uid = identity.device_uid
        state.device_id = str(identity.device_id)
        state.server_url = APPROVED_API
        credentials.load_device_credential = lambda: "SYNTHETIC_MEMORY_ONLY"
        return identity

    class Native:
        state = 1
        mode = 3

        def package_lease(self, *args):
            calls.append("lease")
            return SimpleNamespace(Close=lambda: calls.append("close"))

        def install(self, *args):
            calls.append("install")
            return 0

        def inspect(self, *args):
            return ServiceObservation(
                str(tmp_path / "Agent.exe"),
                r"NT AUTHORITY\LocalService",
                self.mode,
                16,
                self.state,
            )

        def configure(self, *args):
            calls.append("configure")

        def start(self, *args):
            calls.append("start")
            self.state = 4

        def automatic(self, *args):
            calls.append("automatic")
            self.mode = 2

    enrollment = SimpleNamespace(
        config=SimpleNamespace(
            server_url=APPROVED_API,
            allow_loopback_http=False,
            state_dir=tmp_path / "state",
        ),
        state_store=SimpleNamespace(
            state_dir=tmp_path / "state",
            load=lambda: state,
        ),
        credential_store=credentials,
        enroll=enrolled,
    )
    provider = NativeSetupOperations(
        package=tmp_path / "synthetic.msi",
        executable=tmp_path / "Agent.exe",
        layout=SimpleNamespace(state_dir=tmp_path / "state", log_dir=tmp_path / "logs"),
        enrollment=enrollment,
        proof=make_proof(
            InstallRequest(uuid4(), uuid4(), "a" * 64, APPROVED_API), identity
        )[0],
        native=Native(),
        authority=authority,
        directory_check=lambda p: calls.append("acl"),
    )
    return provider, calls, identity


def test_concrete_install_enroll_configure_manual_start_order(
    composition, request_data
):
    provider, calls, identity = composition
    provider.preflight(request_data)
    assert provider.install_msi(request_data) == 0
    assert provider.enroll(request_data, "SYNTHETIC_" + "x" * 32) == identity
    provider.configure_service(request_data)
    provider.start_service(request_data)
    assert calls == ["lease", "install", "acl", "acl", "configure", "start"]
    provider.close()
    assert calls[-1] == "close"


def test_default_provider_preflight_never_loads_state(composition, request_data):
    provider, _, _ = composition
    provider.authority = WindowsNativeOperations().authority
    provider.enrollment.state_store.load = lambda: pytest.fail("state read")
    with pytest.raises(RuntimeError, match="QUALIFICATION_REQUIRED"):
        provider.preflight(request_data)


def test_changed_request_or_repeated_preflight_refused(composition, request_data):
    provider, _, _ = composition
    provider.preflight(request_data)
    with pytest.raises(RuntimeError):
        provider.install_msi(replace(request_data, attempt_id=uuid4()))
    with pytest.raises(RuntimeError):
        provider.preflight(request_data)


def test_no_preflight_no_lease_or_enrollment(composition, request_data):
    provider, calls, _ = composition
    with pytest.raises(RuntimeError):
        provider.enroll(request_data, "SYNTHETIC_" + "x" * 32)
    assert not calls


def test_arbitrary_proof_boolean_or_callback_rejected(composition, request_data):
    provider, calls, identity = composition
    provider.preflight(request_data)
    provider.enroll(request_data, "SYNTHETIC_" + "x" * 32)
    provider.proof = SimpleNamespace(
        verify=lambda *args: True, recheck=lambda *args: True
    )
    with pytest.raises(RuntimeError, match="SIGNED_EVIDENCE"):
        provider.verify_evidence(request_data, identity)
    with pytest.raises(RuntimeError):
        provider.enable_automatic_start(request_data, identity)
    assert "automatic" not in calls


@pytest.mark.parametrize(
    "change",
    [
        {"account": "LocalSystem"},
        {"binary": "wrong.exe"},
        {"start_type": 2},
        {"service_type": 272},
        {"state": 4},
    ],
)
def test_service_identity_changes_rejected(composition, request_data, change):
    provider, _, _ = composition
    provider.preflight(request_data)
    provider.enroll(request_data, "SYNTHETIC_" + "x" * 32)
    original = provider.native.inspect(request_data)
    provider.native.inspect = lambda *args: replace(original, **change)
    with pytest.raises(RuntimeError, match="BINDING_REJECTED"):
        provider.configure_service(request_data)


def test_state_identity_drift_refuses_service_mutation(composition, request_data):
    provider, calls, _ = composition
    provider.preflight(request_data)
    provider.enroll(request_data, "SYNTHETIC_" + "x" * 32)
    provider.enrollment.state_store.load().device_uid = uuid4().hex
    with pytest.raises(RuntimeError, match="BINDING_CHANGED"):
        provider.configure_service(request_data)
    assert (
        "configure" not in calls and "start" not in calls and "automatic" not in calls
    )


def test_state_path_and_plaintext_store_rejected_before_read(
    composition, request_data, tmp_path
):
    provider, _, _ = composition
    provider.enrollment.credential_store.state_dir = tmp_path / "wrong"
    with pytest.raises(RuntimeError, match="PATH_BINDING"):
        provider.preflight(request_data)
    provider.enrollment.credential_store = SimpleNamespace(
        load_device_credential=lambda: pytest.fail("read")
    )
    with pytest.raises(RuntimeError, match="DPAPI_STORE"):
        provider.preflight(request_data)


def test_narrow_scm_adapter_preserves_binary_account_and_reads_back(request_data):
    class SCM:
        def __init__(self):
            self.mode = 3
            self.state = 1
            self.closed = []
            self.rights = []
            self.actions = None

        def OpenSCManager(self, *args):
            assert args == (None, None, 1)
            return "manager"

        def OpenService(self, manager, name, rights):
            assert name == "LingaaSys360Agent"
            self.rights.append(rights)
            return "service"

        def CloseServiceHandle(self, handle):
            self.closed.append(handle)

        def QueryServiceConfig(self, handle):
            return (
                16,
                self.mode,
                1,
                "synthetic.exe",
                None,
                None,
                None,
                r"NT AUTHORITY\LocalService",
            )

        def QueryServiceStatus(self, handle):
            return (16, self.state, 0, 0, 0, 0, 0)

        def ChangeServiceConfig2(self, handle, kind, value):
            if kind == 2:
                self.actions = value

        def QueryServiceConfig2(self, handle, kind):
            return self.actions if kind == 2 else True

        def StartService(self, handle, args):
            assert args is None
            self.state = 4

        def ChangeServiceConfig(self, *args):
            assert args == (
                "service",
                0xFFFFFFFF,
                2,
                0xFFFFFFFF,
                None,
                None,
                0,
                None,
                None,
                None,
                None,
            )
            self.mode = 2

    scm = SCM()
    adapter = WindowsNativeOperations(Authority(), scm=scm)
    adapter.configure(request_data)
    adapter.start(request_data)
    adapter.automatic(request_data)
    assert adapter.inspect(request_data).start_type == 2
    assert scm.rights == [3, 20, 3, 5] and scm.closed == ["service", "manager"] * 4


def test_default_composition_and_journal_do_not_touch_host(request_data):
    from lingaasys_agent.windows.setup_operations import (
        compose_native_operations,
        protected_install_journal,
    )

    with pytest.raises(RuntimeError, match="QUALIFICATION_REQUIRED"):
        compose_native_operations(
            request=request_data, package=None, executable=None, layout=None, proof=None
        )
    with (
        pytest.raises(RuntimeError, match="QUALIFICATION_REQUIRED"),
        protected_install_journal(request=request_data, path=None),
    ):
        pytest.fail("journal accessed")


def test_dedicated_journal_reopen_retains_attempt_and_refuses_unknown_schema(
    request_data, tmp_path
):
    from lingaasys_agent.windows.setup_operations import protected_install_journal

    path = tmp_path / "install-attempts.sqlite"
    with protected_install_journal(
        request=request_data, path=path, authority=Authority()
    ) as journal:
        journal.reserve(request_data)
    with protected_install_journal(
        request=request_data, path=path, authority=Authority()
    ) as journal:
        assert journal.state(request_data) == "reserved"
        with pytest.raises(RuntimeError):
            journal.reserve(request_data)
        journal.db.execute("PRAGMA user_version=99")
    with (
        pytest.raises(RuntimeError, match="REVIEW_REQUIRED"),
        protected_install_journal(
            request=request_data, path=path, authority=Authority()
        ),
    ):
        pytest.fail("schema was silently accepted")


@pytest.mark.parametrize(
    "owner,protect,accepted",
    [("BA", "P", True), ("SY", "P", True), ("LS", "P", False), ("BA", "", False)],
)
def test_native_synthetic_descriptor_owner_and_inheritance(owner, protect, accepted):
    import win32security
    from lingaasys_agent.windows.setup_operations import verify_provisioning_descriptor

    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        "O:"
        + owner
        + "D:"
        + protect
        + "(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1301bf;;;LS)",
        1,
    )
    if accepted:
        verify_provisioning_descriptor(descriptor)
    else:
        with pytest.raises(RuntimeError, match="OWNER_OR_DACL"):
            verify_provisioning_descriptor(descriptor)


def test_existing_credential_is_refused_by_presence_without_decryption(
    composition, request_data
):
    provider, calls, _ = composition
    store = provider.enrollment.credential_store
    store.path.parent.mkdir()
    store.path.write_bytes(b"SYNTHETIC OPAQUE FIXTURE NOT A CREDENTIAL")
    store.load_device_credential = lambda: pytest.fail("existing credential decrypted")
    with pytest.raises(RuntimeError, match="EXISTING_IDENTITY"):
        provider.preflight(request_data)
    assert not calls

"""Operational coordinator backend; never imported by the validation bridge.

The qualified native host must compose this backend with protected journal,
native authority and verified evidence sources. No production factory exists.
"""

from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock

from .setup_enrollment import validate_authorization
from .setup_installation import run_installation
from .windows.setup_operations import UnqualifiedAuthority


class InstallerBackend:
    def __init__(self, *, operations, journal_factory, authority=None):
        self.operations, self.journal_factory = operations, journal_factory
        self.authority = authority or UnqualifiedAuthority()
        self.lock = Lock()
        self.request = None
        self.phase = "blocked"
        self.result = None
        self.future = None
        self.cancellation = Event()
        self.executor = None

    def start(self, request, authorization):
        self.authority.require(request, "authenticated_install_session")
        if not validate_authorization(authorization):
            raise ValueError("SETUP_INPUT_REJECTED")
        with self.lock:
            if self.request is not None:
                raise RuntimeError("SETUP_OPERATION_ALREADY_USED")
            self.request = request
            self.phase = "reserved"
            self.executor = ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="SetupOperation"
            )
            self.future = self.executor.submit(self._run, request, authorization)
        return self.status(request)

    def _run(self, request, authorization):
        def progress(phase):
            with self.lock:
                self.phase = phase

        try:
            # The context factory owns connection/path/ACL/handle lifetime. A
            # journal reopen cannot retry a consumed or uncertain attempt.
            with self.journal_factory(request) as journal:
                result = run_installation(
                    request=request,
                    authorization=authorization,
                    journal=journal,
                    operations=self.operations,
                    cancellation=self.cancellation,
                    progress=progress,
                )
            with self.lock:
                self.result = result
                self.phase = result.state
        except Exception:  # noqa: BLE001 - fixed status only, never log callback errors
            with self.lock:
                self.phase = "recovery_required"
        finally:
            authorization = None
            try:
                self.operations.close()
            except Exception:  # noqa: BLE001 - retain fixed recovery status on lease-close failure
                with self.lock:
                    self.phase = "recovery_required"
                    self.result = None

    def _bound(self, request):
        self.authority.require(request, "authenticated_install_session")
        if request != self.request:
            raise ValueError("SETUP_ATTEMPT_BINDING_CHANGED")

    def status(self, request):
        with self.lock:
            self._bound(request)
            return {
                "attempt_id": str(request.attempt_id),
                "phase": self.phase,
                "code": self.result.code
                if self.result
                else (
                    "SETUP_OPERATION_UNCERTAIN"
                    if self.phase == "recovery_required"
                    else "SETUP_OPERATION_PENDING"
                ),
                "installation_succeeded": False,
            }

    def cancel(self, request):
        with self.lock:
            self._bound(request)
            self.cancellation.set()
        return self.status(request)

    def close(self):
        # Do not kill an in-flight MSI or roll back identities on disconnect.
        self.cancellation.set()
        if self.executor is not None:
            self.executor.shutdown(wait=True, cancel_futures=False)

"""Private signed-host worker protocol, separate from unsigned setup_broker.

This is a dispatcher for a qualified private channel, not a pipe listener or an
activation entry point. Native host/worker trust bootstrap is not provisioned.
"""

import re
import time
from uuid import UUID

from .setup_execution import decode_frame
from .windows.setup_operations import UnqualifiedAuthority


class OperationalWorker:
    def __init__(self, *, request, nonce, backend, authority=None, clock=time.time):
        if type(nonce) is not str or not re.fullmatch("[0-9a-f]{32}", nonce):
            raise ValueError("SETUP_SESSION_REJECTED")
        self.request, self.nonce, self.backend = request, nonce, backend
        self.authority, self.clock = authority or UnqualifiedAuthority(), clock
        self.sequence = 1

    def dispatch(self, raw):
        self.authority.require(self.request, "authenticated_signed_host_worker")
        data = decode_frame(raw)
        fields = {
            "protocol",
            "operation",
            "attempt_id",
            "request_id",
            "nonce",
            "sequence",
            "issued_at",
            "expires_at",
        }
        operation = data.get("operation")
        if operation == "start":
            fields.add("authorization")
        if (
            set(data) != fields
            or type(data["protocol"]) is not int
            or data["protocol"] != 3
            or operation not in ("start", "status", "cancel")
        ):
            raise ValueError("SETUP_OPERATION_REJECTED")
        now = int(self.clock())
        try:
            request_id = UUID(data["request_id"])
            if len(data["request_id"]) != 32 or not request_id.int:
                raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise ValueError("SETUP_SESSION_REJECTED") from None
        if (
            data["attempt_id"] != str(self.request.attempt_id)
            or data["nonce"] != self.nonce
            or type(data["sequence"]) is not int
            or data["sequence"] != self.sequence
            or type(data["issued_at"]) is not int
            or type(data["expires_at"]) is not int
            or not 0 < data["issued_at"] < data["expires_at"] <= data["issued_at"] + 30
            or data["issued_at"] > now + 5
            or now >= data["expires_at"]
        ):
            raise ValueError("SETUP_SESSION_REJECTED")
        self.sequence += 1
        if operation == "start":
            self.backend.start(self.request, data["authorization"])
        elif operation == "cancel":
            self.backend.cancel(self.request)
        result = self.backend.status(self.request)
        if result["phase"] not in (
            "blocked",
            "reserved",
            "msi_intent",
            "enrollment_intent",
            "service_configuration_intent",
            "service_start_intent",
            "evidence_intent",
            "automatic_start_intent",
            "recovery_required",
            "evidence_pending",
            "cancelled",
            "reboot_required",
        ):
            raise RuntimeError("SETUP_BACKEND_STATUS_REJECTED")
        return {
            "protocol": 3,
            "attempt_id": str(self.request.attempt_id),
            "request_id": data["request_id"],
            "nonce": self.nonce,
            "sequence": data["sequence"],
            "phase": result["phase"],
            "installation_succeeded": False,
        }

"""Typed, secret-free Setup preparation bridge. NOT privileged RPC activation.

Native pipe peer checks happen before decoding. This bridge cannot create a
journal, attest a machine, supply operations, consume credentials or install.
An authenticated pipe and fresh request do not confer installer authority.
"""

import json
import re
import time
from dataclasses import dataclass
from uuid import UUID

from .setup_enrollment import APPROVED_API
from .setup_installation import InstallRequest, InstallResult, run_installation


def decode_frame(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= 4096:
        raise ValueError("SETUP_FRAME_REJECTED")

    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("SETUP_PROTOCOL_REJECTED")
            result[key] = value
        return result

    def invalid(_):
        raise ValueError("SETUP_PROTOCOL_REJECTED")

    try:
        result = json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)
    except (ValueError, UnicodeError, RecursionError):
        raise ValueError("SETUP_PROTOCOL_REJECTED") from None
    if type(result) is not dict:
        raise ValueError("SETUP_PROTOCOL_REJECTED")
    return result


@dataclass(frozen=True)
class PrepareRequest:
    request_id: str
    attempt_id: UUID
    nonce: str
    api_base: str
    package_sha256: str
    issued_at: int
    expires_at: int

    @classmethod
    def parse(cls, request, now):
        fields = {
            "protocol",
            "operation",
            "request_id",
            "attempt_id",
            "nonce",
            "api_base",
            "package_sha256",
            "issued_at",
            "expires_at",
        }
        if type(request) is not dict or set(request) != fields:
            raise ValueError("SETUP_PROTOCOL_REJECTED")
        if (
            type(request["protocol"]) is not int
            or request["protocol"] != 2
            or request["operation"] != "prepare_install"
            or request["api_base"] != APPROVED_API
        ):
            raise ValueError("SETUP_OPERATION_BLOCKED")
        for name, width in (("request_id", 32), ("nonce", 32), ("package_sha256", 64)):
            if type(request[name]) is not str or not re.fullmatch(
                "[0-9a-f]{" + str(width) + "}", request[name]
            ):
                raise ValueError("SETUP_PROTOCOL_REJECTED")
        try:
            attempt = UUID(request["attempt_id"])
            if not attempt.int or str(attempt) != request["attempt_id"]:
                raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise ValueError("SETUP_PROTOCOL_REJECTED") from None
        issued, expiry = request["issued_at"], request["expires_at"]
        if (
            type(now) is not int
            or type(issued) is not int
            or type(expiry) is not int
            or not 0 < issued < expiry <= issued + 30
            or issued > now + 5
            or now >= expiry
        ):
            raise ValueError("SETUP_REQUEST_EXPIRED")
        return cls(
            request["request_id"],
            attempt,
            request["nonce"],
            request["api_base"],
            request["package_sha256"],
            issued,
            expiry,
        )


def coordinator_preparation(request: PrepareRequest, *, machine_id=None):
    # machine_id is trusted-host context, NEVER supplied by request/pipe JSON.
    # Current unqualified process cannot attest it. Even supplied context cannot
    # enable operations: this path explicitly supplies no provider or journal.
    if type(machine_id) is not UUID or not machine_id.int:
        return InstallResult("blocked", "SETUP_NATIVE_HOST_REQUIRED")
    return run_installation(
        request=InstallRequest(
            request.attempt_id, machine_id, request.package_sha256, request.api_base
        ),
        authorization=None,
        journal=None,
    )


class PreparationSession:
    """One request per authenticated pipe process; no persistent replay claim."""

    def __init__(self):
        self.used = False

    def dispatch(self, value, *, now=None):
        if self.used:
            raise ValueError("SETUP_REQUEST_REPLAYED")
        request = PrepareRequest.parse(value, int(time.time()) if now is None else now)
        self.used = True
        result = coordinator_preparation(request)
        return {
            "protocol": 2,
            "request_id": request.request_id,
            "attempt_id": str(request.attempt_id),
            "nonce": request.nonce,
            "state": result.state,
            "code": result.code,
            "installation_succeeded": False,
            "enrollment_performed": False,
        }

"""Signed lifecycle client. Status acknowledgements never enable native calls."""

import base64
import json
import time
from dataclasses import dataclass
from uuid import UUID

from .transport import UrlLibTransport


@dataclass(frozen=True)
class LifecycleBinding:
    operation_id: UUID
    claim_id: UUID
    machine_id: UUID
    kind: str
    package_sha256: str
    device_id: UUID | None = None
    device_uid: str | None = None


class LifecycleBackend:
    """Host-owned signer and verified HTTPS transport must be injected.

    No production factory/key loader or automatic retry under a new claim ID.
    Lost replies require explicit same-ID reconciliation. Secrets stay in RAM.
    """

    def __init__(self, binding, *, sign, transport):
        self.binding, self._sign, self._transport = binding, sign, transport

    def request(
        self, action, *, credential=None, receipt_id=None, outcome=None, issued_at=None
    ):
        if action not in {"start", "status", "bind", "outcome"}:
            raise ValueError("SETUP_LIFECYCLE_OPERATION_REJECTED")
        b = self.binding
        now = int(time.time()) if issued_at is None else issued_at
        message = {
            "operation_id": str(b.operation_id),
            "claim_id": str(b.claim_id),
            "machine_id": str(b.machine_id),
            "package_sha256": b.package_sha256,
            "kind": b.kind,
            "action": action,
            "issued_at": now,
            "expires_at": now + 30,
            "device_id": str(b.device_id) if b.device_id else None,
            "device_uid": b.device_uid,
            "receipt_id": str(receipt_id) if receipt_id else None,
            "outcome": outcome,
        }
        raw = json.dumps(
            message,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        ).encode("ascii")
        body = {
            "message": message,
            "signature": base64.b64encode(self._sign(raw)).decode("ascii"),
            "device_credential": credential,
        }
        try:
            reply = self._transport(action, body)
        except Exception:  # noqa: BLE001 - fixed diagnostic; never echo transport secrets
            raise RuntimeError("SETUP_LIFECYCLE_RECONCILIATION_REQUIRED") from None
        finally:
            body.clear()
        if (
            not isinstance(reply, dict)
            or set(reply) != {"data"}
            or not isinstance(reply["data"], dict)
        ):
            raise RuntimeError("SETUP_LIFECYCLE_REPLY_REJECTED")
        data = reply["data"]
        if (
            set(data)
            != {
                "operation_id",
                "machine_id",
                "package_sha256",
                "kind",
                "state",
                "version",
                "device_id",
                "device_uid",
                "expires_at",
                "installation_success",
                "execution_allowed",
            }
            or any(
                data.get(k) != message[k]
                for k in ("operation_id", "machine_id", "package_sha256", "kind")
            )
            or data["execution_allowed"] is not False
            or data["installation_success"] is not False
            or type(data["version"]) is not int
            or data["version"] < 0
            or data["state"]
            not in {
                "approved",
                "started",
                "completion_pending",
                "failed",
                "recovery_required",
                "revoked",
            }
        ):
            raise RuntimeError("SETUP_LIFECYCLE_REPLY_REJECTED")
        return dict(data)


class DurableInstallerAuthority:
    """Phase 2L connection point. No signed execution capability exists yet."""

    def __init__(self, backend):
        self.backend = backend

    def require(self, request, operation):
        # No network or native operation can be triggered through this adapter.
        raise RuntimeError("SETUP_SIGNED_NATIVE_AND_MSI_QUALIFICATION_REQUIRED")


class HttpsLifecycleTransport:
    """Reuse verified TLS/redirect refusal; host supplies protected server policy.

    No implicit staging target, environment override or live connection on init.
    This is not the missing policy-loader/signing bootstrap or native authority.
    """

    def __init__(self, transport, *, approved_api):
        if (
            type(transport) is not UrlLibTransport
            or not isinstance(approved_api, str)
            or not approved_api.startswith("https://")
            or transport.base_url != approved_api.rstrip("/")
        ):
            raise ValueError("SETUP_LIFECYCLE_SERVER_REJECTED")
        self._transport = transport
        self._approved_api = transport.base_url

    def __call__(self, action, body):
        if self._transport.base_url != self._approved_api:
            raise RuntimeError("SETUP_LIFECYCLE_SERVER_CHANGED")
        if action not in {"start", "status", "bind", "outcome"}:
            raise ValueError("SETUP_LIFECYCLE_OPERATION_REJECTED")
        response = self._transport.post_json("installer-lifecycle/" + action, body)
        if response.status_code != 200:
            raise RuntimeError("SETUP_LIFECYCLE_RECONCILIATION_REQUIRED")
        return response.data

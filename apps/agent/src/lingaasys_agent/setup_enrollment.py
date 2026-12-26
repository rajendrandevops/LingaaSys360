"""Existing enrollment integration. Not exposed by the unsigned preview broker."""

import re

from .enrollment import enroll
from .heartbeat import send_heartbeat

APPROVED_API = "https://172.16.49.59/api/v1"


def validate_authorization(value):
    return (
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9_-]{32,256}", value) is not None
    )


class EnrollmentReceiptTransport:
    def __init__(self, inner):
        self.inner = inner
        self.status = None

    def post_json(self, path, payload, *, credential=None):
        response = self.inner.post_json(path, payload, credential=credential)
        if path == "agent-enrollments/consume":
            data = response.data.get("data")
            if isinstance(data, dict):
                self.status = data.get("enrollment_status")
        return response


def enroll_and_probe(
    *, config, authorization, state_store, credential_store, transport
):
    """Explicit caller-owned state only; never invent service/account evidence.

    This callable is tested with the actual memory API. It has no RPC activation
    in the preview. Existing production enrollment still uses its original paths.
    A failure after server consumption must retain state for authorized recovery.
    """
    if config.server_url != APPROVED_API or not validate_authorization(authorization):
        raise ValueError("SETUP_INPUT_REJECTED")
    if state_store.load().enrolled:
        raise ValueError("SETUP_EXISTING_IDENTITY_REQUIRES_REVIEW")
    captured = EnrollmentReceiptTransport(transport)
    result = enroll(
        config=config,
        token=authorization,
        state_store=state_store,
        credential_store=credential_store,
        transport=captured,
    )
    heartbeat = send_heartbeat(
        config=config,
        state=state_store.load(),
        credential_store=credential_store,
        transport=transport,
    )
    return {
        "device_id": result.device_id,
        "device_uid": result.device_uid,
        "heartbeat_accepted": heartbeat.accepted,
        "enrollment_receipt_status": captured.status,
        "service_account_credential_proof": "not_available",
        "authenticated_inventory_confirmation": "required",
        "installation_succeeded": False,
    }

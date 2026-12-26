"""Offline version/digest checks only. No updater, signing authority or execution."""

import hashlib
import re


def version(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{1,3}\.\d{1,3}\.\d{1,5}", value
    ):
        raise ValueError("AGENT_UPDATE_VERSION_INVALID")
    parts = tuple(map(int, value.split(".")))
    if parts[0] > 255 or parts[1] > 255 or parts[2] > 65535:
        raise ValueError("AGENT_UPDATE_VERSION_INVALID")
    return parts


def review_bytes(*, current_version, candidate_version, expected_sha256, content):
    if version(candidate_version) <= version(current_version):
        raise ValueError("AGENT_UPDATE_ROLLBACK_REFUSED")
    if (
        not isinstance(content, bytes)
        or not 1 <= len(content) <= 134217728
        or not isinstance(expected_sha256, str)
        or not re.fullmatch("[a-f0-9]{64}", expected_sha256)
        or hashlib.sha256(content).hexdigest() != expected_sha256
    ):
        raise ValueError("AGENT_UPDATE_INTEGRITY_REFUSED")
    return {
        "version_digest_match": True,
        "signature_publisher": "NOT_VERIFIED",
        "native_rollback": "NOT_QUALIFIED",
        "execution_allowed": False,
        "production_ready": False,
    }

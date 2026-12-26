import hashlib

import pytest
from lingaasys_agent.update_preflight import review_bytes

BODY = b"SYNTHETIC - NOT UPDATE"
SHA = hashlib.sha256(BODY).hexdigest()


def test_version_and_digest_never_grant_execution():
    result = review_bytes(
        current_version="0.1.0",
        candidate_version="0.1.1",
        expected_sha256=SHA,
        content=BODY,
    )
    assert (
        result["version_digest_match"]
        and not result["execution_allowed"]
        and not result["production_ready"]
    )


@pytest.mark.parametrize(
    "candidate",
    ["0.0.9", "0.1.0", "0.1.1-preview", "999.1.0", "https://malicious", "0.1"],
)
def test_invalid_or_rollback_version_denied(candidate):
    with pytest.raises(ValueError):
        review_bytes(
            current_version="0.1.0",
            candidate_version=candidate,
            expected_sha256=SHA,
            content=BODY,
        )


def test_changed_bytes_refused():
    with pytest.raises(ValueError):
        review_bytes(
            current_version="0.1.0",
            candidate_version="0.1.1",
            expected_sha256=SHA,
            content=b"changed",
        )

"""Actual memory-only API regressions for the container staging IP origin policy."""

import uuid

import pytest
from fastapi import HTTPException
from test_webauthn import gated

from app.core.config import get_settings
from app.domains.auth import webauthn_service
from app.main import create_app

__all__ = ["gated"]
ORIGIN = "https://172.16.49.59"


@pytest.fixture
def staging(gated, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "webauthn_enabled", False)
    monkeypatch.setattr(cfg, "webauthn_rp_id", "webauthn-disabled.invalid")
    monkeypatch.setattr(cfg, "webauthn_origin", ORIGIN)
    monkeypatch.setattr(cfg, "allowed_origins", [ORIGIN])
    # CORS middleware captures startup configuration, as it does in the container.
    client = gated[0]
    overrides = client.app.dependency_overrides.copy()
    client.app = create_app()
    client.app.dependency_overrides.update(overrides)
    return gated


def test_root_does_not_enable_webauthn_at_staging_ip(staging):
    client, _, headers = staging
    result = client.get("/api/v1/auth/two-factor/methods", headers=headers)
    assert result.status_code == 200
    assert result.json()["data"] == {"totp": True, "webauthn": False}
    for path, payload in (
        ("proof/options", None),
        ("registration/options", {"proof_id": str(uuid.uuid4())}),
    ):
        result = client.post("/api/v1/auth/webauthn/" + path, headers=headers, json=payload)
        assert result.status_code == 503
        assert result.json()["error"]["code"] == "webauthn_disabled"


def test_staging_rp_sentinel_also_denies_accidental_flag_change(staging, monkeypatch):
    monkeypatch.setattr(get_settings(), "webauthn_enabled", True)
    with pytest.raises(HTTPException) as failure:
        webauthn_service.enabled()
    assert failure.value.status_code == 503
    assert failure.value.detail["code"] == "webauthn_configuration_required"


def test_staging_cookie_csrf_requires_exact_origin_and_browser_header(staging):
    client, _, headers = staging
    token = headers["Authorization"].removeprefix("Bearer ")
    cookies = {"lingaasys_session": token}
    for request_headers in (
        {"Origin": "https://172.16.49.60", "X-LingaaSys-Request": "browser"},
        {"Origin": "http://172.16.49.59", "X-LingaaSys-Request": "browser"},
        {"Origin": "https://172.16.49.59:443", "X-LingaaSys-Request": "browser"},
        {"Origin": ORIGIN},
        {},
    ):
        result = client.patch(
            "/api/v1/auth/profile",
            headers=request_headers,
            cookies=cookies,
            json={"username": "admin", "display_name": "Denied synthetic edit"},
        )
        assert result.status_code == 403
        assert result.json()["error"]["code"] == "csrf_rejected"
    result = client.patch(
        "/api/v1/auth/profile",
        headers={"Origin": ORIGIN, "X-LingaaSys-Request": "browser"},
        cookies=cookies,
        json={"username": "admin", "display_name": "Allowed synthetic edit"},
    )
    assert result.status_code == 200


def test_staging_cors_matches_only_configured_https_ip(staging):
    client, _, _ = staging
    for origin, permitted in (
        (ORIGIN, True),
        ("http://172.16.49.59", False),
        ("https://172.16.49.60", False),
    ):
        result = client.request(
            "OPTIONS",
            "/api/v1/auth/profile",
            headers={"Origin": origin, "Access-Control-Request-Method": "PATCH"},
        )
        assert (result.status_code == 200) is permitted
        assert result.headers.get("access-control-allow-origin") == (ORIGIN if permitted else None)

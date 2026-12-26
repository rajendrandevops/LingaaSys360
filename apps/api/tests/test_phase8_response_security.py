"""Synthetic memory API checks; no live data or proxy operations."""

import pytest
from test_logo_validation import image_bytes


@pytest.mark.parametrize(
    "path",
    [
        "/departments/directory",
        "/devices/directory",
        "/policies/directory",
        "/admin/users/directory",
        "/settings/security",
        "/settings/organization",
        "/governance/reports",
        "/governance/audit",
    ],
)
def test_private_responses_cannot_be_cached(authenticated, path):
    client, _, root = authenticated
    response = client.get("/api/v1" + path, headers=root)
    assert response.status_code == 200
    assert response.headers.get("cache-control") == "no-store"


@pytest.mark.parametrize(
    "path,expected",
    [
        ("/devices/directory", 401),
        ("/governance/reports?kind=invalid", 401),
        ("/not-a-real-route", 404),
    ],
)
def test_api_errors_have_security_headers(api, path, expected):
    client, _ = api
    response = client.get("/api/v1" + path)
    assert response.status_code == expected
    assert response.headers.get("cache-control") == "no-store"
    assert response.headers.get("x-content-type-options") == "nosniff"
    assert response.headers.get("x-frame-options") == "DENY"
    assert response.headers.get("referrer-policy") == "same-origin"
    assert "frame-ancestors 'none'" in response.headers.get("content-security-policy", "")


def test_public_logo_keeps_deliberate_cache_and_safety_headers(authenticated):
    client, _, root = authenticated
    assert (
        client.post(
            "/api/v1/settings/organization/logo",
            headers=root,
            files={"image": ("synthetic.png", image_bytes(), "image/png")},
        ).status_code
        == 200
    )
    response = client.get("/api/v1/public/organization/logo")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=300"
    assert response.headers["etag"]
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    "query",
    [
        "kind=../../unsafe",
        "format=html",
        "date_from=2026-12-02&date_to=2026-01-01",
        "date_to=9999-12-31",
        "page=0",
        "page_size=100000",
        "date_from=not-a-date",
    ],
)
def test_report_filters_and_export_names_reject_unsafe_inputs(authenticated, query):
    client, _, root = authenticated
    response = client.get("/api/v1/governance/reports?" + query, headers=root)
    assert response.status_code == 422
    assert "content-disposition" not in response.headers


def test_pdf_rejects_extra_fields_and_unsafe_kind(authenticated):
    client, _, root = authenticated
    for payload in [{"kind": "../unsafe"}, {"kind": "inventory", "filename": "bad\r\nname"}]:
        result = client.post("/api/v1/governance/reports/pdf", headers=root, json=payload)
        assert result.status_code == 422
        assert "content-disposition" not in result.headers

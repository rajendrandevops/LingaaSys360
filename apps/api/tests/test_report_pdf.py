"""PDF exports use isolated databases and normal password/MFA fixture sessions."""

import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from auth_helpers import finish_fixture_mfa
from fastapi import HTTPException
from pypdf import PdfReader
from sqlalchemy import func, select
from test_department_scope import fixture_department, fixture_device, fixture_employee, fixture_user

from app.domains.governance import pdf
from app.domains.governance.router import PdfReportRequest
from app.models.entities import Alert, AuditLog, AuthSession, Device, User

PATH = "/api/v1/governance/reports/pdf"


def read_pdf(response):
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF-")
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    reader = PdfReader(io.BytesIO(response.content))
    assert not reader.is_encrypted
    return reader, "\n".join(page.extract_text() for page in reader.pages)


@pytest.mark.parametrize("kind", ["inventory", "assignments", "alerts"])
def test_empty_pdf_headers_logo_filters_audit_and_read_only_get(authenticated, kind):
    client, sessions, root = authenticated
    result = client.post(PATH, headers=root, json={"kind": kind, "q": "No records"})
    reader, text = read_pdf(result)
    assert len(reader.pages) == 1 and len(reader.pages[0].images) == 1
    assert "No records match" in text and "No records" in text and "UTC" in text
    assert (
        result.headers["content-disposition"] == f'attachment; filename="lingaasys360-{kind}.pdf"'
    )
    with sessions() as db:
        audit = db.scalar(select(AuditLog).where(AuditLog.action == "report.pdf_exported"))
        assert audit.metadata_json["row_count"] == 0
        assert "No records" not in str(audit.metadata_json)
        count = db.scalar(select(func.count()).select_from(AuditLog))
    assert client.get("/api/v1/governance/reports?format=csv", headers=root).status_code == 200
    assert client.get("/api/v1/governance/reports", headers=root).json()["data"][
        "export_formats"
    ] == ["csv", "pdf"]
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(AuditLog)) == count


def test_pdf_persisted_data_filter_dates_markup_and_csv(authenticated):
    client, sessions, root = authenticated
    with sessions() as db:
        db.add_all(
            [
                Device(
                    device_uid="match-one",
                    hostname="<b>Café & work</b>",
                    first_seen_at=datetime(2026, 1, 2, 23, 59, tzinfo=UTC),
                ),
                Device(
                    device_uid="excluded",
                    hostname="Excluded",
                    first_seen_at=datetime(2026, 1, 3, tzinfo=UTC),
                ),
            ]
        )
        db.commit()
    filters = {"kind": "inventory", "q": "Café", "date_from": "2026-01-02", "date_to": "2026-01-02"}
    _, text = read_pdf(client.post(PATH, headers=root, json=filters))
    assert "Café" in text and "<b>" in text and "Excluded" not in text
    csv = client.get(
        "/api/v1/governance/reports", headers=root, params={**filters, "format": "csv"}
    )
    assert csv.status_code == 200 and "Café" in csv.text and "Excluded" not in csv.text


@pytest.mark.parametrize(
    "payload",
    [
        {"kind": "screenshots"},
        {"kind": "../../secret"},
        {"q": "a" * 121},
        {"date_from": "2026-02-02", "date_to": "2026-01-01"},
        {"date_from": "2020-01-01", "date_to": "2026-01-01"},
        {"date_to": "9999-12-31"},
        {"page": 2},
        {"department_id": str(uuid.uuid4())},
    ],
)
def test_pdf_invalid_input(authenticated, payload):
    client, _, root = authenticated
    assert client.post(PATH, headers=root, json=payload).status_code == 422


def test_pdf_auth_permission_and_freshness(authenticated):
    client, sessions, root = authenticated
    assert client.post(PATH, json={}).status_code == 401
    identity, headers = fixture_user(
        client, sessions, username="pdf-auditor", role_name="Auditor / Read Only"
    )
    with sessions() as db:
        db.get(User, uuid.UUID(identity)).two_factor_required = True
        db.commit()
    verified = finish_fixture_mfa(
        client,
        client.post(
            "/api/v1/auth/login", json={"username": "pdf-auditor", "password": "Fixture!Password42"}
        ),
    )
    headers = {"Authorization": "Bearer " + verified.json()["data"]["access_token"]}
    assert client.post(PATH, headers=headers, json={}).status_code == 403
    with sessions() as db:
        for session in db.scalars(select(AuthSession)):
            session.created_at = datetime.now(UTC) - timedelta(minutes=6)
        db.commit()
    response = client.post(PATH, headers=root, json={})
    assert response.status_code == 403 and response.json()["error"]["code"] == "fresh_mfa_required"


def test_pdf_department_scope_all_types(authenticated):
    client, sessions, root = authenticated
    north = fixture_department(client, root, "North")
    south = fixture_department(client, root, "South")
    for dept, uid in [(north, "NORTH-PC"), (south, "SOUTH-PC")]:
        emp = fixture_employee(client, root, dept["id"], uid)
        fixture_device(client, root, uid, emp["id"])
        with sessions() as db:
            db.add(
                Alert(
                    rule_name=uid,
                    event_summary=uid,
                    department_id=uuid.UUID(dept["id"]),
                    severity="info",
                    occurred_at=datetime.now(UTC),
                )
            )
            db.commit()
    identity, _ = fixture_user(
        client, sessions, username="pdf-manager", role_name="Monitoring Manager"
    )
    assert (
        client.put(
            f"/api/v1/admin/users/{identity}/departments",
            headers=root,
            json={"department_ids": [north["id"]]},
        ).status_code
        == 200
    )
    with sessions() as db:
        db.get(User, uuid.UUID(identity)).two_factor_required = True
        db.commit()
    verified = finish_fixture_mfa(
        client,
        client.post(
            "/api/v1/auth/login", json={"username": "pdf-manager", "password": "Fixture!Password42"}
        ),
    )
    headers = {"Authorization": "Bearer " + verified.json()["data"]["access_token"]}
    for kind in ("inventory", "assignments", "alerts"):
        _, text = read_pdf(client.post(PATH, headers=headers, json={"kind": kind}))
        compact = "".join(text.split())
        assert north["id"] in compact and south["id"] not in compact
        assert "SOUTH-PC" not in text
    with sessions() as db:
        audits = db.scalars(select(AuditLog).where(AuditLog.action == "report.pdf_exported")).all()
        assert len(audits) == 3
        assert all(a.metadata_json["_department_scope_id"] == north["id"] for a in audits)


def test_pdf_large_paginated_and_limit_no_success_audit(authenticated):
    client, sessions, root = authenticated
    with sessions() as db:
        db.add_all(Device(device_uid=f"row-{i}", hostname=f"ROW-{i:04d}") for i in range(150))
        db.commit()
    reader, text = read_pdf(client.post(PATH, headers=root, json={}))
    assert len(reader.pages) > 2 and "ROW-0000" in text and "ROW-0149" in text
    assert all("Hostname" in page.extract_text() for page in reader.pages)
    with sessions() as db:
        db.add_all(Device(device_uid=f"overflow-{i}", hostname="Overflow") for i in range(851))
        db.commit()
    assert client.post(PATH, headers=root, json={}).status_code == 422
    with sessions() as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "report.pdf_exported")
            )
            == 1
        )


def test_renderer_unicode_and_limits(monkeypatch):
    def render(value):
        return pdf.render_pdf(
            kind="inventory",
            rows=[{"name": value}],
            columns=["name"],
            filters=PdfReportRequest(),
            basis="fixture",
            generated_at=datetime.now(UTC),
        )

    text = (
        PdfReader(io.BytesIO(render("Café தமிழ் <img src='https://invalid'>")))
        .pages[0]
        .extract_text()
    )
    assert "Café" in text and "[U+0BA4]" in text and "<img" in text
    for attribute, value, content in [
        ("MAX_CELL_CHARACTERS", 10, "a" * 11),
        ("MAX_CHARACTERS", 1, "a"),
        ("MAX_PAGES", 0, "a"),
        ("MAX_SECONDS", -1, "a"),
        ("MAX_BYTES", 1, "a"),
    ]:
        with monkeypatch.context() as m:
            m.setattr(pdf, attribute, value)
            with pytest.raises(HTTPException) as error:
                render(content)
            assert error.value.status_code == 422


def test_pdf_busy_returns_retry_after_and_releases_slots(authenticated):
    client, _, root = authenticated
    with pdf.export_slot(), pdf.export_slot():
        response = client.post(PATH, headers=root, json={})
        assert response.status_code == 503
        assert response.headers["retry-after"] == "5"
    assert client.post(PATH, headers=root, json={}).status_code == 200


def test_pdf_cookie_csrf_protection(authenticated):
    from test_browser_sessions import BROWSER, browser_login

    client, _, _ = authenticated
    login = browser_login(client)
    assert client.post(PATH, cookies=login.cookies, json={}).status_code == 403
    assert (
        client.post(
            PATH,
            cookies=login.cookies,
            headers={**BROWSER, "Origin": "https://evil.invalid"},
            json={},
        ).status_code
        == 403
    )
    assert client.post(PATH, cookies=login.cookies, headers=BROWSER, json={}).status_code == 200

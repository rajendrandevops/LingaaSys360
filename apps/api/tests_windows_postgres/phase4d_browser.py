"""Real React -> FastAPI -> disposable PostgreSQL Chrome checks; no live API access."""

import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

from phase4d_integration import GET_WRITES, ROOT, fixture_location
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import select, text

from app.core.config import get_settings
from app.domains.monitoring.models import (
    AttendanceEntry,
    AttendanceRevision,
    LiveViewSession,
    PrivateScreenshot,
)
from app.models.entities import AuthSession

BASE = "http://127.0.0.1:5173"


def run_browser(http_fixture, engine, seed):
    client, sessions, root = http_fixture
    data, _ = fixture_location()
    settings = get_settings()
    assert not settings.windows_local_absolute_sessions
    output = data.parent / "browser"
    output.mkdir()
    schema = client.get("/openapi.json").json()
    canonical = json.loads(
        (ROOT / "docs/contracts/phase4/openapi.json").read_text(encoding="utf-8")
    )
    for path, operations in canonical["paths"].items():
        assert schema["paths"][path] == operations, f"Contract drift: {path}"
    for name, value in canonical["components"]["schemas"].items():
        assert schema["components"]["schemas"][name] == value, f"Schema drift: {name}"
    requests, results, errors, findings = [], [], [], []
    exercised_contracts = {}
    sequence = 0

    def contract_request(path, method, query, body):
        for template, operations in schema["paths"].items():
            if re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", template), path):
                operation = operations.get(method.lower())
                assert operation is not None, "Frontend method is not in OpenAPI"
                allowed = {p["name"] for p in operation.get("parameters", []) if p["in"] == "query"}
                assert set(query).issubset(allowed), "Frontend sent an undocumented query field"
                if body:
                    definition = operation["requestBody"]["content"]["application/json"]["schema"]
                    if "$ref" in definition:
                        definition = schema["components"]["schemas"][
                            definition["$ref"].split("/")[-1]
                        ]
                    assert set(body).issubset(definition["properties"]), (
                        "Frontend sent an undocumented body field"
                    )
                    assert set(definition.get("required", [])).issubset(body), (
                        "Frontend omitted a required body field"
                    )
                return template
        raise AssertionError("Frontend requested an undocumented API endpoint")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            viewport={"width": 1366, "height": 900}, service_workers="block", accept_downloads=True
        )

        def route_fixture(route):
            request = route.request
            parsed = urlparse(request.url)
            if "/api/v1/" not in parsed.path:
                if request.url.startswith(BASE + "/"):
                    route.continue_()
                    return
                raise AssertionError("Non-fixture network request refused")
            assert parsed.path.startswith("/api/v1/")
            body = request.post_data_json if request.post_data else None
            query = parse_qs(parsed.query)
            template = contract_request(parsed.path, request.method, query, body)
            # No request may reach the Windows live API. URL is built only from
            # the guarded fixture HTTP client, never a frontend-supplied host.
            target = str(client.base_url).rstrip("/")
            assert urlparse(target).hostname == "127.0.0.1"
            assert urlparse(target).port not in {5432, 8000, 5173}
            response = route.fetch(
                url=target + parsed.path + ("?" + parsed.query if parsed.query else ""),
                max_redirects=0,
            )
            key = request.method + " " + template
            entry = exercised_contracts.setdefault(
                key, {"statuses": set(), "query_fields": set(), "body_fields": set()}
            )
            entry["statuses"].add(response.status)
            entry["query_fields"].update(query)
            if body:
                entry["body_fields"].update(body)
            requests.append(
                (
                    request.method,
                    parsed.path,
                    query,
                    body if "/auth/" not in parsed.path else None,
                    response.status,
                )
            )
            route.fulfill(response=response)

        context.route("**/*", route_fixture)
        page = context.new_page()
        page.set_default_timeout(12000)
        page.on("pageerror", lambda _: errors.append("Browser runtime exception"))

        def check(name):
            assert not errors and not GET_WRITES
            results.append(name)

        def visit(route, title):
            nonlocal sequence
            sequence += 1
            page.goto(f"{BASE}/?phase4d={sequence}#/{route}")
            expect(page.get_by_role("heading", name=title, exact=True)).to_be_visible()

        # Normal browser password + recovery-code MFA; only synthetic credentials.
        page.goto(BASE + "/#/login")
        page.get_by_label("Username or email", exact=True).fill("fixture-root")
        page.get_by_label("Password", exact=True).fill("Isolated!CorrectHorse42")
        page.get_by_role("button", name="Sign in securely", exact=True).click()
        page.get_by_role("button", name="Use a recovery code", exact=True).click()
        page.get_by_label("Recovery code", exact=True).fill(client.fixture_recovery_codes.pop())
        page.get_by_role("button", name="Verify and continue", exact=True).click()
        expect(page.get_by_role("heading", name="Dashboard", exact=True)).to_be_visible()
        check("normal browser password/MFA creates a cookie session")

        visit("attendance?department=" + seed["department"], "Attendance")
        expect(
            page.get_by_role("heading", name="No recorded attendance in this range")
        ).to_be_visible()
        page.get_by_role("button", name="Add manual attendance").click()
        editor = page.get_by_role("dialog", name="Add manual attendance")
        editor.get_by_label("Search employee", exact=True).fill("PHASE4D-NORTH")
        editor.get_by_label("Select employee", exact=True).select_option(seed["employee"])
        editor.get_by_label("IANA time zone", exact=True).fill("UTC")
        editor.get_by_label("Status", exact=True).select_option("absent")
        editor.get_by_label("Reason", exact=True).fill("Authorized isolated manual attendance")
        editor.get_by_role("checkbox").check()
        editor.get_by_role("button", name="Save manual attendance").click()
        expect(editor).not_to_be_visible()
        expect(page.locator("tbody")).to_contain_text("revision 1")
        page.get_by_role("button", name="Correct", exact=True).click()
        editor = page.get_by_role("dialog", name="Correct manual attendance")
        editor.get_by_label("Status", exact=True).select_option("leave")
        editor.get_by_label("Reason", exact=True).fill("Approved private correction")
        editor.get_by_role("checkbox").check()
        editor.get_by_role("button", name="Save manual attendance").click()
        expect(editor).not_to_be_visible()
        expect(page.locator("tbody")).to_contain_text("revision 2")
        assert (
            len([r for r in requests if r[0] == "PATCH" and r[1].startswith("/api/v1/attendance/")])
            == 1
        )
        page.get_by_role("button", name="History", exact=True).click()
        history = page.get_by_role("dialog", name="Attendance correction history")
        expect(history).to_contain_text("Approved private correction")
        page.keyboard.press("Escape")
        with sessions() as db:
            attendance = db.scalar(
                select(AttendanceEntry).where(
                    AttendanceEntry.employee_id == uuid.UUID(seed["employee"])
                )
            )
            assert attendance.source == "manual" and attendance.revision == 2
            assert (
                len(
                    list(
                        db.scalars(
                            select(AttendanceRevision).where(
                                AttendanceRevision.entry_id == attendance.id
                            )
                        )
                    )
                )
                == 2
            )
        check("attendance browser create/correct/history persists with one PATCH")

        page.get_by_role("button", name="Correct", exact=True).click()
        editor = page.get_by_role("dialog", name="Correct manual attendance")
        concurrent = client.patch(
            f"/api/v1/attendance/records/{attendance.id}",
            headers=root,
            json={
                "employee_id": seed["employee"],
                "work_date": attendance.work_date.isoformat(),
                "time_zone": "UTC",
                "status": "absent",
                "clock_in_at": None,
                "clock_out_at": None,
                "correction_reason": "Concurrent authorized fixture correction",
                "expected_revision": 2,
            },
        )
        assert concurrent.status_code == 200
        editor.get_by_label("Reason", exact=True).fill("Stale browser correction fixture")
        editor.get_by_role("checkbox").check()
        editor.get_by_role("button", name="Save manual attendance").click()
        expect(editor.get_by_role("alert")).to_contain_text("Refresh")
        page.keyboard.press("Escape")
        check("real optimistic correction conflict is displayed without overwriting history")

        visit("activity?employee=" + seed["employee"], "Activity")
        expect(page.get_by_role("list", name="Activity timeline")).to_contain_text("ACTIVE")
        pager = page.get_by_role("navigation", name="activity pages")
        expect(pager).to_contain_text("25 records")
        pager.get_by_role("button", name="Next", exact=True).click()
        expect(pager).to_contain_text("Page 2 of 2")
        page.get_by_label("Event state", exact=True).select_option("IDLE")
        page.get_by_role("button", name="Apply filters", exact=True).click()
        expect(
            page.get_by_role("heading", name="No recorded observations in this range")
        ).to_be_visible()
        check("activity filters and pagination use real scoped PostgreSQL totals")
        page.get_by_label("From (UTC)", exact=True).fill("9999-12-31")
        page.get_by_label("To (UTC)", exact=True).fill("9999-12-31")
        page.get_by_role("button", name="Apply filters", exact=True).click()
        expect(page.get_by_role("alert")).to_contain_text("ordered")
        check("server-side date-boundary 422 is rendered without a fabricated empty result")

        visit("apps-urls?employee=" + seed["employee"], "Apps & URLs")
        expect(page.locator("tbody")).to_contain_text("fixture.phase4d.invalid")
        expect(page.get_by_text("0h 10m 0s", exact=True).first).to_be_visible()
        page.get_by_role("button", name="Observation records", exact=True).click()
        page.get_by_label("Record type", exact=True).select_option("domain")
        page.get_by_label("Search identity", exact=True).fill("phase4d.invalid")
        with page.expect_response(
            lambda response: (
                "/monitoring/usage/directory?" in response.url and "kind=domain" in response.url
            )
        ):
            page.get_by_role("button", name="Apply filters", exact=True).click()
        expect(page.locator("tbody")).to_contain_text("fixture.phase4d.invalid")
        page.get_by_role("button", name="Export CSV", exact=True).click()
        with page.expect_download() as download:
            page.get_by_role("button", name="Confirm CSV export", exact=True).click()
        assert download.value.suggested_filename.endswith(".csv")
        check("normalized application/domain union aggregates, search and real audited CSV")

        visit("productivity?employee=" + seed["employee"], "Productivity")
        expect(page.get_by_text("No verified work denominator", exact=True)).to_be_visible()
        expect(page.get_by_role("meter")).to_have_count(3)
        visit("usb-events?employee=" + seed["employee"], "USB Events")
        expect(page.locator("tbody")).to_contain_text("[redacted]")
        assert "PRIVATE-SYNTHETIC-IDENTIFIER" not in page.locator("body").inner_text()
        check("coverage/score limitations and USB masking use real responses")

        visit("screenshots?employee=" + seed["employee"], "Screenshots")
        page.get_by_role("button", name="View stored image", exact=True).click()
        viewer = page.get_by_role("dialog", name="Stored screenshot", exact=True)
        expect(viewer.get_by_role("img")).to_be_visible()
        page.keyboard.press("Escape")
        with sessions() as db:
            image = db.get(PrivateScreenshot, uuid.UUID(seed["image"]))
            original = image.content_ciphertext
            image.content_ciphertext = b"invalid-private-fixture-ciphertext"
            db.commit()
        page.get_by_role("button", name="View stored image", exact=True).click()
        expect(page.get_by_role("dialog").get_by_role("alert")).to_contain_text(
            "temporarily unavailable"
        )
        page.keyboard.press("Escape")
        with sessions() as db:
            db.get(PrivateScreenshot, uuid.UUID(seed["image"])).content_ciphertext = original
            db.commit()
        page.get_by_role("button", name="Delete stored image", exact=True).click()
        page.get_by_role("button", name="Confirm deletion", exact=True).click()
        expect(
            page.get_by_role("heading", name="No recorded observations in this range")
        ).to_be_visible()
        with sessions() as db:
            image = db.get(PrivateScreenshot, uuid.UUID(seed["image"]))
            assert image.deleted_at and image.content_ciphertext is None
        check("encrypted media view, real 503 handling and audited tombstone deletion")

        visit("live-view?device=" + seed["device"], "Live View")
        page.get_by_label("Session purpose", exact=True).fill(
            "Private authorized integration session"
        )
        page.get_by_role("checkbox").check()
        page.get_by_role("button", name="Request session", exact=True).click()
        expect(page.get_by_text("pending_consent", exact=True)).to_be_visible()
        page.get_by_role("button", name="Approve request", exact=True).click()
        page.get_by_role("button", name="Confirm approval", exact=True).click()
        expect(
            page.get_by_text("Approved — endpoint consent still unavailable", exact=True)
        ).to_be_visible()
        assert page.locator("video,canvas,iframe").count() == 0
        page.get_by_role("button", name="Withdraw consent", exact=True).click()
        page.get_by_role("button", name="Confirm withdrawal", exact=True).click()
        expect(page.get_by_text("denied", exact=True)).to_be_visible()
        page.get_by_label("Session purpose", exact=True).fill("Private session expiry fixture")
        page.get_by_role("button", name="Request session", exact=True).click()
        expect(page.get_by_text("pending_consent", exact=True)).to_be_visible()
        with sessions() as db:
            row = db.scalar(
                select(LiveViewSession).where(
                    LiveViewSession.device_id == uuid.UUID(seed["device"]),
                    LiveViewSession.state == "pending_consent",
                )
            )
            row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
            db.commit()
        page.get_by_role("button", name="Refresh session status", exact=True).click()
        expect(page.get_by_text("expired", exact=True)).to_be_visible()
        page.get_by_label("Session purpose", exact=True).fill("Private session termination fixture")
        page.get_by_role("button", name="Request session", exact=True).click()
        page.get_by_role("button", name="End session", exact=True).click()
        page.get_by_role("button", name="Confirm termination", exact=True).click()
        expect(page.get_by_text("ended", exact=True)).to_be_visible()
        check("Live View consent remains unavailable; approval, expiry and stop persist")
        with sessions() as db:
            before_ids = set(db.scalars(select(LiveViewSession.id)))
        with page.expect_response(
            lambda response: (
                response.request.method == "POST"
                and response.url.split("?")[0].endswith("/live-view/sessions")
            )
        ) as repeat:
            page.get_by_role("button", name="Request session", exact=True).click()
        assert repeat.value.json()["data"]["state"] == "pending_consent"
        with sessions() as db:
            after_ids = set(db.scalars(select(LiveViewSession.id)))
            assert before_ids < after_ids and len(after_ids - before_ids) == 1
        page.get_by_role("button", name="End session", exact=True).click()
        page.get_by_role("button", name="Confirm termination", exact=True).click()
        expect(page.get_by_text("ended", exact=True)).to_be_visible()
        check(
            "A new explicit request after termination creates a new pending session; no streaming"
        )

        visit(f"employees/{seed['employee']}/activity", "Isolated Monitoring Fixture")
        expect(page.locator(".emp360__timeline-bar")).to_be_visible()
        settings.monitoring_foundation_enabled = False
        visit("attendance", "Attendance")
        expect(page.get_by_role("heading", name="Monitoring foundation disabled")).to_be_visible()
        settings.monitoring_foundation_enabled = True
        with engine.begin() as conn:
            conn.execute(text("UPDATE alembic_version SET version_num='9a4e2c7d1b60'"))
        try:
            visit("activity", "Activity")
            expect(page.get_by_role("alert")).to_contain_text("approved database migration")
        finally:
            with engine.begin() as conn:
                conn.execute(text("UPDATE alembic_version SET version_num='c7f31a9b2e60'"))
        visit("live-view", "Live View")
        page.get_by_label("Session UUID", exact=True).fill(str(uuid.uuid4()))
        page.get_by_role("button", name="Load session", exact=True).click()
        expect(page.get_by_role("alert")).to_contain_text("unavailable")
        check("Employee 360 grant, disabled feature, revision-mismatch 409 and real 404")
        with sessions() as db:
            auth = db.scalar(select(AuthSession).order_by(AuthSession.created_at.desc()))
            original_login = auth.created_at
            auth.created_at = datetime.now(UTC) - timedelta(minutes=6)
            db.commit()
        page.get_by_label("Device UUID", exact=True).fill(seed["device"])
        page.get_by_label("Session purpose", exact=True).fill("Stale verification must be denied")
        page.get_by_role("checkbox").check()
        page.get_by_role("button", name="Request session", exact=True).click()
        expect(page.get_by_role("alert")).to_contain_text("sign in with MFA")
        assert "#/login" not in page.url
        with sessions() as db:
            db.get(AuthSession, auth.id).created_at = original_login
            db.commit()
        check("real fresh-MFA 403 preserves the session and offers reauthentication guidance")
        with sessions() as db:
            auth = db.scalar(select(AuthSession).order_by(AuthSession.created_at.desc()))
            auth.revoked_at = datetime.now(UTC)
            db.commit()
        page.get_by_role("button", name="Check availability", exact=True).click()
        expect(page.get_by_role("heading", name="Welcome back", exact=True)).to_be_visible()
        check("database session revocation returns 401 and existing UI reauthentication")
        assert not GET_WRITES and not errors
        browser.close()
    (output / "results.json").write_text(
        json.dumps(
            {
                "passed": results,
                "requests": len(requests),
                "statuses": sorted({item[4] for item in requests}),
                "get_write_statements": GET_WRITES,
                "browser_runtime_errors": errors,
                "backend": "real FastAPI and disposable PostgreSQL",
                "api_mocking": False,
                "live_api_requests": 0,
                "frontend_findings": findings,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (output / "request-contracts.json").write_text(
        json.dumps(
            {
                key: {field: sorted(values) for field, values in entry.items()}
                for key, entry in sorted(exercised_contracts.items())
            },
            indent=2,
        ),
        encoding="utf-8",
    )

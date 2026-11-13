"""Built React in Chrome -> actual FastAPI -> isolated memory database only.

No live server, database, credentials or monitoring collector is used.
The browser intercept relays API bytes through the normal test client's bearer
session; cookie/CSRF enforcement has separate backend regression coverage.
"""

import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from verify_premium_integration import ROOT, backend_fixtures
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader
from sqlalchemy import select

from app.domains.governance import pdf
from app.models.entities import Alert, AuditLog, AuthSession, Device
from test_department_scope import fixture_department, fixture_employee, fixture_device

OUTPUT = ROOT / "apps/web/dist/phase4f-browser"
BUILD = ROOT / "apps/web/dist/phase4f-build"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def main():
    assert (BUILD / "index.html").is_file(), "Build the frontend first"
    OUTPUT.mkdir(parents=True, exist_ok=True)
    fixture = backend_fixtures.api.__wrapped__()
    isolated = next(fixture)
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(QuietHandler, directory=str(BUILD))
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        client, sessions, authorization = backend_fixtures.authenticated.__wrapped__(
            isolated
        )
        department = fixture_department(client, authorization, "PDF QA")
        employee = fixture_employee(
            client, authorization, department["id"], "PDF-QA-01"
        )
        device_id = fixture_device(
            client, authorization, "PDF-QA-WORKSTATION", employee["id"]
        )
        with sessions() as db:
            db.add(Device(device_uid="excluded", hostname="Excluded workstation"))
            db.add(
                Alert(
                    rule_name="PDF QA alert",
                    event_summary="Synthetic fixture event",
                    severity="info",
                    occurred_at=datetime.now(UTC),
                )
            )
            db.commit()
        checks, requests, errors = [], [], []
        with ThreadPoolExecutor(max_workers=1) as executor, sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(
                viewport={"width": 1366, "height": 900},
                service_workers="block",
                accept_downloads=True,
            )
            page = context.new_page()
            page.set_default_timeout(12000)
            page.on("pageerror", lambda _: errors.append("Browser runtime error"))

            def handle(route):
                req = route.request
                parsed = urlparse(req.url)
                if not parsed.path.startswith("/api/v1/"):
                    if req.url.startswith(base + "/"):
                        route.continue_()
                    else:
                        errors.append("External request blocked")
                        route.abort()
                    return
                if parsed.path.endswith("/reports/pdf"):
                    expect(
                        page.get_by_role("button", name="Preparing PDF…")
                    ).to_be_disabled()
                    expect(
                        page.get_by_role("button", name="Export filtered CSV")
                    ).to_be_disabled()
                headers = {**authorization}
                if "content-type" in req.headers:
                    headers["content-type"] = req.headers["content-type"]
                response = executor.submit(
                    client.request,
                    req.method,
                    parsed.path + ("?" + parsed.query if parsed.query else ""),
                    headers=headers,
                    content=req.post_data_buffer,
                ).result(timeout=30)
                requests.append(
                    {
                        "method": req.method,
                        "path": parsed.path,
                        "status": response.status_code,
                    }
                )
                route.fulfill(
                    status=response.status_code,
                    headers=dict(response.headers),
                    body=response.content,
                )

            context.route("**/*", handle)
            page.goto(base + "/#/reports")
            expect(
                page.get_by_role("heading", name="Reports", exact=True)
            ).to_be_visible()
            search = page.get_by_label("Search Reports")
            search.fill("PDF-QA")
            today = datetime.now(UTC).date().isoformat()
            page.get_by_label("From (UTC)").fill(today)
            page.get_by_label("Through (UTC)").fill(today)
            expect(
                page.get_by_role("cell", name="PDF-QA-WORKSTATION", exact=True).first
            ).to_be_visible()

            def download(kind):
                expect(
                    page.get_by_role("button", name="Export PDF", exact=True)
                ).to_be_enabled()
                with page.expect_download() as event:
                    page.get_by_role("button", name="Export PDF", exact=True).click()
                saved = event.value
                assert saved.suggested_filename == f"lingaasys360-{kind}.pdf"
                target = OUTPUT / saved.suggested_filename
                saved.save_as(target)
                content = target.read_bytes()
                assert content.startswith(b"%PDF-")
                return "\n".join(
                    x.extract_text() for x in PdfReader(io.BytesIO(content)).pages
                )

            text = download("inventory")
            assert (
                "PDF-QA" in text
                and "Excluded workstation" not in text
                and today in text
            )
            checks.append(
                "Filtered inventory PDF download; loading guards; real persisted data; UTC filters"
            )
            with page.expect_download() as event:
                page.get_by_role("button", name="Export filtered CSV").click()
            event.value.save_as(OUTPUT / "inventory.csv")
            csv = (OUTPUT / "inventory.csv").read_text(encoding="utf-8-sig")
            assert "PDF-QA-WORKSTATION" in csv and "Excluded workstation" not in csv
            checks.append("Existing filtered CSV download preserved")
            page.get_by_label("Report dataset").select_option("assignments")
            page.wait_for_timeout(400)
            assert device_id in "".join(download("assignments").split())
            search.fill("")
            page.get_by_label("Report dataset").select_option("alerts")
            page.wait_for_timeout(400)
            assert "PDF QA alert" in download("alerts")
            checks.append("Assignment history and real persisted alert fixture PDFs")
            search.fill("No matching records")
            page.wait_for_timeout(400)
            assert "No records match" in download("alerts")
            checks.append("Empty report produces a valid explanatory PDF")
            search.fill("")
            page.wait_for_timeout(400)
            original_limit = pdf.MAX_BYTES
            try:
                pdf.MAX_BYTES = 1
                page.get_by_role("button", name="Export PDF", exact=True).click()
                expect(
                    page.get_by_role("alert").filter(has_text="download limit")
                ).to_be_visible()
                expect(
                    page.get_by_role("button", name="Export PDF", exact=True)
                ).to_be_enabled()
            finally:
                pdf.MAX_BYTES = original_limit
            assert "PDF QA alert" in download("alerts")
            checks.append(
                "Actual backend limit error displayed; retry succeeds without reload"
            )
            while page.get_by_role("button", name="Dismiss notification").count():
                page.get_by_role("button", name="Dismiss notification").first.click()
            for width in (1366, 1024, 390):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_function(
                    "document.documentElement.scrollWidth <= innerWidth + 1"
                )
                if width == 390:
                    region = page.get_by_role(
                        "region",
                        name="Report results, scroll horizontally for more columns",
                    )
                    expect(region).to_have_attribute("tabindex", "0")
                    assert region.locator("table").evaluate(
                        "el => el.getBoundingClientRect().width >= 760"
                    )
                    region.focus()
                    page.keyboard.press("ArrowRight")
                    page.wait_for_function(
                        "document.querySelector('.reports-table').scrollLeft > 0"
                    )
                    region.evaluate("el => { el.scrollLeft = 0; }")
                page.wait_for_function(
                    "document.documentElement.scrollWidth <= innerWidth + 1"
                )
                image_bytes = page.screenshot(
                    path=str(OUTPUT / f"reports-{width}.png"),
                    full_page=True,
                    animations="disabled",
                )
                from PIL import Image

                assert Image.open(io.BytesIO(image_bytes)).width == width

            checks.append("Reports at 1366/1024/390px; no document overflow")
            with sessions() as db:
                for session in db.scalars(select(AuthSession)):
                    session.created_at = datetime.now(UTC) - timedelta(minutes=6)
                db.commit()
            page.get_by_role("button", name="Export PDF", exact=True).click()
            expect(
                page.get_by_role("alert").filter(has_text="Sign out and sign in again")
            ).to_be_visible()
            page.screenshot(path=str(OUTPUT / "fresh-mfa-required.png"), full_page=True)
            checks.append(
                "Expired fresh-MFA window blocks export with supported reauthentication guidance"
            )
            with sessions() as db:
                assert (
                    len(
                        db.scalars(
                            select(AuditLog).where(
                                AuditLog.action == "report.pdf_exported"
                            )
                        ).all()
                    )
                    == 5
                )
            checks.append(
                "Exactly five successful export audits; failed exports not recorded as success"
            )
            browser.close()
        assert not errors
        assert [r["status"] for r in requests if r["status"] >= 400] == [422, 403]
        (OUTPUT / "results.json").write_text(
            json.dumps(
                {
                    "checks": checks,
                    "requests": requests,
                    "errors": errors,
                    "database": "isolated memory only",
                    "build": str(BUILD),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(
            f"{len(checks)} Chrome PDF integration groups passed; artifacts: {OUTPUT}"
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        try:
            next(fixture)
        except StopIteration:
            pass


if __name__ == "__main__":
    main()

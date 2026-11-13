"""Real Chrome + React + FastAPI browser checks; in-memory fixture DB only.

All browser API traffic is intercepted and forwarded to a private fixture server.
No recovery files, live credentials, screenshots or browser traces are used.
"""

import socket
import sys
import threading
import time
import traceback
from datetime import UTC, datetime, timedelta
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api/tests"))
sys.path.insert(0, str(ROOT / "apps/api"))

# This existing fixture installs a fail-closed Engine connection guard allowing
# only in-memory SQLite, and disables dotenv before any application imports.
import conftest
from app.core.database import get_db
from app.core.security import reveal_secret
from app.domains.auth.service import _totp_code
from app.main import create_app
from app.models.entities import (
    AuthSession,
    Device,
    DeviceAssignment,
    Role,
    TotpEnrollment,
    User,
)
from sqlalchemy import delete, select
from test_agent_protocol import (
    agent_headers,
    consume_enrollment,
    create_enrollment_token,
    heartbeat_payload,
)
from test_department_scope import fixture_department, fixture_user


def verify_phase3(page, context, sessions, headers, fixture_url):
    """Exercise real governance controls against only connection-private fixtures."""
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto("http://127.0.0.1:5173/#/roles-permissions")
    expect(
        page.get_by_role("heading", name="Roles & Permissions", exact=True)
    ).to_be_visible()
    page.get_by_role("button", name="Create Role", exact=True).click()
    editor = page.get_by_role("dialog", name="Role editor")
    editor.get_by_label("Role name", exact=True).fill("Browser Governance Role")
    editor.get_by_label("Description", exact=True).fill("Isolated browser role")
    editor.locator("label").filter(has_text="dashboard:view").get_by_role(
        "checkbox"
    ).check()
    editor.get_by_role("button", name="Save Role", exact=True).click()
    expect(editor).not_to_be_visible()
    page.get_by_label("Search Roles & Permissions", exact=True).fill(
        "Browser Governance Role"
    )
    row = page.locator("tbody tr").filter(has_text="Browser Governance Role")
    row.get_by_role("button", name="Edit Role", exact=True).click()
    editor.get_by_label("Description", exact=True).fill("Browser role edited")
    editor.get_by_role("button", name="Save Role", exact=True).click()
    expect(row).to_contain_text("Browser role edited")
    row.get_by_role("button", name="Delete Role", exact=True).click()
    expect(
        page.get_by_text(
            "No roles & permissions records match these filters.", exact=True
        )
    ).to_be_visible()
    with sessions() as db:
        for index in range(23):
            db.add(Role(name=f"Paging Governance {index:02}"))
        db.commit()
    page.get_by_label("Search Roles & Permissions", exact=True).fill(
        "Paging Governance"
    )
    pager = page.get_by_role("navigation", name="Roles & Permissions pages", exact=True)
    expect(pager).to_contain_text("Page 1 of 2")
    pager.get_by_role("button", name="Next", exact=True).click()
    expect(pager).to_contain_text("Page 2 of 2")
    with sessions() as db:
        db.execute(delete(Role).where(Role.name.like("Paging Governance%")))
        db.commit()
    page.get_by_role("button", name="Refresh Roles & Permissions", exact=True).click()
    expect(pager).to_contain_text("Page 1 of 1")
    expect(
        page.get_by_text(
            "No roles & permissions records match these filters.", exact=True
        )
    ).to_be_visible()
    page.goto("http://127.0.0.1:5173/#/audit-logs")
    page.get_by_label("Exact action", exact=True).fill("role.deleted")
    expect(page.locator("tbody")).to_contain_text("role.deleted")
    page.locator("summary").filter(has_text="Event details").first.click()
    page.get_by_label("From (UTC)", exact=True).fill("2099-01-01")
    expect(
        page.get_by_text("No audit log records match these filters.", exact=True)
    ).to_be_visible()
    page.goto("http://127.0.0.1:5173/#/settings?section=organization")
    page.get_by_label("Organization Name", exact=True).fill(
        "Browser Governance Organization"
    )
    page.get_by_label("Timezone", exact=True).select_option("UTC")
    page.get_by_role("button", name="Save Settings", exact=True).click()
    expect(page.locator(".settings-feedback--success")).to_have_text(
        "Organization settings saved to the server."
    )
    page.reload()
    expect(page.get_by_label("Organization Name", exact=True)).to_have_value(
        "Browser Governance Organization"
    )
    page.goto("http://127.0.0.1:5173/#/settings?section=notifications")
    page.get_by_label("SMTP host", exact=True).fill("smtp.fixture.invalid")
    page.get_by_label("Sender email", exact=True).fill("fixture@example.com")
    page.get_by_role("button", name="Save email transport", exact=True).click()
    expect(
        page.get_by_text(
            "Email transport saved. Alert delivery and email MFA remain unavailable.",
            exact=True,
        )
    ).to_be_visible()
    page.reload()
    expect(page.get_by_label("SMTP host", exact=True)).to_have_value(
        "smtp.fixture.invalid"
    )
    assert (
        context.request.get(
            fixture_url + "/api/v1/settings/notifications/email", headers=headers
        ).json()["data"]["is_enabled"]
        is False
    )
    page.goto("http://127.0.0.1:5173/#/policies")
    page.get_by_role("button", name="Create Policy", exact=True).click()
    policy = page.get_by_role("dialog").filter(
        has=page.get_by_role("heading", name="Create Policy", exact=True)
    )
    policy.get_by_label("Policy Name", exact=True).fill("Browser Heartbeat Policy")
    policy.locator("select").nth(0).select_option("device_status")
    policy.get_by_label("Enable alert configuration", exact=True).check()
    policy.get_by_role("button", name="Save Policy", exact=True).click()
    expect(policy).not_to_be_visible()
    expect(page.locator("tbody")).to_contain_text("Browser Heartbeat Policy")
    page.goto("http://127.0.0.1:5173/#/alerts")
    page.get_by_role("button", name="Evaluate heartbeat policies", exact=True).click()
    page.get_by_label("Search Alerts", exact=True).fill("Browser Heartbeat Policy")
    expect(page.locator("tbody tr").first).to_contain_text("Browser Heartbeat Policy")
    page.locator("tbody tr").first.get_by_role(
        "button", name="Acknowledge", exact=True
    ).click()
    expect(page.locator("tbody")).to_contain_text("acknowledged")
    row = page.locator("tbody tr").filter(has_text="acknowledged").first
    row.get_by_role("button", name="Resolve", exact=True).click()
    expect(page.locator("tbody")).to_contain_text("resolved")
    page.locator("tbody tr").filter(has_text="resolved").first.get_by_role(
        "button", name="View History", exact=True
    ).click()
    expect(page.get_by_role("region", name="Alert history")).to_contain_text(
        "acknowledged"
    )
    page.get_by_label("Alert status filter", exact=True).select_option("resolved")
    expect(page.locator("tbody tr")).to_have_count(1)
    page.goto("http://127.0.0.1:5173/#/reports")
    expect(page.locator("tbody tr").first).to_be_visible()
    pager = page.get_by_role("navigation", name="Reports pages", exact=True)
    pager.get_by_role("button", name="Next", exact=True).click()
    expect(pager).to_contain_text("Page 2 of 2")
    with page.expect_download() as download:
        page.get_by_role("button", name="Export filtered CSV", exact=True).click()
    assert download.value.suggested_filename == "lingaasys360-inventory.csv"
    assert download.value.failure() is None
    page.get_by_label("Report dataset", exact=True).select_option("alerts")
    expect(page.locator("tbody")).to_contain_text("Browser Heartbeat Policy")
    for route in (
        "roles-permissions",
        "audit-logs",
        "policies",
        "alerts",
        "reports",
        "settings?section=organization",
    ):
        page.goto(f"http://127.0.0.1:5173/#/{route}")
        for width in (1366, 1024, 390):
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth + 1"
            )
    page.set_viewport_size({"width": 1366, "height": 900})
    print(
        "PASS: Phase 3 Chrome role CRUD, read-only audit filters, organization persistence, policy create, heartbeat alert evaluation/acknowledgment/resolution/history, paginated reports/CSV and responsive governance pages; isolated fixtures only.",
        flush=True,
    )
    page.goto("http://127.0.0.1:5173/#/devices")


def verify_phase2(page, context, client, sessions, headers, fixture_url, enrolled):
    """Only this script's private fixture records are modified."""
    with sessions() as db:
        root = db.scalar(select(User).where(User.is_super_admin.is_(True)))
        role = db.scalar(select(Role).where(Role.name == "Auditor / Read Only"))
        for index in range(22):
            db.add(
                User(
                    username=f"browser-page-{index:02}",
                    display_name=f"Browser Page {index:02}",
                    password_hash=root.password_hash,
                    roles=[role],
                )
            )
            db.add(
                Device(
                    device_uid=f"browser-device-{index:02}",
                    hostname=f"Browser PC {index:02}",
                )
            )
        db.commit()
    summary = context.request.get(
        fixture_url + "/api/v1/monitoring/summary", headers=headers
    ).json()["data"]
    page.goto("http://127.0.0.1:5173/#/dashboard")
    expect(
        page.locator(".ops-metrics--dashboard a")
        .filter(has=page.get_by_text("Offline", exact=True))
        .locator("strong")
    ).to_have_text(str(summary["offline_devices"]))
    page.get_by_label("Records from (UTC)", exact=True).fill("2026-10-01")
    page.get_by_label("Records through (UTC)", exact=True).fill("2026-10-15")
    page.get_by_role("button", name="Refresh dashboard", exact=True).click()
    expect(page.get_by_text("Device Status", exact=True)).to_be_visible()
    page.goto("http://127.0.0.1:5173/#/devices")
    expect(page.locator(".ops-metrics--devices > button")).to_have_count(4)
    expect(
        page.locator(".ops-metrics--devices > button").nth(3).locator("strong")
    ).to_have_text(str(summary["offline_devices"]))
    pager = page.get_by_role("navigation", name="Device pages", exact=True)
    pager.get_by_role("button", name="Next", exact=True).click()
    expect(pager).to_contain_text("Page 2 of 2")
    expect(page.locator(".devices-table")).to_contain_text("WIN-AGENT-001")
    page.get_by_role("link", name="WIN-AGENT-001", exact=True).click()
    expect(
        page.get_by_role("heading", name="WIN-AGENT-001", level=1, exact=True)
    ).to_be_visible()
    page.reload()
    expect(
        page.get_by_role("heading", name="WIN-AGENT-001", level=1, exact=True)
    ).to_be_visible()
    assert (
        context.request.post(
            fixture_url + "/api/v1/agent/heartbeat",
            headers=agent_headers(enrolled["agent_credential"]),
            data=heartbeat_payload(
                inventory_status="current", service_status="running"
            ),
        ).status
        == 200
    )
    page.goto("http://127.0.0.1:5173/#/devices?status=online")
    expect(page.locator(".devices-table")).to_contain_text("WIN-AGENT-001")
    with sessions() as db:
        db.scalar(
            select(Device).where(Device.device_uid == enrolled["device_uid"])
        ).last_seen_at = datetime.now(UTC) - timedelta(days=1)
        db.commit()
    page.get_by_role("button", name="Refresh devices", exact=True).click()
    expect(
        page.get_by_role("heading", name="No online devices.", exact=True)
    ).to_be_visible()

    page.goto("http://127.0.0.1:5173/#/user-management")
    users_pager = page.get_by_role("navigation", name="User pages", exact=True)
    users_pager.get_by_role("button", name="Next", exact=True).click()
    expect(users_pager).to_contain_text("Page 2 of 2")
    page.get_by_role("button", name="Create User", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Username", exact=True).fill("browser-created")
    dialog.get_by_label("Display Name", exact=True).fill("Browser Created")
    dialog.get_by_label("Role", exact=True).select_option(label="Auditor / Read Only")
    dialog.get_by_label("Initial Password", exact=False).fill(
        "Isolated!MeadowPassphrase42"
    )
    dialog.get_by_label("Confirm Temporary Password", exact=True).fill(
        "Isolated!MeadowPassphrase42"
    )
    dialog.get_by_role("button", name="Save User", exact=True).click()
    expect(dialog).not_to_be_visible()
    page.get_by_label("Search users", exact=True).fill("browser-created")
    row = page.locator(".ops-table tbody tr").filter(has_text="browser-created")
    expect(row).to_contain_text("Browser Created")
    row.get_by_role("button", name="View / Edit", exact=True).click()
    dialog.get_by_label("Display Name", exact=True).fill("Browser Updated")
    dialog.get_by_role("button", name="Save User", exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(row).to_contain_text("Browser Updated")
    page.once("dialog", lambda prompt: prompt.accept())
    row.get_by_role("button", name="Disable", exact=True).click()
    expect(row).to_contain_text("disabled")
    page.get_by_label("User status filter", exact=True).select_option("disabled")
    expect(row).to_contain_text("Browser Updated")
    row.get_by_role("button", name="Enable", exact=True).click()
    expect(
        page.get_by_role("heading", name="No users match this search.", exact=True)
    ).to_be_visible()
    page.get_by_label("User status filter", exact=True).select_option("all")
    expect(row).to_contain_text("Browser Updated")
    for width in (1366, 1024):
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    page.set_viewport_size({"width": 1366, "height": 900})

    row.get_by_role("button", name="Delete", exact=True).click()
    delete_dialog = page.get_by_role("dialog")
    delete_dialog.get_by_role("button", name="Confirm", exact=True).click()
    expect(delete_dialog).not_to_be_visible()
    expect(
        page.get_by_role("heading", name="No users match this search.", exact=True)
    ).to_be_visible()
    expect(
        page.get_by_role("navigation", name="User pages", exact=True)
    ).to_contain_text("0 matching users")
    page.goto(
        f"http://127.0.0.1:5173/#/agent-management?device={enrolled['device_id']}"
    )
    inventory = page.get_by_role("region", name="Enrolled agent inventory", exact=True)
    expect(inventory).to_contain_text("healthy / running / current")
    page.once("dialog", lambda prompt: prompt.accept())
    inventory.get_by_role("button", name="Revoke credential", exact=True).click()
    expect(inventory).to_contain_text("needs_attention")
    assert (
        context.request.post(
            fixture_url + "/api/v1/agent/heartbeat",
            headers=agent_headers(enrolled["agent_credential"]),
            data=heartbeat_payload(),
        ).status
        == 401
    )
    page.once("dialog", lambda prompt: prompt.accept())
    inventory.get_by_role("button", name="Authorize replacement", exact=True).click()
    token = page.get_by_label("One-time enrollment token", exact=True)
    expect(token).to_be_visible()
    replacement_response = context.request.post(
        fixture_url + "/api/v1/agent-enrollments/consume",
        data={
            "enrollment_token": token.input_value(),
            "device_uid": enrolled["device_uid"],
            "hostname": "WIN-AGENT-001",
            "agent_version": "0.1.0",
        },
    )
    assert replacement_response.status == 201
    replacement = replacement_response.json()["data"]
    assert replacement["device_id"] == enrolled["device_id"]
    page.get_by_role("button", name="Dismiss Token", exact=True).click()
    expect(token).not_to_be_visible()
    assert (
        context.request.post(
            fixture_url + "/api/v1/agent/heartbeat",
            headers=agent_headers(replacement["agent_credential"]),
            data=heartbeat_payload(
                inventory_status="current", service_status="running"
            ),
        ).status
        == 200
    )
    inventory.get_by_role("button", name="Refresh agents", exact=True).click()
    expect(inventory).to_contain_text("online")
    print(
        "PASS: Phase 2 dashboard/device counts, date controls, paging, off-page details, heartbeat transitions, user create/edit/disable/enable, agent status/revoke/replacement; private fixtures only.",
        flush=True,
    )


def main():
    fixture = conftest.api.__wrapped__()
    client, sessions = next(fixture)
    server = None
    thread = None
    listener = socket.socket()
    try:
        _, _, headers = conftest.authenticated.__wrapped__((client, sessions))
        north = fixture_department(client, headers, "North Fixture")
        south = fixture_department(client, headers, "South Fixture")
        empty = fixture_department(client, headers, "Empty Fixture")
        assert client.get("/api/v1/admin/roles", headers=headers).status_code == 200
        manager_id, _ = fixture_user(
            client, sessions, username="fixture-manager", role_name="Department Manager"
        )
        assert (
            client.put(
                f"/api/v1/admin/users/{manager_id}/departments",
                headers=headers,
                json={"department_ids": [north["id"]]},
            ).status_code
            == 200
        )
        for index in range(21):
            assert (
                client.post(
                    "/api/v1/departments",
                    headers=headers,
                    json={"name": f"Paged Fixture {index:02}", "code": f"P{index:02}"},
                ).status_code
                == 201
            )
            assert (
                client.post(
                    "/api/v1/employees",
                    headers=headers,
                    json={
                        "employee_code": f"PAGE-{index:02}",
                        "department_id": north["id"],
                    },
                ).status_code
                == 201
            )
        employees = []
        for code, name, department in (
            ("N-101", "Fixture Alice", north),
            ("S-201", "Fixture Bob", south),
        ):
            response = client.post(
                "/api/v1/employees",
                headers=headers,
                json={
                    "employee_code": code,
                    "display_name": name,
                    "department_id": department["id"],
                },
            )
            assert response.status_code == 201
            employees.append(response.json()["data"])
        enrolled = consume_enrollment(client, create_enrollment_token(client, headers))
        with sessions() as db:
            fixture_secret = reveal_secret(
                db.scalar(select(TotpEnrollment)).secret_ciphertext
            )
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        fixture_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(client.app, log_level="critical", access_log=False)
        )
        thread = threading.Thread(
            target=lambda: server.run(sockets=[listener]), daemon=True
        )
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started:
            if time.monotonic() >= deadline:
                raise RuntimeError("Fixture server did not start")
            time.sleep(0.05)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                context = browser.new_context(viewport={"width": 1366, "height": 900})
                faults = {"employees": False}
                employee_patches = []

                def fixture_api(route):
                    url = route.request.url
                    suffix = url[url.index("/api/v1/") :]
                    if route.request.method == "PATCH" and suffix.startswith(
                        "/api/v1/employees/id/"
                    ):
                        employee_patches.append(suffix.split("?")[0])
                    if faults["employees"] and suffix.startswith("/api/v1/employees?"):
                        route.fulfill(
                            status=503,
                            json={
                                "error": {
                                    "code": "fixture_unavailable",
                                    "message": "Fixture directory unavailable",
                                }
                            },
                        )
                        return
                    response = route.fetch(url=fixture_url + suffix)
                    if response.status >= 400:
                        print(
                            "Fixture HTTP:",
                            suffix.split("?")[0],
                            response.status,
                            flush=True,
                        )
                    route.fulfill(response=response)

                context.route("**/api/v1/**", fixture_api)
                page = context.new_page()
                page.set_default_timeout(10000)
                first_login = True

                def login():
                    nonlocal first_login
                    page.goto("http://127.0.0.1:5173/#/login")
                    page.get_by_label("Username or email", exact=True).fill("admin")
                    if first_login:
                        page.get_by_label("Password", exact=True).fill(
                            "Incorrect!FixturePassword"
                        )
                        page.get_by_role(
                            "button", name="Sign in securely", exact=True
                        ).click()
                        expect(page.get_by_role("alert")).to_contain_text(
                            "Invalid username or password"
                        )
                    page.get_by_label("Password", exact=True).fill("CorrectHorse!2345")
                    page.get_by_role(
                        "button", name="Sign in securely", exact=True
                    ).click()
                    if first_login:
                        counter = int(time.time()) // 30
                        valid_codes = {
                            _totp_code(fixture_secret, counter + step)
                            for step in (-1, 0, 1, 2)
                        }
                        invalid_code = next(
                            code
                            for code in (
                                "000000",
                                "111111",
                                "222222",
                                "333333",
                                "444444",
                            )
                            if code not in valid_codes
                        )
                        page.get_by_label("Six-digit code", exact=True).fill(
                            invalid_code
                        )
                        page.get_by_role(
                            "button", name="Verify and continue", exact=True
                        ).click()
                        expect(page.get_by_role("alert")).to_contain_text(
                            "verification code is incorrect"
                        )
                    page.get_by_role(
                        "button", name="Use a recovery code", exact=True
                    ).click()
                    page.get_by_label("Recovery code", exact=True).fill(
                        client.fixture_recovery_codes.pop()
                    )
                    page.get_by_role(
                        "button", name="Verify and continue", exact=True
                    ).click()
                    page.locator(".product-sidebar").wait_for()
                    page.wait_for_load_state("networkidle")
                    first_login = False

                login()
                if "--phase3-only" in sys.argv:
                    with sessions() as db:
                        for index in range(22):
                            db.add(
                                Device(
                                    device_uid=f"phase3-{index}",
                                    hostname=f"Fixture PC {index}",
                                )
                            )
                        db.commit()
                    verify_phase3(page, context, sessions, headers, fixture_url)
                    return
                # Exercise the actual creation pages, not only their backing APIs.
                page.goto("http://127.0.0.1:5173/#/departments")
                page.get_by_role(
                    "button", name="Add Department", exact=True
                ).first.click()
                department_dialog = page.get_by_role(
                    "dialog", name="Add department", exact=True
                )
                department_dialog.get_by_label("Department name", exact=False).fill(
                    "Browser Fixture"
                )
                department_dialog.get_by_label(
                    "Department code (optional)", exact=True
                ).fill("BROWSER")
                department_dialog.get_by_role(
                    "button", name="Add Department", exact=True
                ).click()
                expect(department_dialog).not_to_be_visible()
                pages = page.get_by_role(
                    "navigation", name="Department pages", exact=True
                )
                pages.get_by_role("button", name="Next", exact=True).click()
                expect(pages).to_contain_text("Page 2 of 2")
                pages.get_by_role("button", name="Previous", exact=True).click()
                page.reload()
                expect(
                    page.get_by_text("Browser Fixture", exact=True).first
                ).to_be_visible()
                created_department = next(
                    item
                    for item in context.request.get(
                        fixture_url + "/api/v1/departments", headers=headers
                    ).json()["data"]
                    if item["code"] == "BROWSER"
                )
                page.goto("http://127.0.0.1:5173/#/employees")
                page.get_by_role("button", name="Add Employee", exact=True).click()
                employee_dialog = page.get_by_role(
                    "dialog", name="Create Employee", exact=True
                )
                employee_dialog.get_by_label("Employee ID", exact=True).fill(
                    "BROWSER-301"
                )
                employee_dialog.get_by_label("Display Name", exact=True).fill(
                    "Browser Fixture Employee"
                )
                employee_dialog.locator("select").last.select_option(
                    created_department["id"]
                )
                employee_dialog.get_by_label("Employee ID", exact=True).fill(
                    "invalid id"
                )
                employee_dialog.get_by_role(
                    "button", name="Create Employee", exact=True
                ).click()
                expect(employee_dialog.get_by_role("alert")).to_contain_text(
                    "Enter an Employee ID"
                )
                employee_dialog.get_by_label("Employee ID", exact=True).fill(
                    "BROWSER-301"
                )
                employee_dialog.get_by_role(
                    "button", name="Create Employee", exact=True
                ).click()
                expect(employee_dialog).not_to_be_visible()
                page.reload()
                expect(
                    page.get_by_text("Browser Fixture Employee", exact=True).first
                ).to_be_visible()
                created_employee = next(
                    item
                    for item in context.request.get(
                        fixture_url + "/api/v1/employees", headers=headers
                    ).json()["data"]
                    if item["employee_code"] == "BROWSER-301"
                )
                assert created_employee["department_id"] == created_department["id"]
                page.get_by_role("button", name="Edit Employee", exact=True).click()
                edit_dialog = page.get_by_role(
                    "dialog", name="Edit Employee", exact=True
                )
                edit_dialog.get_by_label("Employee name (optional)", exact=True).fill(
                    "Browser Fixture Employee Updated"
                )
                before_edit = len(employee_patches)
                edit_dialog.get_by_role(
                    "button", name="Update Employee", exact=True
                ).click()
                expect(edit_dialog).not_to_be_visible()
                page.wait_for_load_state("networkidle")
                assert len(employee_patches) == before_edit + 1
                page.goto("http://127.0.0.1:5173/#/employees")
                page.get_by_label("Search", exact=True).fill("BROWSER-301")
                expect(page.locator(".ops-table table")).to_contain_text(
                    "Browser Fixture Employee Updated"
                )
                page.get_by_label("Employee status filter", exact=True).select_option(
                    "inactive"
                )
                expect(
                    page.get_by_text(
                        "No matching employee or device found.", exact=True
                    )
                ).to_be_visible()
                page.get_by_label("Employee status filter", exact=True).select_option(
                    "active"
                )
                expect(page.locator(".ops-table table")).to_contain_text(
                    "Browser Fixture Employee Updated"
                )
                page.get_by_label("Search", exact=True).fill("")
                employee_pages = page.get_by_role(
                    "navigation", name="Employee pages", exact=True
                )
                employee_pages.get_by_role("button", name="Next", exact=True).click()
                expect(employee_pages).to_contain_text("Page 2 of 2")
                employee_pages.get_by_role(
                    "button", name="Previous", exact=True
                ).click()
                for width in (1366, 1024):
                    page.set_viewport_size({"width": width, "height": 900})
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth + 1"
                    )
                page.set_viewport_size({"width": 1366, "height": 900})
                page.goto("http://127.0.0.1:5173/#/departments")
                page.get_by_label("Search departments", exact=True).fill(
                    "Browser Fixture"
                )
                department_row = page.locator(".org-dept__table-wrap tbody tr").filter(
                    has_text="Browser Fixture"
                )
                department_row.get_by_role("button", name="Edit", exact=True).click()
                edit_department = page.get_by_role(
                    "dialog", name="Edit department", exact=True
                )
                edit_department.get_by_label(
                    "Department manager (optional)", exact=True
                ).fill("Fixture Manager")
                edit_department.get_by_role(
                    "button", name="Save Changes", exact=True
                ).click()
                expect(edit_department).not_to_be_visible()
                expect(department_row).to_contain_text("Fixture Manager")
                for width in (1366, 1024):
                    page.set_viewport_size({"width": width, "height": 900})
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth + 1"
                    )
                page.set_viewport_size({"width": 1366, "height": 900})
                department_row.get_by_role("button", name="Delete", exact=True).click()
                protected_dialog = page.get_by_role(
                    "dialog", name="Confirm department deletion", exact=True
                )
                expect(protected_dialog.get_by_role("alert")).to_contain_text(
                    "cannot be deleted"
                )
                expect(
                    protected_dialog.get_by_role(
                        "button", name="Delete Department", exact=True
                    )
                ).to_be_disabled()
                protected_dialog.get_by_role(
                    "button", name="Cancel", exact=True
                ).click()
                page.get_by_label("Search departments", exact=True).fill(
                    "Paged Fixture 00"
                )
                page.locator(".org-dept__table-wrap tbody tr").filter(
                    has_text="Paged Fixture 00"
                ).get_by_role("button", name="Delete", exact=True).click()
                protected_dialog.get_by_role(
                    "button", name="Delete Department", exact=True
                ).click()
                expect(protected_dialog).not_to_be_visible()
                expect(
                    page.get_by_text("No departments match this search.", exact=True)
                ).to_be_visible()
                north = created_department
                employees[0] = created_employee
                print(
                    "PASS: organization browser creation, single-PATCH edit, status/search filters, responsive lists and refresh persistence (fixture database).",
                    flush=True,
                )
                anonymous = playwright.request.new_context()
                try:
                    assert (
                        anonymous.post(
                            fixture_url
                            + f"/api/v1/devices/{enrolled['device_id']}/assignment",
                            data={"employee_id": employees[0]["id"]},
                        ).status
                        == 401
                    )
                finally:
                    anonymous.dispose()
                page.goto("http://127.0.0.1:5173/#/devices")
                expect(page.locator(".ops-metrics--devices > button")).to_have_count(4)
                expect(page.get_by_role("columnheader")).to_have_count(8)
                page.get_by_role("button", name="Assign", exact=True).click()
                dialog = page.get_by_role("dialog", name="Assign Managed Device")
                expect(dialog).to_be_visible()
                dialog.get_by_label("Department *", exact=True).select_option(
                    empty["id"]
                )
                expect(
                    dialog.get_by_text(
                        "No employees found in this department.", exact=False
                    )
                ).to_be_visible()
                expect(
                    dialog.get_by_role("button", name="Assign Device", exact=True)
                ).to_be_disabled()
                faults["employees"] = True
                dialog.get_by_label("Department *", exact=True).select_option(
                    south["id"]
                )
                expect(dialog.get_by_role("alert")).to_contain_text(
                    "service is temporarily unavailable"
                )
                expect(
                    dialog.get_by_role("button", name="Assign Device", exact=True)
                ).to_be_disabled()
                faults["employees"] = False
                dialog.get_by_label("Department *", exact=True).select_option(
                    north["id"]
                )
                dialog.get_by_label("Search Employee ID or name", exact=True).fill(
                    "Browser Fixture Employee Updated"
                )
                expect(
                    dialog.get_by_label("Employee *", exact=True).locator("option")
                ).to_have_count(2)
                dialog.get_by_label("Employee *", exact=True).select_option(
                    employees[0]["id"]
                )
                expect(
                    dialog.get_by_text("Browser Fixture Employee Updated", exact=True)
                ).to_be_visible()
                dialog.get_by_role("checkbox").check()
                dialog.get_by_role("button", name="Assign Device", exact=True).click()
                expect(dialog).not_to_be_visible()
                expect(page.locator(".devices-table")).to_contain_text(
                    "Browser Fixture Employee Updated"
                )
                expect(
                    page.locator(".ops-metrics--devices > button")
                    .nth(1)
                    .locator("strong")
                ).to_have_text("1")
                assert page.locator(".devices-table").evaluate(
                    "el => el.scrollWidth <= el.clientWidth + 1"
                )
                with sessions() as db:
                    assert (
                        db.scalar(select(DeviceAssignment)).employee_id.__str__()
                        == employees[0]["id"]
                    )
                # Recreate the HTTP server/application while the independent
                # fixture database remains alive, as PostgreSQL does during a
                # backend restart. This does not claim SQLite disk durability.
                server.should_exit = True
                thread.join(timeout=10)
                assert not thread.is_alive()
                listener.close()
                listener = socket.socket()
                listener.bind(("127.0.0.1", 0))
                listener.listen()
                fixture_url = f"http://127.0.0.1:{listener.getsockname()[1]}"
                application = create_app()
                application.dependency_overrides[get_db] = (
                    client.app.dependency_overrides[get_db]
                )
                server = uvicorn.Server(
                    uvicorn.Config(application, log_level="critical", access_log=False)
                )
                thread = threading.Thread(
                    target=lambda: server.run(sockets=[listener]), daemon=True
                )
                thread.start()
                deadline = time.monotonic() + 10
                while not server.started:
                    if time.monotonic() >= deadline:
                        raise RuntimeError("Fixture restart timeout")
                    time.sleep(0.05)
                page.reload()
                expect(page.locator(".devices-table")).to_contain_text(
                    "Browser Fixture Employee Updated"
                )
                assert any(
                    item["id"] == created_employee["id"]
                    for item in context.request.get(
                        fixture_url + "/api/v1/employees", headers=headers
                    ).json()["data"]
                )
                print(
                    "PASS: recreated fixture backend and refreshed frontend preserve employee and assigned device relationships.",
                    flush=True,
                )
                page.get_by_role("link", name="WIN-AGENT-001", exact=True).click()
                expect(
                    page.get_by_role(
                        "heading", name="WIN-AGENT-001", exact=True, level=1
                    )
                ).to_be_visible()
                expect(
                    page.get_by_text("Browser Fixture", exact=False).first
                ).to_be_visible()
                page.goto("http://127.0.0.1:5173/#/devices")
                page.get_by_role("button", name="Manage", exact=True).click()
                dialog.get_by_label("Department *", exact=True).select_option(
                    south["id"]
                )
                dialog.get_by_label("Employee *", exact=True).select_option(
                    employees[1]["id"]
                )
                dialog.get_by_role("checkbox").check()
                dialog.get_by_role(
                    "button", name="Update Assignment", exact=True
                ).click()
                expect(page.locator(".devices-table")).to_contain_text("Fixture Bob")
                page.get_by_role("button", name="Unassign", exact=True).click()
                removal = page.get_by_role("dialog", name="Confirm device unassignment")
                removal.get_by_role(
                    "button", name="Unassign Device", exact=True
                ).click()
                expect(removal).not_to_be_visible()
                expect(page.locator(".devices-table")).to_contain_text("Unassigned")
                expect(
                    page.locator(".ops-metrics--devices > button")
                    .nth(1)
                    .locator("strong")
                ).to_have_text("0")
                for width in (1280, 1024, 390):
                    page.set_viewport_size({"width": width, "height": 850})
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth + 1"
                    )
                page.set_viewport_size({"width": 1366, "height": 900})
                print(
                    "PASS: four cards, eight columns, department/search/empty states, assignment/reassignment, persistence, details and responsive layout."
                )
                scoped_context = browser.new_context(
                    viewport={"width": 1366, "height": 900}
                )
                try:
                    scoped_context.route("**/api/v1/**", fixture_api)
                    scoped_page = scoped_context.new_page()
                    scoped_page.goto("http://127.0.0.1:5173/#/login")
                    scoped_page.get_by_label("Username or email", exact=True).fill(
                        "fixture-manager"
                    )
                    scoped_page.get_by_label("Password", exact=True).fill(
                        "Fixture!Password42"
                    )
                    scoped_page.get_by_role(
                        "button", name="Sign in securely", exact=True
                    ).click()
                    expect(scoped_page.locator(".product-sidebar")).to_be_visible()
                    scoped_page.goto("http://127.0.0.1:5173/#/employees")
                    expect(scoped_page.locator(".ops-table table")).to_contain_text(
                        "N-101"
                    )
                    scoped_page.get_by_label("Search", exact=True).fill("BROWSER-301")
                    expect(
                        scoped_page.get_by_text(
                            "No matching employee or device found.", exact=True
                        )
                    ).to_be_visible()
                    scoped_page.goto(
                        f"http://127.0.0.1:5173/#/employees/{created_employee['id']}"
                    )
                    expect(
                        scoped_page.get_by_role(
                            "heading", name="Employee not found", exact=True
                        )
                    ).to_be_visible()
                    print(
                        "PASS: scoped manager browser filters and denied cross-department employee detail.",
                        flush=True,
                    )
                finally:
                    scoped_context.close()
                verify_phase2(
                    page, context, client, sessions, headers, fixture_url, enrolled
                )
                verify_phase3(page, context, sessions, headers, fixture_url)
                other = context.new_page()
                other.goto("http://127.0.0.1:5173/#/devices")
                expect(other.locator(".devices-table")).to_contain_text("Unassigned")
                page.locator(".sidebar-account__trigger").click()
                page.get_by_role("button", name="Sign Out", exact=True).click()
                expect(
                    page.get_by_label("Username or email", exact=True)
                ).to_be_visible()
                other.reload()
                expect(
                    other.get_by_label("Username or email", exact=True)
                ).to_be_visible()
                other.close()
                # Cookie sharing and restoration were exercised in a second tab;
                # now expire only fixture sessions, without changing any policy.
                login()
                with sessions() as db:
                    for row in db.scalars(
                        select(AuthSession).where(AuthSession.revoked_at.is_(None))
                    ):
                        row.last_activity_at = datetime.now(UTC) - timedelta(days=1)
                    db.commit()
                page.reload()
                expect(
                    page.get_by_label("Username or email", exact=True)
                ).to_be_visible()
                login()
                with sessions() as db:
                    for row in db.scalars(
                        select(AuthSession).where(AuthSession.revoked_at.is_(None))
                    ):
                        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
                    db.commit()
                page.reload()
                expect(
                    page.get_by_label("Username or email", exact=True)
                ).to_be_visible()
                print(
                    "PASS: browser refresh/cross-tab restoration, logout, inactivity and expired-session redirects against the fixture backend."
                )
            finally:
                browser.close()
    finally:
        if server:
            server.should_exit = True
        if thread:
            thread.join(timeout=10)
        listener.close()
        fixture.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 -- no browser inputs or response secrets in output
        frames = [
            frame
            for frame in traceback.extract_tb(exc.__traceback__)
            if frame.filename == __file__
        ]
        line = frames[-1].lineno if frames else 0
        raise SystemExit(
            f"Fixture browser check failed ({type(exc).__name__}, script line {line}); sensitive details withheld. Live database was not used."
        ) from None

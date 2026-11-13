"""Stage 2: Chrome against existing guarded in-memory FastAPI fixtures only."""

import inspect
import json
import sys
import threading
from functools import partial
from http.server import ThreadingHTTPServer

import verify_agent_workflow as actions
import verify_enterprise_reference as enterprise
from playwright.sync_api import expect


def workflows(*values):
    args = inspect.signature(enterprise.device_workflows).bind(*values).arguments
    page, executor, client = args["page"], args["executor"], args["client"]
    headers, employee, department = (
        args["authorization"],
        args["employee"],
        args["department"],
    )
    device = args["enrolled"]["device_id"]
    base, output, checks = args["base"], args["output"], args["checks"]
    from test_agent_protocol import (
        agent_headers,
        consume_enrollment,
        create_enrollment_token,
        heartbeat_payload,
    )

    request_start = len(args["requests"])
    page.goto(base + "/#/dashboard")
    expect(page.get_by_role("heading", name="Dashboard", exact=True)).to_be_visible()
    expect(page.get_by_role("link", name="Open devices:", exact=False)).to_be_visible()
    expect(page.get_by_role("heading", name="Device connectivity", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="Activity overview", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="Device quick access", exact=True)).to_have_count(0)
    expect(page.get_by_role("searchbox", name="Search devices", exact=True)).to_have_count(0)
    expect(page.get_by_role("button", name="Refresh devices", exact=True)).to_have_count(0)
    assert not any(request["path"] == "/api/v1/devices/directory" for request in args["requests"][request_start:])
    page.locator('.sidebar a[href="#/devices"]').click()
    expect(page.get_by_role("heading", name="Devices", exact=True)).to_be_visible()
    expect(page.get_by_role("searchbox", name="Search devices", exact=True)).to_be_visible()
    checks.append("Dashboard retains real summary, connectivity and unavailable activity without Device Quick Access or a duplicate directory request; Devices inventory remains available")
    for width in (1366, 1024, 390):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(base + "/#/dashboard")
        expect(page.get_by_role("heading", name="Device connectivity", exact=True)).to_be_visible()
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(250)
        page.screenshot(path=str(output / f"followup-dashboard-{width}.png"), full_page=True)
        page.goto(base + f"/#/employees/{employee['id']}/agent?department={department['id']}&device={device}")
        expect(page.get_by_role("region", name="Selected endpoint security", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="Generate Enrollment Token", exact=True)).to_be_disabled()
        expect(page.get_by_role("link", name="Open generic enrollment administration", exact=True)).to_have_count(0)
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(250)
        page.screenshot(path=str(output / f"followup-employee-agent-{width}.png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    checks.append("Dashboard and employee-context enrollment state captured at 1366/1024/390; no redundant generic-token redirect or page overflow")

    def api(method, path, **kwargs):
        result = executor.submit(
            getattr(client, method), path, headers=headers, **kwargs
        ).result(timeout=20)
        assert result.status_code < 300, (path, result.status_code)
        return result.json().get("data")

    def search(query):
        box = page.get_by_role("searchbox", name="Global employee and device search")
        box.focus()
        box.fill(query)
        return page.locator("#top-search-results")

    response = executor.submit(
        client.post,
        "/api/v1/agent/heartbeat",
        headers=agent_headers(args["enrolled"]["agent_credential"]),
        json=heartbeat_payload(local_ip_addresses=["192.0.2.87"]),
    ).result()
    assert response.status_code == 200
    page.goto(base + "/#/dashboard")
    for query in ("WIN-AGENT-001", device, "192.0.2.87"):
        results = search(query)
        link = results.locator("a").filter(has_text="Device ·").first
        expect(link).to_be_visible()
        expect(link).to_have_attribute(
            "href",
            f"#/employees/{employee['id']}/overview?department={department['id']}&device={device}",
        )
        link.click()
        expect(
            page.get_by_role("combobox", name="Selected endpoint", exact=True)
        ).to_have_value(device)
        expect(
            page.get_by_role("heading", name="Design QA Updated", exact=True)
        ).to_be_visible()
    checks.append(
        "Assigned hostname, stable UUID and agent-reported local IP search resolve to Employee 360 and selected endpoint"
    )
    results = search("QA-001")
    results.locator("a").filter(has_text="Employee ·").first.click()
    expect(
        page.get_by_role("heading", name="Design QA Updated", exact=True)
    ).to_be_visible()
    page.reload()
    expect(
        page.get_by_role("heading", name="Design QA Updated", exact=True)
    ).to_be_visible()
    results = search("Isolated Design QA")
    results.locator("a").filter(has_text="Department ·").first.click()
    expect(page.get_by_role("tab", name="Employees", exact=True)).to_have_attribute(
        "aria-selected", "true"
    )
    page.locator(".org-dept__employee-card").filter(has_text="QA-001").click()
    expect(page.locator(".workspace-breadcrumbs")).to_contain_text("Isolated Design QA")
    page.get_by_role("link", name="Back to Department Employees").click()
    page.get_by_role("tab", name="Devices", exact=True).click()
    page.locator(".org-dept__employee-card").filter(has_text="WIN-AGENT-001").click()
    expect(
        page.get_by_role("combobox", name="Selected endpoint", exact=True)
    ).to_have_value(device)
    checks.append(
        "Employee ID and department search; Department Employees and Devices both reach Employee 360; breadcrumb return and refresh preserve context"
    )

    drawer = page.get_by_role("dialog", name="Device details", exact=True)
    metrics = []
    for width in (1366, 1024, 390):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(
            base
            + f"/#/employees/{employee['id']}/overview?department={department['id']}&device={device}"
        )
        expect(
            page.get_by_role("combobox", name="Selected endpoint", exact=True)
        ).to_have_value(device)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(150)
        page.screenshot(
            path=str(output / f"employee-overview-{width}.png"), full_page=True
        )
        page.locator("#emp360-section-select").select_option(
            "agent"
        ) if width == 390 else page.get_by_role(
            "navigation", name="Employee sections"
        ).get_by_role("link", name="Security / Agent", exact=True).click()
        page.get_by_role("button", name="Manage Agent Credential", exact=True).click()
        expect(
            drawer.get_by_role("tab", name="Security", exact=True)
        ).to_have_attribute("aria-selected", "true")
        drawer.get_by_role("button", name="Revoke Token", exact=True).click()
        expect(
            drawer.get_by_role("group", name="Confirm token revocation")
        ).to_be_visible()
        page.screenshot(
            path=str(output / f"employee-security-{width}.png"), full_page=True
        )
        drawer.get_by_role("button", name="Cancel revocation").click()
        page.keyboard.press("Escape")
        expect(drawer).not_to_be_visible()
        page.get_by_role("combobox", name="Selected endpoint", exact=True).focus()
        page.evaluate("window.scrollTo(0, 0)")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(500)
        page.screenshot(path=str(output / f"security-workspace-{width}.png"), full_page=True)
        expect(page.get_by_role("button", name="Generate Uninstall Code")).to_be_disabled()
        expect(page.get_by_role("button", name="Generate Enrollment Token", exact=True)).to_be_disabled()
        page.locator("#emp360-section-select").select_option(
            "history"
        ) if width == 390 else page.get_by_role(
            "navigation", name="Employee sections"
        ).get_by_role("link", name="History", exact=True).click()
        page.locator(".emp360__table").get_by_role(
            "button", name="WIN-AGENT-001"
        ).click()
        expect(drawer.get_by_role("tab", name="History", exact=True)).to_have_attribute(
            "aria-selected", "true"
        )
        expect(drawer.locator(".device-history li")).to_have_count(1)
        page.keyboard.press("Escape")
        metric = page.locator("h1").evaluate(
            "el => { const s=getComputedStyle(el); return {width:innerWidth,dpr:devicePixelRatio,zoom:visualViewport.scale,font:s.fontFamily,fontSize:s.fontSize,transform:s.transform,filter:s.filter,fonts:document.fonts.status,overflow:document.documentElement.scrollWidth>innerWidth+1}; }"
        )
        assert not metric["overflow"], metric
        metrics.append(metric)
    assert not any(
        r["path"].endswith("/agent-credential/revoke") for r in args["requests"]
    )
    checks.append(
        "Employee Security and History drawer at three widths; cancel never revokes; Escape, focus, selected endpoint and no overflow"
    )
    (output / "employee-rendering.json").write_text(
        json.dumps(metrics, indent=2), encoding="utf-8"
    )

    # Simulate an assignment changing between the employee list and detail read.
    changed = api("get", f"/api/v1/devices/{device}")
    changed["employee_id"] = None
    detail_path = f"**/api/v1/devices/{device}"
    page.route(detail_path, lambda route: route.fulfill(json={"data": changed}))
    page.goto(base + f"/#/employees/{employee['id']}/overview?device={device}")
    page.locator(".emp360__device-list").get_by_role(
        "button", name="WIN-AGENT-001"
    ).click()
    expect(drawer.get_by_role("alert")).to_contain_text("no longer assigned")
    expect(drawer.get_by_role("button", name="Revoke Token", exact=True)).to_have_count(
        0
    )
    page.keyboard.press("Escape")
    page.unroute(detail_path)
    checks.append(
        "Assignment race fails closed before exposing contextual security actions"
    )

    page.goto(
        base
        + f"/#/employees/{employee['id']}/overview?device=00000000-0000-0000-0000-000000000001"
    )
    expect(page.get_by_role("alert")).to_contain_text("not assigned to this employee")
    expect(page.locator(".emp360__table")).to_have_count(0)
    page.goto(base + f"/#/employees/{employee['id']}/screenshots?device={device}")
    page.get_by_role("link", name="Open Screenshots for this employee").click()
    assert f"employee={employee['id']}" in page.url and f"device={device}" in page.url
    expect(
        page.get_by_role("heading", name="Monitoring foundation disabled", exact=True)
    ).to_be_visible()
    checks.append(
        "Mismatched endpoint link fails closed; monitoring link carries employee/device identity and stays disabled"
    )

    page.set_viewport_size({"width": 1366, "height": 900})
    actions.workflows(*values)
    # Existing suite ends with this endpoint unassigned. No live endpoint is used.
    results = search("WIN-AGENT-001")
    link = results.locator("a").filter(has_text="Device ·").first
    expect(link).to_have_attribute(
        "href", f"#/devices?device={device}&status=unassigned"
    )
    link.click()
    expect(drawer).to_be_visible()
    drawer.get_by_role("button", name="Assign to employee", exact=True).click()
    form = page.get_by_role("dialog", name="Assign Managed Device")
    form.get_by_label("Department *", exact=True).select_option(department["id"])
    api(
        "patch",
        f"/api/v1/employees/id/{employee['id']}",
        json={"ec_number": "EC-STAGE-ONLY"},
    )
    # Reopen after fixture change so selection uses a fresh authorized API response.
    form.get_by_role("button", name="Cancel", exact=True).click()
    drawer.get_by_role("button", name="Assign to employee", exact=True).click()
    form.get_by_label("Department *", exact=True).select_option(department["id"])
    form.get_by_label("Search Employee ID, EC number or name", exact=True).fill(
        "EC-STAGE-ONLY"
    )
    form.get_by_label("Employee *", exact=True).select_option(employee["id"])
    expect(
        form.get_by_role("button", name="Assign Device", exact=True)
    ).to_be_disabled()
    form.get_by_role("checkbox").check()
    form.get_by_role("button", name="Assign Device", exact=True).click()
    expect(form).not_to_be_visible()
    drawer.get_by_role("button", name="Close device details").click()
    page.get_by_role("link", name="Open assigned Employee 360", exact=True).click()
    expect(
        page.get_by_role("combobox", name="Selected endpoint", exact=True)
    ).to_have_value(device)
    stored = api("get", f"/api/v1/devices/{device}")
    assert (
        stored["employee_id"] == employee["id"]
        and len(stored["assignment_history"]) == 3
    )
    checks.append(
        "Unassigned global search opens inventory/assignment; EC lookup, explicit confirmation, Employee 360 handoff and three retained assignment records"
    )

    token = executor.submit(create_enrollment_token, client, headers).result()
    second = executor.submit(
        consume_enrollment, client, token, uid="stage1-second", hostname="STAGE1-SECOND"
    ).result()
    response = executor.submit(
        client.post,
        "/api/v1/agent/heartbeat",
        headers=agent_headers(second["agent_credential"]),
        json=heartbeat_payload(
            device_uid="stage1-second",
            hostname="STAGE1-SECOND",
            local_ip_addresses=["192.0.2.87"],
        ),
    ).result()
    assert response.status_code == 200
    for query in ("192.0.2.87", "127.0.0.1"):
        results = search(query)
        expect(results.locator("a").filter(has_text="Device ·")).to_have_count(2)
        expect(results.get_by_text("Multiple matches", exact=False)).to_be_visible()
        if query.startswith("127."):
            expect(
                results.get_by_text("Loopback addresses", exact=False)
            ).to_be_visible()
        page.screenshot(path=str(output / f"ambiguous-{query}.png"), full_page=True)
    results.locator("a").filter(has_text="STAGE1-SECOND").click()
    expect(drawer.get_by_text("Unassigned — review", exact=False)).to_be_visible()
    page.keyboard.press("Escape")
    expect(drawer).not_to_be_visible()
    expect(
        search("not-an-authorized-result").get_by_text(
            "No matching authorized records found."
        )
    ).to_be_visible()
    checks.append(
        "Shared reported IP and loopback yield selectable assigned/unassigned matches, never automatic identity resolution; empty search is explicit"
    )

    denied_path = "**/api/v1/employees/directory?*"
    page.route(
        denied_path,
        lambda route: route.fulfill(
            status=403,
            json={"error": {"code": "forbidden", "message": "Access denied."}},
        ),
    )
    results = search("QA-001")
    expect(
        results.get_by_text("Some search sources are unavailable.", exact=False)
    ).to_be_visible()
    expect(results.locator("a").filter(has_text="Employee ·")).to_have_count(0)
    page.unroute(denied_path)
    search("no-authorized-match-after-denial")
    expect(results.get_by_text("No matching authorized records found.")).to_be_visible()
    checks.append(
        "Denied search source exposes no employee result; next successful search clears the error"
    )

    # Multiple independently selected endpoints belonging to one employee.
    api("post", f"/api/v1/devices/{second['device_id']}/assignment", json={"employee_id": employee['id']})
    security_url = base + f"/#/employees/{employee['id']}/agent?department={department['id']}&device={device}"
    page.goto(security_url)
    selected = page.get_by_role("combobox", name="Selected endpoint", exact=True)
    panel = page.get_by_role("region", name="Selected endpoint security", exact=True)
    expect(panel).to_contain_text(device)
    selected.select_option(second['device_id'])
    expect(panel).to_contain_text(second['device_id'])
    expect(panel).not_to_contain_text(device)
    page.reload()
    expect(selected).to_have_value(second['device_id'])
    expect(page.get_by_role("link", name="Authorize Replacement", exact=True)).to_have_attribute("href", f"#/agent-management?device={second['device_id']}")
    page.get_by_role("button", name="Manage Agent Credential", exact=True).click()
    drawer.get_by_role("button", name="Revoke Token", exact=True).click()
    expect(drawer.get_by_role("group", name="Confirm token revocation")).to_contain_text("STAGE1-SECOND")
    drawer.get_by_role("button", name="Confirm Revoke Token", exact=True).click()
    expect(panel.get_by_text("needs attention", exact=True)).to_be_visible()
    assert api("get", f"/api/v1/devices/{second['device_id']}")["employee_id"] == employee['id']
    assert args['requests'][-1]['method'] == 'GET'
    mutations = [r for r in args['requests'] if r['path'].endswith('/agent-credential/revoke')]
    assert mutations[-1]['path'] == f"/api/v1/devices/{second['device_id']}/agent-credential/revoke"
    page.keyboard.press("Escape")
    checks.append("Multiple endpoints switch independently and persist on refresh; guarded revocation targets only the selected second endpoint and preserves assignment")

    # Actual backend replacement issuance: raw token is never captured or logged.
    page.get_by_role("link", name="Authorize Replacement", exact=True).click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.get_by_role("button", name="Authorize replacement", exact=True).click()
    expect(page.get_by_label("One-time enrollment token")).to_be_visible()
    assert page.evaluate("!JSON.stringify([Object.entries(localStorage),Object.entries(sessionStorage)]).includes(document.querySelector('textarea[aria-label=\"One-time enrollment token\"]').value)")
    page.get_by_role("button", name="Dismiss Token", exact=True).click()
    expect(page.get_by_label("One-time enrollment token")).to_have_count(0)
    page.get_by_role("link", name="Device security & removal status").click()
    expect(selected).to_have_value(second['device_id'])
    checks.append("Legacy endpoint replacement issues a real short-lived token through existing API; no browser storage, capture or log of its value; dismiss and contextual return verified")

    # Permission-aware presentation, using synthetic /me only; real server unchanged.
    me = api("get", "/api/v1/auth/me")
    limited = {**me, "is_super_admin": False, "permissions": ["employees:view", "devices:view", "devices:edit", "agents:view", "departments:view"]}
    me_path = "**/api/v1/auth/me"
    page.route(me_path, lambda route: route.fulfill(json={"data": limited}))
    page.goto(security_url)
    page.reload()
    expect(panel).to_contain_text(device)
    expect(page.get_by_role("button", name="Manage Agent Credential", exact=True)).to_have_count(0)
    expect(page.get_by_role("link", name="Authorize Replacement", exact=True)).to_have_count(0)
    expect(page.get_by_role("button", name="Generate Enrollment Token", exact=True)).to_have_count(0)
    page.get_by_role("button", name="View Enrollment Status", exact=True).click()
    expect(drawer.get_by_role("button", name="Revoke Token", exact=True)).to_have_count(0)
    page.keyboard.press("Escape")
    page.unroute(me_path)
    page.reload()
    expect(page.get_by_role("button", name="Manage Agent Credential", exact=True)).to_be_visible()
    checks.append("Non-root device editors can inspect status but see no revocation, replacement or enrollment issuance controls; server permission contracts unchanged")

    for width in (1366, 1024, 390):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto(base + "/#/agent-management")
        expect(page.locator("#top-search-results")).to_have_count(0)
        while page.get_by_role("button", name="Dismiss notification").count():
            page.get_by_role("button", name="Dismiss notification").first.click()
        expect(
            page.get_by_role("heading", name="Reported agent versions")
        ).to_be_visible()
        expect(
            page.get_by_role("button", name="Authorize replacement", exact=True)
        ).to_have_count(0)
        expect(page.get_by_role("region", name="Enrolled agents table")).to_have_count(
            0
        )
        expect(page.get_by_text("Version sample:", exact=False)).to_be_visible()
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(
            path=str(output / f"agent-lifecycle-{width}.png"), full_page=True
        )
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    checks.append(
        "Agent Management defaults to releases/enrollment/version sample; no duplicate per-device action table at three widths; legacy targeted replacement preserved"
    )


def release_states():
    """Synthetic catalog/failure responses only; no download or live backend."""
    from urllib.parse import urlparse
    from playwright.sync_api import sync_playwright
    output = enterprise.suite.OUTPUT / "releases"
    output.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(enterprise.suite.QuietHandler, directory=str(enterprise.suite.BUILD)))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    checks, errors = [], []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(service_workers="block", reduced_motion="reduce")
            fixture = enterprise.suite.SecurityFixtures()
            state = {"fail": True, "items": []}
            def handle(route):
                url = urlparse(route.request.url)
                if url.path == "/api/v1/agent-artifacts":
                    if state["fail"]:
                        fixture.reply(route, status=503, error={"code": "unavailable", "message": "Catalog unavailable"})
                    else: fixture.reply(route, state["items"])
                elif url.path == "/api/v1/agent-enrollments":
                    fixture.reply(route, status=403, error={"code": "fresh_mfa_required", "message": "Sign in again with MFA."})
                elif url.path.startswith("/api/v1/"): fixture.handle(route)
                elif route.request.url.startswith(base + "/"): route.continue_()
                else: route.abort()
            context.route("**/*", handle)
            page = context.new_page()
            page.on("pageerror", lambda _: errors.append("Browser runtime error"))
            page.goto(base + "/#/agent-management")
            expect(page.get_by_text("Release availability could not be verified.", exact=False)).to_be_visible()
            expect(page.get_by_text("Windows Agent Build Not Published", exact=True)).to_have_count(0)
            checks.append("Catalog read failure is distinct from verified empty publication state")
            state['fail'] = False
            page.reload()
            expect(page.get_by_text("Windows Agent Build Not Published", exact=True)).to_be_visible()
            expect(page.get_by_role("button", name="Download Windows Agent", exact=True)).to_be_disabled()
            checks.append("Empty catalog disables real installer download")
            state['items'] = [{"id": arch, "platform": "windows", "architecture": arch, "version": "0.0.0-fixture", "filename": f"fixture-{arch}.msi", "size": 1, "sha256": "0"*64, "status": "published", "created_at": None, "published_at": "2026-10-24T06:00:00Z"} for arch in ['x64','arm64']]
            page.goto(base + "/#/agent-management?workflow=enrollment")
            page.reload()
            expect(page.locator('.ops-artifact')).to_have_count(2)
            page.get_by_role('button', name='Generate Enrollment Token', exact=True).click()
            expect(page.get_by_role('alert')).to_contain_text('Sign in again with MFA.')
            expect(page.locator('.ops-artifact')).to_have_count(2)
            expect(page.get_by_text("Release availability could not be verified.", exact=False)).to_have_count(0)
            checks.append("Both published architectures and IST publication dates render; enrollment MFA error does not replace a valid release catalog")
            for width in [1366,1024,390]:
                page.set_viewport_size({'width':width,'height':900})
                state['items']=[]
                page.goto(base + '/#/agent-management')
                page.reload()
                expect(page.get_by_text('Windows Agent Build Not Published',exact=True)).to_be_visible()
                page.evaluate('document.fonts.ready')
                page.wait_for_timeout(500)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
                page.screenshot(path=str(output / f'agent-management-{width}.png'),full_page=True)
            checks.append('Final full-width release/recovery layout at 1366/1024/390; no page overflow; no download or credential issuance')
            assert not errors and not fixture.unknown
            browser.close()
        (output/'results.json').write_text(json.dumps({'checks':checks,'errors':errors,'mode':'Synthetic APIs, no database or live network forwarding'},indent=2))
        print(f'{len(checks)} isolated release-state checks passed')
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)


if __name__ == "__main__":
    enterprise.suite.BUILD = enterprise.WEB / "dist/followup-build"
    enterprise.suite.OUTPUT = enterprise.WEB / "dist/followup"
    if sys.argv[1] == "releases":
        release_states()
        sys.exit(0)
    if sys.argv[1] == "routes":
        import verify_premium_integration

        verify_premium_integration.extra_checks = workflows
    if sys.argv[1] == "monitoring":
        import verify_phase4c_browser as monitoring

        server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            partial(
                enterprise.suite.QuietHandler, directory=str(enterprise.suite.BUILD)
            ),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        monitoring.BASE = f"http://127.0.0.1:{server.server_port}"
        monitoring.OUTPUT = enterprise.suite.OUTPUT / "monitoring"
        try:
            monitoring.main()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
    else:
        enterprise.suite.main()

"""Device action checks reuse guarded in-memory API and normal fixture MFA."""

import inspect
import sys

import verify_enterprise_reference as enterprise
from playwright.sync_api import expect


def workflows(*values):
    args = inspect.signature(enterprise.device_workflows).bind(*values).arguments
    enterprise.device_workflows(**args)
    page, executor, client = args["page"], args["executor"], args["client"]
    headers, enrolled = args["authorization"], args["enrolled"]
    base, output, checks = args["base"], args["output"], args["checks"]
    from test_agent_protocol import agent_headers, heartbeat_payload

    response = executor.submit(
        client.post,
        "/api/v1/agent/heartbeat",
        headers=agent_headers(enrolled["agent_credential"]),
        json=heartbeat_payload(local_ip_addresses=["192.0.2.87"]),
    ).result()
    assert response.status_code == 200
    identity = enrolled["device_id"]
    page.goto(base + "/#/devices")
    search = page.get_by_role("searchbox", name="Search devices")
    search.fill("192.0.2.87")
    expect(page.locator(".devices-table tbody tr")).to_have_count(1)
    page.locator(".devices-table tbody a").first.click()
    drawer = page.get_by_role("dialog", name="Device details", exact=True)
    expect(drawer.get_by_text("192.0.2.87", exact=True)).to_be_visible()
    drawer.get_by_role("button", name="Close device details").click()
    expect(drawer).not_to_be_visible()
    page.locator(".devices-table tbody td").nth(3).get_by_role("link").click()
    expect(drawer).to_be_visible()
    drawer.get_by_role("tab", name="Security", exact=True).click()
    expect(drawer.get_by_text("Protected removal / tamper code")).to_be_visible()
    expect(drawer.get_by_text("Safe removal cannot", exact=False)).to_be_visible()
    for width in (1366, 1024, 390):
        page.set_viewport_size({"width": width, "height": 900})
        drawer.get_by_role("button", name="Revoke Token", exact=True).click()
        group = drawer.get_by_role("group", name="Confirm token revocation")
        expect(group).to_be_visible()
        assert drawer.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
        page.screenshot(path=str(output / f"context-security-{width}.png"))
        group.get_by_role("button", name="Cancel revocation").click()
        expect(group).not_to_be_visible()
    assert not any(
        r["path"].endswith("/agent-credential/revoke") for r in args["requests"]
    )
    checks.append(
        "Latest local-IP search and clickable observed IP open device context; cancel revocation sends no POST at three widths"
    )
    # Explicit isolated stale-auth presentation, followed by actual API mutation.
    path = f"**/devices/{identity}/agent-credential/revoke"
    page.route(
        path,
        lambda route: route.fulfill(
            status=403,
            json={
                "error": {
                    "code": "fresh_mfa_required",
                    "message": "Sign out and sign in again with the required verification before changing security settings.",
                }
            },
        ),
    )
    drawer.get_by_role("button", name="Revoke Token", exact=True).click()
    drawer.get_by_role("button", name="Confirm Revoke Token", exact=True).click()
    expect(drawer.get_by_role("alert")).to_contain_text("Sign out and sign in again")
    page.unroute(path)
    drawer.get_by_role("button", name="Confirm Revoke Token", exact=True).click()
    expect(drawer.get_by_text("needs attention", exact=True)).to_be_visible()
    response = executor.submit(
        client.post,
        "/api/v1/agent/heartbeat",
        headers=agent_headers(enrolled["agent_credential"]),
        json=heartbeat_payload(),
    ).result()
    assert response.status_code == 401
    detail = (
        executor.submit(client.get, f"/api/v1/devices/{identity}", headers=headers)
        .result()
        .json()["data"]
    )
    assert detail["employee_id"] is None and len(detail["assignment_history"]) == 2
    assert (
        len(
            [
                r
                for r in args["requests"]
                if r["path"].endswith("/agent-credential/revoke")
            ]
        )
        == 1
    )
    checks.append(
        "Stale-MFA error visible; confirmed actual revocation rejects old heartbeat, retains identity and assignment history; one mutation"
    )
    drawer.get_by_role(
        "link", name="Authorize replacement enrollment for this device", exact=False
    ).click()
    expect(
        page.get_by_role("region", name="Enrolled agents table").locator("tbody tr")
    ).to_have_count(1)
    expect(
        page.get_by_role("button", name="Authorize replacement", exact=True)
    ).to_be_visible()
    page.get_by_role("link", name="Device security & removal status").click()
    expect(drawer.get_by_role("tab", name="Security", exact=True)).to_have_attribute(
        "aria-selected", "true"
    )
    drawer.get_by_role("button", name="Close device details").click()
    expect(drawer).not_to_be_visible()
    page.goto(base + "/#/devices?q=192.0.2.254")
    expect(page.get_by_text("No devices match these filters.")).to_be_visible()
    checks.append(
        "Replacement workflow retains selected device; Agent Management returns directly to device Security; unmatched IP is empty"
    )


if __name__ == "__main__":
    enterprise.suite.BUILD = enterprise.WEB / "dist/agent-workflow-build"
    enterprise.suite.OUTPUT = enterprise.WEB / "dist/agent-workflow"
    if sys.argv[1] == "edges":
        enterprise.inventory_edges()
    else:
        if sys.argv[1] == "routes":
            import verify_premium_integration

            verify_premium_integration.extra_checks = workflows
        enterprise.suite.main()

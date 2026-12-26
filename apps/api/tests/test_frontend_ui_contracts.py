from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "apps" / "web" / "src"


def read(relative: str) -> str:
    return (WEB / relative).read_text(encoding="utf-8")


def test_dashboard_drill_down_links_are_shareable_and_specific():
    source = read("components/Dashboard.tsx")
    assert "#/devices?status=online" in source
    assert "#/devices?status=offline" in source
    assert "#/employees" in source and "#/departments" in source
    assert "#/alerts?status=open" in source
    assert "Online devices" in source
    assert "Offline devices" in source
    assert "Open alerts" in source
    assert "Open {label.toLowerCase()}" not in source


def test_devices_initialize_filters_and_monitoring_gates_documented_controls():
    devices = read("components/Devices.tsx")
    dashboard = read("lib/device-dashboard.ts")
    monitoring = read("components/MonitoringPage.tsx")
    assert "function requestedView(): DeviceView" in devices
    assert "deviceViews.find((view) => view.toLowerCase() === status)" in devices
    assert "deviceMatchesView(device, view)" in devices
    assert "case 'Never Connected':" in dashboard
    assert "case 'Needs Attention':" in dashboard
    assert "return device.connectionStatus === view;" in dashboard
    assert "params.get('assignment') === 'unassigned'" in devices
    assert "setView(requestedView())" in devices
    directory = read("components/monitoring/MonitoringDirectory.tsx")
    transport = read("lib/api/monitoring.ts")
    assert "query.get('employee')" in directory
    assert "query.get('device')" in directory
    assert "Monitoring foundation disabled" in monitoring
    assert "!capabilities || !client" in monitoring
    assert "!enabled" in monitoring
    assert "Permission denied" in monitoring
    assert "X-Monitoring-Access" in transport
    assert "this.assertSession()" in transport
    assert "createObjectURL" not in transport


def test_department_employee_list_requires_explicit_employee_click():
    source = read("components/Departments.tsx")
    assert "function requestedTab(): DetailTab" in source
    assert "&section=${item}`" in source
    assert "#/employees/${encodeURIComponent" in source
    assert "?department=${encodeURIComponent(selected.id)}" in source
    assert "window.location.hash = `#/employees" not in source


def test_employee_360_section_navigation_stays_employee_scoped_without_forced_scroll():
    source = read("components/EmployeeDetail.tsx")
    routes = read("lib/routes.ts")
    app = read("App.tsx")
    # Navigation moved to shared route helpers; preserve employee, department
    # and selected endpoint context instead of requiring a local helper name.
    compact = " ".join(source.split())
    assert (
        "window.location.hash = employeeDetailHash( employeeId, next, departmentContext, selectedDevice?.id,"
        in compact
    )
    assert (
        "href={employeeDetailHash( employeeId, item.id, departmentContext, selectedDevice?.id,"
        in compact
    )
    assert "employeeModuleHash(tab, employeeId, selectedDevice?.id)" in source
    assert (
        "#/employees/${encodeURIComponent(employeeId)}/${encodeURIComponent(tab)}${query}" in routes
    )
    assert (
        "const departmentContext = employee?.department_id ?? employeeContextDepartment();"
        in compact
    )
    assert "primaryNavPage(window.location.hash)" in app
    assert "const active = id === page" in app
    assert 'aria-label="Employee sections"' in source
    assert "visibleTabs.map((item)" in source
    assert "#/live-view" not in source
    assert "#/screenshots" not in source
    assert "#/activity" not in source
    assert "#/apps-urls" not in source
    assert "window.scrollTo" not in source
    assert "panelRef.current.focus" not in source
    assert "Back to Department Employees" in source


def test_employee_360_uses_responsive_navigation_without_duplicate_desktop_controls():
    css = read("components/employee-detail.css")
    assert ".emp360__select {" in css
    assert ".emp360__nav {\n  display: grid;" in css
    assert ".emp360__select-label,\n  .emp360__select {\n    display: block;" in css
    assert ".emp360__rail nav {\n    display: none;" in css


def test_settings_transport_configuration_is_permission_gated_and_write_only():
    source = read("components/Settings.tsx")
    assert "Open Agent Management" in source
    assert "Current retention support is part of Monitoring & Privacy" in source
    # Authorized SMTP metadata is editable now; stored secrets must stay hidden.
    assert "emailConfig?.host" not in source
    assert "emailConfig?.port" not in source
    assert "emailConfig?.sender" not in source
    assert "<EmailTransportForm" in source
    assert "canConfigure={can('notification_settings:configure')}" in source
    transport = read("components/EmailTransportForm.tsx")
    assert "disabled={!canConfigure || busy || !config}" in transport
    assert "if (!canConfigure || inFlight.current" in transport
    assert "config.password" not in transport
    assert "Stored secrets are never" in source


def test_session_expiration_is_centralized_and_403_does_not_logout():
    app = read("App.tsx")
    client = read("lib/api/client.ts")
    assert "addAuthExpiredListener" in app
    assert "Session expired after inactivity" in app
    assert "}, []);" in app
    assert "response.status === 401" in client
    assert "hasAccessToken()" in client
    assert "generation === authGeneration" in client
    assert "response.status === 403" not in client


def test_primary_and_danger_actions_are_not_overridden_by_generic_styles():
    product = read("product.css")
    operations = read("components/operations.css")
    assert ".ops-panel a:not(.ops-primary) {" in product
    assert ".ops-panel a {" not in product
    assert ".ops-panel a:not(.ops-primary)," in operations
    assert ".ops-panel a," not in operations
    assert ".product-callout button:not(.ops-primary):not(.ops-danger) {" in product
    assert ".ops-dialog button:not(.ops-primary):not(.ops-danger)" in operations


def test_dashboard_failure_cannot_render_zero_counts_as_a_successful_summary():
    source = read("components/Dashboard.tsx")
    assert "useState<SummaryState>({ status: 'loading' })" in source
    assert "state.status === 'ready' ? state.summary : null" in source
    assert "Dashboard summary could not be loaded" in source
    assert "Retry summary" in source
    assert "{summary &&" in source
    assert ".catch(() => undefined)" not in source
    assert "No agents connected" not in source
    assert "Active and idle activity collection is not available yet" in source
    assert "No live activity feed" in source
    assert "Reported diagnostics describe the latest received heartbeat" in read(
        "components/DeviceDetailsDrawer.tsx"
    )


def test_settings_load_and_save_feedback_is_accessible_and_retryable():
    source = read("components/Settings.tsx")
    assert "Loading saved settings" in source
    assert "Settings could not be loaded" in source
    assert "Retry settings" in source
    assert "loadState === 'ready'" in source
    assert "mutationInFlight.current" in source
    assert "saveState.status === 'error' ? 'alert' : 'status'" in source
    assert "key={section}" in source
    assert "validSessionTimeout(timeout)" in source
    assert "timeoutSelection(saved.session_timeout_minutes)" in source


def test_settings_capabilities_do_not_claim_collection_or_deletion_is_operational(api):
    source = " ".join(read("components/Settings.tsx").split())
    assert "Email OTP and automatic alert delivery are not available in this release" in source
    assert "These switches do not start monitoring" in source
    assert "automatic deletion is not implemented" in source
    assert "monitoring collection is not implemented" in source
    assert "Email OTP can use" not in source
    # Verify the disabled authentication contract, not just explanatory copy.
    client, _ = api
    for method, path in [("GET", "status"), ("POST", "start"), ("POST", "verify")]:
        response = client.request(method, f"/api/v1/auth/email-otp/{path}")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "email_otp_disabled"


def test_mutation_controls_require_action_permissions():
    settings = read("components/Settings.tsx")
    assert "!can('organization_settings:configure')" in settings
    assert "!can('security_settings:configure')" in settings
    for component, permission in [
        ("Departments", "departments:edit"),
        ("Devices", "devices:edit"),
        ("Employees", "devices:edit"),
        ("Policies", "policies:edit"),
    ]:
        assert f"!can('{permission}')" in read(f"components/{component}.tsx")
    # Issuance moved from Administration to Employee 360. Keep its permission
    # binding and the child component's action gate under test.
    assert "canConfigure={can('agents:configure')}" in read("components/EmployeeDetail.tsx")
    endpoint = read("components/EmployeeEndpointSecurity.tsx")
    assert "{canConfigure ? (" in endpoint
    assert "item.status === 'active' && canConfigure" in endpoint
    downloads = read("components/AdministrationPage.tsx")
    assert "!can('agents:view')" in downloads
    assert "artifact.release_approved !== true" in downloads
    assert "<AgentInventory" not in downloads
    productivity = read("components/Productivity.tsx")
    assert "can('productivity:configure')" in productivity
    assert "scope !== 'organization' || isSuperAdmin" in productivity
    assert "!canConfigure" in productivity

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
WEB = ROOT / "apps" / "web" / "src"


def read(relative: str) -> str:
    return (WEB / relative).read_text()


def test_dashboard_drill_down_links_are_shareable_and_specific():
    source = read("components/Dashboard.tsx")
    assert "#/devices?status=online" in source
    assert "#/devices?status=offline" in source
    assert "#/devices?status=unassigned" in source
    assert "#/alerts?status=open" in source
    assert "View online devices" in source
    assert "View offline devices" in source
    assert "View unassigned devices" in source
    assert "View open alerts" in source
    assert "Open {label.toLowerCase()}" not in source


def test_devices_and_alerts_initialize_filters_from_url_state():
    devices = read("components/Devices.tsx")
    monitoring = read("components/MonitoringPage.tsx")
    assert "function requestedView(): View" in devices
    assert "status === 'online'" in devices
    assert "status === 'offline'" in devices
    assert "status === 'idle'" in devices
    assert "params.get('assignment') === 'unassigned'" in devices
    assert "setView(requestedView())" in devices
    assert "function requestedStatus()" in monitoring
    assert "queryValue('status', queryValue('state', 'all'))" in monitoring
    assert '<option value="open">Open</option>' in monitoring


def test_department_employee_list_requires_explicit_employee_click():
    source = read("components/Departments.tsx")
    assert "function requestedTab(): DetailTab" in source
    assert "&section=${item}`" in source
    assert "#/employees/${encodeURIComponent" in source
    assert "?department=${encodeURIComponent(selected.id)}" in source
    assert "window.location.hash = `#/employees" not in source


def test_employee_360_section_navigation_stays_employee_scoped_without_forced_scroll():
    source = read("components/EmployeeDetail.tsx")
    assert "function scopedEmployeeHash" in source
    assert "#/employees/${encodeURIComponent(employeeId)}/${tab}" in source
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
    assert "display: none;\n  width: 100%;" in css
    assert ".emp360__select-label,\n  .emp360__select {\n    display: block;" in css
    assert ".emp360__nav {\n    display: none;" in css


def test_settings_compact_sections_do_not_render_secret_configuration():
    source = read("components/Settings.tsx")
    assert "settings-capability-grid" in source
    assert "Open Agent Management" in source
    assert "Email delivery is controlled by the backend configuration" in source
    assert "Current retention support is part of Monitoring & Privacy" in source
    assert "emailConfig?.host" not in source
    assert "emailConfig?.port" not in source
    assert "emailConfig?.sender" not in source
    notifications = (
        source.split("section === 'notifications' && canSee('notifications')")[1]
        .split("section === 'retention'")[0]
        .lower()
    )
    assert "password" not in notifications


def test_session_expiration_is_centralized_and_403_does_not_logout():
    app = read("App.tsx")
    client = read("lib/api/client.ts")
    assert "addAuthExpiredListener" in app
    assert "Session expired after inactivity" in app
    assert "}, []);" in app
    assert "if (response.status === 401 && accessToken)" in client
    assert "response.status === 403" not in client

"""Local Firefox UI smoke test with an in-memory API fixture and no database.

Uses only Python stdlib, installed Firefox and geckodriver. All listeners bind
to 127.0.0.1; screenshots are written into ignored apps/web/dist/ui-qa.
"""

import base64
import json
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "apps/web/dist"
EMPLOYEE_ID = "123e4567-e89b-12d3-a456-426614174000"
DEPARTMENT_ID = "223e4567-e89b-12d3-a456-426614174000"
USER_ID = "323e4567-e89b-12d3-a456-426614174000"


def envelope(data):
    return json.dumps({"data": data}).encode()


class FixtureHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def log_message(self, format, *args):
        return

    def do_GET(self):
        route = urllib.parse.urlparse(self.path).path
        employee = {
            "id": EMPLOYEE_ID,
            "employee_code": "70192",
            "display_name": None,
            "ec_number": "EC-70192",
            "category": "L2",
            "department_id": DEPARTMENT_ID,
            "department_name": "Fixture Tech Infra",
            "status": "active",
            "device_ids": [],
            "device_hostnames": [],
        }
        detail = {
            **employee,
            "department_status": "active",
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
            "assignment": None,
            "devices": [],
        }
        data = {
            "/api/v1/auth/me": {
                "id": USER_ID,
                "username": "fixture-admin",
                "display_name": "Fixture Administrator",
                "email": None,
                "email_verified_at": None,
                "is_super_admin": True,
                "roles": ["Super Admin"],
                "permissions": [],
                "account_status": "active",
                "password_change_required": False,
                "two_factor_required": False,
                "two_factor_method": None,
            },
            "/api/v1/auth/session": {"timeout_seconds": 900, "remaining_seconds": 900},
            "/api/v1/public/organization": {
                "name": "LingaaSys360",
                "contact_email": None,
                "timezone": "Asia/Kolkata",
                "logo_url": None,
                "logo_content_type": None,
                "updated_at": "2026-01-01T00:00:00Z",
            },
            "/api/v1/departments": [
                {
                    "id": DEPARTMENT_ID,
                    "name": "Fixture Tech Infra",
                    "code": "TI",
                    "description": "Browser-only fixture",
                    "manager_name": "Fixture Manager",
                    "status": "active",
                    "employee_count": 1,
                }
            ],
            "/api/v1/employees": [employee],
            f"/api/v1/employees/id/{EMPLOYEE_ID}": detail,
            f"/api/v1/employees/id/{EMPLOYEE_ID}/devices": [],
            "/api/v1/employee-categories": [
                "Employee",
                "L1",
                "L2",
                "L3",
                "Manager",
                "HR",
            ],
            "/api/v1/devices": [],
            "/api/v1/agent-artifacts": [],
            "/api/v1/monitoring/summary": {
                "managed_devices": 0,
                "online_devices": 0,
                "offline_devices": 0,
                "stale_devices": 0,
                "never_connected_devices": 0,
                "open_alerts": 0,
                "usage_observations": 0,
                "telemetry_available": False,
                "agent_collection": "not_implemented",
            },
            "/api/v1/search": [],
        }
        if route.startswith("/api/v1/monitoring/employees/") and route.endswith(
            "/activity"
        ):
            data[route] = {
                "employee_id": EMPLOYEE_ID,
                "date": "2026-01-01",
                "intervals": [],
            }
        if route.startswith("/api/v1/"):
            content = envelope(data.get(route, []))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        if (
            route == "/"
            or route.startswith("/assets/")
            or (DIST / route.lstrip("/")).is_file()
        ):
            return super().do_GET()
        self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path == "/api/v1/auth/activity":
            content = envelope({"timeout_seconds": 900, "remaining_seconds": 900})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return
        self.send_error(404)


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def request(base, path, method="GET", body=None, timeout=15):
    payload = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        base + path,
        data=payload,
        method=method,
        headers={"Content-Type": "application/json"} if payload else {},
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)["value"]


def wait_until(check, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            value = check()
        except (urllib.error.URLError, TimeoutError):
            value = None
        if value:
            return value
        time.sleep(0.15)
    raise AssertionError("Browser UI did not reach the expected state")


def main():
    if not (DIST / "index.html").is_file():
        raise RuntimeError("Build the frontend before browser verification")
    output = DIST / "ui-qa"
    output.mkdir(exist_ok=True)
    http = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    thread = threading.Thread(target=http.serve_forever, daemon=True)
    thread.start()
    driver_port = port()
    driver = subprocess.Popen(
        ["geckodriver", "--host", "127.0.0.1", "--port", str(driver_port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    driver_url = f"http://127.0.0.1:{driver_port}"
    session_id = None
    checks = 0
    try:
        wait_until(lambda: request(driver_url, "/status", timeout=1), 10)
        session = request(
            driver_url,
            "/session",
            "POST",
            {
                "capabilities": {
                    "alwaysMatch": {
                        "browserName": "firefox",
                        "moz:firefoxOptions": {
                            "args": ["-headless"],
                            "prefs": {
                                "app.update.enabled": False,
                                "datareporting.healthreport.uploadEnabled": False,
                                "toolkit.telemetry.enabled": False,
                                "browser.safebrowsing.malware.enabled": False,
                            },
                        },
                    }
                }
            },
            timeout=30,
        )
        session_id = session["sessionId"]
        base = f"/session/{session_id}"

        def execute(script):
            return request(
                driver_url,
                base + "/execute/sync",
                "POST",
                {"script": script, "args": []},
            )

        def navigate(hash_value, expected):
            request(
                driver_url,
                base + "/url",
                "POST",
                {"url": f"http://127.0.0.1:{http.server_port}/{hash_value}"},
            )
            return wait_until(
                lambda: (
                    execute(
                        "return document.querySelector('main h1')?.textContent?.trim() || null"
                    )
                    == expected
                )
            )

        def viewport(width, height):
            request(
                driver_url,
                base + "/window/rect",
                "POST",
                {"width": width, "height": height},
            )

        def screenshot(name):
            encoded = request(driver_url, base + "/screenshot")
            (output / name).write_bytes(base64.b64decode(encoded))

        viewport(1440, 900)
        assert navigate("#/employees", "Employees")
        wait_until(
            lambda: execute(
                "return document.querySelector('main')?.textContent?.includes('70192')"
            )
        )
        assert execute("return !!document.querySelector('.sidebar__brand') && !document.querySelector('.sidebar-signature')")
        checks += 2
        assert navigate(f"#/employees/{EMPLOYEE_ID}/overview", "70192")
        assert (
            execute(
                "return document.querySelector('.nav-link[aria-current=page]')?.getAttribute('href')"
            )
            == "#/employees"
        )
        assert execute(
            "return document.querySelector('.emp360__main')?.textContent?.includes('Assign an endpoint before monitoring can begin')"
        )
        assert execute(
            "const heading=document.querySelector('.emp360__top h1'); return document.activeElement===heading && getComputedStyle(heading).outlineStyle==='none' && getComputedStyle(heading).textDecorationLine.includes('underline')"
        )
        checks += 4
        screenshot("employee-desktop.png")
        visible = execute(
            "const r=document.querySelector('.sidebar__brand').getBoundingClientRect(); return r.bottom<=innerHeight && r.top>=0"
        )
        assert visible
        checks += 1
        execute("document.querySelector('.sidebar-pin')?.click(); return true")
        wait_until(lambda: execute("return document.querySelector('.product-shell--pinned') !== null"))
        time.sleep(0.35)
        screenshot("employee-desktop-expanded.png")
        checks += 1
        sidebar_routes = execute(
            "return [...document.querySelectorAll('.sidebar__nav a')].map(link => link.getAttribute('href'))"
        )
        for route in sidebar_routes:
            request(
                driver_url,
                base + "/url",
                "POST",
                {"url": f"http://127.0.0.1:{http.server_port}/{route}"},
            )
            wait_until(
                lambda current_route=route: (
                    execute(
                        "return document.querySelector('.nav-link[aria-current=page]')?.getAttribute('href')"
                    )
                    == current_route
                    and execute("return !!document.querySelector('main h1')")
                )
            )
            checks += 1
        assert navigate("#/employees", "Employees")
        wait_until(
            lambda: execute(
                "return !![...document.querySelectorAll('button')].find(button => button.textContent?.trim() === 'Add Employee')"
            )
        )
        execute(
            "[...document.querySelectorAll('button')].find(button => button.textContent?.trim() === 'Add Employee').click(); return true"
        )
        wait_until(
            lambda: execute(
                "return !!document.querySelector('dialog[aria-label=\"Create Employee\"][open]')"
            )
        )
        assert execute(
            "return document.querySelector('dialog[aria-label=\"Create Employee\"]')?.textContent?.includes('Display Name')"
        )
        assert execute(
            "return [...document.querySelectorAll('dialog[aria-label=\"Create Employee\"] option')].some(option => option.value === 'L2')"
        )
        execute(
            "[...document.querySelectorAll('dialog[aria-label=\"Create Employee\"] button')].find(button => button.textContent?.trim() === 'Create Employee').click(); return true"
        )
        wait_until(
            lambda: execute(
                "return document.querySelector('dialog[aria-label=\"Create Employee\"] [role=alert]')?.textContent?.includes('Enter an Employee ID')"
            )
        )
        checks += 4
        assert navigate("#/departments", "Departments")
        execute(
            f"document.querySelector('a[href=\"#/departments?department={DEPARTMENT_ID}\"]')?.click(); return true"
        )
        wait_until(
            lambda: (
                execute("return document.querySelector('main h1')?.textContent?.trim()")
                == "Fixture Tech Infra"
            )
        )
        execute(
            "[...document.querySelectorAll('button')].find(button => button.textContent?.trim() === 'Employees')?.click(); return true"
        )
        wait_until(
            lambda: execute(
                f"return !!document.querySelector('a.org-dept__employee-card[href*=\"{EMPLOYEE_ID}\"]')"
            )
        )
        execute(
            f"document.querySelector('a.org-dept__employee-card[href*=\"{EMPLOYEE_ID}\"]')?.click(); return true"
        )
        wait_until(
            lambda: execute(
                "return document.querySelector('.emp360__top h1')?.textContent?.trim()==='70192'"
            )
        )
        screenshot("department-employee-desktop.png")
        assert execute(f"return location.hash.includes('/employees/{EMPLOYEE_ID}')")
        assert execute(f"return location.hash.includes('department={DEPARTMENT_ID}')")
        request(driver_url, base + "/refresh", "POST", {})
        wait_until(
            lambda: execute(
                "return document.querySelector('.emp360__top h1')?.textContent?.trim()==='70192'"
            )
        )
        execute(
            "document.querySelector('.emp360__back')?.click(); return true"
        )
        wait_until(
            lambda: (
                execute("return location.hash.includes('section=employees')")
                and execute("return document.querySelector('main h1')?.textContent?.trim()")
                == "Fixture Tech Infra"
            )
        )
        execute("history.back(); return true")
        wait_until(
            lambda: execute("return document.querySelector('.emp360__top h1')?.textContent?.trim()==='70192'")
        )
        execute("history.forward(); return true")
        wait_until(
            lambda: (
                execute("return location.hash.includes('section=employees')")
                and execute("return document.querySelector('main h1')?.textContent?.trim()")
                == "Fixture Tech Infra"
            )
        )
        checks += 9
        assert navigate("#/devices", "Devices")
        assert (
            execute(
                "return document.querySelector('.nav-link[aria-current=page]')?.getAttribute('href')"
            )
            == "#/devices"
        )
        checks += 2
        screenshot("devices-desktop.png")
        assert navigate("#/agent-management", "Agent Management")
        assert execute(
            "return document.querySelector('#agent-management-readiness')?.textContent==='Management readiness' && document.querySelector('main')?.textContent?.includes('Device-specific maintenance or uninstall request with MFA')"
        )
        assert execute(
            "return ![...document.querySelectorAll('main button:not([disabled])')].some(button => /uninstall|maintenance|tamper|update/i.test(button.textContent))"
        )
        checks += 3
        assert navigate(f"#/employees/{EMPLOYEE_ID}/activity", "70192")
        assert (
            execute(
                "return document.querySelector('.nav-link[aria-current=page]')?.getAttribute('href')"
            )
            == "#/employees"
        )
        checks += 2
        request(driver_url, base + "/refresh", "POST", {})
        wait_until(
            lambda: execute(
                "return document.querySelector('main h1')?.textContent?.trim()==='70192'"
            )
        )
        checks += 1
        viewport(820, 960)
        assert navigate(f"#/employees/{EMPLOYEE_ID}/overview", "70192")
        assert execute(
            "const heading=document.querySelector('.emp360__top h1'); return document.activeElement===heading && heading.getBoundingClientRect().top>=document.querySelector('.topbar').getBoundingClientRect().bottom"
        )
        screenshot("employee-tablet.png")
        checks += 2
        viewport(390, 844)
        assert navigate(
            f"#/departments?department={DEPARTMENT_ID}&section=employees",
            "Fixture Tech Infra",
        )
        assert execute(
            "return getComputedStyle(document.querySelector('.org-dept__employee-grid')).display !== 'none'"
        )
        execute("document.querySelector('.org-dept__employee-grid')?.scrollIntoView(); return true")
        screenshot("department-employee-mobile.png")
        assert navigate(f"#/employees/{EMPLOYEE_ID}/overview", "70192")
        assert execute(
            "const heading=document.querySelector('.emp360__top h1'); return document.activeElement===heading && heading.getBoundingClientRect().top>=document.querySelector('.topbar').getBoundingClientRect().bottom"
        )
        execute("document.querySelector('.menu-button')?.click(); return true")
        wait_until(
            lambda: execute(
                "return document.querySelector('.sidebar')?.classList.contains('sidebar--open')"
            )
        )
        time.sleep(0.4)
        assert execute("return !!document.querySelector('.sidebar__brand') && !document.querySelector('.sidebar-signature')")
        screenshot("employee-mobile.png")
        checks += 5
        print(
            json.dumps(
                {
                    "browser": "Firefox headless",
                    "checks_passed": checks,
                    "checks_failed": 0,
                    "screenshots": [str(path) for path in sorted(output.glob("*.png"))],
                }
            )
        )
    finally:
        if session_id:
            try:
                request(driver_url, f"/session/{session_id}", "DELETE")
            except (urllib.error.URLError, TimeoutError, OSError):
                print("Browser session cleanup unavailable; terminating local driver")
        driver.terminate()
        try:
            driver.wait(timeout=5)
        except subprocess.TimeoutExpired:
            driver.kill()
        http.shutdown()
        http.server_close()


if __name__ == "__main__":
    main()

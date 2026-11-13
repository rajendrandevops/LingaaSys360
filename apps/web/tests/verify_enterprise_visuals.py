"""Focused native Chrome visuals. All API traffic uses synthetic fixtures."""

import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect, sync_playwright
from verify_phase4c_browser import BASE, DEP, DEV, EMP, Fixtures

OUTPUT = Path(__file__).resolve().parents[1] / "dist/enterprise-visuals"


class VisualFixtures(Fixtures):
    def __init__(self):
        super().__init__()
        self.signed_in = False
        self.assignments = []

    def handle(self, route):
        path = urlparse(route.request.url).path.removeprefix("/api/v1")
        if path == "/auth/me" and not self.signed_in:
            self.reply(
                route,
                status=401,
                error={"code": "unauthenticated", "message": "Sign in required"},
            )
        elif path == f"/devices/{DEV}/assignment" and route.request.method == "PUT":
            assert route.request.post_data_json == {"employee_id": EMP}
            self.assignments.append("one synthetic UUID assignment")
            self.reply(route, self.device)
        elif path == "/governance/reports":
            query = parse_qs(urlparse(route.request.url).query)
            if query.get("format") == ["csv_data"]:
                self.reply(
                    route,
                    {
                        "csv": "hostname\nfixture-workstation\n",
                        "filename": "fixture-inventory.csv",
                    },
                )
            else:
                self.reply(
                    route,
                    {
                        "items": [],
                        "columns": ["hostname"],
                        "total": 0,
                        "page": 1,
                        "page_size": 20,
                    },
                )
        else:
            super().handle(route)


def main():
    phase = "before" if "--before" in sys.argv else "after"
    folder = OUTPUT / phase
    folder.mkdir(parents=True, exist_ok=True)
    fixtures = VisualFixtures()
    errors = []
    console_errors = []
    checks = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            viewport={"width": 1366, "height": 900},
            device_scale_factor=1,
            service_workers="block",
            reduced_motion="reduce",
        )
        context.route("**/*", fixtures.handle)
        page = context.new_page()
        page.on("pageerror", lambda _: errors.append("Runtime exception"))
        page.on(
            "console",
            lambda message: (
                console_errors.append(message.text)
                if message.type == "error" and "401 (Unauthorized)" not in message.text
                else None
            ),
        )
        page.set_default_timeout(10000)

        def capture(name):
            if name.startswith("login"):
                page.locator(".auth-building img").evaluate("img => img.decode()")
                page.locator(".auth-card .brand-logo img").evaluate(
                    "img => img.decode()"
                )
                assert page.locator(".auth-card").evaluate(
                    "el => getComputedStyle(el).backgroundImage.includes('255, 255, 255')"
                )
            page.screenshot(
                path=str(folder / f"{name}.png"),
                full_page=not name.startswith(("assignment-", "sidebar-")),
            )
            fits = page.evaluate(
                "document.documentElement.scrollWidth <= innerWidth + 1"
            )
            checks.append({"screen": name, "no_horizontal_overflow": fits})
            if phase == "after":
                assert fits, name
                for selector in (".nav-link--active", ".auth-card .ops-primary"):
                    action = page.locator(selector).first
                    if action.count() and action.is_visible():
                        ratios = action.evaluate(r"""el => {
                            const style = getComputedStyle(el);
                            const rgb = text => text.match(/[\d.]+/g).slice(0, 3).map(Number);
                            const luminance = color => rgb(color).map(n => n / 255)
                                .map(n => n <= .04045 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4)
                                .reduce((sum, n, i) => sum + n * [.2126, .7152, .0722][i], 0);
                            const foreground = luminance(style.color);
                            return (style.backgroundImage.match(/rgb\([^)]+\)/g) || [style.backgroundColor])
                                .map(color => luminance(color))
                                .map(background => (Math.max(foreground, background) + .05)
                                    / (Math.min(foreground, background) + .05));
                        }""")
                        assert min(ratios) >= 4.5, (name, selector, ratios)

        for width in (1366, 1024, 390):
            page.set_viewport_size({"width": width, "height": 900})
            fixtures.signed_in = False
            page.goto(BASE + "/#/login")
            expect(
                page.get_by_role("heading", name="Sign in to your account", exact=True)
            ).to_be_visible()
            expect(page.get_by_label("Username or email", exact=True)).to_be_focused()
            page.keyboard.press("Tab")
            expect(page.get_by_label("Password", exact=True)).to_be_focused()
            assert (
                page.locator(".auth-card").evaluate(
                    "el => getComputedStyle(el).animationName"
                )
                == "none"
            )
            capture(f"login-{width}")
            fixtures.signed_in = True
            page.goto(BASE + "/#/dashboard")
            expect(page.locator(".ops-metrics--dashboard")).to_be_visible()
            capture(f"dashboard-{width}")
            if width > 800:
                page.locator(".sidebar").hover()
            else:
                page.get_by_role("button", name="Open menu", exact=True).click()
            page.wait_for_timeout(350)
            capture(f"sidebar-{width}")
            page.goto(BASE + "/#/devices")
            expect(
                page.get_by_role("heading", name="Devices", exact=True)
            ).to_be_visible()
            page.locator(".devices-table").get_by_role(
                "button", name="Manage", exact=True
            ).first.click()
            dialog = page.get_by_role("dialog", name="Assign Managed Device")
            expect(dialog).to_be_visible()
            dialog.get_by_label("Department *", exact=True).select_option(DEP)
            # Regression: reselecting the current department must not erase its employees.
            dialog.get_by_label("Department *", exact=True).select_option(DEP)
            dialog.get_by_label("Search Employee ID or name", exact=True).fill(
                "FIX-001"
            )
            dialog.get_by_label("Employee *", exact=True).select_option(EMP)
            expect(
                dialog.get_by_role("button", name="Update Assignment", exact=True)
            ).to_be_disabled()
            dialog.get_by_role("checkbox").check()
            expect(
                dialog.get_by_role("button", name="Update Assignment", exact=True)
            ).to_be_enabled()
            capture(f"assignment-{width}")
            if phase == "after":
                assert dialog.evaluate("(el) => el.scrollWidth <= el.clientWidth + 1")
                assert dialog.locator(".device-assignment-body").evaluate(
                    "(el) => el.scrollWidth <= el.clientWidth + 1"
                )
                if width == 390:
                    dialog.get_by_role(
                        "button", name="Update Assignment", exact=True
                    ).click()
                    expect(dialog).not_to_be_visible()
                    assert len(fixtures.assignments) == 1
            page.keyboard.press("Escape")
        if phase == "after":
            page.set_viewport_size({"width": 1366, "height": 900})
            page.goto(BASE + "/#/reports")
            expect(
                page.get_by_role("button", name="Export PDF (unavailable)", exact=True)
            ).to_be_disabled()
            with page.expect_download() as download:
                page.get_by_role(
                    "button", name="Export filtered CSV", exact=True
                ).click()
            assert download.value.suggested_filename == "fixture-inventory.csv"
            download.value.save_as(folder / "fixture-inventory.csv")
            assert "fixture-workstation" in (
                folder / "fixture-inventory.csv"
            ).read_text(encoding="utf-8-sig")
            capture("reports-1366")
            page.goto(BASE + "/#/settings")
            expect(page.get_by_label("Organization Name", exact=True)).to_be_visible()
            expect(
                page.get_by_role("button", name="Branding", exact=True)
            ).to_have_count(0)
            expect(page.get_by_label("Brand color", exact=True)).to_have_count(0)
            capture("settings-1366")
            for route in ("dashboard", "login"):
                fixtures.signed_in = route != "login"
                page.goto(BASE + "/#/" + route)
                page.evaluate("localStorage.setItem('lingaasys-theme','dark')")
                page.reload()
                expect(
                    page.get_by_role(
                        "heading",
                        name="Dashboard"
                        if route == "dashboard"
                        else "Sign in to your account",
                        exact=True,
                    )
                ).to_be_visible()
                capture(route + "-dark-1366")
        assert not fixtures.unknown, fixtures.unknown
        assert not errors, errors
        assert not console_errors, console_errors
        browser.close()
    (folder / "results.json").write_text(
        json.dumps(
            {
                "checks": checks,
                "assignment_requests": len(fixtures.assignments),
                "runtime_errors": errors,
                "console_errors": console_errors,
                "expected_console_responses": "401 on unauthenticated fixture only",
                "unhandled_requests": fixtures.unknown,
                "mode": "synthetic API fixtures; no live API forwarding; no credentials submitted",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(
        f"{len(checks)} {phase} layout captures; no runtime errors or live API forwarding"
    )


if __name__ == "__main__":
    main()

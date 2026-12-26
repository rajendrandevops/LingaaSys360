"""Actual Vite assets + real in-memory API; synthetic image/actor bridge only.

No live backend/cookie transport, operational branding, stored credentials or
PostgreSQL. Browser uploads are forwarded unchanged to the ASGI multipart parser.
"""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "apps/api"), str(ROOT / "apps/api/tests")]

import conftest as backend
from playwright.sync_api import expect, sync_playwright
from test_agent_protocol import create_role_user, login_headers
from test_logo_validation import PUBLIC, image_bytes, snapshot

ORIGIN = "https://logo-layout.test"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--build", type=Path, required=True)
    args = parser.parse_args()
    out, build = args.output.resolve(), args.build.resolve()
    assert ROOT not in out.parents and ROOT not in build.parents
    assert (build / "index.html").is_file()
    out.mkdir(parents=True, exist_ok=False)
    checks, observations, errors, blocked = [], [], [], []

    def check(name, value):
        checks.append({"check": name, "passed": bool(value)})
        assert value, name

    with ThreadPoolExecutor(max_workers=1) as worker:

        def setup():
            generator = backend.api.__wrapped__()
            api = next(generator)
            client, sessions, root_headers = backend.authenticated.__wrapped__(api)
            initial = client.post(
                "/api/v1/settings/organization/logo",
                headers=root_headers,
                files={"image": ("initial.png", image_bytes(), "image/png")},
            )
            assert initial.status_code == 200
            with sessions() as db:
                create_role_user(
                    db,
                    username="synthetic-logo-reader",
                    keys={"organization_settings:view"},
                )
            reader = login_headers(client, "synthetic-logo-reader")
            return generator, client, sessions, root_headers, reader

        generator, client, sessions, root_headers, reader = worker.submit(
            setup
        ).result()
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(
                    channel="chrome", headless=True, args=["--disable-gpu"]
                )
                for theme, width in [
                    ("light", 1440),
                    ("dark", 1440),
                    ("light", 320),
                    ("dark", 390),
                ]:
                    context = browser.new_context(
                        viewport={"width": width, "height": 1000},
                        service_workers="block",
                        device_scale_factor=1,
                    )
                    context.add_init_script(
                        "localStorage.setItem('lingaasys-theme',"
                        + json.dumps(theme)
                        + ");"
                    )
                    pending = []
                    hold = [False]

                    def respond(route, headers=root_headers):
                        request = route.request
                        method, url, content = (
                            request.method,
                            request.url,
                            request.post_data_buffer,
                        )
                        path = urlparse(url).path
                        forwarded = {
                            k: v
                            for k, v in request.headers.items()
                            if k in {"content-type", "origin", "x-lingaasys-request"}
                        }
                        forwarded.update(headers)

                        def api_call():
                            response = client.request(
                                method,
                                path
                                + (
                                    "?" + urlparse(url).query
                                    if urlparse(url).query
                                    else ""
                                ),
                                headers=forwarded,
                                content=content,
                            )
                            return (
                                response.status_code,
                                dict(response.headers),
                                response.content,
                            )

                        status, response_headers, body = worker.submit(
                            api_call
                        ).result()
                        observations.append(
                            {"method": method, "path": path, "status": status}
                        )
                        route.fulfill(
                            status=status, headers=response_headers, body=body
                        )

                    def intercept(
                        route, *, hold=hold, pending=pending, respond=respond
                    ):
                        if not route.request.url.startswith(ORIGIN + "/"):
                            blocked.append(route.request.resource_type)
                            route.abort()
                            return
                        path = urlparse(route.request.url).path
                        if path.startswith("/api/v1/"):
                            if (
                                hold[0]
                                and path == "/api/v1/settings/organization/logo"
                                and route.request.method == "POST"
                            ):
                                pending.append(route)
                            else:
                                respond(route)
                            return
                        file = (
                            build / (unquote(path).lstrip("/") or "index.html")
                        ).resolve()
                        if not file.is_relative_to(build) or not file.is_file():
                            blocked.append(path)
                            route.abort()
                        else:
                            route.fulfill(path=file)

                    context.route("**/*", intercept)
                    page = context.new_page()
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(ORIGIN + "/#/settings?section=organization")
                    form = page.get_by_role(
                        "form", name="Organization logo", exact=True
                    )
                    file = form.get_by_label("Logo file", exact=True)
                    expect(file).to_be_enabled()
                    preview = form.get_by_alt_text("Current saved organization logo")
                    expect(preview).to_be_visible()
                    before_src = preview.get_attribute("src")
                    before = worker.submit(snapshot, sessions).result()
                    file.focus()
                    check(
                        f"{theme}-{width} labelled keyboard input",
                        file.evaluate(
                            "e=>document.activeElement===e && e.getAttribute('aria-describedby')==='organization-logo-help'"
                        ),
                    )
                    file.set_input_files(
                        {
                            "name": "invalid.png",
                            "mimeType": "image/png",
                            "buffer": b"\x89PNG\r\n\x1a\nBROKEN",
                        }
                    )
                    hold[0] = True
                    form.get_by_role("button", name="Upload logo", exact=True).click()
                    expect(form.get_by_role("status")).to_contain_text(
                        "Uploading and validating"
                    )
                    expect(file).to_be_disabled()
                    check(
                        f"{theme}-{width} indeterminate busy",
                        form.get_attribute("aria-busy") == "true",
                    )
                    form.dispatch_event("submit")
                    page.wait_for_timeout(100)
                    check(f"{theme}-{width} duplicate submit denied", len(pending) == 1)
                    hold[0] = False
                    respond(pending.pop())
                    expect(form.get_by_role("alert")).to_be_visible()
                    expect(
                        form.get_by_text("Logo uploaded and validated.", exact=True)
                    ).to_have_count(0)
                    check(
                        f"{theme}-{width} failed upload preserves preview",
                        preview.get_attribute("src") == before_src,
                    )
                    check(
                        f"{theme}-{width} failed upload preserves persistence",
                        worker.submit(snapshot, sessions).result() == before,
                    )
                    file.set_input_files(
                        {
                            "name": "valid.jpg",
                            "mimeType": "image/jpeg",
                            "buffer": image_bytes("JPEG", metadata=True),
                        }
                    )
                    form.get_by_role("button", name="Upload logo", exact=True).click()
                    expect(
                        form.get_by_text("Logo uploaded and validated.", exact=True)
                    ).to_be_visible()
                    expect(preview).not_to_have_attribute("src", before_src)
                    page.wait_for_function(
                        "document.querySelector('.organization-logo-preview img').naturalWidth===24"
                    )
                    check(
                        f"{theme}-{width} success is persisted normalized PNG",
                        worker.submit(
                            lambda: client.get(PUBLIC).headers["content-type"]
                        ).result()
                        == "image/png",
                    )
                    check(
                        f"{theme}-{width} document fits",
                        page.evaluate(
                            "document.documentElement.scrollWidth<=innerWidth"
                        ),
                    )
                    page.evaluate("async()=>{await document.fonts.ready}")
                    page.evaluate("scrollTo(0,0)")
                    page.screenshot(
                        path=str(out / f"logo-{theme}-{width}.png"),
                        full_page=True,
                        animations="disabled",
                    )
                    context.close()

                # A fresh context uses a real synthetic non-root session with view-only permission.
                context = browser.new_context(service_workers="block")

                def reader_route(route):
                    path = urlparse(route.request.url).path
                    if not route.request.url.startswith(ORIGIN + "/"):
                        route.abort()
                    elif path.startswith("/api/v1/"):
                        respond(route, reader)
                    else:
                        file = (
                            build / (unquote(path).lstrip("/") or "index.html")
                        ).resolve()
                        if file.is_relative_to(build) and file.is_file():
                            route.fulfill(path=file)
                        else:
                            route.abort()

                context.route("**/*", reader_route)
                page = context.new_page()
                page.goto(ORIGIN + "/#/settings?section=organization")
                form = page.get_by_role("form", name="Organization logo", exact=True)
                expect(form).to_be_visible()
                expect(form.get_by_label("Logo file", exact=True)).to_have_count(0)
                check(
                    "view-only upload absent",
                    form.get_by_role("button", name="Upload logo", exact=True).count()
                    == 0,
                )
                context.close()
                browser.close()
            check("no unexpected page errors", not errors)
            check("no unexpected native network", not blocked)
        finally:
            worker.submit(generator.close).result()
    (out / "results.json").write_text(
        json.dumps(
            {
                "checks": checks,
                "observations": observations,
                "errors": errors,
                "unexpected_network": blocked,
                "synthetic_api_identity": True,
                "actual_multipart_and_decoder": True,
                "real_tls_or_cookie_transport": False,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"{len(checks)} actual UI/API logo checks passed")


if __name__ == "__main__":
    main()

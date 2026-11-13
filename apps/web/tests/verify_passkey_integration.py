"""Native Chrome authenticator -> actual cryptographic verification -> memory DB."""

# Bootstrap isolation and import paths before importing any backend modules.
# ruff: noqa: I001
from verify_premium_integration import ROOT, backend_fixtures

import json
import secrets
import ssl
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from app.core.config import get_settings
from app.domains.auth import service
from auth_helpers import finish_fixture_mfa
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from playwright.sync_api import expect, sync_playwright
from verify_branding_correction import QuietHandler

OUTPUT = ROOT / "apps/web/dist/four-groups/passkeys"
BUILD = ROOT / "apps/web/dist/four-groups-build"


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(UTC) - timedelta(minutes=1))
        .not_valid_after(datetime.now(UTC) + timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    # Certificate is disposable fixture material, unrelated to deployment TLS.
    (OUTPUT / "fixture.key").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    (OUTPUT / "fixture.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(QuietHandler, directory=str(BUILD))
    )
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(OUTPUT / "fixture.crt", OUTPUT / "fixture.key")
    # Loaded into this disposable TLS context; retain no fixture private key.
    (OUTPUT / "fixture.key").unlink()
    (OUTPUT / "fixture.crt").unlink()
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"https://localhost:{server.server_port}"
    fixture = backend_fixtures.api.__wrapped__()
    client, _sessions = next(fixture)
    cfg = get_settings()
    cfg.webauthn_enabled = True
    cfg.webauthn_origin = base
    cfg.allowed_origins = [base]
    password = secrets.token_urlsafe(32) + "!aA7"
    assert (
        client.post(
            "/api/v1/bootstrap",
            json={
                "username": "browser-fixture",
                "display_name": "Isolated Browser Fixture",
                "password": password,
                "confirm_password": password,
            },
        ).status_code
        == 201
    )
    login = finish_fixture_mfa(
        client,
        client.post(
            "/api/v1/auth/login",
            json={"username": "browser-fixture", "password": password},
        ),
    )
    authorization = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    checks = []
    errors = []
    setup = {}
    try:
        with ThreadPoolExecutor(max_workers=1) as executor, sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(
                ignore_https_errors=True,
                viewport={"width": 1366, "height": 900},
                service_workers="block",
                accept_downloads=True,
            )
            page = context.new_page()
            page.set_default_timeout(15000)
            cdp = context.new_cdp_session(page)
            cdp.send("WebAuthn.enable")
            cdp.send(
                "WebAuthn.addVirtualAuthenticator",
                {
                    "options": {
                        "protocol": "ctap2",
                        "transport": "internal",
                        "hasResidentKey": True,
                        "hasUserVerification": True,
                        "isUserVerified": True,
                        "automaticPresenceSimulation": True,
                    }
                },
            )
            page.on("pageerror", lambda _: errors.append("Runtime error"))

            def route_api(route):
                nonlocal authorization
                request = route.request
                parsed = urlparse(request.url)
                if not parsed.path.startswith("/api/v1/"):
                    if request.url.startswith(base + "/"):
                        route.continue_()
                    else:
                        route.abort()
                    return
                headers = {
                    **authorization,
                    "Origin": base,
                    "X-LingaaSys-Request": "browser",
                }
                if "content-type" in request.headers:
                    headers["content-type"] = request.headers["content-type"]
                response = executor.submit(
                    client.request,
                    request.method,
                    parsed.path + ("?" + parsed.query if parsed.query else ""),
                    headers=headers,
                    content=request.post_data_buffer,
                ).result(timeout=30)
                if response.status_code == 200:
                    data = response.json().get("data", {})
                    if isinstance(data, dict) and data.get("access_token"):
                        authorization = {
                            "Authorization": "Bearer " + data["access_token"]
                        }
                    if parsed.path.endswith("/webauthn/registration/verify"):
                        authorization = {}
                    if parsed.path.endswith("/totp/start"):
                        setup.update(data)
                    if parsed.path == "/api/v1/auth/totp/verify":
                        client.fixture_recovery_codes = data["recovery_codes"]
                if parsed.path.endswith("/auth/logout"):
                    authorization = {}
                route.fulfill(
                    status=response.status_code,
                    headers=dict(response.headers),
                    body=response.content,
                )

            context.route("**/*", route_api)
            page.goto(base + "/#/settings?section=security")
            page.get_by_role("button", name="Replace authenticator", exact=True).click()
            page.get_by_role("button", name="Cancel Setup", exact=True).click()
            expect(
                page.get_by_role(
                    "heading", name="Current method: Authenticator App", exact=True
                )
            ).to_be_visible()
            assert (
                executor.submit(
                    client.get, "/api/v1/auth/totp/status", headers=authorization
                )
                .result(timeout=30)
                .json()["data"]["status"]
                == "enabled"
            )
            checks.append(
                "Cancel TOTP replacement retains enabled current method in UI and backend"
            )
            page.get_by_role("button", name="Replace authenticator", exact=True).click()
            expect(page.get_by_label("6-digit code", exact=True)).to_be_visible()
            secret = parse_qs(urlparse(setup["otpauth_uri"]).query)["secret"][0]
            page.get_by_label("6-digit code", exact=True).fill(
                service._totp_code(secret, int(service.time.time()) // 30)
            )
            page.get_by_role("button", name="Verify and Enable", exact=True).click()
            expect(
                page.get_by_role("heading", name="Recovery codes", exact=True)
            ).to_be_visible()
            expect(
                page.get_by_role(
                    "heading", name="Current method: Authenticator App", exact=True
                )
            ).to_be_visible()
            checks.append(
                "Settings verifies a replacement TOTP against the real backend and presents new recovery codes"
            )
            page.goto(base + "/#/account?section=security")
            expect(
                page.get_by_role(
                    "heading",
                    name="Alternative method: Passkey / Security Key",
                    exact=True,
                )
            ).to_be_visible()
            page.get_by_label("Current authenticator or unused recovery code").fill(
                client.fixture_recovery_codes.pop()
            )
            page.get_by_role("button", name="Switch to passkey", exact=True).click()
            expect(
                page.get_by_role(
                    "heading", name="Save your new recovery codes privately"
                )
            ).to_be_visible()
            with page.expect_download() as download:
                page.get_by_role("button", name="Download recovery codes").click()
            assert (
                download.value.suggested_filename == "lingaasys360-recovery-codes.txt"
            )
            checks.append(
                "Native Chrome registration, actual backend verification, recovery download"
            )
            expect(page.locator(".workspace")).to_have_count(0)
            # Cross the former 15-second session-poll boundary. The receipt is
            # signed-out UI, not an exception to expiry/revocation enforcement.
            page.wait_for_timeout(16000)
            expect(
                page.get_by_role("region", name="Authentication update receipt")
            ).to_be_visible()
            checks.append(
                "Revoked-session recovery receipt survives old poll boundary without authenticated workspace"
            )
            page.screenshot(path=str(OUTPUT / "registered-1366.png"), full_page=True)
            page.get_by_role("button", name="I saved my codes").click()
            page.get_by_label("Username or email").fill("browser-fixture")
            page.get_by_label("Password", exact=True).fill(password)
            page.get_by_role("button", name="Sign in securely").click()
            expect(
                page.get_by_role("button", name="Verify with passkey")
            ).to_be_visible()
            page.screenshot(path=str(OUTPUT / "verify-1366.png"), full_page=True)
            page.get_by_role("button", name="Verify with passkey").click()
            expect(page).to_have_url(base + "/#/dashboard")
            checks.append("Password + native passkey assertion lands on Dashboard")
            page.goto(base + "/#/account?section=security")
            page.get_by_role("button", name="Switch to Authenticator App").click()
            expect(page.get_by_label("New authenticator code")).to_be_visible()
            secret = parse_qs(urlparse(setup["otpauth_uri"]).query)["secret"][0]
            page.get_by_label("New authenticator code").fill(
                service._totp_code(secret, int(service.time.time()) // 30)
            )
            page.get_by_role("button", name="Verify replacement authenticator").click()
            expect(
                page.get_by_role(
                    "heading", name="Save your new recovery codes privately"
                )
            ).to_be_visible()
            checks.append("Current passkey proof then verified TOTP replacement")
            assert not errors
            browser.close()
        (OUTPUT / "results.json").write_text(
            json.dumps(
                {
                    "checks": checks,
                    "runtime_errors": errors,
                    "database": "isolated in-memory SQLite",
                    "authenticator": "Chrome virtual CTAP2; no physical phone tested",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"{len(checks)} native Chrome passkey integration groups passed")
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

"""Real Chrome virtual CTAP2 responses verified by FastAPI in memory.

No server, deployment settings, screenshots, traces or credential exports.
The HTTPS document is intercepted; no physical authenticator is qualified.
"""

# ruff: noqa: I001 (isolation import must precede application imports)

import argparse
import json
import os
import secrets
import subprocess
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

for variable in tuple(os.environ):
    if variable.upper().startswith(
        ("LINGAASYS_", "PG", "SQLALCHEMY_")
    ) or variable.upper() in {
        "DATABASE_URL",
        "DB_URL",
        "DOTENV_PATH",
    }:
        del os.environ[variable]


def deny_secret_files(event, args):
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = os.fsdecode(args[0]).replace("\\", "/").lower()
        if Path(path).name.startswith(".env") or any(
            part in path
            for part in (
                "/.codex/",
                "/.aws/",
                "/.ssh/",
                "/private/",
                "/lingaasys360/e2e/",
            )
        ):
            raise RuntimeError(
                "Qualification refuses deployment configuration or private storage"
            )


sys.addaudithook(deny_secret_files)

# This existing helper clears application/PG configuration and installs the
# SQLAlchemy memory-only connection guard before importing backend fixtures.
from verify_premium_integration import ROOT, backend_fixtures

import pytest
from app.core.config import get_settings
from app.core.security import password_policy_errors
from app.domains.auth.webauthn_models import WebAuthnCredential
from app.models.entities import AuditLog, User
from auth_helpers import finish_fixture_mfa
from playwright.sync_api import sync_playwright
from sqlalchemy import select
from test_webauthn import BASE, LOGIN, login_options, proof

ORIGIN = "https://localhost:5173"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--transport", choices=("internal", "usb"), default="internal")
    args = parser.parse_args()
    out = args.output.resolve()
    assert out != ROOT and ROOT not in out.parents
    out.mkdir(parents=True, exist_ok=False)
    script = """
const esbuild=require('./node_modules/esbuild');
esbuild.buildSync({entryPoints:['apps/web/src/lib/webauthn.ts'],bundle:true,
 format:'iife',globalName:'QualificationWebAuthn',outfile:process.argv[1]});
"""
    subprocess.run(
        ["node", "-e", script, str(out / "helper.js")],
        cwd=ROOT,
        check=True,
        capture_output=True,
        timeout=60,
    )
    fixture = backend_fixtures.api.__wrapped__()
    api = next(fixture)
    patch = pytest.MonkeyPatch()
    checks, errors, network = [], [], []
    try:
        client, sessions = api
        cfg = get_settings()
        patch.setattr(cfg, "webauthn_enabled", True)
        patch.setattr(cfg, "allowed_origins", [ORIGIN])
        # Hex entropy avoids incidental account-name words in URL-safe random
        # strings. Validate before bootstrap; never retry or weaken the policy.
        client.webauthn_test_password = secrets.token_hex(24) + "!aA7"
        account = {"username": "admin", "display_name": "WebAuthn Qualification"}
        assert not password_policy_errors(client.webauthn_test_password, **account)
        result = client.post(
            "/api/v1/bootstrap",
            json={
                **account,
                "password": client.webauthn_test_password,
                "confirm_password": client.webauthn_test_password,
            },
        )
        assert result.status_code == 201
        result = finish_fixture_mfa(
            client,
            client.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": client.webauthn_test_password},
            ),
        )
        headers = {"Authorization": "Bearer " + result.json()["data"]["access_token"]}
        del result
        with (
            ThreadPoolExecutor(max_workers=1) as executor,
            sync_playwright() as playwright,
        ):
            raw_client = client

            class WorkerClient:
                def __getattr__(self, name):
                    member = getattr(raw_client, name)
                    if name in {"get", "post", "put", "patch", "delete", "request"}:
                        return lambda *args, **kwargs: executor.submit(
                            member, *args, **kwargs
                        ).result(timeout=30)
                    return member

            client = WorkerClient()
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                context = browser.new_context(service_workers="block")
                page = context.new_page()
                page.set_default_timeout(15000)
                page.on("pageerror", lambda _: errors.append("page_error"))
                document = (
                    '<!doctype html><meta name="viewport" content="width=device-width">'
                    "<title>Isolated WebAuthn qualification</title><script>"
                    + (out / "helper.js").read_text(encoding="utf-8")
                    + "</script>"
                )

                def intercept(route):
                    if route.request.url == ORIGIN + "/":
                        route.fulfill(content_type="text/html", body=document)
                    else:
                        network.append("blocked_request")
                        route.abort()

                context.route("**/*", intercept)
                page.goto(ORIGIN + "/")
                assert page.evaluate("QualificationWebAuthn.passkeysAvailable()")
                cdp = context.new_cdp_session(page)
                cdp.send("WebAuthn.enable")
                cdp.send(
                    "WebAuthn.addVirtualAuthenticator",
                    {
                        "options": {
                            "protocol": "ctap2",
                            "transport": args.transport,
                            "hasResidentKey": True,
                            "hasUserVerification": True,
                            "isUserVerified": True,
                            "automaticPresenceSimulation": True,
                        }
                    },
                )

                def ceremony(options, register=False):
                    return page.evaluate(
                        "([o,r])=>QualificationWebAuthn.browserCeremony(o,r)",
                        [options, register],
                    )

                options = client.post(
                    BASE + "/registration/options",
                    headers=headers,
                    json=proof(client, headers),
                )
                assert options.status_code == 200
                options = options.json()["data"]
                credential = ceremony(options, True)
                result = client.post(
                    BASE + "/registration/verify",
                    headers=headers,
                    json={
                        "challenge_id": options["challenge_id"],
                        "credential": credential,
                    },
                )
                assert result.status_code == 200
                assert result.json()["data"]["sessions_revoked"] is True
                # Consume only in memory; never serialize, print or capture codes.
                assert len(result.json()["data"]["recovery_codes"]) == 10
                del result, credential
                assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
                checks.append(
                    "Native virtual registration verified and stored; old session denied"
                )
                with sessions() as db:
                    stored = db.scalar(select(WebAuthnCredential))
                    assert stored.public_key and stored.revoked_at is None
                    assert db.scalar(select(User)).two_factor_method == "webauthn"
                checks.append(
                    "Real in-memory public credential and method transition persisted"
                )
                pending, options = login_options(client)
                credential = ceremony(options)
                body = {
                    "pending_token": pending,
                    "challenge_id": options["challenge_id"],
                    "credential": credential,
                }
                result = client.post(LOGIN + "/verify", json=body)
                assert result.status_code == 200
                headers = {
                    "Authorization": "Bearer " + result.json()["data"]["access_token"]
                }
                assert client.post(LOGIN + "/verify", json=body).status_code == 401
                del result, body, credential, pending
                assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
                checks.append(
                    "Password-first native assertion creates valid session; replay denied"
                )
                options = client.post(BASE + "/proof/options", headers=headers).json()[
                    "data"
                ]
                result = client.post(
                    BASE + "/proof/verify",
                    headers=headers,
                    json={
                        "challenge_id": options["challenge_id"],
                        "credential": ceremony(options),
                    },
                )
                assert result.status_code == 200
                grant = result.json()["data"]
                result = client.post(BASE + "/totp/start", headers=headers, json=grant)
                assert result.status_code == 200
                del result  # Discard synthetic TOTP setup material without logging.
                assert (
                    client.post(
                        BASE + "/totp/start", headers=headers, json=grant
                    ).status_code
                    == 403
                )
                assert (
                    client.post("/api/v1/auth/totp/cancel", headers=headers).status_code
                    == 200
                )
                assert (
                    client.post(
                        "/api/v1/auth/totp/disable",
                        headers=headers,
                        json={"code": "000000"},
                    ).status_code
                    == 409
                )
                with sessions() as db:
                    assert db.scalar(select(WebAuthnCredential)).revoked_at is None
                    assert db.scalar(select(User)).two_factor_required
                    actions = set(db.scalars(select(AuditLog.action)))
                    assert "auth.webauthn_enrolled" in actions
                    assert "auth.webauthn_assertion_verified" in actions
                checks.append(
                    "Native current-factor proof; single-use grant; cancel retains required factor"
                )
                checks.append("Enrollment and assertion audit events recorded")
                assert not errors and not network
                version = browser.version
            finally:
                browser.close()
        (out / "results.json").write_text(
            json.dumps(
                {
                    "checks": checks,
                    "browser": version,
                    "authenticator": f"Chrome virtual CTAP2/{args.transport}, UV required; not physical hardware",
                    "database": "in-memory SQLite only; no PostgreSQL/concurrency attestation",
                    "page_errors": errors,
                    "unexpected_network": network,
                    "secrets_captured": False,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"{len(checks)} real browser/server qualification groups passed")
    finally:
        patch.undo()
        try:
            next(fixture)
        except StopIteration:
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 (never disclose credential exception bodies)
        # Browser/library exception bodies may contain credential parameters.
        print(
            "Qualification failed: "
            + type(exc).__name__
            + "; no credential diagnostics emitted"
        )
        for frame in traceback.extract_tb(exc.__traceback__):
            print(f"{Path(frame.filename).name}:{frame.lineno}")
        sys.exit(1)

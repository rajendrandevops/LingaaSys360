"""Complete real MFA flows using secrets belonging only to isolated fixtures."""

from urllib.parse import parse_qs, urlparse

from app.domains.auth import service


def finish_fixture_mfa(client, response, headers=None):
    data = response.json()["data"]
    state = data["authentication_state"]
    if state == "two_factor_enrollment_required":
        pending = data["pending_token"]
        setup = client.post(
            "/api/v1/auth/challenge/totp/start", headers=headers, json={"pending_token": pending}
        )
        assert setup.status_code == 200
        secret = parse_qs(urlparse(setup.json()["data"]["otpauth_uri"]).query)["secret"][0]
        code = service._totp_code(secret, int(service.time.time()) // 30)
        response = client.post(
            "/api/v1/auth/challenge/totp/verify",
            headers=headers,
            json={"pending_token": pending, "code": code},
        )
        assert response.status_code == 200
        client.fixture_recovery_codes = list(response.json()["data"]["recovery_codes"])
    elif state == "second_factor_required":
        assert client.fixture_recovery_codes, "Fixture recovery codes exhausted"
        response = client.post(
            "/api/v1/auth/challenge/verify",
            headers=headers,
            json={
                "pending_token": data["pending_token"],
                "code": client.fixture_recovery_codes.pop(),
            },
        )
        assert response.status_code == 200
    return response

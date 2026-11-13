"""Cookie and inactivity regression tests use only fixture-local SQLite accounts."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.domains.auth import dependencies, freshness, router, service
from app.domains.settings import router as settings_router
from app.models.entities import AuthSession, SystemSetting, User

BROWSER = {"Origin": "http://127.0.0.1:5173", "X-LingaaSys-Request": "browser"}


def browser_login(client):
    from auth_helpers import finish_fixture_mfa

    result = client.post(
        "/api/v1/auth/login",
        headers=BROWSER,
        json={"username": "admin", "password": "CorrectHorse!2345"},
    )
    assert result.status_code == 200
    return finish_fixture_mfa(client, result, BROWSER)


@pytest.fixture
def clock(monkeypatch):
    instant = [datetime.now(UTC)]

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant[0] if tz else instant[0].replace(tzinfo=None)

    for module in (dependencies, freshness, router, service, settings_router):
        monkeypatch.setattr(module, "datetime", Clock)
    return instant


def test_cookie_restores_session_without_bearer_and_is_private(authenticated):
    client, _, _ = authenticated
    login = browser_login(client)
    header = login.headers["set-cookie"].lower()
    assert "httponly" in header and "samesite=strict" in header and "path=/api/v1" in header
    assert login.headers["cache-control"] == "no-store"
    result = client.get("/api/v1/auth/me", cookies=login.cookies)
    assert result.status_code == 200
    state = client.get("/api/v1/auth/session", cookies=login.cookies)
    assert state.status_code == 200 and state.headers["cache-control"] == "no-store"
    assert set(state.json()["data"]) == {"timeout_seconds", "remaining_seconds"}


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "https://evil.invalid", "X-LingaaSys-Request": "browser"},
        {"Origin": "http://127.0.0.1:5173"},
    ],
)
def test_cookie_mutations_require_allowlisted_origin_and_custom_header(authenticated, headers):
    client, sessions, _ = authenticated
    login = browser_login(client)
    assert (
        client.post("/api/v1/auth/logout", cookies=login.cookies, headers=headers).status_code
        == 403
    )
    with sessions() as db:
        assert all(s.revoked_at is None for s in db.scalars(select(AuthSession)))


def test_cookie_logout_revokes_session_and_deletes_cookie(authenticated):
    client, _, _ = authenticated
    login = browser_login(client)
    result = client.post("/api/v1/auth/logout", cookies=login.cookies, headers=BROWSER)
    assert result.status_code == 204
    assert "Max-Age=0" in result.headers["set-cookie"]
    assert client.get("/api/v1/auth/me", cookies=login.cookies).status_code == 401


def test_cookie_secure_outside_local_development(authenticated, monkeypatch):
    client, _, _ = authenticated
    monkeypatch.setattr(get_settings(), "environment", "production")
    assert "Secure" in browser_login(client).headers["set-cookie"]


def test_untrusted_origin_cannot_obtain_browser_cookie(authenticated):
    client, _, _ = authenticated
    response = client.post(
        "/api/v1/auth/login",
        headers={**BROWSER, "Origin": "https://evil.invalid"},
        json={"username": "admin", "password": "CorrectHorse!2345"},
    )
    assert "set-cookie" not in response.headers


def test_pending_mfa_never_receives_application_cookie(authenticated):
    client, sessions, headers = authenticated
    with sessions() as db:
        user = db.scalar(select(User).where(User.username == "admin"))
        user.two_factor_required = True
        db.commit()
    result = client.post(
        "/api/v1/auth/login",
        headers=BROWSER,
        json={
            "username": "admin",
            "password": "CorrectHorse!2345",
        },
    )
    assert result.json()["data"]["authentication_state"] == "second_factor_required"
    assert "set-cookie" not in result.headers
    pending_headers = {"Authorization": "Bearer " + result.json()["data"]["pending_token"]}
    assert client.get("/api/v1/auth/me", headers=pending_headers).status_code == 401
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200


def set_timeout(sessions, minutes):
    with sessions() as db:
        setting = db.scalar(select(SystemSetting).where(SystemSetting.key == "security"))
        if not setting:
            setting = SystemSetting(key="security", value_json={})
            db.add(setting)
        setting.value_json = {"session_timeout_minutes": minutes, "password_expiry_days": 90}
        db.commit()


def test_polling_and_reload_do_not_extend_five_minute_deadline(authenticated, clock):
    client, sessions, headers = authenticated
    set_timeout(sessions, 5)
    assert client.post("/api/v1/auth/activity", headers=headers).status_code == 200
    initial = clock[0]
    for seconds in (60, 120, 240, 299):
        clock[0] = initial + timedelta(seconds=seconds)
        for path in (
            "/api/v1/devices/directory",
            "/api/v1/admin/users/directory",
            "/api/v1/monitoring/summary",
        ):
            assert client.get(path, headers=headers).status_code == 200
        assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
        result = client.get("/api/v1/auth/session", headers=headers).json()["data"]
        assert result["timeout_seconds"] == 300
        assert result["remaining_seconds"] == pytest.approx(300 - seconds)
    clock[0] = initial + timedelta(seconds=300)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/activity", headers=headers).status_code == 401


def test_qualifying_activity_renews_and_policy_reduction_applies_immediately(authenticated, clock):
    client, sessions, headers = authenticated
    set_timeout(sessions, 10)
    client.post("/api/v1/auth/activity", headers=headers)
    clock[0] += timedelta(seconds=250)
    assert client.post("/api/v1/auth/activity", headers=headers).json()["data"][
        "remaining_seconds"
    ] == pytest.approx(600)
    clock[0] += timedelta(seconds=299)
    set_timeout(sessions, 5)
    assert client.get("/api/v1/auth/session", headers=headers).json()["data"][
        "remaining_seconds"
    ] == pytest.approx(1)
    clock[0] += timedelta(seconds=1)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_increasing_policy_does_not_revive_already_expired_session(authenticated, clock):
    client, sessions, headers = authenticated
    set_timeout(sessions, 5)
    client.post("/api/v1/auth/activity", headers=headers)
    clock[0] += timedelta(minutes=6)
    set_timeout(sessions, 60)
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401


def test_invalid_bearer_does_not_fall_back_to_valid_cookie(authenticated):
    client, _, _ = authenticated
    login = browser_login(client)
    assert (
        client.get(
            "/api/v1/auth/me", cookies=login.cookies, headers={"Authorization": "Bearer invalid"}
        ).status_code
        == 401
    )


def test_policy_save_atomically_renews_saving_session_with_new_timeout(authenticated, clock):
    client, sessions, headers = authenticated
    set_timeout(sessions, 15)
    client.post("/api/v1/auth/activity", headers=headers)
    clock[0] += timedelta(minutes=6)
    denied = client.put(
        "/api/v1/settings/security",
        headers=headers,
        json={"session_timeout_minutes": 5, "password_expiry_days": 90},
    )
    assert denied.status_code == 403
    login = browser_login(client)
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    result = client.put(
        "/api/v1/settings/security",
        headers=headers,
        json={"session_timeout_minutes": 5, "password_expiry_days": 90},
    )
    assert result.status_code == 200
    metadata = client.get("/api/v1/auth/session", headers=headers).json()["data"]
    assert metadata["timeout_seconds"] == 300
    assert metadata["remaining_seconds"] == pytest.approx(300)

import json
from typing import Annotated

import pytest
from fastapi import Body, Cookie, Header, Query
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import create_engine
from starlette.requests import Request

from app.core.config import Settings, get_settings
from app.core.errors import (
    MAX_LOCATION_COMPONENT_LENGTH,
    MAX_LOCATION_DEPTH,
    MAX_VALIDATION_DETAILS,
    MAX_VALIDATION_MESSAGE_LENGTH,
    sanitized_validation_details,
)

SENTINEL = "SYNTHETIC-SECRET-DO-NOT-ECHO"


def assert_safe_response(response, caplog):
    assert response.status_code == 422
    body = response.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "details"}
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["message"] == "Request validation failed"
    assert SENTINEL not in response.text
    assert SENTINEL not in caplog.text
    details = body["error"]["details"]
    assert 1 <= len(details) <= MAX_VALIDATION_DETAILS
    for detail in details:
        assert set(detail) == {"loc", "type", "msg"}
        assert len(detail["loc"]) <= MAX_LOCATION_DEPTH
        assert len(detail["msg"]) <= MAX_VALIDATION_MESSAGE_LENGTH
        assert len(detail["type"]) <= 64
        for component in detail["loc"]:
            assert type(component) in (str, int)
            if isinstance(component, str):
                assert len(component) <= MAX_LOCATION_COMPONENT_LENGTH
    return details


@pytest.mark.parametrize(
    ("path", "payload", "field"),
    [
        ("/auth/login", {"username": "validation-user", "password": {"secret": SENTINEL}}, "password"),
        ("/auth/challenge/verify", {"pending_token": {"secret": SENTINEL}, "code": "123456"}, "pending_token"),
        ("/auth/challenge/verify", {"pending_token": SENTINEL * 100, "code": "123456"}, "pending_token"),
        ("/auth/challenge/verify", {"pending_token": "x" * 32, "code": {"secret": SENTINEL}}, "code"),
        (
            "/agent-enrollments/consume",
            {"enrollment_token": {"secret": SENTINEL}, "device_uid": "validation-device", "hostname": "TEST"},
            "enrollment_token",
        ),
    ],
)
def test_passwords_and_tokens_are_not_echoed(api, caplog, path, payload, field):
    client, _ = api
    details = assert_safe_response(client.post(f"/api/v1{path}", json=payload), caplog)
    assert any(detail["loc"] == ["body", field] for detail in details)


def test_long_login_password_is_not_capped_or_echoed(api, caplog):
    client, _ = api
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "validation-user", "password": SENTINEL * 100},
    )
    assert response.status_code == 401  # Valid request shape; account does not exist.
    assert SENTINEL not in response.text
    assert SENTINEL not in caplog.text


def test_password_mismatch_does_not_return_the_entire_body(api, caplog):
    client, _ = api
    response = client.post(
        "/api/v1/bootstrap",
        json={
            "username": "validation-user",
            "display_name": "Validation User",
            "email": "validation@example.com",
            "password": SENTINEL,
            "confirm_password": SENTINEL + "-DIFFERENT",
        },
    )
    assert assert_safe_response(response, caplog) == [
        {"loc": ["body"], "type": "value_error", "msg": "Value is invalid."}
    ]


@pytest.mark.parametrize("field", ["password", "auth_username"])
def test_smtp_credentials_are_not_echoed(authenticated, caplog, field):
    client, _, headers = authenticated
    payload = {
        "host": "smtp.example.com",
        "port": 587,
        "security_mode": "starttls",
        "sender_address": "validation@example.com",
        "password": SENTINEL,
        "auth_username": SENTINEL,
    }
    payload[field] = {"secret": SENTINEL}
    response = client.put("/api/v1/settings/notifications/email", headers=headers, json=payload)
    details = assert_safe_response(response, caplog)
    assert any(detail["loc"] == ["body", field] for detail in details)


def test_password_reset_mismatch_does_not_echo_credentials(authenticated, caplog):
    client, _, headers = authenticated
    response = client.post(
        "/api/v1/admin/users/00000000-0000-0000-0000-000000000001/reset-password",
        headers=headers,
        json={"temporary_password": SENTINEL, "confirm_password": SENTINEL + "-DIFFERENT"},
    )
    assert_safe_response(response, caplog)


@pytest.mark.parametrize(
    "content",
    [
        '{"username":"validation-user","password":"' + SENTINEL + '"',
        '{"password": "' + SENTINEL + '", "username": invalid}',
        '{"' + SENTINEL + '":',
    ],
)
def test_malformed_json_does_not_echo_body_or_parser_context(api, caplog, content):
    client, _ = api
    response = client.post("/api/v1/auth/login", content=content, headers={"Content-Type": "application/json"})
    assert assert_safe_response(response, caplog) == [
        {"loc": ["body"], "type": "json_invalid", "msg": "Malformed JSON body."}
    ]


@pytest.mark.parametrize("payload", [SENTINEL, [SENTINEL], None])
def test_whole_body_errors_have_safe_locations(api, caplog, payload):
    client, _ = api
    response = client.post(
        "/api/v1/auth/login",
        content=json.dumps(payload),
        headers={"Content-Type": "application/json"},
    )
    details = assert_safe_response(response, caplog)
    assert all(detail["loc"] == ["body"] for detail in details)


class ValidationItem(BaseModel):
    password: int


class ValidationPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access_token: str = Field(alias="token", max_length=8)
    items: list[ValidationItem] = Field(default_factory=list)
    metadata: dict[str, int] = Field(default_factory=dict)


class RecursiveValidationPayload(BaseModel):
    password: int = 0
    child: "RecursiveValidationPayload | None" = None


@pytest.fixture
def validation_client(api):
    client, _ = api

    @client.app.post("/validation-tests/payload")
    async def validate(payload: ValidationPayload):
        return {"valid": True}

    return client


def test_nested_schema_fields_aliases_and_array_indexes_remain_useful(validation_client, caplog):
    response = validation_client.post(
        "/validation-tests/payload",
        json={"token": SENTINEL, "items": [{"password": SENTINEL}]},
    )
    details = assert_safe_response(response, caplog)
    assert {tuple(detail["loc"]) for detail in details} == {
        ("body", "token"), ("body", "items", 0, "password")
    }


@pytest.mark.parametrize("key", [SENTINEL, "password", SENTINEL * 1000])
def test_dictionary_keys_are_masked_even_when_they_match_other_schema_fields(validation_client, caplog, key):
    response = validation_client.post(
        "/validation-tests/payload", json={"token": "safe", "metadata": {key: SENTINEL}}
    )
    details = assert_safe_response(response, caplog)
    assert details == [
        {"loc": ["body", "metadata", "[field]"], "type": "int_parsing", "msg": "Expected an integer."}
    ]


def test_many_unexpected_fields_produce_a_bounded_response(validation_client, caplog):
    response = validation_client.post(
        "/validation-tests/payload",
        json={"token": "safe", **{f"{SENTINEL}-{index}": SENTINEL * 1000 for index in range(100)}},
    )
    details = assert_safe_response(response, caplog)
    assert len(details) == MAX_VALIDATION_DETAILS
    assert all(detail["loc"] == ["body", "[field]"] for detail in details)
    assert len(response.content) < 16_384


def test_deep_recursive_locations_are_bounded(api, caplog):
    client, _ = api

    @client.app.post("/validation-tests/recursive")
    async def recursive(payload: RecursiveValidationPayload):
        return {"valid": True}

    payload = {"password": SENTINEL}
    for _ in range(20):
        payload = {"child": payload}
    details = assert_safe_response(client.post("/validation-tests/recursive", json=payload), caplog)
    assert len(details[0]["loc"]) == MAX_LOCATION_DEPTH


def test_exception_context_urls_and_unknown_types_are_never_serialized(validation_client, caplog):
    @validation_client.app.post("/validation-tests/custom")
    async def custom(payload: ValidationPayload):
        raise RequestValidationError(
            [
                {
                    "loc": ("body", SENTINEL),
                    "type": SENTINEL,
                    "msg": SENTINEL,
                    "input": {"password": SENTINEL},
                    "ctx": {"error": ValueError(SENTINEL)},
                    "url": f"https://invalid.example/{SENTINEL}",
                },
                {"loc": ("body", "token"), "type": "value_error", "msg": SENTINEL},
                {"loc": ("body", "token"), "type": {"secret": SENTINEL}},
            ],
            body={"password": SENTINEL},
        )

    response = validation_client.post("/validation-tests/custom", json={"token": "safe"})
    details = assert_safe_response(response, caplog)
    assert details == [
        {"loc": ["body", "[field]"], "type": "invalid_value", "msg": "Value is invalid."},
        {"loc": ["body", "token"], "type": "value_error", "msg": "Value is invalid."},
        {"loc": ["body", "token"], "type": "invalid_value", "msg": "Value is invalid."},
    ]


def test_arbitrary_validator_messages_are_replaced(api, caplog):
    client, _ = api

    class RejectingPayload(BaseModel):
        password: str

        @model_validator(mode="after")
        def reject(self):
            raise ValueError(self.password)

    @client.app.post("/validation-tests/reject")
    async def reject(payload: RejectingPayload):
        return {"valid": True}

    details = assert_safe_response(client.post("/validation-tests/reject", json={"password": SENTINEL}), caplog)
    assert details == [{"loc": ["body"], "type": "value_error", "msg": "Value is invalid."}]


def test_query_path_header_cookie_and_embedded_body_paths_are_safe(api, caplog):
    client, _ = api

    @client.app.post("/validation-tests/locations/{item_id}")
    async def validate_locations(
        item_id: int,
        count: Annotated[int, Query()],
        api_token: Annotated[int, Header()],
        credential: Annotated[int, Cookie()],
        payload: Annotated[ValidationPayload, Body(embed=True)],
    ):
        return {"valid": True}

    response = client.post(
        f"/validation-tests/locations/{SENTINEL}",
        params={"count": SENTINEL},
        headers={"api-token": SENTINEL, "Cookie": f"credential={SENTINEL}"},
        json={"payload": {"token": SENTINEL}},
    )
    details = assert_safe_response(response, caplog)
    assert {tuple(detail["loc"]) for detail in details} == {
        ("path", "item_id"), ("query", "count"), ("header", "api-token"),
        ("cookie", "credential"), ("body", "payload", "token"),
    }


@pytest.mark.parametrize(
    "location",
    [(), None, (SENTINEL, "password"), ("body", SENTINEL * 1000), ("body", -1), ("body", True), ("body", 10**100)],
)
def test_untrusted_locations_never_echo_or_coerce_values(location):
    request = Request({"type": "http", "method": "POST", "path": "/", "headers": []})
    details = sanitized_validation_details(request, [{"loc": location, "type": "missing", "msg": SENTINEL}])
    assert SENTINEL not in json.dumps(details)
    assert details[0]["loc"] in (["request"], ["body", "[field]"])


@pytest.mark.parametrize("errors", [None, [], [None], [SENTINEL]])
def test_unexpected_error_shapes_have_a_safe_fallback(errors):
    request = Request({"type": "http", "method": "POST", "path": "/", "headers": []})
    assert sanitized_validation_details(request, errors) == [
        {"loc": ["request"], "type": "invalid_value", "msg": "Value is invalid."}
    ]


def test_security_test_configuration_does_not_inherit_dotenv_or_postgresql():
    assert Settings.model_config["env_file"] is None
    settings = get_settings()
    assert settings.environment == "test"
    assert settings.database_url == "sqlite+pysqlite:///:memory:"
    assert settings.smtp_host is None


@pytest.mark.parametrize("url", ["sqlite+pysqlite:///forbidden.sqlite", "postgresql+psycopg://localhost/forbidden"])
def test_test_database_guard_refuses_non_memory_connections(url, monkeypatch):
    # The do_connect listener must reject before opening a file or socket.
    engine = create_engine(url)

    def refuse_dbapi_connection(*args, **kwargs):
        raise AssertionError("Database guard must reject before DBAPI connect")

    monkeypatch.setattr(engine.dialect.dbapi, "connect", refuse_dbapi_connection)
    try:
        with pytest.raises(RuntimeError, match="only to in-memory SQLite"):
            engine.connect()
    finally:
        engine.dispose()

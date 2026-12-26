"""Preview protocol and read-only verification; no native Agent/state access."""

import sys
from types import SimpleNamespace

import pytest
from lingaasys_agent.setup_broker import BrokerParser, validate_request
from lingaasys_agent.setup_enrollment import APPROVED_API, validate_authorization
from lingaasys_agent.setup_verification import inspect_service_registration

SYNTHETIC = "SYNTHETIC_" + "X" * 40


def request(**change):
    return dict(
        protocol=1,
        operation="validate",
        api_base=APPROVED_API,
        authorization=SYNTHETIC,
        request_id="a" * 32,
        **change,
    )


def test_validation_does_not_echo_authorization_or_claim_installation():
    result = validate_request(request())
    assert result["code"] == "LAB_HANDOFF_VALIDATED"
    assert (
        result["installation_succeeded"] is False
        and result["enrollment_performed"] is False
    )
    assert SYNTHETIC not in str(result)


@pytest.mark.parametrize(
    "key,value",
    [
        ("operation", "enroll"),
        ("operation", "install"),
        ("operation", "uninstall"),
        ("api_base", "http://172.16.49.59/api/v1"),
        ("api_base", "https://attacker.invalid/api/v1"),
        ("protocol", True),
        ("protocol", 2),
        ("authorization", "R" * 43),
        ("authorization", SYNTHETIC + "\n"),
        ("request_id", "bad-id"),
    ],
)
def test_protocol_and_preview_activation_fail_closed(key, value):
    data = request()
    data[key] = value
    with pytest.raises(ValueError) as error:
        validate_request(data)
    assert str(value) not in str(error.value)


@pytest.mark.parametrize("data", [None, [], {}, {"authorization": SYNTHETIC}])
def test_missing_protocol_fields_rejected(data):
    with pytest.raises(ValueError):
        validate_request(data)


@pytest.mark.parametrize(
    "value,expected",
    [
        ("A" * 32, True),
        ("A" * 256, True),
        ("A" * 31, False),
        ("A" * 257, False),
        ("A" * 32 + "\n", False),
        (None, False),
        ("A B" * 20, False),
    ],
)
def test_authorization_input_boundary(value, expected):
    assert validate_authorization(value) is expected


def test_unknown_broker_arguments_do_not_echo_input(capsys):
    parser = BrokerParser()
    with pytest.raises(ValueError):
        parser.parse_args(["--token", SYNTHETIC])
    assert SYNTHETIC not in str(capsys.readouterr())


def test_read_only_service_checks_cannot_infer_end_to_end_success(monkeypatch):
    closed = []
    native = SimpleNamespace(
        SC_MANAGER_CONNECT=1,
        SERVICE_QUERY_CONFIG=1,
        SERVICE_QUERY_STATUS=4,
        SERVICE_AUTO_START=2,
        SERVICE_RUNNING=4,
        OpenSCManager=lambda *args: "manager",
        OpenService=lambda *args: "service",
        QueryServiceConfig=lambda handle: (
            16,
            2,
            1,
            '"C:\\Lab\\Agent.exe"',
            "",
            0,
            [],
            r"NT AUTHORITY\LocalService",
            "Agent",
        ),
        QueryServiceStatus=lambda handle: (16, 4),
        CloseServiceHandle=closed.append,
    )
    monkeypatch.setitem(sys.modules, "win32service", native)
    result = inspect_service_registration(r"C:\Lab\Agent.exe")
    assert (
        result["account_is_localservice"]
        and result["running"]
        and result["binary_matches"]
    )
    assert result["installation_succeeded"] is False
    assert result["authenticated_service_heartbeat"] == "not_attested"
    assert closed == ["service", "manager"]

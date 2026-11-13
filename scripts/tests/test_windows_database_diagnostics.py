"""Offline checks for secret redaction and read-only partial-resource diagnosis."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "setup-windows-database.py"
spec = importlib.util.spec_from_file_location("windows_database_setup", SCRIPT)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)

IDENTITY = (
    "postgres", "postgres", "127.0.0.1", 5432, "127.0.0.1/32",
    "18.6", 180006, 5432, "postgres", "UTF8", "UTF8", "on",
)


class IdentityConnection:
    def __init__(self, row):
        self.row = row

    def execute(self, statement):
        assert statement.startswith("SELECT ")
        assert "host(inet_server_addr())" in statement
        return self

    def fetchone(self):
        return self.row


def test_postgres_inet_text_netmask_does_not_reject_exact_loopback(capsys):
    # The old tuple comparison rejected the genuine PostgreSQL inet text output.
    assert (IDENTITY[0], IDENTITY[1], IDENTITY[4], IDENTITY[3]) != (
        "postgres", "postgres", "127.0.0.1", 5432,
    )
    setup.verify_server_identity(IdentityConnection(IDENTITY))
    assert 'raw server address: "127.0.0.1/32"' in capsys.readouterr().out


@pytest.mark.parametrize(("index", "value", "condition"), [
    (0, "another_database", "database must be postgres"),
    (1, "another_role", "effective role must be postgres"),
    (2, "192.0.2.1", "server host must be exactly 127.0.0.1"),
    (2, "127.0.0.2", "server host must be exactly 127.0.0.1"),
    (2, "::1", "server host must be exactly 127.0.0.1"),
    (2, None, "server host must be exactly 127.0.0.1"),
    (3, 55432, "server port must be 5432"),
    (7, 55432, "configured port must be 5432"),
    (8, "another_role", "authenticated role must be postgres"),
    (6, 140000, "server must be PostgreSQL 15 or newer"),
])
def test_each_identity_mismatch_fails_closed(index, value, condition):
    row = list(IDENTITY)
    row[index] = value
    with pytest.raises(setup.IdentityCheckError, match=condition) as result:
        setup.verify_server_identity(IdentityConnection(tuple(row)))
    assert condition in setup.safe_failure(result.value)


def test_multiple_identity_failures_are_reported_separately(capsys):
    row = list(IDENTITY)
    row[0] = "another_database"
    row[3] = 55432
    with pytest.raises(setup.IdentityCheckError):
        setup.verify_server_identity(IdentityConnection(tuple(row)))
    output = capsys.readouterr().out
    assert "database must be postgres: FAIL" in output
    assert "server port must be 5432: FAIL" in output


def test_missing_identity_row_fails_closed():
    with pytest.raises(setup.IdentityCheckError, match="result shape"):
        setup.verify_server_identity(IdentityConnection(None))


def test_setup_identity_failure_never_reaches_resource_creation(tmp_path, monkeypatch, capsys):
    env = tmp_path / ".env"
    monkeypatch.setattr(setup, "ENV", env)
    monkeypatch.setattr(setup, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr("sys.argv", [str(SCRIPT), "--approve-new-local-database"])
    monkeypatch.setattr(setup.getpass, "getpass", lambda prompt: "private-test-credential")
    row = list(IDENTITY)
    row[2] = "192.0.2.1"

    class Connection(IdentityConnection):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def connect(**kwargs):
        assert kwargs["host"] == "127.0.0.1"
        assert kwargs["port"] == 5432
        assert kwargs["dbname"] == kwargs["user"] == "postgres"
        return Connection(tuple(row))

    monkeypatch.setattr(setup.psycopg, "connect", connect)
    with pytest.raises(setup.IdentityCheckError):
        setup.main()
    assert not env.exists()
    assert "private-test-credential" not in capsys.readouterr().out


def test_authentication_error_never_echoes_connection_secret():
    secret = "private-test-credential"
    error = psycopg.OperationalError(f"password authentication failed: {secret}")
    result = setup.safe_failure(error)
    assert secret not in result
    assert "rejected the supplied password" in result


def test_file_error_never_echoes_secret_material():
    error = PermissionError("private-test-credential")
    result = setup.safe_failure(error)
    assert "private-test-credential" not in result
    assert "denied file access" in result


def test_diagnosis_reports_partial_role_without_mutation(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(setup, "ENV", tmp_path / ".env")

    class ReadOnlyConnection:
        def execute(self, statement, params):
            assert statement.startswith("SELECT ")
            assert params in {(setup.DATABASE,), (setup.ROLE,)}
            self.result = None if "pg_database" in statement else (True, False, False, False, False)
            return self

        def fetchone(self):
            return self.result

    setup.diagnose(ReadOnlyConnection())
    output = capsys.readouterr().out
    assert "Development database exists: False" in output
    assert "Development role exists: True" in output
    assert "Backend environment exists: False" in output
    assert not setup.ENV.exists()

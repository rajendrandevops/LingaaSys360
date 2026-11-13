"""Schema gate contracts; no real dotenv, network, database or services."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "check_db_revision.py"
spec = importlib.util.spec_from_file_location("revision_gate", SCRIPT)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
HEAD = gate.SUPPORTED_REVISION
PARENT = "3e71c9d2a6b4"
AGENT_AUTHORIZATION_HEAD = gate.REQUIRED_AGENT_AUTHORIZATION_REVISION
WEBAUTHN = gate.OPTIONAL_WEBAUTHN_REVISION
MONITORING = gate.OPTIONAL_MONITORING_REVISION
URL = "postgresql+psycopg://fixture:sentinel-private-value@127.0.0.1:5432/lingaasys360"


def test_matching_revision_is_accepted():
    gate.check_revisions((HEAD,), (HEAD,), {PARENT, HEAD})


def test_optional_monitoring_migration_preserves_disabled_legacy_startup():
    optional = gate.OPTIONAL_MONITORING_REVISION
    gate.check_revisions((HEAD,), (optional,), {HEAD, optional})
    gate.check_revisions(
        (optional,), (optional,), {HEAD, optional}, monitoring_enabled=True
    )
    with pytest.raises(gate.RevisionCheckError, match="requires approved schema"):
        gate.check_revisions(
            (HEAD,), (optional,), {HEAD, optional}, monitoring_enabled=True
        )


@pytest.mark.parametrize("current", [(), (PARENT,), ("future",), (HEAD, PARENT)])
def test_missing_behind_ahead_or_multiple_revisions_refuse_startup(current):
    with pytest.raises(gate.RevisionCheckError, match="Startup has been refused"):
        gate.check_revisions(current, (HEAD,), {PARENT, HEAD})


@pytest.mark.parametrize("heads", [(), ("future",), (HEAD, "other")])
def test_unsupported_repository_head_refuses_startup(heads):
    with pytest.raises(gate.RevisionCheckError, match="Repository migrations differ"):
        gate.check_revisions((HEAD,), heads, {HEAD})


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+psycopg://fixture:private@remote.invalid/lingaasys360",
        "postgresql+psycopg://fixture:private@127.0.0.1/another_database",
        "postgresql+psycopg://fixture:private@127.0.0.1:55432/lingaasys360",
        URL + "?hostaddr=remote.invalid",
        URL + "?service=indirect",
        URL + "?host=remote.invalid",
    ],
)
def test_nonlocal_or_indirect_configuration_rejected_before_connect(url):
    with pytest.raises(gate.RevisionCheckError):
        gate.connection_arguments(url)


class FakeConnection:
    def __init__(self, *, identity=None, exists=True):
        self.identity = identity or ("lingaasys360", "fixture", "5432", "on")
        self.exists = exists
        self.commands = []
        self.rolled_back = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def execute(self, command):
        self.commands.append(command)
        return self

    def fetchone(self):
        return (self.exists,) if "to_regclass" in self.commands[-1] else self.identity

    def __iter__(self):
        return iter([(HEAD,)])

    def rollback(self):
        self.rolled_back = True


def test_database_inspection_is_read_only_and_rolls_back():
    connection = FakeConnection()

    def connect(**kwargs):
        assert "default_transaction_read_only=on" in kwargs["options"]
        return connection

    assert gate.inspect_revision(URL, connect) == (HEAD,)
    assert connection.commands[0] == "BEGIN READ ONLY"
    assert all(
        command.startswith(("SELECT", "BEGIN")) for command in connection.commands
    )
    assert connection.rolled_back is True


def test_absent_revision_table_reports_uninitialized_database():
    assert (
        gate.inspect_revision(URL, lambda **kwargs: FakeConnection(exists=False)) == ()
    )


def test_unexpected_live_identity_is_rejected():
    with pytest.raises(gate.RevisionCheckError, match="identity check failed"):
        gate.inspect_revision(
            URL,
            lambda **kwargs: FakeConnection(
                identity=("unexpected", "fixture", "5432", "on")
            ),
        )


def test_connection_failure_cannot_print_credentials(monkeypatch, capsys):
    monkeypatch.setattr(gate, "repository_revisions", lambda: ((HEAD,), {HEAD}))
    monkeypatch.setattr(gate, "load_database_url", lambda: URL)

    def fail(*args, **kwargs):
        raise RuntimeError(URL)

    monkeypatch.setattr(gate, "inspect_revision", fail)
    assert gate.main() == 2
    output = capsys.readouterr().err
    assert "sentinel-private-value" not in output and "postgresql" not in output
    assert "details have been withheld" in output


def test_dev_launcher_checks_revision_without_migrating():
    source = (SCRIPT.parent / "dev.sh").read_text()
    assert "scripts/check_db_revision.py" in source
    assert "alembic upgrade" not in source
    assert source.index("scripts/check_db_revision.py") < source.index(
        "uvicorn app.main:app"
    )


def test_optional_webauthn_revision_preserves_disabled_old_schemas():
    web = gate.OPTIONAL_WEBAUTHN_REVISION
    monitoring = gate.OPTIONAL_MONITORING_REVISION
    for current in (HEAD, monitoring):
        gate.check_revisions((current,), (web,), {HEAD, monitoring, web})
        with pytest.raises(gate.RevisionCheckError, match="WebAuthn requires"):
            gate.check_revisions(
                (current,), (web,), {HEAD, monitoring, web}, webauthn_enabled=True
            )
    gate.check_revisions(
        (web,),
        (web,),
        {HEAD, monitoring, web},
        monitoring_enabled=True,
        webauthn_enabled=True,
    )


def test_required_agent_authorization_head_is_supported_only_at_current_revision():
    ancestors = {HEAD, MONITORING, WEBAUTHN, AGENT_AUTHORIZATION_HEAD}
    gate.check_revisions(
        (AGENT_AUTHORIZATION_HEAD,),
        (AGENT_AUTHORIZATION_HEAD,),
        ancestors,
        monitoring_enabled=True,
        webauthn_enabled=True,
    )
    with pytest.raises(gate.RevisionCheckError, match="behind the supported revision"):
        gate.check_revisions((WEBAUTHN,), (AGENT_AUTHORIZATION_HEAD,), ancestors)

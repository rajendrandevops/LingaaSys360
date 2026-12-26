"""Offline contract and verifier wiring tests. No application modules are imported.

The verifier function is AST-extracted and executed with in-memory doubles for
every API, database and native tool. Temporary JSON artifacts are unit fixtures,
not evidence of a PostgreSQL rehearsal.
"""

import ast
import builtins
import hashlib
import importlib
import importlib.util
import io
import json
import os
import socket
import subprocess
import uuid
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "scripts/recovery_revision_contract.py"
MIGRATIONS = ROOT / "apps/api/migrations/versions"
INTEGRATION = ROOT / "apps/api/tests_windows_postgres/phase4d_integration.py"


@pytest.fixture(autouse=True)
def offline_guard(monkeypatch):
    """Block accidental real dependencies, private files, network and commands."""

    def forbidden(*args, **kwargs):
        raise AssertionError("Offline recovery tests forbid external operations")

    original_import = builtins.__import__
    original_import_module = importlib.import_module
    banned = {
        "app",
        "psycopg",
        "psycopg2",
        "sqlalchemy",
        "alembic",
        "dotenv",
        "win32service",
        "win32serviceutil",
        "servicemanager",
    }

    def guarded_import(name, *args, **kwargs):
        if name.split(".")[0] in banned:
            forbidden()
        return original_import(name, *args, **kwargs)

    def guarded_import_module(name, *args, **kwargs):
        if name.split(".")[0] in banned:
            forbidden()
        return original_import_module(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)
    monkeypatch.setattr(importlib, "import_module", guarded_import_module)
    for owner, names in (
        (subprocess, ("run", "Popen", "call", "check_call", "check_output")),
        (socket, ("socket", "create_connection")),
        (
            os,
            (
                "system",
                "popen",
                "startfile",
                "spawnv",
                "spawnve",
                "spawnvp",
                "spawnvpe",
            ),
        ),
    ):
        for name in names:
            if hasattr(owner, name):
                monkeypatch.setattr(owner, name, forbidden)

    def safe_open(original):
        def checked(file, *args, **kwargs):
            if isinstance(file, (str, bytes, os.PathLike)):
                path = Path(os.fsdecode(file))
                if (
                    path.name == ".env"
                    or path.name.startswith(".env.")
                    or path.name.endswith(".env")
                    or set(path.parts) & {".aws", ".local-recovery"}
                ):
                    forbidden()
            return original(file, *args, **kwargs)

        return checked

    for owner, name in ((builtins, "open"), (io, "open"), (os, "open")):
        monkeypatch.setattr(owner, name, safe_open(getattr(owner, name)))


@pytest.fixture
def contract():
    spec = importlib.util.spec_from_file_location("offline_recovery_contract", CONTRACT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reviewed_migrations(contract):
    """Unit fixtures model the approved e6 target, not an approval of repo head."""
    paths = {}
    for path in sorted(MIGRATIONS.glob("*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8-sig")).body:
            targets = (
                node.targets
                if isinstance(node, ast.Assign)
                else [node.target]
                if isinstance(node, ast.AnnAssign)
                else []
            )
            if any(
                isinstance(target, ast.Name) and target.id == "revision"
                for target in targets
            ):
                revision = ast.literal_eval(node.value)
                assert revision not in paths
                paths[revision] = path
    return [paths[revision] for revision in contract.REVIEWED_CHAIN]


@pytest.fixture
def graph(contract):
    return contract.parse_migration_graph(
        [path.read_text(encoding="utf-8-sig") for path in reviewed_migrations(contract)]
    )


@pytest.fixture
def evidence(contract, graph):
    head = contract.validate_repository_graph(graph)
    return {
        "scope": contract.SCOPE,
        "source_revisions": (head,),
        "restored_revisions": (head,),
        "source_after_revisions": (head,),
        "dump_exit_code": 0,
        "restore_exit_code": 0,
        "archive_sha256": hashlib.sha256(b"synthetic archive").hexdigest(),
        "archive_size": 17,
        **dict.fromkeys(contract.CHECKS, True),
    }


def test_complete_synthetic_contract_does_not_certify_native_or_production_recovery(
    contract, graph, evidence
):
    result = contract.validate_recovery_evidence(graph, evidence)
    assert result["source_schema_revision"] == evidence["source_revisions"][0]
    assert result["restored_schema_revision"] == evidence["restored_revisions"][0]
    assert result["schema_revision"] == contract.REVIEWED_CHAIN[-1]
    assert result["verification_scope"] == "synthetic_windows_fixture"
    assert result["production_recovery_qualified"] is False
    assert result["revision_contract"] == "validated"
    assert "native_round_trip" not in result


@pytest.mark.parametrize(
    "revisions",
    [
        None,
        (),
        [],
        "e6b4a92f7c31",
        (None,),
        ("",),
        ("unknown",),
        ("c7f31a9b2e60",),
        (" e6b4a92f7c31",),
        ("e6b4a92f7c31", "e6b4a92f7c31"),
        ("e6b4a92f7c31", "c7f31a9b2e60"),
    ],
)
@pytest.mark.parametrize(
    "field", ["source_revisions", "restored_revisions", "source_after_revisions"]
)
def test_bad_observed_revisions_fail_closed(
    contract, graph, evidence, field, revisions
):
    evidence[field] = revisions
    with pytest.raises(contract.RecoveryContractError):
        contract.validate_recovery_evidence(graph, evidence)


@pytest.mark.parametrize(
    "mutation", ["missing", "changed_parent", "extra_head", "future_head", "cycle"]
)
def test_repository_graph_drift_requires_review(contract, graph, mutation):
    if mutation == "missing":
        graph.pop(contract.REVIEWED_CHAIN[0])
    elif mutation == "changed_parent":
        graph[contract.REVIEWED_CHAIN[-1]] = contract.REVIEWED_CHAIN[0]
    elif mutation == "extra_head":
        graph["new_branch"] = contract.REVIEWED_CHAIN[-2]
    elif mutation == "future_head":
        graph["new_head"] = contract.REVIEWED_CHAIN[-1]
    else:
        graph[contract.REVIEWED_CHAIN[0]] = contract.REVIEWED_CHAIN[-1]
    with pytest.raises(contract.RecoveryContractError, match="requires review"):
        contract.validate_repository_graph(graph)


@pytest.mark.parametrize(
    "source",
    [
        "",
        "revision = 'x'",
        "revision = call()\ndown_revision = None",
        "revision='x'\nrevision='y'\ndown_revision=None",
        "revision='x'\ndown_revision=('a','b')",
        "not valid python!",
        "revision='x'\ndown_revision=None\ndepends_on='other'",
    ],
)
def test_invalid_migration_metadata_is_not_executed(contract, source):
    with pytest.raises(contract.RecoveryContractError):
        contract.parse_migration_graph([source])


def test_duplicate_migration_ids_are_ambiguous(contract):
    source = "revision='x'\ndown_revision=None"
    with pytest.raises(contract.RecoveryContractError):
        contract.parse_migration_graph([source, source])


def test_graph_parser_never_executes_migration_bodies(contract):
    sources = [p.read_text(encoding="utf-8-sig") for p in reviewed_migrations(contract)]
    sources[0] += "\nraise AssertionError('Migration code must not execute')\n"
    assert (
        contract.validate_repository_graph(contract.parse_migration_graph(sources))
        == contract.REVIEWED_CHAIN[-1]
    )


@pytest.mark.parametrize(
    "field",
    sorted(
        [
            "scope",
            "source_revisions",
            "restored_revisions",
            "source_after_revisions",
            "dump_exit_code",
            "restore_exit_code",
            "archive_sha256",
            "archive_size",
            "fixture_identity_verified",
            "fingerprints_match",
            "encrypted_media_matches",
            "decrypted_media_matches",
            "restored_constraint_rejected",
            "source_unchanged",
        ]
    ),
)
def test_missing_evidence_cannot_pass(contract, graph, evidence, field):
    del evidence[field]
    with pytest.raises(contract.RecoveryContractError, match="incomplete"):
        contract.validate_recovery_evidence(graph, evidence)


@pytest.mark.parametrize(
    "field",
    [
        "fixture_identity_verified",
        "fingerprints_match",
        "encrypted_media_matches",
        "decrypted_media_matches",
        "restored_constraint_rejected",
        "source_unchanged",
    ],
)
@pytest.mark.parametrize("value", [False, None, 1, "true"])
def test_integrity_checks_require_explicit_success(
    contract, graph, evidence, field, value
):
    evidence[field] = value
    with pytest.raises(contract.RecoveryContractError):
        contract.validate_recovery_evidence(graph, evidence)


@pytest.mark.parametrize("field", ["dump_exit_code", "restore_exit_code"])
@pytest.mark.parametrize("value", [1, None, False, "0"])
def test_native_tool_failures_and_unobserved_results_cannot_pass(
    contract, graph, evidence, field, value
):
    evidence[field] = value
    with pytest.raises(contract.RecoveryContractError):
        contract.validate_recovery_evidence(graph, evidence)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("archive_size", 0),
        ("archive_size", True),
        ("archive_sha256", None),
        ("archive_sha256", "bad"),
        ("scope", "production"),
        ("unreviewed_extra", True),
    ],
)
def test_bad_archive_scope_or_extra_evidence_is_rejected(
    contract, graph, evidence, field, value
):
    evidence[field] = value
    with pytest.raises(contract.RecoveryContractError):
        contract.validate_recovery_evidence(graph, evidence)


def test_matching_metadata_without_tool_and_content_evidence_is_not_recovery(
    contract, graph
):
    with pytest.raises(contract.RecoveryContractError):
        contract.validate_recovery_evidence(
            graph, {"schema_revision": contract.REVIEWED_CHAIN[-1]}
        )


def test_error_messages_do_not_echo_untrusted_evidence(contract, graph, evidence):
    evidence["source_revisions"] = ("synthetic-secret-that-must-not-be-echoed",)
    with pytest.raises(contract.RecoveryContractError) as error:
        contract.validate_recovery_evidence(graph, evidence)
    assert "synthetic-secret" not in str(error.value)


def test_offline_boundaries_are_enforced():
    for action in (
        lambda: importlib.import_module("app.core.config"),
        lambda: importlib.import_module("psycopg"),
        lambda: (ROOT / "apps/api/.env").read_text(),
        lambda: socket.create_connection(("127.0.0.1", 5432)),
        lambda: subprocess.run(["pg_restore", "--version"], check=False),
    ):
        with pytest.raises(AssertionError, match="Offline recovery"):
            action()


@pytest.fixture
def verifier(tmp_path, monkeypatch, contract):
    """Run only the real verifier function with explicit in-memory dependencies."""
    root = tmp_path
    (root / "scripts").mkdir()
    (root / "scripts/recovery_revision_contract.py").write_bytes(CONTRACT.read_bytes())
    migrations = root / "apps/api/migrations/versions"
    migrations.mkdir(parents=True)
    for path in reviewed_migrations(contract):
        (migrations / path.name).write_bytes(path.read_bytes())
    run_id = "a" * 32
    data = root / "dist" / ("phase4d-pg-" + run_id) / "data"
    data.mkdir(parents=True)
    for name in ("PHASE4D_RUN", "PHASE4B_PG_RUN"):
        monkeypatch.setenv(name, run_id)
    options = {}
    calls = []
    head = contract.REVIEWED_CHAIN[-1]
    source_visits = 0

    class CheckViolation(Exception):
        pass

    class SQL(str):
        def format(self, *args):
            return SQL(str(self).format(*args))

    class Cursor:
        def __init__(self, rows):
            self.rows = rows

        def __iter__(self):
            return iter(self.rows)

        def fetchone(self):
            return self.rows[0]

        def fetchall(self):
            return self.rows

    class Connection:
        def __init__(self, database, phase):
            self.database, self.phase = database, phase

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def close(self):
            pass

        def transaction(self):
            return nullcontext()

        def execute(self, query, parameters=None):
            text = str(query)
            if text.startswith("SELECT current_database"):
                port = 5432 if options.get("wrong_identity") else 55439
                return Cursor([(self.database, "phase4b_fixture", port, str(data))])
            revisions = options.get(self.phase, (head,))
            if text.startswith("SELECT version_num"):
                return Cursor([(revision,) for revision in revisions])
            if "SELECT tablename" in text:
                tables = [("alembic_version",), ("monitoring_observations",)]
                if self.phase == "restored" and options.get("extra_table"):
                    tables.append(("unexpected_table",))
                return Cursor(tables)
            if "to_jsonb" in text:
                if "alembic_version" in text:
                    return Cursor(
                        [(json.dumps({"version_num": r}),) for r in revisions]
                    )
                content = (
                    "tampered"
                    if (self.phase == "restored" and options.get("content_changed"))
                    or (self.phase == "after" and options.get("source_changed"))
                    else "fixture"
                )
                return Cursor([(content,)])
            if "FROM pg_catalog.pg_trigger t" in text:
                internal = "t.tgisinternal" in text and "NOT t.tgisinternal" not in text
                if (
                    self.phase == "restored"
                    and options.get("catalog_trigger_missing")
                    and not internal
                ):
                    return Cursor([])
                enabled = "O"
                if (
                    self.phase == "restored"
                    and options.get(
                        "catalog_internal_disabled"
                        if internal
                        else "catalog_trigger_disabled"
                    )
                ) or (
                    self.phase == "after"
                    and options.get("catalog_source_trigger_disabled")
                ):
                    enabled = "D"
                return Cursor(
                    [
                        (
                            "fixture_table",
                            "fixture_guard",
                            enabled,
                            "stable trigger definition",
                        )
                    ]
                )
            if "FROM pg_catalog.pg_proc p" in text:
                body = (
                    "altered body"
                    if self.phase == "restored" and options.get("catalog_routine_body")
                    else "original body"
                )
                owner = (
                    "other_owner"
                    if self.phase == "restored"
                    and options.get("catalog_routine_privileges")
                    else "phase4b_fixture"
                )
                return Cursor([("fixture_guard", "", body, owner)])
            if text.startswith("SELECT content_ciphertext"):
                value = b"tampered" if options.get("media_changed") else b"ciphertext"
                return Cursor([(value,)])
            if text.startswith("UPDATE monitoring_observations"):
                if options.get("constraint_accepts_invalid"):
                    return Cursor([])
                raise CheckViolation()
            if text.startswith("CREATE DATABASE"):
                calls.append("create_fixture_database")
            return Cursor([])

    def connect(**kwargs):
        nonlocal source_visits
        assert kwargs["host"] == "127.0.0.1" and kwargs["port"] == 55439
        if kwargs["dbname"] == "phase4b_fixture":
            source_visits += 1
            phase = "source" if source_visits == 1 else "after"
        else:
            assert kwargs["dbname"].startswith("phase4d_restore_")
            phase = "restored"
        return Connection(kwargs["dbname"], phase)

    def run(command, **kwargs):
        executable = Path(command[0]).name
        assert executable in {"pg_dump.exe", "pg_restore.exe"}
        calls.append(executable)
        if executable == "pg_dump.exe":
            content = b"" if options.get("empty_archive") else b"synthetic archive"
            Path(command[command.index("--file") + 1]).write_bytes(content)
        return SimpleNamespace(returncode=options.get(executable, 0))

    psycopg = SimpleNamespace(
        connect=connect,
        sql=SimpleNamespace(SQL=SQL, Identifier=str),
        errors=SimpleNamespace(CheckViolation=CheckViolation),
    )
    original_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "psycopg":
            return psycopg
        if name == "app.domains.monitoring.foundation":
            return SimpleNamespace(decrypt_image=lambda value: value)
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    session = SimpleNamespace(
        scalar=lambda query: uuid.UUID(int=1),
        get=lambda *args: SimpleNamespace(content_ciphertext=b"ciphertext"),
    )
    namespace = {
        "ROOT": root,
        "Path": Path,
        "os": os,
        "uuid": uuid,
        "json": json,
        "hashlib": hashlib,
        "select": lambda value: value,
        "Device": SimpleNamespace(id="device-id"),
        "PrivateScreenshot": object(),
        "fixture_location": lambda: (data, 55439),
        "get_settings": lambda: SimpleNamespace(
            environment="test", model_config={"env_file": None}
        ),
        "image_payload": lambda device: {},
        "assert_response": lambda *args: {"id": str(uuid.UUID(int=2))},
        "subprocess": SimpleNamespace(run=run, STDOUT=-2, CREATE_NO_WINDOW=0),
    }
    tree = ast.parse(INTEGRATION.read_text(encoding="utf-8"))
    function = next(
        n
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == "verify_backup_restore"
    )
    # Compile only the repository verifier definition into guarded fake dependencies;
    # importing its application-bearing module would violate this suite's isolation.
    exec(  # noqa: S102
        compile(ast.Module(body=[function], type_ignores=[]), str(INTEGRATION), "exec"),
        namespace,
    )
    fixture = (
        SimpleNamespace(post=lambda *a, **k: None),
        lambda: nullcontext(session),
        {},
    )
    return SimpleNamespace(
        run=lambda: namespace["verify_backup_restore"](fixture, None),
        options=options,
        calls=calls,
        result=data.parent / "backup-results.json",
        migrations=migrations,
    )


def test_verifier_reports_observed_current_revision_with_explicit_synthetic_scope(
    verifier, contract
):
    verifier.run()
    result = json.loads(verifier.result.read_text())
    assert result["schema_revision"] == contract.REVIEWED_CHAIN[-1]
    assert result["restored_schema_revision"] == result["source_schema_revision"]
    assert result["native_round_trip"] == "passed"
    assert result["verification_scope"] == "synthetic_windows_fixture"
    assert result["production_recovery_qualified"] is False
    assert verifier.calls == [
        "create_fixture_database",
        "pg_dump.exe",
        "pg_restore.exe",
    ]


def test_actual_unqualified_repository_graph_is_refused_before_native_work(verifier):
    for path in MIGRATIONS.glob("*.py"):
        (verifier.migrations / path.name).write_bytes(path.read_bytes())
    with pytest.raises(ValueError, match="requires review"):
        verifier.run()
    assert verifier.calls == []
    assert json.loads(verifier.result.read_text())["status"] == "incomplete"


@pytest.mark.parametrize("revision", ["f4a83b29d610", "a2m2026112301", "a2n2026112301"])
@pytest.mark.parametrize(
    "field", ["source_revisions", "restored_revisions", "source_after_revisions"]
)
def test_unqualified_installer_revisions_never_become_recovery_approval(
    contract, graph, evidence, field, revision
):
    evidence[field] = (revision,)
    with pytest.raises(contract.RecoveryContractError):
        contract.validate_recovery_evidence(graph, evidence)


@pytest.mark.parametrize(
    "failure",
    [
        "catalog_trigger_missing",
        "catalog_trigger_disabled",
        "catalog_internal_disabled",
        "catalog_routine_body",
        "catalog_routine_privileges",
        "catalog_source_trigger_disabled",
    ],
)
def test_catalog_drift_cannot_certify_a_restore(verifier, failure):
    verifier.options[failure] = True
    with pytest.raises(ValueError):
        verifier.run()
    result = json.loads(verifier.result.read_text())
    assert result["status"] == "incomplete"
    assert "native_round_trip" not in result


@pytest.mark.parametrize(
    "failure",
    [
        "source",
        "restored",
        "after",
        "pg_dump.exe",
        "pg_restore.exe",
        "content_changed",
        "source_changed",
        "media_changed",
        "constraint_accepts_invalid",
        "extra_table",
        "graph",
        "wrong_identity",
        "empty_archive",
        "missing_source_revision",
        "multiple_restored_revisions",
    ],
)
def test_verifier_never_emits_success_with_failed_or_incomplete_observations(
    verifier, failure
):
    verifier.result.write_text(
        json.dumps({"status": "passed", "schema_revision": "stale"})
    )
    if failure in {"source", "restored", "after"}:
        verifier.options[failure] = ("c7f31a9b2e60",)
    elif failure == "missing_source_revision":
        verifier.options["source"] = ()
    elif failure == "multiple_restored_revisions":
        verifier.options["restored"] = ("e6b4a92f7c31", "e6b4a92f7c31")
    elif failure == "graph":
        (verifier.migrations / "unexpected.py").write_text(
            "revision='unknown'\ndown_revision=None"
        )
    else:
        verifier.options[failure] = 1
    with pytest.raises((ValueError, AssertionError)):
        verifier.run()
    result = json.loads(verifier.result.read_text())
    assert result["status"] == "incomplete"
    assert "native_round_trip" not in result
    assert result["production_recovery_qualified"] is False
    if failure in {"source", "graph", "wrong_identity", "missing_source_revision"}:
        assert verifier.calls == []

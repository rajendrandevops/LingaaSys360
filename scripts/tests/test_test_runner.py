"""Verify the baseline runner cannot inherit a deployment database or skip failures."""

import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "baseline_runner", ROOT / "scripts/run_tests.py"
)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def test_runner_replaces_deployment_configuration_without_mutating_parent():
    source = {
        "LINGAASYS_DATABASE_URL": "postgresql://forbidden.invalid/shared",
        "LINGAASYS_SMTP_PASSWORD": "synthetic-secret",
        "PGSERVICE": "shared",
        "DATABASE_URL": "postgresql://forbidden.invalid/other",
        "PYTEST_ADDOPTS": "--ignore=apps/api/tests",
        "PYTEST_PLUGINS": "unexpected_plugin",
        "PYTHONPATH": "untrusted-import-path",
        "PATH": "preserved-path",
    }
    original = source.copy()
    environment = runner.test_environment(source)
    assert source == original
    assert environment["LINGAASYS_DATABASE_URL"] == "sqlite+pysqlite:///:memory:"
    assert environment["LINGAASYS_ENVIRONMENT"] == "test"
    assert environment["PYTHONDONTWRITEBYTECODE"] == "1"
    assert environment["PATH"] == source["PATH"]
    for key in (
        "LINGAASYS_SMTP_PASSWORD",
        "PGSERVICE",
        "DATABASE_URL",
        "PYTEST_ADDOPTS",
        "PYTEST_PLUGINS",
    ):
        assert key not in environment
    assert environment["PYTHONPATH"].split(os.pathsep) == [
        str(ROOT / "apps/api"),
        str(ROOT / "apps/agent/src"),
    ]


def test_runner_propagates_failures_and_selects_only_reviewed_suites(monkeypatch):
    calls = []

    def run(command, **options):
        calls.append((command, options))
        return SimpleNamespace(returncode=7)

    monkeypatch.setattr(runner, "python_executable", lambda: "fixture-python")
    monkeypatch.setattr(runner.subprocess, "run", run)
    assert runner.main() == 7
    command, options = calls[0]
    assert command[:4] == ["fixture-python", "-B", "-m", "pytest"]
    assert command[-3:] == ["apps/api/tests", "apps/agent/tests", "scripts/tests"]
    assert "no:cacheprovider" in command and "--tb=long" in command
    assert options["cwd"] == ROOT
    assert options["env"]["LINGAASYS_DATABASE_URL"] == "sqlite+pysqlite:///:memory:"
    assert options["check"] is False

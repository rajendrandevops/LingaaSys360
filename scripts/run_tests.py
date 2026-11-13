"""Run the local fixture baseline; never select live/PostgreSQL/browser suites."""

import base64
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITES = ("apps/api/tests", "apps/agent/tests", "scripts/tests")


def test_environment(source):
    environment = {
        key: value
        for key, value in source.items()
        if not key.upper().startswith(("LINGAASYS_", "PG"))
        and key.upper() not in {"DATABASE_URL", "PYTEST_ADDOPTS", "PYTEST_PLUGINS"}
    }
    environment.update(
        LINGAASYS_ENVIRONMENT="test",
        LINGAASYS_DATABASE_URL="sqlite+pysqlite:///:memory:",
        LINGAASYS_SECRET_ENCRYPTION_KEY=base64.urlsafe_b64encode(
            os.urandom(32)
        ).decode(),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH=os.pathsep.join(
            str(ROOT / path) for path in ("apps/api", "apps/agent/src")
        ),
    )
    return environment


def python_executable():
    # Respect an active CI/project venv, otherwise use the existing local venv.
    if sys.prefix != sys.base_prefix:
        return sys.executable
    for path in (ROOT / ".venv/Scripts/python.exe", ROOT / ".venv/bin/python"):
        if path.is_file():
            return str(path)
    raise RuntimeError(
        "Activate the existing project virtual environment before testing"
    )


def main():
    command = [
        python_executable(),
        "-B",
        "-m",
        "pytest",
        "-p",
        "no:cacheprovider",
        "--tb=long",
        *SUITES,
    ]
    return subprocess.run(
        command, cwd=ROOT, env=test_environment(os.environ), check=False
    ).returncode


if __name__ == "__main__":
    if len(sys.argv) != 1:
        raise SystemExit(
            "This runner accepts no arguments; only isolated baseline suites are allowed"
        )
    raise SystemExit(main())

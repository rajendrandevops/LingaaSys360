"""Pinned test -> EXE -> LAB MSI compilation; no signing/install/publication.

This is input-reproducible, not a byte-identical compiler reproducibility claim.
Signing uses a separately approved external provider; no secret input is accepted.
"""

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
LABEL = "0.1.0-foundation-2i.1"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fresh_output(value):
    out = Path(value).resolve()
    protected = [
        ROOT,
        *[
            Path(os.environ[k]).resolve()
            for k in ("ProgramData", "ProgramFiles", "ProgramFiles(x86)", "SystemRoot")
            if os.environ.get(k)
        ],
    ]
    if out.exists() or any(out == p or p in out.parents for p in protected):
        raise ValueError("Fresh external build directory required")
    if out.anchor == str(out):
        raise ValueError("Invalid output")
    return out


def input_sources():
    return {
        str(f.relative_to(ROOT)): sha(f)
        for f in sorted((ROOT / "apps/agent/src").rglob("*.py"))
    }


def gate():
    return {
        "native_installation": False,
        "broker_trust": False,
        "service_identity_proof": False,
        "msi_removal_paths": False,
        "release_review": False,
    }


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(
            2,
            "BUILD_ARGUMENTS_REFUSED; no enrollment or signing credentials are accepted.\n",
        )


def main(argv=None):
    p = SafeParser(description=__doc__)
    p.add_argument("--plan", action="store_true")
    p.add_argument("--acknowledge-lab-only", action="store_true")
    for key in (
        "output",
        "test-runner",
        "test-runner-sha256",
        "wix",
        "wix-sha256",
        "dotnet",
        "dotnet-sha256",
    ):
        p.add_argument("--" + key)
    a = p.parse_args(argv)
    if a.plan:
        print(
            json.dumps(
                {
                    "stages": [
                        "isolated tests",
                        "EXE",
                        "LAB MSI",
                        "integrity checks",
                        "external approved signing",
                        "native proof/release authority approval",
                        "read-only portal catalog",
                    ],
                    "gates": gate(),
                    "production_ready": False,
                },
                indent=2,
            )
        )
        return 0
    if not a.acknowledge_lab_only or any(
        getattr(a, k) is None
        for k in (
            "output",
            "test_runner",
            "test_runner_sha256",
            "wix",
            "wix_sha256",
            "dotnet",
            "dotnet_sha256",
        )
    ):
        print("BUILD_INPUTS_REQUIRED")
        return 2
    try:
        out = fresh_output(a.output)
        runner, wix, dotnet = (
            Path(v).resolve() for v in (a.test_runner, a.wix, a.dotnet)
        )
        if any(
            sha(path) != pin
            for path, pin in (
                (runner, a.test_runner_sha256),
                (wix, a.wix_sha256),
                (dotnet, a.dotnet_sha256),
            )
        ):
            raise ValueError("Pin mismatch")
        if importlib.metadata.version("PyInstaller") != "6.22.3":
            raise ValueError("Tool version mismatch")
        out.mkdir(parents=True)
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.upper().startswith(("LINGAASYS_", "PG"))
            and k.upper() not in ("DATABASE_URL", "PYTEST_ADDOPTS", "PYTHONPATH")
        }
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PHASE2I_REPORT_OUT"] = str(out)

        def run(command, name, timeout=600):
            r = subprocess.run(
                command,
                cwd=ROOT,
                env=env,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
            (out / (name + ".stdout.log")).write_bytes(r.stdout)
            (out / (name + ".stderr.log")).write_bytes(r.stderr)
            if r.returncode:
                raise ValueError("Build stage failed")
            return r.stdout.decode("utf-8-sig", errors="replace")

        if run([str(wix), "--version"], "wix-version").split("+")[0].strip() != "4.0.4":
            raise ValueError("WiX mismatch")
        if "10.0.404" not in [
            line.split()[0]
            for line in run([str(dotnet), "--list-sdks"], "dotnet-sdk").splitlines()
            if line.split()
        ]:
            raise ValueError("SDK mismatch")
        inputs = input_sources()
        (out / "source-inputs.json").write_text(
            json.dumps(
                {
                    "sources": inputs,
                    "python": sys.version,
                    "PyInstaller": importlib.metadata.version("PyInstaller"),
                    "pywin32": importlib.metadata.version("pywin32"),
                    "psutil": importlib.metadata.version("psutil"),
                    "runner_sha256": sha(runner),
                    "wix_sha256": sha(wix),
                    "dotnet_sha256": sha(dotnet),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        run(
            [
                sys.executable,
                "-B",
                str(runner),
                "apps/agent/tests",
                "apps/api/tests/test_release_approval_phase2i.py",
                "apps/api/tests/test_agent_artifacts.py",
                "apps/api/tests/test_agent_distribution_phase2c.py",
                "apps/api/tests/test_removal_issuer_authority.py",
                "apps/api/tests/test_setup_enrollment_integration.py",
            ],
            "isolated-tests",
        )
        if input_sources() != inputs:
            raise ValueError("Source changed during test")
        original = (ROOT / "apps/agent/pyinstaller.spec").read_text(encoding="utf-8")
        old = 'name=f"LingaaSys360Agent-{AGENT_VERSION}-x64"'
        if original.count(old) != 1:
            raise ValueError("Unexpected spec")
        spec = out / "agent.spec"
        spec.write_text(
            original.replace(old, 'name="LingaaSys360Agent-' + LABEL + '-x64"').replace(
                '"psutil",',
                '"psutil",\n        "lingaasys_agent.telemetry_foundation",\n        "lingaasys_agent.update_preflight",',
            ),
            encoding="utf-8",
        )
        run(
            [
                sys.executable,
                "-B",
                "-m",
                "PyInstaller",
                str(spec),
                "--distpath",
                str(out / "candidate"),
                "--workpath",
                str(out / "work"),
            ],
            "exe-build",
        )
        exe = out / "candidate" / ("LingaaSys360Agent-" + LABEL + "-x64.exe")
        spec_builder = importlib.util.spec_from_file_location(
            "lab_msi_builder", ROOT / "apps/agent/scripts/build_installer_candidate.py"
        )
        builder = importlib.util.module_from_spec(spec_builder)
        spec_builder.loader.exec_module(builder)
        args = SimpleNamespace(
            acknowledge_unsafe_lab_only=True,
            agent_exe=str(exe),
            agent_sha256=sha(exe),
            authoring_sha256=sha(builder.AUTHORING),
            wix=str(wix),
            wix_sha256=sha(wix),
            wix_version="4.0.4",
            dotnet=str(dotnet),
            dotnet_sha256=sha(dotnet),
            dotnet_sdk="10.0.404",
            version="0.1.0",
            candidate_id="phase2i.1",
            output=str(out / "lab-msi"),
        )
        receipt = builder.build_lab(args)
        if input_sources() != inputs:
            raise ValueError("Source changed during build")
        (out / "pipeline-receipt.json").write_text(
            json.dumps(
                {
                    "artifact_label": LABEL,
                    "protocol_version": "0.1.0",
                    "exe": str(exe),
                    "exe_sha256": sha(exe),
                    "msi": receipt,
                    "gates": gate(),
                    "signing": "NOT_PERFORMED; external approved provider required",
                    "publication": False,
                    "native_execution": False,
                    "production_ready": False,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print("LAB_PIPELINE_COMPLETE; RELEASE_BLOCKED")
        return 0
    except (ValueError, OSError, subprocess.TimeoutExpired):
        print("LAB_PIPELINE_REFUSED; retain sanitized stage logs and partial outputs")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

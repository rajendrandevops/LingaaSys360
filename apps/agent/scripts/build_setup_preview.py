"""Build unsigned wizard preview only; no dependency install or native activation."""

import argparse
import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "apps/agent/packaging/windows/setup"
MSI_SHA = "1fd817512d0c231cd27818f147cdbeb6afc9570c900efb3f1cc778e46241058d"
LOGO_SHA = "0f489c95c8db4158d6a6145b5a900f0b344711e35d4ee0de17a8dd18dd512c14"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("output", "msi", "dotnet", "dotnet-sha256", "wix", "wix-sha256"):
        parser.add_argument("--" + key, required=True)
    args = parser.parse_args()
    out, msi, dotnet, wix = (
        Path(p).resolve() for p in (args.output, args.msi, args.dotnet, args.wix)
    )
    protected = [
        Path(os.environ[key]).resolve()
        for key in ("ProgramData", "SystemRoot", "ProgramFiles", "ProgramFiles(x86)")
        if os.environ.get(key)
    ]
    if any(out == path or path in out.parents for path in protected):
        raise ValueError("Operational Windows paths are forbidden for build output")
    if out.exists() or out == ROOT or ROOT in out.parents:
        raise ValueError("Fresh external output required")
    if (
        sha(msi) != MSI_SHA
        or sha(dotnet) != args.dotnet_sha256
        or sha(wix) != args.wix_sha256
    ):
        raise ValueError("Build pin mismatch")
    logo = ROOT / "apps/web/public/brand/lingaasys-infinity.png"
    if sha(logo) != LOGO_SHA or importlib.metadata.version("PyInstaller") != "6.22.3":
        raise ValueError("Logo/toolchain pin mismatch")
    out.mkdir(parents=True)

    def run(command, label, cwd=ROOT):
        result = subprocess.run(
            command, cwd=cwd, capture_output=True, timeout=300, check=False
        )
        (out / (label + ".log")).write_bytes(result.stdout + result.stderr)
        if result.returncode:
            raise RuntimeError("Preview build failed: " + label)
        return result.stdout.decode("utf-8-sig").strip()

    if run([str(wix), "--version"], "wix-version").split("+")[0] != "4.0.4":
        raise ValueError("WiX version mismatch")
    if "10.0.404" not in [
        line.split()[0]
        for line in run([str(dotnet), "--list-sdks"], "sdk-list").splitlines()
    ]:
        raise ValueError("SDK unavailable")
    spec = out / "broker.spec"
    spec.write_text(
        f"""from pathlib import Path
root=Path({str(ROOT)!r})
a=Analysis([str(root/'apps/agent/packaging/windows/setup/broker_entry.py')],pathex=[str(root/'apps/agent/src')],binaries=[],datas=[],hiddenimports=['win32file','win32pipe','win32con','pywintypes'],excludes=['apps.api','apps.web','tests'],noarchive=False)
pyz=PYZ(a.pure,a.zipped_data)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='LingaaSysEnrollmentValidationBroker',console=True,upx=False)
collection=COLLECT(exe,a.binaries,a.datas,name='LingaaSysEnrollmentValidationBroker',upx=False)
""",
        encoding="utf-8",
    )
    run(
        [
            sys.executable,
            "-B",
            "-m",
            "PyInstaller",
            "--distpath",
            str(out / "broker"),
            "--workpath",
            str(out / "broker-work"),
            "--log-level",
            "WARN",
            str(spec),
        ],
        "broker-build",
    )
    broker_root = out / "broker/LingaaSysEnrollmentValidationBroker"
    broker = broker_root / "LingaaSysEnrollmentValidationBroker.exe"
    broker_zip = out / "broker-bundle.zip"
    with zipfile.ZipFile(broker_zip, "w", zipfile.ZIP_DEFLATED) as archive:
        for file in sorted(broker_root.rglob("*")):
            if file.is_file():
                archive.write(file, str(file.relative_to(broker_root)))
    project = out / "wizard-project"
    project.mkdir()
    for name in (
        "Wizard.csproj",
        "Wizard.cs",
        "ProtectedChannel.cs",
        "ExecutionContract.cs",
        "OperationalProtocol.cs",
        "OperationalSetupClient.cs",
        "app.manifest",
    ):
        shutil.copyfile(SOURCE / name, project / name)
    (project / "BuildPins.cs").write_text(
        'internal static class BuildPins { internal const string BrokerSha256="'
        + sha(broker)
        + '"; internal const string MsiSha256="'
        + MSI_SHA
        + '"; internal const string BrokerBundleSha256="'
        + sha(broker_zip)
        + '"; }',
        encoding="utf-8",
    )
    (project / "global.json").write_text(
        json.dumps({"sdk": {"version": "10.0.404", "rollForward": "disable"}})
    )
    offline = project / "NuGet.Config"
    offline.write_text(
        "<configuration><packageSources><clear /></packageSources></configuration>"
    )
    props = [
        f"-p:BaseIntermediateOutputPath={out / 'wizard-obj'}/",
        f"-p:BrokerPath={broker_zip}",
        f"-p:LabMsiPath={msi}",
        f"-p:LogoPath={logo}",
    ]
    run(
        [
            str(dotnet),
            "restore",
            str(project / "Wizard.csproj"),
            "--configfile",
            str(offline),
            *props,
        ],
        "wizard-restore-offline",
        project,
    )
    run(
        [
            str(dotnet),
            "publish",
            str(project / "Wizard.csproj"),
            "--no-restore",
            "-c",
            "Release",
            "-o",
            str(out / "wizard"),
            *props,
        ],
        "wizard-publish",
        project,
    )
    if sha(msi) != MSI_SHA:
        raise ValueError("Original MSI changed")
    artifacts = {
        str(p.relative_to(out)): {"bytes": p.stat().st_size, "sha256": sha(p)}
        for parent in (out / "wizard", out / "broker")
        for p in parent.rglob("*")
        if p.is_file()
    }
    (out / "build-receipt.json").write_text(
        json.dumps(
            {
                "kind": "UNSIGNED LAB WIZARD PREVIEW; not operational installer",
                "production_release_ready": False,
                "msi_unchanged_sha256": MSI_SHA,
                "artifacts": artifacts,
            },
            indent=2,
        )
    )
    print(json.dumps(artifacts, indent=2))


if __name__ == "__main__":
    main()

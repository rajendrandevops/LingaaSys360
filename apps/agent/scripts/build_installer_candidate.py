"""Build-only LAB MSI tooling. Never installs, enrolls, signs, publishes or repairs."""

import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
AUTHORING = ROOT / "apps/agent/packaging/windows/LingaaSys360Agent.wxs"
NS = {"w": "http://wixtoolset.org/schemas/v4/wxs"}


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pinned_file(path, digest):
    path = Path(path).resolve(strict=True)
    if not re.fullmatch(r"[0-9a-fA-F]{64}", digest) or sha256(path) != digest.lower():
        raise ValueError("Input checksum mismatch; nothing is authorized by a filename")
    return path


def check_agent(path):
    data = path.read_bytes()
    if len(data) < 64 or data[:2] != b"MZ":
        raise ValueError("Input is not a Windows executable")
    offset = struct.unpack_from("<I", data, 60)[0]
    if (
        offset + 6 > len(data)
        or data[offset : offset + 4] != b"PE\0\0"
        or struct.unpack_from("<H", data, offset + 4)[0] != 0x8664
    ):
        raise ValueError("Input must be a PE AMD64 Agent executable")


def inspect_authoring(path=AUTHORING):
    tree = ET.parse(path)
    package = tree.find("w:Package", NS)
    if package is None:
        raise ValueError("Expected existing WiX v4 Package")
    services = tree.findall(".//w:ServiceInstall", NS)
    files = tree.findall(".//w:File", NS)
    if (
        len(files) != 1
        or files[0].get("Source") != "$(var.AgentExePath)"
        or len(services) != 1
    ):
        raise ValueError("Authoring contract changed; review all build inputs")
    if (
        services[0].get("Account") != r"NT AUTHORITY\LocalService"
        or services[0].get("Start") != "demand"
    ):
        raise ValueError("LocalService staged demand-start contract changed")
    controls = tree.findall(".//w:ServiceControl", NS)
    if (
        len(controls) != 1
        or controls[0].get("Start") is not None
        or controls[0].get("Stop") != "both"
        or controls[0].get("Remove") != "uninstall"
    ):
        raise ValueError("MSI must not start an unprovisioned service")
    # Directory keypaths cannot use WiX auto-generated GUIDs (WIX0230).
    # These component identities are persistent resources, independent of version.
    explicit_guids = set()
    for component in tree.findall(".//w:Component", NS):
        file_keys = component.findall("w:File[@KeyPath='yes']", NS)
        registry_keys = component.findall(".//w:RegistryValue[@KeyPath='yes']", NS)
        directory_key = component.get("KeyPath") == "yes" or not (
            file_keys or registry_keys
        )
        guid = component.get("Guid", "")
        if guid == "*":
            if directory_key or component.findall("w:ODBCDataSource", NS):
                raise ValueError(
                    "WIX0230: directory/ODBC keypaths require stable explicit component GUIDs"
                )
        else:
            parsed = uuid.UUID(guid)
            if parsed.int == 0 or parsed in explicit_guids:
                raise ValueError("Component GUIDs must be nonzero and unique")
            explicit_guids.add(parsed)
        if component.get("KeyPath") == "yes" and (file_keys or registry_keys):
            raise ValueError(
                "Component cannot have both directory and file/registry KeyPaths"
            )
    # Never infer trustworthy authorization from the presence of a CustomAction.
    return {
        "authoring_sha256": sha256(path),
        "format": "MSI source, not a Setup EXE/bootstrapper",
        "scope": package.get("Scope"),
        "service_name": services[0].get("Name"),
        "service_staged_start": "demand; broker configures auto only after provisioning",
        "standard_removal": [
            item.attrib for item in tree.findall(".//w:ServiceControl", NS)
        ],
        "production_release_ready": False,
        "blockers": [
            "No qualified secure enrollment wizard/trusted broker",
            "Standard MSI service removal is not grant-gated",
            "Durable authorization/outcome and issuer/policy contract unqualified",
            "CLI recovery configuration is not integrated into MSI",
            "Signing and disposable native service/installer qualification required",
        ],
        "tools_on_path": {
            name: shutil.which(name) for name in ("wix", "dotnet", "signtool")
        },
    }


def run_tool(command, *, env, cwd, log, timeout=120):
    result = subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, timeout=timeout, check=False
    )
    log.write_bytes(result.stdout + result.stderr)
    if result.returncode:
        raise ValueError(
            "Build tool failed; retain the task-local log; no successful candidate receipt"
        )
    return result.stdout.decode("utf-8-sig").strip()


def msi_metadata(path):
    """Read MSI tables without invoking an installation or administrative install."""
    import msilib  # Python 3.12 on the approved Windows builder only.

    database = msilib.OpenDatabase(str(path), msilib.MSIDBOPEN_READONLY)

    def rows(query, columns):
        view = database.OpenView(query)
        try:
            view.Execute(None)
            values = []
            while (record := view.Fetch()) is not None:
                values.append([record.GetString(i) for i in range(1, columns + 1)])
            return values
        finally:
            view.Close()

    return {
        "properties": dict(rows("SELECT `Property`, `Value` FROM `Property`", 2)),
        "files": rows("SELECT `FileName`, `FileSize` FROM `File`", 2),
        "services": rows(
            "SELECT `Name`, `StartName`, `StartType`, `ServiceType` FROM `ServiceInstall`",
            4,
        ),
        "controls": rows("SELECT `Name`, `Event` FROM `ServiceControl`", 2),
        "media": rows("SELECT `Cabinet` FROM `Media`", 1),
    }


def build_lab(args):
    if not args.acknowledge_unsafe_lab_only:
        raise ValueError(
            "Explicit unsafe-lab-only acknowledgement required; production release stays blocked"
        )
    if sys.platform != "win32" or sys.version_info[:2] != (3, 12):
        raise ValueError("Approved Windows Python 3.12 builder required")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,39}", args.candidate_id):
        raise ValueError("Invalid candidate label")
    if not re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,5}", args.version):
        raise ValueError("Use a three-part MSI version")
    major, minor, build = map(int, args.version.split("."))
    if major > 255 or minor > 255 or build > 65535:
        raise ValueError("MSI version exceeds Windows Installer limits")
    agent = pinned_file(args.agent_exe, args.agent_sha256)
    check_agent(agent)
    pinned_file(AUTHORING, args.authoring_sha256)
    facts = inspect_authoring()
    wix = pinned_file(args.wix, args.wix_sha256)
    dotnet = pinned_file(args.dotnet, args.dotnet_sha256)
    if not re.fullmatch(r"4\.\d+\.\d+", args.wix_version):
        raise ValueError("A reviewed exact WiX 4.x.y toolchain is required")
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.dotnet_sdk):
        raise ValueError("Pin the approved .NET SDK version")
    if wix.name.lower() != "wix.exe" or dotnet.name.lower() != "dotnet.exe":
        raise ValueError("Use the explicitly approved WiX and dotnet executables")
    output = Path(args.output).resolve()
    protected = [
        Path(os.environ[name]).resolve()
        for name in ("ProgramData", "SystemRoot", "ProgramFiles", "ProgramFiles(x86)")
        if os.environ.get(name)
    ]
    if any(output == path or path in output.parents for path in protected):
        raise ValueError("Output cannot be in operational Windows/Agent directories")
    if output == ROOT or ROOT in output.parents or output.exists():
        raise ValueError(
            "Output must be a fresh external directory; overwriting is refused"
        )
    output.mkdir(parents=True, exist_ok=False)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("LINGAASYS_", "PG", "DATABASE_", "SMTP_"))
    }
    env.update(
        DOTNET_ROOT=str(dotnet.parent),
        DOTNET_CLI_TELEMETRY_OPTOUT="1",
        DOTNET_SKIP_FIRST_TIME_EXPERIENCE="1",
        DOTNET_NOLOGO="1",
    )
    version = run_tool(
        [str(wix), "--version"], env=env, cwd=output, log=output / "wix-version.log"
    )
    if version.split("+", 1)[0] != args.wix_version:
        raise ValueError("WiX version mismatch; no MSI build invoked")
    sdks = run_tool(
        [str(dotnet), "--list-sdks"],
        env=env,
        cwd=output,
        log=output / "dotnet-sdks.log",
    )
    if args.dotnet_sdk not in [
        line.split()[0] for line in sdks.splitlines() if line.strip()
    ]:
        raise ValueError("Approved .NET SDK not available; no MSI build invoked")
    # Freeze only these reviewed inputs; do not copy source trees or credentials.
    copied_agent = output / "AgentPayload.exe"
    shutil.copyfile(agent, copied_agent)
    if sha256(copied_agent) != args.agent_sha256.lower():
        raise ValueError("Agent changed while copying")
    source = output / "LabAgent.wxs"
    authoring_bytes = AUTHORING.read_bytes()
    if hashlib.sha256(authoring_bytes).hexdigest() != args.authoring_sha256.lower():
        raise ValueError("Authoring changed while freezing build inputs")
    authoring = ET.ElementTree(ET.fromstring(authoring_bytes))
    package = authoring.find("w:Package", NS)
    family = str(
        uuid.uuid5(
            uuid.NAMESPACE_URL,
            "lingaasys-agent-lab:"
            + args.candidate_id
            + ":"
            + facts["authoring_sha256"],
        )
    ).upper()
    package.set("Name", "LingaaSys∞ Agent LAB ONLY")
    package.set("UpgradeCode", family)
    ET.register_namespace("", NS["w"])
    authoring.write(source, encoding="utf-8", xml_declaration=True)
    msi = (
        output
        / f"LingaaSysAgent-{args.version}-{args.candidate_id}-LAB-UNSIGNED-x64.msi"
    )
    command = [
        str(wix),
        "build",
        str(source),
        "-arch",
        "x64",
        "-d",
        f"AgentVersion={args.version}",
        "-d",
        f"AgentExePath={copied_agent}",
        "-o",
        str(msi),
        "-intermediateFolder",
        str(output / "obj"),
    ]
    run_tool(command, env=env, cwd=output, log=output / "wix-build.log", timeout=300)
    metadata = msi_metadata(msi)
    properties = metadata["properties"]
    if (
        properties.get("ProductVersion") != args.version
        or properties.get("UpgradeCode", "").strip("{}").upper() != family
    ):
        raise ValueError("Compiled MSI identity mismatch; candidate unqualified")
    if (
        len(metadata["files"]) != 1
        or int(metadata["files"][0][1]) != copied_agent.stat().st_size
    ):
        raise ValueError("Compiled MSI file inventory mismatch")
    if metadata["services"] != [
        ["LingaaSys360Agent", r"NT AUTHORITY\LocalService", "3", "16"]
    ]:
        raise ValueError("Compiled service contract mismatch")
    if metadata["controls"] != [["LingaaSys360Agent", "162"]]:
        raise ValueError("Compiled MSI must not start an unprovisioned service")
    receipt = {
        "format": "LAB MSI only; no Setup EXE",
        "production_release_ready": False,
        "signing_performed": False,
        "authenticode_status": "not_checked",
        "native_installation_tested": False,
        "payload_extraction_hash_tested": False,
        "agent_sha256": sha256(copied_agent),
        "msi_sha256": sha256(msi),
        "msi_bytes": msi.stat().st_size,
        "command": command,
        "metadata": metadata,
        "source_readiness": facts,
    }
    (output / "lab-build-receipt.json").write_text(
        json.dumps(receipt, indent=2), encoding="utf-8"
    )
    msi.with_suffix(".msi.sha256").write_text(
        receipt["msi_sha256"] + "  " + msi.name + "\n", encoding="ascii"
    )
    return receipt


class BuildParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(
            2,
            "Invalid build arguments. No enrollment authorization is accepted by this tool.\n",
        )


def main(argv=None):
    parser = BuildParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inspect", action="store_true")
    mode.add_argument("--build-lab-msi", action="store_true")
    parser.add_argument("--acknowledge-unsafe-lab-only", action="store_true")
    for name in (
        "agent-exe",
        "agent-sha256",
        "authoring-sha256",
        "wix",
        "wix-sha256",
        "wix-version",
        "dotnet",
        "dotnet-sha256",
        "dotnet-sdk",
        "version",
        "candidate-id",
        "output",
    ):
        parser.add_argument("--" + name)
    args = parser.parse_args(argv)
    try:
        if args.inspect:
            print(json.dumps(inspect_authoring(), indent=2))
            return 0
        needed = (
            "agent_exe",
            "agent_sha256",
            "authoring_sha256",
            "wix",
            "wix_sha256",
            "wix_version",
            "dotnet",
            "dotnet_sha256",
            "dotnet_sdk",
            "version",
            "candidate_id",
            "output",
        )
        if any(getattr(args, name) is None for name in needed):
            raise ValueError(
                "Missing explicit build input pins or output; no build performed"
            )
        print(json.dumps(build_lab(args), indent=2))
        return 0
    except (
        OSError,
        ValueError,
        ET.ParseError,
        subprocess.SubprocessError,
        ImportError,
    ):
        print(
            json.dumps(
                {
                    "status": "BLOCKED",
                    "production_release_ready": False,
                    "detail": "Prerequisite, pin, output or verification failure. No installation or publication performed. Retain any task-local logs and partial output for review.",
                }
            )
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

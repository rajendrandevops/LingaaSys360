"""Offline native DLL + isolated MSI builder. Never executes an installer.

Requires independently approved, hash-pinned MSVC/SDK/WiX tooling. No download,
tool install, source-tree build output, signing, publication or msiexec path.
"""

import argparse
import ctypes
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from build_installer_candidate import (
    check_agent,
    inspect_authoring,
    pinned_file,
    run_tool,
)

ROOT = Path(__file__).resolve().parents[3]
NATIVE = ROOT / "apps/agent/packaging/windows/native"
FRAGMENT = ROOT / "apps/agent/packaging/windows/ManagedLifecycleGate.wxs"
NS = {"w": "http://wixtoolset.org/schemas/v4/wxs"}
EXPORTS = {
    "PrepareManagedLifecycle",
    "BeginManagedLifecycle",
    "RecordManagedRecovery",
    "RecordManagedOutcome",
}
sys.path.insert(0, str(ROOT / "apps/agent/src"))
from lingaasys_agent.msi_execute_authorization import validate_execute_sequence


def exports(path):
    raw = Path(path).read_bytes()
    if len(raw) < 128 or raw[:2] != b"MZ":
        raise ValueError("NATIVE_DLL_FORMAT_REJECTED")
    pe = struct.unpack_from("<I", raw, 60)[0]
    if pe + 264 > len(raw) or raw[pe : pe + 4] != b"PE\0\0":
        raise ValueError("NATIVE_DLL_FORMAT_REJECTED")
    machine, count = struct.unpack_from("<HH", raw, pe + 4)
    optional, characteristics = struct.unpack_from("<HH", raw, pe + 20)
    if (
        machine != 0x8664
        or count > 96
        or not characteristics & 0x2000
        or struct.unpack_from("<H", raw, pe + 24)[0] != 0x20B
    ):
        raise ValueError("NATIVE_DLL_X64_REQUIRED")
    sections = pe + 24 + optional
    if sections + count * 40 > len(raw):
        raise ValueError("NATIVE_DLL_FORMAT_REJECTED")

    def offset(rva, size=1):
        for i in range(count):
            row = sections + 40 * i
            virtual_size, address, disk_size, disk = struct.unpack_from(
                "<IIII", raw, row + 8
            )
            if (
                address <= rva
                and rva + size <= address + min(virtual_size, disk_size)
                and disk + (rva - address) + size <= len(raw)
            ):
                return disk + rva - address
        raise ValueError("NATIVE_DLL_RVA_REJECTED")

    export_rva, _export_size = struct.unpack_from("<II", raw, pe + 24 + 112)
    start = offset(export_rva, 40)
    names_count, names_rva = (
        struct.unpack_from("<II", raw, start + 24)[0],
        struct.unpack_from("<I", raw, start + 32)[0],
    )
    if not 0 < names_count <= 64:
        raise ValueError("NATIVE_DLL_EXPORTS_REJECTED")
    names = set()
    for i in range(names_count):
        rva = struct.unpack_from("<I", raw, offset(names_rva + 4 * i, 4))[0]
        pos = offset(rva)
        end = raw.find(b"\0", pos, min(len(raw), pos + 128))
        if end < 0:
            raise ValueError("NATIVE_DLL_EXPORTS_REJECTED")
        names.add(raw[pos:end].decode("ascii", errors="strict"))
    if names != EXPORTS:
        raise ValueError("NATIVE_DLL_EXPORTS_REJECTED")
    return names


def freeze_authoring(agent, dll, output):
    inspect_authoring()
    tree = ET.parse(ROOT / "apps/agent/packaging/windows/LingaaSys360Agent.wxs")
    package = tree.find("w:Package", NS)
    package.set("Name", "LingaaSys Agent NATIVE GATE CANDIDATE - NOT RELEASED")
    package.set("UpgradeCode", str(uuid.uuid4()).upper())
    # Do not schedule old-product removal before the authorization gate. This
    # changes only the isolated copy. Legacy cached products remain unsupported.
    package.find("w:MajorUpgrade", NS).set("Schedule", "afterInstallExecute")
    for node in ET.parse(FRAGMENT).find("w:Fragment", NS):
        package.append(node)
    target = output / "candidate.wxs"
    ET.register_namespace("", NS["w"])
    tree.write(target, encoding="utf-8", xml_declaration=True)
    return target


def inspect_msi(path, dll, output):
    import _msi

    db = _msi.OpenDatabase(str(path), _msi.MSIDBOPEN_READONLY)

    def rows(sql, fields):
        view = db.OpenView(sql)
        view.Execute(None)
        data = []
        while (record := view.Fetch()) is not None:
            data.append([record.GetString(i) for i in range(1, fields + 1)])
        view.Close()
        return data

    sequence = [
        (name, condition, int(number))
        for name, condition, number in rows(
            "SELECT `Action`,`Condition`,`Sequence` FROM `InstallExecuteSequence`", 3
        )
    ]
    actions = rows("SELECT `Action`,`Type`,`Source`,`Target` FROM `CustomAction`", 4)
    facts = validate_execute_sequence(
        sequence,
        {row[0]: int(row[1]) for row in actions},
        targets={row[0]: (row[2], row[3]) for row in actions},
    )
    if {row[0] for row in actions} != {
        "ManagedLifecyclePrepare",
        "ManagedLifecycleBegin",
        "ManagedLifecycleRecovery",
        "ManagedLifecycleOutcome",
    }:
        raise ValueError("MSI_EXTRA_NATIVE_ACTION_REJECTED")
    hidden = (
        dict(rows("SELECT `Property`,`Value` FROM `Property`", 2))
        .get("MsiHiddenProperties", "")
        .split(";")
    )
    if not {
        "ManagedLifecycleBegin",
        "ManagedLifecycleRecovery",
        "ManagedLifecycleOutcome",
    }.issubset(hidden):
        raise ValueError("MSI_LOG_PRIVACY_REJECTED")
    export = output / "binary-export"
    export.mkdir()
    export_binary_table(path, export)
    digest = hashlib.sha256(dll.read_bytes()).hexdigest()
    if not any(
        p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest() == digest
        for p in export.rglob("*")
    ):
        raise ValueError("MSI_NATIVE_PAYLOAD_MISMATCH")
    return {
        **facts,
        "sequence": sequence,
        "actions": actions,
        "embedded_dll_sha256": digest,
        "executed": False,
    }


def export_binary_table(path, output):
    """MsiDatabaseExportW is metadata export, never an installation action."""
    import _msi

    path, output = Path(path).resolve(), Path(output).resolve()
    temp = Path(os.environ["TEMP"]).resolve()
    if (
        not path.is_relative_to(temp)
        or not output.is_relative_to(temp)
        or not output.is_dir()
        or any(output.iterdir())
    ):
        raise ValueError("OWNED_EMPTY_TEMP_EXPORT_REQUIRED")
    metadata = _msi.OpenDatabase(str(path), _msi.MSIDBOPEN_READONLY)
    view = metadata.OpenView("SELECT `Name` FROM `Binary`")
    view.Execute(None)
    first, extra = view.Fetch(), view.Fetch()
    if (
        first is None
        or extra is not None
        or first.GetString(1) != "QualifiedLifecycleCa"
    ):
        view.Close()
        raise ValueError("MSI_BINARY_TABLE_REJECTED")
    view.Close()
    del view, metadata
    library = ctypes.WinDLL(
        str(Path(__import__("os").environ["SystemRoot"]) / "System32/msi.dll"),
        winmode=0x800,
    )
    opening, exporting, closing = (
        library.MsiOpenDatabaseW,
        library.MsiDatabaseExportW,
        library.MsiCloseHandle,
    )
    opening.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint),
    ]
    opening.restype = ctypes.c_uint
    exporting.argtypes = [
        ctypes.c_uint,
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
    ]
    exporting.restype = ctypes.c_uint
    closing.argtypes = [ctypes.c_uint]
    closing.restype = ctypes.c_uint
    handle = ctypes.c_uint()
    if opening(str(path), None, ctypes.byref(handle)) != 0:
        raise RuntimeError("MSI_READONLY_OPEN_FAILED")
    try:
        if exporting(handle.value, "Binary", str(output), "Binary.idt") != 0:
            raise RuntimeError("MSI_READONLY_EXPORT_FAILED")
    finally:
        closing(handle.value)


class NativeToolchainIncomplete(ValueError):
    def __init__(self, components):
        super().__init__("NATIVE_TOOLCHAIN_INCOMPLETE")
        # Fixed component labels only. Do not echo manifest paths/other values.
        self.components = tuple(components)


def toolchain_requirements(compiler, vc, sdk, version):
    """Expected existing x64 MSVC/static-CRT + Windows SDK files; no writes."""
    compiler, vc, sdk = Path(compiler), Path(vc), Path(sdk)
    required = {"MSVC cl.exe": compiler}
    for name in ("link.exe", "c1xx.dll", "c2.dll"):
        required["MSVC " + name] = compiler.parent / name
    for name in ("string", "vector", "array"):
        required["MSVC C++ header " + name] = vc / "include" / name
    for name in ("libcmt.lib", "libcpmt.lib", "libvcruntime.lib"):
        required["MSVC x64 " + name] = vc / "lib/x64" / name
    for name in (
        "windows.h",
        "msi.h",
        "msiquery.h",
        "wintrust.h",
        "softpub.h",
        "wincrypt.h",
        "shlobj.h",
        "aclapi.h",
    ):
        required["Windows SDK header " + name] = sdk / "Include" / version / "um" / name
    required["Windows SDK shared basetsd.h"] = (
        sdk / "Include" / version / "shared/basetsd.h"
    )
    required["Windows SDK shared bcrypt.h"] = (
        sdk / "Include" / version / "shared/bcrypt.h"
    )
    required["Windows SDK UCRT corecrt.h"] = (
        sdk / "Include" / version / "ucrt/corecrt.h"
    )
    required["Windows SDK x64 libucrt.lib"] = (
        sdk / "Lib" / version / "ucrt/x64/libucrt.lib"
    )
    for name in (
        "msi.lib",
        "bcrypt.lib",
        "wintrust.lib",
        "crypt32.lib",
        "advapi32.lib",
        "shell32.lib",
        "ole32.lib",
        "kernel32.lib",
    ):
        required["Windows SDK x64 " + name] = sdk / "Lib" / version / "um/x64" / name
    return required


def require_toolchain_layout(compiler, vc, sdk, version):
    required = toolchain_requirements(compiler, vc, sdk, version)
    missing = [name for name, path in required.items() if not path.is_file()]
    if missing:
        raise NativeToolchainIncomplete(missing)


def build(args):
    tools = json.loads(Path(args.tools).read_text(encoding="utf-8"))
    required = {
        "cl",
        "cl_sha256",
        "vc_root",
        "sdk_root",
        "sdk_version",
        "wix",
        "wix_sha256",
    }
    if set(tools) != required or not re.fullmatch(
        r"10\.0\.\d+\.0", tools["sdk_version"]
    ):
        raise ValueError("NATIVE_TOOL_POLICY_REJECTED")
    compiler = Path(tools["cl"]).resolve()
    wix = Path(tools["wix"]).resolve()
    if compiler.name.lower() != "cl.exe" or wix.name.lower() != "wix.exe":
        raise ValueError("NATIVE_TOOL_POLICY_REJECTED")
    vc, sdk = Path(tools["vc_root"]).resolve(), Path(tools["sdk_root"]).resolve()
    require_toolchain_layout(compiler, vc, sdk, tools["sdk_version"])
    compiler = pinned_file(compiler, tools["cl_sha256"])
    wix = pinned_file(wix, tools["wix_sha256"])
    includes = [vc / "include"] + [
        sdk / "Include" / tools["sdk_version"] / p for p in ("ucrt", "shared", "um")
    ]
    libraries = [vc / "lib/x64"] + [
        sdk / "Lib" / tools["sdk_version"] / p / "x64" for p in ("ucrt", "um")
    ]
    if not all(p.is_dir() for p in includes + libraries):
        raise ValueError("NATIVE_SDK_REQUIRED")
    output = Path(args.output).resolve()
    if output.exists() or not output.is_relative_to(Path(os.environ["TEMP"]).resolve()):
        raise ValueError("NEW_TEMP_BUILD_DIRECTORY_REQUIRED")
    for parent in output.parents:
        if parent.is_symlink() or parent.is_junction():
            raise ValueError("NATIVE_BUILD_REPARSE_REJECTED")
    output.mkdir(parents=True)
    source = output / "source"
    source.mkdir()
    inputs = {}
    for p in NATIVE.iterdir():
        if p.is_file():
            raw = p.read_bytes()
            (source / p.name).write_bytes(raw)
            inputs[p.name] = hashlib.sha256(raw).hexdigest()
    dll = output / "LingaaSysManagedLifecycleCA.dll"
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("LINGAASYS_", "PG", "DATABASE_"))
    }
    env["PATH"] = (
        str(compiler.parent)
        + os.pathsep
        + str(Path(os.environ["SystemRoot"]) / "System32")
    )
    env["INCLUDE"] = ";".join(map(str, includes))
    env["LIB"] = ";".join(map(str, libraries))
    command = [
        str(compiler),
        "/nologo",
        "/LD",
        "/std:c++17",
        "/EHsc",
        "/MT",
        "/W4",
        "/WX",
        "/O2",
        "/GS",
        "/guard:cf",
        "/sdl",
        "/DUNICODE",
        "/D_UNICODE",
        "/D_WIN32_WINNT=0x0A00",
    ]
    command += [
        str(source / p)
        for p in ("ManagedLifecycleCA.cpp", "NativePeer.cpp", "NativePermit.cpp")
    ]
    command += [
        "/link",
        "/OUT:" + str(dll),
        "/DEF:" + str(source / "ManagedLifecycleCA.def"),
        "/DYNAMICBASE",
        "/NXCOMPAT",
        "/HIGHENTROPYVA",
        "/DEPENDENTLOADFLAG:0x800",
        "/guard:cf",
        "msi.lib",
        "bcrypt.lib",
        "wintrust.lib",
        "crypt32.lib",
        "advapi32.lib",
        "shell32.lib",
        "ole32.lib",
    ]
    run_tool(command, env=env, cwd=output, log=output / "native-build.log", timeout=300)
    exports(dll)
    agent = pinned_file(args.agent, args.agent_sha256)
    check_agent(agent)
    frozen_agent = output / "Agent.exe"
    shutil.copyfile(agent, frozen_agent)
    authoring = freeze_authoring(frozen_agent, dll, output)
    msi = output / "LingaaSys-Phase2N-NATIVE-GATE-UNQUALIFIED.msi"
    run_tool(
        [
            str(wix),
            "build",
            str(authoring),
            "-arch",
            "x64",
            "-d",
            "AgentVersion=0.1.0",
            "-d",
            f"AgentExePath={frozen_agent}",
            "-d",
            f"QualifiedLifecycleCaDll={dll}",
            "-o",
            str(msi),
            "-intermediateFolder",
            str(output / "wix-obj"),
        ],
        env=env,
        cwd=output,
        log=output / "wix-build.log",
        timeout=300,
    )
    facts = inspect_msi(msi, dll, output)
    receipt = {
        "sources": inputs,
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "msi_sha256": hashlib.sha256(msi.read_bytes()).hexdigest(),
        "native_execution_tested": False,
        "production_ready": False,
        "static_inspection": facts,
    }
    (output / "build-receipt.json").write_text(
        json.dumps(receipt, indent=2), encoding="utf-8"
    )


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "NATIVE_BUILD_ARGUMENT_REJECTED\n")


def main():
    parser = Parser()
    parser.add_argument("--tools", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--agent", required=True)
    parser.add_argument("--agent-sha256", required=True)
    args = parser.parse_args()
    try:
        build(args)
    except NativeToolchainIncomplete as error:
        parser.exit(
            2,
            json.dumps(
                {
                    "code": "NATIVE_TOOLCHAIN_INCOMPLETE",
                    "missing_components": error.components,
                }
            )
            + "\n",
        )
    except Exception:  # noqa: BLE001 - no caller values/tool diagnostics on stdout
        parser.exit(2, "NATIVE_BUILD_BLOCKED_REVIEW_TOOL_OR_BUILD_LOG\n")


if __name__ == "__main__":
    main()

from __future__ import annotations

from pathlib import Path

from lingaasys_agent import __version__


def read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def test_centralized_version_used_in_build_outputs():
    spec = read("apps/agent/pyinstaller.spec")
    script = read("apps/agent/scripts/build_windows.ps1")
    assert "AGENT_VERSION" in spec
    assert "LingaaSys360Agent-{AGENT_VERSION}-x64" in spec
    assert "LingaaSys360Agent-$Version-x64.exe" in script
    assert f'__version__ = "{__version__}"' in read("apps/agent/src/lingaasys_agent/__init__.py")


def test_build_output_name_includes_version_platform_architecture():
    script = read("apps/agent/scripts/build_windows.ps1")
    assert "LingaaSys360Agent-$Version-x64.exe" in script
    assert "windows-x64-$Version-exe" in script
    assert "platform = \"windows\"" in script
    assert "architecture = \"x64\"" in script


def test_package_config_excludes_sensitive_inputs():
    spec = read("apps/agent/pyinstaller.spec")
    lowered = spec.lower()
    assert "local-certs" in spec
    assert '".env"' in spec
    assert "tests" in lowered
    assert "enrollment_token" not in lowered
    assert "agent_credential" not in lowered
    assert "device credential" in lowered


def test_windows_build_script_refuses_unsupported_host_and_uses_isolated_env():
    script = read("apps/agent/scripts/build_windows.ps1")
    assert '[PlatformID]::Win32NT' in script
    assert "python -m venv" in script
    assert "Python 3.12 is required" in script
    assert "pyinstaller.spec" in script


def test_installer_config_references_programfiles_and_programdata():
    wxs = read("apps/agent/packaging/windows/LingaaSys360Agent.wxs")
    assert "ProgramFiles64Folder" in wxs
    assert "CommonAppDataFolder" in wxs
    assert "LingaaSys360Agent" in wxs
    assert "LocalService" in wxs
    assert "ServiceInstall" in wxs
    assert "ServiceControl" in wxs


def test_installer_config_contains_no_static_secrets_or_identity():
    wxs = read("apps/agent/packaging/windows/LingaaSys360Agent.wxs").lower()
    forbidden = [
        "enrollment_token",
        "agent_credential",
        "device credential",
        "employee_id",
        "department_id",
        "password=",
        "secret=",
    ]
    assert all(item not in wxs for item in forbidden)


def test_artifact_manifest_workflow_documented_without_fake_release():
    readme = read("apps/agent/packaging/windows/README.md")
    assert "manifest.json" in read("apps/agent/scripts/build_windows.ps1")
    assert "No MSI was built or tested" in readme
    assert "Do not claim MSI validation" in readme

"""Authoring sequencing, no Windows Installer execution."""

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "apps/agent/packaging/windows/LingaaSys360Agent.wxs"
NS = {"w": "http://wixtoolset.org/schemas/v4/wxs"}


def test_registration_cannot_autostart_during_partial_provisioning_or_reboot():
    service = ET.parse(SOURCE).find(".//w:ServiceInstall", NS)
    assert service.get("Start") == "demand"
    assert service.get("Account") == r"NT AUTHORITY\LocalService"


def test_msi_does_not_start_service_before_enrollment():
    control = ET.parse(SOURCE).find(".//w:ServiceControl", NS)
    assert control.get("Start") is None
    assert control.get("Stop") == "both"
    assert control.get("Remove") == "uninstall"


@pytest.mark.parametrize("change", ["auto", "start"])
def test_builder_refuses_reintroduction_of_unsafe_startup(tmp_path, change):
    from test_installer_build_readiness import builder

    tree = ET.parse(SOURCE)
    if change == "auto":
        tree.find(".//w:ServiceInstall", NS).set("Start", "auto")
    else:
        tree.find(".//w:ServiceControl", NS).set("Start", "install")
    path = tmp_path / "unsafe.wxs"
    tree.write(path, encoding="utf-8")
    with pytest.raises(ValueError):
        builder.inspect_authoring(path)

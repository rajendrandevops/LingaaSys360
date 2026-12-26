"""Static CI safety contracts; never invoke Jenkins, a shell or a publisher."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def pipeline():
    return (ROOT / "Jenkinsfile").read_text(encoding="utf-8-sig")


def test_development_pipeline_has_no_remote_transfer_or_publication():
    source = pipeline()
    scripts = re.findall(r"sh\s+'''(.*?)'''|sh\s+'([^'\n]+)'", source, re.DOTALL)
    assert scripts, "Expected explicit validation commands for static inspection"
    for triple, single in scripts:
        assert not re.search(
            r"\b(?:scp|sftp|rsync|ssh|sshpass)\b|"
            r"\b(?:docker|podman|git|npm)\s+(?:push|publish)\b|"
            r"\b(?:curl|wget)\b",
            triple or single,
            re.IGNORECASE,
        ), "Ordinary development CI must not contact a release target"
    assert not re.search(
        r"\b(?:archiveArtifacts|sshPublisher|publishOverSsh|withCredentials)\s*\(?",
        source,
    ), "No release credential or publication step belongs in validation CI"


def test_every_frontend_build_uses_the_same_origin_api():
    source = pipeline()
    targets = re.findall(r"VITE_API_BASE_URL\s*=\s*['\"]([^'\"]+)['\"]", source)
    assert targets and all(target == "/api/v1" for target in targets)
    assert source.index("VITE_API_BASE_URL") < source.index("stages {")
    assert not re.search(r"https?://(?:\d{1,3}\.){3}\d{1,3}", source)


def test_development_stages_cannot_become_a_parameter_enabled_release():
    source = pipeline()
    stages = re.findall(r"stage\('([^']+)'\)", source)
    assert stages == [
        "Environment",
        "Frontend Dependencies",
        "Frontend Check",
        "Backend Setup",
        "Python Ruff",
        "Python Fixture Tests",
    ]
    assert not re.search(r"\b(?:booleanParam|choice|password)\s*\(", source)
    assert "/opt/lingaasys360/releases" not in source
    assert ".ssh/" not in source


def test_dependency_install_does_not_send_an_advisory_audit():
    source = pipeline()
    commands = re.findall(r"sh\s+'(npm ci[^']*)'", source)
    assert len(commands) == 1
    for flag in ("--no-audit", "--ignore-scripts", "--no-fund"):
        assert flag in commands[0]

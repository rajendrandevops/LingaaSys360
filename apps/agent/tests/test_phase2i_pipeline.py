"""No compiler or installer execution in unit tests."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "pipeline", ROOT / "apps/agent/scripts/build_phase2i_candidate.py"
)
pipeline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pipeline)


def test_plan_does_not_claim_signing_or_native_release(capsys):
    assert pipeline.main(["--plan"]) == 0
    assert '"production_ready": false' in capsys.readouterr().out
    assert not any(pipeline.gate().values())


def test_requires_all_explicit_pins_and_lab_ack(capsys):
    assert pipeline.main([]) == 2
    assert "BUILD_INPUTS_REQUIRED" in capsys.readouterr().out


def test_output_is_fresh_external_and_not_operational(tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        pipeline.fresh_output(ROOT / "new-output")
    with pytest.raises(ValueError):
        pipeline.fresh_output(tmp_path)
    monkeypatch.setenv("ProgramData", str(tmp_path))
    with pytest.raises(ValueError):
        pipeline.fresh_output(tmp_path / "new")


def test_arguments_never_echo_signing_or_enrollment_values(capsys):
    with pytest.raises(SystemExit):
        pipeline.main(["--token", "SYNTHETIC-SECRET"])
    assert "SYNTHETIC-SECRET" not in capsys.readouterr().err

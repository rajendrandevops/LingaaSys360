from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SERVICE_NAME = "LingaaSys360Agent"
SERVICE_DISPLAY_NAME = "LingaaSys360 Agent"
SERVICE_DESCRIPTION = "LingaaSys360 endpoint management agent."
WINDOWS_VENDOR_DIR = "LingaaSys360"
WINDOWS_AGENT_DIR = "Agent"


@dataclass(frozen=True)
class WindowsLayout:
    program_files_root: Path
    program_data_root: Path
    install_dir: Path
    state_dir: Path
    log_dir: Path


def windows_program_data_root() -> Path:
    return Path(os.environ.get("ProgramData", r"C:\ProgramData"))


def windows_program_files_root() -> Path:
    return Path(os.environ.get("ProgramFiles", r"C:\Program Files"))


def windows_layout() -> WindowsLayout:
    program_files_root = (
        windows_program_files_root() / WINDOWS_VENDOR_DIR / WINDOWS_AGENT_DIR
    )
    program_data_root = (
        windows_program_data_root() / WINDOWS_VENDOR_DIR / WINDOWS_AGENT_DIR
    )
    return WindowsLayout(
        program_files_root=program_files_root,
        program_data_root=program_data_root,
        install_dir=program_files_root,
        state_dir=program_data_root / "state",
        log_dir=program_data_root / "logs",
    )


def ensure_windows_state_layout(layout: WindowsLayout | None = None) -> WindowsLayout:
    layout = layout or windows_layout()
    layout.state_dir.mkdir(parents=True, exist_ok=True)
    layout.log_dir.mkdir(parents=True, exist_ok=True)
    return layout

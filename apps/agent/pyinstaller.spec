# LingaaSys360 Agent Windows executable build specification.
# Build on Windows only:
#   pyinstaller apps/agent/pyinstaller.spec --clean --noconfirm
# This spec intentionally excludes repository secrets, local certificates,
# development databases, enrollment tokens, and device credentials.

import re
from pathlib import Path

ROOT = Path.cwd()
AGENT_SRC = ROOT / "apps" / "agent" / "src"
VERSION_TEXT = (AGENT_SRC / "lingaasys_agent" / "__init__.py").read_text(encoding="utf-8")
AGENT_VERSION = re.search(r'__version__ = "([^"]+)"', VERSION_TEXT).group(1)

block_cipher = None

a = Analysis(
    [str(ROOT / "apps" / "agent" / "entrypoint.py")],
    pathex=[str(AGENT_SRC)],
    binaries=[],
    datas=[],
    hiddenimports=[
        "lingaasys_agent.windows.service",
        "lingaasys_agent.windows.win32_service",
        "servicemanager",
        "win32service",
        "win32event",
        "win32serviceutil",
        "psutil",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "local-certs",
        ".env",
        "apps.api",
        "apps.web",
        "tests",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name=f"LingaaSys360Agent-{AGENT_VERSION}-x64",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

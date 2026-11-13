# LingaaSys360 Agent Windows build script.
# Run on a Windows build host from the repository root:
#   Run from an authorized PowerShell environment; do not change system policy.

$ErrorActionPreference = "Stop"

if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
  throw "LingaaSys360 Windows Agent build must run on Windows."
}

$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..\..")
Set-Location $RepoRoot

$Version = & python -c "import pathlib,tomllib; print(tomllib.loads(pathlib.Path('apps/agent/pyproject.toml').read_text(encoding='utf-8'))['project']['version'])"
if (-not $Version) { throw "Unable to determine agent version." }

$PythonVersion = & python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
if ($PythonVersion -ne "3.12") { throw "Python 3.12 is required for the Windows Agent build." }

$Venv = Join-Path $RepoRoot ".agent-build-venv"
if (-not (Test-Path $Venv)) {
  python -m venv $Venv
}
$Python = Join-Path $Venv "Scripts\python.exe"
& $Python -m pip install --upgrade pip
& $Python -m pip install -e "apps/agent[windows,build,dev]"
if ($LASTEXITCODE -ne 0) { throw "Agent build dependencies failed." }
# The existing agent integration test imports the API and its test dependencies.
& $Python -m pip install -e "apps/api[dev]"
if ($LASTEXITCODE -ne 0) { throw "Agent integration-test dependencies failed." }

$env:PYTHONPATH = "apps/agent/src;apps/api"
& $Python -m pytest apps/agent/tests
if ($LASTEXITCODE -ne 0) { throw "Agent tests failed; no artifact will be built." }

$OutputDir = Join-Path $RepoRoot "apps\agent\dist\windows"
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
& $Python -m PyInstaller apps/agent/pyinstaller.spec --clean --noconfirm --distpath $OutputDir
if ($LASTEXITCODE -ne 0) { throw "Agent executable build failed." }

$ExeName = "LingaaSys360Agent-$Version-x64.exe"
$BuiltExe = Join-Path $OutputDir "LingaaSys360Agent-$Version-x64.exe"
if (-not (Test-Path $BuiltExe)) {
  throw "Expected build output was not produced: $ExeName"
}

$Hash = (Get-FileHash -Algorithm SHA256 $BuiltExe).Hash.ToLowerInvariant()
$Manifest = @{
  artifacts = @(
    @{
      id = "windows-x64-$Version-exe"
      platform = "windows"
      architecture = "x64"
      version = $Version
      filename = $ExeName
      status = "draft"
      sha256 = $Hash
      created_at = (Get-Date).ToUniversalTime().ToString("o")
      published_at = $null
    }
  )
}
$Manifest | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 (Join-Path $OutputDir "manifest.json")
Write-Host "Built $ExeName"
Write-Host "SHA-256 $Hash"

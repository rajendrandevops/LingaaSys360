# Starts only repository development processes. Never installs or migrates.
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $repoRoot '.venv\Scripts\python.exe'
$vitePath = Join-Path $repoRoot 'node_modules\vite\bin\vite.js'
$apiProcess = $null
$webProcess = $null
$originalLocation = Get-Location

try {
    Set-Location -LiteralPath $repoRoot
    foreach ($requiredPath in @($pythonPath, $vitePath, (Join-Path $repoRoot 'apps\api\.env'))) {
        if (-not (Test-Path -LiteralPath $requiredPath)) {
            throw 'Missing development prerequisites. Follow docs/windows-development.md.'
        }
    }
    $nodePath = (Get-Command node.exe -ErrorAction Stop).Source
    foreach ($port in @(8000, 5173)) {
        $listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
        if ($listener) { throw "Port $port is occupied. Stop its owner deliberately before starting." }
    }
    & $pythonPath -B scripts/check_db_revision.py
    if ($LASTEXITCODE -ne 0) { throw 'Read-only database revision check failed. No migration was run.' }

    # Foreground console output; no reload worker, so each PID owns its server.
    $apiProcess = Start-Process -FilePath $pythonPath -ArgumentList @(
        '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000'
    ) -WorkingDirectory (Join-Path $repoRoot 'apps\api') -NoNewWindow -PassThru
    $deadline = (Get-Date).AddSeconds(30)
    $healthy = $false
    while ((Get-Date) -lt $deadline) {
        if ($apiProcess.HasExited) { throw 'FastAPI exited before becoming healthy.' }
        try {
            $health = Invoke-WebRequest -Uri 'http://127.0.0.1:8000/api/v1/health' -UseBasicParsing -TimeoutSec 1
            if ($health.StatusCode -eq 200) { $healthy = $true; break }
        } catch { Start-Sleep -Milliseconds 250 }
    }
    if (-not $healthy) { throw 'FastAPI health check timed out.' }
    $webProcess = Start-Process -FilePath $nodePath -ArgumentList @(
        ('"' + $vitePath + '"'), '--host', '127.0.0.1', '--port', '5173', '--strictPort'
    ) -WorkingDirectory (Join-Path $repoRoot 'apps\web') -NoNewWindow -PassThru
    Write-Host 'Web: http://127.0.0.1:5173/#/login | API: http://127.0.0.1:8000/docs'
    Write-Host 'Press Ctrl+C to stop both development servers. PostgreSQL is left running.'
    while (-not $apiProcess.HasExited -and -not $webProcess.HasExited) {
        Start-Sleep -Milliseconds 500
    }
    throw 'A development server exited. Both owned servers will be stopped.'
} finally {
    foreach ($ownedProcess in @($webProcess, $apiProcess)) {
        if ($null -ne $ownedProcess -and -not $ownedProcess.HasExited) {
            Stop-Process -InputObject $ownedProcess -ErrorAction SilentlyContinue
        }
    }
    Set-Location -LiteralPath $originalLocation.Path
}

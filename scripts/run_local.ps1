param(
    [int]$Port = 8787
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".env")) {
    python scripts/init_env.py
}
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
    & ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r backend\requirements.txt
}

$env:PYTHONPATH = Join-Path $root "backend"
Write-Host "Codex Clock backend: http://127.0.0.1:$Port"
Write-Host "PWA:                 http://127.0.0.1:$Port/"
& ".venv\Scripts\python.exe" -m uvicorn app.main:create_default_app --factory --host 127.0.0.1 --port $Port

param(
    [string]$Command = "run"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$env:PYTHONPATH = Join-Path $root "collector"
python -m codex_clock_collector $Command

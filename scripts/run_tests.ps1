param(
    [string]$Filter = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
    & ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r backend\requirements-dev.txt
}

if (-not (& ".venv\Scripts\python.exe" -c "import webview, pystray, PIL" 2>$null)) {
    & ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --no-cache-dir -r desktop\requirements.txt
}
$env:PYTHONPATH = $root + ";" + (Join-Path $root "backend") + ";" + (Join-Path $root "collector")
$env:PYTHONIOENCODING = "utf-8"
New-Item -ItemType Directory -Force ".pytest-tmp" | Out-Null
$env:TMP = (Join-Path $root ".pytest-tmp")
$env:TEMP = $env:TMP
$env:TMPDIR = $env:TMP

$paths = @("backend\tests", "collector\tests", "tests\integration", "desktop\tests")
if ($Filter) { $paths = @($Filter) }

& ".venv\Scripts\python.exe" -m pytest @paths -q --basetemp=.pytest-tmp\run -p no:cacheprovider

param(
    [string]$PhoneIP = "",
    [int]$HttpsPort = 8443,
    [switch]$SkipPhone,
    [switch]$SkipShortcuts
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "===============================================" -ForegroundColor Cyan
Write-Host "  Codex Clock — Windows One-Click Setup Wizard " -ForegroundColor Cyan
Write-Host "===============================================" -ForegroundColor Cyan
Write-Host ""

# 1. Unblock downloaded files (removes Windows Mark-of-the-Web security warnings) & check prerequisites
Write-Host "[1/6] Unblocking project files & checking prerequisites..." -ForegroundColor Yellow
Get-ChildItem -LiteralPath $root -Recurse -File -ErrorAction SilentlyContinue | Unblock-File -ErrorAction SilentlyContinue
$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    throw "Python 3.11+ is required and must be on PATH. Install Python first, then rerun Setup Codex Clock.cmd."
}
Write-Host "  Python:  $($pythonCmd.Source)"

$runtimes = & dotnet --list-runtimes 2>$null
if ($LASTEXITCODE -ne 0 -or -not ($runtimes -match "Microsoft\.WindowsDesktop\.App\s+(8|9|10)\.")) {
    Write-Warning ".NET Desktop Runtime 8+ not detected (needed for the Windows desktop window)."
} else {
    Write-Host "  .NET:    WindowsDesktop Runtime detected"
}

$webview2 = (Test-Path "${env:ProgramFiles(x86)}\Microsoft\EdgeWebView\Application") -or (Test-Path "$env:ProgramFiles\Microsoft\EdgeWebView\Application")
if (-not $webview2) {
    Write-Warning "Microsoft Edge WebView2 Runtime not detected (needed for the Windows desktop window)."
} else {
    Write-Host "  WebView2: installed"
}

# 2. Initialize .env and virtual environment
Write-Host ""
Write-Host "[2/6] Initializing .env and Python environment..." -ForegroundColor Yellow
if (-not (Test-Path ".env")) {
    & $pythonCmd.Source (Join-Path $root "scripts\init_env.py")
    if ($LASTEXITCODE -ne 0) { throw "Failed to initialize .env." }
    Write-Host "  Created .env with fresh random UPLOAD_TOKEN and VIEW_TOKEN."
} else {
    Write-Host "  Existing .env preserved."
}

$venvPython = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
    Write-Host "  Creating .venv and installing backend + desktop dependencies..."
    & $pythonCmd.Source -m venv (Join-Path $root ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Failed to create .venv." }
    & $venvPython -m pip install --disable-pip-version-check -r (Join-Path $root "backend\requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Failed to install backend dependencies." }
    & $venvPython -m pip install --disable-pip-version-check -r (Join-Path $root "desktop\requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Failed to install desktop dependencies." }
} else {
    Write-Host "  Existing .venv found."
}

# 3. Portable Caddy
Write-Host ""
Write-Host "[3/6] Checking portable Caddy (LAN HTTPS reverse proxy)..." -ForegroundColor Yellow
$caddyExe = Join-Path $root "tools\caddy\caddy.exe"
if (-not (Test-Path $caddyExe)) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root "scripts\get_caddy.ps1")
    if ($LASTEXITCODE -ne 0) { throw "Failed to download Caddy." }
} else {
    Write-Host "  Caddy ready: $caddyExe"
}

# 4. Boot stack once to generate CA, trust on Windows, export public CA
Write-Host ""
Write-Host "[4/6] Starting local stack & preparing LAN root CA..." -ForegroundColor Yellow
$stateFile = Join-Path $root ".runtime\desktop-stack.json"
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root "scripts\start_lan_stack.ps1") -StateFile $stateFile -HttpsPort $HttpsPort
if ($LASTEXITCODE -ne 0) { throw "Failed to start local stack." }

$lanHost = ""
if (Test-Path $stateFile) {
    try { $lanHost = (Get-Content $stateFile -Raw | ConvertFrom-Json).lan_host } catch { }
}

if (Test-Path (Join-Path $root "scripts\install_windows_ca.ps1")) {
    try {
        & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root "scripts\install_windows_ca.ps1")
    } catch {
        Write-Warning "Windows CA trust step skipped or cancelled: $($_.Exception.Message)"
    }
}

& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root "scripts\export_lan_ca.ps1")

# 5. Optional phone firewall rule
Write-Host ""
Write-Host "[5/6] Configuring phone LAN firewall access (port $HttpsPort)..." -ForegroundColor Yellow
if (-not $SkipPhone) {
    if (-not $PhoneIP) {
        $PhoneIP = (Read-Host "Enter your phone's Wi-Fi IPv4 to allow port $HttpsPort (press Enter to skip)").Trim()
    }
    if ($PhoneIP) {
        $fwScript = Join-Path $root "scripts\firewall_lan.ps1"
        $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
        if ($isAdmin) {
            & powershell -NoProfile -ExecutionPolicy Bypass -File $fwScript -PhoneIP $PhoneIP -HttpsPort $HttpsPort
        } else {
            Write-Host "  Requesting Administrator permission to add the Windows Firewall rule..."
            $proc = Start-Process powershell -Verb RunAs -Wait -PassThru -ArgumentList @(
                "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $fwScript,
                "-PhoneIP", $PhoneIP, "-HttpsPort", "$HttpsPort"
            )
            if ($proc.ExitCode -ne 0) {
                Write-Warning "Firewall rule was not added (exit $($proc.ExitCode)). You can rerun scripts\firewall_lan.ps1 later."
            }
        }
    } else {
        Write-Host "  Skipped phone firewall step (desktop-only mode; rerun anytime with -PhoneIP <ip>)."
    }
} else {
    Write-Host "  Skipped by -SkipPhone."
}

# 6. Shortcuts
Write-Host ""
Write-Host "[6/6] Installing Desktop & Start Menu shortcuts..." -ForegroundColor Yellow
if (-not $SkipShortcuts) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $root "scripts\install_windows_shortcuts.ps1")
} else {
    Write-Host "  Skipped by -SkipShortcuts."
}

Write-Host ""
Write-Host "===============================================" -ForegroundColor Green
Write-Host "  Setup Complete!                              " -ForegroundColor Green
Write-Host "===============================================" -ForegroundColor Green
Write-Host "Desktop app:   Double-click Desktop 'Codex Clock' icon or Start Codex Clock.vbs"
Write-Host "Local web UI:  http://127.0.0.1:8787/"
if ($lanHost) {
    Write-Host "Phone PWA URL: https://$lanHost`:$HttpsPort/"
    Write-Host "Phone CA URL:  https://$lanHost`:$HttpsPort/ca.crt"
}
Write-Host "Public CA:     $(Join-Path $root 'certs\CodexClock-LAN-RootCA.crt')"
Write-Host "VIEW_TOKEN:    Read from .env (never share your .env file)"
Write-Host ""

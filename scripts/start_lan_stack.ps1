param(
    [string]$LanHost = "",
    [int]$HttpsPort = 8443,
    [int]$BackendPort = 8787,
    [string]$StateFile = ".runtime\lan-stack.json",
    [switch]$NoCollector
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
New-Item -ItemType Directory -Force ".runtime" | Out-Null

function Test-Backend {
    try {
        $req = [System.Net.WebRequest]::Create("http://127.0.0.1:$BackendPort/api/v1/health")
        $req.Timeout = 1500
        $req.Proxy = $null
        $resp = $req.GetResponse()
        $ok = ([int]$resp.StatusCode -eq 200)
        $resp.Close()
        return $ok
    } catch {
        return $false
    }
}

function Test-TcpPort([string]$HostAddr, [int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $ar = $client.BeginConnect($HostAddr, $Port, $null, $null)
        if ($ar.AsyncWaitHandle.WaitOne(150, $false)) {
            $client.EndConnect($ar)
            return $true
        }
        return $false
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Wait-Backend {
    for ($i = 0; $i -lt 100; $i++) {
        if (Test-Backend) { return $true }
        Start-Sleep -Milliseconds 150
    }
    return $false
}

$pythonExe = Join-Path $root ".venv\Scripts\python.exe"
$venvSite = Join-Path $root ".venv\Lib\site-packages"
if (-not (Test-Path $pythonExe)) {
    $systemPythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $systemPythonCmd) {
        throw "Python is not installed or not on PATH. Install Python 3.11+ first (check 'Add python.exe to PATH'), then double-click Start Codex Clock.cmd again."
    }
    Write-Host "First run: creating .venv and installing backend dependencies..."
    & $systemPythonCmd.Source -m venv (Join-Path $root ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Could not create .venv. See the Python installation." }
    & $pythonExe -m pip install --disable-pip-version-check -r (Join-Path $root "backend\requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Could not install backend dependencies. Check network/PyPI access." }
}

$runtimePython = $null
if ($env:CODEX_CLOCK_RUNTIME_PYTHON -and (Test-Path $env:CODEX_CLOCK_RUNTIME_PYTHON)) {
    $runtimePython = $env:CODEX_CLOCK_RUNTIME_PYTHON
} else {
    $systemPython = (Get-Command python -ErrorAction SilentlyContinue).Source
    $prevPythonPath = $env:PYTHONPATH
    $env:PYTHONPATH = $root
    $venvLevel = (& $pythonExe -c "from desktop.integrity import integrity_rid, LOW_INTEGRITY; print('low' if integrity_rid() == LOW_INTEGRITY else 'other')" 2>$null | Out-String).Trim()
    $env:PYTHONPATH = $prevPythonPath
    $runtimePython = if ($venvLevel -eq "low" -and $systemPython) { $systemPython } else { $pythonExe }
}
$runtimePythonw = Join-Path (Split-Path $runtimePython -Parent) "pythonw.exe"
$backendPython = if (Test-Path $runtimePythonw) { $runtimePythonw } else { $runtimePython }
$backendPythonPath = if ($runtimePython -ne $pythonExe) { (Join-Path $root "backend") + ";" + $venvSite } else { Join-Path $root "backend" }
$collectorPythonPath = if ($runtimePython -ne $pythonExe) { (Join-Path $root "collector") + ";" + $venvSite } else { Join-Path $root "collector" }
if ($runtimePython -ne $pythonExe) { Write-Host "Using medium-integrity system Python for background services." }

if (-not (Test-Path ".env")) {
    & $pythonExe scripts\init_env.py
    if ($LASTEXITCODE -ne 0) { throw "Could not create .env." }
}

# Detect the WLAN IPv4 unless explicitly supplied. Never hardcode a private IP.
if (-not $LanHost) {
    $candidates = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254*" -and $_.PrefixOrigin -ne "WellKnown" }
    $wlan = $candidates | Where-Object { $_.InterfaceAlias -match "WLAN|Wi-Fi" } | Select-Object -First 1
    if ($wlan) { $LanHost = $wlan.IPAddress }
    elseif ($candidates) { $LanHost = ($candidates | Select-Object -First 1).IPAddress }
}
if (-not $LanHost) {
    throw "Could not detect a LAN IPv4. Pass -LanHost 192.168.x.y explicitly."
}
$parsed = $null
if (-not [System.Net.IPAddress]::TryParse($LanHost, [ref]$parsed)) {
    throw "-LanHost must be an IPv4 address, got '$LanHost'."
}

$caddyExe = Join-Path $root "tools\caddy\caddy.exe"
if (-not (Test-Path $caddyExe)) {
    powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "get_caddy.ps1")
    if (-not (Test-Path $caddyExe)) { throw "Caddy is not available. Run scripts\get_caddy.ps1 first." }
}

$state = [ordered]@{
    started_at = (Get-Date).ToString("o")
    state_file = $StateFile
    lan_host = $LanHost
    https_port = $HttpsPort
    backend_port = $BackendPort
    backend_pid = $null
    caddy_pid = $null
    collector_pid = $null
}

# Launch FastAPI, Caddy, and Collector in parallel, then wait for readiness.
$backendStarted = $false
if (-not (Test-Backend)) {
    $backendOut = Join-Path $root ".runtime\backend.out.log"
    $backendErr = Join-Path $root ".runtime\backend.err.log"
    $env:PYTHONPATH = $backendPythonPath
    $backend = Start-Process -FilePath $backendPython `
        -ArgumentList @("-m", "uvicorn", "app.main:create_default_app", "--factory", "--host", "127.0.0.1", "--port", "$BackendPort") `
        -WorkingDirectory $root -RedirectStandardOutput $backendOut -RedirectStandardError $backendErr -PassThru -WindowStyle Hidden
    $state.backend_pid = $backend.Id
    $backendStarted = $true
} else {
    Write-Host "FastAPI already healthy on 127.0.0.1:$BackendPort"
}

$env:CODEX_CLOCK_LAN_HOST = $LanHost
$env:CODEX_CLOCK_HTTPS_PORT = "$HttpsPort"
$env:CODEX_CLOCK_BACKEND_PORT = "$BackendPort"
$env:CODEX_CLOCK_CADDY_DATA = (Join-Path $root ".runtime\caddy")
New-Item -ItemType Directory -Force $env:CODEX_CLOCK_CADDY_DATA | Out-Null
$caddyLog = Join-Path $root ".runtime\caddy.err.log"
$caddyConfig = Join-Path $root "caddy\Caddyfile"
$caddy = $null
$existingCaddyListener = Get-NetTCPConnection -LocalPort $HttpsPort -State Listen -ErrorAction SilentlyContinue |
    Where-Object { $_.LocalAddress -eq $LanHost } | Select-Object -First 1
if ($existingCaddyListener) {
    $existingCaddyProcess = Get-Process -Id $existingCaddyListener.OwningProcess -ErrorAction SilentlyContinue
    if (-not $existingCaddyProcess -or $existingCaddyProcess.ProcessName -ne "caddy") {
        throw "Port $HttpsPort on $LanHost is used by another program. Stop it, or choose -HttpsPort."
    }
    Write-Host "Caddy already listening on $LanHost`:$HttpsPort (pid $($existingCaddyListener.OwningProcess)); reusing it (external, not owned)."
    $state.caddy_pid = $null
    $state.external_caddy_pid = $existingCaddyListener.OwningProcess
} else {
    $caddyOut = Join-Path $root ".runtime\caddy.out.log"
    $spawnHelper = Join-Path $PSScriptRoot "spawn_detached.py"
    if (Test-Path $spawnHelper) {
        $caddyPidRaw = (& $backendPython $spawnHelper --cwd $root --stdout $caddyOut --stderr $caddyLog -- $caddyExe run --config $caddyConfig --adapter caddyfile 2>$null | Out-String).Trim()
        if (-not ($caddyPidRaw -match '^\d+$')) {
            throw "Failed to spawn Caddy via spawn_detached.py; see .runtime\caddy.err.log"
        }
        $caddy = Get-Process -Id ([int]$caddyPidRaw) -ErrorAction SilentlyContinue
        $state.caddy_pid = [int]$caddyPidRaw
    } else {
        $caddy = Start-Process -FilePath $caddyExe `
            -ArgumentList "run --config `"$caddyConfig`" --adapter caddyfile" `
            -WorkingDirectory $root -RedirectStandardOutput $caddyOut `
            -RedirectStandardError $caddyLog -PassThru -WindowStyle Hidden
        $state.caddy_pid = $caddy.Id
    }
}

if (-not $NoCollector) {
    $existing = $null
    if (Get-Process -Name "python","pythonw" -ErrorAction SilentlyContinue) {
        $existing = Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue |
            Where-Object { $_.CommandLine -match 'codex_clock_collector\s+run' } |
            Select-Object -First 1
    }
    if ($existing) {
        Write-Host "Collector already running (pid $($existing.ProcessId))"
    } else {
        # Prefer pythonw.exe (zero console window); child CLIs are isolated onto
        # a private off-screen Win32 Desktop by codex_clock_collector.winproc.
        $env:PYTHONPATH = $collectorPythonPath
        $collector = Start-Process -FilePath $backendPython `
            -ArgumentList @("-m", "codex_clock_collector", "run") `
            -WorkingDirectory $root -RedirectStandardOutput (Join-Path $root ".runtime\collector.out.log") `
            -RedirectStandardError (Join-Path $root ".runtime\collector.err.log") -PassThru -WindowStyle Hidden
        $state.collector_pid = $collector.Id
        Write-Host "Collector started (pid $($collector.Id))"
    }
}

if ($backendStarted -and -not (Wait-Backend)) {
    throw "FastAPI did not become healthy; see .runtime\backend.err.log"
}
if ($caddy) {
    for ($i = 0; $i -lt 20; $i++) {
        $caddy.Refresh()
        if ($caddy.HasExited) { throw "Caddy exited; see .runtime\caddy.err.log" }
        if (Test-TcpPort $LanHost $HttpsPort) { break }
        Start-Sleep -Milliseconds 150
    }
    $caddy.Refresh()
    if ($caddy.HasExited) { throw "Caddy exited; see .runtime\caddy.err.log" }
    Write-Host "Caddy started (pid $($caddy.Id)) on $LanHost`:$HttpsPort."
}

$state | ConvertTo-Json | Set-Content $StateFile -Encoding utf8

$caPath = Join-Path $env:CODEX_CLOCK_CADDY_DATA "pki\authorities\local\root.crt"
Write-Host ""
Write-Host "LAN HTTPS:  https://${LanHost}:$HttpsPort/"
Write-Host "Backend:    http://127.0.0.1:$BackendPort/ (loopback only)"
Write-Host "Caddy CA:   $caPath"
Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Install the Caddy root CA on Windows (current user):"
Write-Host "     powershell -ExecutionPolicy Bypass -File scripts\install_windows_ca.ps1"
Write-Host "  2. Export the CA for Android, then install it manually:"
Write-Host "     powershell -ExecutionPolicy Bypass -File scripts\export_lan_ca.ps1"
Write-Host "  3. Restrict the firewall to the phone IP (elevated PowerShell):"
Write-Host "     powershell -ExecutionPolicy Bypass -File scripts\firewall_lan.ps1 -PhoneIP <phone-ip> -HttpsPort $HttpsPort"
Write-Host "  4. Stop all started processes:"
Write-Host "     powershell -ExecutionPolicy Bypass -File scripts\stop_lan_stack.ps1"
Write-Host ""
Write-Host "Docker is not required; this script started native FastAPI/Caddy/Collector only."
Write-Host "The FastAPI port $BackendPort is NOT exposed to the LAN; only Caddy binds $LanHost`:$HttpsPort."

param(
    [string]$Root = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = "Continue"
$root = (Resolve-Path $Root).Path
$script:failures = 0
$script:warnings = 0

function Report([string]$Name, [string]$Status, [string]$Detail) {
    $color = switch ($Status) { "PASS" { "Green" } "WARN" { "Yellow" } default { "Red" } }
    Write-Host ("[{0}] {1}: {2}" -f $Status, $Name, $Detail) -ForegroundColor $color
    if ($Status -eq "FAIL") { $script:failures += 1 }
    if ($Status -eq "WARN") { $script:warnings += 1 }
}

function EnvValue([string]$name) {
    $file = Join-Path $root ".env"
    if (-not (Test-Path $file)) { return $null }
    foreach ($line in Get-Content $file -Encoding utf8) {
        if ($line -match "^\s*#" -or -not $line.Contains("=")) { continue }
        $key, $value = $line.Split("=", 2)
        if ($key.Trim() -eq $name) { return $value.Trim().Trim('"').Trim("'") }
    }
    return $null
}

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $python) {
    Report "Python" "FAIL" "Python executable not found"
} else {
    $pyVersion = (& $python -c "import sys; print('.'.join(map(str, sys.version_info[:3])))" 2>&1 | Out-String).Trim()
    $pyOk = $false
    try { $pyOk = [version]$pyVersion -ge [version]"3.11.0" } catch { }
    Report "Python" ($(if ($pyOk) { "PASS" } else { "WARN" })) "$pyVersion ($python)"
}

$dotnet = Get-Command dotnet -ErrorAction SilentlyContinue
if ($dotnet) {
    $runtimes = & dotnet --list-runtimes 2>$null
    if ($runtimes -match "Microsoft\.WindowsDesktop\.App\s+(8|9|10)\.") {
        Report "Desktop runtime" "PASS" ".NET Desktop Runtime present"
    } else {
        Report "Desktop runtime" "FAIL" ".NET Desktop Runtime 8/9/10 missing (needed by desktop window)"
    }
} else {
    Report "Desktop runtime" "FAIL" "dotnet not found; install .NET Desktop Runtime 8+"
}
$webviewPaths = @("${env:ProgramFiles(x86)}\Microsoft\EdgeWebView\Application", "$env:ProgramFiles\Microsoft\EdgeWebView\Application")
if ($webviewPaths | Where-Object { Test-Path $_ }) { Report "WebView2" "PASS" "Edge WebView2 Runtime present" }
else { Report "WebView2" "FAIL" "Edge WebView2 Runtime missing" }

$lan = Get-NetIPAddress -InterfaceAlias "WLAN" -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.AddressState -eq "Preferred" } | Select-Object -First 1
if ($lan) { Report "LAN IP" "PASS" $lan.IPAddress } else { Report "LAN IP" "FAIL" "No preferred WLAN IPv4 address" }

$integrity = (& $python -c "import subprocess; o=subprocess.run(['whoami','/groups'],capture_output=True,text=True,encoding='utf-8',errors='replace').stdout; print('low' if 'S-1-16-4096' in o else ('medium' if 'S-1-16-8192' in o else 'unknown'))" 2>$null | Out-String).Trim()
if ($integrity -eq "low") { Report "Python integrity" "WARN" "low integrity: tray and Codex .codex writes will fail; launch from Explorer, not a restricted low-integrity terminal" }
elseif ($integrity -eq "medium") { Report "Python integrity" "PASS" "medium integrity" }
else { Report "Python integrity" "WARN" "could not determine ($integrity)" }

$doctorPythonPath = Join-Path $root "collector"
$oldPythonPath = $env:PYTHONPATH
$env:PYTHONPATH = $doctorPythonPath
$doctorRaw = ""
if (Test-Path $python) {
    $doctorRaw = (& $python -m codex_clock_collector doctor 2>$null | Out-String)
}
$env:PYTHONPATH = $oldPythonPath
$doctor = $null
try { $doctor = $doctorRaw | ConvertFrom-Json } catch { }
if ($doctor -and $doctor.codex_found) {
    Report "Codex CLI" "PASS" "$($doctor.codex_version) @ $($doctor.codex_path)"
    $codexHomeCheck = & $python -c "import os,pathlib,sys; p=pathlib.Path(os.path.expanduser('~/.codex')); f=p/('codex-clock-write-' + str(os.getpid()) + '.tmp'); f.write_text('x'); f.unlink(); print('ok')" 2>&1
    if ($LASTEXITCODE -eq 0) {
        Report "Codex state writable" "PASS" "collector can write ~/.codex"
    } else {
        Report "Codex state writable" "WARN" "cannot write ~/.codex in this process; start the desktop from normal Explorer, not a restricted agent shell"
    }
    if ($doctor.logged_in -eq $true) {
        Report "Codex login" "PASS" "logged in"
    } else {
        $probeReport = Join-Path $root "verification\artifacts\probe_report_diag.json"
        $null = & $python (Join-Path $root "verification\probe_app_server.py") --codex $doctor.codex_path --timeout 15 --label diag 2>$null
        $probe = $null
        try { $probe = Get-Content $probeReport -Raw -ErrorAction Stop | ConvertFrom-Json } catch { }
        if ($probe -and $probe.ok -and $probe.account -and $probe.account.account_type) {
            Report "Codex login" "PASS" "app-server account=$($probe.account.account_type)"
        } else {
            $stateDirRaw = EnvValue "CODEX_CLOCK_STATE_DIR"
            $stateDir = if ($stateDirRaw) {
                if ([IO.Path]::IsPathRooted($stateDirRaw)) { $stateDirRaw } else { Join-Path $root $stateDirRaw }
            } else { Join-Path $root ".runtime\collector-state" }
            $statePath = Join-Path $stateDir "state.json"
            $fresh = $false
            $ageText = "unknown"
            if (Test-Path $statePath) {
                try {
                    $state = Get-Content $statePath -Raw | ConvertFrom-Json
                    $stamp = $state.last_success_saved_at
                    if (-not $stamp -and $state.last_success_payload) { $stamp = $state.last_success_payload.updated_at }
                    if ($stamp) {
                        $age = ([DateTime]::UtcNow - [DateTime]::Parse($stamp).ToUniversalTime()).TotalSeconds
                        $ageText = "{0:N0}s ago" -f $age
                        $fresh = $age -le 900
                    }
                } catch { }
            }
            if ($fresh) {
                Report "Codex login" "PASS" "collector succeeded $ageText (direct probe blocked by sandbox ACL)"
            } else {
                Report "Codex login" "WARN" "could not verify login via app-server; see probe_report_diag.json"
            }
        }
    }
} else {
    $detail = if ($doctor -and $doctor.codex_error) { ($doctor.codex_error | ConvertTo-Json -Compress) } else { "doctor did not return a Codex path" }
    Report "Codex CLI" "FAIL" $detail
}

try {
    $health = Invoke-WebRequest -Uri "http://127.0.0.1:8787/api/v1/health" -UseBasicParsing -TimeoutSec 4
    Report "FastAPI" "PASS" ($health.Content.Trim())
} catch {
    Report "FastAPI" "FAIL" "http://127.0.0.1:8787/api/v1/health unreachable"
}

$caddyProcess = Get-Process -Name caddy -ErrorAction SilentlyContinue
$caddyListen = Get-NetTCPConnection -LocalPort 8443 -State Listen -ErrorAction SilentlyContinue
if ($caddyProcess -and $caddyListen) {
    Report "Caddy" "PASS" "process + 8443 listener"
} elseif ($caddyListen) {
    Report "Caddy" "WARN" "8443 listener exists but process name is not caddy"
} else {
    Report "Caddy" "FAIL" "no 8443 listener"
}

$collector = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match "codex_clock_collector\s+run" } | Select-Object -First 1
if ($collector) { Report "Collector" "PASS" "pid $($collector.ProcessId)" }
else { Report "Collector" "WARN" "not running; sync requests will not be processed" }

$dbRaw = EnvValue "CODEX_CLOCK_DB"
if (-not $dbRaw) { $dbRaw = "data/codex_clock.sqlite3" }
$dbPath = if ([IO.Path]::IsPathRooted($dbRaw)) { $dbRaw } else { Join-Path $root $dbRaw }
if ((Test-Path $dbPath) -and (Test-Path $python)) {
    $sqliteCheck = (& $python -c "import sqlite3,sys,json; c=sqlite3.connect(sys.argv[1]); print(json.dumps({'integrity':c.execute('PRAGMA integrity_check').fetchone()[0],'rows':c.execute('SELECT COUNT(*) FROM status_snapshot').fetchone()[0]}))" $dbPath 2>&1 | Out-String).Trim()
    try {
        $sqlite = $sqliteCheck | ConvertFrom-Json
        if ($sqlite.integrity -eq "ok") { Report "SQLite" "PASS" "integrity=ok rows=$($sqlite.rows) $dbPath" }
        else { Report "SQLite" "FAIL" "integrity=$($sqlite.integrity)" }
    } catch { Report "SQLite" "FAIL" "cannot read database: $sqliteCheck" }
} else {
    Report "SQLite" "WARN" "database not found: $dbPath"
}

$rootCa = Join-Path $root ".runtime\caddy\pki\authorities\local\root.crt"
if ($lan -and (Test-Path $rootCa) -and (Test-Path $python)) {
    $httpsRaw = (& $python (Join-Path $PSScriptRoot "check_lan_https.py") $lan.IPAddress 8443 $rootCa 2>&1 | Out-String).Trim()
    try {
        $https = $httpsRaw | ConvertFrom-Json
        if ($https.ok) { Report "HTTPS certificate" "PASS" "$($https.tls), SAN=$($https.san | ConvertTo-Json -Compress)" }
        else { Report "HTTPS certificate" "FAIL" $https.error }
    } catch { Report "HTTPS certificate" "FAIL" $httpsRaw }
} else {
    Report "HTTPS certificate" "WARN" "Caddy root CA or LAN IP unavailable"
}

Write-Host ""
Write-Host ("Summary: {0} failure(s), {1} warning(s)" -f $script:failures, $script:warnings)
if ($script:failures -gt 0) { exit 1 }
exit 0

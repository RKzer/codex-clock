param(
    [switch]$Debug
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
Write-Host "Codex Clock desktop v1.2"
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $systemPython = Get-Command python -ErrorAction SilentlyContinue
    if (-not $systemPython) { throw "Python 3.11+ is required. Install Python and retry." }
    & $systemPython.Source -m venv (Join-Path $root ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Could not create .venv." }
}
$pythonw = Join-Path $root ".venv\Scripts\pythonw.exe"
$pidFile = Join-Path $root ".runtime\desktop-app.pid"
$showFlag = Join-Path $root ".runtime\desktop.show"
if (Test-Path $pidFile) {
    try { $existingPid = (Get-Content $pidFile -Raw | ConvertFrom-Json).pid } catch { $existingPid = $null }
    if ($existingPid) {
        $existingProc = Get-Process -Id $existingPid -ErrorAction SilentlyContinue
        if ($existingProc) {
            $existing = Get-CimInstance Win32_Process -Filter "ProcessId=$existingPid" -ErrorAction SilentlyContinue
            if ($existing -and $existing.CommandLine -match "desktop\.app") {
                New-Item -ItemType File -Force $showFlag | Out-Null
                Write-Host "Codex Clock desktop is already running (pid $existingPid); showing its window."
                Write-Host "If you cannot see it, check the Windows tray overflow area or run Stop Codex Clock.cmd."
                exit 0
            }
        }
    }
    Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
}

# If the project/venv carries a Low Integrity label, its python.exe can never
# create a tray icon or write ~/.codex. Use the medium-integrity system Python
# and inject the venv site-packages via PYTHONPATH.
$venvSite = Join-Path $root ".venv\Lib\site-packages"
$systemPython = (Get-Command python -ErrorAction SilentlyContinue).Source
$venvLevel = ""
if (Test-Path $python) {
    $probeExe = if (Test-Path $pythonw) { $pythonw } else { $python }
    $prevPythonPath = $env:PYTHONPATH
    $env:PYTHONPATH = $root
    $venvLevel = (& $probeExe -c "from desktop.integrity import integrity_rid, LOW_INTEGRITY; print('low' if integrity_rid() == LOW_INTEGRITY else 'other')" 2>$null | Out-String).Trim()
    $env:PYTHONPATH = $prevPythonPath
}
$runtimePython = $python
$runtimePythonw = $pythonw
if ($venvLevel -eq "low" -and $systemPython) {
    $runtimePython = $systemPython
    $systemPythonw = Join-Path (Split-Path $systemPython -Parent) "pythonw.exe"
    if (Test-Path $systemPythonw) { $runtimePythonw = $systemPythonw }
    $env:PYTHONPATH = "$root;$venvSite"
    Write-Host "Using medium-integrity system Python (venv is Low Integrity)."
}
$env:CODEX_CLOCK_RUNTIME_PYTHON = $runtimePython

# Fast filesystem check for .NET Desktop Runtime 8/9/10 before falling back to dotnet CLI.
$hasDotnetDesktop = $false
foreach ($dotnetRoot in @("$env:ProgramFiles\dotnet\shared\Microsoft.WindowsDesktop.App", "${env:ProgramFiles(x86)}\dotnet\shared\Microsoft.WindowsDesktop.App")) {
    if ((Test-Path $dotnetRoot) -and (Get-ChildItem $dotnetRoot -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match "^(8|9|10)\." } | Select-Object -First 1)) {
        $hasDotnetDesktop = $true
        break
    }
}
if (-not $hasDotnetDesktop) {
    $runtimes = & dotnet --list-runtimes 2>$null
    if ($LASTEXITCODE -ne 0 -or -not ($runtimes -match "Microsoft\.WindowsDesktop\.App\s+(8|9|10)\.")) {
        throw "Windows Desktop Runtime 8/9/10 is required for the desktop window. Install the .NET Desktop Runtime and retry."
    }
}
if (-not (Test-Path "${env:ProgramFiles(x86)}\Microsoft\EdgeWebView\Application") -and -not (Test-Path "$env:ProgramFiles\Microsoft\EdgeWebView\Application")) {
    throw "Microsoft Edge WebView2 Runtime is required. Install it, then retry."
}

# Fast site-packages check avoids spawning pip and double-booting CoreCLR on every launch.
$depsPresent = (Test-Path (Join-Path $venvSite "webview")) -and (Test-Path (Join-Path $venvSite "pystray")) -and (Test-Path (Join-Path $venvSite "PIL"))
if (-not $depsPresent) {
    if (-not (& $python -m pip --version 2>$null)) {
        & $python -m ensurepip --upgrade | Out-Host
    }
    Write-Host "Installing desktop dependencies (first run)..."
    & $python -m pip install --disable-pip-version-check --no-cache-dir -r (Join-Path $root "desktop\requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Desktop dependency install failed." }
}

# pythonw.exe avoids a console window. It may use a tiny launcher parent; the
# app writes its actual PID to .runtime/desktop-app.pid, which stop_desktop uses.
$exe = if (-not $Debug -and (Test-Path $runtimePythonw)) { $runtimePythonw } else { $runtimePython }
$args = @("-m", "desktop.app")
if ($Debug) { $args += "--debug" }
$process = Start-Process -FilePath $exe -ArgumentList $args -WorkingDirectory $root -PassThru
for ($i = 0; $i -lt 15; $i++) {
    Start-Sleep -Milliseconds 200
    $process.Refresh()
    if ($process.HasExited -or (Test-Path $pidFile)) { break }
}
$process.Refresh()
if ($process.HasExited) {
    if ($process.ExitCode -eq 0) {
        Write-Host "Codex Clock desktop exited cleanly (another instance may already be running). Check the tray or desktop shortcut."
        exit 0
    }
    $logCandidates = @(
        (Join-Path $env:LOCALAPPDATA "CodexClock\desktop.log"),
        (Join-Path $root ".runtime\desktop.log")
    ) | Where-Object { Test-Path $_ }
    $log = $logCandidates | Sort-Object { (Get-Item $_).LastWriteTime } -Descending | Select-Object -First 1
    $tail = if ($log) { Get-Content $log -Tail 12 | Out-String } else { "No desktop log was written." }
    throw "Codex Clock desktop exited unexpectedly.`n$tail"
}
Write-Host "Codex Clock desktop started (pid $($process.Id))."
Write-Host "Close the window X to hide to the system tray; use the tray menu to exit fully."

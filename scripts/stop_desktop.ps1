param()

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root ".runtime\desktop-app.pid"
$quitFlag = Join-Path $root ".runtime\desktop.quit"
$appPid = $null
if (Test-Path $pidFile) {
    try { $appPid = (Get-Content $pidFile -Raw | ConvertFrom-Json).pid } catch { }
}
$appRunning = $false
if ($appPid) {
    $process = Get-CimInstance Win32_Process -Filter "ProcessId=$appPid" -ErrorAction SilentlyContinue
    if ($process -and $process.CommandLine -match "desktop\.app") {
        $appRunning = $true
        New-Item -ItemType Directory -Force (Split-Path $quitFlag) | Out-Null
        New-Item -ItemType File -Force $quitFlag | Out-Null
        Write-Host "Asked Codex Clock desktop (pid $appPid) to exit..."
        for ($i = 0; $i -lt 40; $i++) {
            Start-Sleep -Milliseconds 500
            if (-not (Get-Process -Id $appPid -ErrorAction SilentlyContinue)) { break }
        }
        if (Get-Process -Id $appPid -ErrorAction SilentlyContinue) {
            Write-Warning "Desktop did not exit in time. It may still be shutting down; check the tray."
            exit 1
        }
        Remove-Item $quitFlag -Force -ErrorAction SilentlyContinue
        Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
        Write-Host "Codex Clock desktop exited."
        exit 0
    }
}
Remove-Item $quitFlag -Force -ErrorAction SilentlyContinue
Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
Write-Host "Desktop is not running; stopping desktop-managed backend services if present."
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "stop_lan_stack.ps1") -StateFile ".runtime\desktop-stack.json"
exit $LASTEXITCODE

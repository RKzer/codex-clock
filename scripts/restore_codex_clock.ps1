param(
    [Parameter(Mandatory = $true)][string]$BackupPath,
    [string]$Root = (Split-Path -Parent $PSScriptRoot),
    [switch]$SkipConfig,
    [switch]$SkipServiceCheck
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path $Root).Path
$backup = (Resolve-Path $BackupPath).Path
if (-not (Test-Path $backup)) { throw "Backup not found: $backup" }

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$isRepo = $repoRoot -eq $root
if ($isRepo -and -not $SkipServiceCheck) {
    $listener = Get-NetTCPConnection -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue
    $collector = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match 'codex_clock_collector\s+run' } |
        Select-Object -First 1
    if ($listener -or $collector) {
        throw "Codex Clock is running. Stop it first with: powershell -ExecutionPolicy Bypass -File scripts\stop_lan_stack.ps1 (or stop Caddy/uvicorn/collector), then rerun restore."
    }
}

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$extract = Join-Path $root ".runtime\restore-$stamp"
New-Item -ItemType Directory -Force $extract | Out-Null
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::OpenRead($backup)
try {
    foreach ($entry in $archive.Entries) {
        $name = $entry.FullName.ToLowerInvariant()
        if ($name -match '(^|/)(auth\.json|\.codex)(/|$)' -or $name -match '\.(key|p12|pfx)$' -or $name -match '(^|/)pki(/|$)') {
            throw "Refusing backup: forbidden sensitive entry $($entry.FullName)"
        }
    }
} finally {
    $archive.Dispose()
}
Expand-Archive -Path $backup -DestinationPath $extract -Force
$manifestPath = Join-Path $extract "MANIFEST.json"
if (-not (Test-Path $manifestPath)) { throw "Invalid backup: MANIFEST.json missing" }
$manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
if ($manifest.format -ne "codex-clock-backup/1") { throw "Unsupported backup format: $($manifest.format)" }
$restoreDb = Join-Path $extract "sensitive\database\codex_clock.sqlite3"
if (-not (Test-Path $restoreDb)) { throw "Invalid backup: database missing" }
$restoreEnv = Join-Path $extract "sensitive\config\.env"

# Mandatory safety backup before touching current data.
$preDir = Join-Path $root "backups\pre-restore-$stamp"
New-Item -ItemType Directory -Force $preDir | Out-Null
Write-Host "Creating pre-restore backup in $preDir"
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "backup_codex_clock.ps1") -Root $root -OutDir $preDir | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Pre-restore backup failed; restore aborted." }

function Get-BackupEnvValue([string]$name) {
    if (-not (Test-Path $restoreEnv)) { return $null }
    foreach ($line in Get-Content $restoreEnv -Encoding utf8) {
        if ($line -match "^\s*#" -or -not $line.Contains("=")) { continue }
        $key, $value = $line.Split("=", 2)
        if ($key.Trim() -eq $name) { return $value.Trim().Trim('"').Trim("'") }
    }
    return $null
}

$dbRaw = Get-BackupEnvValue "CODEX_CLOCK_DB"
if (-not $dbRaw) { $dbRaw = "data/codex_clock.sqlite3" }
$targetDb = if ([IO.Path]::IsPathRooted($dbRaw)) { $dbRaw } else { Join-Path $root $dbRaw }
New-Item -ItemType Directory -Force (Split-Path -Parent $targetDb) | Out-Null
if (Test-Path $targetDb) { Copy-Item $targetDb "$targetDb.bak-$stamp" -Force }
Copy-Item $restoreDb $targetDb -Force

$restoredConfig = $false
if (-not $SkipConfig -and (Test-Path $restoreEnv)) {
    $targetEnv = Join-Path $root ".env"
    if (Test-Path $targetEnv) { Copy-Item $targetEnv "$targetEnv.bak-$stamp" -Force }
    Copy-Item $restoreEnv $targetEnv -Force
    $restoredConfig = $true
}

$restoreState = Join-Path $extract "sensitive\state\state.json"
if (Test-Path $restoreState) {
    $stateDir = Join-Path $root ".runtime\collector-state"
    New-Item -ItemType Directory -Force $stateDir | Out-Null
    Copy-Item $restoreState (Join-Path $stateDir "state.json") -Force
}

$restoreCa = Join-Path $extract "public\certs\CodexClock-LAN-RootCA.crt"
if (Test-Path $restoreCa) {
    New-Item -ItemType Directory -Force (Join-Path $root "certs") | Out-Null
    Copy-Item $restoreCa (Join-Path $root "certs\CodexClock-LAN-RootCA.crt") -Force
}

Remove-Item $extract -Recurse -Force
Write-Host "Restore complete."
Write-Host "  database: $targetDb"
Write-Host "  config restored: $restoredConfig"
Write-Host "  pre-restore backup: $preDir"
Write-Host "Restart with: powershell -ExecutionPolicy Bypass -File scripts\start_lan_stack.ps1"
Write-Host "CA private keys were NOT restored; install/export the public CA as needed."

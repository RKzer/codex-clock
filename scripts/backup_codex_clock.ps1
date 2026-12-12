param(
    [string]$Root = (Split-Path -Parent $PSScriptRoot),
    [string]$OutDir = "",
    [switch]$SkipConfig
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path $Root).Path
if (-not $OutDir) { $OutDir = Join-Path $root "backups" }
if (-not [IO.Path]::IsPathRooted($OutDir)) { $OutDir = Join-Path $root $OutDir }
New-Item -ItemType Directory -Force $OutDir | Out-Null

$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$staging = Join-Path $root ".runtime\backup-staging-$stamp"
$sensitive = Join-Path $staging "sensitive"
$public = Join-Path $staging "public"
New-Item -ItemType Directory -Force (Join-Path $sensitive "database"), (Join-Path $sensitive "config"), (Join-Path $public "certs") | Out-Null

function Get-EnvValue([string]$name) {
    $envFile = Join-Path $root ".env"
    if (-not (Test-Path $envFile)) { return $null }
    foreach ($line in Get-Content $envFile -Encoding utf8) {
        if ($line -match "^\s*#" -or -not $line.Contains("=")) { continue }
        $key, $value = $line.Split("=", 2)
        if ($key.Trim() -eq $name) { return $value.Trim().Trim('"').Trim("'") }
    }
    return $null
}

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $python) { throw "Python not found; cannot create a consistent SQLite backup." }

$dbRaw = Get-EnvValue "CODEX_CLOCK_DB"
if (-not $dbRaw) { $dbRaw = "data/codex_clock.sqlite3" }
$dbPath = if ([IO.Path]::IsPathRooted($dbRaw)) { $dbRaw } else { Join-Path $root $dbRaw }
if (-not (Test-Path $dbPath)) { throw "SQLite database not found: $dbPath" }

$backupDb = Join-Path $sensitive "database\codex_clock.sqlite3"
& $python (Join-Path $PSScriptRoot "backup_sqlite.py") $dbPath $backupDb | Out-Host
if ($LASTEXITCODE -ne 0) { throw "SQLite backup failed with exit code $LASTEXITCODE" }

$files = @()
$files += "sensitive/database/codex_clock.sqlite3"

if (-not $SkipConfig) {
    $envFile = Join-Path $root ".env"
    if (Test-Path $envFile) {
        Copy-Item $envFile (Join-Path $sensitive "config\.env") -Force
        $files += "sensitive/config/.env"
    } else {
        Write-Warning "No .env found; configuration was not included."
    }
}

$stateDirRaw = Get-EnvValue "CODEX_CLOCK_STATE_DIR"
$stateFile = if ($stateDirRaw) {
    $stateDir = if ([IO.Path]::IsPathRooted($stateDirRaw)) { $stateDirRaw } else { Join-Path $root $stateDirRaw }
    Join-Path $stateDir "state.json"
} else {
    Join-Path $root ".runtime\collector-state\state.json"
}
if (Test-Path $stateFile) {
    New-Item -ItemType Directory -Force (Join-Path $sensitive "state") | Out-Null
    Copy-Item $stateFile (Join-Path $sensitive "state\state.json") -Force
    $files += "sensitive/state/state.json"
}

$caPublic = Join-Path $root "certs\CodexClock-LAN-RootCA.crt"
if (Test-Path $caPublic) {
    Copy-Item $caPublic (Join-Path $public "certs\CodexClock-LAN-RootCA.crt") -Force
    $files += "public/certs/CodexClock-LAN-RootCA.crt"
}

$versionFile = Join-Path $root "backend\app\api.py"
$version = "unknown"
if (Test-Path $versionFile) {
    $match = Select-String -Path $versionFile -Pattern '^VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
    if ($match) { $version = $match.Matches[0].Groups[1].Value }
}
$versionInfo = [ordered]@{
    app_version = $version
    created_at = (Get-Date).ToString("o")
    python = (& $python --version 2>&1 | Out-String).Trim()
    source_root = $root
}
$versionInfo | ConvertTo-Json | Set-Content (Join-Path $public "version.json") -Encoding utf8
$files += "public/version.json"

$manifest = [ordered]@{
    format = "codex-clock-backup/1"
    created_at = (Get-Date).ToString("o")
    app_version = $version
    contains_sensitive_data = $true
    note = "SENSITIVE: contains .env tokens and the SQLite quota database. Does NOT contain Codex OAuth credentials or Caddy private keys."
    files = $files
}
$manifest | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $staging "MANIFEST.json") -Encoding utf8

$zipPath = Join-Path $OutDir "codex-clock-backup-$stamp-SENSITIVE.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Compress-Archive -Path (Join-Path $staging "*") -DestinationPath $zipPath -CompressionLevel Optimal
Remove-Item $staging -Recurse -Force

$forbidden = @()
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::OpenRead($zipPath)
try {
    foreach ($entry in $archive.Entries) {
        $name = $entry.FullName.ToLowerInvariant()
        if ($name -match '(^|/)(auth\.json|\.codex)(/|$)' -or $name -match '\.(key|p12|pfx)$' -or $name -match '(^|/)pki(/|$)') {
            $forbidden += $entry.FullName
        }
    }
} finally {
    $archive.Dispose()
}
if ($forbidden.Count -gt 0) {
    Remove-Item $zipPath -Force
    throw "Backup contained forbidden sensitive material: $($forbidden -join ', ')"
}

Write-Host "Backup created: $zipPath"
Write-Host "Contents: $($files -join ', ')"
Write-Host "WARNING: this zip contains .env tokens and quota data. Store it privately; do not publish or share it." -ForegroundColor Yellow
Write-Host "Not included: Codex OAuth credentials, Caddy private keys."

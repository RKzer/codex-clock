param(
    [string]$Thumbprint = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $Thumbprint) {
    $file = Join-Path $root ".runtime\caddy-root-thumbprint.txt"
    if (Test-Path $file) { $Thumbprint = (Get-Content $file -Raw).Trim() }
}
if (-not $Thumbprint) {
    throw "Pass -Thumbprint <sha1> or run scripts\install_windows_ca.ps1 first."
}
certutil -user -delstore Root $Thumbprint | Out-Host
if ($LASTEXITCODE -ne 0) { throw "certutil -delstore failed with exit code $LASTEXITCODE" }
$file = Join-Path $root ".runtime\caddy-root-thumbprint.txt"
if (Test-Path $file) { Remove-Item $file -Force }
Write-Host "Removed Caddy root CA from the current user's Root store: $Thumbprint"

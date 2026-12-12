param(
    [string]$CertPath = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
if (-not $CertPath) {
    $CertPath = Join-Path $root ".runtime\caddy\pki\authorities\local\root.crt"
}
$CertPath = (Resolve-Path $CertPath).Path
Write-Host "Installing Caddy root CA for the current Windows user:"
Write-Host "  $CertPath"
certutil -user -addstore Root $CertPath | Out-Host
if ($LASTEXITCODE -ne 0) { throw "certutil -addstore failed with exit code $LASTEXITCODE" }

$cert = Get-ChildItem Cert:\CurrentUser\Root |
    Where-Object { $_.Subject -match "Caddy Local Authority" } |
    Sort-Object NotAfter -Descending |
    Select-Object -First 1
if (-not $cert) { throw "Root CA was added but could not be found in Cert:\CurrentUser\Root" }
$thumb = $cert.Thumbprint
New-Item -ItemType Directory -Force (Join-Path $root ".runtime") | Out-Null
$thumb | Set-Content (Join-Path $root ".runtime\caddy-root-thumbprint.txt") -Encoding ascii
Write-Host ""
Write-Host "Installed. Thumbprint: $thumb"
Write-Host "Remove with:"
Write-Host "  powershell -ExecutionPolicy Bypass -File scripts\uninstall_windows_ca.ps1 -Thumbprint $thumb"

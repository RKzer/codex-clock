param()

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root ".runtime\caddy\pki\authorities\local\root.crt"
if (-not (Test-Path $source)) {
    throw "Caddy root CA not found. Run scripts\start_lan_stack.ps1 once first: $source"
}
$outDir = Join-Path $root "certs"
New-Item -ItemType Directory -Force $outDir | Out-Null
$target = Join-Path $outDir "CodexClock-LAN-RootCA.crt"
Copy-Item $source $target -Force
$hash = (Get-FileHash $target -Algorithm SHA256).Hash

Write-Host "Exported public root CA (no private key):"
Write-Host "  $target"
Write-Host "  SHA256: $hash"

try {
    $cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($target)
    $daysLeft = [math]::Floor(($cert.NotAfter - (Get-Date)).TotalDays)
    Write-Host "  Valid until: $($cert.NotAfter.ToString('yyyy-MM-dd HH:mm')) ($daysLeft days remaining)"
    if ($daysLeft -lt 30) {
        Write-Warning "CA certificate expires in $daysLeft days. Delete .runtime\caddy\pki and rerun Setup Codex Clock.cmd to rotate."
    }
} catch {
    Write-Host "  (Could not parse certificate expiry metadata)"
}

Write-Host ""
Write-Host "Android install (two ways):"
Write-Host "  1. Direct download on phone: open https://<LAN-IP>:8443/ca.crt (allow warning once to save .crt)"
Write-Host "  2. Or copy certs\CodexClock-LAN-RootCA.crt to the phone"
Write-Host "  Then: Settings -> Security -> Encryption & credentials -> Install a certificate -> CA certificate."
Write-Host "Revoke on Android: remove the 'Caddy Local Authority' user CA in the same menu."

param(
    [string]$PhoneIP = "",
    [int]$HttpsPort = 8443,
    [switch]$Remove,
    [switch]$Status
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$ruleName = "CodexClock LAN HTTPS"
$caddyExe = Join-Path $root "tools\caddy\caddy.exe"

function Test-Admin {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if ($Status) {
    Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue |
        ForEach-Object {
            $filter = $_ | Get-NetFirewallPortFilter
            $address = $_ | Get-NetFirewallAddressFilter
            [pscustomobject]@{
                DisplayName = $_.DisplayName
                Enabled = $_.Enabled
                Direction = $_.Direction
                Action = $_.Action
                Profiles = $_.Profile
                LocalPort = $filter.LocalPort
                RemoteAddress = ($address.RemoteAddress -join ",")
            }
        } | Format-Table -AutoSize
    exit 0
}

if (-not (Test-Admin)) {
    Write-Error @"
This command needs an elevated PowerShell (administrator). It will not disable the firewall.
Run:
  Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','$PSCommandPath','-PhoneIP','<phone-ip>','-HttpsPort','$HttpsPort'
"@
    exit 2
}

if ($Remove) {
    Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue |
        Remove-NetFirewallRule
    Write-Host "Removed firewall rule '$ruleName' (if present). Firewall profiles were not changed."
    exit 0
}

if (-not $PhoneIP) {
    throw "Pass -PhoneIP <phone LAN IPv4> (for example 192.168.1.50). Do not use 0.0.0.0/Any."
}
$parsed = $null
if (-not [System.Net.IPAddress]::TryParse($PhoneIP, [ref]$parsed) -or $parsed.AddressFamily -ne "InterNetwork") {
    throw "PhoneIP must be an IPv4 address, got '$PhoneIP'."
}
if ($PhoneIP -in @("0.0.0.0", "255.255.255.255")) {
    throw "Refusing a wildcard phone address."
}
if (-not (Test-Path $caddyExe)) {
    throw "Caddy binary not found: $caddyExe. Run scripts\get_caddy.ps1 first."
}

# Idempotent: replace only our named rule.
Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule `
    -DisplayName $ruleName `
    -Description "Allow Codex Clock HTTPS only from the paired phone" `
    -Direction Inbound `
    -Action Allow `
    -Protocol TCP `
    -LocalPort $HttpsPort `
    -RemoteAddress $PhoneIP `
    -Program $caddyExe `
    -Profile Private,Public `
    -Enabled True | Out-Null

$rule = Get-NetFirewallRule -DisplayName $ruleName
$filter = $rule | Get-NetFirewallPortFilter
$address = $rule | Get-NetFirewallAddressFilter
Write-Host "Firewall rule installed:"
Write-Host "  Name:          $ruleName"
Write-Host "  Direction:     Inbound"
Write-Host "  Action:        Allow"
Write-Host "  Protocol/Port: TCP/$($filter.LocalPort)"
Write-Host "  Remote IP:     $($address.RemoteAddress -join ',')"
Write-Host "  Program:       $caddyExe"
Write-Host "  Profiles:      $($rule.Profile)"
Write-Host "  Firewall was NOT disabled."
Write-Host ""
Write-Host "Update after a phone IP change:"
Write-Host "  powershell -ExecutionPolicy Bypass -File scripts\firewall_lan.ps1 -PhoneIP <new-ip> -HttpsPort $HttpsPort"
Write-Host "Remove:"
Write-Host "  powershell -ExecutionPolicy Bypass -File scripts\firewall_lan.ps1 -Remove"

param(
    [string]$Version = "2.11.9"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$dir = Join-Path $root "tools\caddy"
$exe = Join-Path $dir "caddy.exe"
if (Test-Path $exe) {
    & $exe version
    Write-Host "Caddy already present: $exe"
    exit 0
}

New-Item -ItemType Directory -Force $dir | Out-Null
$zip = Join-Path $dir "caddy_${Version}_windows_amd64.zip"
$url = "https://github.com/caddyserver/caddy/releases/download/v$Version/caddy_${Version}_windows_amd64.zip"
Write-Host "Downloading $url"
Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
Expand-Archive -Path $zip -DestinationPath $dir -Force
Unblock-File -Path $exe -ErrorAction SilentlyContinue
& $exe version
Write-Host "Installed Caddy portable binary: $exe"

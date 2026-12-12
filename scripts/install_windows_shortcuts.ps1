param()

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$vbs = Join-Path $root "Start Codex Clock.vbs"
$cmdLauncher = Join-Path $root "Start Codex Clock.cmd"
foreach ($f in @($vbs, $cmdLauncher)) {
    if (Test-Path $f) { Unblock-File -Path $f -ErrorAction SilentlyContinue }
}
$target = if (Test-Path $vbs) { Join-Path $env:SystemRoot "System32\wscript.exe" } else { $cmdLauncher }
$targetArguments = if (Test-Path $vbs) { '"' + $vbs + '"' } else { "" }
if (-not (Test-Path $target)) { throw "Desktop launcher not found: $target" }
$sourceIcon = Join-Path $root "pwa\icons\codex-clock.ico"
$icon = ""
if (Test-Path $sourceIcon) {
    # Windows shortcut icon resolution can fail when the icon path contains
    # non-ASCII characters. Keep a copy under the ASCII user profile path.
    $iconDir = Join-Path $env:LOCALAPPDATA "CodexClock"
    New-Item -ItemType Directory -Force $iconDir | Out-Null
    $icon = Join-Path $iconDir "codex-clock.ico"
    Copy-Item $sourceIcon $icon -Force
    Unblock-File -Path $icon -ErrorAction SilentlyContinue
}

$desktop = [Environment]::GetFolderPath("Desktop")
$startMenu = [Environment]::GetFolderPath("StartMenu")
if (-not $desktop) { throw "Could not locate the Windows Desktop folder." }
if (-not $startMenu) { throw "Could not locate the Windows Start Menu folder." }
$programs = Join-Path $startMenu "Programs"
New-Item -ItemType Directory -Force $programs | Out-Null

$shell = New-Object -ComObject WScript.Shell
function New-CodexClockShortcut([string]$Path) {
    $shortcut = $shell.CreateShortcut($Path)
    $shortcut.TargetPath = $target
    $shortcut.Arguments = $targetArguments
    $shortcut.WorkingDirectory = $root
    $shortcut.Description = "Codex Clock — Windows desktop and tray"
    if ($icon) { $shortcut.IconLocation = "$icon,0" }
    $shortcut.Save()
}

$desktopLink = Join-Path $desktop "Codex Clock.lnk"
$startLink = Join-Path $programs "Codex Clock.lnk"
New-CodexClockShortcut $desktopLink
New-CodexClockShortcut $startLink

# Ask Explorer to refresh shortcuts/icons without restarting it.
try {
    Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class CodexClockShellRefresh {
    [DllImport("shell32.dll")] public static extern void SHChangeNotify(int eventId, uint flags, IntPtr item1, IntPtr item2);
}
"@
    [CodexClockShellRefresh]::SHChangeNotify(0x08000000, 0x1000, [IntPtr]::Zero, [IntPtr]::Zero)
} catch { }

Write-Host "Desktop shortcut:    $desktopLink"
Write-Host "Start Menu shortcut: $startLink"
if ($icon) { Write-Host "Icon:                $icon" } else { Write-Host "Icon:                default (codex-clock.ico missing)" }
Write-Host ""
Write-Host "Next: press Win and type 'Codex Clock', or open Start > All apps."
Write-Host "If Windows still shows an old blank icon, sign out/in once or restart Explorer."

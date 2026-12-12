param()

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.OpenFileDialog
$dialog.Title = "Select a Codex Clock backup zip"
$dialog.Filter = "Codex Clock backup (*.zip)|*.zip|All files (*.*)|*.*"
if ($dialog.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) { exit 0 }
$root = Split-Path -Parent $PSScriptRoot
Write-Host "Selected: $($dialog.FileName)"
Write-Host "Restore will stop? It will refuse if services are running. Make sure Codex Clock is stopped."
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "restore_codex_clock.ps1") -Root $root -BackupPath $dialog.FileName
Read-Host "Press Enter to close"

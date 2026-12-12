@echo off
setlocal
cd /d "%~dp0.."
echo Removing Windows "downloaded from the internet" marks from project files...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath '%CD%' -Recurse -File -ErrorAction SilentlyContinue | Unblock-File"
echo.
echo Done. Restart Codex Clock from the desktop/Start Menu shortcut.
pause

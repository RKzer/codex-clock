@echo off
setlocal
cd /d "%~dp0"
echo Stopping Codex Clock...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\stop_desktop.ps1"
echo.
pause

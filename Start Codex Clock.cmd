@echo off
setlocal
cd /d "%~dp0"
echo Starting Codex Clock desktop v1.0.2 (native FastAPI + Caddy + Collector)...
echo Docker is NOT required.
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_desktop.ps1"
echo.
echo If there was an error, read the red text above.
echo You can close this window when startup is complete.
pause

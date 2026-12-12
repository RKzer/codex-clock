@echo off
setlocal
cd /d "%~dp0.."
echo Creating a private backup (contains .env tokens and SQLite)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\scripts\backup_codex_clock.ps1"
if exist "%~dp0..\backups" start "" "%~dp0..\backups"
echo.
pause


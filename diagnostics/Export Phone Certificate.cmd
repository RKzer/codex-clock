@echo off
setlocal
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\scripts\export_lan_ca.ps1"
if exist "%~dp0..\certs" start "" "%~dp0..\certs"
echo.
echo Copy CodexClock-LAN-RootCA.crt to the phone with a USB cable.
pause


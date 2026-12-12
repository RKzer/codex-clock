@echo off
setlocal
cd /d "%~dp0.."
echo This will add a firewall rule for ONE phone IP only.
echo You will see a Windows UAC prompt. Choose Yes.
echo.
set /p PHONE=Enter the phone Wi-Fi IP (for example 192.168.1.50): 
if "%PHONE%"=="" goto :cancel
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','%~dp0..\scripts\firewall_lan.ps1','-PhoneIP','%PHONE%','-HttpsPort','8443'"
echo.
echo If Windows asked for administrator permission, approve it.
echo The elevated window will show the rule result.
pause
exit /b 0
:cancel
echo No IP entered; nothing changed.
pause


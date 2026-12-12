@echo off
setlocal
cd /d "%~dp0.."
powershell -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0..\scripts\restore_picker.ps1"


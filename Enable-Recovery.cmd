@echo off
setlocal
cd /d "%~dp0" || exit /b 1
powershell.exe -NoProfile -File "%~dp0Install.ps1"
if errorlevel 1 echo Review the error above before retrying. See Recovery.txt.
pause

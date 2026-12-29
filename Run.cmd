@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if /i not "%USERNAME%"=="readonly" (
 echo Use Launch.cmd from the extracted folder.
 pause
 exit /b 1
)
"C:\AutoCount-Invoices\runtime\python.exe" -B site_server.py
pause

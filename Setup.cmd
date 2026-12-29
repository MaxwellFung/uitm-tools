@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist "C:\AutoCount-Invoices\runtime\python.exe" (
 echo Cannot find the original AutoCount-Invoices folder.
 pause
 exit /b 1
)
if not exist "stock.sql" (
 echo Extract All before running Setup.
 pause
 exit /b 1
)
if exist "C:\Program Files\UITM Forecast" (
 echo Existing installation found. No files replaced.
 pause
 exit /b 1
)
mkdir "C:\Program Files\UITM Forecast" || exit /b 1
for %%F in (passwords.py app.css uitm-logo.png portal.js index.html forecast.py excel.py site_server.py stock.sql demand.sql setup_views.py Run.cmd) do copy /Y "%%F" "C:\Program Files\UITM Forecast\" >nul || exit /b 1
cd /d "C:\Program Files\UITM Forecast" || exit /b 1
"C:\AutoCount-Invoices\runtime\python.exe" -B setup_views.py
if errorlevel 1 echo Setup incomplete. See README.txt for retry instructions.
pause

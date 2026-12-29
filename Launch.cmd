@echo off
runas /user:DB-SERVER\readonly "cmd.exe /k cd /d C:\Program Files\UITM Forecast && Run.cmd"
if errorlevel 1 pause

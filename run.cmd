@echo off
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
set "riskdesk_exit=%ERRORLEVEL%"
pause
exit /b %riskdesk_exit%

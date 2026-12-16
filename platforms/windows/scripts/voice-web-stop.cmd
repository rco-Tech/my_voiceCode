@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0voice-web-stop.ps1" %*
exit /b %ERRORLEVEL%

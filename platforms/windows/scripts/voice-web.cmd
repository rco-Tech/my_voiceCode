@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0voice-web.ps1" %*
exit /b %ERRORLEVEL%

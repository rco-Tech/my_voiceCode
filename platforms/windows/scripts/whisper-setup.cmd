@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0whisper-setup.ps1" %*
exit /b %ERRORLEVEL%

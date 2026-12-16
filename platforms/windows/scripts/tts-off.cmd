@echo off
setlocal
if not exist "%USERPROFILE%\.config\opencode" mkdir "%USERPROFILE%\.config\opencode"
type nul > "%USERPROFILE%\.config\opencode\tts-off"
echo Spoken replies: OFF
exit /b 0

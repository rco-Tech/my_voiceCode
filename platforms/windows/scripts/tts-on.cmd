@echo off
setlocal
if exist "%USERPROFILE%\.config\opencode\tts-off" del /q "%USERPROFILE%\.config\opencode\tts-off"
echo Spoken replies: ON
if not exist "%USERPROFILE%\.config\opencode\plugins\tts.ts" (
  echo The plugin is not installed yet. Re-run install.cmd with --tts.
)
exit /b 0

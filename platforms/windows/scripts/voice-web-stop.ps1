# Stop the detached my voiceCode voice bridge.
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "voice-common.ps1")
Stop-Bridge -AppDir $PSScriptRoot
exit 0

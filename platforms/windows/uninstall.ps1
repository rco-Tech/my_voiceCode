# Uninstall my voiceCode for the current Windows user.
#
#   uninstall.cmd [--yes] [--quiet]
$ErrorActionPreference = "Stop"
$installDir = $PSScriptRoot
. (Join-Path $installDir "voice-common.ps1")
$stateDir = Get-StateDir

$yes = $false
$quiet = $false
foreach ($arg in $args) {
  switch -Regex ([string]$arg) {
    '^--?yes$' { $yes = $true }
    '^--?quiet$' { $quiet = $true }
    '^(--?help|-h)$' {
      Write-Output "Usage: uninstall.cmd [--yes] [--quiet]"
      exit 0
    }
    default {
      Write-Output ("Unknown option: {0}" -f $arg)
      exit 2
    }
  }
}

if (-not $yes -and -not $quiet) {
  $answer = Read-Host "Remove my voiceCode, its shortcuts and saved data? [y/N]"
  if ($answer -notmatch '^(y|yes)$') {
    Write-Output "Cancelled."
    exit 0
  }
}

try {
  $stopScript = Join-Path $installDir "voice-web-stop.ps1"
  if (Test-Path -LiteralPath $stopScript) {
    try { & $stopScript 2>$null | Out-Null } catch {}
  } else {
    try { Stop-Bridge -AppDir $installDir | Out-Null } catch {}
  }

  $homeDir = $env:USERPROFILE
  if (-not $homeDir) { $homeDir = [Environment]::GetFolderPath("UserProfile") }
  $configDir = Join-Path $homeDir ".config\opencode"

  # Remove the TTS plugin only when it is still the copy we installed.
  $plugin = Join-Path $configDir "plugins\tts.ts"
  $ourPlugin = Join-Path $installDir "tts-plugin.ts"
  if ((Test-Path -LiteralPath $plugin) -and (Test-Path -LiteralPath $ourPlugin)) {
    try {
      if ((Get-FileHash -LiteralPath $plugin).Hash -eq (Get-FileHash -LiteralPath $ourPlugin).Hash) {
        Remove-Item -LiteralPath $plugin -Force -ErrorAction SilentlyContinue
      }
    } catch {}
  }
  foreach ($name in @("tts-off", "tts.log", "voice-call", "voice-cmd-mute", "voice-cmd-end")) {
    Remove-Item -LiteralPath (Join-Path $configDir $name) -Force -ErrorAction SilentlyContinue
  }

  $roaming = $env:APPDATA
  if (-not $roaming) { $roaming = [Environment]::GetFolderPath("ApplicationData") }
  $startMenuDir = Join-Path $roaming "Microsoft\Windows\Start Menu\Programs\my voiceCode"
  Remove-Item -LiteralPath $startMenuDir -Recurse -Force -ErrorAction SilentlyContinue
  Remove-Item -LiteralPath (Join-Path $roaming "Microsoft\Windows\Start Menu\Programs\Startup\my voiceCode bridge.lnk") -Force -ErrorAction SilentlyContinue
  Remove-Item -LiteralPath (Join-Path (Get-DesktopDir) "my voiceCode.lnk") -Force -ErrorAction SilentlyContinue

  $currentPath = [Environment]::GetEnvironmentVariable("Path", "User")
  if ($currentPath) {
    $wanted = $installDir.TrimEnd('\').ToLowerInvariant()
    $kept = @()
    $changed = $false
    foreach ($part in ($currentPath -split ';')) {
      if ($part.Trim() -eq "") { continue }
      if ($part.Trim().TrimEnd('\').ToLowerInvariant() -eq $wanted) {
        $changed = $true
        continue
      }
      $kept += $part
    }
    if ($changed) { [Environment]::SetEnvironmentVariable("Path", ($kept -join ';'), "User") }
  }

  Set-Location ([System.IO.Path]::GetTempPath())
  if (Test-Path -LiteralPath $stateDir) {
    Remove-Item -LiteralPath $stateDir -Recurse -Force -ErrorAction SilentlyContinue
  }
  $pending = @()
  if (Test-Path -LiteralPath $installDir) { $pending += $installDir }
  if (Test-Path -LiteralPath $stateDir) { $pending += $stateDir }
  if ($pending.Count -gt 0) {
    # uninstall.cmd is still being read from the app folder while this script
    # runs, so remove that folder from a detached PowerShell just after the
    # .cmd wrapper has exited.
    $quoted = ($pending | ForEach-Object { "'" + $_.Replace("'", "''") + "'" }) -join ","
    $cleanup = "Start-Sleep -Milliseconds 1000; Remove-Item -LiteralPath @(" + $quoted + ") -Recurse -Force -ErrorAction SilentlyContinue"
    $encoded = [Convert]::ToBase64String([System.Text.Encoding]::Unicode.GetBytes($cleanup))
    try {
      Start-Process -FilePath "powershell.exe" -ArgumentList ("-NoProfile -WindowStyle Hidden -EncodedCommand " + $encoded) -WindowStyle Hidden | Out-Null
    } catch {}
  }

  if (-not $quiet) { Write-Output "my voiceCode uninstalled." }
  exit 0
} catch {
  Write-Output ("Uninstall failed: {0}" -f $_.Exception.Message)
  exit 1
}

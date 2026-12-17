# Install my voiceCode for the current Windows user (no administrator rights).
#
# Run install.cmd (double-click or from a terminal). Options:
#   --tts           also install the plugin that speaks OpenCode replies
#   --desktop       create a desktop shortcut without asking
#   --no-desktop    do not create a desktop shortcut
#   --no-startup    do not start the bridge at sign-in
#   --no-path       do not add the app folder to the user PATH
#   --quiet         only print errors
$ErrorActionPreference = "Stop"
$ScriptDir = $PSScriptRoot
$Repo = (Resolve-Path (Join-Path $ScriptDir "..\..")).Path
. (Join-Path $ScriptDir "scripts\voice-common.ps1")

function Show-Usage {
  Write-Output "Usage: install.cmd [--tts] [--desktop | --no-desktop] [--no-startup] [--no-path] [--quiet]"
}

function Test-PythonCandidate {
  param([string]$Candidate)
  if (-not $Candidate) { return $null }
  if ($Candidate.ToLowerInvariant().Contains("\windowsapps\")) { return $null }
  if (-not (Test-Path -LiteralPath $Candidate -PathType Leaf)) { return $null }
  $saved = $ErrorActionPreference
  $ErrorActionPreference = "Continue"
  try {
    $out = & $Candidate -c "import sys; print(sys.executable); raise SystemExit(0 if sys.version_info >= (3, 9) else 3)" 2>$null
    $code = $LASTEXITCODE
  } catch {
    $code = 1
    $out = $null
  } finally {
    $ErrorActionPreference = $saved
  }
  if ($code -ne 0 -or -not $out) { return $null }
  $resolved = ([string]($out | Select-Object -First 1)).Trim()
  if ($resolved -and (Test-Path -LiteralPath $resolved -PathType Leaf)) { return $resolved }
  return $null
}

function Find-Python {
  $seen = @{}
  if ($env:VOICE_PYTHON) {
    $chosen = Test-PythonCandidate $env:VOICE_PYTHON
    if (-not $chosen) {
      throw ("VOICE_PYTHON is not a usable Python 3.9 or newer: {0}" -f $env:VOICE_PYTHON)
    }
    return $chosen
  }
  $candidates = New-Object System.Collections.ArrayList
  foreach ($name in @("python.exe", "python3.exe")) {
    foreach ($command in @(Get-Command $name -All -ErrorAction SilentlyContinue)) {
      if ($command.Source) { [void]$candidates.Add([string]$command.Source) }
    }
  }
  $launchers = @(Get-Command "py.exe" -All -ErrorAction SilentlyContinue | Where-Object {
    $_.Source -and -not $_.Source.ToLowerInvariant().Contains("\windowsapps\")
  })
  if ($launchers.Count -gt 0) {
    $saved = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
      $out = & $launchers[0].Source -3 -c "import sys; print(sys.executable)" 2>$null
      if ($LASTEXITCODE -eq 0 -and $out) {
        [void]$candidates.Add(([string]($out | Select-Object -First 1)).Trim())
      }
    } catch {
    } finally {
      $ErrorActionPreference = $saved
    }
  }
  foreach ($candidate in $candidates) {
    $key = ([string]$candidate).ToLowerInvariant()
    if (-not $key -or $seen.ContainsKey($key)) { continue }
    $seen[$key] = $true
    $chosen = Test-PythonCandidate $candidate
    if ($chosen) { return $chosen }
  }
  throw "No suitable Python 3.9 or newer was found. Install Python from python.org, or set VOICE_PYTHON to python.exe."
}

function New-Shortcut {
  param(
    [string]$Path,
    [string]$Target,
    [string]$Arguments = "",
    [string]$WorkingDirectory = "",
    [string]$Description = "",
    [int]$WindowStyle = 1,
    [string]$IconLocation = ""
  )
  $folder = Split-Path -Parent $Path
  New-Item -ItemType Directory -Path $folder -Force | Out-Null
  if (Test-Path -LiteralPath $Path) { Remove-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue }
  $shell = New-Object -ComObject WScript.Shell
  $shortcut = $shell.CreateShortcut($Path)
  $shortcut.TargetPath = $Target
  if ($Arguments) { $shortcut.Arguments = $Arguments }
  if ($WorkingDirectory) { $shortcut.WorkingDirectory = $WorkingDirectory }
  if ($Description) { $shortcut.Description = $Description }
  $shortcut.WindowStyle = $WindowStyle
  if ($IconLocation) { $shortcut.IconLocation = $IconLocation }
  $shortcut.Save()
}

function Add-UserPath {
  param([string]$Directory)
  $current = [Environment]::GetEnvironmentVariable("Path", "User")
  $wanted = $Directory.TrimEnd('\').ToLowerInvariant()
  if ($current) {
    foreach ($part in ($current -split ';')) {
      if ($part.Trim().TrimEnd('\').ToLowerInvariant() -eq $wanted) { return $false }
    }
  }
  if ($current -and $current.Trim().Length -gt 0) {
    $new = $current.TrimEnd(';') + ";" + $Directory
  } else {
    $new = $Directory
  }
  [Environment]::SetEnvironmentVariable("Path", $new, "User")
  return $true
}

$options = @{
  Desktop = $null
  Tts = $false
  Startup = $true
  Quiet = $false
  NoPath = [bool]$env:VOICE_NO_PATH
  Help = $false
}
foreach ($arg in $args) {
  switch -Regex ([string]$arg) {
    '^(--?help|-h)$' { $options.Help = $true }
    '^--?tts$' { $options.Tts = $true }
    '^--?desktop$' { $options.Desktop = $true }
    '^--?no-desktop$' { $options.Desktop = $false }
    '^--?startup$' { $options.Startup = $true }
    '^--?no-startup$' { $options.Startup = $false }
    '^--?quiet$' { $options.Quiet = $true }
    '^--?no-path$' { $options.NoPath = $true }
    default {
      Write-Output ("Unknown option: {0}" -f $arg)
      Show-Usage
      exit 2
    }
  }
}
if ($options.Help) {
  Show-Usage
  exit 0
}

try {
  $shared = Join-Path $Repo "shared"
  $windowsDir = Join-Path $Repo "platforms\windows"
  foreach ($rel in @(
    "shared\bridge\server.py",
    "shared\bridge\runner.py",
    "shared\bridge\whisper.py",
    "shared\web\index.html",
    "shared\web\app.js",
    "shared\web\mic-worklet.js",
    "shared\web\sw.js",
    "shared\web\manifest.webmanifest",
    "shared\web\icons\icon.ico",
    "platforms\windows\bridge_platform.py",
    "platforms\windows\scripts\voice-common.ps1",
    "platforms\windows\scripts\voice-web.ps1",
    "platforms\windows\scripts\voice-web-stop.ps1",
    "platforms\windows\uninstall.ps1",
    "platforms\windows\opencode\plugins\tts.ts"
  )) {
    if (-not (Test-Path -LiteralPath (Join-Path $Repo $rel))) {
      throw ("Missing installer file: {0}. Run install.cmd from the repository." -f $rel)
    }
  }

  $localBase = $env:LOCALAPPDATA
  if (-not $localBase) { $localBase = [Environment]::GetFolderPath("LocalApplicationData") }
  $roaming = $env:APPDATA
  if (-not $roaming) { $roaming = [Environment]::GetFolderPath("ApplicationData") }
  $homeDir = $env:USERPROFILE
  if (-not $homeDir) { $homeDir = [Environment]::GetFolderPath("UserProfile") }
  $installDir = Join-Path $localBase "Programs\my_voiceCode"
  $stateDir = Get-StateDir
  $configDir = Join-Path $homeDir ".config\opencode"

  $python = Find-Python

  $createDesktop = $options.Desktop
  if ($null -eq $createDesktop) {
    if ($options.Quiet) {
      $createDesktop = $false
    } else {
      $answer = Read-Host "Create a desktop shortcut? [y/N]"
      $createDesktop = ($answer -match '^(y|yes)$')
    }
  }

  # An already running bridge keeps serving the old code; stop it first.
  $oldStop = Join-Path $installDir "voice-web-stop.cmd"
  if (Test-Path -LiteralPath $oldStop) {
    try { & $oldStop 2>$null | Out-Null } catch {}
  }

  New-Item -ItemType Directory -Path $installDir -Force | Out-Null
  New-Item -ItemType Directory -Path (Join-Path $installDir "icons") -Force | Out-Null
  New-Item -ItemType Directory -Path $stateDir -Force | Out-Null

  $webDir = Join-Path $shared "web"
  foreach ($name in @("index.html", "app.js", "mic-worklet.js", "sw.js", "manifest.webmanifest")) {
    Copy-Item -LiteralPath (Join-Path $webDir $name) -Destination (Join-Path $installDir $name) -Force
  }
  Copy-Item -Path (Join-Path $webDir "icons\*.png") -Destination (Join-Path $installDir "icons") -Force
  Copy-Item -LiteralPath (Join-Path $webDir "icons\icon.ico") -Destination (Join-Path $installDir "icons") -Force
  Copy-Item -LiteralPath (Join-Path $shared "bridge\server.py") -Destination $installDir -Force
  Copy-Item -LiteralPath (Join-Path $shared "bridge\runner.py") -Destination $installDir -Force
  Copy-Item -LiteralPath (Join-Path $shared "bridge\whisper.py") -Destination $installDir -Force
  Copy-Item -LiteralPath (Join-Path $windowsDir "bridge_platform.py") -Destination $installDir -Force
  Copy-Item -Path (Join-Path $windowsDir "scripts\*") -Destination $installDir -Force
  Copy-Item -LiteralPath (Join-Path $windowsDir "uninstall.ps1") -Destination $installDir -Force
  Copy-Item -LiteralPath (Join-Path $windowsDir "uninstall.cmd") -Destination $installDir -Force
  Copy-Item -LiteralPath (Join-Path $windowsDir "opencode\plugins\tts.ts") -Destination (Join-Path $installDir "tts-plugin.ts") -Force
  $notices = Join-Path $Repo "THIRD_PARTY_NOTICES.md"
  if (Test-Path -LiteralPath $notices) {
    Copy-Item -LiteralPath $notices -Destination $installDir -Force
  }

  $utf8 = New-Object System.Text.UTF8Encoding($false)
  [System.IO.File]::WriteAllText((Join-Path $installDir "python-path.txt"), $python + "`r`n", $utf8)

  # Build the Chromium side-panel extension next to the app so it can be
  # loaded unpacked from edge://extensions or chrome://extensions.
  $extensionDir = Join-Path $installDir "extension"
  $extensionBuilt = $false
  $extensionBuild = Join-Path $Repo "platforms\browser-extension\build.py"
  if (Test-Path -LiteralPath $extensionBuild) {
    try {
      & $python $extensionBuild --out $extensionDir | Out-Null
      $extensionBuilt = $true
    } catch {
      Write-Output ("Could not build the browser extension: {0}" -f $_.Exception.Message)
    }
  }

  # Keep a memory file from the repository when the state folder has none yet.
  $repoMemory = Join-Path $Repo "memory.md"
  $stateMemory = Join-Path $stateDir "memory.md"
  if ((Test-Path -LiteralPath $repoMemory) -and -not (Test-Path -LiteralPath $stateMemory)) {
    Copy-Item -LiteralPath $repoMemory -Destination $stateMemory -Force
  }

  $pluginDest = Join-Path $configDir "plugins\tts.ts"
  $ourPlugin = Join-Path $installDir "tts-plugin.ts"
  $ttsStatus = "not installed (add it with install.cmd --tts)"
  if ($options.Tts -or (Test-Path -LiteralPath $pluginDest)) {
    New-Item -ItemType Directory -Path (Split-Path -Parent $pluginDest) -Force | Out-Null
    if ((Test-Path -LiteralPath $pluginDest) -and ((Get-FileSha256 -Path $pluginDest) -ne (Get-FileSha256 -Path $ourPlugin))) {
      $backup = $pluginDest + ".bak." + [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
      Copy-Item -LiteralPath $pluginDest -Destination $backup -Force
      Write-Output ("Backed up the existing TTS plugin to {0}" -f $backup)
    }
    Copy-Item -LiteralPath $ourPlugin -Destination $pluginDest -Force
    $ttsStatus = $pluginDest
  }

  $json = Join-Path $configDir "opencode.json"
  $jsonc = Join-Path $configDir "opencode.jsonc"
  if (Test-Path -LiteralPath $jsonc) {
    $configNote = "Keeping existing $jsonc"
  } elseif (Test-Path -LiteralPath $json) {
    $configNote = "Keeping existing $json"
  } else {
    New-Item -ItemType Directory -Path $configDir -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $shared "opencode\opencode.json.example") -Destination $json -Force
    $configNote = "Created $json (adjust the model if needed)"
  }

  $iconLocation = (Join-Path $installDir "icons\icon.ico") + ",0"
  $startMenuDir = Join-Path $roaming "Microsoft\Windows\Start Menu\Programs\my voiceCode"
  New-Shortcut -Path (Join-Path $startMenuDir "my voiceCode.lnk") -Target (Join-Path $installDir "voice-web.cmd") -WorkingDirectory $installDir -Description "Talk to your OpenCode session by voice" -WindowStyle 7 -IconLocation $iconLocation
  New-Shortcut -Path (Join-Path $startMenuDir "Uninstall my voiceCode.lnk") -Target (Join-Path $installDir "uninstall.cmd") -WorkingDirectory $installDir -Description "Uninstall my voiceCode" -WindowStyle 1 -IconLocation $iconLocation

  $startupShortcut = Join-Path $roaming "Microsoft\Windows\Start Menu\Programs\Startup\my voiceCode bridge.lnk"
  if ($options.Startup) {
    New-Shortcut -Path $startupShortcut -Target (Join-Path $installDir "voice-web.cmd") -Arguments "--start" -WorkingDirectory $installDir -Description "Start the my voiceCode bridge at sign-in" -WindowStyle 7
  } else {
    Remove-Item -LiteralPath $startupShortcut -Force -ErrorAction SilentlyContinue
  }

  $desktopCreated = $false
  if ($createDesktop) {
    New-Shortcut -Path (Join-Path (Get-DesktopDir) "my voiceCode.lnk") -Target (Join-Path $installDir "voice-web.cmd") -WorkingDirectory $installDir -Description "Talk to your OpenCode session by voice" -WindowStyle 7 -IconLocation $iconLocation
    $desktopCreated = $true
  }

  $pathAdded = $false
  if (-not $options.NoPath) {
    $pathAdded = Add-UserPath -Directory $installDir
  }

  if (-not $options.Quiet) {
    Write-Output ""
    Write-Output "Installed my voiceCode:"
    Write-Output ("  app:       {0}" -f $installDir)
    Write-Output ("  data:      {0}" -f $stateDir)
    Write-Output ("  python:    {0}" -f $python)
    Write-Output ("  shortcuts: {0}" -f $startMenuDir)
    if ($desktopCreated) { Write-Output "             desktop shortcut created" }
    if ($options.Startup) { Write-Output "             starts at sign-in" }
    if ($extensionBuilt) { Write-Output ("  extension: {0}" -f $extensionDir) }
    Write-Output ("  plugin:    {0}" -f $ttsStatus)
    Write-Output ("  config:    {0}" -f $configNote)
    if ($pathAdded) { Write-Output "  PATH:      added to your user PATH (open a new terminal to use voice-web)" }
    Write-Output ""
    Write-Output "Next:"
    Write-Output "  1. Connect Google in OpenCode: /connect -> Google -> Gemini API key"
    Write-Output "  2. Run voice-web from a new terminal, or open 'my voiceCode' from the Start menu"
    Write-Output "  3. In Edge or Chrome, choose Install app to pin my voiceCode"
    if ($extensionBuilt) { Write-Output ("  4. Optional side panel: load {0} unpacked at edge://extensions or chrome://extensions" -f $extensionDir) }
  }
  exit 0
} catch {
  Write-Output ("Install failed: {0}" -f $_.Exception.Message)
  exit 1
}

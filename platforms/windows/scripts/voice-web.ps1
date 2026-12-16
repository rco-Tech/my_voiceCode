# Start the my voiceCode bridge, open the app and pair the browser.
#
#   voice-web          start the bridge, open the app and pair the browser
#   voice-web --pair   print the pairing link, to open in a different browser
#   voice-web --start  start the bridge only (used at sign-in)
#   voice-web --stop   stop the bridge
#
# VOICE_PORT changes the port (default 8787). It is remembered in the state
# folder, so the bridge uses the same port after a restart.
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "voice-common.ps1")
$appDir = $PSScriptRoot
$stateDir = Get-StateDir
$action = "open"

foreach ($arg in $args) {
  switch ([string]$arg) {
    "--pair" { $action = "pair" }
    "--start" { $action = "start" }
    "--stop" { $action = "stop" }
    default {
      Write-Output ("Unknown option: {0}" -f $arg)
      exit 2
    }
  }
}

if ($action -eq "stop") {
  Stop-Bridge -AppDir $appDir
  exit 0
}

$port = Get-Port
if (-not (Test-Bridge -Port $port)) {
  $pythonFile = Join-Path $appDir "python-path.txt"
  if (-not (Test-Path -LiteralPath $pythonFile)) {
    Write-Output "Python is not recorded yet. Run install.cmd again."
    exit 1
  }
  $python = (Get-Content -LiteralPath $pythonFile -Raw).Trim()
  if (-not $python -or -not (Test-Path -LiteralPath $python)) {
    Write-Output ("The recorded Python was not found: {0}. Run install.cmd again." -f $python)
    exit 1
  }
  $pythonw = Join-Path (Split-Path -Parent $python) "pythonw.exe"
  $executable = $python
  if (Test-Path -LiteralPath $pythonw) { $executable = $pythonw }
  $server = Join-Path $appDir "server.py"
  if (-not (Test-Path -LiteralPath $server)) {
    Write-Output "server.py is missing. Run install.cmd again."
    exit 1
  }
  New-Item -ItemType Directory -Path $stateDir -Force | Out-Null
  $env:VOICE_PORT = [string]$port
  $proc = Start-Process -FilePath $executable -ArgumentList ('"' + $server + '"') -WorkingDirectory $appDir -WindowStyle Hidden -PassThru
  $pidFile = Join-Path $stateDir "server.pid"
  Set-Content -LiteralPath $pidFile -Value ([string]$proc.Id) -Encoding ASCII

  $healthy = $false
  for ($i = 0; $i -lt 60; $i++) {
    if (Test-Bridge -Port $port) { $healthy = $true; break }
    if (-not (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 200
  }
  if (-not $healthy) {
    if (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue) {
      Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
    $logFile = Join-Path $stateDir "server.log"
    Write-Output ("my voiceCode did not start. Check {0}." -f $logFile)
    if (Test-Path -LiteralPath $logFile) {
      $tail = @(Get-Content -LiteralPath $logFile -Tail 4 -ErrorAction SilentlyContinue)
      if ($tail.Count -gt 0) { Write-Output ($tail -join [Environment]::NewLine) }
    }
    exit 1
  }
  Set-Content -LiteralPath (Join-Path $stateDir "port") -Value ([string]$port) -Encoding ASCII
  Write-Output ("my voiceCode started: http://127.0.0.1:{0} (pid {1})" -f $port, $proc.Id)
} else {
  Write-Output ("my voiceCode is already running: http://127.0.0.1:{0}" -f $port)
}

if ($action -eq "start") { exit 0 }

$url = Get-PairUrl -Port $port
if (-not $url) {
  Write-Output "Could not read the pairing token. Restart the bridge."
  exit 1
}
if ($action -eq "pair") {
  Write-Output "Open this link once in the browser you use for my voiceCode."
  Write-Output "Keep it private: it gives access to the bridge."
  Write-Output $url
  exit 0
}
try {
  Start-Process $url
} catch {
  Write-Output ("Open this link in your browser: {0}" -f $url)
}
exit 0

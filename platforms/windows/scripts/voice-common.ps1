# Shared helpers for the Windows launcher scripts (PowerShell 5.1 compatible).

function Get-StateDir {
  $base = $env:LOCALAPPDATA
  if (-not $base) { $base = [Environment]::GetFolderPath("LocalApplicationData") }
  return (Join-Path $base "my_voiceCode")
}

function Get-FileSha256 {
  param([string]$Path)
  $sha = [System.Security.Cryptography.SHA256]::Create()
  try {
    $stream = [System.IO.File]::OpenRead($Path)
    try {
      return ([System.BitConverter]::ToString($sha.ComputeHash($stream))).Replace("-", "")
    } finally {
      $stream.Dispose()
    }
  } finally {
    $sha.Dispose()
  }
}

function Get-DesktopDir {
  if ($env:VOICE_DESKTOP_DIR) { return $env:VOICE_DESKTOP_DIR }
  return [Environment]::GetFolderPath("Desktop")
}

function Get-Port {
  if ($env:VOICE_PORT -and $env:VOICE_PORT -match '^\d+$') { return [int]$env:VOICE_PORT }
  $file = Join-Path (Get-StateDir) "port"
  if (Test-Path -LiteralPath $file) {
    $raw = Get-Content -LiteralPath $file -Raw -ErrorAction SilentlyContinue
    if ($raw -and $raw.Trim() -match '^\d+$') { return [int]$raw.Trim() }
  }
  return 8787
}

function Test-Bridge {
  param([int]$Port)
  $response = $null
  try {
    $request = [System.Net.HttpWebRequest]::Create(("http://127.0.0.1:{0}/health" -f $Port))
    $request.Timeout = 800
    $request.ReadWriteTimeout = 800
    $request.Proxy = $null
    $response = $request.GetResponse()
    $reader = New-Object System.IO.StreamReader($response.GetResponseStream(), [System.Text.Encoding]::UTF8)
    $body = $reader.ReadToEnd()
    $reader.Close()
    return ($body -match '"ok"\s*:\s*true')
  } catch {
    return $false
  } finally {
    if ($response) { $response.Close() }
  }
}

function Get-PairUrl {
  param([int]$Port)
  $tokenFile = Join-Path (Get-StateDir) "bridge-token"
  if (-not (Test-Path -LiteralPath $tokenFile)) { return $null }
  $token = Get-Content -LiteralPath $tokenFile -Raw -ErrorAction SilentlyContinue
  if (-not $token) { return $null }
  $token = $token.Trim()
  if (-not $token) { return $null }
  return ("http://127.0.0.1:{0}/#pair={1}" -f $Port, $token)
}

function Get-BridgePid {
  param([string]$AppDir)
  $pidFile = Join-Path (Get-StateDir) "server.pid"
  if (-not (Test-Path -LiteralPath $pidFile)) { return $null }
  $raw = Get-Content -LiteralPath $pidFile -Raw -ErrorAction SilentlyContinue
  if (-not $raw) { return $null }
  $processId = 0
  if (-not [int]::TryParse($raw.Trim(), [ref]$processId)) { return $null }
  if ($processId -le 0) { return $null }
  $process = Get-CimInstance Win32_Process -Filter ("ProcessId = " + $processId) -ErrorAction SilentlyContinue
  if (-not $process -or -not $process.CommandLine) { return $null }
  $serverPath = Join-Path $AppDir "server.py"
  if (([string]$process.CommandLine).ToLowerInvariant().Contains($serverPath.ToLowerInvariant())) {
    return $processId
  }
  return $null
}

function Stop-Bridge {
  param([string]$AppDir)
  $state = Get-StateDir
  $pidFile = Join-Path $state "server.pid"
  if (-not (Test-Path -LiteralPath $pidFile)) {
    Write-Output "my voiceCode is not running."
    return
  }
  $processId = Get-BridgePid -AppDir $AppDir
  if ($processId) {
    Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
    for ($i = 0; $i -lt 50; $i++) {
      if (-not (Get-Process -Id $processId -ErrorAction SilentlyContinue)) { break }
      Start-Sleep -Milliseconds 100
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
    Write-Output ("Stopped my voiceCode (pid {0})." -f $processId)
  } else {
    # The saved process is gone, or the id now belongs to another program.
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
    Write-Output "my voiceCode was not running (removed a stale pid file)."
  }
  $marker = Join-Path (Join-Path $env:USERPROFILE ".config\opencode") "voice-call"
  Remove-Item -LiteralPath $marker -Force -ErrorAction SilentlyContinue
}

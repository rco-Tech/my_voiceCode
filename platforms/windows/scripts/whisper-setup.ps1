# Download whisper.cpp's whisper-server and a GGML base model for local,
# offline speech recognition (used by the "Local voice" button).
#
#   whisper-setup.cmd
#   powershell -ExecutionPolicy Bypass -File whisper-setup.ps1 [-Dir <folder>] [-Quiet]
param(
  [string]$Dir = "",
  [switch]$Quiet
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

if (-not $Dir) {
  $local = $env:LOCALAPPDATA
  if (-not $local) { $local = [Environment]::GetFolderPath("LocalApplicationData") }
  $Dir = Join-Path $local "my_voiceCode\whisper"
}
New-Item -ItemType Directory -Path $Dir -Force | Out-Null

$arch = $env:PROCESSOR_ARCHITECTURE
if (-not $arch) { $arch = "AMD64" }
$asset = if ($arch -match 'ARM64') { "whisper-bin-win-cpu-arm64.zip" } else { "whisper-bin-x64.zip" }
$release = "https://github.com/ggml-org/whisper.cpp/releases/download/b5907/" + $asset
$modelUrl = "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-base-q5_1.bin"
$modelHash = "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898"
$modelName = "ggml-base-q5_1.bin"
$modelPath = Join-Path $Dir $modelName

$work = Join-Path $env:TEMP ("voicecode-whisper-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $work -Force | Out-Null
try {
  $server = Join-Path $Dir "whisper-server.exe"
  if (-not (Test-Path -LiteralPath $server)) {
    if (-not $Quiet) { Write-Output "Downloading whisper.cpp server ($asset)..." }
    $zip = Join-Path $work "whisper.zip"
    Invoke-WebRequest -UseBasicParsing -Uri $release -OutFile $zip
    $extract = Join-Path $work "unzipped"
    Expand-Archive -Path $zip -DestinationPath $extract -Force
    $releaseDir = Join-Path $extract "Release"
    if (-not (Test-Path -LiteralPath (Join-Path $releaseDir "whisper-server.exe"))) {
      $found = Get-ChildItem -Path $extract -Recurse -Filter "whisper-server.exe" | Select-Object -First 1
      if (-not $found) { throw "whisper-server.exe was not found in the downloaded archive." }
      $releaseDir = $found.DirectoryName
    }
    Copy-Item -LiteralPath (Join-Path $releaseDir "whisper-server.exe") -Destination $Dir -Force
    Get-ChildItem -LiteralPath $releaseDir -Filter "*.dll" | ForEach-Object {
      Copy-Item -LiteralPath $_.FullName -Destination $Dir -Force
    }
  } else {
    if (-not $Quiet) { Write-Output "whisper-server.exe is already installed." }
  }

  $needModel = $true
  if (Test-Path -LiteralPath $modelPath) {
    $existing = (Get-FileHash -LiteralPath $modelPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($existing -eq $modelHash) { $needModel = $false }
  }
  if ($needModel) {
    if (-not $Quiet) { Write-Output "Downloading $modelName (about 60 MB)..." }
    Invoke-WebRequest -UseBasicParsing -Uri $modelUrl -OutFile $modelPath
  }
  $actual = (Get-FileHash -LiteralPath $modelPath -Algorithm SHA256).Hash.ToLowerInvariant()
  if ($actual -ne $modelHash) {
    Remove-Item -LiteralPath $modelPath -Force -ErrorAction SilentlyContinue
    throw "The downloaded model did not match its SHA-256 checksum."
  }
  if (-not $Quiet) {
    Write-Output ""
    Write-Output "Local Whisper is ready in: $Dir"
    Write-Output "Restart the my voiceCode bridge, open the app, and click Local voice."
  }
  exit 0
} catch {
  Write-Output ("Whisper setup failed: " + $_.Exception.Message)
  exit 1
} finally {
  Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}

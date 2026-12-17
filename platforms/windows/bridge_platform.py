"""Windows platform layer for the shared bridge.

The shared bridge in shared/bridge/server.py calls these functions. The
Android version is platforms/android/bridge_platform.py and offers the same
names.
"""

import base64
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

from runner import run_cmd

NAME = "windows"
PATHS_USE_SESSION_DIR = True
OPEN_BUTTON_LABEL = "Open"
NOT_PAIRED = (
    "This browser is not paired with the bridge. "
    "Start the bridge again and open the pairing link it prints."
)
PAIR_INVALID = (
    "That pairing code is not valid. "
    "Start the bridge again and open the pairing link it prints."
)

DEVICE = "on the user's Windows PC"
VERB = "click"
OPEN_APP_GUIDANCE = (
    "Use open_app to open an installed Windows app by name (such as Chrome, Edge, "
    "Notepad, Calculator or Spotify); if several apps match, ask the user which one."
)
OPEN_MAPS_GUIDANCE = (
    "Use open_maps to open Google Maps directions to a destination in the default browser."
)
OPEN_URL_GUIDANCE = "Use open_url to open an http(s) link in the default browser."
OPEN_FILE_GUIDANCE = (
    "Use open_file to open a local file path: text and code files open in an editor, "
    "and documents, images, audio and video files open in their default app; "
    "other file types are only shown in Explorer."
)
MEDIA_GUIDANCE = (
    "Use media to control playback in a media app on the PC (such as Spotify or "
    "a browser playing media). Actions: status reports what is playing and "
    "whether it is playing or paused; play, pause, toggle, next and previous "
    "control the player. Pass app (for example Spotify or Edge) when the user "
    "names a player."
)
MEDIA_TOOL_DESCRIPTION = (
    "Control media playback in an app on the PC. Actions: status reports what "
    "is playing and whether it is playing or paused; play, pause, toggle, next "
    "and previous control the player. Pass app (for example Spotify or Edge) "
    "when the user names a player."
)
MEDIA_APP_PARAM = "Optional player/app name, such as Spotify or Edge."

TOOL_DESCRIPTIONS = {
    "open_maps": (
        "Open Google Maps directions to a destination in the default browser. Pass "
        "the full address or place name the user gave."
    ),
    "open_url": "Open an http(s) URL in the default browser.",
    "open_file": (
        "Open a local file or folder on the PC. Text and code files open in an editor, "
        "documents, images, audio and video open in their default app, and other files "
        "are only shown in Explorer. Use when the user asks to open or edit a project "
        "file, or to show a folder."
    ),
    "open_app": (
        "Open an installed Windows app by name. Use for Chrome, Edge, Notepad, "
        "Calculator, Spotify, and similar apps. If several apps match, ask the "
        "user which one they mean."
    ),
    "media": MEDIA_TOOL_DESCRIPTION,
}

OPEN_FILE_PARAM = "Absolute or relative path to the local file or folder."
OPEN_APP_PARAM = "App name such as Chrome, Edge, Notepad or Calculator."

OPEN_TIMEOUT = 20
APP_CACHE_MAX_AGE = 24 * 60 * 60
_STATE_DIR = None

# Text and code files open in the editor. Formats that Windows runs or treats as
# scripts (.bat, .cmd, .ps1, .js is safe in an editor but .bat is not) are left
# to the Explorer-only rule below.
TEXT_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".rst", ".adoc", ".log", ".csv", ".tsv",
    ".json", ".jsonc", ".json5", ".xml", ".yaml", ".yml", ".toml", ".ini",
    ".cfg", ".conf", ".properties", ".env",
    ".html", ".htm", ".css", ".scss", ".sass", ".less",
    ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue", ".svelte",
    ".py", ".pyw", ".rb", ".php", ".pl", ".lua", ".r", ".go", ".rs", ".c",
    ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".cs", ".java", ".kt",
    ".kts", ".scala", ".swift", ".m", ".mm", ".sql", ".graphql", ".gql",
    ".proto", ".sh", ".bash", ".zsh", ".fish",
}
# Document, image, audio and video types open in their default app.
DEFAULT_APP_EXTENSIONS = {
    ".pdf", ".docx", ".doc", ".rtf", ".odt", ".xlsx", ".xls", ".ods",
    ".pptx", ".ppt", ".odp", ".epub", ".mobi",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff",
    ".ico", ".svg", ".heic", ".avif",
    ".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".oga", ".opus",
    ".wma", ".mid", ".midi",
    ".mp4", ".m4v", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".mpg",
    ".mpeg", ".3gp",
}


def state_dir(root):
    base = os.environ.get("LOCALAPPDATA")
    parent = Path(base) if base else Path.home() / "AppData" / "Local"
    return parent / "my_voiceCode"


def configure(storage):
    global _STATE_DIR
    _STATE_DIR = Path(storage)


def storage():
    return _STATE_DIR or state_dir(None)


def opencode():
    """Return the full path of opencode.exe; never use the .cmd shim."""
    override = os.environ.get("VOICE_OPENCODE", "").strip()
    if override:
        path = Path(override)
        if path.suffix.lower() != ".exe":
            raise RuntimeError(
                f"VOICE_OPENCODE must point to opencode.exe, not {path.name or override}. "
                "The bridge does not run OpenCode through cmd.exe."
            )
        if not path.is_file():
            raise RuntimeError(f"VOICE_OPENCODE is set to {override}, but that file does not exist.")
        return str(path)

    found = shutil.which("opencode.exe")
    if found:
        return found
    for base in (os.environ.get("APPDATA"), os.environ.get("LOCALAPPDATA")):
        if not base:
            continue
        candidate = (
            Path(base) / "npm" / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
        )
        if candidate.is_file():
            return str(candidate)

    shim = shutil.which("opencode.cmd") or shutil.which("opencode.ps1") or shutil.which("opencode")
    if shim:
        raise RuntimeError(
            f"Found only the OpenCode command shim ({shim}), not opencode.exe. "
            "The bridge does not run OpenCode through cmd.exe. Install OpenCode for "
            "Windows or set VOICE_OPENCODE to the full path of opencode.exe."
        )
    raise RuntimeError(
        "OpenCode was not found. Install OpenCode for Windows or set VOICE_OPENCODE "
        "to the full path of opencode.exe."
    )


def notify_call(active, new=False):
    # No native notification until Phase 2. The page has its own Mute and End
    # buttons, and the voice-call marker file still works.
    return None


def _open_in_browser(url):
    try:
        os.startfile(url)
    except OSError as error:
        return False, str(error)
    return True, "Opened in the default browser."


def open_url(url):
    if not isinstance(url, str) or len(url) > 2000:
        return False, "Invalid URL."
    if not (url.startswith("https://") or url.startswith("http://")):
        return False, "Only http(s) URLs are allowed."
    return _open_in_browser(url)


def open_maps(destination):
    if not isinstance(destination, str) or not destination.strip():
        return False, "No destination specified."
    destination = destination.strip()[:500]
    encoded = quote(destination, safe="")
    url = (
        "https://www.google.com/maps/dir/?api=1&origin=Current+Location&destination="
        + encoded
        + "&travelmode=driving&dir_action=navigate"
    )
    ok, message = _open_in_browser(url)
    if not ok:
        return False, message or "Could not open Maps."
    return True, f"Sent the route to {destination}."


def _norm(text):
    return re.sub(r"[\W_]+", " ", str(text).casefold()).strip()


def _read_app_cache(cache_file):
    try:
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        apps = [
            {"name": str(item["name"]), "id": str(item["id"])}
            for item in cached["apps"]
            if isinstance(item, dict) and item.get("name") and item.get("id")
        ]
        return {"time": float(cached["time"]), "apps": apps}
    except Exception:  # noqa: BLE001
        return None


def _list_start_apps():
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"
    )
    proc = run_cmd(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], 30
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "Get-StartApps failed").strip()
        raise RuntimeError(detail[-300:])
    out = (proc.stdout or "").strip()
    if not out:
        return []
    data = json.loads(out)
    if isinstance(data, dict):
        data = [data]
    apps = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or "").strip()
        app_id = str(item.get("AppID") or "").strip()
        if not name or not app_id:
            continue
        if "uninstall" in _norm(name):
            continue
        apps.append({"name": name, "id": app_id})
    return apps


def start_apps(refresh=False):
    """Installed Start-menu apps (desktop and Store), cached for a day."""
    cache_file = storage() / "start-apps-cache.json"
    cached = _read_app_cache(cache_file)
    if not refresh and cached is not None and time.time() - cached["time"] < APP_CACHE_MAX_AGE:
        return cached["apps"]
    try:
        apps = _list_start_apps()
    except Exception as error:  # noqa: BLE001
        if cached is not None and cached["apps"]:
            return cached["apps"]
        raise RuntimeError(f"Could not list installed apps: {error}")
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(
            json.dumps({"time": time.time(), "apps": apps}, ensure_ascii=False),
            encoding="utf-8",
        )
    except OSError:
        pass
    return apps


def _match_apps(apps, query):
    q = _norm(query)
    if not q:
        return []
    exact = [app for app in apps if _norm(app["name"]) == q]
    if exact:
        return exact
    by_id = [app for app in apps if _norm(app["id"]) == q]
    if by_id:
        return by_id
    return [app for app in apps if q in _norm(app["name"])]


def open_app(app):
    if not isinstance(app, str) or not app.strip():
        return False, "No app specified."
    name = app.strip()[:200]
    if re.search(r'[\\/:*?"<>|;&]', name):
        return False, "Say the name of an installed app, not a path or arguments."
    try:
        apps = start_apps()
    except Exception as error:  # noqa: BLE001
        return False, str(error)
    matches = _match_apps(apps, name)
    if not matches:
        # The cache may predate an app installed or registered since it was
        # written, so check the Start menu again before reporting a miss.
        try:
            apps = start_apps(refresh=True)
        except Exception as error:  # noqa: BLE001
            return False, str(error)
        matches = _match_apps(apps, name)
    if not matches:
        return False, f"I could not find an installed app called {name}."
    if len(matches) > 1:
        names = ", ".join(sorted({item["name"] for item in matches})[:10])
        return False, (
            f"Several installed apps match {name}: {names}. "
            "Nothing was opened; ask the user which one they mean."
        )
    chosen = matches[0]
    try:
        proc = run_cmd(["explorer.exe", f"shell:AppsFolder\\{chosen['id']}"], OPEN_TIMEOUT)
    except Exception as error:  # noqa: BLE001
        return False, str(error)
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if re.search(r"error|cannot|not found|does not exist", output, re.I):
        return False, output[:400]
    # explorer.exe often exits with 1 even when the app opened.
    return True, f"Opened {chosen['name']}."


MEDIA_ACTIONS = ("status", "play", "pause", "toggle", "next", "previous")

# Windows System Media Transport Controls work for any app that publishes a
# media session (Spotify, browsers, system players) without app credentials.
MEDIA_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType=WindowsRuntime] | Out-Null
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($task, $type) {
  $t = $asTaskGeneric.MakeGenericMethod($type).Invoke($null, @($task))
  $t.Wait(-1) | Out-Null
  $t.Result
}
function Normalize([string]$value) {
  return ($value -replace '[^A-Za-z0-9]', '').ToLowerInvariant()
}
function AppLabel([string]$value) {
  $l = $value.ToLowerInvariant()
  if ($l -match 'spotify') { return 'Spotify' }
  if ($l -match 'msedge') { return 'Microsoft Edge' }
  if ($l -match 'chrome') { return 'Google Chrome' }
  if ($l -match 'firefox') { return 'Firefox' }
  if ($l -match 'zunemusic|mediaplayer') { return 'Media Player' }
  if ($l -match 'vlc') { return 'VLC' }
  $parts = $value -split '!'
  if ($parts.Length -gt 1) { return ($parts[-1] -replace 'App$', '') }
  return $value
}
$action = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__ACTION_B64__')).Trim().ToLowerInvariant()
$app = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__APP_B64__')).Trim()
$result = @{ ok = $false; error = 'Media control failed.' }
try {
  $mgr = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
  $sessions = @($mgr.GetSessions())
  if ($sessions.Count -eq 0) { throw 'No active media session found.' }
  $session = $null
  if ($app) {
    $q = Normalize $app
    $aliases = @{
      'edge' = 'msedge'; 'microsoftedge' = 'msedge'; 'googlechrome' = 'chrome';
      'spotifypremium' = 'spotify'; 'windowsmediaplayer' = 'zunemusic';
      'mediaplayer' = 'zunemusic'
    }
    if ($aliases.ContainsKey($q)) { $q = $aliases[$q] }
    $candidates = @($sessions | Where-Object { (Normalize $_.SourceAppUserModelId).Contains($q) })
    if ($candidates.Count -eq 0) { throw "No active media session for $app." }
    foreach ($candidate in $candidates) {
      if ($candidate.GetPlaybackInfo().PlaybackStatus.ToString() -eq 'Playing') { $session = $candidate; break }
    }
    if (-not $session) { $session = $candidates[0] }
  } else {
    foreach ($candidate in $sessions) {
      if ($candidate.GetPlaybackInfo().PlaybackStatus.ToString() -eq 'Playing') { $session = $candidate; break }
    }
    if (-not $session) { $session = $mgr.GetCurrentSession() }
    if (-not $session) { $session = $sessions[0] }
  }
  if (-not $session) { throw 'No active media session found.' }
  $label = AppLabel $session.SourceAppUserModelId
  $props = $null
  try { $props = Await ($session.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]) } catch {}
  $title = if ($props) { [string]$props.Title } else { '' }
  $artist = if ($props) { [string]$props.Artist } else { '' }
  $info = $session.GetPlaybackInfo()
  if ($action -eq 'status') {
    $state = switch ($info.PlaybackStatus.ToString()) {
      'Playing' { 'playing' }
      'Paused' { 'paused' }
      'Stopped' { 'stopped' }
      'Changing' { 'changing' }
      default { $info.PlaybackStatus.ToString().ToLowerInvariant() }
    }
    $what = $title
    if ($title -and $artist) { $what = "$title by $artist" }
    if ($what) { $message = "$label is $state`: $what." }
    else { $message = "$label is $state." }
    $result = @{ ok = $true; message = $message }
  } else {
    $ok = $false
    switch ($action) {
      'play' { $ok = Await ($session.TryPlayAsync()) ([bool]) }
      'pause' { $ok = Await ($session.TryPauseAsync()) ([bool]) }
      'toggle' { $ok = Await ($session.TryTogglePlayPauseAsync()) ([bool]) }
      'next' { $ok = Await ($session.TrySkipNextAsync()) ([bool]) }
      'previous' { $ok = Await ($session.TrySkipPreviousAsync()) ([bool]) }
      default { throw "Unknown media action: $action." }
    }
    if (-not $ok) { throw "The media app did not allow the $action action." }
    $message = switch ($action) {
      'play' { "Playing media in $label." }
      'pause' { "Paused $label." }
      'toggle' { "Toggled playback in $label." }
      'next' { "Skipped to the next track in $label." }
      'previous' { "Went to the previous track in $label." }
    }
    $result = @{ ok = $true; message = $message }
  }
} catch {
  $result = @{ ok = $false; error = $_.Exception.Message }
}
$result | ConvertTo-Json -Compress
"""


def media_control(action, app=None):
    """Control a Windows media session through System Media Transport Controls."""
    if not isinstance(action, str):
        return False, "Invalid media action."
    action = action.strip().lower()
    if action not in MEDIA_ACTIONS:
        return False, f"Unknown media action: {action or '(none)'}."
    if app is not None:
        if not isinstance(app, str) or len(app) > 100 or any(ord(char) < 32 for char in app):
            return False, "Invalid app name."
        app = app.strip()
    else:
        app = ""
    script = MEDIA_SCRIPT.replace(
        "__ACTION_B64__",
        base64.b64encode(action.encode("utf-8")).decode("ascii"),
    ).replace(
        "__APP_B64__",
        base64.b64encode(app.encode("utf-8")).decode("ascii"),
    )
    try:
        proc = run_cmd(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            20,
        )
    except Exception as error:  # noqa: BLE001
        return False, f"Media control failed: {error}"
    out = (proc.stdout or "").strip()
    try:
        data = json.loads(out) if out else {}
    except Exception:
        data = {}
    if isinstance(data, dict) and data.get("ok") is True:
        return True, str(data.get("message") or "Media control succeeded.")
    detail = data.get("error") if isinstance(data, dict) else None
    if not detail:
        detail = (proc.stderr or out or "Media control failed.").strip()[-300:]
    return False, str(detail)


DRIVE_RE = re.compile(r"^([A-Za-z]):(.*)$", re.S)


def _raw_path_error(raw):
    if not raw or "\x00" in raw or len(raw) > 4096:
        return "Invalid path."
    # Refuse network and device paths before anything touches the disk: resolving
    # \\server\share can make Windows contact (and sign in to) another computer.
    if raw.startswith("\\\\") or raw.startswith("//"):
        return "Invalid path: network and device paths are not allowed."
    match = DRIVE_RE.match(raw)
    if match:
        rest = match.group(2)
        if ":" in rest:
            return "Invalid path: file names cannot contain ':'."
        if not rest.startswith(("\\", "/")):
            return "Invalid path."
    elif ":" in raw:
        return "Invalid path: file names cannot contain ':'."
    return None


def _allowed_roots(base_dir=None):
    roots = []
    for candidate in (Path.home(), Path(base_dir) if base_dir else None):
        if candidate is None:
            continue
        try:
            root = candidate.resolve(strict=False)
        except (OSError, RuntimeError):
            continue
        # Never treat a whole drive as an allowed root.
        if root.parent == root:
            continue
        if all(os.path.normcase(str(root)) != os.path.normcase(str(item)) for item in roots):
            roots.append(root)
    return roots


def resolve_path(raw_path, base_dir=None, shared_folders=False):
    raw = (raw_path or "").strip()
    error = _raw_path_error(raw)
    if error:
        return None, error
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = (Path(base_dir) if base_dir else Path.home()) / candidate
    try:
        resolved = candidate.resolve(strict=False)
    except (OSError, RuntimeError):
        return None, "Invalid path."
    roots = _allowed_roots(base_dir)
    for root in roots:
        try:
            resolved.relative_to(root)
            return resolved, None
        except ValueError:
            continue
    return None, "Only files inside your home folder or the current project folder can be viewed."


def file_kind(path):
    suffix = Path(path).suffix.lower()
    if suffix in TEXT_EXTENSIONS:
        return "text"
    if suffix in DEFAULT_APP_EXTENSIONS:
        return "document"
    return "other"


def editor_command():
    return os.environ.get("VOICE_EDITOR", "").strip() or "notepad.exe"


def _launch_editor(path):
    subprocess.Popen(
        [editor_command(), str(path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def _launch_default_app(path):
    os.startfile(str(path))


def _launch_explorer(arguments):
    return run_cmd(["explorer.exe", *arguments], OPEN_TIMEOUT)


def _show_in_explorer(path):
    try:
        _launch_explorer(["/select,", str(path)])
    except Exception as error:  # noqa: BLE001
        return False, str(error)
    return True, f"Only showed {path.name} in Explorer; it was not run."


def open_folder(path):
    path = Path(path)
    try:
        _launch_explorer([str(path)])
    except Exception as error:  # noqa: BLE001
        return False, str(error), None
    # explorer.exe exit codes are not reliable; a successful call is enough.
    return True, f"Opened {path.name or str(path)} in Explorer.", path


def open_file(raw_path, base_dir=None):
    resolved, error = resolve_path(raw_path, base_dir, shared_folders=True)
    if error:
        return False, error, None
    if not resolved.exists():
        return False, "File not found.", None
    if resolved.is_dir():
        return open_folder(resolved)
    if not resolved.is_file():
        return False, "Only files and folders can be opened in another app.", None
    kind = file_kind(resolved)
    if kind == "text":
        editor = editor_command()
        try:
            _launch_editor(resolved)
        except OSError as error:
            return False, f"Could not start the editor ({editor}): {error}", None
        return True, f"Opened {resolved.name} in {Path(editor).name}.", resolved
    if kind == "document":
        try:
            _launch_default_app(resolved)
        except OSError as error:
            return False, f"Could not open {resolved.name} in the default app: {error}", None
        return True, f"Opened {resolved.name} in the default app.", resolved
    ok, message = _show_in_explorer(resolved)
    return ok, message, resolved if ok else None

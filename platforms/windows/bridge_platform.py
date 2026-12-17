"""Windows platform layer for the shared bridge.

The shared bridge in shared/bridge/server.py calls these functions. The
Android version is platforms/android/bridge_platform.py and offers the same
names.
"""

import base64
import ctypes
import json
import math
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import unicodedata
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
DESKTOP_TOOL_DESCRIPTION = (
    "Inspect and control the active Windows desktop window. Actions: active_window "
    "reports the app and title in front; list_windows lists open windows; snapshot "
    "lists clickable controls in the foreground window; open_folder opens Desktop, "
    "Downloads, Documents, Pictures or Videos; click activates a named control in the "
    "foreground window after the user approves it with a click."
)
DESKTOP_ROLES = ("button", "link", "tab", "checkbox", "radio", "menuitem", "switch")
DESKTOP_ACTIONS = (
    "active_window", "list_windows", "snapshot", "open_folder", "prepare_click", "execute_click",
)
DESKTOP_PENDING_TTL = 90
DESKTOP_FOLDERS = {
    "desktop": {
        "label": "Desktop",
        "guid": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
        "fallback": "Desktop",
    },
    "downloads": {
        "label": "Downloads",
        "guid": "{374DE290-123F-4565-9164-39C4925E467B}",
        "fallback": "Downloads",
    },
    "documents": {
        "label": "Documents",
        "guid": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
        "fallback": "Documents",
    },
    "pictures": {
        "label": "Pictures",
        "guid": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
        "fallback": "Pictures",
    },
    "videos": {
        "label": "Videos",
        "guid": "{18989B1D-99B5-455B-841C-AB7C74E4DDFC}",
        "fallback": "Videos",
    },
}
DESKTOP_FOLDER_ALIASES = {
    "desktop": "desktop", "the desktop": "desktop", "my desktop": "desktop",
    "desktop folder": "desktop", "my desktop folder": "desktop", "the desktop folder": "desktop",
    "download": "downloads", "downloads": "downloads", "my downloads": "downloads",
    "download folder": "downloads", "downloads folder": "downloads",
    "my downloads folder": "downloads", "the downloads folder": "downloads",
    "document": "documents", "documents": "documents", "my documents": "documents",
    "documents folder": "documents", "my documents folder": "documents", "the documents folder": "documents",
    "picture": "pictures", "pictures": "pictures", "my pictures": "pictures",
    "pictures folder": "pictures", "my pictures folder": "pictures", "the pictures folder": "pictures",
    "video": "videos", "videos": "videos", "my videos": "videos",
    "videos folder": "videos", "my videos folder": "videos", "the videos folder": "videos",
}
SETTINGS_ALIASES = {
    "settings", "windows settings", "system settings", "settings app",
}
DESKTOP_PENDING = {}
DESKTOP_PENDING_LOCK = threading.Lock()
_WIN_API = None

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


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid_from_string(value):
    parts = value.strip("{}").split("-")
    tail = bytes.fromhex(parts[2] + parts[3] + parts[4])
    return _GUID(
        int(parts[0], 16),
        int(parts[1], 16),
        int(tail[0]) << 8 | int(tail[1]),
        (ctypes.c_ubyte * 8)(*tail[2:]),
    )


def _known_folder_path(key):
    info = DESKTOP_FOLDERS[key]
    if os.name == "nt":
        try:
            shell32 = ctypes.windll.shell32
            ole32 = ctypes.windll.ole32
            shell32.SHGetKnownFolderPath.argtypes = [
                ctypes.POINTER(_GUID),
                ctypes.c_uint,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_wchar_p),
            ]
            shell32.SHGetKnownFolderPath.restype = ctypes.c_long
            ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
            ole32.CoTaskMemFree.restype = None
            guid = _guid_from_string(info["guid"])
            path_ptr = ctypes.c_wchar_p()
            result = shell32.SHGetKnownFolderPath(
                ctypes.byref(guid), 0, None, ctypes.byref(path_ptr)
            )
            if result == 0 and path_ptr.value:
                path = Path(path_ptr.value)
                ole32.CoTaskMemFree(ctypes.cast(path_ptr, ctypes.c_void_p))
                return path
        except Exception:  # noqa: BLE001
            pass
    return Path.home() / info["fallback"]


def _folder_alias(text):
    return DESKTOP_FOLDER_ALIASES.get(_norm(text))


def _launch_explorer_path(path):
    subprocess.Popen(
        ["explorer.exe", str(path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def _open_known_folder(folder):
    key = _folder_alias(folder)
    if not key:
        return False, "Unknown folder. Use Desktop, Downloads, Documents, Pictures or Videos."
    label = DESKTOP_FOLDERS[key]["label"]
    path = _known_folder_path(key)
    try:
        if not path.is_dir():
            return False, f"The {label} folder was not found."
    except OSError as error:
        return False, f"Could not find the {label} folder: {error}"
    try:
        _launch_explorer_path(path)
    except Exception as error:  # noqa: BLE001
        return False, f"Could not open the {label} folder: {error}"
    return True, f"Opened {label} folder."


def _open_settings():
    startfile = getattr(os, "startfile", None)
    if startfile is None:
        return False, "Windows Settings can only be opened on Windows."
    try:
        startfile("ms-settings:")
    except OSError as error:
        return False, f"Could not open Windows Settings: {error}"
    return True, "Opened Windows Settings."


def open_app(app):
    if not isinstance(app, str) or not app.strip():
        return False, "No app specified."
    name = app.strip()[:200]
    if re.search(r'[\\/:*?"<>|;&]', name):
        return False, "Say the name of an installed app, not a path or arguments."
    normalized = _norm(name)
    if normalized in SETTINGS_ALIASES:
        return _open_settings()
    if _folder_alias(name):
        return _open_known_folder(name)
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


# Windows UI Automation helper adapted from OpenSky's approach (MIT License,
# Copyright 2026 Saad Kamal and Opensky contributors; see THIRD_PARTY_NOTICES.md).
# The command is constant; only JSON data travels over stdin.
DESKTOP_UIA_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$writer = [IO.StreamWriter]::new([Console]::OpenStandardOutput(), [Text.UTF8Encoding]::new($false))
$writer.AutoFlush = $true
$wpf = [IO.Path]::Combine([Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory(), 'WPF')
$references = foreach ($lib in 'WindowsBase', 'UIAutomationTypes', 'UIAutomationClient') {
  $file = [IO.Path]::Combine($wpf, $lib + '.dll')
  [void][Reflection.Assembly]::LoadFrom($file)
  $file
}
Import-Module -Name ([IO.Path]::Combine($PSHOME, 'Modules', 'Microsoft.PowerShell.Utility', 'Microsoft.PowerShell.Utility.psd1'))
Add-Type -ReferencedAssemblies $references -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Windows;
using System.Windows.Automation;

public sealed class ControlInfo {
  public string id { get; set; }
  public string role { get; set; }
  public string name { get; set; }
  public double x { get; set; }
  public double y { get; set; }
  public double width { get; set; }
  public double height { get; set; }
  public bool Same(ControlInfo other) {
    return other != null && id == other.id && role == other.role && name == other.name &&
      x == other.x && y == other.y && width == other.width && height == other.height;
  }
}

public sealed class DesktopView {
  [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] static extern int GetWindowThreadProcessId(IntPtr window, out int pid);
  [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
  [DllImport("user32.dll")] static extern bool IsWindowEnabled(IntPtr window);
  [DllImport("user32.dll")] static extern bool IsIconic(IntPtr window);
  [DllImport("user32.dll")] static extern IntPtr SetThreadDpiAwarenessContext(IntPtr context);
  [DllImport("user32.dll")] static extern IntPtr GetAncestor(IntPtr window, int flags);
  [DllImport("user32.dll")] static extern IntPtr WindowFromPoint(Pixel point);
  [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern int GetWindowText(IntPtr window, StringBuilder text, int count);
  struct Pixel { public int x, y; }

  public string window { get; set; }
  public long handle { get; set; }
  public string app { get; set; }
  public string title { get; set; }
  public List<ControlInfo> controls { get; set; }

  readonly IntPtr hwnd;
  readonly int owner, self;
  readonly AutomationElement root;
  readonly CacheRequest cache = new CacheRequest();
  readonly TreeWalker walker = TreeWalker.ControlViewWalker;
  readonly Stopwatch timer = Stopwatch.StartNew();
  int remaining = 512;

  static string Hash(string value) {
    using (var sha = SHA256.Create()) {
      return BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes(value))).Replace("-", "").ToLowerInvariant();
    }
  }
  static string Identity(AutomationElement element, string prefix) {
    int[] id = element.GetRuntimeId();
    if (id == null || id.Length == 0) throw new InvalidOperationException();
    return Hash(prefix + ":" + String.Join(".", id));
  }
  public DesktopView(int self) {
    this.self = self;
    controls = new List<ControlInfo>();
    try { SetThreadDpiAwarenessContext(new IntPtr(-4)); } catch {}
    hwnd = GetForegroundWindow();
    if (hwnd == IntPtr.Zero) throw new InvalidOperationException("No foreground window is available.");
    GetWindowThreadProcessId(hwnd, out owner);
    if (self <= 0 || owner == self || owner <= 0 || !Active())
      throw new InvalidOperationException("The active window cannot be controlled.");
    root = AutomationElement.FromHandle(hwnd);
    if (root == null || root.Current.ProcessId == self || root.Current.IsPassword || root.Current.IsOffscreen)
      throw new InvalidOperationException("The active window cannot be read.");
    long ticks = 0;
    string procName = "";
    try {
      using (var p = Process.GetProcessById(owner)) { ticks = p.StartTime.Ticks; procName = p.ProcessName; }
    } catch {}
    app = procName;
    var sb = new StringBuilder(512);
    GetWindowText(hwnd, sb, sb.Capacity);
    title = sb.ToString();
    window = Hash(owner + ":" + ticks + ":" + hwnd.ToInt64());
    handle = hwnd.ToInt64();
    cache.Add(AutomationElement.ControlTypeProperty);
    cache.Add(AutomationElement.ProcessIdProperty);
    cache.Add(AutomationElement.IsPasswordProperty);
    cache.Add(AutomationElement.IsOffscreenProperty);
    cache.Add(AutomationElement.IsEnabledProperty);
    cache.Add(AutomationElement.BoundingRectangleProperty);
  }
  public bool Active() {
    int pid;
    return hwnd != IntPtr.Zero && GetForegroundWindow() == hwnd &&
      GetWindowThreadProcessId(hwnd, out pid) != 0 && pid == owner &&
      IsWindowVisible(hwnd) && IsWindowEnabled(hwnd) && !IsIconic(hwnd);
  }
  bool Allowed(AutomationElement element) {
    var info = element.Cached;
    var type = info.ControlType;
    return info.ProcessId > 0 && info.ProcessId != self && info.IsEnabled && !info.IsPassword && !info.IsOffscreen &&
      type != ControlType.Edit && type != ControlType.ComboBox && type != ControlType.Spinner && type != ControlType.Window;
  }
  static string Role(ControlType type) {
    if (type == ControlType.Button) return "button";
    if (type == ControlType.Hyperlink) return "link";
    if (type == ControlType.CheckBox) return "checkbox";
    if (type == ControlType.TabItem) return "tab";
    if (type == ControlType.RadioButton) return "radio";
    if (type == ControlType.MenuItem) return "menuitem";
    return null;
  }
  AutomationElement Hit(int x, int y) {
    var h = WindowFromPoint(new Pixel { x = x, y = y });
    if (h == IntPtr.Zero || GetAncestor(h, 2) != hwnd) return null;
    var element = AutomationElement.FromPoint(new Point(x, y));
    for (int i = 0; i < 4 && element != null; i++) {
      var type = element.Current.ControlType;
      if (type != ControlType.Text && type != ControlType.Image) return element;
      element = walker.GetParent(element);
    }
    return null;
  }
  ControlInfo Read(AutomationElement element) {
    var info = element.Cached;
    string role = Role(info.ControlType);
    var box = info.BoundingRectangle;
    if (role == null || box.IsEmpty || box.Width < 1 || box.Height < 1) return null;
    int x = checked((int)Math.Floor(box.X + box.Width / 2));
    int y = checked((int)Math.Floor(box.Y + box.Height / 2));
    var hit = Hit(x, y);
    if (hit == null || !Automation.Compare(element, hit)) return null;
    if (role == "button" && (bool)element.GetCurrentPropertyValue(AutomationElement.IsTogglePatternAvailableProperty))
      role = "switch";
    string name = element.Current.Name;
    if (String.IsNullOrWhiteSpace(name) || name.Length > 200) return null;
    return new ControlInfo { id = Identity(element, info.ProcessId.ToString()), role = role, name = name, x = box.X, y = box.Y, width = box.Width, height = box.Height };
  }
  bool Done() {
    return remaining <= 0 || timer.ElapsedMilliseconds >= 800 || controls.Count >= 96;
  }
  public void Walk() { Visit(root, 0); }
  void Visit(AutomationElement parent, int depth) {
    if (depth >= 32 || Done()) return;
    var node = walker.GetFirstChild(parent, cache);
    while (node != null && !Done()) {
      remaining--;
      if (Allowed(node)) {
        var row = Read(node);
        if (row != null) controls.Add(row);
        Visit(node, depth + 1);
      }
      if (Done()) return;
      node = walker.GetNextSibling(node, cache);
    }
  }
  public bool Activate(int x, int y, ControlInfo expected) {
    if (!Active()) return false;
    var hit = Hit(x, y);
    if (hit == null) return false;
    var node = hit.GetUpdatedCache(cache);
    var ancestor = node;
    for (int depth = 0; depth < 32 && ancestor != null; depth++) {
      if (!Allowed(ancestor)) return false;
      ancestor = walker.GetParent(ancestor, cache);
      if (ancestor != null && Automation.Compare(ancestor, root)) {
        var row = Read(node);
        if (row == null || !row.Same(expected)) return false;
        if (!Active()) return false;
        var current = node.GetUpdatedCache(cache);
        if (!Allowed(current)) return false;
        var now = Read(current);
        if (now == null || !now.Same(expected) || !current.Current.IsEnabled) return false;
        object pattern;
        if (expected.role == "button" || expected.role == "link" || expected.role == "menuitem") {
          if (!current.TryGetCurrentPattern(InvokePattern.Pattern, out pattern)) return false;
          ((InvokePattern)pattern).Invoke();
          return true;
        }
        if (expected.role == "checkbox" || expected.role == "switch") {
          if (!current.TryGetCurrentPattern(TogglePattern.Pattern, out pattern)) return false;
          ((TogglePattern)pattern).Toggle();
          return true;
        }
        if (expected.role == "radio" || expected.role == "tab") {
          if (!current.TryGetCurrentPattern(SelectionItemPattern.Pattern, out pattern)) return false;
          ((SelectionItemPattern)pattern).Select();
          return true;
        }
        return false;
      }
    }
    return false;
  }
}
'@
$line = [Console]::ReadLine()
if ($null -eq $line) { exit 0 }
$request = ConvertFrom-Json -InputObject $line
$result = @{ ok = $false }
try {
  $view = [DesktopView]::new([int]$request.self)
  if ($request.mode -eq 'snapshot') {
    $view.Walk()
    if (-not $view.Active()) { throw 'The active window changed while it was being read.' }
    $result = @{ ok = $true; window = $view.window; hwnd = $view.handle; app = $view.app; title = $view.title; controls = $view.controls }
  } elseif ($request.mode -eq 'activate') {
    if (-not $view.Active()) { throw 'No active window.' }
    if ($request.window -cne $view.window) { throw 'The active window changed. Nothing was clicked.' }
    $c = $request.control
    $expected = [ControlInfo]::new()
    $expected.id = [string]$c.id
    $expected.role = [string]$c.role
    $expected.name = [string]$c.name
    $expected.x = [double]$c.x
    $expected.y = [double]$c.y
    $expected.width = [double]$c.width
    $expected.height = [double]$c.height
    if (-not $view.Activate([int]$request.x, [int]$request.y, $expected)) {
      throw 'The control changed or cannot be activated safely. Nothing was clicked.'
    }
    $result = @{ ok = $true; message = 'activated' }
  } else { throw 'Unknown desktop mode.' }
} catch {
  $result = @{ ok = $false; error = $_.Exception.Message }
}
$writer.WriteLine((ConvertTo-Json -InputObject $result -Depth 5 -Compress))
"""

DESKTOP_ROLE_ALIASES = {
    "button": "button",
    "link": "link",
    "hyperlink": "link",
    "menu item": "menuitem",
    "menu-item": "menuitem",
    "menuitem": "menuitem",
    "tab": "tab",
    "tab item": "tab",
    "checkbox": "checkbox",
    "check box": "checkbox",
    "radio": "radio",
    "radio button": "radio",
    "switch": "switch",
    "toggle": "switch",
}
SENSITIVE_CONTROL_RE = re.compile(
    r"\b(?:pay|payment|buy|purchase|order|checkout|delete|remove|erase|uninstall|wipe|format|"
    r"send|post|publish|share|submit|install|allow|authorize|approve|grant|sign|merge|deploy|"
    r"reset|close account|place order|complete)\b",
    re.I,
)


def _windows_api():
    global _WIN_API
    if _WIN_API is not None:
        return _WIN_API
    if os.name != "nt":
        raise RuntimeError("Windows desktop APIs are only available on Windows.")
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    hwnd = wintypes.HWND
    dword = wintypes.DWORD
    bool_ = wintypes.BOOL
    lparam = wintypes.LPARAM

    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = hwnd
    user32.GetWindowThreadProcessId.argtypes = [hwnd, ctypes.c_void_p]
    user32.GetWindowThreadProcessId.restype = dword
    user32.IsWindow.argtypes = [hwnd]
    user32.IsWindow.restype = bool_
    user32.IsWindowVisible.argtypes = [hwnd]
    user32.IsWindowVisible.restype = bool_
    user32.IsWindowEnabled.argtypes = [hwnd]
    user32.IsWindowEnabled.restype = bool_
    user32.IsIconic.argtypes = [hwnd]
    user32.IsIconic.restype = bool_
    user32.GetWindowTextLengthW.argtypes = [hwnd]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [hwnd, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [hwnd, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowLongW.argtypes = [hwnd, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(bool_, hwnd, lparam), lparam]
    user32.EnumWindows.restype = bool_
    user32.SetForegroundWindow.argtypes = [hwnd]
    user32.SetForegroundWindow.restype = bool_
    user32.BringWindowToTop.argtypes = [hwnd]
    user32.BringWindowToTop.restype = bool_
    user32.ShowWindow.argtypes = [hwnd, ctypes.c_int]
    user32.ShowWindow.restype = bool_
    user32.AttachThreadInput.argtypes = [dword, dword, bool_]
    user32.AttachThreadInput.restype = bool_
    user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, dword, ctypes.c_void_p]
    user32.keybd_event.restype = None
    try:
        user32.SwitchToThisWindow.argtypes = [hwnd, bool_]
        user32.SwitchToThisWindow.restype = None
    except AttributeError:
        pass
    kernel32.OpenProcess.argtypes = [dword, bool_, dword]
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    kernel32.CloseHandle.restype = bool_
    kernel32.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p, dword, wintypes.LPWSTR, ctypes.POINTER(dword),
    ]
    kernel32.QueryFullProcessImageNameW.restype = bool_
    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = dword
    _WIN_API = {"user32": user32, "kernel32": kernel32, "wintypes": wintypes}
    return _WIN_API


def _clean_text(value, limit):
    if not isinstance(value, str):
        return ""
    cleaned = "".join(
        " " if unicodedata.category(ch) in ("Cc", "Cf") else ch for ch in value
    )
    return re.sub(r"\s+", " ", cleaned).strip()[:limit]


def _clean_control_name(name):
    if not isinstance(name, str):
        return ""
    name = name.strip()
    if not name or len(name) > 96:
        return ""
    if any(unicodedata.category(ch) in ("Cc", "Cf") for ch in name):
        return ""
    if re.search(r"(?:sk-|gh[pousr]_|xox[baprs]-|bearer\b|otp\b)", name, re.I):
        return ""
    if re.search(
        r"(?:@|://|www\.|\b(?:password|passcode|secret|token|api[ _-]?key|verification code)\b|"
        r"[\w-]{26}|(?:\d[ -]?){6})",
        name,
        re.I,
    ):
        return ""
    return re.sub(r"\s+", " ", name)


def _valid_hash(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-f0-9]{64}", value))


def _window_title(hwnd, api):
    user32 = api["user32"]
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def _window_class(hwnd, api):
    buffer = ctypes.create_unicode_buffer(256)
    api["user32"].GetClassNameW(hwnd, buffer, 256)
    return buffer.value


def _process_name(pid, api):
    kernel32 = api["kernel32"]
    handle = kernel32.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        size = api["wintypes"].DWORD(1024)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return ""
        return Path(buffer.value).stem or ""
    finally:
        kernel32.CloseHandle(handle)


def _foreground_info():
    api = _windows_api()
    user32 = api["user32"]
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = api["wintypes"].DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return {
        "hwnd": int(hwnd),
        "app": _clean_text(_process_name(pid.value, api), 60) or "unknown",
        "title": _clean_text(_window_title(hwnd, api), 160),
    }


SKIP_WINDOW_CLASSES = {
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
}


def _collect_windows(limit=30):
    api = _windows_api()
    user32 = api["user32"]
    wintypes = api["wintypes"]
    foreground = user32.GetForegroundWindow()
    windows = []
    seen = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _lparam):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            if user32.GetWindowLongW(hwnd, -20) & 0x80:  # WS_EX_TOOLWINDOW
                return True
            if _window_class(hwnd, api) in SKIP_WINDOW_CLASSES:
                return True
            title = _clean_text(_window_title(hwnd, api), 160)
            if not title:
                return True
            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            app = _clean_text(_process_name(pid.value, api), 60) or "unknown"
            key = (app.casefold(), title.casefold())
            if key in seen:
                return True
            seen.add(key)
            windows.append({"app": app, "title": title, "active": hwnd == foreground})
        except Exception:  # noqa: BLE001
            pass
        return len(windows) < limit

    user32.EnumWindows(visit, 0)
    windows.sort(key=lambda item: 0 if item["active"] else 1)
    return windows[:limit]


def _focus_target_window(hwnd):
    try:
        api = _windows_api()
        user32 = api["user32"]
        kernel32 = api["kernel32"]
        if not hwnd or not user32.IsWindow(hwnd):
            return False
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return False
        if int(user32.GetForegroundWindow() or 0) == int(hwnd):
            return True

        def foreground_matches():
            for _ in range(10):
                if int(user32.GetForegroundWindow() or 0) == int(hwnd):
                    return True
                time.sleep(0.03)
            return False

        user32.SetForegroundWindow(hwnd)
        if foreground_matches():
            return True
        current = kernel32.GetCurrentThreadId()
        foreground = user32.GetForegroundWindow()
        foreground_tid = user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
        target_tid = user32.GetWindowThreadProcessId(hwnd, None)
        attached = []
        try:
            for tid in (foreground_tid, target_tid):
                if tid and tid != current:
                    ok = bool(user32.AttachThreadInput(current, tid, True))
                    attached.append((tid, ok))
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            for tid, ok in reversed(attached):
                if ok:
                    user32.AttachThreadInput(current, tid, False)
        if foreground_matches():
            return True
        try:
            user32.keybd_event(0x12, 0, 0, 0)
            user32.keybd_event(0x12, 0, 2, 0)
            user32.SetForegroundWindow(hwnd)
        except Exception:  # noqa: BLE001
            pass
        if foreground_matches():
            return True
        try:
            user32.SwitchToThisWindow(hwnd, True)
        except Exception:  # noqa: BLE001
            pass
        return foreground_matches()
    except Exception:  # noqa: BLE001
        return False


def _powershell_exe():
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    candidate = Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    if candidate.is_file():
        return str(candidate)
    return "powershell.exe"


def _desktop_env():
    keys = (
        "SystemRoot", "WINDIR", "TEMP", "TMP", "USERPROFILE", "APPDATA",
        "LOCALAPPDATA", "ProgramData", "ProgramFiles", "ProgramFiles(x86)",
        "ComSpec",
    )
    env = {key: os.environ[key] for key in keys if key in os.environ}
    system_root = env.get("SystemRoot", r"C:\Windows")
    powershell_dir = os.path.join(
        system_root, "System32", "WindowsPowerShell", "v1.0"
    )
    env["PATH"] = ";".join(
        [os.path.join(system_root, "System32"), system_root, powershell_dir]
    )
    env["PSModulePath"] = os.path.join(powershell_dir, "Modules")
    return env


def _friendly_uia_error(message):
    if re.search(r"access is denied|0x80070005|E_ACCESSDENIED|UnauthorizedAccess", message, re.I):
        return "Windows did not allow access to this window (it may be running as administrator)."
    if "No foreground window" in message:
        return "No active window is available."
    return message


def _run_desktop_uia(mode, timeout=8, **fields):
    request = {"self": os.getpid(), "mode": mode}
    request.update(fields)
    command = [
        _powershell_exe(), "-NoLogo", "-NoProfile", "-NonInteractive", "-Mta",
        "-Command", DESKTOP_UIA_SCRIPT,
    ]
    try:
        proc = run_cmd(
            command,
            timeout,
            input_text=json.dumps(request, ensure_ascii=False) + "\n",
            env=_desktop_env(),
        )
    except subprocess.TimeoutExpired:
        return None, "The desktop action timed out; check the screen. Nothing was retried."
    except Exception as error:  # noqa: BLE001
        return None, f"Desktop automation failed: {error}"
    out = (proc.stdout or "").strip()
    lines = [line for line in out.splitlines() if line.strip()]
    data = None
    if lines:
        try:
            data = json.loads(lines[-1])
        except Exception:  # noqa: BLE001
            data = None
    if not isinstance(data, dict):
        detail = (proc.stderr or out or "Desktop automation failed.").strip()[-400:]
        return None, _friendly_uia_error(detail)
    if data.get("ok") is not True:
        return None, _friendly_uia_error(str(data.get("error") or "Desktop automation failed."))
    return data, None


def _desktop_snapshot_data():
    data, error = _run_desktop_uia("snapshot")
    if error:
        return None, error
    window = data.get("window")
    if not _valid_hash(window):
        return None, "Desktop automation returned an invalid window."
    hwnd = data.get("hwnd")
    if not isinstance(hwnd, int) or isinstance(hwnd, bool) or hwnd <= 0:
        hwnd = 0
    app = _clean_text(data.get("app") or "", 60) or "Unknown app"
    title = _clean_text(data.get("title") or "", 160)
    raw_controls = data.get("controls")
    if not isinstance(raw_controls, list):
        raw_controls = []
    controls = []
    seen = set()
    for item in raw_controls:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        cid = item.get("id")
        if role not in DESKTOP_ROLES or not _valid_hash(cid) or cid in seen:
            continue
        raw_name = item.get("name")
        display = _clean_control_name(raw_name)
        if not display:
            continue
        values = [item.get(key) for key in ("x", "y", "width", "height")]
        if not all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            for value in values
        ):
            continue
        x, y, width, height = (float(value) for value in values)
        if width < 1 or height < 1 or abs(x) > 1_000_000 or abs(y) > 1_000_000:
            continue
        seen.add(cid)
        controls.append({
            "id": cid, "role": role, "name": raw_name, "display": display,
            "x": x, "y": y, "width": width, "height": height,
        })
        if len(controls) >= 96:
            break
    return {"window": window, "hwnd": hwnd, "app": app, "title": title, "controls": controls}, None


def _is_own_window(title, app):
    return "my voicecode" in (title or "").casefold() or "my voicecode" in (app or "").casefold()


def _normalize_role(value):
    if value is None:
        return ""
    if not isinstance(value, str):
        return None
    normalized = _norm(value)
    if not normalized:
        return ""
    return DESKTOP_ROLE_ALIASES.get(normalized)


def _match_control(controls, name, role):
    query = _norm(name)
    if not query:
        return None, "No control name specified."
    candidates = [item for item in controls if not role or item["role"] == role]
    exact = [item for item in candidates if _norm(item["display"]) == query]
    matches = exact or [item for item in candidates if query in _norm(item["display"])]
    if len(matches) == 1:
        return matches[0], None
    if not matches:
        return None, f"I could not find a control named {name} in this window."
    names = sorted({f'{item["role"]} "{item["display"]}"' for item in matches})[:5]
    return None, (
        f"Several controls match {name}: {', '.join(names)}. "
        "Nothing was clicked; ask the user which one they mean."
    )


def _purge_desktop_pending():
    now = time.time()
    for key in [key for key, value in DESKTOP_PENDING.items() if value["expires"] <= now]:
        DESKTOP_PENDING.pop(key, None)


def _desktop_prepare_click(params):
    name = params.get("name")
    if not isinstance(name, str) or not name.strip():
        return False, "No control name specified."
    name = name.strip()
    if len(name) > 150 or any(unicodedata.category(ch) == "Cc" for ch in name):
        return False, "Invalid control name."
    raw_role = params.get("role")
    role = _normalize_role(raw_role)
    if role is None:
        return False, f"Unsupported control role: {raw_role}."
    data, error = _desktop_snapshot_data()
    if error:
        return False, error
    if _is_own_window(data["title"], data["app"]):
        return False, "The active window is my voiceCode itself. Switch to the app you want to control and try again."
    controls = data["controls"]
    if not controls:
        return False, "The active window has no clickable controls I can use."
    chosen, error = _match_control(controls, name, role)
    if error:
        return False, error
    center_x = int(math.floor(chosen["x"] + chosen["width"] / 2))
    center_y = int(math.floor(chosen["y"] + chosen["height"] / 2))
    target = {
        "window": data["window"],
        "hwnd": data["hwnd"],
        "control": {
            "id": chosen["id"], "role": chosen["role"], "name": chosen["name"],
            "x": chosen["x"], "y": chosen["y"],
            "width": chosen["width"], "height": chosen["height"],
        },
        "x": center_x,
        "y": center_y,
        "app": data["app"],
        "title": data["title"],
        "display": chosen["display"],
    }
    preview = {
        "action": "click",
        "app": data["app"],
        "title": data["title"],
        "role": chosen["role"],
        "name": chosen["display"],
        "sensitive": bool(SENSITIVE_CONTROL_RE.search(chosen["display"])),
    }
    token = secrets.token_urlsafe(24)
    with DESKTOP_PENDING_LOCK:
        _purge_desktop_pending()
        DESKTOP_PENDING[token] = {
            "expires": time.time() + DESKTOP_PENDING_TTL,
            "target": target,
        }
    return True, {"token": token, "preview": preview}


def _click_success_message(role, name, app):
    if role == "link":
        phrase = "Opened the link"
    elif role == "menuitem":
        phrase = "Chose the menu item"
    elif role == "tab":
        phrase = "Selected the tab"
    elif role in ("checkbox", "switch"):
        phrase = f"Toggled the {role}"
    elif role == "radio":
        phrase = "Selected the radio button"
    else:
        phrase = "Clicked the button"
    return f'{phrase} "{name}" in {app}.'


def _desktop_execute_click(params):
    token = params.get("token")
    if not isinstance(token, str) or not token.strip() or len(token) > 200:
        return False, "Invalid desktop approval token."
    token = token.strip()
    with DESKTOP_PENDING_LOCK:
        _purge_desktop_pending()
        pending = DESKTOP_PENDING.pop(token, None)
    if pending is None:
        return False, "That desktop action expired or was already handled. Ask again."
    target = pending["target"]
    if not _focus_target_window(target["hwnd"]):
        return False, "Could not return focus to the target window, so nothing was clicked. Ask again."
    time.sleep(0.04)
    data, error = _run_desktop_uia(
        "activate",
        timeout=6,
        window=target["window"],
        x=target["x"],
        y=target["y"],
        control=target["control"],
    )
    if error:
        return False, error
    return True, {
        "message": _click_success_message(target["control"]["role"], target["display"], target["app"])
    }


def desktop_control(action, params=None):
    """Windows desktop actions: window awareness, UIA controls and safe clicks."""
    if not isinstance(action, str) or not action.strip():
        return False, "Invalid desktop action."
    action = action.strip().lower()
    if action not in DESKTOP_ACTIONS:
        return False, f"Unknown desktop action: {action}."
    if params is None:
        params = {}
    if not isinstance(params, dict):
        return False, "Invalid desktop parameters."
    if action == "active_window":
        try:
            info = _foreground_info()
        except Exception as error:  # noqa: BLE001
            return False, str(error)
        if not info:
            return False, "No active window is available."
        return True, {"app": info["app"], "title": info["title"]}
    if action == "list_windows":
        try:
            windows = _collect_windows()
        except Exception as error:  # noqa: BLE001
            return False, str(error)
        return True, {"windows": windows}
    if action == "snapshot":
        data, error = _desktop_snapshot_data()
        if error:
            return False, error
        if _is_own_window(data["title"], data["app"]):
            return False, "The active window is my voiceCode itself. Switch to the app you want to inspect and try again."
        return True, {
            "app": data["app"],
            "title": data["title"],
            "controls": [
                {"role": item["role"], "name": item["display"]}
                for item in data["controls"]
            ],
        }
    if action == "open_folder":
        folder = params.get("folder", params.get("name"))
        if not isinstance(folder, str) or not folder.strip() or len(folder) > 80:
            return False, "No folder name specified."
        ok, message = _open_known_folder(folder.strip())
        if not ok:
            return False, message
        return True, {"message": message}
    if action == "prepare_click":
        return _desktop_prepare_click(params)
    return _desktop_execute_click(params)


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

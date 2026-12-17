"""macOS platform layer for the shared bridge.

The shared bridge in shared/bridge/server.py calls these functions. The
Windows and Android modules offer the same names.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

from runner import run_cmd

NAME = "macos"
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

DEVICE = "on the user's Mac"
VERB = "click"
OPEN_APP_GUIDANCE = (
    "Use open_app to open an installed Mac app by name (such as Safari, Chrome, "
    "Spotify, Notes or Calculator); if several apps match, ask the user which one."
)
OPEN_MAPS_GUIDANCE = (
    "Use open_maps to open Google Maps directions to a destination in the default browser."
)
OPEN_URL_GUIDANCE = "Use open_url to open an http(s) link in the default browser."
OPEN_FILE_GUIDANCE = (
    "Use open_file to open a local file path: text and code files open in an editor, "
    "and documents, images, audio and video files open in their default app; "
    "other file types are only shown in Finder."
)

TOOL_DESCRIPTIONS = {
    "open_maps": (
        "Open Google Maps directions to a destination in the default browser. Pass "
        "the full address or place name the user gave."
    ),
    "open_url": "Open an http(s) URL in the default browser.",
    "open_file": (
        "Open a local file or folder on the Mac. Text and code files open in an editor, "
        "documents, images, audio and video open in their default app, and other files "
        "are only shown in Finder. Use when the user asks to open or edit a project "
        "file, or to show a folder."
    ),
    "open_app": (
        "Open an installed Mac app by name. Use for Safari, Chrome, Spotify, Notes, "
        "Calculator, and similar apps. If several apps match, ask the user which one "
        "they mean."
    ),
}

OPEN_FILE_PARAM = "Absolute, home-relative (~/...) or session-relative path to the local file or folder."
OPEN_APP_PARAM = "App name such as Safari, Chrome, Spotify, Notes or Calculator."

OPEN_TIMEOUT = 20
APP_CACHE_MAX_AGE = 24 * 60 * 60
OPEN_BIN = "/usr/bin/open"
_STATE_DIR = None

# Text and code files open in an editor, never by executing them.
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
    ".pptx", ".ppt", ".odp", ".epub", ".mobi", ".pages", ".numbers",
    ".keynote", ".webarchive",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff",
    ".ico", ".svg", ".heic", ".avif",
    ".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".oga", ".opus",
    ".wma", ".mid", ".midi",
    ".mp4", ".m4v", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".mpg",
    ".mpeg", ".3gp",
}
# macOS application and automation bundles are directories. Opening one of these
# with `open` would run it, so open_file only reveals them in Finder.
BUNDLE_EXTENSIONS = {
    ".app", ".workflow", ".scptd", ".rtfd", ".bundle", ".xcodeproj",
    ".xcworkspace", ".playground",
}

APP_ALIASES = {
    "vscode": "visual studio code",
    "vs code": "visual studio code",
}


def state_dir(root):
    return Path.home() / "Library" / "Application Support" / "my_voiceCode"


def configure(storage):
    global _STATE_DIR
    _STATE_DIR = Path(storage)


def storage():
    return _STATE_DIR or state_dir(None)


def _is_executable(path):
    try:
        return path.is_file() and os.access(path, os.X_OK)
    except OSError:
        return False


def opencode():
    """Return the full path of an executable OpenCode CLI on macOS."""
    override = os.environ.get("VOICE_OPENCODE", "").strip()
    if override:
        path = Path(override).expanduser()
        if not path.is_file():
            raise RuntimeError(f"VOICE_OPENCODE is set to {override}, but that file does not exist.")
        if not os.access(path, os.X_OK):
            raise RuntimeError(f"VOICE_OPENCODE is set to {override}, but that file is not executable.")
        return str(path)

    found = shutil.which("opencode")
    if found:
        return found
    home = Path.home()
    for candidate in (
        home / ".opencode" / "bin" / "opencode",
        Path("/opt/homebrew/bin/opencode"),
        Path("/usr/local/bin/opencode"),
        home / ".local" / "bin" / "opencode",
        home / ".bun" / "bin" / "opencode",
        home / ".npm-global" / "bin" / "opencode",
        home / "Library" / "pnpm" / "opencode",
    ):
        if _is_executable(candidate):
            return str(candidate)
    raise RuntimeError(
        "OpenCode was not found. Install OpenCode for macOS or set VOICE_OPENCODE "
        "to the full path of the opencode executable."
    )


def notify_call(active, new=False):
    # No native media notification yet; the page has its own Mute and End
    # buttons, and the voice-call marker file still works.
    return None


def _run_open(arguments, timeout=OPEN_TIMEOUT):
    return run_cmd([OPEN_BIN, *arguments], timeout)


def _open_error(proc, fallback):
    detail = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return detail[-400:] if detail else fallback


def open_url(url):
    if not isinstance(url, str) or len(url) > 2000:
        return False, "Invalid URL."
    if not (url.startswith("https://") or url.startswith("http://")):
        return False, "Only http(s) URLs are allowed."
    try:
        proc = _run_open([url], OPEN_TIMEOUT)
    except Exception as error:  # noqa: BLE001
        return False, str(error)
    if proc.returncode != 0:
        return False, _open_error(proc, "Could not open the URL in the default browser.")
    return True, "Opened in the default browser."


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
    try:
        proc = _run_open([url], OPEN_TIMEOUT)
    except Exception as error:  # noqa: BLE001
        return False, str(error)
    if proc.returncode != 0:
        return False, _open_error(proc, "Could not open Maps.")
    return True, f"Sent the route to {destination}."


def _norm(text):
    return re.sub(r"[\W_]+", " ", str(text).casefold()).strip()


def _app_dirs():
    home = Path.home()
    return [
        Path("/Applications"),
        home / "Applications",
        Path("/System/Applications"),
        Path("/System/Library/CoreServices"),
    ]


def _scan_apps(app_dirs):
    """Find .app bundles in the application folders (two levels deep)."""
    apps = []
    seen = set()

    def add(path):
        name = path.name[:-4] if path.name.lower().endswith(".app") else path.name
        name = name.strip()
        key = str(path)
        if not name or key in seen or "uninstall" in _norm(name):
            return
        seen.add(key)
        apps.append({"name": name, "path": key})

    for base in app_dirs:
        base = Path(base)
        try:
            if not base.is_dir():
                continue
            entries = list(base.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if not entry.is_dir():
                    continue
            except OSError:
                continue
            if entry.name.lower().endswith(".app"):
                add(entry)
                continue
            # Utilities and vendor folders hold apps one level deeper.
            try:
                children = list(entry.iterdir())
            except OSError:
                continue
            for child in children:
                try:
                    if child.is_dir() and child.name.lower().endswith(".app"):
                        add(child)
                except OSError:
                    continue
    apps.sort(key=lambda item: (item["name"].casefold(), item["path"]))
    return apps


def _read_app_cache(cache_file):
    try:
        cached = json.loads(cache_file.read_text(encoding="utf-8"))
        apps = [
            {"name": str(item["name"]), "path": str(item["path"])}
            for item in cached["apps"]
            if isinstance(item, dict) and item.get("name") and item.get("path")
        ]
        return {"time": float(cached["time"]), "apps": apps}
    except Exception:  # noqa: BLE001
        return None


def start_apps(refresh=False):
    """Installed Mac apps, cached for a day."""
    cache_file = storage() / "apps-cache.json"
    cached = _read_app_cache(cache_file)
    if not refresh and cached is not None and time.time() - cached["time"] < APP_CACHE_MAX_AGE:
        return cached["apps"]
    try:
        apps = _scan_apps(_app_dirs())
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
    alias = APP_ALIASES.get(q)
    if alias:
        q = _norm(alias)
    exact = [app for app in apps if _norm(app["name"]) == q]
    if exact:
        return exact
    return [app for app in apps if q in _norm(app["name"])]


def open_app(app):
    if not isinstance(app, str) or not app.strip():
        return False, "No app specified."
    name = app.strip()[:200]
    if re.search(r'[\\/:*?"<>|;&\x00-\x1f]', name) or name.startswith("-"):
        return False, "Say the name of an installed app, not a path or arguments."
    try:
        apps = start_apps()
    except Exception as error:  # noqa: BLE001
        return False, str(error)
    matches = _match_apps(apps, name)
    if not matches:
        # The cache may predate a newly installed app, so scan again on a miss.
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
        proc = _run_open([chosen["path"]], OPEN_TIMEOUT)
    except Exception as error:  # noqa: BLE001
        return False, str(error)
    if proc.returncode != 0:
        return False, _open_error(proc, f"Could not open {chosen['name']}.")
    return True, f"Opened {chosen['name']}."


def _raw_path_error(raw):
    if not raw or "\x00" in raw or len(raw) > 4096:
        return "Invalid path."
    if any(ord(char) < 32 for char in raw):
        return "Invalid path."
    if raw.startswith("//"):
        return "Invalid path: network paths are not allowed."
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
        # Never treat the filesystem root as an allowed root.
        if root.parent == root:
            continue
        if all(os.path.normcase(str(root)) != os.path.normcase(str(item)) for item in roots):
            roots.append(root)
    return roots


def _expand_path(raw):
    if raw == "~":
        return Path.home()
    if raw.startswith("~/"):
        return Path.home() / raw[2:]
    return Path(raw)


def resolve_path(raw_path, base_dir=None, shared_folders=False):
    raw = (raw_path or "").strip()
    error = _raw_path_error(raw)
    if error:
        return None, error
    candidate = _expand_path(raw)
    if not candidate.is_absolute():
        candidate = (Path(base_dir) if base_dir else Path.home()) / candidate
    try:
        resolved = candidate.resolve(strict=False)
    except (OSError, RuntimeError):
        return None, "Invalid path."
    for root in _allowed_roots(base_dir):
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
    return os.environ.get("VOICE_EDITOR", "").strip()


def _editor_argv():
    override = editor_command()
    if override:
        try:
            parts = shlex.split(override)
        except ValueError:
            parts = []
        if parts:
            return parts
    return [OPEN_BIN, "-e"]


def editor_label():
    if editor_command():
        argv = _editor_argv()
        if argv:
            return Path(argv[0]).name
    return "TextEdit"


def _launch_editor(path):
    subprocess.Popen(
        [*_editor_argv(), str(path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def _launch_default_app(path):
    subprocess.Popen(
        [OPEN_BIN, str(path)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )


def _show_in_finder(path):
    try:
        proc = _run_open(["-R", str(path)], OPEN_TIMEOUT)
    except Exception as error:  # noqa: BLE001
        return False, str(error)
    if proc.returncode != 0:
        return False, _open_error(proc, f"Could not show {path.name} in Finder.")
    return True, f"Only showed {path.name} in Finder; it was not opened."


def open_folder(path):
    path = Path(path)
    try:
        proc = _run_open([str(path)], OPEN_TIMEOUT)
    except Exception as error:  # noqa: BLE001
        return False, str(error), None
    if proc.returncode != 0:
        return False, _open_error(proc, "Could not open the folder in Finder."), None
    return True, f"Opened {path.name or str(path)} in Finder.", path


def open_file(raw_path, base_dir=None):
    resolved, error = resolve_path(raw_path, base_dir, shared_folders=True)
    if error:
        return False, error, None
    if not resolved.exists():
        return False, "File not found.", None
    if resolved.is_dir():
        if resolved.suffix.lower() in BUNDLE_EXTENSIONS:
            ok, message = _show_in_finder(resolved)
            return ok, message, resolved if ok else None
        return open_folder(resolved)
    if not resolved.is_file():
        return False, "Only files and folders can be opened in another app.", None
    kind = file_kind(resolved)
    if kind == "text":
        label = editor_label()
        try:
            _launch_editor(resolved)
        except OSError as error:
            return False, f"Could not start the editor ({label}): {error}", None
        return True, f"Opened {resolved.name} in {label}.", resolved
    if kind == "document":
        try:
            _launch_default_app(resolved)
        except OSError as error:
            return False, f"Could not open {resolved.name} in the default app: {error}", None
        return True, f"Opened {resolved.name} in the default app.", resolved
    ok, message = _show_in_finder(resolved)
    return ok, message, resolved if ok else None

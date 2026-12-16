"""Android (Termux) platform layer for the shared bridge.

The shared bridge in shared/bridge/server.py calls these functions. The
Windows version is platforms/windows/bridge_platform.py and must offer the same
names.
"""

import json
import mimetypes
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

from runner import run_cmd

NAME = "android"
PATHS_USE_SESSION_DIR = False
OPEN_BUTTON_LABEL = "Open in default app"
NOT_PAIRED = "This browser is not paired with the bridge. In Termux, run: voice-web"
PAIR_INVALID = "That pairing code is not valid. Run voice-web again."

DEVICE = "on the user's Android phone"
VERB = "tap"
OPEN_APP_GUIDANCE = (
    "Use open_app to open an installed app by name (WhatsApp, YouTube, "
    "Settings, Chrome, and so on) or package name."
)
OPEN_MAPS_GUIDANCE = "Use open_maps to start Google Maps navigation to a destination."
OPEN_URL_GUIDANCE = "Use open_url to open an http(s) link in the phone browser."
OPEN_FILE_GUIDANCE = (
    "Use open_file to open a local file path in the phone's default "
    "Android app for that file type, such as a text editor for a README or source file."
)

TOOL_DESCRIPTIONS = {
    "open_maps": (
        "Start Google Maps navigation to a destination on the phone. Pass "
        "the full address or place name the user gave."
    ),
    "open_url": "Open an http(s) URL in the phone's browser.",
    "open_file": (
        "Open a local file or folder in the phone's default Android app for that "
        "file type (for example a text editor for code or a viewer for PDFs "
        "and images, the file manager for folders). Use when the user asks to open "
        "or edit a project file with the default app, or to show a folder."
    ),
    "open_app": (
        "Open an installed Android app by name or package name. Use for "
        "WhatsApp, YouTube, Settings, Chrome, Spotify, and similar apps."
    ),
}

OPEN_FILE_PARAM = "Absolute or home-relative path to the local file or folder."
OPEN_APP_PARAM = "App name such as WhatsApp, or an Android package name."

OPEN_TIMEOUT = 20
SHARED_STORAGE = Path("/storage/emulated/0")
HOME_ONLY = "Only files inside the Termux home folder can be viewed."
_STATE_DIR = None


def state_dir(root):
    return Path(root)


def configure(storage):
    global _STATE_DIR
    _STATE_DIR = Path(storage)


def storage():
    return _STATE_DIR or Path(__file__).resolve().parent


def opencode():
    return "opencode"


def call_file(name):
    return Path.home() / ".config" / "opencode" / name


def notify_call(active, new=False):
    """Post or remove the Termux call notification (Mute and End buttons)."""
    if active:
        try:
            run_cmd(
                [
                    "termux-notification",
                    "-i",
                    "voice-call",
                    "--ongoing",
                    "--alert-once",
                    "--priority",
                    "low",
                    "-t",
                    "my voiceCode",
                    "-c",
                    "Call in progress",
                    "--button1",
                    "Mute",
                    "--button1-action",
                    f"touch {call_file('voice-cmd-mute')}",
                    "--button2",
                    "End call",
                    "--button2-action",
                    f"touch {call_file('voice-cmd-end')}",
                ],
                15,
            )
        except Exception:  # noqa: BLE001
            pass
    else:
        try:
            run_cmd(["termux-notification-remove", "voice-call"], 10)
        except Exception:  # noqa: BLE001
            pass


def open_url(url):
    if not isinstance(url, str) or len(url) > 2000:
        return False, "Invalid URL."
    if not (url.startswith("https://") or url.startswith("http://")):
        return False, "Only http(s) URLs are allowed."
    attempts = [
        [
            "am",
            "start",
            "--user",
            "0",
            "-a",
            "android.intent.action.VIEW",
            "-c",
            "android.intent.category.BROWSABLE",
            "-d",
            url,
            "-p",
            "com.sec.android.app.sbrowser",
        ],
        [
            "am",
            "start",
            "--user",
            "0",
            "-a",
            "android.intent.action.VIEW",
            "-c",
            "android.intent.category.BROWSABLE",
            "-d",
            url,
            "-p",
            "com.android.chrome",
        ],
        [
            "am",
            "start",
            "--user",
            "0",
            "-a",
            "android.intent.action.VIEW",
            "-d",
            url,
            "-p",
            "com.android.chrome",
        ],
        ["termux-open-url", url],
    ]
    detail = ""
    for command in attempts:
        try:
            proc = run_cmd(command, OPEN_TIMEOUT)
        except Exception as error:  # noqa: BLE001
            detail = str(error)
            continue
        output = ((proc.stdout or "") + (proc.stderr or "")).strip()
        if proc.returncode == 0 and "Error" not in output:
            return True, "Opened in Chrome."
        detail = output[:400] or detail
    return False, detail or "Could not open URL."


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

    command = [
        "am",
        "start",
        "--user",
        "0",
        "-a",
        "android.intent.action.VIEW",
        "-d",
        url,
        "-p",
        "com.google.android.apps.maps",
    ]
    try:
        proc = run_cmd(command, OPEN_TIMEOUT)
    except Exception as error:  # noqa: BLE001
        return False, str(error)
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if proc.returncode != 0 or "Error" in output or "does not exist" in output:
        try:
            proc = run_cmd(["termux-open-url", url], OPEN_TIMEOUT)
        except Exception as error:  # noqa: BLE001
            return False, str(error)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or output or "Could not open Maps.").strip()
            return False, detail[:400]
    return True, f"Sent the route to {destination}."


APP_MAP = {
    "maps": "com.google.android.apps.maps",
    "google maps": "com.google.android.apps.maps",
    "chrome": "com.android.chrome",
    "browser": "com.sec.android.app.sbrowser",
    "internet": "com.sec.android.app.sbrowser",
    "samsung internet": "com.sec.android.app.sbrowser",
    "youtube": "com.google.android.youtube",
    "gmail": "com.google.android.gm",
    "whatsapp": "com.whatsapp",
    "spotify": "com.spotify.music",
    "camera": "com.sec.android.app.camera",
    "settings": "com.android.settings",
    "phone": "com.samsung.android.dialer",
    "dialer": "com.samsung.android.dialer",
    "messages": "com.samsung.android.messaging",
    "clock": "com.sec.android.app.clockpackage",
    "calculator": "com.sec.android.app.popupcalculator",
    "calendar": "com.samsung.android.calendar",
    "files": "com.sec.android.app.myfiles",
    "my files": "com.sec.android.app.myfiles",
    "gallery": "com.samsung.android.gallery3d",
    "play store": "com.android.vending",
    "telegram": "org.telegram.messenger",
    "instagram": "com.instagram.android",
    "facebook": "com.facebook.katana",
    "x": "com.twitter.android",
    "twitter": "com.twitter.android",
    "amazon": "com.amazon.mShop.android.shopping",
    "netflix": "com.netflix.mediaclient",
    "disney": "com.disney.disneyplus",
    "disney plus": "com.disney.disneyplus",
    "bbc iplayer": "bbc.iplayer.android",
    "iplayer": "bbc.iplayer.android",
    "uber": "com.ubercab",
    "uber eats": "com.ubercab.eats",
    "deliveroo": "com.deliveroo.orderapp",
    "just eat": "com.justeat.app.uk",
}


def launcher_component(package):
    cache_file = storage() / "launcher-cache.json"
    cache = {}
    try:
        cache = json.loads(cache_file.read_text())
    except Exception:
        cache = {}
    if package in cache:
        return cache[package]

    try:
        proc = run_cmd(["pm", "path", package], 10)
        paths = [line.removeprefix("package:") for line in (proc.stdout or "").splitlines() if line.strip()]
        if not paths:
            return None
        dump = run_cmd(["aapt2", "dump", "xmltree", "--file", "AndroidManifest.xml", paths[0]], 60)
    except Exception:
        return None

    blocks = []
    current = None
    for line in (dump.stdout or "").splitlines():
        match = re.match(r"^(\s*)E: (activity|activity-alias)\b", line)
        if match:
            indent = len(match.group(1))
            if current is None or indent <= current["indent"]:
                current = {
                    "indent": indent,
                    "name": None,
                    "exported": None,
                    "main": False,
                    "launcher": False,
                }
                blocks.append(current)
            continue
        if current is None:
            continue
        name_match = re.search(r'android:name\(0x01010003\)="([^"]+)"', line)
        if name_match and current["name"] is None and "E: action" not in line and "E: category" not in line:
            current["name"] = name_match.group(1)
        exported_match = re.search(r"exported\(0x[0-9a-f]+\)=(true|false)", line)
        if exported_match:
            current["exported"] = exported_match.group(1) == "true"
        if '"android.intent.action.MAIN"' in line:
            current["main"] = True
        if '"android.intent.category.LAUNCHER"' in line:
            current["launcher"] = True

    for block in blocks:
        if block["main"] and block["launcher"] and block["name"] and block["exported"] is not False:
            cls = block["name"]
            if cls.startswith("."):
                cls = package + cls
            elif "." not in cls:
                cls = package + "." + cls
            component = f"{package}/{cls}"
            cache[package] = component
            try:
                cache_file.write_text(json.dumps(cache))
            except Exception:
                pass
            return component
    return None


def open_app(app):
    if not isinstance(app, str) or not app.strip():
        return False, "No app specified."
    name = app.strip()
    package = name if "." in name else APP_MAP.get(name.lower())
    if not package:
        return False, "I don't know that app. Try its Android package name."

    try:
        installed = run_cmd(["pm", "list", "packages", package], 10)
    except Exception as error:  # noqa: BLE001
        return False, str(error)
    if f"package:{package}" not in (installed.stdout or ""):
        return False, f"{name} is not installed."

    attempts = []
    component = launcher_component(package)
    if component:
        attempts.append(["am", "start", "--user", "0", "-n", component])
    attempts.append(
        [
            "am",
            "start",
            "--user",
            "0",
            "-a",
            "android.intent.action.MAIN",
            "-c",
            "android.intent.category.LAUNCHER",
            "-p",
            package,
        ]
    )
    detail = ""
    for command in attempts:
        try:
            proc = run_cmd(command, OPEN_TIMEOUT)
        except Exception as error:  # noqa: BLE001
            detail = str(error)
            continue
        output = ((proc.stdout or "") + (proc.stderr or "")).strip()
        if (
            proc.returncode == 0
            and "Error" not in output
            and "does not exist" not in output
            and "No activities found" not in output
            and "aborted" not in output.lower()
        ):
            return True, f"Opened {name}."
        detail = output[:400] or detail
    return False, detail or "Could not launch the app."


def resolve_path(raw_path, base_dir=None, shared_folders=False):
    raw = (raw_path or "").strip()
    if not raw or "\x00" in raw or len(raw) > 4096:
        return None, "Invalid path."
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = (Path(base_dir) if base_dir else Path.home()) / candidate
    try:
        resolved = candidate.resolve(strict=False)
    except (OSError, RuntimeError):
        return None, "Invalid path."
    try:
        resolved.relative_to(Path.home().resolve())
    except ValueError:
        if shared_folders and resolved.is_relative_to(SHARED_STORAGE) and resolved.is_dir():
            return resolved, None
        return None, HOME_ONLY
    return resolved, None


def guess_mime_type(path):
    guessed, _ = mimetypes.guess_type(str(path))
    if guessed:
        return guessed
    try:
        sample = path.read_bytes()[:4096]
    except OSError:
        return "application/octet-stream"
    if b"\x00" in sample:
        return "application/octet-stream"
    return "text/plain"


def open_folder(path):
    """Show a folder in a file manager. Android decides which one can see it."""
    view = ["am", "start", "--user", "0", "-a", "android.intent.action.VIEW"]
    if path.is_relative_to(SHARED_STORAGE):
        # Samsung's My Files opens any shared folder; other phones get Files.
        inside = path.relative_to(SHARED_STORAGE).as_posix()
        document = quote("primary:" + ("" if inside == "." else inside), safe="")
        message = f"Opened {path.name if inside != '.' else 'shared storage'} in the file manager."
        attempts = [
            ["am", "start", "--user", "0", "-a", "samsung.myfiles.intent.action.LAUNCH_MY_FILES",
             "--es", "samsung.myfiles.intent.extra.START_PATH", path.as_posix()],
            [*view, "-t", "vnd.android.document/directory",
             "-d", "content://com.android.externalstorage.documents/document/" + document],
        ]
    else:
        # Termux folders are private. Termux shares them with Android's Files
        # app only, which can be pointed at the home folder but no deeper.
        home = Path.home().resolve()
        root = ["-t", "vnd.android.document/root",
                "-d", "content://com.termux.documents/root/" + quote(home.as_posix(), safe="")]
        message = "Opened the Termux home folder in Files."
        if path != home:
            message += f" From there, go to {path.relative_to(home).as_posix()}."
        attempts = [[*view, *root, "-p", "com.google.android.documentsui"], [*view, *root]]
    detail = ""
    for command in attempts:
        try:
            proc = run_cmd(command, OPEN_TIMEOUT)
        except Exception as error:  # noqa: BLE001
            detail = str(error)
            continue
        output = ((proc.stdout or "") + (proc.stderr or "")).strip()
        if proc.returncode == 0 and "Error" not in output:
            return True, message, path
        detail = output[:400] or detail
    return False, detail or "Could not open a file manager.", None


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
    mime = guess_mime_type(resolved)
    try:
        proc = run_cmd(
            ["termux-open", "--view", "--content-type", mime, str(resolved)],
            OPEN_TIMEOUT,
        )
    except FileNotFoundError:
        return False, "termux-open is not installed. Install the termux-api package.", None
    except subprocess.TimeoutExpired:
        return False, "Opening the file timed out.", None
    except Exception as error:  # noqa: BLE001
        return False, str(error), None
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    if proc.returncode != 0 or "Error" in output:
        return False, output[:400] or "Could not open file in default app.", None
    return True, f"Opened {resolved.name} with the default app ({mime}).", resolved

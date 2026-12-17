#!/bin/bash
# Install my voiceCode for the current macOS user (no administrator rights).
#
# Run from the repository folder:
#   platforms/macos/install.sh [--tts] [--no-startup] [--no-path] [--quiet]
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
SHARED="$REPO/shared"

usage() {
  echo "Usage: platforms/macos/install.sh [--tts] [--no-startup] [--no-path] [--quiet]"
}

TTS=0
STARTUP=1
NO_PATH=0
QUIET=0
if [ "${VOICE_NO_PATH:-}" = "1" ]; then NO_PATH=1; fi
for arg in ${1+"$@"}; do
  case "$arg" in
    --tts) TTS=1 ;;
    --startup) STARTUP=1 ;;
    --no-startup) STARTUP=0 ;;
    --no-path) NO_PATH=1 ;;
    --quiet) QUIET=1 ;;
    --help|-h) usage; exit 0 ;;
    *)
      echo "Unknown option: $arg"
      usage
      exit 2
      ;;
  esac
done

die() { echo "Install failed: $*"; exit 1; }

for rel in \
  "shared/bridge/server.py" \
  "shared/bridge/runner.py" \
  "shared/bridge/whisper.py" \
  "shared/web/index.html" \
  "shared/web/app.js" \
  "shared/web/mic-worklet.js" \
  "shared/web/sw.js" \
  "shared/web/manifest.webmanifest" \
  "shared/web/icons/icon-1024.png" \
  "shared/opencode/opencode.json.example" \
  "platforms/macos/bridge_platform.py" \
  "platforms/macos/Info.plist" \
  "platforms/macos/launcher.sh" \
  "platforms/macos/uninstall.sh" \
  "platforms/macos/scripts/voice-web" \
  "platforms/macos/scripts/voice-web-stop" \
  "platforms/macos/scripts/tts-on" \
  "platforms/macos/scripts/tts-off" \
  "platforms/macos/opencode/plugins/tts.ts"
do
  [ -f "$REPO/$rel" ] || die "Missing installer file: $rel. Run install.sh from the repository."
done
[ -d "$SHARED/web/icons" ] || die "Missing installer folder: shared/web/icons."

python_ok() {
  candidate="$1"
  [ -n "$candidate" ] && [ -x "$candidate" ] || return 1
  out="$("$candidate" -c 'import sys; sys.stdout.write(sys.executable if sys.version_info >= (3, 9) else "")' 2>/dev/null || true)"
  if [ -n "$out" ]; then
    printf '%s' "$out"
    return 0
  fi
  return 1
}

find_python() {
  candidates=()
  if [ -n "${VOICE_PYTHON:-}" ]; then
    resolved="$(python_ok "$VOICE_PYTHON" || true)"
    if [ -n "$resolved" ]; then
      printf '%s\n' "$resolved"
      return 0
    fi
    return 1
  fi
  for name in python3 python3.14 python3.13 python3.12 python3.11 python3.10 python3.9; do
    p="$(command -v "$name" 2>/dev/null || true)"
    if [ -n "$p" ]; then candidates+=("$p"); fi
  done
  candidates+=(
    "/opt/homebrew/bin/python3"
    "/usr/local/bin/python3"
    "$HOME/.local/bin/python3"
    "/Library/Frameworks/Python.framework/Versions/Current/bin/python3"
  )
  # /usr/bin/python3 is a stub until Command Line Tools are installed.
  if [ -x /usr/bin/python3 ] && command -v xcode-select >/dev/null 2>&1 && xcode-select -p >/dev/null 2>&1; then
    candidates+=("/usr/bin/python3")
  fi
  seen=""
  for candidate in "${candidates[@]}"; do
    key="$(printf '%s' "$candidate" | tr '[:upper:]' '[:lower:]')"
    case "|$seen|" in
      *"|$key|"*) continue ;;
    esac
    seen="$seen|$key"
    if resolved="$(python_ok "$candidate" || true)"; then
      if [ -n "$resolved" ]; then
        printf '%s\n' "$resolved"
        return 0
      fi
    fi
  done
  return 1
}

if [ -n "${VOICE_PYTHON:-}" ]; then
  PYTHON="$(find_python || true)"
  [ -n "$PYTHON" ] || die "VOICE_PYTHON is not a usable Python 3.9 or newer: $VOICE_PYTHON"
else
  PYTHON="$(find_python || true)"
  [ -n "$PYTHON" ] || die "No suitable Python 3.9 or newer was found. Install Python from python.org (or brew install python), or set VOICE_PYTHON to a python3 executable."
fi

APP_BUNDLE="$HOME/Applications/my voiceCode.app"
CONTENTS="$APP_BUNDLE/Contents"
RESOURCES="$CONTENTS/Resources"
APPDIR="$RESOURCES/app"
BINDIR="$RESOURCES/bin"
STATE_DIR="$HOME/Library/Application Support/my_voiceCode"
CONFIG_DIR="$HOME/.config/opencode"
LOCAL_BIN="$HOME/.local/bin"
PLIST="$HOME/Library/LaunchAgents/com.rco-tech.myvoicecode.plist"
LABEL="com.rco-tech.myvoicecode"

# An already running bridge keeps serving the old code; stop it and unload the
# old launch agent before replacing files.
if [ -x "$BINDIR/voice-web-stop" ]; then
  "$BINDIR/voice-web-stop" >/dev/null 2>&1 || true
fi
UID_VALUE="$(id -u 2>/dev/null || true)"
if command -v launchctl >/dev/null 2>&1 && [ -n "$UID_VALUE" ]; then
  launchctl bootout "gui/$UID_VALUE/$LABEL" >/dev/null 2>&1 || true
fi

mkdir -p "$HOME/Applications" "$STATE_DIR" "$LOCAL_BIN" "$HOME/Library/LaunchAgents"
rm -rf "$APP_BUNDLE"
mkdir -p "$CONTENTS/MacOS" "$APPDIR/icons" "$BINDIR"

cp "$HERE/Info.plist" "$CONTENTS/Info.plist"
cp "$HERE/launcher.sh" "$CONTENTS/MacOS/my-voice-code"
chmod 755 "$CONTENTS/MacOS/my-voice-code"

cp "$SHARED/web/index.html" "$SHARED/web/app.js" "$SHARED/web/mic-worklet.js" \
  "$SHARED/web/sw.js" "$SHARED/web/manifest.webmanifest" "$APPDIR/"
cp "$SHARED/web/icons/"*.png "$APPDIR/icons/"
cp "$SHARED/bridge/server.py" "$SHARED/bridge/runner.py" \
  "$SHARED/bridge/whisper.py" "$HERE/bridge_platform.py" "$APPDIR/"
cp "$HERE/scripts/voice-web" "$HERE/scripts/voice-web-stop" \
  "$HERE/scripts/tts-on" "$HERE/scripts/tts-off" "$BINDIR/"
chmod 755 "$BINDIR/voice-web" "$BINDIR/voice-web-stop" "$BINDIR/tts-on" "$BINDIR/tts-off"
cp "$HERE/opencode/plugins/tts.ts" "$APPDIR/tts-plugin.ts"
cp "$HERE/uninstall.sh" "$BINDIR/uninstall.sh"
chmod 755 "$BINDIR/uninstall.sh"
printf '%s\n' "$PYTHON" > "$APPDIR/python-path.txt"

# Build the app icon from the shared PNG when macOS image tools are present.
if command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  ICONSET_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/voicecode.XXXXXX")"
  ICONSET="$ICONSET_ROOT/icon.iconset"
  mkdir -p "$ICONSET"
  SRC_ICON="$SHARED/web/icons/icon-1024.png"
  if [ -f "$SRC_ICON" ]; then
    sips -z 16 16 "$SRC_ICON" --out "$ICONSET/icon_16x16.png" >/dev/null 2>&1 || true
    sips -z 32 32 "$SRC_ICON" --out "$ICONSET/icon_16x16@2x.png" >/dev/null 2>&1 || true
    sips -z 32 32 "$SRC_ICON" --out "$ICONSET/icon_32x32.png" >/dev/null 2>&1 || true
    sips -z 64 64 "$SRC_ICON" --out "$ICONSET/icon_32x32@2x.png" >/dev/null 2>&1 || true
    sips -z 128 128 "$SRC_ICON" --out "$ICONSET/icon_128x128.png" >/dev/null 2>&1 || true
    sips -z 256 256 "$SRC_ICON" --out "$ICONSET/icon_128x128@2x.png" >/dev/null 2>&1 || true
    sips -z 256 256 "$SRC_ICON" --out "$ICONSET/icon_256x256.png" >/dev/null 2>&1 || true
    sips -z 512 512 "$SRC_ICON" --out "$ICONSET/icon_256x256@2x.png" >/dev/null 2>&1 || true
    sips -z 512 512 "$SRC_ICON" --out "$ICONSET/icon_512x512.png" >/dev/null 2>&1 || true
    cp "$SRC_ICON" "$ICONSET/icon_512x512@2x.png"
    iconutil -c icns "$ICONSET" -o "$RESOURCES/icon.icns" >/dev/null 2>&1 || true
  fi
  rm -rf "$ICONSET_ROOT"
fi

# Build the Chromium side-panel extension next to the app.
EXT_DIR="$APPDIR/extension"
EXT_BUILT=0
EXT_BUILD="$REPO/platforms/browser-extension/build.py"
if [ -f "$EXT_BUILD" ]; then
  if "$PYTHON" "$EXT_BUILD" --out "$EXT_DIR" >/dev/null; then
    EXT_BUILT=1
  else
    echo "Could not build the browser extension."
  fi
fi

# Keep a memory file from the repository when the state folder has none yet.
REPO_MEMORY="$REPO/memory.md"
STATE_MEMORY="$STATE_DIR/memory.md"
if [ -f "$REPO_MEMORY" ] && [ ! -f "$STATE_MEMORY" ]; then
  cp "$REPO_MEMORY" "$STATE_MEMORY"
fi

PLUGIN_DEST="$CONFIG_DIR/plugins/tts.ts"
OUR_PLUGIN="$APPDIR/tts-plugin.ts"
TTS_STATUS="not installed (add it with: platforms/macos/install.sh --tts)"
if [ "$TTS" -eq 1 ] || [ -f "$PLUGIN_DEST" ]; then
  mkdir -p "$CONFIG_DIR/plugins"
  if [ -f "$PLUGIN_DEST" ] && ! cmp -s "$PLUGIN_DEST" "$OUR_PLUGIN"; then
    BACKUP="$PLUGIN_DEST.bak.$(date +%s)"
    cp "$PLUGIN_DEST" "$BACKUP"
    echo "Backed up the existing TTS plugin to $BACKUP"
  fi
  cp "$OUR_PLUGIN" "$PLUGIN_DEST"
  TTS_STATUS="$PLUGIN_DEST"
fi

if [ -f "$CONFIG_DIR/opencode.jsonc" ]; then
  CONFIG_NOTE="Keeping existing $CONFIG_DIR/opencode.jsonc"
elif [ -f "$CONFIG_DIR/opencode.json" ]; then
  CONFIG_NOTE="Keeping existing $CONFIG_DIR/opencode.json"
else
  mkdir -p "$CONFIG_DIR"
  cp "$SHARED/opencode/opencode.json.example" "$CONFIG_DIR/opencode.json"
  CONFIG_NOTE="Created $CONFIG_DIR/opencode.json (adjust the model if needed)"
fi

write_wrapper() {
  name="$1"
  dest="$LOCAL_BIN/$name"
  if [ -f "$dest" ] && ! grep -q "my voiceCode.app" "$dest" 2>/dev/null; then
    mv "$dest" "$dest.bak.$(date +%s)"
  fi
  cat > "$dest" <<EOF
#!/bin/sh
exec "\$HOME/Applications/my voiceCode.app/Contents/Resources/bin/$name" "\$@"
EOF
  chmod 755 "$dest"
}
write_wrapper voice-web
write_wrapper voice-web-stop
write_wrapper tts-on
write_wrapper tts-off

PATH_NOTE=""
if [ "$NO_PATH" -eq 0 ]; then
  ZSHRC="$HOME/.zshrc"
  if ! grep -q "# >>> my voiceCode >>>" "$ZSHRC" 2>/dev/null; then
    {
      echo ""
      echo "# >>> my voiceCode >>>"
      echo 'case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) export PATH="$HOME/.local/bin:$PATH" ;; esac'
      echo "# <<< my voiceCode <<<"
    } >> "$ZSHRC" 2>/dev/null || true
  fi
  PATH_NOTE="added ~/.local/bin to $ZSHRC (open a new terminal to use voice-web)"
fi

if [ "$STARTUP" -eq 1 ]; then
  mkdir -p "$HOME/Library/LaunchAgents"
  HOME_DIR="$HOME" BIN_DIR="$BINDIR" OUT_PLIST="$PLIST" LOG_PATH="$STATE_DIR/launchagent.log" "$PYTHON" - <<'PY'
import os
import plistlib

home = os.environ["HOME_DIR"]
path_dirs = [
    os.path.join(home, ".opencode", "bin"),
    os.path.join(home, ".local", "bin"),
    "/opt/homebrew/bin",
    "/usr/local/bin",
    "/usr/bin",
    "/bin",
    "/usr/sbin",
    "/sbin",
]
plist = {
    "Label": "com.rco-tech.myvoicecode",
    "ProgramArguments": [os.path.join(os.environ["BIN_DIR"], "voice-web"), "--start"],
    "RunAtLoad": True,
    "KeepAlive": False,
    "AbandonProcessGroup": True,
    "ProcessType": "Background",
    "EnvironmentVariables": {
        "HOME": home,
        "PATH": ":".join(path_dirs),
    },
    "StandardOutPath": os.environ["LOG_PATH"],
    "StandardErrorPath": os.environ["LOG_PATH"],
}
with open(os.environ["OUT_PLIST"], "wb") as handle:
    plistlib.dump(plist, handle)
PY
  chmod 644 "$PLIST"
  if command -v launchctl >/dev/null 2>&1 && [ -n "$UID_VALUE" ]; then
    launchctl bootstrap "gui/$UID_VALUE" "$PLIST" >/dev/null 2>&1 || true
    launchctl enable "gui/$UID_VALUE/$LABEL" >/dev/null 2>&1 || true
  fi
else
  rm -f "$PLIST"
fi

if [ "$QUIET" -eq 0 ]; then
  echo ""
  echo "Installed my voiceCode:"
  echo "  app:       $APP_BUNDLE"
  echo "  data:      $STATE_DIR"
  echo "  python:    $PYTHON"
  echo "  commands:  $LOCAL_BIN/{voice-web,voice-web-stop,tts-on,tts-off}"
  if [ "$STARTUP" -eq 1 ]; then
    echo "  startup:   $PLIST (starts the bridge at sign-in)"
  else
    echo "  startup:   disabled"
  fi
  if [ "$EXT_BUILT" -eq 1 ]; then
    echo "  extension: $EXT_DIR"
  fi
  echo "  plugin:    $TTS_STATUS"
  echo "  config:    $CONFIG_NOTE"
  if [ -n "$PATH_NOTE" ]; then
    echo "  PATH:      $PATH_NOTE"
  fi
  echo ""
  echo "Next:"
  echo "  1. Connect a voice provider in OpenCode (for example /connect -> Google -> Gemini API key)"
  echo "  2. Run voice-web from a new terminal, or open 'my voiceCode' in ~/Applications"
  echo "  3. In Chrome or Edge, choose Install page as app (or Safari: Add to Dock)"
  if [ "$EXT_BUILT" -eq 1 ]; then
    echo "  4. Optional side panel: load $EXT_DIR unpacked at chrome://extensions or edge://extensions"
  fi
fi
exit 0

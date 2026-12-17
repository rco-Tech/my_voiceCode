#!/data/data/com.termux/files/usr/bin/bash
# Install my_voiceCode into a Termux home directory.
#
#   ./install.sh         install or update the app
#   ./install.sh --tts   also install the plugin that speaks OpenCode replies
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"  # platforms/android
REPO="$(cd "$HERE/../.." && pwd)"
SHARED="$REPO/shared"
DEST="$HOME/.local/share/opencode-voice"
PREFIX="${PREFIX:-/data/data/com.termux/files/usr}"
BIN="$PREFIX/bin"

echo "Installing my_voiceCode..."
mkdir -p "$DEST/icons" "$BIN" "$HOME/.config/opencode/plugins" "$HOME/.termux/boot"

install -m 644 "$SHARED/web/index.html" "$SHARED/web/app.js" "$SHARED/web/mic-worklet.js" "$SHARED/web/sw.js" "$SHARED/web/manifest.webmanifest" "$DEST/"
install -m 755 "$SHARED/bridge/server.py" "$DEST/server.py"
install -m 644 "$SHARED/bridge/runner.py" "$SHARED/bridge/whisper.py" "$DEST/"
install -m 644 "$HERE/bridge_platform.py" "$DEST/bridge_platform.py"
install -m 644 "$SHARED/web/icons/"*.png "$SHARED/web/icons/generate.py" "$DEST/icons/"

# Keep local user memory available to the installed bridge. The file is
# intentionally untracked because it may contain personal details.
if [ -f "$REPO/memory.md" ]; then
  ln -sfn "$REPO/memory.md" "$DEST/memory.md"
fi

install -m 755 \
  "$HERE/scripts/voice" \
  "$HERE/scripts/voice-web" \
  "$HERE/scripts/voice-web-stop" \
  "$HERE/scripts/tts-on" \
  "$HERE/scripts/tts-off" \
  "$BIN/"
install -m 755 "$HERE/scripts/termux-boot-voice-web.sh" "$HOME/.termux/boot/voice-web.sh"

PLUGIN="$HOME/.config/opencode/plugins/tts.ts"
TTS="not installed (add it with: ./install.sh --tts)"
if [ "${1:-}" = "--tts" ] || [ -f "$PLUGIN" ]; then
  TTS="$PLUGIN"
fi
if [ -f "$PLUGIN" ] && ! cmp -s "$HERE/opencode/plugins/tts.ts" "$PLUGIN"; then
  cp "$PLUGIN" "$PLUGIN.bak.$(date +%s)"
  echo "Backed up the existing TTS plugin."
fi
if [ "$TTS" = "$PLUGIN" ]; then
  install -m 644 "$HERE/opencode/plugins/tts.ts" "$PLUGIN"
fi

if [ -f "$HOME/.config/opencode/opencode.jsonc" ]; then
  echo "Keeping existing $HOME/.config/opencode/opencode.jsonc."
elif [ -f "$HOME/.config/opencode/opencode.json" ]; then
  echo "Keeping existing $HOME/.config/opencode/opencode.json."
else
  mkdir -p "$HOME/.config/opencode"
  install -m 644 "$SHARED/opencode/opencode.json.example" "$HOME/.config/opencode/opencode.json"
  echo "Created $HOME/.config/opencode/opencode.json (adjust the model if needed)."
fi

# An already running bridge keeps serving the old code, so stop it.
if [ -f "$DEST/server.pid" ]; then
  "$BIN/voice-web-stop" || true
fi

missing=()
for cmd in python curl opencode termux-speech-to-text termux-open termux-open-url termux-notification aapt2; do
  command -v "$cmd" >/dev/null 2>&1 || missing+=("$cmd")
done
if [ ${#missing[@]} -gt 0 ]; then
  echo
  echo "Missing commands: ${missing[*]}"
  echo "Install with: pkg install python aapt2 termux-api curl"
fi

echo
echo "Installed:"
echo "  app:      $DEST"
echo "  helpers:  $BIN/{voice,voice-web,voice-web-stop,tts-on,tts-off}"
echo "  plugin:   $TTS"
echo "  boot:     $HOME/.termux/boot/voice-web.sh"
echo
echo "Next:"
echo "  1. Connect Google in OpenCode: /connect -> Google -> Gemini API key"
echo "  2. Run: voice-web (starts the bridge and pairs your browser)"
echo "  3. Install the PWA from the browser menu"
echo
echo "Open Termux:Boot once if you want auto-start after reboot."

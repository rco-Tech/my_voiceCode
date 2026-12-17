#!/bin/bash
# Uninstall my voiceCode for the current macOS user.
#
#   uninstall.sh [--yes] [--quiet]
set -u

YES=0
QUIET=0
for arg in ${1+"$@"}; do
  case "$arg" in
    --yes) YES=1 ;;
    --quiet) QUIET=1 ;;
    --help|-h)
      echo "Usage: uninstall.sh [--yes] [--quiet]"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg"
      exit 2
      ;;
  esac
done

[ -n "${HOME:-}" ] || { echo "HOME is not set."; exit 1; }

if [ "$YES" -ne 1 ] && [ "$QUIET" -ne 1 ]; then
  printf "Remove my voiceCode, its helpers and saved data? [y/N] "
  read -r answer || answer=""
  case "$answer" in
    y|Y|yes|YES) ;;
    *)
      echo "Cancelled."
      exit 0
      ;;
  esac
fi

APP_BUNDLE="$HOME/Applications/my voiceCode.app"
STATE_DIR="$HOME/Library/Application Support/my_voiceCode"
CONFIG_DIR="$HOME/.config/opencode"
LOCAL_BIN="$HOME/.local/bin"
PLIST="$HOME/Library/LaunchAgents/com.rco-tech.myvoicecode.plist"
LABEL="com.rco-tech.myvoicecode"

STOP="$APP_BUNDLE/Contents/Resources/bin/voice-web-stop"
if [ -x "$STOP" ]; then
  "$STOP" >/dev/null 2>&1 || true
fi
UID_VALUE="$(id -u 2>/dev/null || true)"
if command -v launchctl >/dev/null 2>&1 && [ -n "$UID_VALUE" ]; then
  launchctl bootout "gui/$UID_VALUE/$LABEL" >/dev/null 2>&1 || true
fi
rm -f "$PLIST"

# Remove the TTS plugin only when it is still the copy we installed.
PLUGIN="$CONFIG_DIR/plugins/tts.ts"
OUR_PLUGIN="$APP_BUNDLE/Contents/Resources/app/tts-plugin.ts"
if [ -f "$PLUGIN" ] && [ -f "$OUR_PLUGIN" ] && cmp -s "$PLUGIN" "$OUR_PLUGIN"; then
  rm -f "$PLUGIN"
fi
for name in tts-off tts.log voice-call voice-cmd-mute voice-cmd-end; do
  rm -f "$CONFIG_DIR/$name"
done

for name in voice-web voice-web-stop tts-on tts-off; do
  wrapper="$LOCAL_BIN/$name"
  if [ -f "$wrapper" ] && grep -q "my voiceCode.app" "$wrapper" 2>/dev/null; then
    rm -f "$wrapper"
  fi
done

ZSHRC="$HOME/.zshrc"
if [ -f "$ZSHRC" ] && grep -q "# >>> my voiceCode >>>" "$ZSHRC" 2>/dev/null; then
  TMP_RC="$(mktemp "${TMPDIR:-/tmp}/voicecode-zshrc.XXXXXX")"
  if awk '
    /# >>> my voiceCode >>>/ { skip = 1; next }
    /# <<< my voiceCode <<</ { skip = 0; next }
    !skip { print }
  ' "$ZSHRC" > "$TMP_RC"; then
    mv "$TMP_RC" "$ZSHRC"
  fi
  rm -f "$TMP_RC"
fi

rm -rf "$APP_BUNDLE"
rm -rf "$STATE_DIR"

if [ "$QUIET" -ne 1 ]; then
  echo "my voiceCode uninstalled."
fi
exit 0

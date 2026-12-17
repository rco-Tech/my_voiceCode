#!/bin/bash
# Launcher for the my voiceCode app bundle: start the bridge and open the paired app.
set -euo pipefail
BUNDLE="$(cd "$(dirname "$0")/.." && pwd)"
exec "$BUNDLE/Resources/bin/voice-web" ${1+"$@"}

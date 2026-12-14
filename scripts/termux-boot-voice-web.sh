#!/data/data/com.termux/files/usr/bin/bash
# Start the Gemini Live voice bridge on boot (Termux:Boot).
# Open the Termux:Boot app once after installing it to enable boot scripts.
DIR="$HOME/.local/share/opencode-voice"
LOG="$DIR/server.log"

if ! curl -fsS --max-time 2 http://127.0.0.1:8787/health >/dev/null 2>&1; then
  termux-wake-lock >/dev/null 2>&1 || true
  cd "$DIR" || exit 0
  setsid nohup /data/data/com.termux/files/usr/bin/python \
    "$DIR/server.py" >>"$LOG" 2>&1 </dev/null &
  echo $! >"$DIR/server.pid"
fi

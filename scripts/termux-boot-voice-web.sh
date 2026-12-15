#!/data/data/com.termux/files/usr/bin/bash
# Start the my voiceCode bridge on boot (Termux:Boot).
# Open the Termux:Boot app once after installing it to enable boot scripts.
export PATH="/data/data/com.termux/files/usr/bin:$PATH"
exec voice-web --start >/dev/null 2>&1

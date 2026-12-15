#!/data/data/com.termux/files/usr/bin/bash
# Entry point for the Android (Termux) install, which lives in platforms/android/.
# It stays at the top level so ./install.sh keeps working. Other platforms get
# their own installers under platforms/<name>/.
exec bash "$(dirname "${BASH_SOURCE[0]}")/platforms/android/install.sh" "$@"

# Platforms

One folder per operating system. Code that is the same everywhere lives in
[`shared/`](../shared/).

| Folder | Status |
| --- | --- |
| [`android/`](android/) | Working. Installed with `./install.sh` from the top level, which runs `android/install.sh`. |
| [`windows/`](windows/) | Working (plan Phases 0 and 1): bridge module, installer, commands and uninstaller. Desktop shell (tray/push-to-talk) not built yet. See the [plan](../WINDOWS-DESKTOP-PLAN.md). |
| [`browser-extension/`](browser-extension/) | Working: Edge/Chrome side-panel extension with pairing, shortcuts and voice browser-tab control. |
| [`linux/`](linux/) | Planned. |
| [`macos/`](macos/) | Working: `my voiceCode.app` bundle, installer/uninstaller, LaunchAgent, commands, bridge module and optional TTS plugin. See the [macOS guide](macos/README.md). |

A platform folder holds its installer and helper scripts, any OpenCode plugin
that depends on the OS, and its bridge module (`bridge_platform.py`). Shared code
does not name one platform's tools or paths: `shared/bridge/server.py` asks the
platform module for them.

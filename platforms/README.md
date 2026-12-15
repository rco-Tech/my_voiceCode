# Platforms

One folder per operating system. Code that is the same everywhere lives in
[`shared/`](../shared/).

| Folder | Status |
| --- | --- |
| [`android/`](android/) | Working. Installed with `./install.sh` from the top level, which runs `android/install.sh`. |
| [`windows/`](windows/) | Bridge module in place (plan Phase 0); installer and desktop shell planned. See the [plan](../WINDOWS-DESKTOP-PLAN.md). |
| [`linux/`](linux/) | Planned. |
| [`macos/`](macos/) | Planned. |

A platform folder holds its installer and helper scripts, any OpenCode plugin
that depends on the OS, and its bridge module (`bridge_platform.py`). Shared code
does not name one platform's tools or paths: `shared/bridge/server.py` asks the
platform module for them.

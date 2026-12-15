# Platforms

One folder per operating system. Code that is the same everywhere lives in
[`shared/`](../shared/).

| Folder | Status |
| --- | --- |
| [`android/`](android/) | Working. Installed with `./install.sh` from the top level, which runs `android/install.sh`. |
| [`windows/`](windows/) | Planned. See the [plan](../WINDOWS-DESKTOP-PLAN.md). |
| [`linux/`](linux/) | Planned. |
| [`macos/`](macos/) | Planned. |

A platform folder holds its installer and helper scripts, any OpenCode plugin
that depends on the OS, and its bridge module. Shared code will not name one
platform's tools or paths. Today `shared/bridge/server.py` still calls Android
tools directly; moving them into `android/` is plan step 0.4.

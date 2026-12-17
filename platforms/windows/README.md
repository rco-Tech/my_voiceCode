# Windows

## Install

From the repository folder, double-click `install.cmd` or run it from a terminal:

```powershell
platforms\windows\install.cmd
```

Options: `--tts` (also install the optional OpenCode TTS plugin), `--desktop` /
`--no-desktop`, `--no-startup`, `--no-path`, `--quiet`.

The installer copies the app to `%LOCALAPPDATA%\Programs\my_voiceCode`, keeps
private state (token, memory, log, chosen session) in
`%LOCALAPPDATA%\my_voiceCode`, records the path of a suitable Python in
`python-path.txt`, and adds Start-menu shortcuts, a sign-in bridge starter, an
optional desktop shortcut, the optional TTS plugin and the app folder to the
user `PATH`.

## Commands

| Command | What it does |
| --- | --- |
| `voice-web` | Start the bridge hidden, open the paired PWA in the default browser |
| `voice-web --pair` | Print the pairing link (for another browser) |
| `voice-web --start` | Start the bridge only (used at sign-in) |
| `voice-web --stop`, `voice-web-stop` | Stop the bridge (checks the saved PID still belongs to it) |
| `tts-on`, `tts-off` | Turn spoken OpenCode replies on or off |
| `whisper-setup` | Download the pinned whisper.cpp server and base model into `%LOCALAPPDATA%\my_voiceCode\whisper` for **Local voice** |
| `uninstall.cmd` | Stop the bridge and remove the app, state, shortcuts and our TTS plugin |

## Files

- `bridge_platform.py` — Windows platform module for the shared bridge: runs
  `opencode.exe` directly, opens links, files, folders and Start-menu apps with
  Windows rules, controls media sessions, provides the `desktop` tool (UI
  Automation snapshots and approved control activation; adapted from OpenSky)
  and supplies the Windows wording.
- `install.cmd`, `install.ps1`, `uninstall.cmd`, `uninstall.ps1` — per-user
  installer and uninstaller (the `.cmd` wrappers start PowerShell with
  `-ExecutionPolicy Bypass`, so downloaded `.ps1` files are never run directly).
- `scripts/` — `voice-web`, `voice-web-stop`, `tts-on`, `tts-off`, `whisper-setup` and the shared
  PowerShell helpers. `whisper-setup.ps1` downloads whisper.cpp's `whisper-server.exe`/DLLs and
  the SHA-256-checked `ggml-base-q5_1.bin` model for the offline **Local voice** mode.
- `opencode/plugins/tts.ts` — optional TTS plugin using Windows System.Speech;
  the reply text is passed on standard input, never on the command line.
- The installer also builds the Edge/Chrome side-panel extension into
  `%LOCALAPPDATA%\Programs\my_voiceCode\extension`, ready to load unpacked. See
  [`../browser-extension/`](../browser-extension/README.md).

Scope and order: [the plan](../../WINDOWS-DESKTOP-PLAN.md). Shared code stays in
[`shared/`](../../shared/). The tray icon and global push-to-talk are Phase 2
(optional, not built yet).

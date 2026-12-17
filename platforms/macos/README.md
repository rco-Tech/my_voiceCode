# macOS

The macOS app builds on the shared bridge and page. It packages the same voice
assistant as a per-user `my voiceCode.app` bundle and the same `voice-web`
command family as Windows and Android.

## Requirements

- macOS 12 or newer, Chrome, Edge or Safari.
- Python 3.9 or newer: from [python.org](https://www.python.org/downloads/macos/),
  Homebrew (`brew install python`), or the Xcode Command Line Tools. The
  installer skips Apple's `/usr/bin/python3` stub when Command Line Tools are
  missing. Set `VOICE_PYTHON=/path/to/python3` to choose a specific interpreter.
- OpenCode installed: the bridge looks on `PATH` and in `~/.opencode/bin`,
  `/opt/homebrew/bin`, `/usr/local/bin`, `~/.local/bin`, `~/.bun/bin`,
  `~/.npm-global/bin` and `~/Library/pnpm`. Set `VOICE_OPENCODE` to an executable
  to override this.
- A voice model available through OpenCode (Gemini Live when offered, otherwise
  an allowed `gpt-live-1.1`); check with
  `opencode api get /api/experimental/voice/models`.
- No administrator password is needed.

## Install

From the repository folder:

```bash
platforms/macos/install.sh
```

Options: `--tts` (also install the optional OpenCode TTS plugin), `--no-startup`
(do not create/load the login LaunchAgent), `--no-path` (do not edit `~/.zshrc`),
`--quiet`.

The installer:

- builds `~/Applications/my voiceCode.app` (with `icon.icns` when `sips` and
  `iconutil` are available) containing the shared page and bridge;
- records the selected Python in the bundle and stops an older running bridge;
- puts `voice-web`, `voice-web-stop`, `tts-on` and `tts-off` wrappers in
  `~/.local/bin` (a different existing command with the same name is backed up
  as `<name>.bak.<timestamp>`);
- keeps private state (pairing token, memory, log, selected session, app cache,
  port and PID) in `~/Library/Application Support/my_voiceCode`;
- writes `~/Library/LaunchAgents/com.rco-tech.myvoicecode.plist` and loads it
  with `launchctl` so the bridge starts at login (unless `--no-startup`);
- adds a marked block to `~/.zshrc` that puts `~/.local/bin` on `PATH` (unless
  `--no-path` or the block is already there);
- builds the Chromium side-panel extension into
  `~/Applications/my voiceCode.app/Contents/Resources/app/extension`;
- installs the optional `say`-based TTS plugin (`--tts`) at
  `~/.config/opencode/plugins/tts.ts`, backing up a different existing plugin;
- keeps an existing `~/.config/opencode/opencode.jsonc` or `opencode.json`, and
  only copies `opencode.json` from the example when neither exists.

If macOS asks to approve background items, allow **my voiceCode** in System
Settings → General → Login Items.

## Use

Open **my voiceCode** in `~/Applications` (or run `voice-web` in a new
terminal). It starts the bridge, opens the paired PWA in your default browser
and pairs it. In Chrome/Edge choose **Install page as app** (Safari: **Add to
Dock**) to keep it in its own window. Click **Call**, allow the microphone, and
talk. The header session picker works on macOS; voice requests run in the
private **Voice assistant** session.

| Command | What it does |
| --- | --- |
| `voice-web` | Start the bridge hidden, open the paired PWA in the default browser |
| `voice-web --pair` | Print the pairing link (for another browser) |
| `voice-web --start` | Start the bridge only (used at login) |
| `voice-web --stop`, `voice-web-stop` | Stop the bridge (checks the saved PID still belongs to this app's `server.py`) |
| `tts-on`, `tts-off` | Turn spoken OpenCode replies on or off |
| `uninstall.sh` | Stop the bridge and remove the app, state, helpers, LaunchAgent, PATH block and our TTS plugin |

The bundle also contains `Contents/Resources/bin/uninstall.sh` and the exact
same `voice-web` scripts, so it can be used without the repository.

`VOICE_PORT=8790 voice-web` changes the port; the choice is remembered in
`~/Library/Application Support/my_voiceCode/port`.

## Tools on macOS

- `open_url`, `open_maps` — open in the default browser with `/usr/bin/open`.
- `open_app` — scans `/Applications`, `~/Applications`, `/System/Applications`
  and `/System/Library/CoreServices` (one folder deeper for Utilities/vendor
  folders), caches the list, refreshes on a miss, skips uninstallers, and asks
  which app is meant when several match. `vscode` also matches Visual Studio
  Code. Paths and arguments are refused.
- `open_file` / folders — text and code open in TextEdit (`VOICE_EDITOR`
  overrides, for example `code -n`); documents, images, audio and video open in
  their default app; folders open in Finder. Everything else — including
  `.app`, `.workflow`, `.scptd`, `.xcodeproj`, `.command`, `.pkg`, `.dmg`,
  `.scpt`, `.terminal` and type-less files — is only revealed in Finder with
  `open -R`; it is never run. Allowed paths are your home folder and the
  current session folder (resolved paths, root `/` refused).
- `media` — not implemented on macOS yet (`media` stays Windows-only).

## Files

- `bridge_platform.py` — macOS platform module: OpenCode discovery, macOS
  wording, `open`-based links/files/folders/apps, Application Support state.
- `install.sh`, `uninstall.sh` — per-user installer/uninstaller.
- `Info.plist`, `launcher.sh` — app bundle metadata and launcher.
- `scripts/` — `voice-web`, `voice-web-stop`, `tts-on`, `tts-off`.
- **Local voice (Whisper)** — the shared page's **Local voice** button uses a local
  whisper.cpp server. Put `whisper-server` and a `ggml-*.bin` model in
  `~/Library/Application Support/my_voiceCode/whisper` (or set `VOICE_WHISPER_DIR` /
  `VOICE_WHISPER_MODEL`), or set `VOICE_WHISPER_URL=http://127.0.0.1:8178/inference`;
  macOS can install whisper.cpp with Homebrew. Audio stays on the Mac; replies use the
  browser's local speech synthesis. On Windows `whisper-setup` downloads the files.
- `opencode/plugins/tts.ts` — optional TTS plugin using `/usr/bin/say` with the
  reply text on standard input (`say -f -`).

## Limits

- Signing/notarisation and a native menu-bar shell are not part of this phase.
  The app bundle is a local launcher; the PWA/extension is the UI.
- The login LaunchAgent needs a normal GUI login session to load; over SSH,
  start the bridge with `voice-web --start`.
- Android behavior is unchanged. Shared code stays in [`shared/`](../../shared/).

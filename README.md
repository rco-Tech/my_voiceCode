# my_voiceCode

**Talk to your OpenCode session — by voice.**

```text
YOU     What project are we in?
TOOL    OpenCode ← What project are we in?
GEMINI  We're in ~/projects/my_voiceCode.
```

> **Targeting rule:** `ask_opencode` targets the **sole running** OpenCode session; if there is no single running session, it falls back to the **latest** session. On Windows and macOS you can also pick a session from the list in the header; the chosen session stays until you change it. The PWA header shows the current target project and agent — check it before you speak. It refreshes every 30 seconds while the app is visible. Before a voice request, the target session and agent are checked; the request then runs in a private **Voice assistant** session forked from the target (copying its conversation history), so voice commands do not queue behind whatever is happening in your main session. The private session is reused and hidden from the app's session picker.

Realtime **voice** for [OpenCode](https://opencode.ai) on Android/Termux, Windows and macOS. Android uses Gemini Live; Windows, macOS and the browser extension use Gemini Live when OpenCode offers it, and otherwise fall back to an OpenCode-allowed **GPT-Live** model over WebRTC. The **bridge runs locally on your device** (keys stay in OpenCode's credential store), while audio and recent transcript context go to the selected voice model through OpenCode. You get a local PWA, a split-screen mini bar on Android, a Start-menu app on Windows, a `my voiceCode.app` bundle on macOS, and tools that can drive Google Maps, apps and files, and your active OpenCode chat.

<p align="center">
  <img src="shared/web/icons/icon-192.png" width="120" alt="my voiceCode icon" />
</p>

> **Permissions first:** `ask_opencode` can make OpenCode edit files or run tools according to your OpenCode permissions. The voice assistant is *instructed* to confirm destructive changes — that is a prompt, **not a guaranteed approval gate**. Enforcement comes from OpenCode's permission rules. For a hard boundary, use a read-only agent (see [Permissions](#permissions) below) and start with a read-only prompt, e.g. *"Ask OpenCode to summarize this repo without changing anything."*

## Features

- **Realtime voice conversation** with Gemini 3.8 Live when available, or GPT-Live (`gpt-live-1.1`) over a server-brokered WebRTC session on Windows, macOS and in the browser extension when Gemini is blocked by OpenCode policy. Android keeps using Gemini.
- **Microphone picker** — the **Mic** dropdown next to **Test sound** / **Local voice** lists every input device once microphone permission is granted, remembers your choice in local storage, and switches microphones during an active call. The call pill shows the live input level (for example `Mic 40%`); if it stays at 0%, the selected microphone is muted or not picking you up.
- **Local voice with Whisper** — an optional **Local voice** button toggles always-on local listening with a `whisper.cpp` server: it stays active (and listens again after each reply) until you click **Stop local** again, so local tools work without a Gemini/GPT-Live connection and audio stays on the computer. Online, the transcript can still go to OpenCode through the bridge; replies are spoken with the browser's local speech synthesis. See [Local voice (Whisper)](#local-voice-whisper).
- **Installable PWA (installs as my voiceCode)** with a home-screen icon, dark UI, waveform, and a compact split-screen mode.
- **Windows installer** — installs for the current user (no admin), adds Start-menu shortcuts and a sign-in bridge starter, and uninstalls without leftovers. `voice-web`, `voice-web --pair`, `voice-web --stop` and `voice-web-stop` match the Android commands.
- **macOS app** — installs a per-user `~/Applications/my voiceCode.app` bundle, helper commands in `~/.local/bin`, a launch-at-login LaunchAgent, an optional TTS plugin and uninstaller; the Mac app uses the same bridge commands as Windows. See [`platforms/macos/`](platforms/macos/README.md).
- **Browser extension (Edge/Chrome side panel)** — the same voice UI stays beside any page, pairs automatically from the browser cookie or a pasted pairing link, shows call state on the toolbar badge, has call/mute shortcuts, can pop out into its own window, opens `open_url`/`open_maps` results in tabs, and adds voice control of browser tabs (`list`, `switch`, `open`, `search`, `close`, `reload`, `back`, `forward`). See [`platforms/browser-extension/`](platforms/browser-extension/README.md).
- **Session picker (Windows and macOS)** — the header lists OpenCode sessions and remembers the one you choose; the agent-change check still applies.
- **Split-screen friendly**: a fixed mini bar (`Call · wave · Mute · End`) survives Samsung split-screen; the transcript auto-scrolls and stays scrollable.
- **Voice tools**
  - `ask_opencode` — sends a request to your active OpenCode chat and speaks its reply. If it takes longer than 15 seconds you can keep talking; the result is announced when it is ready (tasks are followed for up to 2 hours).
  - `open_maps` — sends a Google Maps route to a destination.
  - `open_url` — opens an http(s) link.
  - `open_file` — opens a local file or folder. On Windows and macOS, text and code open in an editor (TextEdit by default on macOS; Notepad on Windows, configurable with `VOICE_EDITOR`), documents/images/audio/video open in their default app, and other file types (including `.bat`, `.exe`, `.ps1` on Windows and `.app`, `.command`, `.pkg`, `.scpt` bundles on macOS) are only revealed in Explorer/Finder.
  - `open_app` — launches an installed app by name (or Android package name). On Windows it uses the Start-menu app list and on macOS scans the Applications folders; both ask which app you mean when several match.
  - `media` (Windows) — controls playback in Spotify, a browser, or any app with Windows media controls: play, pause, toggle, next/previous track, and “what’s playing” status. Pass an app name (for example Spotify or Edge) to choose between open players.
  - `desktop` (Windows) — safe desktop awareness and control: `active_window` and `list_windows` report what is open; `snapshot` lists sanitized clickable controls in the foreground window; `open_folder` opens Desktop, Downloads, Documents, Pictures or Videos; `click` activates a named control (button, link, tab, checkbox, radio, menu item or switch) through UI Automation. A click always shows an **Allow once / Reject** card that you must click; the model cannot approve it. Accessible control names that look like secrets (passwords, tokens, emails) are filtered out, editable/password fields are excluded, and only native UI Automation patterns are used — never coordinate clicks or retries. Points are restricted to the foreground window; elevated (administrator) windows are blocked by Windows and reported clearly.
- **Notification controls (Android)** — Mute / End from the notification shade while a call runs.
- **Optional TTS plugin** — OpenCode chat replies can be spoken in the terminal, automatically muted during voice calls (Termux on Android; Windows System.Speech on Windows; macOS `say` on macOS).
- **Conversation continuity** — the visible transcript is stored on the device, restored after a reload/restart, and injected into new voice sessions after focus loss or a reconnect. A two-tap **Clear** button resets it.
- **Tappable links** — URLs in messages are clickable; local file paths get **View file** (shown inside the app) and **Open in app** buttons underneath (built-in `/view` route and Android default app for that file type), and labeled tool and Markdown links also show the full URL underneath as a second tap target.
- **Local bridge, cloud voice** — the bridge binds to `127.0.0.1` and provider keys stay in OpenCode's credential store; microphone audio and the latest transcript context are sent to the selected Gemini Live or GPT-Live voice model.

## User memory

`memory.md` at the project root stores durable local context about the user (name, location, preferences, and other details they share). The voice bridge reads it when creating each new voice session, and `~/.config/opencode/AGENTS.md` is linked to it so new OpenCode sessions load it as global instructions. The file is intentionally untracked and ignored by Git because it can contain personal details.

On Windows, the bridge reads `%LOCALAPPDATA%\my_voiceCode\memory.md`; the installer copies the repository's `memory.md` there when the state folder does not have one yet. If you move the file, update the `VOICE_MEMORY_FILE` setting for the bridge and recreate the `~/.config/opencode/AGENTS.md` symlink.

## Architecture

```text
┌──────────────────────────── Browser (PWA) ────────────────────────────┐
│ index.html / app.js / sw.js                                           │
│  • PCM16 mic → Google Live WebSocket (WSS)                            │
│  • receives PCM16 24 kHz audio + transcriptions                       │
│  • tool calls → POST /ask, /open-maps, /open-app, /open-url           │
└────────────────────────────────┬──────────────────────────────────────┘
                                 │ localhost:8787
┌────────────────────────────────▼──────────────────────────────────────┐
│ server.py — Python bridge (127.0.0.1 only)                            │
│  • POST /session  → opencode api …/voice/session (ephemeral token)    │
│  • POST /ask      → OpenCode prompt, followed in the background       │
│  • POST /permission → your answer to an OpenCode permission request   │
│  • POST /open-*   → Android intents / aapt2 launcher lookup           │
│  • GET  /view     → local file/folder viewer (Termux home only)       │
│  • /state, /call  → notification controls + TTS mute marker          │
└────────────────────────────────┬──────────────────────────────────────┘
                                 │ opencode CLI / local service
┌────────────────────────────────▼──────────────────────────────────────┐
│ OpenCode server + credentials → Google Gemini Live                    │
│ Active OpenCode session (project, files, previous chats)              │
└───────────────────────────────────────────────────────────────────────┘
```

With Gemini the browser talks to Google **directly** for audio; the bridge only mints a single-use ephemeral token through OpenCode. With GPT-Live the browser exchanges a WebRTC offer/answer through the bridge and OpenCode, using the app's local tool router for client delegation. No voice provider API key is stored in the web app.

## Requirements

- **Termux** on Android (developed on a Samsung S24 Ultra, Android 14, Termux 0.119).
- **OpenCode** installed and running.
- A **Google Gemini API key** connected in OpenCode (`/connect` → Google). The key lives in OpenCode's credential store.
- Termux packages:
  - `python` (bridge)
  - `curl` (health checks)
  - `aapt2` (finds app launcher activities for `open_app`)
  - `termux-api` (speech-to-text, TTS, notifications, `termux-open` for `open_file`)
- **Appear on top** allowed for Termux (Android Settings → Apps → Termux). Without it, Android silently stops Termux from opening files, folders or apps over the voice app.
- Optional:
  - **Termux:Boot** for auto-starting the bridge after reboot.
  - **Pillow** (`pkg install python-pillow`) only if you want to regenerate icons.

### Windows requirements

- **Windows 10 or 11**, Microsoft Edge or Google Chrome.
- **Python 3.9 or newer** from python.org (the Microsoft Store placeholder is skipped; you can point `VOICE_PYTHON` at a specific `python.exe`).
- **OpenCode** installed and running (the bridge uses `opencode.exe` directly, never the `.cmd` shim).
- A voice model available through OpenCode: Gemini Live if your OpenCode offers it, otherwise an allowed GPT-Live model (for example `gpt-live-1.1`). Check with `opencode api get /api/experimental/voice/models`.
- No administrator rights are needed.

### macOS requirements

- **macOS 12 or newer** (Apple silicon or Intel), Chrome, Edge or Safari.
- **Python 3.9 or newer** (from python.org, Homebrew, or the Xcode Command Line Tools). You can point `VOICE_PYTHON` at a specific `python3`.
- **OpenCode** installed (`~/.opencode/bin/opencode`, Homebrew, or anywhere on `PATH`; `VOICE_OPENCODE` overrides it).
- A voice model available through OpenCode, as for Windows.
- No administrator rights are needed.

## Quick start

### Windows

From the repository folder, either double-click `platforms\windows\install.cmd` or run it from a terminal:

```powershell
git clone https://github.com/rco-Tech/my_voiceCode.git
cd my_voiceCode
platforms\windows\install.cmd
```

The installer copies the app to `%LOCALAPPDATA%\Programs\my_voiceCode`, keeps private data (token, memory, log, chosen session) in `%LOCALAPPDATA%\my_voiceCode`, records the full path of a suitable Python, and adds:

- Start-menu shortcuts **my voiceCode** and **Uninstall my voiceCode**
- a sign-in shortcut that starts the bridge (`--no-startup` to skip)
- an optional desktop shortcut (`--desktop` / `--no-desktop`, otherwise you are asked)
- the app folder on your user `PATH` (`--no-path` to skip)
- an optional TTS plugin (`--tts`) that speaks replies through Windows System.Speech

On Windows an existing `opencode.jsonc` or `opencode.json` is kept and never duplicated; the example config is only created when neither exists.

Then:

1. Run `voice-web` from a new terminal (or open **my voiceCode** from the Start menu). It starts the bridge hidden, opens the paired PWA in your default browser and pairs it. `voice-web --pair` prints the link, `voice-web --start` starts the bridge only, and `voice-web --stop` / `voice-web-stop` stop it.
2. Click **Call**, allow the microphone, and talk.
3. Optional offline voice: run `whisper-setup` in a new terminal (or `powershell -ExecutionPolicy Bypass -File platforms\windows\scripts\whisper-setup.ps1`) to download the pinned whisper.cpp server and base model into `%LOCALAPPDATA%\my_voiceCode\whisper`; restart the bridge and click **Local voice**.
4. Install the PWA from Edge/Chrome (*Apps* → *Install this site as an app*) so it has its own window and icon.
5. Pick the OpenCode session from the list in the header when you have more than one project open.
6. Uninstall from the Start menu (**Uninstall my voiceCode**) or by running `uninstall.cmd` in the app folder; the uninstaller removes the app, state, shortcuts, the PATH entry and our TTS plugin (your own OpenCode config is left alone).

### macOS

From the repository folder:

```bash
git clone https://github.com/rco-Tech/my_voiceCode.git
cd my_voiceCode
platforms/macos/install.sh
```

The installer builds `~/Applications/my voiceCode.app`, copies the bridge and shared page inside it, puts `voice-web`, `voice-web-stop`, `tts-on` and `tts-off` wrappers in `~/.local/bin`, keeps private data (token, memory, log, chosen session) in `~/Library/Application Support/my_voiceCode`, records the Python path, builds the browser extension into the bundle, adds a LaunchAgent (`~/Library/LaunchAgents/com.rco-tech.myvoicecode.plist`) that starts the bridge at login, and adds `~/.local/bin` to `~/.zshrc` when needed. Options: `--tts`, `--no-startup`, `--no-path`, `--quiet`. See [`platforms/macos/README.md`](platforms/macos/README.md).

Then:

1. Run `voice-web` from a new terminal (or open **my voiceCode** in `~/Applications`). It starts the bridge hidden, opens the paired app in your default browser and pairs it. `voice-web --pair` prints the link, `voice-web --start` starts the bridge only, and `voice-web --stop` / `voice-web-stop` stop it.
2. Click **Call**, allow the microphone, and talk.
3. In Chrome or Edge choose *Install page as app* (Safari: *Add to Dock*) so it has its own window and icon.
4. Pick the OpenCode session from the list in the header when you have more than one project open.
5. Uninstall with `platforms/macos/uninstall.sh` (or `~/Applications/my voiceCode.app/Contents/Resources/bin/uninstall.sh`); it removes the app, state, helpers, LaunchAgent, PATH block and our TTS plugin, leaving your own OpenCode config alone.

### Local voice (Whisper)

The **Local voice** button in the app (next to **Test sound**) is a continuous local listening toggle. Click it once and it stays on — listening, transcribing each spoken command with [whisper.cpp](https://github.com/ggml-org/whisper.cpp), running it through the same local tool router as GPT-Live, speaking the reply, then listening again automatically — until you click **Stop local** (or **Clear**, or start a live call). Microphone capture is paused while it transcribes, works, or speaks its reply so it does not hear itself. Whisper's bracketed non-speech annotations (such as `[BLANK_AUDIO]`) are ignored and never sent to OpenCode. It does not open a Gemini/GPT-Live session, so local commands (desktop, media, opening apps/folders/files/URLs, browser tabs in the extension) work offline. Requests that need OpenCode still go to the selected OpenCode session through the local bridge (so online they can use a cloud model, and offline they can use a local model if OpenCode has one). Replies and errors are spoken with the browser's built-in `speechSynthesis` voices. Audio is sent only to the local Whisper endpoint and never leaves the PC for transcription.

- **Windows setup:** after installing, run `whisper-setup` (installed in the app folder on your `PATH`) or `powershell -ExecutionPolicy Bypass -File platforms\windows\scripts\whisper-setup.ps1`. It downloads the pinned whisper.cpp `whisper-server.exe`/DLLs and `ggml-base-q5_1.bin` (about 60 MB, SHA-256 verified) into `%LOCALAPPDATA%\my_voiceCode\whisper`. Restart the bridge, reload the page/extension, and click **Local voice** once — it stays active until you click **Stop local** (or **Clear**).
- **macOS / existing whisper.cpp server:** place `whisper-server` and a `ggml-*.bin` model in `~/Library/Application Support/my_voiceCode/whisper` (or set `VOICE_WHISPER_DIR`), or set `VOICE_WHISPER_URL` to a local `whisper.cpp` endpoint such as `http://127.0.0.1:8178/inference`. Optional: `VOICE_WHISPER_BIN`, `VOICE_WHISPER_MODEL`, `VOICE_WHISPER_LANGUAGE` (for example `en`). Only loopback URLs are accepted.
- **How it speaks:** the bridge exposes `GET /whisper` (status; `?warm=1` starts/warms the local server) and `POST /transcribe` (base64 16 kHz mono WAV). The managed server binds `127.0.0.1` on a random port with a random request path, starts lazily, and stops with the bridge.
- **Approvals:** local voice uses the same click/tap approval cards as a live call, including **Allow once** for desktop clicks; voice commands never approve actions.

### Edge / Chrome side panel extension

```powershell
python platforms\browser-extension\build.py
```

Open `edge://extensions` or `chrome://extensions`, enable **Developer mode**,
click **Load unpacked** and choose `platforms/browser-extension/dist` (the
Windows installer builds a copy into `%LOCALAPPDATA%\Programs\my_voiceCode\extension`
and the macOS installer builds one into
`~/Applications/my voiceCode.app/Contents/Resources/app/extension`).
Click the pinned **my voiceCode** toolbar icon to open the side panel. It pairs
itself from a paired browser tab's cookie, or paste the link from
`voice-web --pair`. `Alt+Shift+V` starts/ends a call, `Alt+Shift+M` toggles mute;
**↗** opens the app in its own window. Full details:
[`platforms/browser-extension/README.md`](platforms/browser-extension/README.md).

On a phone:

### Android (Termux)

```bash
git clone https://github.com/rco-Tech/my_voiceCode.git
cd my_voiceCode
./install.sh
```

`install.sh` copies the app to `~/.local/share/opencode-voice`, the helpers to `$PREFIX/bin`, and a Termux:Boot script. Use `./install.sh --tts` to also install the optional TTS plugin in `~/.config/opencode/plugins/`.

A static **GitHub Pages landing page** lives in [`docs/`](docs/index.html). It documents installation, split-screen, tools, and security, but the live voice app still runs locally from `voice-web`.

Then:

1. Connect Google in OpenCode (if not already):
   ```text
   /connect  →  Google  →  Gemini API key
   ```
2. (Recommended) Set up and verify a read-only agent — tested with **OpenCode v2.2.7** (V2 permission syntax):
   ```jsonc
   // ~/.config/opencode/opencode.json
   {
     "agents": {
       "voice-readonly": {
         "mode": "primary",
         "permissions": [
           { "action": "edit", "resource": "*", "effect": "deny" },
           { "action": "shell", "resource": "*", "effect": "deny" }
         ]
       }
     }
   }
   ```
   Reload the configuration, then **select `voice-readonly` in the target session itself** (changing `default_agent` does not change an existing session’s agent — start a new session or switch it). Confirm the PWA header target line shows that agent before your first call.
3. Start the voice bridge:
   ```bash
   voice-web
   ```
   It starts the server detached, opens `http://127.0.0.1:8787` and pairs that browser with the bridge. If you use the app in a different browser from your default one, run `voice-web --pair` and open the printed link there once.
4. Tap **Call**, allow the microphone, and talk.
5. **Install the PWA (my voiceCode)**: Chrome menu → *Install app* / *Add to Home screen*; Samsung Internet → *Add page to* → *Home screen*.
6. **Split screen** (Samsung): open my voiceCode, open Recents, tap the app icon → *Open in split screen view*, choose Maps/Samsung Internet. Save it as an **App pair** for one-tap launching.

## Voice tools

| Tool | What it does | Example |
| --- | --- | --- |
| `ask_opencode` | Sends a prompt to the active/latest OpenCode session, waits for the reply, returns it to the voice model; each request line links to its OpenCode chat | “Ask OpenCode what project I’m working on.” |
| `open_maps` | Sends a Google Maps driving route to a destination | “Open Google Maps and drive me to Birmingham New Street station.” |
| `open_url` | Opens an http(s) link in the browser | “Open the BBC website.” |
| `open_file` | Opens a local file in the default Android app for its file type, or a folder in a file manager | “Open README.md in the default app.” |
| `open_app` | Launches an installed app by name or package | “Open Amazon.” / “Open com.spotify.music.” |
| `media` | Windows only: controls playback in apps with media sessions (play, pause, toggle, next, previous, status) | “Pause the music.” / “Next track.” / “What’s playing on Spotify?” |
| `desktop` | Windows only: reports the active window or open windows, lists clickable controls, opens common folders, and activates a named control after an Allow once click | “What’s on screen?” / “Click Save.” / “Open downloads.” |

- Maps uses a route URL with `origin=Current+Location` and `dir_action=navigate`; if Maps shows a **route preview**, tap **Start**.
- App launching resolves the launcher activity from the APK with `aapt2` and caches it in `launcher-cache.json` (ignored by git).
- Tool calls appear as **TOOL** lines in the transcript with links. Each **OpenCode ←** request links to `opencode://session/<id>` (the private Voice assistant chat handling that command), with **Open OpenCode chat** underneath to open it in the OpenCode desktop app.

On **Windows**: `open_url` and `open_maps` open in your default browser. `open_app` matches names from the Start-menu app list (desktop and Store apps; uninstallers are skipped and several matches are read back so Gemini can ask which one). Folder names such as “Downloads” or “Documents”, and “Windows Settings”, open directly. `media` uses Windows System Media Transport Controls, so it works with any app that publishes a media session (Spotify, browsers, media players) without additional credentials. `desktop` uses UI Automation on the foreground window (PowerShell helper with a constant script and JSON over stdin, adapted from OpenSky; see `THIRD_PARTY_NOTICES.md`) and only activates controls through native patterns after a click approval; controls were verified against the same window and control before activation, with no coordinate fallback and no retry. Standard-privilege apps cannot control elevated windows. `open_file` opens text/code in an editor (Notepad by default, configurable with `VOICE_EDITOR`), common documents/images/audio/video in their default app, and everything else only in Explorer; it never runs `.bat`, `.exe`, `.ps1` or other files. The viewer and tool paths are limited to your home folder and the folder of the current OpenCode session; network and device paths (`\\server\…`, `\\?\…`) and names containing `:` are refused before Windows touches them. The app's own files live in `%LOCALAPPDATA%\Programs\my_voiceCode`, private state in `%LOCALAPPDATA%\my_voiceCode`.

On **macOS**: `open_url` and `open_maps` open in your default browser. `open_app` scans `/Applications`, `~/Applications`, `/System/Applications` and `CoreServices` (one folder deep for Utilities or vendor folders), caches the list and refreshes on a miss; several matches are read back so the assistant can ask which one. `open_file` opens text/code in TextEdit (or `VOICE_EDITOR`, for example `code -n`), documents/images/audio/video in their default app, folders in Finder, and everything else — including `.app`, `.command`, `.pkg`, `.dmg`, `.scpt` and type-less executables — only in Finder, never by running it. Allowed paths are your home folder and the current session folder. The app lives in `~/Applications/my voiceCode.app`, private state in `~/Library/Application Support/my_voiceCode`.

### Android limitations

- Android blocks background apps (Termux) from launching activities, so the automatic app/route launch may need the **tool link tap** in the transcript. The page also pre-opens a helper tab to improve automatic launches.
- Chrome may open external links as a **Custom Tab sheet** rather than a tab in the split pane; Samsung Internet handles tabs more predictably. Pair the PWA with Samsung Internet in split screen.
- The voice UI cannot tap/scroll **inside** other apps without an AccessibilityService; `open_app` opens the app’s launcher screen.

## Transcript and continuity

The page stores the visible transcript in `localStorage` (last 120 lines) and restores it after a reload or PWA restart. Gemini sessions resume with their memory intact after focus loss or a dropped connection; when resuming is not possible, or on GPT-Live and new calls, the app sends the latest ~12,000 characters as conversation history.

- **Clear** in the header (tap twice) removes the stored transcript and ends an active call, so the next call starts fresh.
- A full page reload keeps the transcript; Clear starts a new one.
- Very long conversations replay only the most recent lines.
- Text from tools is marked as a record, so Gemini does not mistake it for something you said.

## Audio

- Use the in-page **volume slider**. It uses a perceptual curve: 5% ≈ −26 dB (gain 0.05), 50% = 5× (the default), 100% = 10×. It controls voice playback directly and is remembered.
- Hardware volume keys control Android streams; the call stream can be low and Termux cannot change it. Use the **Test sound** button and raise the volume while it plays.
- In split-screen/reconnects, Chrome may pause mic capture after a tab switch; the page shows **Paused — tap the page or Call to resume** and auto-resumes when visible.

## Notification controls

While a call is active the bridge posts an ongoing notification:

- **Mute** / **End call** buttons. Mute stays on if the call reconnects.
- Closing the app ends the call. If Android kills it without warning, the bridge clears the notification and lets spoken replies resume after about 2½ minutes.
- The page polls `/state` and applies the action; ending from the notification also stops auto-reconnect.

## Optional TTS in OpenCode chat

`./install.sh --tts` copies `platforms/android/opencode/plugins/tts.ts` to `~/.config/opencode/plugins/tts.ts`. It speaks final assistant replies in the terminal via `termux-tts-speak`:

```bash
tts-on    # spoken replies ON
tts-off   # spoken replies OFF
```

During a voice call the page creates `~/.config/opencode/voice-call`, and the TTS plugin skips speaking to avoid double audio. Logs: `~/.config/opencode/tts.log`.

On Windows (`install.cmd --tts`) the plugin speaks through Windows System.Speech; on macOS (`platforms/macos/install.sh --tts`) it uses `/usr/bin/say`; both provide `tts-on` and `tts-off` helper commands and the same `tts.ts` plugin path.

Reload OpenCode plugins after installing: `/reload` in the TUI, or:

```bash
opencode api post /api/location/reload
```

## Configuration

- **Chat model**: `ask_opencode` and the `voice` helper use the model of the OpenCode session they talk to, so change it there. `model` in `~/.config/opencode/opencode.json` sets the default for new sessions. `VOICE_MODEL` overrides it for the `voice` helper only.
- **Port**: run `VOICE_PORT=8790 voice-web` to change it (default `8787`). The choice is remembered, including after a reboot.
- **App names**: extend `APP_MAP` in `shared/bridge/server.py` with `"name": "package"` entries.
- **Maps destination**: give a full street address or a specific place name; “Hilton, London” is ambiguous and may show a search card.

## Auto-start

- **Termux:Boot**: `install.sh` places `~/.termux/boot/voice-web.sh`; open the Termux:Boot app once to enable it.
- Or run `voice-web` once after boot. `voice-web-stop` stops the bridge and releases the wake lock.
- **Windows**: sign-in shortcut `my voiceCode bridge` runs `voice-web --start` (`--no-startup` skips it).
- **macOS**: LaunchAgent `com.rco-tech.myvoicecode.plist` runs `voice-web --start` at login (`--no-startup` skips/removes it). If macOS asks to allow background items, approve **my voiceCode** in System Settings → General → Login Items.

## Security & privacy

- The bridge binds to **127.0.0.1**; it is not reachable from other devices.
- **Pairing:** other apps on the phone can also reach `127.0.0.1`, so the bridge only answers paired browsers. `voice-web` pairs the browser it opens using a random token in `~/.local/share/opencode-voice/bridge-token`, which the browser keeps as an `HttpOnly`, `SameSite=Strict` cookie. Keep the token and pairing link private. To unpair every browser, delete `bridge-token` and run `voice-web` again. Requests from other websites or hostnames are refused.
- **User memory:** if `memory.md` exists, up to 6,000 characters of it are sent to the voice model with each new session. On macOS the installer copies a repository `memory.md` into `~/Library/Application Support/my_voiceCode` when the state folder has none yet.
- The local `/view` route renders files and folder listings only inside the Termux home folder (paths are resolved and checked, previews are capped at 2 MB, and HTML is escaped). Its **Open in default app** button and `POST /open-file` hand validated files to `termux-open` with the appropriate MIME type.
- **Cloud voice:** microphone audio is sent to the selected voice model (Google Gemini Live, or GPT-Live through OpenCode). On every new session/reconnect, the latest ~12,000 characters of the visible transcript may also be sent as conversation history. Clear in the header starts a new transcript.
- **Local voice (Whisper):** audio for the **Local voice** button goes only to the local `whisper-server` (managed in `%LOCALAPPDATA%\my_voiceCode\whisper` or an external loopback endpoint); the transcript then follows the same rules as typed/live local tools. `VOICE_WHISPER_URL` is restricted to loopback addresses, and the managed server uses a random request path and is stopped when the bridge exits.
- Voice provider keys stay in OpenCode's credential store; for Gemini the bridge requests **single-use ephemeral tokens** for each call, and for GPT-Live it brokers the WebRTC session through OpenCode without exposing credentials to the page. No API keys, tokens, logs, PIDs, or caches are committed (`.gitignore`).
- `ask_opencode` sends prompts to your **sole running** OpenCode session, or the **latest** one if there is no single active session. It can edit files or run tools under your OpenCode permissions; the voice assistant is *instructed* to confirm destructive changes — see [Permissions](#permissions).
- The helper tab and page only talk to localhost and the selected voice transport; extension origin requests require the pairing token header.

## Permissions

### Approving from the app

If an OpenCode rule is set to `ask`, the request appears in the app with the full command or file and two buttons: **Allow once** and **Reject**. Only a tap can approve it; Gemini cannot. Requests appear for tasks you started by voice, including their subagents.

### What the confirmation does — and does not — do

The voice assistant is told to repeat a request and ask you to confirm before OpenCode makes destructive changes. That is a **model instruction, not a security boundary**: if the model still calls `ask_opencode`, OpenCode will evaluate the request under the target agent's permission rules.

### Safe first try (prompt only)

This is a helpful first prompt, but it is **not enforcement**:

> “Ask OpenCode to summarize this repository without changing anything.”

For a hard boundary, define a read-only agent and select it for the session the voice bridge targets:

```jsonc
// ~/.config/opencode/opencode.json
{
  "agents": {
    "voice-readonly": {
      "description": "Read-only voice companion",
      "mode": "primary",
      "permissions": [
        { "action": "edit", "resource": "*", "effect": "deny" },
        { "action": "shell", "resource": "*", "effect": "deny" }
      ]
    }
  }
}
```

Do not rely on the built-in **Plan** agent alone for a hard shell boundary; explicitly deny both `edit` and `shell` as above, then reload OpenCode configuration.

Tested with **OpenCode v2.2.7** using V2 permission syntax (`agents.<name>.permissions[]` with `action`/`resource`/`effect`). V1 syntax differs, so on other versions re-check the agent definition after upgrading.

**Selection check:** changing `default_agent` does not replace the agent already stored on an existing session. Select `voice-readonly` in the target session (or start a new session with it), then confirm the PWA header target line shows that agent before speaking.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| PWA can’t reach the server | Run `voice-web` in Termux; check `~/.local/share/opencode-voice/server.log`. |
| “Not paired” | Run `voice-web`, or `voice-web --pair` and open the link in the browser you use for the app. |
| “The session's agent changed” | Nothing was sent. Check the header, then ask again. |
| “Gemini did not finish setup” | Check network; retry Call. The ephemeral token expires 60 s after creation. |
| “Microphone paused” | Tap the page or Call; Chrome pauses mic after tab switches. |
| Maps opens a place card / no route | Use a full address; tap the route link; press Start if a preview appears. |
| “Android did not let Termux open another app” | In Android Settings, open Apps → Termux → **Appear on top** and turn it on. |
| A Termux folder opens at the home folder | Android’s Files app can only be pointed at Termux’s home folder; go on from there. Shared folders such as Downloads open directly. |
| App doesn’t open | Install `aapt2`; ensure the app is in `APP_MAP` or pass its package name. |
| No audio | Use the volume slider/Test sound; raise the active Android stream. |
| Links open in a Chrome sheet | Use Samsung Internet in the split pane, or tap the pill link. |
| Lost history after focus loss | The transcript persists in `localStorage` and is replayed on reconnect; the header **Clear** resets it. |
| Replies switch language | The system instruction requires English; reload the page after updating. |
| OpenCode 502 in `ask_opencode` | The bridge uses the prompt+wait API; check the OpenCode service with `opencode service status`. |
| Windows: bridge doesn’t start | Read `%LOCALAPPDATA%\my_voiceCode\server.log`; re-run `install.cmd` if Python moved or was removed. |
| Windows: “Found only the OpenCode command shim” | The bridge needs `opencode.exe`, not `opencode.cmd`. Install OpenCode for Windows or set `VOICE_OPENCODE` to the full path of `opencode.exe`. |
| Windows: app won’t open a file | Only the home folder and the current session’s folder are allowed. Some types are only shown in Explorer by design. |
| Windows: voice says it can’t find an app | Use its Start-menu name, or answer which of the several matches it asks about. |
| Windows: `desktop` says it can’t find a control | Switch to the target app first, make sure the control is visible and named, or ask for a `snapshot` of the window. Custom-drawn apps may expose few UI Automation controls. |
| Windows: `desktop` says the target changed / can’t focus | Keep the target window open and click **Allow once** promptly. If the control or foreground window changes before approval, nothing is clicked; switch back and ask again. Elevated windows cannot be controlled from a standard-privilege app. |
| Local voice says Whisper is not installed | Run `whisper-setup` (Windows) or put `whisper-server` + a `ggml-*.bin` model in the state `whisper` folder; or set `VOICE_WHISPER_URL` to a local whisper.cpp `/inference` endpoint. Restart the bridge afterwards. |
| Local voice hears nothing / misses commands | Bring the microphone close, wait for “Listening (local)…”, and speak clearly; each command ends after about one second of silence and it listens again after replying. It stays on until you click **Stop local** again. Try `VOICE_WHISPER_MODEL` with a larger model or set `VOICE_WHISPER_LANGUAGE=en`. |
| The assistant mishears you or replies in another language | Check the **Mic** dropdown and pick the microphone you actually speak into (for example the headset rather than a monitor/webcam mic). During a call the pill shows `Mic N%` — if it stays at 0%, fix the Windows input device or unmute the headset. |
| The **Mic** dropdown is missing | It appears after a device has been granted microphone permission; click **Call** once (or allow the microphone) and then choose the input device. |
| macOS: `voice-web: command not found` | Open a new terminal (or run `source ~/.zshrc`) to pick up `~/.local/bin`, or run `~/Applications/my voiceCode.app/Contents/Resources/bin/voice-web`. |
| macOS: installer says no suitable Python | Install Python from python.org or run `brew install python`; or run the installer with `VOICE_PYTHON=/path/to/python3`. The `/usr/bin/python3` stub is skipped until Command Line Tools are installed. |
| macOS: “OpenCode was not found” | Install OpenCode (`~/.opencode/bin/opencode`, Homebrew, or on `PATH`), or run the installer/bridge with `VOICE_OPENCODE=/full/path/to/opencode`. |
| macOS: bridge doesn’t start | Read `~/Library/Application Support/my_voiceCode/server.log`; re-run `platforms/macos/install.sh` if Python moved or was removed. |
| macOS: app won’t open a file | Only the home folder and the current session’s folder are allowed. `.app` bundles, `.command`, `.pkg` and other non-document types are only shown in Finder by design. |
| macOS: app doesn’t start at login | Approve **my voiceCode** in System Settings → General → Login Items, then run `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.rco-tech.myvoicecode.plist` or just run `voice-web`. |
| “Unsupported voice model: gemini-3.8-live” | Android needs OpenCode to offer a Gemini Live model (`opencode api get /api/experimental/voice/models`). A stored Gemini key is not enough when the OpenCode account/workspace policy denies `provider.use` for `google` (only `opencode`/`opencode-go` allowed); allow Google in OpenCode or use a workspace without that restriction. On Windows, macOS and the extension the app automatically tries an available GPT-Live model instead. |

## Project layout

```text
my_voiceCode/
├── shared/                      # code every platform uses
│   ├── web/                     # the PWA: index.html, app.js, mic-worklet.js,
│   │                            #   sw.js, manifest.webmanifest, icons/
│   ├── bridge/                  # server.py (127.0.0.1:8787), runner.py, whisper.py
│   └── opencode/opencode.json.example
├── platforms/                   # what differs per operating system
│   ├── android/                 # Termux install.sh, scripts/, OpenCode TTS plugin
│   ├── windows/                 # install.cmd/ps1, uninstall, voice-web commands,
│   │                            #   bridge_platform.py, OpenCode TTS plugin
│   ├── macos/                   # install.sh, uninstall.sh, app bundle files,
│   │                            #   voice-web commands, bridge_platform.py, TTS plugin
│   ├── browser-extension/       # Edge/Chrome side panel (MV3): manifest,
│   │                            #   background worker, boot/pairing, build.py
│   └── linux/                   # planned
├── docs/                        # GitHub Pages landing page (must stay at the root)
├── tests/                       # bridge and app tests
├── install.sh                   # Android entry point (runs platforms/android/install.sh)
├── WINDOWS-DESKTOP-PLAN.md      # plan for the desktop versions
├── LICENSE
└── README.md
```

## GitHub Pages landing page

`docs/` contains a self-contained static landing page (no build step). Publish it with GitHub Pages:

1. Push `main` to GitHub.
2. Open the repository → **Settings** → **Pages**.
3. Under **Build and deployment**, set **Source** to **Deploy from a branch**.
4. Set **Branch** to `main` and **Folder** to `/docs`, then click **Save**.
5. Wait 1–2 minutes for the first deployment.
6. Open **https://rco-tech.github.io/my_voiceCode/**.

`docs/.nojekyll` disables Jekyll processing so the files are served as-is. The landing page is documentation only — the live PWA still runs at `http://127.0.0.1:8787` because it needs the local bridge.

## Development

```bash
# syntax checks (GitHub runs these and the tests for every pull request)
python -m py_compile shared/bridge/server.py shared/bridge/runner.py shared/bridge/whisper.py platforms/android/bridge_platform.py platforms/windows/bridge_platform.py platforms/macos/bridge_platform.py
node --check shared/web/app.js

# tests (no OpenCode, Gemini or Android needed; the Windows/macOS installer tests
# run on their own OS only and use a throwaway profile/home)
python -m unittest discover -s tests
node tests/app.test.mjs
node tests/extension.test.mjs

# run from the repo on an alternate port
VOICE_PORT=8788 python shared/bridge/server.py

# Windows PowerShell:
$env:VOICE_PORT = 8788
python shared\bridge\server.py
```

The PWA is served at `http://127.0.0.1:8788`. Started from a terminal, the server prints a link that pairs your browser.

## License

MIT © 2026 rco-Tech

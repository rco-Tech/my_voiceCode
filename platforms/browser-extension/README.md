# Browser extension (Edge / Chrome side panel)

The same voice assistant as a Chromium Manifest V3 extension. It lives in the
browser **side panel**, stays open while you switch tabs or windows, and talks
to the local my voiceCode bridge on `127.0.0.1` — Android and Windows use the
same bridge.

<p align="center">
  <img src="../../shared/web/icons/icon-192.png" width="80" alt="my voiceCode icon" />
</p>

## Build

The extension bundles the shared web page/client (`shared/web/`). Build it into
an unpacked folder with Python (no third-party packages):

```powershell
python platforms\browser-extension\build.py
```

On Windows the installer (`platforms\windows\install.cmd`) builds it into
`%LOCALAPPDATA%\Programs\my_voiceCode\extension`; on macOS `platforms/macos/install.sh`
builds it into `~/Applications/my voiceCode.app/Contents/Resources/app/extension`.
The generated `dist/` folder is ignored by Git.

## Load it (once)

1. Make sure the bridge is running (`voice-web`, or open **my voiceCode** from
   the Windows Start menu).
2. Open `edge://extensions` (or `chrome://extensions`) and turn on **Developer
   mode**.
3. Click **Load unpacked** and choose `platforms/browser-extension/dist` (or the
   installed `extension` folder on Windows).
4. Pin **my voiceCode** to the toolbar.

## Pair it

Click the toolbar button to open the side panel.

- **If you already paired my voiceCode in this browser profile** (for example
  from the Start-menu app), the extension reads that browser's pairing cookie
  and pairs itself automatically.
- **Otherwise** run `voice-web --pair` in a terminal, copy the
  `http://127.0.0.1:8787/#pair=...` link, paste it into the side panel and
  press **Pair**. A raw token also works.
- The pairing token is kept in `chrome.storage.local` (not in a cookie, because
  `chrome-extension://` pages are cross-site). Every bridge request sends it as
  `X-Voice-Token`.
- Use the **⚙** button in the side panel header to pair again or switch to a
  bridge on another port (paste a link containing that port).

## Control

- **Version badge** — the side panel header shows the extension version next to
  **my voiceCode** (for example `v53`). It comes from the manifest version, so
  if it doesn't change after updating the extension, reload it at
  `edge://extensions`.
- **Toolbar icon** — opens the side panel (Chrome/Edge side panel behavior).
- **↗** in the header — opens the app in its own popup window, independent of
  the original browser window.
- **Keyboard shortcuts** — `Alt+Shift+V` starts/ends a call, `Alt+Shift+M`
  mutes/unmutes. Change them at `edge://extensions/shortcuts` or
  `chrome://extensions/shortcuts`. If the side panel is closed, the shortcut
  opens it and delivers the command.
- **Toolbar badge** — shows live state: `ON` listening, `…` speaking/working,
  `M` muted, `II` paused, `!` error.
- **Voice control of the browser** — the extension adds a `browser` tool to the
  voice session:
  - “List my open tabs” / “Switch to the OpenCode docs tab”
  - “Open example.com” / “Search for the weather”
  - “Reload this tab”, “Go back”, “Close this tab”
- **Microphone picker** — the **Mic** dropdown in the app lists input devices (after permission is granted) and switches microphones during a call or before **Local voice**. The call pill shows the live input level; if it stays at `Mic 0%`, choose another microphone or check Windows/headset mute.
- **Local voice (Whisper)** — the **Local voice** button stays active as a continuous
  listening toggle until you click **Stop local** again: it transcribes each spoken
  command locally (audio never leaves the PC for transcription), runs it through the same
  local tool router (including the `desktop` and `media` tools), speaks the result with
  browser speech synthesis, then listens again automatically. It works offline for local
  tools; OpenCode requests still go through the bridge.
- **Media playback** — on Windows, **“Pause the music”**, **“Next track”**,
  **“Previous track”**, **“Play music on Spotify”**, or **“What’s playing?”**
  control Spotify or browser media through Windows System Media Transport
  Controls.
- **Voice links** — `open_url` and `open_maps` open a new tab in the same
  browser window instead of launching the OS default browser, so the side panel
  stays visible beside them. File links open in the built-in viewer inside the
  side panel.
- **Microphone permission** — Chromium does not show a microphone prompt inside
  the side panel, so the first **Call** opens a small tab with an **Allow
  microphone** button. Click it, choose **Allow** in the browser prompt, and the
  tab closes while the call resumes automatically in the side panel. The
  permission is remembered for the extension.

## Voice engines

The extension runs on the same bridge as Windows: it prefers Gemini Live when
OpenCode lists `gemini-3.8-live` as available, and otherwise uses an available
allowed GPT-Live model (`gpt-live-1.1`) over WebRTC. GPT-Live does the spoken
conversation and delegates actions back to the app, which runs the same map,
URL, file, app, browser-tab and OpenCode tools. Android is unchanged and keeps
using Gemini.

## Security

- The bridge still binds only to `127.0.0.1` and checks the loopback `Host`.
- Extension requests are allowed only for `chrome-extension://` (and similar
  extension) origins with the pairing token. CORS headers and `OPTIONS`
  preflight are returned only to extension origins, never to websites.
- The extension has no content scripts and does not read or change pages; the
  only host permissions are `http://127.0.0.1/*` and `http://localhost/*`.
- Tab control uses the `tabs` permission and only accepts http(s) URLs.

## Limits

- Chromium Manifest V3 (Chrome/Edge 116+). Firefox's sidebar model is not
  implemented yet.
- The side panel belongs to one browser window; closing that side panel, its
  browser window, or the browser ends an active call (transcript and settings
  persist, so reopening resumes the conversation context on the next call). Use
  **↗** to keep the app in its own window instead of the side panel.
- The extension needs the extended bridge auth (`X-Voice-Token`). Update the
  Windows app with `platforms\windows\install.cmd` or pull the repo and restart
  the bridge.
- Voice calls need OpenCode to offer a usable voice model (`opencode api get
  /api/experimental/voice/models`): Gemini Live when allowed, otherwise
  GPT-Live (`gpt-live-1.1`). If neither is available, OpenCode's workspace
  provider policy is blocking both.

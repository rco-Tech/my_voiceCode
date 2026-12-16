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

On Windows the installer (`platforms\windows\install.cmd`) also builds it into
`%LOCALAPPDATA%\Programs\my_voiceCode\extension` automatically. The generated
`dist/` folder is ignored by Git.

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
- **Voice links** — `open_url` and `open_maps` open a new tab in the same
  browser window instead of launching the OS default browser, so the side panel
  stays visible beside them. File links open in the built-in viewer inside the
  side panel.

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
- Voice calls still depend on OpenCode offering a Gemini Live voice model
  (`/api/experimental/voice/models`); the extension does not change that.

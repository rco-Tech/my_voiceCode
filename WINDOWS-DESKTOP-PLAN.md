# Plan: my_voiceCode for Windows (later macOS/Linux)

> Status: **Phase 0** (correct bridge on Windows) and **Phase 1** (installer and
> daily use) are implemented. Revised 2026-12-16 after checking the first draft
> against the code and against OpenCode 2.5.1 on the Windows 11 PC.
> **Phase 2** (tray and global push-to-talk) is deferred until Phase 1 has been
> used for a while; Phase 3 extras remain optional. Decisions: see
> [Decisions](#decisions).
> A Chromium side-panel extension was added separately in
> [`platforms/browser-extension/`](platforms/browser-extension/README.md).
> Because the OpenCode workspace policy on this PC blocks Gemini, Windows and
> the extension now fall back to an allowed GPT-Live model (`gpt-live-1.1`)
> over WebRTC with client delegation handled by the app's tool router; the
> side panel also opens a one-click microphone permission tab. Android still
> uses Gemini.

## Goal

The same voice assistant on a Windows PC, with Android behaviour unchanged.

**Done for v1 means:** on a Windows PC you can start the bridge without a
terminal, pair once, see the right OpenCode session in the header, hold a call,
have `ask_opencode` answer and ask for approval, and open links, files and apps
by voice, with no weaker security than on Android.

**Not in v1:** macOS, Linux, OpenCode running inside WSL, code signing,
auto-update.

## Approach

The app is a web page plus a small local Python bridge, not a native Android app.

```text
Page (index.html, app.js)  ── audio ──►  Google Gemini Live (direct)
  │  http://127.0.0.1:8787
server.py                  ── opencode api … ──►  OpenCode background service
  └─ opens links, files, apps; notifications      (Android-only today)
```

Calls, audio, transcript, approvals, pairing and task following are plain browser
and Python code and carry over. The work is in five places: how the bridge runs
OpenCode, where it keeps its files, how it opens things, the wording (much of it
says "Android", "phone" or "Termux"), and packaging.

Order: **make the bridge correct on Windows → make it installable → wrap it in a
desktop shell.** Each phase is usable on its own.

## Folder layout

```text
shared/                      code every platform uses
  web/                       the page: index.html, app.js, mic-worklet.js, sw.js,
                             manifest.webmanifest, icons/
  bridge/server.py           the local bridge (still calls Android tools, see 0.4)
  opencode/                  OpenCode config example, the same on every platform
platforms/
  android/                   Termux install and helper scripts, OpenCode TTS plugin
  windows/                   planned: installer, Windows bridge module, desktop shell
  linux/                     planned
  macos/                     planned
docs/                        GitHub Pages landing page (must stay at the root)
tests/                       bridge and app tests for the shared code
install.sh                   Android entry point, runs platforms/android/install.sh
```

Anything that names an OS tool, a system path or an installer belongs under
`platforms/`. Shared code must not depend on which platform it runs on. Step 0.4
moves the Android calls out of `shared/bridge/server.py` to make that true.

## What was checked

Checked on the dev PC with Python 3.14 and OpenCode 2.5.1.

| Question | Result | Effect on the plan |
| --- | --- | --- |
| Does OpenCode 2.5.1 still have the endpoints we use? | Yes, all of them, including `voice/session`, `…/wait` and permission replies (compared with its `/openapi.json`; no prompt, reply or token request was sent) | The API risk is mostly gone |
| Do today's tests pass on Windows? | Yes: 26 bridge tests (1 skipped) and 35 app tests | Windows CI can be switched on first |
| Does the bridge work on Windows as it is? | No. `run_cmd(["opencode", …])` fails with "file not found". The tests miss this because they fake `run_cmd` | First thing to fix |
| Can we run `opencode.cmd` instead, or use `shell=True`? | **No, it is unsafe.** A request containing `" & echo X` ran `echo` as a command, `%USERNAME%` was expanded, and 9,000 characters was too long | Run the real `opencode.exe` |
| Does `run_cmd` read OpenCode's output correctly? | No. It decodes as cp1252, so a curly quote can lose the whole reply | Set UTF-8 |
| Do timeouts work? | Not through a `.cmd`: a 1 s timeout returned after 6 s | Stop the whole process tree |
| Can two bridges share a port? | Yes, the second one starts without an error | Claim the port exclusively |
| Where is OpenCode's config? | `~\.config\opencode`, as on Android. This PC uses `opencode.jsonc`, not `.json` | Marker files can stay where they are |
| Is a project normally inside the home folder? | No. This repo is in `C:\Projects`, so the viewer would refuse all of it | Change the allowed folders |
| Is the pairing token private next to `server.py`? | No. Any signed-in user of the PC can change files in `C:\Projects\…` | Move private files to `%LOCALAPPDATA%` |
| Can Gemini be used on this PC yet? | No. A Gemini key is stored, but the OpenCode workspace policy denies `provider.use` except for `opencode`/`opencode-go`, so the Gemini Live models never become available | **Resolved for Windows/extension:** fall back to the allowed `gpt-live-1.1` WebRTC model from `/api/experimental/voice/models`; allow Google in OpenCode to use Gemini on Android or when available |

## Phase 0: a correct bridge on Windows

Small pull requests, in this order. All of them keep the Android tests green.

### 0.1 Windows CI

Add `windows-latest` to `.github/workflows/test.yml` for the Python and Node tests
(keep the shell-script checks on Ubuntu). This records today's behaviour before
anything moves.

### 0.2 Run OpenCode safely

- Find `opencode.exe`: a `VOICE_OPENCODE` setting, then `PATH`, then the npm
  install's `node_modules\@opencode\cli\bin\opencode.exe`. If only a `.cmd` is
  found, stop with a clear message. Never go through `cmd.exe`.
- In `run_cmd`: UTF-8 with replacement of bad bytes, no console window
  (`CREATE_NO_WINDOW`, otherwise every target check can flash one), and
  `taskkill /T /F` on timeout. `CREATE_NEW_PROCESS_GROUP` is not a substitute for
  `killpg`; it does not stop child processes.
- Windows limits a command line to 32,767 characters. A new call needs about
  11,000 with a full `memory.md`, so it fits. A very long request might not:
  report "too long, nothing was sent" instead of a raw Windows error.
- Test with a real child process, not only the fake: quotes, `&`, `%`, newlines,
  non-English text, and a timeout.

Keep using the command-line tool for now. Each lookup takes 0.2–0.3 s here, which
is fine every 30 seconds. Talking HTTP to OpenCode directly would be faster, and
its `/api/event` stream could replace permission polling, but it needs the
service's password, which we only found in an internal file. Treat that as a later
improvement. If we do it, use the **running background service**: a separate
`opencode serve` would probably not know which of your sessions are running.

### 0.3 Separate private files from program files

- Keep `bridge-token`, `memory.md`, the app cache, port, pid and log in a state
  folder: `%LOCALAPPDATA%\my_voiceCode` on Windows, the current folder on Android.
  A packaged `.exe` needs this too, because its program folder can be temporary.
- Claim the port with `SO_EXCLUSIVEADDRUSE` on Windows, so a second bridge fails
  clearly and no other program can share the port.
- Work without a console. Under `pythonw`, `sys.stdout` and `sys.stderr` are
  `None`, so `main()` and request logging would crash. Open the log file instead.

### 0.4 Platform layer and wording

- Move the Android actions into `platforms/android/` unchanged and put the Windows
  ones in `platforms/windows/`,
  both offering `open_url`, `open_maps`, `open_app`, `open_file`, `open_folder`
  and `notify_call`. Choose Windows on `sys.platform == "win32"` and Android
  otherwise. On Windows `notify_call` does nothing until Phase 2; the page has its
  own Mute and End, and the `voice-call` marker file works as it does today.
- Give each platform its own wording. Gemini is currently told it is on "the
  user's Android phone" and to pass Android package names, in the system prompt
  and four tool descriptions. "In Termux, run: voice-web" and "Opened in Chrome"
  appear in both `server.py` and `app.js`.
- `platforms/android/install.sh` copies files by name, so **add the new files there** or the next
  Android update breaks. Add them to the CI syntax check as well.

### 0.5 Opening things, with Windows rules

| Tool | Windows behaviour |
| --- | --- |
| `open_url`, `open_maps` | Default browser, http(s) only |
| `open_app` | Names and IDs from `Get-StartApps` (222 apps in 1 s here, desktop and Store apps together), cached. Start with `explorer.exe shell:AppsFolder\<id>`. Skip uninstallers. If several apps match, return the names and let Gemini ask. Never accept a path or arguments |
| `open_file` | Text and code in an editor (configurable, default Notepad). A fixed list of document, image, audio and video types in their default app. **Everything else is only shown in Explorer** |
| Folders | Explorer. Ignore its exit code, which is not reliable |

The `open_file` rule matters. On Android, opening a file shows it. On Windows,
`os.startfile` **runs** `.bat`, `.exe`, `.lnk` and often `.js` or `.py`, so the
first draft would have let a voice request run any script in an allowed folder.

Path rules, checked before the disk is touched:

- Refuse network and device paths (`\\server\…`, `\\?\…`, `\\.\…`) and file names
  containing `:`. Today the path is resolved *before* the home-folder check, so a
  network path can make Windows contact, and sign in to, another computer.
- Allow the home folder and the folder of the session shown in the header. Never
  treat a whole drive as a project folder.
- Serve `/icons/` only for plain names. It works without pairing, and a name such
  as `D:x.png` currently points outside the icons folder.

### 0.6 Page changes

`/health` also returns the platform. On Windows, `app.js` then:

- does not open the helper tab when a call starts, since it would cover the app;
- does not treat "the page is still visible" as a failed launch;
- opens links through the bridge first, not a pop-up;
- shows only the folder name in the header (it splits on `/` only, so Windows
  paths appear in full);
- recognises `C:\…`, `C:/…` and `src\lib\a.ts` as files, plus paths with spaces
  when they are in backticks. None of these work today.

Raise the version in `index.html` so installed copies pick up the new page.

**Phase 0 is done when**, started with `python server.py` and opened in Edge or
Chrome:

- [ ] the header shows the right session, and a 20-minute call works, including a
      reconnect;
- [ ] a request containing quotes, `&`, `%` and an emoji reaches OpenCode intact;
- [ ] a task over 15 s reports back, and Allow and Reject both work;
- [ ] links, a PDF, a source file, a folder, a desktop app and a Store app open,
      and a `.bat` file is only shown in Explorer;
- [ ] a network path, a file outside the allowed folders and an unpaired browser
      are refused;
- [ ] the Android version has been reinstalled on the phone and passes a short
      call, `open_app` and `open_file` check.

## Phase 1: install and daily use

- **Installer** in `platforms/windows/`: copies the app, records the full path of a
  suitable Python (this PC has four, one of them the Microsoft Store
  placeholder), and adds Start-menu and optional desktop shortcuts. Include an
  uninstaller. Start both from a `.cmd` file, because Windows often blocks
  downloaded `.ps1` files.
- **Commands** matching Android: start, `--pair` and stop. Before stopping, check
  that the saved process ID still belongs to the bridge.
- **Start at sign-in**: a Startup-folder shortcut, which needs no administrator
  rights.
- **OpenCode config**: look for `opencode.jsonc` as well as `opencode.json`, and
  never create a second one.
- **Session picker** (moved up from Phase 3): a list in the header and a
  `GET /sessions` endpoint. "Latest session" is a poor guess on a PC with many
  projects, and it can change while you work. The chosen session stays until you
  change it; the agent-change check stays as it is.
- **Spoken replies (optional)**: in the TTS plugin, use `os.homedir()`, because
  `HOME` is normally not set on Windows and the mute files would never be found.
  Speak through Windows' built-in `System.Speech`, passing the text on standard
  input, never on the command line.

**Done when** a clean Windows 11 user account can install, restart the PC, make a
call from the Start menu, and uninstall without leftovers.

Test the installer from an ordinary terminal. Desktop apps such as Claude's can
see a private copy of `%LOCALAPPDATA%`, which hides mistakes.

## Phase 2: desktop shell (Tauri 2)

What it adds over the installed web app is a **tray icon** (status, mute, end,
quit) and a **global push-to-talk key**. If you don't need those, stop after
Phase 1.

Try these first, in a throwaway prototype:

1. **Microphone**: WebView2 gets access to it and remembers the choice.
2. **Hidden window**: a call continues when the window is closed to the tray. The
   window must be hidden, not destroyed, because closing the page ends the call.
3. **Push-to-talk**: Tauri [reports key-down and key-up](https://v2.tauri.app/plugin/global-shortcut/).
   Check that both arrive while another app is in front, and that holding the key
   doesn't cause repeats.

Design points:

- Tauri treats `http://127.0.0.1:8787` as a remote site, which gets
  [no access to native functions by default](https://v2.tauri.app/security/capabilities/). Keep it that way: the native side calls one small
  page function for mute, and the page gets no general access.
- Push-to-talk needs that direct call. The existing notification route is checked
  every 2 seconds, which is fine for End but too slow for talking.
- Releasing the key must also send `audioStreamEnd`, as the **Done** button does.
  The app sends nothing while muted, so Gemini would not know you had finished.
- Push-to-talk works during a call. Outside one, the key starts a call, which
  takes a few seconds.
- Make the key configurable and avoid `Ctrl+Alt+letter` as the default: on many
  keyboards that is AltGr.
- Mini window: shrink the same window and keep it on top. The page already has a
  compact layout, so Picture-in-Picture, which we could not confirm works in
  WebView2, isn't needed.
- Package the bridge with PyInstaller here, as a folder rather than one file.
  Single-file builds start slower and are flagged by antivirus more often.

This PC has no Rust on its `PATH`; Tauri needs Rust and the Microsoft C++ build
tools. Windows 11 includes WebView2; Windows 10 may need its installer.

**Linux later**: Tauri's web component
[added permission handling for Linux](https://v2.tauri.app/release/wry/v0.56.0/) in July 2026, so Electron is no longer the obvious choice. Test it when Linux is in
scope; it doesn't affect the Windows decision.

## Phase 3: optional extras

1. Settings page: microphone and speaker, voice, port, editor, app nicknames,
   `memory.md`.
2. Notifications with buttons, for example when a long task needs approval.
3. Direct HTTP and events from OpenCode instead of the command-line tool.

Dropped: the dictation helper. Windows already has one (`Win+H`); try it in
OpenCode before building another.

## Security rules that must not weaken

Bridge on `127.0.0.1` only · Host and Origin checks · pairing cookie · http(s)
links only · allowed folders only · approvals by tap only, never by Gemini.

New for Windows: no `cmd.exe` · no running files through `open_file` · no network
paths · private files in the user's profile · exclusive port.

## Size and order

| Step | Size | Depends on |
| --- | --- | --- |
| 0.1 CI | Very small | – |
| 0.2 Run OpenCode | Small, highest value | 0.1 |
| 0.3 Files, port, log | Small | 0.1 |
| 0.4 Platform layer, wording | Medium, highest risk to Android | 0.1 |
| 0.5 Opening things | Medium | 0.4 |
| 0.6 Page | Medium | 0.4 |
| Phase 1 | Medium | Phase 0 |
| Phase 2 | Large, depends on the prototype | Phase 1 |

The first draft gave estimates in days. They are left out because nothing measured
supports them yet; 0.2 and 0.4 will show the real pace.

## Decisions

Resolved 2026-12-16 (recommended choices taken):

1. **Who is it for?** *Decided: you first.* Phase 1 requires Python (the
   installer records its full path), and packaging waits for Phase 2. If other
   people will install it soon, move the `.exe` into Phase 1 and budget for code
   signing, because Windows warns about unsigned downloads.
2. **Are the tray and push-to-talk required for v1?** *Decided: no.* Use the
   Phase 1 version for a while, then decide on Phase 2.
3. **May voice open files in the current project folder as well as your home
   folder?** *Decided: yes.* Implemented in the Windows path rules.

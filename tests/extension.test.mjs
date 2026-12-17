// Tests the side-panel boot script against a fake Chrome extensions API.
// Run: node tests/extension.test.mjs
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import vm from "node:vm"

const source = readFileSync(new URL("../platforms/browser-extension/extension-boot.js", import.meta.url), "utf8")
const backgroundSource = readFileSync(new URL("../platforms/browser-extension/background.js", import.meta.url), "utf8")
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
const same = (actual, expected) => assert.deepEqual(JSON.parse(JSON.stringify(actual)), expected)

function bootExtension({ token = "secret-token", baseUrl = "http://127.0.0.1:8787", cookieToken = null, callButton = null } = {}) {
  const tabs = [
    { id: 1, windowId: 10, active: true, title: "Example domain", url: "https://example.com/" },
    { id: 2, windowId: 10, active: false, title: "OpenCode docs", url: "https://opencode.ai/docs" },
    { id: 3, windowId: 10, active: false, title: "Weather map", url: "https://weather.example/" },
  ]
  const env = {
    tabs, created: [], updated: [], removed: [], reloaded: [], wentBack: [], wentForward: [],
    windowFocused: [], requests: [], statusMessages: [], portMessages: [], stored: {}, portListeners: [],
    query: async () => tabs.filter((tab) => tab.active),
  }
  const port = {
    onMessage: { addListener: (fn) => env.portListeners.push(fn) },
    onDisconnect: { addListener: () => {} },
    postMessage: (msg) => env.portMessages.push(msg),
  }
  env.portSend = (message) => {
    for (const fn of env.portListeners) fn(message)
  }
  const chrome = {
    runtime: {
      id: "extension-id",
      connect: () => port,
      getManifest: () => ({ version: "42" }),
      getURL: (path) => "chrome-extension://extension-id/" + path,
    },
    storage: {
      local: {
        get: async () => ({ bridgeUrl: baseUrl, bridgeToken: token }),
        set: async (values) => { Object.assign(env.stored, values) },
      },
    },
    cookies: { get: async () => (cookieToken ? { value: cookieToken } : null) },
    windows: {
      getCurrent: async () => ({ id: 10, type: "normal" }),
      getAll: async () => [{ id: 10, type: "normal", focused: true }],
      update: async (id, props) => { env.windowFocused.push([id, props]) },
    },
    tabs: {
      query: async (query) => {
        if (query.windowType === "normal") return tabs
        return env.query(query)
      },
      get: async (id) => tabs.find((tab) => tab.id === id) || null,
      create: async (props) => { env.created.push(props); return { id: 99 } },
      update: async (id, props) => { env.updated.push([id, props]) },
      remove: async (id) => { env.removed.push(id) },
      reload: async (id) => { env.reloaded.push(id) },
      goBack: async (id) => { env.wentBack.push(id) },
      goForward: async (id) => { env.wentForward.push(id) },
    },
  }
  let appendedScript = null
  const document = {
    getElementById: (id) => (id === "call" ? callButton : null),
    querySelector: () => null,
    createElement: (tag) => ({ tag }),
    body: {
      appendChild: (script) => {
        appendedScript = script
        setTimeout(() => { if (script && script.onload) script.onload() }, 1)
      },
    },
  }
  const window = {}
  const fetch = async (url, options = {}) => {
    env.requests.push({ url, options })
    return { ok: true, status: 200, text: async () => "<html>view</html>", json: async () => ({}) }
  }
  vm.runInNewContext(source, {
    window, document, chrome, fetch, URL, URLSearchParams, setTimeout, clearTimeout,
    console: { log() {} }, location: { reload() {} },
  })
  return { window, env, get appendedScript() { return appendedScript } }
}

test("the side panel pairs itself from the bridge cookie in a paired browser profile", async () => {
  const app = bootExtension({ token: "", cookieToken: "cookie-token" })
  await sleep(15)
  assert.equal(app.window.VOICE_EXTENSION.token, "cookie-token")
  assert.equal(app.env.stored.bridgeToken, "cookie-token")
  assert.equal(app.appendedScript.src, "app.js?v=42")
})

test("the background worker toggles the action panel, forwards commands and sets the badge", async () => {
  const state = { panelBehavior: null, badge: "", title: "", opened: [], connect: [], command: [], message: [], micResponse: null }
  const chrome = {
    runtime: {
      onInstalled: { addListener: () => {} },
      onStartup: { addListener: () => {} },
      onConnect: { addListener: (fn) => state.connect.push(fn) },
      onMessage: { addListener: (fn) => state.message.push(fn) },
    },
    sidePanel: {
      setPanelBehavior: async (value) => { state.panelBehavior = value },
      open: async (options) => { state.opened.push(options) },
    },
    action: {
      setBadgeText: async ({ text }) => { state.badge = text },
      setBadgeBackgroundColor: async () => {},
      setTitle: async ({ title }) => { state.title = title },
    },
    commands: { onCommand: { addListener: (fn) => state.command.push(fn) } },
    windows: { getLastFocused: async () => ({ id: 10 }) },
  }
  vm.runInNewContext(backgroundSource, { chrome, Map, setTimeout })
  await sleep(5)
  assert.deepEqual(JSON.parse(JSON.stringify(state.panelBehavior)), { openPanelOnActionClick: true })

  function connectPanel() {
    const listeners = {}
    const port = {
      name: "voice-panel", sent: [],
      onMessage: { addListener: (fn) => { listeners.message = fn } },
      onDisconnect: { addListener: (fn) => { listeners.disconnect = fn } },
      postMessage: (message) => port.sent.push(message),
      send: (message) => listeners.message(message),
      disconnect: () => listeners.disconnect(),
    }
    state.connect[0](port)
    return port
  }

  const port = connectPanel()
  port.send({ type: "register", windowId: 10 })
  port.send({ type: "status", text: "Listening", cls: "live" })
  assert.equal(state.badge, "ON")
  assert.match(state.title, /Listening/)
  port.send({ type: "status", text: "Listening (local)…", cls: "live" })
  assert.equal(state.badge, "ON")
  assert.match(state.title, /Listening \(local\)/)
  port.send({ type: "status", text: "Transcribing…", cls: "speaking" })
  assert.equal(state.badge, "…")

  await state.command[0]("toggle-mute")
  assert.equal(JSON.stringify(port.sent.at(-1)), JSON.stringify({ type: "command", command: "toggle-mute" }))

  state.message[0]({ type: "mic-granted" }, {}, (response) => { state.micResponse = response })
  assert.equal(JSON.stringify(port.sent.at(-1)), JSON.stringify({ type: "event", event: "mic-granted" }))
  assert.equal(state.micResponse.ok, true)

  port.disconnect()
  assert.equal(state.badge, "")
  // A shortcut with no open panel opens the side panel and delivers the
  // command once the panel registers.
  await state.command[0]("toggle-call")
  same(state.opened, [{ windowId: 10 }])
  const reopened = connectPanel()
  reopened.send({ type: "register", windowId: 10 })
  assert.equal(JSON.stringify(reopened.sent.at(-1)), JSON.stringify({ type: "command", command: "toggle-call" }))
})

test("the side panel registers with the background worker and loads app.js", async () => {
  const app = bootExtension()
  await sleep(15)
  assert.ok(app.window.VOICE_EXTENSION.isExtension)
  assert.equal(app.window.VOICE_EXTENSION.baseUrl, "http://127.0.0.1:8787")
  assert.equal(app.window.VOICE_EXTENSION.token, "secret-token")
  assert.equal(app.appendedScript.src, "app.js?v=42")
  assert.equal(app.env.portMessages[0].type, "register")
  assert.equal(app.env.portMessages[0].windowId, 10)
})

test("extension browser control lists, switches, opens, searches, closes and navigates tabs", async () => {
  const app = bootExtension()
  await sleep(15)
  const browser = app.window.VOICE_EXTENSION.browserControl
  const listing = await browser({ action: "list" })
  assert.match(listing, /\* Example domain \[1\]/)
  assert.match(listing, /OpenCode docs \[2\]/)

  assert.equal(await browser({ action: "open", url: "https://example.org/page" }), "Opened https://example.org/page in a new tab.")
  same(app.env.created[0], { url: "https://example.org/page", active: true, windowId: 10 })
  await assert.rejects(() => browser({ action: "open", url: "file:///C:/Windows/win.ini" }), /http\(s\)/)

  const searched = await browser({ action: "search", query: "voice assistant" })
  assert.match(searched, /Searched for voice assistant/)
  assert.match(app.env.created.at(-1).url, /^https:\/\/www\.google\.com\/search\?q=voice%20assistant$/)

  assert.equal(await browser({ action: "switch", query: "opencode docs" }), "Switched to OpenCode docs.")
  assert.equal(app.env.updated.at(-1)[0], 2)
  same(app.env.updated.at(-1)[1], { active: true })
  assert.equal(app.env.windowFocused.at(-1)[0], 10)
  same(app.env.windowFocused.at(-1)[1], { focused: true })

  assert.equal(await browser({ action: "switch", query: "weather map" }), "Switched to Weather map.")
  app.env.tabs.push({ id: 4, windowId: 10, title: "Weather radar", url: "https://radar.example/" })
  await assert.rejects(() => browser({ action: "switch", query: "weather" }), /Several tabs match/)

  assert.equal(await browser({ action: "close", tab: 3 }), "Closed Weather map.")
  assert.deepEqual(app.env.removed, [3])
  await browser({ action: "reload", tab: 2 })
  await browser({ action: "back", tab: 2 })
  await browser({ action: "forward", tab: 2 })
  assert.deepEqual([app.env.reloaded, app.env.wentBack, app.env.wentForward], [[2], [2], [2]])
  await assert.rejects(() => browser({ action: "dance" }), /Unknown browser action/)
})

test("the mic permission hook opens a normal tab and resumes the call when granted", async () => {
  const callButton = { disabled: false, clicks: 0, click() { this.clicks++ } }
  const app = bootExtension({ callButton })
  await sleep(15)
  assert.equal(app.window.VOICE_EXTENSION.onMicDenied(new Error("Permission dismissed")), true)
  await sleep(5)
  assert.equal(app.env.created.length, 1)
  assert.equal(app.env.created[0].url, "chrome-extension://extension-id/mic.html")
  assert.equal(app.env.created[0].active, true)
  assert.equal(app.env.created[0].windowId, 10)
  assert.equal(callButton.clicks, 0)
  app.env.portSend({ type: "event", event: "mic-granted" })
  assert.equal(callButton.clicks, 1)
  // A later mic-granted event not tied to this panel does nothing.
  app.env.portSend({ type: "event", event: "mic-granted" })
  assert.equal(callButton.clicks, 1)
})

test("extension viewer fetch and link opening use the bridge URL and token header", async () => {
  const app = bootExtension()
  await sleep(15)
  const frame = {}
  await app.window.VOICE_EXTENSION.loadViewer(frame, "~/a b.md")
  assert.equal(frame.srcdoc, "<html>view</html>")
  assert.equal(app.env.requests[0].url, "http://127.0.0.1:8787/view?path=~%2Fa%20b.md")
  assert.equal(app.env.requests[0].options.headers["X-Voice-Token"], "secret-token")
  assert.equal(app.env.requests[0].options.credentials, "omit")

  await app.window.VOICE_EXTENSION.openUrl("https://example.com/x")
  same(app.env.created.at(-1), { url: "https://example.com/x", active: true, windowId: 10 })
  await assert.rejects(() => app.window.VOICE_EXTENSION.openUrl("javascript:alert(1)"))
  app.window.VOICE_EXTENSION.setStatus("Listening", "live")
  same(app.env.portMessages.at(-1), { type: "status", text: "Listening", cls: "live" })
})

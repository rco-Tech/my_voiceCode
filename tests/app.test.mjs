// Runs the real app.js against a small fake browser.
// Run: node tests/app.test.mjs
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import vm from "node:vm"

const source = readFileSync(new URL("../app.js", import.meta.url), "utf8")
const worker = readFileSync(new URL("../sw.js", import.meta.url), "utf8")
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

class Emitter {
  handlers = {}
  addEventListener(name, fn) {
    const list = (this.handlers[name] ??= [])
    if (!list.includes(fn)) list.push(fn)
  }
  removeEventListener(name, fn) {
    this.handlers[name] = (this.handlers[name] ?? []).filter((item) => item !== fn)
  }
  fire(name, event = {}) {
    for (const fn of [...(this.handlers[name] ?? [])]) fn(event)
  }
}

class Element extends Emitter {
  constructor(tag) {
    super()
    Object.assign(this, { tag, children: [], own: "", dataset: {}, className: "", disabled: false, hidden: false })
    const names = () => this.className.split(" ").filter(Boolean)
    this.classList = {
      contains: (name) => names().includes(name),
      add: (name) => { if (!names().includes(name)) this.className = [...names(), name].join(" ") },
      remove: (name) => { this.className = names().filter((item) => item !== name).join(" ") },
    }
  }
  get textContent() { return this.own + this.children.map((child) => child.textContent).join("") }
  set textContent(value) { this.children = []; this.own = String(value) }
  set innerHTML(value) { this.textContent = value }
  appendChild(child) { child.parent = this; this.children.push(child); return child }
  remove() { this.parent.children = this.parent.children.filter((item) => item !== this) }
  querySelectorAll(selector) {
    const name = selector.split(".").pop()
    return this.children.flatMap((child) =>
      child.classList ? [...(child.classList.contains(name) ? [child] : []), ...child.querySelectorAll(selector)] : [])
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null }
  getContext() { return new Proxy({}, { get: () => () => {}, set: () => true }) }
  click() { if (!this.disabled) this.fire("click") }
}

function boot({ hash = "", micDelay = 0 } = {}) {
  const elements = {}
  const el = (id) => (elements[id] ??= new Element(id))
  const env = {
    el, micDelay, micError: null, streams: [], sockets: [], opens: [], requests: [], closeDelay: 5,
    popup: null, stored: {}, intervals: {},
    target: { sessionID: "ses_1", agent: "voice-readonly", directory: "/p/demo" },
    ask: async () => ({ text: "done" }),
  }
  const node = () => new Proxy({ gain: { value: 1, setTargetAtTime() {} } }, {
    get: (object, key) => object[key] ?? (object[key] = key === "then" ? undefined : Object.assign(() => {}, { value: 0 })),
  })
  class AudioContext {
    state = "running"; sampleRate = 48000; currentTime = 0; destination = {}
    async resume() {} async close() { this.state = "closed" }
    createMediaStreamSource(stream) { assert.ok(stream); return node() }
    createAnalyser() { return Object.assign(node(), { getByteTimeDomainData() {} }) }
    createScriptProcessor() { return node() } createGain() { return node() } createDynamicsCompressor() { return node() }
  }
  class WebSocket {
    static OPEN = 1
    readyState = 0; sent = []
    constructor() {
      env.sockets.push(this)
      setTimeout(() => { if (this.readyState) return; this.readyState = 1; this.onopen(); this.receive({ setupComplete: {} }) }, 5)
    }
    send(data) { this.sent.push(JSON.parse(data)) }
    receive(message) { this.onmessage({ data: JSON.stringify(message) }) }
    drop(code) { this.readyState = 3; this.onclose({ code, reason: "" }) }
    close(code) { this.readyState = 2; setTimeout(() => this.drop(code), env.closeDelay) }
  }
  const document = Object.assign(new Emitter(), {
    visibilityState: "visible", body: new Element("body"),
    getElementById: el, createElement: (tag) => new Element(tag),
    createTextNode: (text) => ({ textContent: text }),
  })
  const location = { hash, search: "", pathname: "/" }
  const replies = {
    "/target": async () => { await sleep(1); return env.target }, "/state": () => env.state ?? {}, "/call": () => ({}), "/pair": () => ({}),
    "/session": () => ({ data: { transport: { type: "websocket", url: "wss://x.invalid/", token: "t" } } }),
    "/ask": (body) => env.ask(body), "/open-url": () => ({}),
  }
  const window = Object.assign(new Emitter(), {
    open: (...args) => { env.opens.push(args); return env.popup }, focus() {},
  })
  vm.runInNewContext(source, {
    window, document, location, AudioContext, WebSocket, URL, URLSearchParams, TextDecoder, setTimeout, clearTimeout,
    setInterval: (fn, ms) => { env.intervals[ms] = fn; return setInterval(fn, ms).unref() }, clearInterval, btoa, atob, encodeURIComponent,
    console: { log() {} }, requestAnimationFrame: () => 1, cancelAnimationFrame() {},
    history: { replaceState: (_a, _b, url) => { location.hash = ""; env.address = url } },
    localStorage: { getItem: (key) => env.stored[key] ?? null, setItem: (key, value) => { env.stored[key] = value }, removeItem: (key) => { delete env.stored[key] } },
    navigator: { mediaDevices: { getUserMedia: async () => {
      await sleep(env.micDelay)
      if (env.micError) throw env.micError
      const track = { enabled: true, live: true, stop() { this.live = false } }
      const stream = { track, getTracks: () => [track], getAudioTracks: () => [track] }
      env.streams.push(stream)
      return stream
    } } },
    fetch: async (path, options) => {
      const body = options?.body ? JSON.parse(options.body) : undefined
      env.requests.push({ path, body, keepalive: options?.keepalive })
      if (env.offline) throw new TypeError("Failed to fetch")
      const data = await replies[path](body)
      return { ok: !data.error, status: data.error ? 409 : 200, json: async () => data }
    },
  })
  env.openMics = () => env.streams.filter((stream) => stream.track.live).length
  env.openSockets = () => env.sockets.filter((socket) => socket.readyState === 1).length
  env.socket = () => env.sockets.at(-1)
  env.call = async () => { el("call").click(); await sleep(40) }
  env.document = document
  env.lookups = () => app_requests(env, "/target")
  env.close = () => window.fire("pagehide")
  env.focus = () => document.fire("visibilitychange")
  env.tap = () => document.fire("pointerdown")
  env.tool = (name, args) => env.socket().receive({ toolCall: { functionCalls: [{ id: "1", name, args }] } })
  return env
}

const RECONNECT = 1600
const app_requests = (app, path) => app.requests.filter((request) => request.path === path).length

test("the target is not looked up while the app is hidden", async () => {
  const app = boot()
  await sleep(10)
  const before = app.lookups()
  app.document.visibilityState = "hidden"
  app.intervals[30000]()
  await sleep(10)
  assert.equal(app.lookups(), before)
  app.document.visibilityState = "visible"
  app.intervals[30000]()
  await sleep(10)
  assert.equal(app.lookups(), before + 1)
})

test("overlapping target lookups share one request", async () => {
  const app = boot()
  await sleep(10)
  const before = app.lookups()
  app.focus()
  app.focus()
  app.intervals[30000]()
  await sleep(10)
  assert.equal(app.lookups(), before + 1)
})

test("a normal call connects, streams and ends cleanly", async () => {
  const app = boot()
  await app.call()
  assert.equal(app.el("status").textContent, "Listening")
  assert.equal(app.openMics(), 1)
  app.el("end").click()
  await sleep(20)
  assert.deepEqual([app.openMics(), app.openSockets(), app.el("status").textContent], [0, 0, "Ready"])
  assert.deepEqual(app.requests.filter((r) => r.path === "/call").map((r) => r.body), [{ active: true, start: true }, { active: false }])
})

test("closing the app ends the call and tells the bridge", async () => {
  const app = boot()
  await app.call()
  app.close()
  const last = app.requests.at(-1)
  assert.deepEqual([last.path, last.body, last.keepalive], ["/call", { active: false }, true])
  await sleep(20)
  assert.deepEqual([app.openMics(), app.openSockets()], [0, 0])
})

test("closing the app without a call sends nothing", async () => {
  const app = boot()
  await sleep(10)
  const before = app.requests.length
  app.close()
  await sleep(10)
  assert.equal(app.requests.length, before)
})

test("a running call the bridge gave up on is marked again", async () => {
  const app = boot()
  await app.call()
  const marks = () => app.requests.filter((r) => r.path === "/call").map((r) => r.body)
  app.state = { active: true }
  app.intervals[2000]()
  await sleep(10)
  assert.equal(marks().length, 1)
  app.state = { active: false }
  app.intervals[2000]()
  await sleep(10)
  assert.deepEqual(marks().at(-1), { active: true })
})

test("End while connecting leaves no microphone or connection open", async () => {
  const app = boot({ micDelay: 30 })
  app.el("call").click()
  await sleep(5)
  app.el("end").click()
  await sleep(80)
  assert.deepEqual([app.openMics(), app.sockets.length, app.el("status").textContent], [0, 0, "Ready"])
})

test("mute survives a reconnect", async () => {
  const app = boot()
  await app.call()
  app.el("mute").click()
  app.socket().drop(1006)
  await sleep(RECONNECT)
  assert.equal(app.sockets.length, 2)
  assert.equal(app.el("mute").textContent, "Unmute")
  assert.equal(app.el("status").textContent, "Muted")
  assert.equal(app.streams.at(-1).track.enabled, false)
})

test("End cancels a pending reconnect", async () => {
  const app = boot()
  await app.call()
  app.socket().drop(1006)
  assert.equal(app.el("end").disabled, false)
  app.el("end").click()
  await sleep(RECONNECT)
  assert.deepEqual([app.sockets.length, app.openMics()], [1, 0])
})

test("returning to the app never reopens the microphone after a call ended", async () => {
  for (const end of [
    (app) => app.socket().drop(1000),
    (app) => app.socket().receive({ error: { message: "quota" } }),
    (app) => app.el("end").click(),
  ]) {
    const app = boot()
    await app.call()
    end(app)
    app.focus()
    app.tap()
    await sleep(40)
    assert.deepEqual([app.streams.length, app.openMics()], [1, 0])
  }
})

test("a call paused by the browser resumes on tap, still muted", async () => {
  const app = boot()
  await app.call()
  app.el("mute").click()
  app.micError = Object.assign(new Error("denied"), { name: "NotAllowedError" })
  app.socket().drop(1006)
  await sleep(RECONNECT)
  assert.equal(app.el("status").textContent, "Paused")
  app.micError = null
  app.tap()
  await sleep(40)
  assert.deepEqual([app.openMics(), app.el("status").textContent], [1, "Muted"])
})

test("the old connection closing late does not end a new call", async () => {
  const app = boot()
  await app.call()
  app.closeDelay = 60
  app.el("end").click()
  await app.call()
  await sleep(60)
  assert.deepEqual([app.openMics(), app.openSockets(), app.el("status").textContent], [1, 1, "Listening"])
})

test("ask_opencode sends the target shown in the header", async () => {
  const app = boot()
  await app.call()
  app.tool("ask_opencode", { request: "hi" })
  await sleep(20)
  assert.deepEqual(app.requests.find((r) => r.path === "/ask").body, { request: "hi", sessionID: "ses_1", agent: "voice-readonly" })
  assert.equal(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result, "done")
})

test("without a known target nothing is sent", async () => {
  const app = boot()
  await app.call()
  app.target = { sessionID: null }
  app.focus()
  await sleep(10)
  app.tool("ask_opencode", { request: "hi" })
  await sleep(20)
  assert.equal(app.requests.some((r) => r.path === "/ask"), false)
  assert.match(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.error, /Nothing was sent/)
})

test("the header stops showing a target when the bridge is down", async () => {
  const app = boot()
  await sleep(10)
  assert.match(app.el("target").textContent, /demo/)
  app.offline = true
  app.focus()
  await sleep(10)
  assert.match(app.el("target").textContent, /unknown/)
})

test("an answer that outlasts the connection reaches the new session", async () => {
  const app = boot()
  let finish
  app.ask = () => new Promise((resolve) => { finish = resolve })
  await app.call()
  app.tool("ask_opencode", { request: "run tests" })
  await sleep(10)
  app.socket().drop(1006)
  await sleep(RECONNECT)
  finish({ text: "all green" })
  await sleep(20)
  const sent = app.socket().sent
  assert.equal(sent.some((m) => m.toolResponse), false)
  assert.match(sent.at(-1).clientContent.turns[0].parts[0].text, /run tests[\s\S]*all green/)
})

test("an answer from an ended call is not read out in the next one", async () => {
  const app = boot()
  let finish
  app.ask = () => new Promise((resolve) => { finish = resolve })
  await app.call()
  app.tool("ask_opencode", { request: "old" })
  await sleep(10)
  app.el("end").click()
  await app.call()
  finish({ text: "old answer" })
  await sleep(20)
  assert.equal(app.socket().sent.length, 1)
  assert.equal(app.el("status").textContent, "Listening")
})

test("open_url uses the bridge only when the page could not open the link", async () => {
  for (const popup of [null, { location: {}, document: null }]) {
    const app = boot()
    await app.call()
    app.popup = popup
    app.tool("open_url", { url: "https://example.com" })
    await sleep(20)
    assert.equal(app.requests.filter((r) => r.path === "/open-url").length, popup ? 0 : 1)
    if (popup) assert.deepEqual([popup.location.href, popup.opener], ["https://example.com", null])
  }
})

test("replayed transcript holds the spoken text, not button labels", async () => {
  const app = boot()
  await app.call()
  app.socket().receive({ serverContent: { outputTranscription: { text: "See ~/a/b.md now" } } })
  app.socket().drop(1006)
  await sleep(RECONNECT)
  assert.equal(app.requests.filter((r) => r.path === "/session").at(-1).body.context, "Assistant: See ~/a/b.md now")
})

test("pairing link is exchanged and removed from the address", async () => {
  const app = boot({ hash: "#pair=abc-123_x" })
  await sleep(10)
  assert.deepEqual(app.requests.map((r) => r.path), ["/pair", "/target"])
  assert.equal(app.requests[0].body.token, "abc-123_x")
  assert.equal(app.address, "/")
})

test("service worker handles only the app shell", () => {
  const handlers = {}
  vm.runInNewContext(worker, {
    URL, Response: { error() {} }, caches: { open: async () => ({ put() {} }) },
    fetch: async () => ({ ok: false }),
    self: { location: { origin: "http://x" }, addEventListener: (name, fn) => { handlers[name] = fn } },
  })
  const handled = (path) => {
    let hit = false
    handlers.fetch({ request: { method: "GET", url: "http://x" + path }, respondWith: () => { hit = true } })
    return hit
  }
  assert.deepEqual(["/", "/icons/icon-192.png"].map(handled), [true, true])
  assert.deepEqual(["/target", "/state", "/view?path=x", "/open-file?path=x"].map(handled), [false, false, false, false])
})

test("version numbers agree", () => {
  const page = readFileSync(new URL("../index.html", import.meta.url), "utf8")
  const version = page.match(/app\.js\?v=(\d+)/)[1]
  assert.ok(page.includes(`>v${version}<`) && worker.includes(`/app.js?v=${version}`) && worker.includes(`-v${version}"`))
})

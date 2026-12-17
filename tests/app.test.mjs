// Runs the real app.js against a small fake browser.
// Run: node tests/app.test.mjs
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import vm from "node:vm"

const source = readFileSync(new URL("../shared/web/app.js", import.meta.url), "utf8")
const worker = readFileSync(new URL("../shared/web/sw.js", import.meta.url), "utf8")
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

function boot({ hash = "", micDelay = 0, answerMs, platform = "android", extension = null, unauthorized = false, devices = [] } = {}) {
  const elements = {}
  const el = (id) => (elements[id] ??= new Element(id))
  Object.assign(el("viewer"), {
    open: false,
    showModal() { this.open = true },
    close() { this.open = false; this.fire("close") },
  })
  const env = {
    frames: () => el("viewer").children.map((frame) => frame.src),
    back: () => window.history.back(),
    el, micDelay, micError: null, streams: [], sockets: [], peers: [], channels: [], opens: [], requests: [], closeDelay: 5,
    platform, popup: null, stored: {}, intervals: {}, unauthorized, voice: null, devices, micConstraints: [],
    sessionResponse: null, gptAutoStart: true, micDeniedCalls: 0, mediaStreams: [], autoplayBlocked: false,
    holdSpeech: false, speech: null,
    target: { sessionID: "ses_1", agent: "voice-readonly", directory: "/p/demo" },
    ask: async () => ({ text: "done" }),
    spoken: [],
  }
  const node = () => new Proxy({ gain: { value: 1, setTargetAtTime() {} } }, {
    get: (object, key) => object[key] ?? (object[key] = key === "then" ? undefined : Object.assign(() => {}, { value: 0 })),
  })
  class AudioContext {
    state = "running"; sampleRate = 48000; currentTime = 0; destination = {}
    async resume() {} async close() { this.state = "closed" }
    audioWorklet = { addModule: async (url) => { env.worklet = url } }
    constructor(options) { if (options?.sampleRate) this.sampleRate = options.sampleRate }
    createMediaStreamSource(stream) { assert.ok(stream); env.mediaStreams.push(stream); return node() }
    createAnalyser() { return Object.assign(node(), { getByteTimeDomainData() {} }) }
    createGain() { return node() } createDynamicsCompressor() { return node() }
  }
  class AudioWorkletNode {
    port = {}
    constructor(context, name) { assert.equal(context.sampleRate, 16000); env.mic = this; env.processor = name }
    connect() {} disconnect() {}
  }
  class WebSocket {
    static OPEN = 1
    readyState = 0; sent = []
    constructor() {
      env.sockets.push(this)
      setTimeout(() => { if (this.readyState) return; if (env.refuse) { env.refuse--; return this.drop(1008) } this.readyState = 1; this.onopen(); this.receive({ setupComplete: {} }) }, 5)
    }
    send(data) { this.sent.push(JSON.parse(data)) }
    receive(message) { this.onmessage({ data: JSON.stringify(message) }) }
    drop(code) { this.readyState = 3; this.onclose({ code, reason: "" }) }
    close(code) { this.readyState = 2; setTimeout(() => this.drop(code), env.closeDelay) }
  }
  class MediaStream {
    tracks = []
    constructor(tracks = []) { this.tracks = [...tracks] }
    addTrack(track) { this.tracks.push(track) }
    getTracks() { return this.tracks }
    getAudioTracks() { return this.tracks }
  }
  class RTCPeerConnection {
    connectionState = "new"; iceGatheringState = "complete"; localDescription = null; remoteDescription = null
    addedTracks = []; closed = false
    constructor(options) {
      this.options = options
      env.peers.push(this)
    }
    async createOffer() { return { type: "offer", sdp: "v=0 test offer" } }
    async setLocalDescription(description) { this.localDescription = description }
    async setRemoteDescription(description) {
      this.remoteDescription = description
      const channel = this.channels && this.channels[0]
      if (env.gptAutoStart && channel) {
        channel.receive({ type: "session.started", session: { id: "live_test", model: "gpt-live-1.1" } })
      }
    }
    addTrack(track, stream) { this.addedTracks.push([track, stream]) }
    createDataChannel(label) {
      const channel = {
        label, readyState: "open", sent: [], onopen: null, onmessage: null, onclose: null, onerror: null,
        send: (data) => channel.sent.push(JSON.parse(data)),
        receive: (message) => { if (channel.onmessage) channel.onmessage({ data: JSON.stringify(message) }) },
        close: () => { channel.readyState = "closed" },
        drop: () => { channel.readyState = "closed"; if (channel.onclose) channel.onclose() },
      }
      this.channels = [channel]
      env.channels.push(channel)
      return channel
    }
    close() { this.closed = true; this.connectionState = "closed" }
  }
  const document = Object.assign(new Emitter(), {
    currentScript: { src: "http://127.0.0.1/app.js?v=99" },
    visibilityState: "visible", body: new Element("body"),
    getElementById: el,
    createElement: (tag) => {
      const node = new Element(tag)
      if (tag === "audio") {
        node.muted = false
        node.volume = 1
        node.paused = false
        node.play = () => {
          if (env.autoplayBlocked && !node.muted) {
            return Promise.reject(Object.assign(new Error("Autoplay blocked"), { name: "NotAllowedError" }))
          }
          node.played = true
          return Promise.resolve()
        }
        node.pause = () => { node.paused = true }
      }
      return node
    },
    createTextNode: (text) => ({ textContent: text }),
  })
  const location = { hash, search: "", pathname: "/", port: "8787" }
  const replies = {
    "/health": async () => ({ ok: true, platform: env.platform }),
    "/sessions": async () => env.sessions ?? { sessions: [], chosen: null },
    "/target": async () => { await sleep(1); return env.target }, "/state": () => env.state ?? {}, "/call": () => ({}), "/pair": () => ({}),
    "/voice": async () => env.voice ?? { engine: "gemini", model: "gemini-3.8-live", transport: "websocket" },
    "/whisper?warm=1": async () => env.whisper ?? { available: true, kind: "local" },
    "/transcribe": async (body) => {
      env.transcribeCalls = [...(env.transcribeCalls ?? []), body]
      return env.transcribe ?? { ok: true, text: "open downloads folder" }
    },
    "/session": () => env.sessionResponse
      ? env.sessionResponse()
      : { data: { transport: { type: "websocket", url: "wss://x.invalid/", token: "t" } } },
    "/permission": () => ({}),
    "/open-file": () => ({ message: "Opened a" }),
    "/ask": (body) => {
      env.task = env.ask(body)
      return { job: "j1", version: 1, state: "running", permissions: [], sessionID: "ses_voice", chatURL: "opencode://session/ses_voice" }
    },
    "/ask?job=j1&seen=1": async () => {
      const news = await Promise.race([env.task, env.approval ?? new Promise(() => {})])
      if (news.permissions) return { job: "j1", version: 2, state: "running", ...news }
      return { job: "j1", version: 9, state: news.error ? "failed" : "done", permissions: [], ...news }
    },
    "/ask?job=j1&seen=2": async () => ({ job: "j1", version: 9, state: "done", permissions: [], ...(await env.task) }),
    "/open-url": () => ({}),
    "/media": (body) => {
      env.mediaCalls = [...(env.mediaCalls ?? []), body]
      return { ok: true, message: "Media " + body.action + " done." }
    },
    "/desktop": async (body) => {
      env.desktopCalls = [...(env.desktopCalls ?? []), body]
      if (body.action === "active_window") {
        return env.activeWindow ?? { app: "Notepad", title: "Untitled - Notepad" }
      }
      if (body.action === "list_windows") {
        return env.windowsList ?? {
          windows: [
            { app: "Notepad", title: "Untitled - Notepad", active: true },
            { app: "Calculator", title: "Calculator", active: false },
          ],
        }
      }
      if (body.action === "snapshot") {
        return env.snapshot ?? {
          app: "Notepad",
          title: "Untitled - Notepad",
          controls: [
            { role: "button", name: "Save" },
            { role: "checkbox", name: "Wrap line" },
          ],
        }
      }
      if (body.action === "open_folder") return { ok: true, message: "Opened Downloads folder." }
      if (body.action === "prepare_click") {
        return env.prepare ?? {
          ok: true,
          token: "tok_1",
          preview: {
            action: "click", app: "Notepad", title: "Untitled - Notepad",
            role: "button", name: "Save", sensitive: false,
          },
        }
      }
      if (body.action === "execute_click") {
        return env.execute ?? { ok: true, message: 'Clicked the button "Save" in Notepad.' }
      }
      return {}
    },
  }
  const window = Object.assign(new Emitter(), {
    history: {
      state: null,
      replaceState: (_a, _b, url) => { location.hash = ""; env.address = url },
      pushState(state) { this.state = state },
      back() { env.backs = (env.backs ?? 0) + 1; this.state = null; window.fire("popstate") },
    },
    open: (...args) => { env.opens.push(args); return env.popup }, focus() {},
    SpeechSynthesisUtterance: class {
      constructor(text) { this.text = text; this.volume = 1; this.rate = 1 }
    },
    speechSynthesis: {
      cancel() {},
      speak(utterance) {
        env.spoken.push(utterance)
        if (env.holdSpeech) env.speech = utterance
        else if (typeof utterance.onend === "function") utterance.onend()
      },
    },
  })
  if (extension) {
    const ext = {
      baseUrl: extension.baseUrl ?? "http://127.0.0.1:8787",
      token: extension.token ?? "test-token",
      isExtension: true,
      openUrl: async (url) => {
        env.openedUrls = [...(env.openedUrls ?? []), url]
        return "Opened in a new tab."
      },
      browserControl: async (args) => {
        env.browserCalls = [...(env.browserCalls ?? []), args]
        return "Searched for " + args.query + " in a new tab."
      },
      loadViewer: async (frame, filePath) => {
        env.viewerLoads = [...(env.viewerLoads ?? []), filePath]
        frame.srcdoc = "<!doctype html><body>" + filePath + "</body>"
        frame.fire("load")
      },
      onUnauthorized: () => { env.unauthorizedCalls = (env.unauthorizedCalls ?? 0) + 1 },
      onMicDenied: (error) => { env.micDeniedCalls++ ; env.micDeniedError = error },
      setStatus: (text, cls) => { env.statusUpdates = [...(env.statusUpdates ?? []), [text, cls]] },
    }
    window.VOICE_EXTENSION = ext
    env.extension = ext
  }
  const quick = source.replace("OPEN_WAIT_MS = 2500", "OPEN_WAIT_MS = 100")
  vm.runInNewContext(answerMs ? quick.replace(/ASK_ANSWER_MS = \d+/, "ASK_ANSWER_MS = " + answerMs) : quick, {
    window, document, location, AudioContext, AudioWorkletNode, WebSocket, MediaStream, RTCPeerConnection, URL, URLSearchParams, TextDecoder, setTimeout, clearTimeout,
    setInterval: (fn, ms) => { env.intervals[ms] = fn; return setInterval(fn, ms).unref() }, clearInterval, btoa, atob, encodeURIComponent,
    console: { log() {} }, requestAnimationFrame: () => 1, cancelAnimationFrame() {},
    localStorage: { getItem: (key) => env.stored[key] ?? null, setItem: (key, value) => { env.stored[key] = value }, removeItem: (key) => { delete env.stored[key] } },
    navigator: { mediaDevices: {
      enumerateDevices: async () => env.devices,
      getUserMedia: async (constraints) => {
        env.micConstraints.push(constraints)
        await sleep(env.micDelay)
        if (env.micError) throw env.micError
        const track = { enabled: true, live: true, label: "Test Microphone", getSettings: () => ({ sampleRate: 48000 }), stop() { this.live = false } }
        const stream = { track, getTracks: () => [track], getAudioTracks: () => [track] }
        env.streams.push(stream)
        return stream
      },
    } },
    fetch: async (input, options) => {
      let path = String(input)
      const base = "http://127.0.0.1:8787"
      if (path.startsWith(base)) path = path.slice(base.length) || "/"
      const body = options?.body ? JSON.parse(options.body) : undefined
      env.requests.push({ path, url: String(input), body, keepalive: options?.keepalive, headers: options?.headers })
      if (env.offline) throw new TypeError("Failed to fetch")
      if (env.unauthorized && path !== "/health" && path !== "/pair") {
        return { ok: false, status: 401, json: async () => ({ error: "not paired" }) }
      }
      const data = await replies[path](body)
      const ok = !data.error || data.state === "failed" // a failed task is still a good answer
      return { ok, status: ok ? 200 : 409, json: async () => data }
    },
  })
  env.openMics = () => env.streams.filter((stream) => stream.track.live).length
  env.openSockets = () => env.sockets.filter((socket) => socket.readyState === 1).length
  env.socket = () => env.sockets.at(-1)
  env.peer = () => env.peers.at(-1)
  env.channel = () => env.channels.at(-1)
  env.call = async () => {
    el("call").click()
    for (let i = 0; i < 100; i++) {
      await sleep(10)
      const status = el("status").textContent
      if (status === "Listening" || status === "Muted" || status === "Error" || status === "Paused") return
    }
  }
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
  // Wait for the boot lookup to finish; 10 ms can be too short on a slow runner.
  for (let i = 0; i < 100 && !/demo/.test(app.el("target").textContent); i++) await sleep(5)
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

test("ask_opencode links the request line to the OpenCode chat", async () => {
  const app = boot()
  await app.call()
  app.tool("ask_opencode", { request: "open the project summary" })
  await sleep(20)
  const links = app.el("transcript").querySelectorAll(".link-pill")
  assert.equal(links.length, 1)
  assert.equal(links[0].href, "opencode://session/ses_voice")
  assert.equal(links[0].textContent, "OpenCode ← open the project summary")
  assert.equal(links[0].target, undefined)
  const subtitles = app.el("transcript").querySelectorAll(".link-url")
  assert.equal(subtitles[0].textContent, "Open OpenCode chat")
  assert.equal(subtitles[0].href, "opencode://session/ses_voice")
  assert.equal(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result, "done")
})

test("the media tool sends normalized playback actions through the bridge", async () => {
  const app = boot({ platform: "windows" })
  await app.call()
  app.tool("media", { action: "skip_next", app: "Spotify" })
  await sleep(20)
  assert.equal(JSON.stringify(app.mediaCalls.at(-1)), JSON.stringify({ action: "next", app: "Spotify" }))
  assert.equal(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result, "Media next done.")
  assert.match(app.el("transcript").textContent, /Media: next \(Spotify\)/)
  app.tool("media", { action: "play_pause" })
  await sleep(20)
  assert.equal(JSON.stringify(app.mediaCalls.at(-1)), JSON.stringify({ action: "toggle" }))
  const before = app.mediaCalls.length
  app.tool("media", { action: "dance" })
  await sleep(20)
  assert.equal(app.mediaCalls.length, before)
  assert.match(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.error, /Unknown media action/)
})

test("the desktop tool reports windows, controls and folders through the bridge", async () => {
  const app = boot({ platform: "windows" })
  await app.call()
  app.tool("desktop", { action: "active_window" })
  await sleep(20)
  assert.deepEqual(app.desktopCalls.at(-1), { action: "active_window" })
  assert.equal(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result, "Notepad: Untitled - Notepad")
  assert.match(app.el("transcript").textContent, /Desktop: active window/)

  app.tool("desktop", { action: "list_windows" })
  await sleep(20)
  const windows = app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result
  assert.match(windows, /- Notepad: Untitled - Notepad \(active\)/)
  assert.match(windows, /- Calculator: Calculator/)

  app.tool("desktop", { action: "snapshot" })
  await sleep(20)
  const snapshot = app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result
  assert.match(snapshot, /Active window: Notepad — Untitled - Notepad/)
  assert.match(snapshot, /- button: Save/)
  assert.match(snapshot, /- checkbox: Wrap line/)
  assert.match(app.el("transcript").textContent, /Desktop: snapshot/)

  app.tool("desktop", { action: "open_folder", name: "downloads" })
  await sleep(20)
  assert.deepEqual(app.desktopCalls.at(-1), { action: "open_folder", folder: "downloads" })
  assert.equal(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result, "Opened Downloads folder.")

  const before = app.desktopCalls.length
  app.tool("desktop", { action: "format_disk" })
  await sleep(20)
  assert.equal(app.desktopCalls.length, before)
  assert.match(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.error, /Unknown desktop action/)
})

test("a desktop click waits for Allow once and sends only the prepared token", async () => {
  const app = boot({ platform: "windows" })
  await app.call()
  app.tool("desktop", { action: "click", name: "Save", role: "button", approved: true, token: "forged" })
  await sleep(20)
  assert.deepEqual(app.desktopCalls.map((call) => call.action), ["prepare_click"])
  assert.deepEqual(app.desktopCalls[0], { action: "prepare_click", name: "Save", role: "button" })
  assert.equal(app.socket().sent.some((message) => message.toolResponse), false)
  assert.match(app.el("transcript").textContent, /Desktop: click button "Save" in Notepad/)
  assert.equal(app.el("approvals").children.length, 1)
  const card = app.el("approvals").children[0]
  assert.match(card.textContent, /Allow desktop action in Notepad\?/)
  assert.match(card.textContent, /click button "Save"/)
  assert.match(card.textContent, /Window: Untitled - Notepad/)
  const buttons = card.children.at(-1).children
  assert.deepEqual(buttons.map((button) => button.textContent), ["Allow once", "Reject"])
  buttons[0].click()
  await sleep(20)
  assert.deepEqual(app.desktopCalls.map((call) => call.action), ["prepare_click", "execute_click"])
  assert.deepEqual(app.desktopCalls[1], { action: "execute_click", token: "tok_1" })
  assert.equal(app.el("approvals").children.length, 0)
  const response = app.socket().sent.at(-1).toolResponse.functionResponses[0].response
  assert.equal(response.result, 'Clicked the button "Save" in Notepad.')
})

test("rejecting a desktop action never executes it and warns on sensitive names", async () => {
  const app = boot({ platform: "windows" })
  app.prepare = {
    ok: true,
    token: "tok_2",
    preview: {
      action: "click", app: "Notepad", title: "Untitled - Notepad",
      role: "button", name: "Delete", sensitive: true,
    },
  }
  await app.call()
  app.tool("desktop", { action: "click", name: "Delete" })
  await sleep(20)
  const card = app.el("approvals").children[0]
  assert.match(card.textContent, /Warning: this control name looks sensitive/)
  const buttons = card.children.at(-1).children
  buttons[1].click()
  await sleep(20)
  assert.deepEqual(app.desktopCalls.map((call) => call.action), ["prepare_click"])
  assert.equal(app.el("approvals").children.length, 0)
  const response = app.socket().sent.at(-1).toolResponse.functionResponses[0].response
  assert.match(response.error, /rejected the desktop action/)
})

test("ending a call cancels a pending desktop approval", async () => {
  const app = boot({ platform: "windows" })
  await app.call()
  app.tool("desktop", { action: "click", name: "Save" })
  await sleep(20)
  assert.equal(app.el("approvals").children.length, 1)
  app.el("end").click()
  await sleep(20)
  assert.equal(app.el("approvals").children.length, 0)
  assert.deepEqual(app.desktopCalls.map((call) => call.action), ["prepare_click"])
  app.el("approvals").children[0]?.children.at(-1)?.children[0]?.click()
  await sleep(20)
  assert.deepEqual(app.desktopCalls.map((call) => call.action), ["prepare_click"])
})

test("the GPT-Live router handles desktop awareness and approved clicks", async () => {
  const app = bootGpt("windows", {})
  await app.call()
  const channel = app.channel()
  const cases = [
    ["What's the active window?", "active_window"],
    ["List open windows", "list_windows"],
    ["What buttons are on screen?", "snapshot"],
    ["Open downloads folder", "open_folder"],
  ]
  let start = 0
  for (let i = 0; i < cases.length; i++) {
    const [phrase, action] = cases[i]
    channel.receive({ type: "session.input_transcript.delta", delta: phrase, start_ms: start, end_ms: start + 500 })
    channel.receive({
      type: "session.delegation.created",
      offset_ms: start + 500,
      delegation: { id: "d" + i, type: "delegation", target: "client" },
    })
    await sleep(25)
    assert.equal(app.desktopCalls.at(-1).action, action, phrase)
    start += 3000
  }
  channel.receive({ type: "session.input_transcript.delta", delta: "Click the Save button", start_ms: start, end_ms: start + 500 })
  channel.receive({
    type: "session.delegation.created",
    offset_ms: start + 500,
    delegation: { id: "d-click", type: "delegation", target: "client" },
  })
  await sleep(25)
  assert.deepEqual(app.desktopCalls.at(-1), { action: "prepare_click", name: "Save", role: "button" })
  const card = app.el("approvals").children[0]
  assert.match(card.textContent, /Allow desktop action in Notepad/)
  card.children.at(-1).children[0].click()
  await sleep(25)
  assert.deepEqual(app.desktopCalls.at(-1), { action: "execute_click", token: "tok_1" })
  assert.match(app.el("transcript").textContent, /Desktop: click button "Save" in Notepad/)
  assert.equal(
    channel.sent.some(
      (message) =>
        message.type === "session.commentary.append" &&
        /Clicked the button "Save" in Notepad\./.test(message.content),
    ),
    true,
  )
  app.el("end").click()
})

test("the microphone picker lists input devices and passes the chosen device to getUserMedia", async () => {
  const devices = [
    { kind: "audioinput", deviceId: "mic-k66", label: "Microphone (K66)" },
    { kind: "audioinput", deviceId: "mic-g433", label: "Microphone (G433 Gaming Headset)" },
  ]
  const app = boot({ platform: "windows", devices })
  await sleep(20)
  const select = app.el("mic-device")
  assert.equal(select.hidden, false)
  assert.deepEqual(select.children.map((option) => option.value), ["", "mic-k66", "mic-g433"])
  assert.match(select.children[2].textContent, /G433/)
  select.value = "mic-g433"
  select.fire("change")
  assert.equal(app.stored["voice-mic-id"], "mic-g433")
  await app.call()
  assert.equal(app.micConstraints.length, 1)
  assert.equal(app.micConstraints[0].audio.deviceId.exact, "mic-g433")
  assert.equal(app.micConstraints[0].audio.echoCancellation, true)
})

test("the microphone picker falls back to the default when the saved device is missing", async () => {
  const app = boot({ platform: "windows" })
  await sleep(20)
  assert.equal(app.el("mic-device").hidden, true)
  assert.equal(app.el("mic-device").children[0].textContent, "Mic: default")
})

test("Local voice transcribes with local Whisper, runs local tools and stays listening until stopped", async () => {
  const app = boot({ platform: "windows" })
  app.transcribe = { ok: true, text: "open downloads folder" }
  await sleep(10) // no call: local voice must work without a Gemini/GPT-Live session
  app.el("local-voice").click()
  await sleep(20)
  assert.equal(app.el("local-voice").textContent, "Stop local")
  assert.equal(app.el("status").textContent, "Listening (local)…")
  assert.equal(app.requests.some((r) => r.path === "/whisper?warm=1"), true)
  const loud = new Int16Array(640).fill(2500)
  const quiet = new Int16Array(640)
  const speakOnce = () => {
    for (let i = 0; i < 3; i++) app.mic.port.onmessage({ data: loud.buffer.slice(0) })
    for (let i = 0; i < 22; i++) app.mic.port.onmessage({ data: quiet.buffer.slice(0) })
  }
  speakOnce()
  // Audio that arrives while the command is being handled is ignored.
  speakOnce()
  await sleep(40)
  assert.equal(app.transcribeCalls.length, 1)
  const wav = Buffer.from(app.transcribeCalls[0].audio, "base64")
  assert.equal(wav.subarray(0, 4).toString(), "RIFF")
  assert.equal(wav.readUInt32LE(24), 16000)
  assert.equal(wav.readUInt16LE(22), 1)
  assert.equal(wav.length > 44, true)
  assert.deepEqual(app.desktopCalls.at(-1), { action: "open_folder", folder: "downloads" })
  // After answering it listens again automatically and the toggle stays on.
  assert.equal(app.el("status").textContent, "Listening (local)…")
  assert.equal(app.el("local-voice").textContent, "Stop local")
  assert.equal(app.openMics(), 1)
  assert.match(app.el("transcript").textContent, /open downloads folder/)
  assert.equal(app.spoken.length > 0, true)
  assert.match(app.spoken.at(-1).text, /Opened Downloads folder\./)
  // A second command works without pressing the button again.
  speakOnce()
  await sleep(40)
  assert.equal(app.transcribeCalls.length, 2)
  assert.equal(app.desktopCalls.length, 2)
  assert.match(app.el("status").textContent, /Listening \(local\)/)
  // Pressing the button again stops listening and closes the microphone.
  app.el("local-voice").click()
  await sleep(10)
  assert.equal(app.el("status").textContent, "Ready")
  assert.equal(app.el("local-voice").textContent, "Local voice")
  assert.equal(app.openMics(), 0)
  // It never opened a live Gemini/GPT-Live session.
  assert.equal(app.requests.some((r) => r.path === "/voice"), false)
  assert.equal(app.requests.some((r) => r.path === "/session"), false)
})

test("Local voice stays paused while its reply is spoken, then listens again", async () => {
  const app = boot({ platform: "windows" })
  app.holdSpeech = true
  app.transcribe = { ok: true, text: "open downloads folder" }
  await sleep(10)
  app.el("local-voice").click()
  await sleep(20)
  const loud = new Int16Array(640).fill(2500)
  const quiet = new Int16Array(640)
  const speakOnce = () => {
    for (let i = 0; i < 3; i++) app.mic.port.onmessage({ data: loud.buffer.slice(0) })
    for (let i = 0; i < 22; i++) app.mic.port.onmessage({ data: quiet.buffer.slice(0) })
  }
  speakOnce()
  await sleep(40)
  assert.equal(app.transcribeCalls.length, 1)
  assert.ok(app.speech)
  assert.equal(app.el("status").textContent, "Working…")
  // Reply audio must not trigger another command while it is speaking.
  speakOnce()
  await sleep(20)
  assert.equal(app.transcribeCalls.length, 1)
  app.speech.onend()
  await sleep(20)
  assert.equal(app.el("status").textContent, "Listening (local)…")
  speakOnce()
  await sleep(40)
  assert.equal(app.transcribeCalls.length, 2)
  app.el("local-voice").click()
  await sleep(10)
  assert.equal(app.openMics(), 0)
})

test("changing the microphone during Local voice keeps it listening on the new device", async () => {
  const devices = [
    { kind: "audioinput", deviceId: "mic-k66", label: "Microphone (K66)" },
    { kind: "audioinput", deviceId: "mic-g433", label: "Microphone (G433 Gaming Headset)" },
  ]
  const app = boot({ platform: "windows", devices })
  await sleep(20)
  app.el("local-voice").click()
  await sleep(20)
  assert.equal(app.el("local-voice").textContent, "Stop local")
  assert.equal(app.openMics(), 1)
  app.el("mic-device").value = "mic-g433"
  app.el("mic-device").fire("change")
  await sleep(20)
  assert.equal(app.el("local-voice").textContent, "Stop local")
  assert.equal(app.el("status").textContent, "Listening (local)…")
  assert.equal(app.micConstraints.length, 2)
  assert.equal(app.micConstraints[1].audio.deviceId.exact, "mic-g433")
  assert.equal(app.openMics(), 1)
  assert.equal(app.stored["voice-mic-id"], "mic-g433")
  app.el("local-voice").click()
  await sleep(10)
  assert.equal(app.openMics(), 0)
})

test("Local voice ignores Whisper blank-audio markers and keeps listening", async () => {
  const app = boot({ platform: "windows" })
  app.transcribe = { ok: true, text: "[BLANK_AUDIO]" }
  await sleep(10)
  app.el("local-voice").click()
  await sleep(20)
  const loud = new Int16Array(640).fill(2500)
  const quiet = new Int16Array(640)
  const speakOnce = () => {
    for (let i = 0; i < 3; i++) app.mic.port.onmessage({ data: loud.buffer.slice(0) })
    for (let i = 0; i < 22; i++) app.mic.port.onmessage({ data: quiet.buffer.slice(0) })
  }
  speakOnce()
  await sleep(40)
  assert.equal(app.transcribeCalls.length, 1)
  assert.equal(app.requests.some((r) => r.path === "/ask"), false)
  assert.equal(app.requests.some((r) => r.path === "/desktop"), false)
  assert.doesNotMatch(app.el("transcript").textContent, /BLANK_AUDIO/)
  assert.equal(app.el("status").textContent, "Listening (local)…")
  assert.equal(app.el("local-voice").textContent, "Stop local")
  // A real command after the ignored marker still works.
  app.transcribe = { ok: true, text: "open downloads folder" }
  speakOnce()
  await sleep(40)
  assert.equal(app.transcribeCalls.length, 2)
  assert.deepEqual(app.desktopCalls.at(-1), { action: "open_folder", folder: "downloads" })
  app.el("local-voice").click()
  await sleep(10)
  assert.equal(app.openMics(), 0)
})

test("Local voice reports when local Whisper is not installed without using the microphone", async () => {
  const app = boot({ platform: "windows" })
  app.whisper = { available: false, kind: "local", reason: "Local Whisper is not installed." }
  await sleep(10)
  app.el("local-voice").click()
  await sleep(20)
  assert.match(app.el("error").textContent, /Local Whisper is not installed/)
  assert.equal(app.el("status").textContent, "Error")
  assert.equal(app.streams.length, 0)
  assert.equal(app.el("local-voice").textContent, "Local voice")
  assert.match(app.spoken.at(-1).text, /Local Whisper is not installed/)
})

test("Local voice can ask OpenCode and speaks the answer", async () => {
  const app = boot({ platform: "windows" })
  app.transcribe = { ok: true, text: "ask opencode what is in the project" }
  app.ask = async () => ({ text: "It is the my_voiceCode app." })
  await sleep(10)
  app.el("local-voice").click()
  await sleep(20)
  const loud = new Int16Array(640).fill(2500)
  const quiet = new Int16Array(640)
  for (let i = 0; i < 3; i++) app.mic.port.onmessage({ data: loud.buffer.slice(0) })
  for (let i = 0; i < 22; i++) app.mic.port.onmessage({ data: quiet.buffer.slice(0) })
  await sleep(80)
  assert.equal(app.requests.some((r) => r.path === "/ask"), true)
  assert.match(app.el("transcript").textContent, /my_voiceCode app/)
  assert.match(app.spoken.at(-1).text, /my_voiceCode app/)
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
  assert.match(sent.at(-1).realtimeInput.text, /run tests[\s\S]*all green/)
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
  assert.equal(app.socket().sent.some((m) => m.realtimeInput || m.toolResponse), false)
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
  assert.deepEqual(app.requests.filter((r) => r.path === "/session").at(-1).body, { history: true })
  const { turns, turnComplete } = app.socket().sent[1].clientContent
  assert.deepEqual([turns, turnComplete], [[{ role: "model", parts: [{ text: "See ~/a/b.md now" }] }], true])
})

test("files open inside the app, not in an unpaired window", async () => {
  const app = boot()
  await app.call()
  app.socket().receive({ serverContent: { outputTranscription: { text: "See ~/a/b.md now" } } })
  const [view] = app.el("transcript").querySelectorAll(".file-link")
  assert.deepEqual([view.textContent, view.target], ["View file", undefined])
  app.opens.length = 0
  view.click()
  assert.deepEqual([app.el("viewer").open, app.frames(), app.opens.length], [true, ["/view?path=~%2Fa%2Fb.md"], 0])
  assert.equal(app.openMics(), 1)
  app.el("viewer-close").click()
  assert.deepEqual([app.el("viewer").open, app.frames(), app.backs], [false, [], 1])
  view.click()
  app.back() // the phone's Back
  assert.deepEqual([app.el("viewer").open, app.frames(), app.backs, app.openMics()], [false, [], 2, 1])
})

test("links inside the file viewer do not add to the history", async () => {
  const app = boot()
  await app.call()
  app.tool("open_url", { url: "http://127.0.0.1:8787/view?path=x" })
  await sleep(10)
  const [frame] = app.el("viewer").children
  const went = []
  let click
  frame.contentWindow = { location: { replace: (url) => went.push(url) } }
  frame.contentDocument = { addEventListener: (_name, fn) => { click = fn } }
  frame.fire("load")
  click({ target: { closest: () => ({ href: "http://127.0.0.1:8787/view?path=y" }) }, preventDefault() {} })
  click({ target: { closest: () => null } })
  click({ target: { closest: () => ({ href: "http://127.0.0.1:8787/open-file?path=y" }) }, preventDefault() {} })
  assert.deepEqual(went, ["http://127.0.0.1:8787/view?path=y"])
  await sleep(10)
  assert.deepEqual(app.requests.at(-1).body, { path: "y" })
  await sleep(200)
  assert.deepEqual([app.el("viewer").open, /Appear on top/.test(app.el("error").textContent)], [false, true])
})

test("a launch that Android blocks is reported, not called opened", async () => {
  const app = boot()
  await app.call()
  app.socket().receive({ serverContent: { outputTranscription: { text: "See ~/a now" } } })
  const open = app.el("transcript").querySelectorAll(".file-link")[1]
  assert.equal(open.textContent, "Open in app")
  open.click()
  await sleep(200)
  assert.match(app.el("error").textContent, /Appear on top/)
  assert.equal(open.textContent, "Open in app")

  app.tool("open_file", { path: "~/a" })
  app.document.visibilityState = "hidden" // the other app came up
  await sleep(20)
  assert.equal(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result, "Opened a")
})

test("links to the app's own file viewer open inside the app too", async () => {
  const app = boot()
  await app.call()
  const own = "http://127.0.0.1:8787/view?path=%2Fhome%2Fa%20b"
  const others = ["https://example.com/view?path=x", "http://127.0.0.1:3000/view?path=x", "http://127.0.0.1:8787/other"]
  app.socket().receive({ serverContent: { outputTranscription: { text: `[View folder](${own}) ${others.join(" ")} end` } } })
  const links = app.el("transcript").querySelectorAll(".inline-link")
  assert.equal(links.length, 4)
  let stopped = 0
  for (const link of links.slice(1)) link.fire("click", { preventDefault: () => { stopped++ } })
  assert.deepEqual([stopped, app.el("viewer").open], [0, false])
  links[0].fire("click", { preventDefault: () => { stopped++ } })
  assert.deepEqual([stopped, app.el("viewer").open, app.frames()], [1, true, ["/view?path=%2Fhome%2Fa%20b"]])

  app.el("viewer-close").click()
  app.opens.length = 0
  app.tool("open_url", { url: own })
  await sleep(10)
  assert.deepEqual([app.el("viewer").open, app.opens.length], [true, 0])
})

test("a permission request closes the file viewer that would cover it", async () => {
  const app = boot()
  app.ask = () => new Promise(() => {})
  app.approval = sleep(20).then(() => ({ permissions: [{ id: "per_1", action: "shell", resources: ["x"], message: null }] }))
  await app.call()
  app.el("viewer").showModal()
  app.tool("ask_opencode", { request: "x" })
  await sleep(40)
  assert.deepEqual([app.el("viewer").open, app.el("approvals").children.length], [false, 1])
})

test("pairing link is exchanged and removed from the address", async () => {
  const app = boot({ hash: "#pair=abc-123_x" })
  await sleep(10)
  assert.deepEqual(app.requests.map((r) => r.path), ["/health", "/pair", "/target"])
  assert.equal(app.requests[1].body.token, "abc-123_x")
  assert.equal(app.address, "/")
})

test("on Windows a call does not open the helper tab", async () => {
  const app = boot({ platform: "windows" })
  await app.call()
  assert.equal(app.opens.length, 0)
  assert.equal(app.el("status").textContent, "Listening")
})

test("on Windows the header shows only the folder name", async () => {
  const app = boot({ platform: "windows" })
  app.target = { sessionID: "ses_1", agent: "voice-readonly", directory: "C:\\Projects\\my_voiceCode" }
  app.focus()
  await sleep(10)
  const text = app.el("target").textContent
  assert.match(text, /my_voiceCode/)
  assert.doesNotMatch(text, /Projects|C:/)
})

test("on Windows opening a file does not wait for the page to hide", async () => {
  const app = boot({ platform: "windows" })
  await app.call()
  app.socket().receive({ serverContent: { outputTranscription: { text: "See ~/a now" } } })
  const open = app.el("transcript").querySelectorAll(".file-link")[1]
  open.click()
  await sleep(20) // shorter than the test's Android launch timeout
  assert.equal(open.textContent, "Opened")
  assert.equal(app.el("error").textContent, "")
})

test("on Windows links open through the bridge, not a pop-up", async () => {
  const app = boot({ platform: "windows" })
  await app.call()
  app.popup = { location: {}, document: null }
  app.tool("open_url", { url: "https://example.com" })
  await sleep(20)
  assert.equal(app.opens.length, 0)
  assert.equal(app.requests.filter((r) => r.path === "/open-url").length, 1)
  const result = app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result
  assert.match(result, /default browser/)
  assert.doesNotMatch(result, /Chrome/)
})

test("on Windows the header lists sessions and posts the chosen one", async () => {
  const app = boot({ platform: "windows" })
  app.sessions = {
    sessions: [
      { sessionID: "ses_1", title: "One", directory: "C:\\p\\one", running: true, chosen: false },
      { sessionID: "ses_2", title: "Two", directory: "C:\\p\\two", running: false, chosen: false },
    ],
    chosen: null,
  }
  await sleep(20)
  const select = app.el("sessions")
  assert.equal(select.hidden, false)
  assert.deepEqual(select.children.map((option) => option.value), ["", "ses_1", "ses_2"])
  assert.equal(select.value, "")
  assert.match(select.children[1].textContent, /one/)
  assert.match(select.children[1].textContent, /running/)
  select.value = "ses_2"
  select.fire("change")
  await sleep(20)
  const posts = () => app.requests.filter((r) => r.path === "/target" && r.body && "sessionID" in r.body).map((r) => r.body)
  assert.deepEqual(posts(), [{ sessionID: "ses_2" }])
  select.value = ""
  select.fire("change")
  await sleep(20)
  assert.deepEqual(posts(), [{ sessionID: "ses_2" }, { sessionID: null }])
})

test("on Windows an unreachable bridge gets Windows advice", async () => {
  const app = boot({ platform: "windows" })
  await sleep(10)
  app.offline = true
  await app.call()
  assert.match(app.el("error").textContent, /Start the bridge/)
  assert.doesNotMatch(app.el("error").textContent, /Termux/)
})

test("on macOS the desktop behavior and session picker match Windows", async () => {
  const app = boot({ platform: "macos" })
  app.sessions = {
    sessions: [
      { sessionID: "ses_1", title: "One", directory: "/Users/me/one", running: true, chosen: false },
      { sessionID: "ses_2", title: "Two", directory: "/Users/me/two", running: false, chosen: false },
    ],
    chosen: null,
  }
  await app.call()
  assert.equal(app.opens.length, 0) // no helper tab
  assert.equal(app.el("status").textContent, "Listening")
  assert.ok(app.requests.some((r) => r.path === "/voice"))
  const select = app.el("sessions")
  assert.equal(select.hidden, false)
  assert.deepEqual(select.children.map((option) => option.value), ["", "ses_1", "ses_2"])
  const popup = { location: {}, document: null }
  app.popup = popup
  app.tool("open_url", { url: "https://example.com" })
  await sleep(20)
  assert.equal(app.opens.length, 0)
  assert.equal(app.requests.filter((r) => r.path === "/open-url").length, 1)
  const result = app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result
  assert.match(result, /default browser/)
  assert.match(result, /click the link/)
  assert.doesNotMatch(result, /Chrome/)
  app.socket().receive({ serverContent: { outputTranscription: { text: "Open /Users/me/notes.txt" } } })
  app.tool("open_file", { path: "~/notes.txt" })
  await sleep(20)
  assert.equal(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result, "Opened a")
})

test("on macOS GPT-Live is chosen when OpenCode does not offer Gemini", async () => {
  const app = bootGpt("macos", null)
  await app.call()
  assert.equal(app.el("status").textContent, "Listening")
  const session = app.requests.find((r) => r.path === "/session")
  assert.equal(session.body.engine, "gpt-live")
  assert.equal(session.body.browser, undefined)
  app.el("end").click()
  await sleep(15)
})

test("on macOS approval wording says click", async () => {
  const app = boot({ platform: "macos" })
  let finish
  app.ask = () => new Promise((resolve) => { finish = resolve })
  app.approval = Promise.resolve({ permissions: [{ id: "per_1", action: "shell", resources: ["rm -rf build"], message: null }] })
  await app.call()
  app.tool("ask_opencode", { request: "clean" })
  await sleep(20)
  assert.match(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result, /click Allow or Reject/)
  finish({ text: "cleaned" })
  await sleep(20)
})

test("Windows paths are recognised in transcripts", async () => {
  const app = boot({ platform: "windows" })
  await app.call()
  const text =
    "See C:\\Projects\\app\\main.ts and C:/Users/me/notes.md and src\\lib\\a.ts " +
    "and `C:\\Program Files\\My App\\readme.txt`."
  app.socket().receive({ serverContent: { outputTranscription: { text } } })
  const buttons = app.el("transcript").querySelectorAll(".file-link")
  assert.equal(buttons.length, 8) // View file + Open in app for four paths
  const expected = [
    "C:\\Projects\\app\\main.ts",
    "C:/Users/me/notes.md",
    "src\\lib\\a.ts",
    "C:\\Program Files\\My App\\readme.txt",
  ]
  for (let index = 0; index < expected.length; index++) {
    buttons[index * 2].click()
    assert.equal(app.frames().at(-1), "/view?path=" + encodeURIComponent(expected[index]))
  }
})

test("the extension mode calls the bridge URL with the pairing token header", async () => {
  const app = boot({ platform: "windows", extension: { baseUrl: "http://127.0.0.1:8787", token: "secret-token" } })
  await app.call()
  await sleep(10)
  const expected = ["/health", "/target", "/session", "/call"]
  for (const path of expected) {
    const request = app.requests.find((r) => r.path === path)
    assert.ok(request, path)
    assert.ok(request.url.startsWith("http://127.0.0.1:8787/"), request.url)
    assert.equal(request.headers["X-Voice-Token"], "secret-token", path)
  }
  assert.equal(app.requests.find((r) => r.path === "/session").headers["X-Voice"], "1")
  assert.ok(app.statusUpdates.some(([text, cls]) => text === "Listening" && cls === "live"))
  app.el("end").click()
  await sleep(10)
})

test("the extension opens links and maps in browser tabs, not the OS browser", async () => {
  const app = boot({ platform: "windows", extension: {} })
  await app.call()
  app.tool("open_url", { url: "https://example.com" })
  await sleep(20)
  assert.deepEqual(app.openedUrls, ["https://example.com"])
  assert.equal(app.requests.some((r) => r.path === "/open-url"), false)
  assert.equal(app.opens.length, 0)
  assert.match(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result, /new tab/)
  app.tool("open_maps", { destination: "Birmingham New Street" })
  await sleep(20)
  assert.equal(app.openedUrls.length, 2)
  assert.match(app.openedUrls[1], /destination=Birmingham%20New%20Street/)
  assert.equal(app.requests.some((r) => r.path === "/open-maps"), false)
})

test("the extension asks for the browser tool and runs it through its hook", async () => {
  const app = boot({ platform: "windows", extension: {} })
  await app.call()
  assert.deepEqual(app.requests.find((r) => r.path === "/session").body, { history: false, browser: true })
  app.tool("browser", { action: "search", query: "weather" })
  await sleep(20)
  assert.equal(JSON.stringify(app.browserCalls), JSON.stringify([{ action: "search", query: "weather" }]))
  const response = app.socket().sent.at(-1).toolResponse.functionResponses[0].response
  assert.equal(response.result, "Searched for weather in a new tab.")
  assert.match(app.el("transcript").textContent, /Browser: search weather/)
})

test("the extension file viewer fetches through the token-aware hook", async () => {
  const app = boot({ platform: "windows", extension: {} })
  await app.call()
  app.socket().receive({ serverContent: { outputTranscription: { text: "See ~/a/b.md now" } } })
  const [view] = app.el("transcript").querySelectorAll(".file-link")
  view.click()
  await sleep(10)
  assert.equal(app.el("viewer").open, true)
  assert.deepEqual(app.viewerLoads, ["~/a/b.md"])
  const frame = app.el("viewer").children[0]
  assert.match(frame.srcdoc, /~\/a\/b\.md/)
  let click
  frame.contentDocument = { addEventListener: (_name, fn) => { click = fn } }
  frame.contentWindow = { location: { replace() { throw new Error("should not navigate the iframe") } } }
  frame.fire("load")
  click({ target: { closest: () => ({ href: "http://127.0.0.1:8787/view?path=~/c.txt" }) }, preventDefault() {} })
  await sleep(10)
  assert.deepEqual(app.viewerLoads, ["~/a/b.md", "~/c.txt"])
  click({ target: { closest: () => ({ href: "http://127.0.0.1:8787/open-file?path=~/x" }) }, preventDefault() {} })
  await sleep(20)
  const open = app.requests.filter((r) => r.path === "/open-file").at(-1)
  assert.deepEqual(open.body, { path: "~/x" })
  assert.equal(open.headers["X-Voice-Token"], "test-token")
})

test("the extension asks to pair again when the bridge returns 401", async () => {
  const app = boot({ platform: "windows", extension: {}, unauthorized: true })
  await sleep(30)
  assert.ok(app.unauthorizedCalls >= 1)
  const target = app.requests.find((r) => r.path === "/target")
  assert.equal(target.headers["X-Voice-Token"], "test-token")
})

test("service worker handles only the app shell", () => {
  const handlers = {}
  vm.runInNewContext(worker, {
    URL, Response: { error() {} }, caches: { open: async () => ({ put() {} }) },
    fetch: async () => ({ ok: false }),
    self: { location: { origin: "http://x", href: "http://x/sw.js?v=7" }, addEventListener: (name, fn) => { handlers[name] = fn } },
  })
  const handled = (path) => {
    let hit = false
    handlers.fetch({ request: { method: "GET", url: "http://x" + path }, respondWith: () => { hit = true } })
    return hit
  }
  assert.deepEqual(["/", "/icons/icon-192.png", "/app.js?v=7", "/mic-worklet.js"].map(handled), [true, true, true, true])
  assert.deepEqual(["/ask?job=x&seen=1", "/target", "/state", "/view?path=x", "/open-file?path=x"].map(handled), [false, false, false, false, false])
})

test("the version comes from one place", () => {
  assert.equal(boot().el("version").textContent, "v99")
  const page = readFileSync(new URL("../shared/web/index.html", import.meta.url), "utf8")
  assert.equal(page.match(/v=?\d{2,}/g).length, 1)
})

test("microphone chunks are sent as they are, and not while muted", async () => {
  const app = boot()
  await app.call()
  assert.deepEqual([app.worklet, app.processor], ["/mic-worklet.js", "mic"])
  const before = app.socket().sent.length
  app.mic.port.onmessage({ data: new Int16Array([1, -2]).buffer })
  assert.deepEqual(app.socket().sent.at(-1).realtimeInput.audio, { mimeType: "audio/pcm;rate=16000", data: "AQD+/w==" })
  app.el("mute").click()
  app.mic.port.onmessage({ data: new Int16Array([1]).buffer })
  assert.equal(app.socket().sent.length, before + 1)
})

test("the microphone worklet converts and clips samples in 40 ms chunks", () => {
  let Processor
  const sent = []
  vm.runInNewContext(readFileSync(new URL("../shared/web/mic-worklet.js", import.meta.url), "utf8"), {
    AudioWorkletProcessor: class { port = { postMessage: (data) => sent.push(new Int16Array(data.slice(0))) } },
    registerProcessor: (_name, type) => { Processor = type }, Int16Array,
  })
  const mic = new Processor()
  assert.equal(mic.process([[]]), true) // no microphone input yet
  const block = new Float32Array(128).fill(0.5)
  block[0] = 2
  block[1] = -2
  for (let i = 0; i < 10; i++) mic.process([[block]])
  assert.deepEqual(sent.map((chunk) => chunk.length), [640, 640])
  assert.deepEqual([...sent[0].slice(0, 3)], [32767, -32768, 16383])
})

test("a dropped call resumes the same Gemini session", async () => {
  const app = boot()
  await app.call()
  app.socket().receive({ serverContent: { outputTranscription: { text: "Hi" } } })
  app.socket().receive({ sessionResumptionUpdate: { resumable: true, newHandle: "h1" } })
  app.socket().receive({ sessionResumptionUpdate: { resumable: false } })
  app.socket().drop(1006)
  await sleep(RECONNECT)
  assert.deepEqual(app.requests.filter((r) => r.path === "/session").at(-1).body, { resume: "h1" })
  assert.equal(app.socket().sent.some((m) => m.clientContent), false)
  app.el("end").click()
  await app.call()
  assert.deepEqual(app.requests.filter((r) => r.path === "/session").at(-1).body, { history: true })
})

test("if the session cannot be resumed, the transcript is used instead", async () => {
  const app = boot()
  await app.call()
  app.socket().receive({ serverContent: { outputTranscription: { text: "Hi" } } })
  app.socket().receive({ sessionResumptionUpdate: { resumable: true, newHandle: "expired" } })
  app.refuse = 1
  app.socket().drop(1006)
  await sleep(RECONNECT + 60)
  assert.deepEqual(app.requests.filter((r) => r.path === "/session").slice(-2).map((r) => r.body), [{ resume: "expired" }, { history: true }])
  assert.equal(app.el("status").textContent, "Listening")
})

test("a planned disconnect by Gemini is bridged without ending the call", async () => {
  const app = boot()
  await app.call()
  app.el("mute").click()
  app.socket().receive({ sessionResumptionUpdate: { resumable: true, newHandle: "h2" } })
  app.socket().receive({ goAway: { timeLeft: "10s" } })
  await sleep(60)
  assert.deepEqual([app.sockets.length, app.openSockets(), app.openMics(), app.el("status").textContent], [2, 1, 1, "Muted"])
})

test("a long task lets the conversation carry on and reports back later", async () => {
  const app = boot({ answerMs: 30 })
  let finish
  app.ask = () => new Promise((resolve) => { finish = resolve })
  await app.call()
  app.tool("ask_opencode", { request: "big refactor" })
  await sleep(60)
  const reply = app.socket().sent.at(-1).toolResponse.functionResponses[0]
  assert.deepEqual([reply.id, Object.keys(reply.response)], ["1", ["result"]])
  assert.match(reply.response.result, /still working/)
  finish({ text: "refactored" })
  await sleep(20)
  assert.match(app.socket().sent.at(-1).realtimeInput.text, /big refactor[\s\S]*refactored/)
  assert.equal(app.socket().sent.filter((m) => m.toolResponse).length, 1)
})

test("a failed task is reported as a failure", async () => {
  const app = boot()
  app.ask = async () => ({ error: "wait failed" })
  await app.call()
  app.tool("ask_opencode", { request: "x" })
  await sleep(20)
  assert.deepEqual(app.socket().sent.at(-1).toolResponse.functionResponses[0].response, { error: "wait failed" })
})

function bootGpt(platform = "windows", extension = {}, answerMs) {
  const app = boot({ platform, extension, answerMs })
  app.voice = { engine: "gpt-live", model: "gpt-live-1.1", transport: "webrtc" }
  app.sessionResponse = () => ({
    data: {
      transport: { type: "webrtc", sdp: "v=0 answer" },
      engine: "gpt-live",
      model: "gpt-live-1.1",
    },
  })
  return app
}

test("GPT-Live connects over WebRTC when Gemini is not available", async () => {
  const app = bootGpt("windows", {})
  await app.call()
  assert.equal(app.el("status").textContent, "Listening")
  assert.equal(app.sockets.length, 0)
  const session = app.requests.find((r) => r.path === "/session")
  assert.equal(session.body.engine, "gpt-live")
  assert.equal(session.body.sdp, "v=0 test offer")
  assert.equal(session.body.browser, true)
  const peer = app.peer()
  assert.equal(peer.options.iceServers[0].urls, "stun:stun.l.google.com:19302")
  assert.equal(peer.addedTracks.length, 1)
  assert.equal(peer.addedTracks[0][1], app.streams.at(-1))
  assert.equal(peer.channels[0].label, "oai-events")
  assert.equal(peer.remoteDescription.sdp, "v=0 answer")
  app.el("end").click()
  await sleep(15)
  assert.equal(app.openMics(), 0)
  assert.equal(app.el("status").textContent, "Ready")
  assert.equal(app.channel().sent.at(-1).type, "session.close")
  assert.equal(app.peer().closed, true)
})

test("GPT-Live remote audio plays through a media element on WebRTC's stream", async () => {
  const app = bootGpt("windows", {})
  await app.call()
  const remoteTrack = { kind: "audio", enabled: true }
  const remoteStream = { id: "realtimeapi", getTracks: () => [remoteTrack] }
  app.peer().ontrack({ track: remoteTrack, streams: [remoteStream] })
  await sleep(5)
  const sink = app.document.body.children.find((child) => child.tag === "audio")
  assert.ok(sink)
  assert.equal(sink.srcObject, remoteStream)
  assert.equal(sink.muted, false)
  assert.equal(sink.played, true)
  assert.ok(sink.volume > 0 && sink.volume <= 1)
  assert.equal(app.mediaStreams.includes(remoteStream), false)
  app.el("end").click()
  await sleep(15)
  assert.equal(sink.paused, true)
  assert.equal(sink.srcObject, null)
  assert.equal(app.document.body.children.includes(sink), false)
})

test("GPT-Live falls back to a muted sink and Web Audio when autoplay is blocked", async () => {
  const app = bootGpt("windows", {})
  app.autoplayBlocked = true
  await app.call()
  const remoteTrack = { kind: "audio", enabled: true }
  const remoteStream = { id: "realtimeapi", getTracks: () => [remoteTrack] }
  app.peer().ontrack({ track: remoteTrack, streams: [remoteStream] })
  await sleep(10)
  const sink = app.document.body.children.find((child) => child.tag === "audio")
  assert.ok(sink)
  assert.equal(sink.srcObject, remoteStream)
  assert.equal(sink.muted, true)
  assert.equal(sink.played, true)
  assert.equal(app.mediaStreams.includes(remoteStream), true)
  app.el("end").click()
})

test("GPT-Live transcript deltas appear and speaking returns to listening", async () => {
  const app = bootGpt("windows", {})
  await app.call()
  const channel = app.channel()
  channel.receive({ type: "session.input_transcript.delta", delta: "Hello there", start_ms: 0, end_ms: 500 })
  channel.receive({ type: "session.output_transcript.delta", delta: " Hi!", start_ms: 800, end_ms: 1000 })
  assert.match(app.el("transcript").textContent, /Hello there/)
  assert.match(app.el("transcript").textContent, /Hi!/)
  assert.equal(app.el("status").textContent, "Speaking")
  await sleep(1700)
  assert.equal(app.el("status").textContent, "Listening")
  app.el("end").click()
})

test("GPT-Live delegations run maps, browser, URLs and OpenCode requests", async () => {
  const app = bootGpt("windows", {})
  await app.call()
  const channel = app.channel()
  const heard = (text, start, end) =>
    channel.receive({ type: "session.input_transcript.delta", delta: text, start_ms: start, end_ms: end })
  const delegate = (id, offset) =>
    channel.receive({ type: "session.delegation.created", offset_ms: offset, delegation: { id, type: "delegation", target: "client" } })

  heard("Open Google Maps directions to 1600 Amphitheatre Parkway, Mountain View, California.", 0, 2000)
  delegate("d1", 2000)
  await sleep(20)
  assert.equal(app.openedUrls.length, 1)
  assert.match(app.openedUrls[0], /google\.com\/maps\/dir\/.*destination=1600%20Amphitheatre%20Parkway%2C%20Mountain%20View%2C%20California/)
  assert.equal(channel.sent.filter((m) => m.delegation_id === "d1").at(-1).type, "session.commentary.append")
  assert.match(channel.sent.filter((m) => m.delegation_id === "d1").at(-1).content, /Opened/)

  heard("Search for weather", 5000, 6000)
  delegate("d2", 6000)
  await sleep(20)
  assert.equal(JSON.stringify(app.browserCalls), JSON.stringify([{ action: "search", query: "weather" }]))
  assert.match(channel.sent.filter((m) => m.delegation_id === "d2").at(-1).content, /Searched for weather/)

  heard("Switch to the OpenCode docs tab", 9000, 10000)
  delegate("d3", 10000)
  await sleep(20)
  assert.equal(JSON.stringify(app.browserCalls.at(-1)), JSON.stringify({ action: "switch", query: "opencode docs" }))

  heard("Open example dot com", 13000, 14000)
  delegate("d4", 14000)
  await sleep(20)
  assert.equal(app.openedUrls.at(-1), "https://example.com")

  heard("What does my project do?", 17000, 18000)
  delegate("d5", 18000)
  await sleep(60)
  assert.deepEqual(app.requests.filter((r) => r.path === "/ask").at(-1).body, {
    request: "What does my project do", sessionID: "ses_1", agent: "voice-readonly",
  })
  assert.equal(channel.sent.filter((m) => m.delegation_id === "d5").at(-1).content, "done")
  app.el("end").click()
})

test("GPT-Live routes media commands to the Windows media tool", async () => {
  const app = bootGpt("windows", {})
  await app.call()
  const channel = app.channel()
  const cases = [
    ["Pause the music", "pause", undefined],
    ["Play music on Spotify", "play", "Spotify"],
    ["Next track", "next", undefined],
    ["Skip to the next song", "next", undefined],
    ["Previous track", "previous", undefined],
    ["What's playing on Spotify?", "status", "Spotify"],
    ["Toggle the music", "toggle", undefined],
  ]
  let start = 0
  for (let i = 0; i < cases.length; i++) {
    const [phrase, , appName] = cases[i]
    channel.receive({ type: "session.input_transcript.delta", delta: phrase, start_ms: start, end_ms: start + 500 })
    channel.receive({
      type: "session.delegation.created",
      offset_ms: start + 500,
      delegation: { id: "m" + i, type: "delegation", target: "client" },
    })
    await sleep(25)
    const expected = { action: cases[i][1], ...(appName ? { app: appName } : {}) }
    assert.equal(JSON.stringify(app.mediaCalls.at(-1)), JSON.stringify(expected), phrase)
    start += 3000
  }
  assert.equal(channel.sent.filter((m) => m.type === "session.commentary.append").length >= cases.length, true)
  app.el("end").click()
})

test("GPT-Live reports long tasks and their late results as commentary", async () => {
  const app = bootGpt("windows", {}, 30)
  let finish
  app.ask = () => new Promise((resolve) => { finish = resolve })
  await app.call()
  const channel = app.channel()
  channel.receive({ type: "session.input_transcript.delta", delta: "Explain the architecture of my project", start_ms: 0, end_ms: 1000 })
  channel.receive({ type: "session.delegation.created", offset_ms: 1000, delegation: { id: "d1", type: "delegation", target: "client" } })
  await sleep(80)
  assert.match(channel.sent.filter((m) => m.delegation_id === "d1").at(-1).content, /still working/)
  finish({ text: "It is a local bridge." })
  await sleep(25)
  assert.match(channel.sent.filter((m) => m.delegation_id === "d1").at(-1).content, /It is a local bridge/)
  app.el("end").click()
})

test("a dropped GPT-Live connection reconnects with the transcript", async () => {
  const app = bootGpt("windows", {})
  await app.call()
  const first = app.channel()
  first.receive({ type: "session.input_transcript.delta", delta: "Remember this", start_ms: 0, end_ms: 200 })
  first.receive({ type: "session.output_transcript.delta", delta: "Got it", start_ms: 400, end_ms: 600 })
  await sleep(50)
  first.drop()
  await sleep(RECONNECT + 80)
  assert.equal(app.peers.length, 2)
  const sessions = app.requests.filter((r) => r.path === "/session")
  assert.equal(sessions.length, 2)
  assert.match(JSON.stringify(sessions[1].body.turns), /Remember this/)
  assert.match(JSON.stringify(sessions[1].body.turns), /Got it/)
  assert.equal(app.el("status").textContent, "Listening")
  app.el("end").click()
})

test("the extension asks for mic permission in a tab and resumes when granted", async () => {
  const app = boot({ platform: "windows", extension: {} })
  app.micError = Object.assign(new Error("Permission dismissed"), { name: "NotAllowedError" })
  await app.call()
  assert.equal(app.el("status").textContent, "Paused")
  assert.equal(app.micDeniedCalls, 1)
  assert.match(app.el("error").textContent, /permission needed/i)
  assert.equal(app.el("call").disabled, false)
  app.micError = null
  app.el("call").click()
  for (let i = 0; i < 50; i++) {
    await sleep(10)
    if (app.el("status").textContent === "Listening") break
  }
  assert.equal(app.el("status").textContent, "Listening")
  assert.equal(app.openMics(), 1)
  app.el("end").click()
})

test("a permission request is shown in full and answered by tapping", async () => {
  const app = boot()
  let finish
  app.ask = () => new Promise((resolve) => { finish = resolve })
  app.approval = Promise.resolve({ permissions: [{ id: "per_1", action: "shell", resources: ["rm -rf build"], message: null }] })
  await app.call()
  app.tool("ask_opencode", { request: "clean" })
  await sleep(20)
  assert.match(app.socket().sent.at(-1).toolResponse.functionResponses[0].response.result, /tap Allow or Reject/)
  const [card] = app.el("approvals").children
  assert.match(card.textContent, /shell[\s\S]*rm -rf build/)
  const buttons = card.children.at(-1).children
  assert.deepEqual(buttons.map((b) => b.textContent), ["Allow once", "Reject"])
  assert.equal(app.requests.some((r) => r.path === "/permission"), false)
  buttons[0].click()
  buttons[0].click()
  await sleep(10)
  assert.deepEqual(app.requests.filter((r) => r.path === "/permission").map((r) => r.body), [{ job: "j1", permission: "per_1", decision: "once" }])
  assert.equal(app.el("approvals").children.length, 0)
  finish({ text: "cleaned" })
  await sleep(20)
  assert.match(app.socket().sent.at(-1).realtimeInput.text, /cleaned/)
})

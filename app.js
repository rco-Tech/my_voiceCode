/* Gemini Live voice client for OpenCode on Termux.
   Mints an ephemeral session via the local server, then talks to Google directly. */
(() => {
  "use strict"

  const MODEL = "models/gemini-3.8-live"
  const IN_RATE = 16000
  const OUT_RATE = 24000

  const statusEl = document.getElementById("status")
  const transcriptEl = document.getElementById("transcript")
  const callBtn = document.getElementById("call")
  const muteBtn = document.getElementById("mute")
  const endBtn = document.getElementById("end")
  const controlsEl = document.getElementById("controls")
  const errorEl = document.getElementById("error")
  const debugEl = document.getElementById("debug")
  const livePanel = document.getElementById("live")
  const scope = document.getElementById("scope")
  const micLabel = document.getElementById("mic-label")
  const sentLabel = document.getElementById("sent-label")
  const extrasEl = document.getElementById("extras")
  const testBtn = document.getElementById("test")
  const doneBtn = document.getElementById("done")
  const beepBtn = document.getElementById("beep")
  const clearBtn = document.getElementById("clear")
  const targetEl = document.getElementById("target")
  const volEl = document.getElementById("vol")
  const volLabel = document.getElementById("vol-label")
  let volPct = 50
  const STORAGE_KEY = "gl-transcript-v1"
  const HINT_TEXT = "Tap Call, allow the microphone, then talk. Ask it to open Google Maps, or ask OpenCode about your project and past chats. It can’t edit code unless you ask it to."
  let restoring = false
  let saveTimer = null
  let clearArmed = false
  let clearTimer = null
  try {
    const saved = parseInt(localStorage.getItem("gl-volume") ?? "", 10)
    if (Number.isFinite(saved)) volPct = Math.max(0, Math.min(100, saved))
  } catch {}

  function gainForVolume(pct) {
    const p = Math.max(0, Math.min(100, Number(pct) || 0)) / 100
    if (p <= 0.5) return 5 * Math.pow(p / 0.5, 2)
    return 5 + ((p - 0.5) / 0.5) * 5
  }

  function applyVolume(pct) {
    volPct = Math.max(0, Math.min(100, Math.round(pct)))
    if (volEl) volEl.value = String(volPct)
    if (volLabel) volLabel.textContent = volPct + "%"
    try {
      localStorage.setItem("gl-volume", String(volPct))
    } catch {}
    if (playGain && playCtx) {
      try {
        playGain.gain.setTargetAtTime(gainForVolume(volPct), playCtx.currentTime, 0.03)
      } catch {}
    }
    dbg("volume " + volPct + "% -> gain " + gainForVolume(volPct).toFixed(3))
  }
  let msgCount = 0

  function dbg(text) {
    const line = new Date().toISOString().slice(11, 19) + " " + text
    debugEl.textContent += line + "\n"
    debugEl.scrollTop = debugEl.scrollHeight
    console.log(line)
  }

  if (new URLSearchParams(location.search).has("debug")) document.body.classList.add("debug")



  let ws = null
  let micStream = null
  let micCtx = null
  let micSource = null
  let processor = null
  let analyser = null
  let scope2d = null
  let rafId = 0
  let playCtx = null
  let playGain = null
  let playComp = null
  let callMarkerTimer = null
  let cmdTimer = null
  let reconnectAttempts = 0
  let wantCall = false
  let wakeLock = null
  let sources = new Set()
  let nextTime = 0
  let active = false
  let muted = false
  let setupTimer = null
  let liveUser = null
  let liveModel = null
  let liveUserRaw = ""
  let liveModelRaw = ""
  let sentChunks = 0
  let sentBytes = 0
  let audioChunks = 0
  let routeWindow = null

  const HELPER_HTML =
    "<!doctype html><meta charset='utf-8'>" +
    "<meta name='viewport' content='width=device-width,initial-scale=1'>" +
    "<title>Voice helper</title>" +
    "<body style='margin:0;background:#0b0f14;color:#8fa1b8;font:15px system-ui;" +
    "display:flex;align-items:center;justify-content:center;height:100vh;text-align:center;padding:24px'>" +
    "Voice call is running.<br><br>Switch back to the <b>Gemini Live</b> tab.<br>" +
    "This helper tab opens routes and links for the assistant.</body>"

  function setStatus(text, cls) {
    statusEl.textContent = text
    statusEl.className = "status" + (cls ? " " + cls : "")
  }

  function showError(text) {
    errorEl.textContent = text || ""
  }

  function clearHint() {
    const hint = transcriptEl.querySelector(".hint")
    if (hint) hint.remove()
  }

  function isNearBottom() {
    return transcriptEl.scrollHeight - transcriptEl.scrollTop - transcriptEl.clientHeight < 80
  }

  function stickToBottom(stick) {
    if (stick) transcriptEl.scrollTop = transcriptEl.scrollHeight
  }

  function addLine(role) {
    const stick = isNearBottom()
    clearHint()
    const line = document.createElement("div")
    line.className = "line " + role
    const who = document.createElement("div")
    who.className = "who"
    who.textContent = role === "user" ? "You" : role === "tool" ? "Tool" : "Gemini"
    const what = document.createElement("div")
    what.className = "what"
    line.appendChild(who)
    line.appendChild(what)
    transcriptEl.appendChild(line)
    stickToBottom(stick)
    return what
  }

  const URL_RE = /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|(https?:\/\/[^\s<>()]+)|(~\/[A-Za-z0-9._@%+~-]+(?:\/[A-Za-z0-9._@%+~-]+)*)|((?<![\w:/=])\/(?:[A-Za-z0-9._@%+~-]+\/)*[A-Za-z0-9._@%+~-]+)|((?<![\w:/=~.-])(?:[A-Za-z0-9._@%+~-]+\/)+[A-Za-z0-9._@%+~-]+\.[A-Za-z][A-Za-z0-9]{0,9})/g

  function makeLink(className, url, label) {
    const link = document.createElement("a")
    link.className = className
    link.href = url
    link.target = "_blank"
    link.rel = "noopener noreferrer"
    link.textContent = label
    return link
  }

  function fileViewUrl(filePath) {
    return "/view?path=" + encodeURIComponent(filePath)
  }

  function makeFileOpenButton(filePath) {
    const button = document.createElement("button")
    button.type = "button"
    button.className = "inline-link file-link"
    button.textContent = "Open in app"
    button.addEventListener("click", async () => {
      if (button.disabled) return
      button.disabled = true
      button.textContent = "Opening…"
      try {
        await bridge("/open-file", { path: filePath })
        button.textContent = "Opened"
        setTimeout(() => {
          if (!button.isConnected) return
          button.disabled = false
          button.textContent = "Open in app"
        }, 1800)
      } catch (error) {
        button.disabled = false
        button.textContent = "Open in app"
        dbg("open_file error " + (error.message || error))
        showError(error.message || String(error))
      }
    })
    return button
  }

  function renderRichText(el, raw) {
    el.textContent = ""
    let last = 0
    for (const match of raw.matchAll(URL_RE)) {
      const index = match.index ?? 0
      if (index > last) el.appendChild(document.createTextNode(raw.slice(last, index)))
      if (match[1] !== undefined) {
        const block = document.createElement("span")
        block.className = "link-block"
        block.appendChild(makeLink("inline-link", match[2], match[1]))
        block.appendChild(makeLink("link-url", match[2], match[2]))
        el.appendChild(block)
      } else if (match[3] !== undefined) {
        let url = match[3]
        let trailing = ""
        const punctuation = url.match(/[.,;:!?]+$/)
        if (punctuation) {
          trailing = punctuation[0]
          url = url.slice(0, -trailing.length)
        }
        el.appendChild(makeLink("inline-link", url, url))
        if (trailing) el.appendChild(document.createTextNode(trailing))
      } else {
        const rawPath = match[4] ?? match[5] ?? match[6] ?? ""
        let filePath = rawPath
        let trailing = ""
        const punctuation = filePath.match(/[.,;:!?]+$/)
        if (punctuation) {
          trailing = punctuation[0]
          filePath = filePath.slice(0, -trailing.length)
        }
        el.appendChild(document.createTextNode(filePath + trailing))
        const block = document.createElement("span")
        block.className = "link-block file-actions"
        block.appendChild(makeLink("inline-link file-link", fileViewUrl(filePath), "View file"))
        block.appendChild(makeFileOpenButton(filePath))
        el.appendChild(block)
      }
      last = index + match[0].length
    }
    if (last < raw.length) el.appendChild(document.createTextNode(raw.slice(last)))
    el.dataset.raw = raw
  }

  function appendText(role, text) {
    if (!text) return
    const stick = isNearBottom()
    if (role === "user") {
      if (!liveUser) {
        liveUser = addLine("user")
        liveUserRaw = ""
      }
      liveUserRaw += text
      renderRichText(liveUser, liveUserRaw)
    } else {
      if (!liveModel) {
        liveModel = addLine("model")
        liveModelRaw = ""
      }
      liveModelRaw += text
      renderRichText(liveModel, liveModelRaw)
    }
    stickToBottom(stick)
    scheduleSave()
  }

  function finishTurn() {
    liveUser = null
    liveModel = null
    liveUserRaw = ""
    liveModelRaw = ""
    scheduleSave()
  }

  function showHint() {
    const hint = document.createElement("p")
    hint.className = "hint"
    hint.textContent = HINT_TEXT
    transcriptEl.appendChild(hint)
  }

  function serializeTranscript() {
    return Array.from(transcriptEl.querySelectorAll(".line"))
      .map((line) => {
        const role = line.classList.contains("user")
          ? "user"
          : line.classList.contains("tool")
            ? "tool"
            : "model"
        const what = line.querySelector(".what")
        const pill = what?.querySelector("a.link-pill")
        const text =
          role === "tool"
            ? (pill ? pill.textContent : (what?.dataset.raw || what?.textContent || "")).trim()
            : (what?.dataset.raw || what?.textContent || "").trim()
        const url = role === "tool" && pill ? pill.href : null
        return { role, text, url }
      })
      .filter((item) => item.text)
      .slice(-120)
  }

  function saveTranscript() {
    if (restoring) return
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(serializeTranscript()))
    } catch {}
  }

  function scheduleSave() {
    if (restoring) return
    if (saveTimer) clearTimeout(saveTimer)
    saveTimer = setTimeout(saveTranscript, 350)
  }

  function restoreTranscript() {
    let items = []
    try {
      items = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]")
    } catch {
      items = []
    }
    if (!Array.isArray(items)) items = []
    const valid = items.filter((item) => item && typeof item.text === "string" && item.text.trim())
    if (valid.length === 0) return

    restoring = true
    clearHint()
    for (const item of valid.slice(-120)) {
      if (item.role === "tool") {
        addToolLine(item.text.trim(), typeof item.url === "string" ? item.url : null)
      } else {
        const what = addLine(item.role === "user" ? "user" : "model")
        renderRichText(what, item.text.trim())
      }
    }
    restoring = false
    transcriptEl.scrollTop = transcriptEl.scrollHeight
    dbg("restored " + valid.length + " transcript lines")
  }

  function clearTranscript() {
    if (saveTimer) {
      clearTimeout(saveTimer)
      saveTimer = null
    }
    try {
      localStorage.removeItem(STORAGE_KEY)
    } catch {}
    transcriptEl.innerHTML = ""
    showHint()
    liveUser = null
    liveModel = null
    liveUserRaw = ""
    liveModelRaw = ""
    clearArmed = false
    clearBtn.textContent = "Clear"
    clearBtn.classList.remove("armed")
    dbg("transcript cleared")
    if (active) {
      wantCall = false
      endCall()
    }
  }

  function buildTranscriptContext() {
    const lines = Array.from(transcriptEl.querySelectorAll(".line"))
    const parts = []
    let total = 0
    for (let i = lines.length - 1; i >= 0 && parts.length < 40; i--) {
      const line = lines[i]
      const text = (line.querySelector(".what")?.innerText || "").trim()
      if (!text) continue
      if (parts.length && total + text.length > 12000) break
      const who = line.classList.contains("user")
        ? "User"
        : line.classList.contains("tool")
          ? "Tool"
          : "Assistant"
      parts.unshift(who + ": " + text)
      total += text.length
    }
    return parts.join("\n")
  }

  function addToolLine(text, url) {
    const what = addLine("tool")
    if (url) {
      const block = document.createElement("span")
      block.className = "link-block"
      block.appendChild(makeLink("link-pill", url, text))
      block.appendChild(makeLink("link-url", url, url))
      what.appendChild(block)
    } else {
      renderRichText(what, text)
    }
    scheduleSave()
  }

  async function bridge(path, body) {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Voice": "1" },
      body: JSON.stringify(body || {}),
    })
    let data = {}
    try { data = await response.json() } catch {}
    if (!response.ok) throw new Error(data.error || ("HTTP " + response.status))
    return data
  }

  async function handleToolCall(call) {
    const id = call.id
    const name = call.name
    const args = call.args || {}
    try {
      if (name === "ask_opencode") {
        const request = String(args.request || "").trim()
        if (!request) return { id, name, response: { error: "Empty request" } }
        addToolLine("OpenCode ← " + request)
        setStatus("Working…", "speaking")
        dbg("ask_opencode: " + request.slice(0, 140))
        const data = await bridge("/ask", { request })
        void refreshTarget()
        const text = String(data.text || "").trim() || "No reply"
        addToolLine("OpenCode → " + (text.length > 700 ? text.slice(0, 700) + "…" : text))
        setStatus("Listening", "live")
        return { id, name, response: { result: text } }
      }

      if (name === "open_maps") {
        const destination = String(args.destination || "").trim()
        if (!destination) return { id, name, response: { error: "Empty destination" } }
        const url =
          "https://www.google.com/maps/dir/?api=1&origin=Current+Location&destination=" +
          encodeURIComponent(destination) +
          "&travelmode=driving&dir_action=navigate"
        addToolLine("Maps: " + destination, url)
        dbg("open_maps: " + destination)
        let opened = false
        let detail = ""
        try {
          const data = await bridge("/open-maps", { destination })
          opened = true
          detail = data.message || ""
        } catch (error) {
          detail = error.message || String(error)
          dbg("open_maps error " + detail)
        }
        if (!opened && routeWindow && !routeWindow.closed) {
          try {
            routeWindow.location.href = url
            opened = true
            detail = "Opened the route"
          } catch (error) {
            dbg("helper navigation failed " + (error.message || error))
          }
        }
        return {
          id,
          name,
          response: {
            result: opened
              ? (detail || "Sent the route to " + destination) + ". If Maps shows a preview instead of navigation, tap Start. If it did not open, tap the Maps link in the transcript."
              : "I could not open Maps automatically (" + detail + "). Tell the user to tap the Maps link in the transcript.",
          },
        }
      }

      if (name === "open_url") {
        const url = String(args.url || "").trim()
        if (!/^https?:\/\//i.test(url)) return { id, name, response: { error: "Only http(s) URLs are allowed" } }
        addToolLine("Open: " + url, url)
        dbg("open_url: " + url.slice(0, 140))
        let opened = false
        let detail = ""
        try {
          const popup = window.open(url, "_blank", "noopener")
          if (popup) {
            opened = true
            dbg("popup opened")
          }
        } catch (error) {
          dbg("popup blocked " + (error.message || error))
        }
        if (!opened) {
          try {
            const data = await bridge("/open-url", { url })
            opened = true
            detail = data.message || ""
          } catch (error) {
            detail = error.message || String(error)
            dbg("open_url error " + detail)
          }
        }
        if (!opened && routeWindow && !routeWindow.closed) {
          try {
            routeWindow.location.href = url
            opened = true
          } catch (error) {
            dbg("helper navigation failed " + (error.message || error))
          }
        }
        return {
          id,
          name,
          response: {
            result: opened
              ? "Opened " + url + " in Chrome. If it did not appear in the browser pane, tap the link in the transcript."
              : "I could not open it automatically (" + detail + "). Tell the user to tap the link in the transcript.",
          },
        }
      }

      if (name === "open_file") {
        const filePath = String(args.path || "").trim()
        if (!filePath) return { id, name, response: { error: "No file path specified" } }
        addToolLine("File: " + filePath)
        dbg("open_file: " + filePath.slice(0, 140))
        try {
          const data = await bridge("/open-file", { path: filePath })
          return {
            id,
            name,
            response: {
              result: data.message || "Opened " + filePath + " in the default app.",
            },
          }
        } catch (error) {
          dbg("open_file error " + (error.message || error))
          return { id, name, response: { error: error.message || String(error) } }
        }
      }

      if (name === "open_app") {
        const app = String(args.app || "").trim()
        if (!app) return { id, name, response: { error: "No app specified" } }
        addToolLine("App: " + app)
        dbg("open_app: " + app)
        let opened = false
        let detail = ""
        try {
          const data = await bridge("/open-app", { app })
          opened = true
          detail = data.message || "Opened"
        } catch (error) {
          detail = error.message || String(error)
          dbg("open_app error " + detail)
        }
        return {
          id,
          name,
          response: {
            result: opened ? detail : "Could not open " + app + ": " + detail,
          },
        }
      }

      return { id, name, response: { error: "Unknown tool: " + name } }
    } catch (error) {
      dbg("tool error " + name + " " + (error.message || error))
      return { id, name, response: { error: error.message || String(error) } }
    }
  }

  async function handleToolCalls(msg) {
    const calls = msg.toolCall && msg.toolCall.functionCalls
    if (!Array.isArray(calls) || calls.length === 0) return
    dbg("tool calls: " + calls.map((call) => call.name).join(","))
    const responses = []
    for (const call of calls) responses.push(await handleToolCall(call))
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ toolResponse: { functionResponses: responses } }))
      dbg("tool responses sent")
    } else {
      dbg("tool responses dropped (socket closed)")
    }
  }

  function bytesToBase64(bytes) {
    let binary = ""
    const chunk = 0x8000
    for (let i = 0; i < bytes.length; i += chunk) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk))
    }
    return btoa(binary)
  }

  function base64ToBytes(b64) {
    const binary = atob(b64)
    const bytes = new Uint8Array(binary.length)
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i)
    return bytes
  }

  function resample(input, inRate, outRate) {
    if (inRate === outRate) return input
    const ratio = inRate / outRate
    const len = Math.floor(input.length / ratio)
    const out = new Float32Array(len)
    for (let i = 0; i < len; i++) {
      const start = Math.floor(i * ratio)
      const end = Math.min(Math.floor((i + 1) * ratio), input.length)
      let sum = 0
      for (let j = start; j < end; j++) sum += input[j]
      out[i] = sum / Math.max(1, end - start)
    }
    return out
  }

  function floatToPcm16(input) {
    const out = new Int16Array(input.length)
    for (let i = 0; i < input.length; i++) {
      const s = Math.max(-1, Math.min(1, input[i]))
      out[i] = s < 0 ? Math.round(s * 0x8000) : Math.round(s * 0x7fff)
    }
    return out
  }

  function sendAudio(float32) {
    if (!ws || ws.readyState !== WebSocket.OPEN || muted) return
    const pcm = floatToPcm16(float32)
    const data = bytesToBase64(new Uint8Array(pcm.buffer))
    ws.send(JSON.stringify({
      realtimeInput: {
        audio: { mimeType: "audio/pcm;rate=16000", data },
      },
    }))
  }

  function drawIdleScope() {
    if (!scope) return
    const c = scope.getContext("2d")
    const w = scope.width
    const h = scope.height
    c.clearRect(0, 0, w, h)
    c.strokeStyle = "rgba(90,169,255,.3)"
    c.lineWidth = 1
    c.beginPath()
    c.moveTo(0, h / 2)
    c.lineTo(w, h / 2)
    c.stroke()
  }

  drawIdleScope()

  function drawScope() {
    if (!active || !analyser) {
      drawIdleScope()
      return
    }
    const data = new Uint8Array(analyser.fftSize)
    analyser.getByteTimeDomainData(data)
    let sum = 0
    for (let i = 0; i < data.length; i++) {
      const v = (data[i] - 128) / 128
      sum += v * v
    }
    const rms = Math.sqrt(sum / data.length)
    if (scope2d && scope) {
      const w = scope.width
      const h = scope.height
      scope2d.clearRect(0, 0, w, h)
      scope2d.strokeStyle = "rgba(90,169,255,.35)"
      scope2d.lineWidth = 1
      scope2d.beginPath()
      scope2d.moveTo(0, h / 2)
      scope2d.lineTo(w, h / 2)
      scope2d.stroke()
      scope2d.strokeStyle = "#2fbf71"
      scope2d.lineWidth = 4
      scope2d.beginPath()
      for (let i = 0; i < data.length; i++) {
        const x = (i / (data.length - 1)) * w
        const y = (data[i] / 255) * h
        if (i === 0) scope2d.moveTo(x, y)
        else scope2d.lineTo(x, y)
      }
      scope2d.stroke()
      micLabel.textContent = "Mic " + Math.min(100, Math.round(rms * 400)) + "%"
      sentLabel.textContent = "sent " + sentChunks + " chunks"
    }
    rafId = requestAnimationFrame(drawScope)
  }

  async function startMic() {
    micCtx = new AudioContext()
    await micCtx.resume()
    micSource = micCtx.createMediaStreamSource(micStream)
    analyser = micCtx.createAnalyser()
    analyser.fftSize = 1024
    processor = micCtx.createScriptProcessor(2048, 1, 1)
    const muteGain = micCtx.createGain()
    muteGain.gain.value = 0.0001
    micSource.connect(analyser)
    analyser.connect(processor)
    processor.connect(muteGain)
    muteGain.connect(micCtx.destination)
    sentChunks = 0
    sentBytes = 0
    extrasEl.hidden = false
    scope2d = scope.getContext("2d")
    dbg("mic context " + micCtx.sampleRate + "Hz")
    drawScope()
    processor.onaudioprocess = (event) => {
      if (!active || muted) return
      const input = event.inputBuffer.getChannelData(0)
      sentChunks++
      sentBytes += input.byteLength
      if (sentChunks % 50 === 0) dbg("sent " + sentChunks + " chunks " + sentBytes + "B")
      const down = resample(input, micCtx.sampleRate, IN_RATE)
      sendAudio(down)
    }
  }

  function stopMic() {
    if (processor) {
      processor.onaudioprocess = null
      try { processor.disconnect() } catch {}
      processor = null
    }
    if (micSource) {
      try { micSource.disconnect() } catch {}
      micSource = null
    }
    if (micCtx) {
      try { micCtx.close() } catch {}
      micCtx = null
    }
    if (micStream) {
      for (const track of micStream.getTracks()) track.stop()
      micStream = null
    }
  }

  function stopPlayback() {
    for (const source of sources) {
      try { source.stop() } catch {}
    }
    sources.clear()
    nextTime = 0
  }

  function outputChain(ctx) {
    const gain = ctx.createGain()
    gain.gain.value = gainForVolume(volPct)
    const comp = ctx.createDynamicsCompressor()
    comp.threshold.value = -18
    comp.knee.value = 24
    comp.ratio.value = 12
    comp.attack.value = 0.003
    comp.release.value = 0.25
    gain.connect(comp)
    comp.connect(ctx.destination)
    return { gain, comp }
  }

  function playAudio(b64) {
    if (!playCtx) return
    if (playCtx.state === "suspended") playCtx.resume().catch(() => {})
    audioChunks++
    if (audioChunks <= 3 || audioChunks % 50 === 0) dbg("audio #" + audioChunks + " " + b64.length + "b64")
    if (audioChunks === 1) dbg("playback gain " + (playGain ? playGain.gain.value.toFixed(3) : "BYPASS"))
    const bytes = base64ToBytes(b64)
    const pcm = new Int16Array(bytes.buffer, bytes.byteOffset, Math.floor(bytes.byteLength / 2))
    const floats = new Float32Array(pcm.length)
    for (let i = 0; i < pcm.length; i++) floats[i] = pcm[i] / 32768
    const buffer = playCtx.createBuffer(1, floats.length, OUT_RATE)
    buffer.copyToChannel(floats, 0)
    const source = playCtx.createBufferSource()
    source.buffer = buffer
    source.connect(playGain || playCtx.destination)
    const at = Math.max(playCtx.currentTime + 0.03, nextTime)
    source.start(at)
    nextTime = at + buffer.duration
    sources.add(source)
    source.onended = () => {
      sources.delete(source)
      if (sources.size === 0 && active) setStatus("Listening", "live")
    }
    setStatus("Speaking", "speaking")
  }

  function handleMessage(raw) {
    let msg
    try { msg = JSON.parse(raw) } catch { return }

    if (msg.toolCall) {
      void handleToolCalls(msg)
      return
    }

    if (msg.setupComplete !== undefined) {
      dbg("setup complete")
      reconnectAttempts = 0
      if (setupTimer) { clearTimeout(setupTimer); setupTimer = null }
      startMic().then(() => {
        dbg("mic streaming")
        setStatus("Listening", "live")
        showError("")
      }).catch((err) => {
        showError("Microphone error: " + err.message)
        endCall()
      })
      return
    }

    if (msg.serverContent) {
      const sc = msg.serverContent
      if (sc.interrupted) {
        dbg("interrupted")
        stopPlayback()
        setStatus("Listening", "live")
      }
      if (sc.inputTranscription && sc.inputTranscription.text) {
        dbg("heard: " + sc.inputTranscription.text.slice(0, 120))
        appendText("user", sc.inputTranscription.text)
      }
      if (sc.outputTranscription && sc.outputTranscription.text) {
        dbg("says: " + sc.outputTranscription.text.slice(0, 120))
        appendText("model", sc.outputTranscription.text)
      }
      for (const part of (sc.modelTurn && sc.modelTurn.parts) || []) {
        if (part.inlineData && part.inlineData.data) playAudio(part.inlineData.data)
      }
      if (sc.turnComplete) {
        dbg("turn complete")
        finishTurn()
        if (sources.size === 0) setStatus("Listening", "live")
      }
      return
    }

    if (msg.error) {
      const message = (msg.error && (msg.error.message || msg.error.status)) || "Voice error"
      dbg("server error " + String(message).slice(0, 160))
      showError(String(message).slice(0, 300))
      setStatus("Error", "error")
      endCall(false)
    }
  }

  async function pollCommands() {
    if (!active) return
    try {
      const res = await fetch("/state")
      if (!res.ok) return
      const state = await res.json()
      if (state.end) {
        dbg("end from notification")
        wantCall = false
        endCall()
        return
      }
      if (state.mute) {
        dbg("mute from notification")
        muteBtn.click()
      }
    } catch {}
  }

  function resumeCall() {
    if (wantCall && !active) void startCall()
  }

  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") {
      resumeCall()
      void refreshTarget()
    }
  })

  async function startCall() {
    if (active) return
    try {
      const opened = window.open("about:blank", "voiceRoute")
      if (opened) routeWindow = opened
      if (routeWindow && routeWindow.document) {
        routeWindow.document.write(HELPER_HTML)
        routeWindow.document.close()
        try {
          routeWindow.blur()
          window.focus()
        } catch {}
      }
    } catch {}
    active = true
    wantCall = true
    muted = false
    showError("")
    callBtn.disabled = true
    callBtn.textContent = "● Live"
    muteBtn.disabled = false
    endBtn.disabled = false
    muteBtn.textContent = "Mute"
    document.body.classList.add("live-on")
    setStatus("Microphone…", "")
    clearHint()
    debugEl.textContent = ""
    dbg("call tapped")
    void bridge("/call", { active: true }).catch(() => {})
    if (callMarkerTimer) clearInterval(callMarkerTimer)
    callMarkerTimer = setInterval(() => {
      if (active) bridge("/call", { active: true }).catch(() => {})
    }, 240000)
    if (cmdTimer) clearInterval(cmdTimer)
    cmdTimer = setInterval(pollCommands, 2000)
    void pollCommands()
    try {
      if ("wakeLock" in navigator) wakeLock = await navigator.wakeLock.request("screen")
    } catch {}
    audioChunks = 0
    sentChunks = 0
    sentBytes = 0
    extrasEl.hidden = true
    micLabel.textContent = "Mic off"
    sentLabel.textContent = ""
    drawIdleScope()

    try {
      micStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      })
      dbg("mic granted")

      setStatus("Connecting…", "")
      const context = buildTranscriptContext()
      dbg("transcript context " + context.length + " chars")
      const response = await fetch("/session", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Voice": "1" },
        body: JSON.stringify({ context }),
      })
      const payload = await response.json()
      dbg("session http " + response.status)
      if (!response.ok) throw new Error(payload.error || "Could not create a voice session")
      const transport = payload.data && payload.data.transport
      if (!transport || !transport.url || !transport.token) throw new Error("Bad session response")
      dbg("transport " + transport.type + " " + new URL(transport.url).hostname + " token " + transport.token.length)

      try {
        playCtx = new AudioContext()
      } catch {
        playCtx = new AudioContext()
      }
      await playCtx.resume()
      dbg("audio ctx " + playCtx.state)
      const chain = outputChain(playCtx)
      playGain = chain.gain
      playComp = chain.comp
      dbg("output gain " + playGain.gain.value)

      dbg("opening ws")
      ws = new WebSocket(transport.url + "?access_token=" + encodeURIComponent(transport.token))
      ws.binaryType = "arraybuffer"

      setupTimer = setTimeout(() => {
        if (active) {
          dbg("setup timeout")
          wantCall = false
          showError("Gemini did not finish setup. Try again.")
          endCall()
        }
      }, 10000)

      const handleRaw = (text) => {
        msgCount++
        if (msgCount <= 6 || msgCount % 30 === 0) {
          dbg("msg " + msgCount + " " + text.length + "b " + text.slice(0, 70))
        }
        handleMessage(text)
      }

      ws.onopen = () => {
        dbg("ws open")
        ws.send(JSON.stringify({ setup: { model: MODEL } }))
        dbg("setup sent")
      }
      ws.onmessage = (event) => {
        const data = event.data
        if (typeof data === "string") return handleRaw(data)
        if (data instanceof ArrayBuffer) return handleRaw(new TextDecoder().decode(data))
        if (data && typeof data.text === "function") {
          data.text().then(handleRaw).catch((err) => dbg("blob error " + err))
          return
        }
        dbg("unknown frame " + Object.prototype.toString.call(data))
      }
      ws.onerror = () => {
        dbg("ws error")
        if (active) showError("Connection error.")
      }
      ws.onclose = (event) => {
        dbg("ws close " + event.code + " " + event.reason)
        if (!active) return
        if (event.code === 1000) {
          endCall(false)
          return
        }
        if (reconnectAttempts < 5) {
          reconnectAttempts++
          const savedHelper = routeWindow && !routeWindow.closed ? routeWindow : null
          routeWindow = null
          dbg("reconnect attempt " + reconnectAttempts)
          showError("Connection lost — reconnecting…")
          setStatus("Reconnecting…", "speaking")
          endCall(false)
          routeWindow = savedHelper
          setTimeout(() => {
            void startCall()
          }, 1500)
        } else {
          showError("Call disconnected (" + event.code + "). Tap Call to retry.")
          endCall(false)
        }
      }
    } catch (error) {
      dbg("start error " + (error.message || error))
      const message = error && error.message ? error.message : String(error)
      if (error && error.name === "NotAllowedError") {
        showError("Microphone paused — tap the page or Call to resume.")
        setStatus("Paused", "")
        document.addEventListener("pointerdown", resumeCall, { once: true })
      } else if (/failed to fetch|networkerror/i.test(message)) {
        wantCall = false
        showError("Can’t reach the voice server. In Termux, run: voice-web")
        setStatus("Error", "error")
      } else {
        wantCall = false
        showError(message)
        setStatus("Error", "error")
      }
      endCall(false)
    }
  }

  function endCall(resetStatus = true) {
    active = false
    if (routeWindow && !routeWindow.closed) {
      try { routeWindow.close() } catch {}
    }
    routeWindow = null
    if (callMarkerTimer) { clearInterval(callMarkerTimer); callMarkerTimer = null }    void bridge("/call", { active: false }).catch(() => {})
    if (setupTimer) { clearTimeout(setupTimer); setupTimer = null }
    if (ws) {
      try { ws.close(1000) } catch {}
      ws = null
    }
    if (rafId) { cancelAnimationFrame(rafId); rafId = 0 }
    analyser = null
    stopMic()
    stopPlayback()
    if (playCtx) {
      try { playCtx.close() } catch {}
      playCtx = null
    }
    playGain = null
    playComp = null
    extrasEl.hidden = true
    micLabel.textContent = "Mic off"
    sentLabel.textContent = ""
    drawIdleScope()
    callBtn.disabled = false
    callBtn.textContent = "📞 Call"
    muteBtn.disabled = true
    muteBtn.textContent = "Mute"
    muted = false
    endBtn.disabled = true
    document.body.classList.remove("live-on")
    if (cmdTimer) { clearInterval(cmdTimer); cmdTimer = null }
    if (wakeLock) {
      try { wakeLock.release() } catch {}
      wakeLock = null
    }
    finishTurn()
    saveTranscript()
    if (resetStatus) setStatus("Ready", "")
  }

  callBtn.addEventListener("click", startCall)
  endBtn.addEventListener("click", () => {
    wantCall = false
    endCall()
  })

  testBtn.addEventListener("click", () => {
    if (!active || !ws || ws.readyState !== WebSocket.OPEN) return
    if (playCtx && playCtx.state === "suspended") playCtx.resume().catch(() => {})
    ws.send(JSON.stringify({
      clientContent: {
        turns: [{ role: "user", parts: [{ text: "Say hello in one short sentence." }] }],
        turnComplete: true,
      },
    }))
    dbg("test reply requested")
  })

  doneBtn.addEventListener("click", () => {
    if (!active || !ws || ws.readyState !== WebSocket.OPEN) return
    ws.send(JSON.stringify({ realtimeInput: { audioStreamEnd: true } }))
    dbg("audioStreamEnd sent")
  })

  muteBtn.addEventListener("click", () => {
    muted = !muted
    muteBtn.textContent = muted ? "Unmute" : "Mute"
    if (muted) setStatus("Muted", "")
    else setStatus("Listening", "live")
    for (const track of micStream ? micStream.getAudioTracks() : []) track.enabled = !muted
  })

  clearBtn.addEventListener("click", () => {
    if (!clearArmed) {
      clearArmed = true
      clearBtn.textContent = "Sure?"
      clearBtn.classList.add("armed")
      clearTimer = setTimeout(() => {
        clearArmed = false
        clearBtn.textContent = "Clear"
        clearBtn.classList.remove("armed")
      }, 2200)
      return
    }
    if (clearTimer) clearTimeout(clearTimer)
    clearTranscript()
  })

  if (volEl) volEl.addEventListener("input", () => applyVolume(Number(volEl.value)))
  applyVolume(volPct)

  beepBtn.addEventListener("click", async () => {
    let ctx = playCtx
    let temp = false
    if (!ctx || ctx.state === "closed") {
      ctx = new AudioContext()
      temp = true
    }
    try { await ctx.resume() } catch {}
    const chain = playGain || outputChain(ctx).gain
    const osc = ctx.createOscillator()
    const amp = ctx.createGain()
    osc.type = "sine"
    osc.frequency.value = 660
    amp.gain.value = 0.0001
    osc.connect(amp)
    amp.connect(chain)
    const now = ctx.currentTime
    amp.gain.setValueAtTime(0.0001, now)
    amp.gain.exponentialRampToValueAtTime(0.25, now + 0.02)
    amp.gain.exponentialRampToValueAtTime(0.0001, now + 0.35)
    osc.start(now)
    osc.stop(now + 0.4)
    if (temp) setTimeout(() => ctx.close().catch(() => {}), 800)
    dbg("test sound " + ctx.state + " " + ctx.sampleRate + "Hz")
  })

  async function refreshTarget() {
    if (!targetEl) return
    try {
      const res = await fetch("/target")
      if (!res.ok) return
      const info = await res.json()
      if (!info.sessionID) {
        targetEl.textContent = "Target: no session — open OpenCode first"
        return
      }
      const dir = String(info.directory || "").split("/").filter(Boolean).pop() || "session"
      const normName = (s) => String(s).toLowerCase().replace(/[^a-z0-9]/g, "")
      const parts = [dir, "agent " + (info.agent || "default")]
      if (info.title && normName(info.title) !== normName(dir)) parts.push(info.title)
      if (info.model) parts.push(String(info.model).split("/").pop())
      targetEl.innerHTML = ""
      targetEl.appendChild(document.createTextNode("🎯 Target: "))
      const bold = document.createElement("b")
      bold.textContent = parts.join(" · ")
      targetEl.appendChild(bold)
    } catch {}
  }

  restoreTranscript()
  void refreshTarget()
  setInterval(refreshTarget, 20000)
  window.addEventListener("pagehide", saveTranscript)
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") saveTranscript()
  })

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch(() => {})
    })
  }
})()

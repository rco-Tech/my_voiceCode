/* Bootstrap for the my voiceCode side panel.
   Loads the pairing config (chrome.storage or the bridge cookie from a paired
   tab), connects to the background worker for shortcuts/status, then loads the
   shared app.js against the local bridge using the X-Voice-Token header. */
(() => {
  "use strict"

  const DEFAULT_PORT = 8787
  const state = {
    baseUrl: `http://127.0.0.1:${DEFAULT_PORT}`,
    token: "",
    appReady: false,
    pendingCommands: [],
    checkingAuth: false,
    panelPort: null,
    micTabId: null,
    micPending: false,
  }

  function defaultBase() {
    return `http://127.0.0.1:${DEFAULT_PORT}`
  }

  function normalizeBase(value) {
    try {
      const url = new URL(value)
      if (url.protocol !== "http:") return null
      if (url.hostname !== "127.0.0.1" && url.hostname !== "localhost") return null
      const port = url.port || String(DEFAULT_PORT)
      return `http://${url.hostname}:${port}`
    } catch {
      return null
    }
  }

  function parsePairingInput(value) {
    const raw = String(value || "").trim()
    if (!raw) return null
    if (/^https?:\/\//i.test(raw)) {
      let url
      try { url = new URL(raw) } catch { return null }
      if (url.protocol !== "http:") return null
      if (url.hostname !== "127.0.0.1" && url.hostname !== "localhost") return null
      const hash = url.hash.match(/^#pair=([\w-]+)$/)
      const query = url.searchParams.get("pair") || ""
      const token = hash ? hash[1] : (/^[\w-]+$/.test(query) ? query : "")
      if (!token) return null
      const port = url.port || String(DEFAULT_PORT)
      return { baseUrl: `http://${url.hostname}:${port}`, token }
    }
    if (/^[\w-]+$/.test(raw)) return { baseUrl: state.baseUrl, token: raw }
    return null
  }

  function escapeHtml(text) {
    return String(text).replace(/[&<>"']/g, (char) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[char])
  }

  async function detectCookieToken() {
    try {
      const url = new URL(state.baseUrl)
      const port = url.port || String(DEFAULT_PORT)
      const cookie = await chrome.cookies.get({ url: url.origin + "/", name: `voice_bridge_${port}` })
      if (cookie && typeof cookie.value === "string" && cookie.value) return cookie.value
    } catch {}
    return ""
  }

  async function loadConfig() {
    let stored = {}
    try { stored = await chrome.storage.local.get(["bridgeUrl", "bridgeToken"]) } catch {}
    state.baseUrl = normalizeBase(stored.bridgeUrl) || defaultBase()
    state.token = typeof stored.bridgeToken === "string" ? stored.bridgeToken : ""
    if (!state.token) {
      const detected = await detectCookieToken()
      if (detected) {
        state.token = detected
        try {
          await chrome.storage.local.set({ bridgeUrl: state.baseUrl, bridgeToken: detected })
        } catch {}
      }
    }
  }

  async function pairBridge(baseUrl, token) {
    let response
    try {
      response = await fetch(baseUrl + "/pair", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Voice": "1" },
        body: JSON.stringify({ token }),
        credentials: "omit",
      })
    } catch {
      throw new Error(`Can’t reach the bridge at ${baseUrl}. Is voice-web running?`)
    }
    if (response.ok) return true
    let data = {}
    try { data = await response.json() } catch {}
    throw new Error(data.error || ("HTTP " + response.status))
  }

  function bridgeFetch(path, options = {}) {
    const headers = { ...(options.headers || {}) }
    if (state.token) headers["X-Voice-Token"] = state.token
    const init = { ...options, headers, credentials: "omit" }
    return fetch(state.baseUrl + path, init).then((response) => {
      if (response.status === 401) void handleUnauthorized()
      return response
    })
  }

  async function browserWindowId() {
    try {
      const current = await chrome.windows.getCurrent()
      if (current && current.type === "normal") return current.id
    } catch {}
    try {
      const windows = await chrome.windows.getAll({ windowTypes: ["normal"] })
      const normal = windows.find((win) => win.focused) || windows[0]
      if (normal) return normal.id
    } catch {}
    return undefined
  }

  async function openInNewTab(url) {
    const target = new URL(String(url))
    if (target.protocol !== "http:" && target.protocol !== "https:") {
      throw new Error("Only http(s) URLs are allowed")
    }
    const windowId = await browserWindowId()
    const props = { url: target.href, active: true }
    if (windowId !== undefined) props.windowId = windowId
    await chrome.tabs.create(props)
    return "Opened in a new tab."
  }

  async function activeBrowserTab() {
    try {
      const tabs = await chrome.tabs.query({ active: true, lastFocusedWindow: true })
      if (tabs[0]) return tabs[0]
    } catch {}
    try {
      const tabs = await chrome.tabs.query({ active: true, windowType: "normal" })
      if (tabs[0]) return tabs[0]
    } catch {}
    return null
  }

  async function findBrowserTab(query, tabId) {
    if (Number.isInteger(tabId)) {
      try { return await chrome.tabs.get(tabId) } catch { return null }
    }
    const wanted = String(query || "").trim().toLowerCase()
    if (!wanted) return activeBrowserTab()
    const tabs = await chrome.tabs.query({ windowType: "normal" })
    const matches = tabs.filter((tab) =>
      ((tab.title || "") + " " + (tab.url || "")).toLowerCase().includes(wanted))
    if (matches.length === 1) return matches[0]
    if (matches.length === 0) throw new Error(`No open tab matches “${query}”.`)
    const names = matches.slice(0, 5).map((tab) => tab.title || tab.url || "Untitled").join("; ")
    throw new Error(`Several tabs match “${query}”: ${names}. Ask which one.`)
  }

  async function browserControl(args) {
    const input = args || {}
    const action = String(input.action || "").trim().toLowerCase()
    const query = String(input.query || "").trim()
    const tabId = Number.isInteger(input.tab) ? input.tab : null

    if (action === "list") {
      const tabs = await chrome.tabs.query({ windowType: "normal" })
      const lines = tabs.slice(0, 30).map((tab) =>
        `${tab.active ? "* " : "  "}${tab.title || tab.url || "Untitled"} [${tab.id}] ${tab.url || ""}`)
      return lines.length ? lines.join("\n") : "No open tabs."
    }
    if (action === "open") {
      const target = new URL(String(input.url || ""))
      if (target.protocol !== "http:" && target.protocol !== "https:") {
        throw new Error("Only http(s) URLs can be opened.")
      }
      await openInNewTab(target.href)
      return "Opened " + target.href + " in a new tab."
    }
    if (action === "search") {
      if (!query) throw new Error("No search query given.")
      await openInNewTab("https://www.google.com/search?q=" + encodeURIComponent(query))
      return "Searched for " + query + " in a new tab."
    }
    const tab = await findBrowserTab(query, tabId)
    if (!tab) throw new Error("No matching browser tab is open.")
    if (action === "switch") {
      await chrome.tabs.update(tab.id, { active: true })
      if (tab.windowId !== undefined) {
        try { await chrome.windows.update(tab.windowId, { focused: true }) } catch {}
      }
      return "Switched to " + (tab.title || tab.url || "the tab") + "."
    }
    if (action === "close") {
      await chrome.tabs.remove(tab.id)
      return "Closed " + (tab.title || tab.url || "the tab") + "."
    }
    if (action === "reload") {
      await chrome.tabs.reload(tab.id)
      return "Reloaded " + (tab.title || tab.url || "the tab") + "."
    }
    if (action === "back") {
      await chrome.tabs.goBack(tab.id)
      return "Went back in " + (tab.title || tab.url || "the tab") + "."
    }
    if (action === "forward") {
      await chrome.tabs.goForward(tab.id)
      return "Went forward in " + (tab.title || tab.url || "the tab") + "."
    }
    throw new Error("Unknown browser action: " + action)
  }

  function sendStatus(text, cls) {
    if (!state.panelPort) return
    try {
      state.panelPort.postMessage({ type: "status", text: String(text || ""), cls: String(cls || "") })
    } catch {}
  }

  // The side panel cannot display a microphone permission prompt. Open a
  // normal extension tab where the prompt works, then resume the call when it
  // reports success.
  async function openMicTab() {
    const url = chrome.runtime.getURL("mic.html")
    if (state.micTabId !== null && state.micTabId !== undefined) {
      try {
        const existing = await chrome.tabs.get(state.micTabId)
        if (existing) {
          await chrome.tabs.update(state.micTabId, { active: true })
          if (existing.windowId !== undefined) {
            try { await chrome.windows.update(existing.windowId, { focused: true }) } catch {}
          }
          return
        }
      } catch {}
      state.micTabId = null
    }
    const windowId = await browserWindowId()
    const props = { url, active: true }
    if (windowId !== undefined) props.windowId = windowId
    try {
      const tab = await chrome.tabs.create(props)
      if (tab && tab.id !== undefined) state.micTabId = tab.id
    } catch {}
  }

  function onMicDenied() {
    state.micPending = true
    void openMicTab()
    return true
  }

  function onMicGranted() {
    state.micTabId = null
    const resume = state.micPending
    state.micPending = false
    if (!resume) return
    if (!state.appReady) {
      state.pendingCommands.push("mic-granted")
      return
    }
    const callBtn = document.getElementById("call")
    if (callBtn && !callBtn.disabled) callBtn.click()
  }

  window.VOICE_EXTENSION = {
    get baseUrl() { return state.baseUrl },
    get token() { return state.token },
    isExtension: true,
    openUrl: openInNewTab,
    browserControl,
    async loadViewer(frame, filePath) {
      const response = await bridgeFetch("/view?path=" + encodeURIComponent(filePath))
      frame.srcdoc = await response.text()
    },
    onUnauthorized() { void handleUnauthorized() },
    onMicDenied,
    setStatus(text, cls) { sendStatus(text, cls) },
  }

  // ---- Background worker connection: commands and status badge ----

  function connectPanel() {
    if (!chrome.runtime || !chrome.runtime.id) return
    let port
    try {
      port = chrome.runtime.connect({ name: "voice-panel" })
    } catch {
      return
    }
    state.panelPort = port
    port.onMessage.addListener((message) => {
      if (message && message.type === "command") runCommand(message.command)
      else if (message && message.type === "event" && message.event === "mic-granted") onMicGranted()
    })
    port.onDisconnect.addListener(() => {
      if (state.panelPort === port) state.panelPort = null
      setTimeout(connectPanel, 1000)
    })
    chrome.windows.getCurrent().then((win) => {
      try { port.postMessage({ type: "register", windowId: win && win.id }) } catch {}
    }).catch(() => {})
  }

  function runCommand(command) {
    if (!state.appReady) {
      state.pendingCommands.push(command)
      return
    }
    if (command === "mic-granted") {
      onMicGranted()
      return
    }
    const callBtn = document.getElementById("call")
    const endBtn = document.getElementById("end")
    const muteBtn = document.getElementById("mute")
    if (command === "toggle-call") {
      if (endBtn && !endBtn.disabled) endBtn.click()
      else if (callBtn && !callBtn.disabled) callBtn.click()
    } else if (command === "toggle-mute") {
      if (muteBtn && !muteBtn.disabled) muteBtn.click()
    }
  }

  // ---- Pairing / settings dialog ----

  async function handleUnauthorized() {
    if (state.checkingAuth) return
    if (document.getElementById("ext-setup")) return
    state.checkingAuth = true
    try {
      const detected = await detectCookieToken()
      if (detected && detected !== state.token) {
        state.token = detected
        try { await chrome.storage.local.set({ bridgeUrl: state.baseUrl, bridgeToken: detected }) } catch {}
        location.reload()
        return
      }
      showSetup({
        message: "The bridge rejected this pairing. Start the bridge again and paste a fresh pairing link from voice-web --pair.",
        closable: Boolean(state.token),
      })
    } finally {
      state.checkingAuth = false
    }
  }

  function showSetup({ message = "", closable = false } = {}) {
    let overlay = document.getElementById("ext-setup")
    if (overlay) {
      const existing = overlay.querySelector(".ext-message")
      if (message && existing) existing.textContent = message
      return overlay
    }
    overlay = document.createElement("div")
    overlay.id = "ext-setup"
    overlay.className = "ext-overlay"
    overlay.innerHTML =
      '<form class="ext-card" id="ext-pair-form">' +
      "<h2>Connect to my voiceCode</h2>" +
      "<p>The extension talks to the local my voiceCode bridge on this PC.</p>" +
      "<ol>" +
      "<li>Run <code>voice-web --pair</code> in a terminal, or open <b>my voiceCode</b> from the Start menu (it pairs this browser automatically).</li>" +
      "<li>Paste the pairing link below and press Pair.</li>" +
      "</ol>" +
      '<input id="ext-pair-input" type="text" autocomplete="off" spellcheck="false" placeholder="http://127.0.0.1:8787/#pair=..." />' +
      '<p class="ext-message" role="alert">' + escapeHtml(message) + "</p>" +
      '<div class="ext-actions">' +
      '<button type="submit" class="mb" id="ext-pair-submit">Pair</button>' +
      '<button type="button" class="mb secondary" id="ext-recheck">Check again</button>' +
      (closable ? '<button type="button" class="mb secondary" id="ext-close">Close</button>' : "") +
      "</div>" +
      '<p class="ext-hint">Already paired in this browser? Reopen the side panel or press “Check again”.</p>' +
      "</form>"
    document.body.appendChild(overlay)
    const form = overlay.querySelector("#ext-pair-form")
    const input = overlay.querySelector("#ext-pair-input")
    const messageEl = overlay.querySelector(".ext-message")
    const submit = overlay.querySelector("#ext-pair-submit")

    form.addEventListener("submit", async (event) => {
      event.preventDefault()
      const parsed = parsePairingInput(input.value)
      if (!parsed) {
        messageEl.textContent = "That is not a my voiceCode pairing link or token."
        return
      }
      submit.disabled = true
      messageEl.textContent = "Pairing…"
      try {
        await pairBridge(parsed.baseUrl, parsed.token)
        state.baseUrl = normalizeBase(parsed.baseUrl) || parsed.baseUrl
        state.token = parsed.token
        await chrome.storage.local.set({ bridgeUrl: state.baseUrl, bridgeToken: parsed.token })
        location.reload()
      } catch (error) {
        submit.disabled = false
        messageEl.textContent = error.message || String(error)
      }
    })

    overlay.querySelector("#ext-recheck").addEventListener("click", async () => {
      messageEl.textContent = "Looking for a paired my voiceCode browser cookie…"
      const detected = await detectCookieToken()
      if (detected) {
        state.token = detected
        try { await chrome.storage.local.set({ bridgeUrl: state.baseUrl, bridgeToken: detected }) } catch {}
        location.reload()
      } else {
        messageEl.textContent = "No pairing found in this browser. Paste the link from voice-web --pair."
      }
    })
    const closeBtn = overlay.querySelector("#ext-close")
    if (closeBtn) closeBtn.addEventListener("click", () => overlay.remove())
    else {
      // While the pairing panel is open, watch for another tab being paired
      // (for example by the Start-menu app), then connect automatically.
      const timer = setInterval(async () => {
        if (!document.getElementById("ext-setup")) {
          clearInterval(timer)
          return
        }
        const detected = await detectCookieToken()
        if (!detected) return
        clearInterval(timer)
        state.token = detected
        try { await chrome.storage.local.set({ bridgeUrl: state.baseUrl, bridgeToken: detected }) } catch {}
        location.reload()
      }, 1500)
    }
    setTimeout(() => input.focus(), 50)
    return overlay
  }

  // ---- Header buttons, then the shared app ----

  function addHeaderButtons() {
    const actions = document.querySelector(".head-actions")
    if (!actions || document.getElementById("ext-settings")) return
    const popoutBtn = document.createElement("button")
    popoutBtn.type = "button"
    popoutBtn.id = "ext-popout"
    popoutBtn.className = "clear"
    popoutBtn.title = "Open in its own window"
    popoutBtn.setAttribute("aria-label", "Open in its own window")
    popoutBtn.textContent = "↗"
    popoutBtn.addEventListener("click", () => {
      chrome.windows.create({
        url: chrome.runtime.getURL("sidepanel.html?window=1"),
        type: "popup",
        width: 430,
        height: 780,
      })
    })
    const settingsBtn = document.createElement("button")
    settingsBtn.type = "button"
    settingsBtn.id = "ext-settings"
    settingsBtn.className = "clear"
    settingsBtn.title = "Extension pairing settings"
    settingsBtn.setAttribute("aria-label", "Extension pairing settings")
    settingsBtn.textContent = "⚙"
    settingsBtn.addEventListener("click", () => showSetup({ closable: true }))
    actions.insertBefore(popoutBtn, actions.firstChild)
    actions.insertBefore(settingsBtn, popoutBtn)
  }

  function loadApp() {
    return new Promise((resolve, reject) => {
      const script = document.createElement("script")
      const version = chrome.runtime.getManifest().version
      script.src = "app.js?v=" + encodeURIComponent(version)
      script.onload = () => {
        state.appReady = true
        resolve()
      }
      script.onerror = () => reject(new Error("app.js failed to load"))
      document.body.appendChild(script)
    })
  }

  async function boot() {
    connectPanel()
    await loadConfig()
    if (!state.token) {
      showSetup()
      return
    }
    addHeaderButtons()
    try {
      await loadApp()
      const queued = state.pendingCommands.splice(0)
      for (const command of queued) runCommand(command)
    } catch (error) {
      showSetup({ message: error.message || String(error) })
    }
  }

  void boot()
})()

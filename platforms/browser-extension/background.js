// Background service worker for the my voiceCode side panel.
// Keeps the toolbar action wired to the side panel, forwards keyboard
// shortcuts to the panel in the focused window, and shows call state on the
// extension icon.

const PANEL_PORT = "voice-panel"
const panels = new Map() // windowId -> Port
let pendingCommand = null // { windowId, command } after a shortcut opened the panel

async function configurePanel() {
  try {
    await chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true })
  } catch {}
}

chrome.runtime.onInstalled.addListener(() => { void configurePanel() })
chrome.runtime.onStartup.addListener(() => { void configurePanel() })
void configurePanel()

function setBadge(text, cls) {
  let badge = ""
  let color = "#2fbf71"
  const status = String(text || "")
  if (cls === "error") {
    badge = "!"
    color = "#e05252"
  } else if (status === "Listening" || status.startsWith("Listening (local)")) {
    badge = "ON"
    color = "#2fbf71"
  } else if (status === "Speaking") {
    badge = "…"
    color = "#5aa9ff"
  } else if (status === "Muted") {
    badge = "M"
    color = "#8fa1b8"
  } else if (status === "Working…" || status.startsWith("Starting local") || status.startsWith("Transcribing") || ["Connecting…", "Reconnecting…", "Microphone…"].includes(status)) {
    badge = "…"
    color = "#e0b45a"
  } else if (status === "Paused") {
    badge = "II"
    color = "#e0b45a"
  }
  try {
    void chrome.action.setBadgeText({ text: badge })
    void chrome.action.setBadgeBackgroundColor({ color })
    void chrome.action.setTitle({ title: badge ? `my voiceCode — ${status}` : "my voiceCode" })
  } catch {}
}

function panelForWindow(windowId) {
  if (panels.has(windowId)) return panels.get(windowId)
  return panels.values().next().value || null
}

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== PANEL_PORT) return
  let windowId = null

  port.onMessage.addListener((message) => {
    if (!message || typeof message !== "object") return
    if (message.type === "register") {
      windowId = message.windowId
      if (windowId !== null && windowId !== undefined) panels.set(windowId, port)
      setBadge("Ready", "")
      if (pendingCommand && pendingCommand.windowId === windowId) {
        const command = pendingCommand.command
        pendingCommand = null
        try { port.postMessage({ type: "command", command }) } catch {}
      }
      return
    }
    if (message.type === "status") {
      setBadge(message.text, message.cls)
    }
  })

  port.onDisconnect.addListener(() => {
    if (windowId !== null && windowId !== undefined && panels.get(windowId) === port) {
      panels.delete(windowId)
    }
    if (panels.size === 0) setBadge("Ready", "")
  })
})

// The microphone permission page runs in a normal tab (the side panel cannot
// show the browser prompt). Relay its success to every open side panel.
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || typeof message !== "object" || message.type !== "mic-granted") return
  for (const port of panels.values()) {
    try { port.postMessage({ type: "event", event: "mic-granted" }) } catch {}
  }
  try { sendResponse({ ok: true }) } catch {}
})

chrome.commands.onCommand.addListener(async (command) => {
  if (command !== "toggle-call" && command !== "toggle-mute") return
  let win = null
  try {
    win = await chrome.windows.getLastFocused({ windowTypes: ["normal"] })
  } catch {}
  const port = win ? panelForWindow(win.id) : panelForWindow(undefined)
  if (port) {
    try { port.postMessage({ type: "command", command }) } catch {}
    return
  }
  if (!win) return
  // No side panel is open yet: open it and deliver the command once it
  // registers. sidePanel.open needs a user gesture; a command counts.
  pendingCommand = { windowId: win.id, command }
  try {
    await chrome.sidePanel.open({ windowId: win.id })
  } catch {
    pendingCommand = null
  }
})

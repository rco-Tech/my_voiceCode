/* Permission page for the side panel. Extension pages share one origin, so
   allowing the microphone here also grants it to the side panel. */
(() => {
  "use strict"

  const button = document.getElementById("mic-allow")
  const statusEl = document.getElementById("mic-status")
  let busy = false

  function setStatus(text, cls) {
    statusEl.textContent = text
    statusEl.className = "mic-status" + (cls ? " " + cls : "")
  }

  async function closeTab() {
    try {
      const tab = await chrome.tabs.getCurrent()
      if (tab && tab.id !== undefined && tab.id !== null) {
        await chrome.tabs.remove(tab.id)
        return
      }
    } catch {}
    try { window.close() } catch {}
  }

  async function allow() {
    if (busy) return
    busy = true
    button.disabled = true
    setStatus("Waiting for permission… Choose Allow in the browser prompt.", "")
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      })
      for (const track of stream.getTracks()) track.stop()
      setStatus("Microphone allowed. Returning to the side panel…", "ok")
      try { await chrome.runtime.sendMessage({ type: "mic-granted" }) } catch {}
      setTimeout(() => void closeTab(), 350)
    } catch (error) {
      const message = error && error.message ? error.message : String(error)
      setStatus("Microphone was not allowed: " + message + " Click Allow microphone to try again.", "err")
      busy = false
      button.disabled = false
    }
  }

  button.addEventListener("click", () => void allow())
  setStatus("Click the button below to allow the microphone.", "")
})()

import { Plugin } from "@opencode/plugin"
import { spawn } from "node:child_process"
import { appendFileSync, existsSync, mkdirSync, statSync, writeFileSync } from "node:fs"
import { homedir, tmpdir } from "node:os"
import { join } from "node:path"

// Put a file at this path to mute spoken replies without reloading:
//   type nul > %USERPROFILE%\.config\opencode\tts-off
const HOME = homedir()
const OFF_FILE = join(HOME, ".config/opencode/tts-off")
const VOICE_CALL_FILE = join(HOME, ".config/opencode/voice-call")
const LOG_FILE = join(HOME, ".config/opencode/tts.log")
const LOCK_DIR = join(tmpdir(), "opencode-tts")
const MAX_CHARS = 600

// Windows' built-in speech engine. The text goes on standard input, never on
// the command line.
const SPEECH_SCRIPT = [
  "$ErrorActionPreference = 'Stop'",
  "Add-Type -AssemblyName System.Speech",
  "$stdin = [Console]::OpenStandardInput()",
  "$reader = New-Object System.IO.StreamReader($stdin, [System.Text.Encoding]::UTF8)",
  "$text = $reader.ReadToEnd()",
  "if ($text.Trim().Length -eq 0) { exit 0 }",
  "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer",
  "$synth.Speak($text)",
].join("\n")
const SPEECH_COMMAND = Buffer.from(SPEECH_SCRIPT, "utf16le").toString("base64")

function voiceCallActive(): boolean {
  try {
    return Date.now() - statSync(VOICE_CALL_FILE).mtimeMs < 15 * 60 * 1000
  } catch {
    return false
  }
}

// The plugin can be loaded once per active location. Claim each message
// atomically so only one instance speaks it.
function claim(messageID: string): boolean {
  try {
    mkdirSync(LOCK_DIR, { recursive: true })
    writeFileSync(join(LOCK_DIR, messageID.replace(/[^A-Za-z0-9_-]/g, "_")), "", { flag: "wx" })
    return true
  } catch {
    return false
  }
}

function log(line: string) {
  try {
    appendFileSync(LOG_FILE, `${new Date().toISOString()} ${line}\n`)
  } catch {}
}

function clean(input: string): string {
  return input
    .replace(/```[\s\S]*?```/g, " Code block omitted. ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, " ")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/https?:\/\/\S+/g, " ")
    .replace(/[#>*_|~]/g, " ")
    .replace(/\s+/g, " ")
    .trim()
}

function speak(text: string): Promise<void> {
  return new Promise((resolve) => {
    const child = spawn(
      "powershell.exe",
      ["-NoProfile", "-NonInteractive", "-EncodedCommand", SPEECH_COMMAND],
      { stdio: ["pipe", "ignore", "ignore"], windowsHide: true },
    )
    child.on("error", () => resolve())
    child.on("close", () => resolve())
    child.stdin?.on("error", () => {})
    child.stdin?.end(text, "utf8")
  })
}

export default Plugin.define({
  id: "windows.tts",
  setup(ctx: any) {
    let busy = false

    async function handle(sessionID: string) {
      if (busy || existsSync(OFF_FILE) || voiceCallActive()) return
      const info = await ctx.session.get({ sessionID })
      if (info.parentID) return // skip subagent sessions

      const messages = await ctx.session.context({ sessionID })
      let last: any
      for (let i = messages.length - 1; i >= 0; i--) {
        if (messages[i]?.type === "assistant") {
          last = messages[i]
          break
        }
      }
      if (!last || !claim(last.id)) return

      const text = clean(
        (last.content ?? [])
          .filter((part: any) => part.type === "text" && typeof part.text === "string")
          .map((part: any) => part.text)
          .join("\n"),
      ).slice(0, MAX_CHARS)

      if (!text) return
      log(`${last.id} ${text.slice(0, 80)}`)
      busy = true
      try {
        await speak(text)
      } finally {
        busy = false
      }
    }

    const controller = new AbortController()
    void (async () => {
      try {
        for await (const event of ctx.event.subscribe({
          types: ["session.idle", "session.execution.succeeded"],
          signal: controller.signal,
        })) {
          try {
            const eventLocation = (event as any).location?.directory
            if (eventLocation && ctx.location?.directory && eventLocation !== ctx.location.directory) continue
            await handle(event.data.sessionID)
          } catch (error) {
            log(`handle error ${String(error)}`)
          }
        }
      } catch (error) {
        log(`subscribe error ${String(error)}`)
      }
    })()

    return () => controller.abort()
  },
})

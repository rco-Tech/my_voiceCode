// Turns microphone audio into 16-bit PCM chunks, off the page's main thread.
const CHUNK = 640 // samples: 40 ms at 16 kHz

class MicProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    this.chunk = new Int16Array(CHUNK)
    this.filled = 0
  }

  process([input]) {
    for (const sample of input[0] ?? []) {
      const s = Math.max(-1, Math.min(1, sample))
      this.chunk[this.filled++] = s < 0 ? s * 0x8000 : s * 0x7fff
      if (this.filled === CHUNK) {
        this.port.postMessage(this.chunk.buffer, [this.chunk.buffer])
        this.chunk = new Int16Array(CHUNK)
        this.filled = 0
      }
    }
    return true
  }
}

registerProcessor("mic", MicProcessor)

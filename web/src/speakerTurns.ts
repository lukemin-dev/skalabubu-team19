// Unit-normalized embeddings are compared only within one meeting and one signed-in session.
export type Profiles = number[][]

export function speakerNumber(profiles: Profiles, vector: number[]): string | undefined {
  if (!Array.isArray(vector) || !vector.length || !vector.every(Number.isFinite)) return
  if (Math.abs(Math.hypot(...vector) - 1) > .02 || (profiles.length && profiles[0].length !== vector.length)) return
  const scores = profiles.map((known, index) => ({
    index, similarity: known.reduce((sum, v, i) => sum + v * vector[i], 0),
  })).sort((a, b) => b.similarity - a.similarity)
  const best = scores[0]
  if (best && best.similarity >= .52 && (!scores[1] || best.similarity - scores[1].similarity > .12)) {
    return `참석자 ${best.index + 1}`
  }
  if (best && best.similarity > .39) return
  profiles.push(vector)
  return `참석자 ${profiles.length}`
}

// One second of voiced audio gives the encoder enough evidence. Short interjections
// still get a transcript. Silence between words stays in the input to the encoder.
export class TurnAudio {
  private readonly endSilence: number

  constructor(endSilence = 12000) { this.endSilence = endSilence }

  private chunks: Int16Array[] = []
  private leading: Int16Array[] = []
  private samples = 0
  private voiced = 0
  private silence = 0

  append(chunk: Float32Array): boolean {
    const rms = Math.sqrt(chunk.reduce((sum, x) => sum + x * x, 0) / chunk.length)
    const speech = rms >= .009
    const pcm = Int16Array.from(chunk, v => Math.round(Math.max(-1, Math.min(1, v)) * 32767))
    if (!speech && !this.samples) {
      this.leading.push(pcm)
      if (this.leading.length > 5) this.leading.shift()
      return false
    }
    this.silence = speech ? 0 : this.silence + chunk.length
    if (speech) this.voiced += chunk.length
    this.chunks.push(pcm)
    this.samples += chunk.length
    return this.silence >= this.endSilence || this.samples >= 188000
  }

  take(minVoiced = 12000, keepContext = false): Int16Array<ArrayBuffer> | undefined {
    const head = keepContext ? this.leading : []
    const tail = keepContext ? Math.min(this.silence, 3200) : 0
    const size = head.reduce((n, chunk) => n + chunk.length, 0) + this.samples - this.silence + tail
    const pcm = this.voiced >= minVoiced ? new Int16Array(size) : undefined
    if (pcm) {
      let offset = 0
      for (const c of [...head, ...this.chunks]) {
        if (offset >= size) break
        const count = Math.min(c.length, size - offset)
        pcm.set(c.subarray(0, count), offset)
        offset += count
      }
    }
    this.leading = []
    this.chunks = []
    this.samples = this.voiced = this.silence = 0
    return pcm
  }
  get trailingQuietMs() { return this.silence / 16 }
  get started() { return this.samples > 0 }
}

// TurnAudio receives mono, 16 kHz audio from the meeting's AudioContext.
export function microphoneWav(samples: Int16Array<ArrayBuffer>): Blob {
  const header = new ArrayBuffer(44)
  const view = new DataView(header)
  const tag = (offset: number, text: string) => {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i))
  }
  tag(0, 'RIFF')
  view.setUint32(4, samples.byteLength + 36, true)
  tag(8, 'WAVE')
  tag(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, 16000, true)
  view.setUint32(28, 32000, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  tag(36, 'data')
  view.setUint32(40, samples.byteLength, true)
  return new Blob([header, samples], { type: 'audio/wav' })
}

// Keep a quiet onset when the file begins in digital silence. Some synthesised
// files instead start with a low, steady noise floor lasting over a second.
export function narrationOffset(samples: Float32Array, rate: number): number {
  let first = -1
  let floorSamples = 0
  for (let i = 0; i < Math.min(samples.length, rate * 2); i++) {
    const amplitude = Math.abs(samples[i])
    if (amplitude <= .0001) continue
    if (first < 0) {
      first = i
      if (i > .18 * rate) return i / rate - .08
    }
    if (amplitude > .002) {
      const sustainedFloor = floorSamples > .9 * (i - first)
      return sustainedFloor && i > .35 * rate ? i / rate - .16 : 0
    }
    floorSamples++
  }
  return 0
}

export function canCaptureMeetingAudio(playing: boolean, endedAt: number, now: number): boolean {
  return !playing && now - endedAt >= 300
}

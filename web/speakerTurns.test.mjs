import assert from 'node:assert/strict'
import test from 'node:test'
import { speakerNumber, TurnAudio } from './src/speakerTurns.ts'

test('registers automatically, abstains on mixed and malformed inputs and resets per meeting', () => {
  const profiles = []
  assert.equal(speakerNumber(profiles, [1, 0]), '참석자 1')
  assert.equal(speakerNumber(profiles, [0, 1]), '참석자 2')
  assert.equal(speakerNumber(profiles, [.96, .28]), '참석자 1')
  assert.equal(speakerNumber(profiles, [Math.SQRT1_2, Math.SQRT1_2]), undefined)
  for (const v of [[], [NaN], [0,0], [1]]) assert.equal(speakerNumber(profiles, v), undefined)
  assert.equal(profiles.length, 2)
  assert.equal(speakerNumber([], [0, 1]), '참석자 1')
})

test('ignores silence and very short speech, trims tail from sustained speech', () => {
  const capture = new TurnAudio()
  const silence = new Float32Array(512), speech = new Float32Array(512).fill(.2)
  capture.append(silence)
  assert.equal(capture.started, false)
  capture.append(speech)
  assert.equal(capture.take(), undefined)
  for (let i = 0; i < 30; i++) capture.append(speech)
  for (let i = 0; i < 23; i++) assert.equal(capture.append(silence), false)
  assert.equal(capture.append(silence), true)
  assert.equal(capture.take().length, 30 * 512)
})

test('a short Korean turn remains available to transcription without qualifying as a speaker profile', async () => {
  const capture = new TurnAudio()
  for (let i = 0; i < 12; i++) capture.append(new Float32Array(512).fill(.1))
  const pcm = capture.take(4000)
  assert.equal(pcm?.length, 6144)
  const { microphoneWav } = await import('./src/speakerTurns.ts')
  const data = new DataView(await microphoneWav(pcm).arrayBuffer())
  assert.equal(data.getUint32(24, true), 16000)
  assert.equal(data.getUint32(40, true), pcm.byteLength)
  assert.equal(data.getInt16(44, true), pcm[0])
})

test('transcription keeps quiet consonants around the detected speech', () => {
  const capture = new TurnAudio()
  const quiet = new Float32Array(512).fill(.002)
  for (let i = 0; i < 8; i++) capture.append(quiet)
  for (let i = 0; i < 20; i++) capture.append(new Float32Array(512).fill(.1))
  for (let i = 0; i < 24; i++) capture.append(quiet)
  const pcm = capture.take(4000, true)
  assert.equal(pcm[0], 66)
  assert.equal(pcm.at(-1), 66)
  assert.ok(pcm.length > 10240 && pcm.length < 18000)
})

test('only sustained digital silence can be skipped at the start of prepared speech', async () => {
  const { narrationOffset } = await import('./src/speakerTurns.ts')
  const samples = new Float32Array(24000)
  samples[12000] = .003
  assert.equal(narrationOffset(samples, 24000), .42)
  samples[500] = .0002
  assert.equal(narrationOffset(samples, 24000), 0)
  assert.equal(narrationOffset(new Float32Array(24000), 24000), 0)
})

test('live transcription closes a turn after half a second of quiet', () => {
  const capture = new TurnAudio(8320)
  capture.append(new Float32Array(512).fill(.1))
  for (let i = 0; i < 16; i++) assert.equal(capture.append(new Float32Array(512)), false)
  assert.equal(capture.append(new Float32Array(512)), true)
})

test('the microphone suppresses narration and the short echo left after it ends', async () => {
  const { canCaptureMeetingAudio } = await import('./src/speakerTurns.ts')
  assert.equal(canCaptureMeetingAudio(false, -Infinity, 100), true)
  assert.equal(canCaptureMeetingAudio(true, 0, 10000), false)
  assert.equal(canCaptureMeetingAudio(false, 10000, 10200), false)
  assert.equal(canCaptureMeetingAudio(false, 10000, 10350), true)
})

test('prepared speech starts past a sustained quiet noise floor from the synthesizer', async () => {
  const { narrationOffset } = await import('./src/speakerTurns.ts')
  const rate = 24000
  const samples = Float32Array.from({ length: rate * 2 }, (_, i) =>
    i < rate * 1.15 ? .001 + .0001 * Math.sin(i) : .1 * Math.sin(i / 8))
  const start = narrationOffset(samples, rate)
  assert.ok(start >= .95 && start <= 1.04)
})

// 말한 사람 구분 계산(src/voiceprint.ts)의 시험. 실행: node --test web/voiceprint.test.mjs  (Node 22.18 이상)
// 사람 목소리 녹음이 없어 합성한 목소리로 본다: 기본 주파수의 배음에, 사람마다 다른 울림 봉우리(포먼트)를 씌운 소리.
// 그래서 이 시험이 지키는 것은 '계산이 맞게 이어져 있다'까지다. 실제 사람 목소리에서의 정확도는 여기서 알 수 없다.
import assert from 'node:assert/strict'
import test from 'node:test'
import { frame, learn, pitchOf, utterance, who } from './src/voiceprint.ts'

const RATE = 48000
const SIZE = 2048

function random(seed) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

// 분석기(AnalyserNode)가 주는 것과 같은 꼴: 블랙맨 창을 씌운 FFT 크기의 데시벨.
function spectrumDb(wave) {
  const n = wave.length
  const re = Float64Array.from(wave, (v, i) => v * (0.42 - 0.5 * Math.cos((2 * Math.PI * i) / n) + 0.08 * Math.cos((4 * Math.PI * i) / n)))
  const im = new Float64Array(n)
  for (let i = 1, j = 0; i < n; i++) {
    let bit = n >> 1
    for (; j & bit; bit >>= 1) j ^= bit
    j ^= bit
    if (i < j) [re[i], re[j]] = [re[j], re[i]]
  }
  for (let len = 2; len <= n; len <<= 1) {
    const angle = (-2 * Math.PI) / len
    for (let start = 0; start < n; start += len)
      for (let k = 0; k < len / 2; k++) {
        const [c, s] = [Math.cos(angle * k), Math.sin(angle * k)]
        const [a, b] = [start + k, start + k + len / 2]
        const [x, y] = [re[b] * c - im[b] * s, re[b] * s + im[b] * c]
        re[b] = re[a] - x
        im[b] = im[a] - y
        re[a] += x
        im[a] += y
      }
  }
  return Float32Array.from({ length: n / 2 }, (_, i) => 20 * Math.log10(Math.hypot(re[i], im[i]) / n + 1e-10))
}

// 한 사람의 말 한 번. 말소리가 바뀌는 것처럼 토막마다 높낮이와 울림 봉우리를 조금씩 흔든다.
function speak(person, seed, frames = 14) {
  const rand = random(seed)
  return Array.from({ length: frames }, () => {
    const f0 = person.f0 * (1 + (rand() - 0.5) * 0.06)
    const peaks = person.formants.map((f) => f * (1 + (rand() - 0.5) * 0.12))
    const wave = new Float32Array(SIZE)
    for (let h = 1; h * f0 < 4500; h++) {
      const hz = h * f0
      const amp = peaks.reduce((sum, peak) => sum + 1 / (1 + ((hz - peak) / 110) ** 2), 0.02) / Math.sqrt(h)
      const phase = rand() * 2 * Math.PI
      for (let i = 0; i < SIZE; i++) wave[i] += amp * Math.sin((2 * Math.PI * hz * i) / RATE + phase)
    }
    const peak = wave.reduce((m, v) => Math.max(m, Math.abs(v)), 0)
    for (let i = 0; i < SIZE; i++) wave[i] = (wave[i] / peak) * 0.2 + (rand() - 0.5) * 0.004
    return frame(spectrumDb(wave), wave, RATE)
  })
}

const PEOPLE = {
  박서연: { f0: 215, formants: [850, 1900, 2900] }, // 높은 목소리
  김도윤: { f0: 112, formants: [700, 1200, 2600] }, // 낮은 목소리
  이하늘: { f0: 118, formants: [400, 2100, 3000] }, // 김도윤과 높이는 거의 같고 결이 다른 목소리
}

test('기본 주파수를 잰다, 조용하거나 목청이 울리지 않으면 재지 않는다', () => {
  const [first] = speak(PEOPLE.김도윤, 1, 1)
  assert.ok(Math.abs(2 ** first.pitch - 112) < 6, `112Hz 근처여야 한다: ${2 ** first.pitch}`)
  const [high] = speak(PEOPLE.박서연, 1, 1)
  assert.ok(Math.abs(2 ** high.pitch - 215) < 10, `215Hz 근처여야 한다: ${2 ** high.pitch}`)
  assert.equal(pitchOf(new Float32Array(SIZE), RATE), undefined)
  const rand = random(7)
  assert.equal(pitchOf(Float32Array.from({ length: SIZE }, () => (rand() - 0.5) * 0.4), RATE), undefined)
})

test('등록한 사람을 다른 말에서 알아본다 (높이가 비슷한 두 사람 포함)', () => {
  const prints = Object.fromEntries(Object.entries(PEOPLE).map(([name, person]) => [name, utterance(speak(person, 11))]))
  for (const [name, person] of Object.entries(PEOPLE))
    for (const seed of [21, 22, 23]) assert.equal(who(prints, utterance(speak(person, seed))), name, `${name} 의 말(${seed})`)
})

test('확실하지 않으면 이름을 붙이지 않는다', () => {
  const one = utterance(speak(PEOPLE.박서연, 11))
  assert.equal(who({ 박서연: one }, one), undefined, '한 명만 등록돼 있으면 비교할 자가 없다')
  assert.equal(utterance(speak(PEOPLE.박서연, 11, 5)), undefined, '너무 짧은 말')
  const prints = { 김도윤: utterance(speak(PEOPLE.김도윤, 11)), 이하늘: utterance(speak(PEOPLE.이하늘, 11)) }
  const between = { ...prints.김도윤, mfcc: prints.김도윤.mfcc.map((v, k) => (v + prints.이하늘.mfcc[k]) / 2), pitch: (prints.김도윤.pitch + prints.이하늘.pitch) / 2 }
  assert.equal(who(prints, between), undefined, '두 사람의 한가운데 소리')
})

test('같은 사람의 말을 더 들으면 무늬에 섞인다', () => {
  const [a, b] = [utterance(speak(PEOPLE.박서연, 11)), utterance(speak(PEOPLE.박서연, 12))]
  const mixed = learn(a, b)
  assert.equal(mixed.frames, a.frames + b.frames)
  assert.ok(Math.min(a.pitch, b.pitch) <= mixed.pitch && mixed.pitch <= Math.max(a.pitch, b.pitch))
  assert.deepEqual(learn(undefined, a), a)
})

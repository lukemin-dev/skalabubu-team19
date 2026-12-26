// 말한 사람 구분(고전 방식). 모델도 서버도 쓰지 않고, 브라우저 분석기(AnalyserNode)가 주는 소리 한 토막에서
// 두 가지를 재서 등록된 사람과 비교한다.
//   1. 목소리 높낮이: 기본 주파수(목청이 1초에 떨리는 횟수). 자기상관으로 잰다.
//   2. 목소리 결: 주파수마다 세기가 어떻게 퍼져 있나(멜 켑스트럼, MFCC). 같은 높이로 말해도 사람마다 다르다.
// 말의 오르내림(억양)은 쓰지 않는다. 문장에 따라 바뀌는 값이라 사람을 가르는 데는 오히려 방해가 된다.
// ponytail: 몇 명 안 되는 등록된 사람 중에서 고르는 쉬운 문제만 푼다. 시끄러운 곳, 겹쳐 말하기, 비슷한 목소리에는
// 약하다. 더 필요하면 서버에서 화자 임베딩 모델을 쓴다.

export type Frame = { mfcc: number[]; pitch: number } // pitch = log2(Hz): 차이 1이 한 옥타브
export type Print = { mfcc: number[]; pitch: number; frames: number } // 한 사람의 목소리 무늬

const BANDS = 20 // 멜 띠 수
const COEFFS = 12 // 쓰는 켑스트럼 수(0번은 소리 크기라 버린다)
const LOW = 100
const HIGH = 4000
const MIN_FRAMES = 8 // 이보다 짧은 말은 판단하지 않는다(40ms 간격이면 약 0.3초)

const mel = (hz: number) => 2595 * Math.log10(1 + hz / 700)
const hertz = (m: number) => 700 * (10 ** (m / 2595) - 1)

// 목청이 울리는 소리면 기본 주파수(log2 Hz), 아니면(조용함, 숨소리, ㅅ 같은 소리, 잡음) undefined.
export function pitchOf(wave: Float32Array, sampleRate: number): number | undefined {
  // 12kHz 근처로 줄여서 계산을 가볍게 한다. 사람 목소리의 기본 주파수는 75~400Hz 라 충분하다.
  const step = Math.max(1, Math.round(sampleRate / 12000))
  const n = Math.floor(wave.length / step)
  const x = new Float32Array(n)
  let mean = 0
  for (let i = 0; i < n; i++) {
    let sum = 0
    for (let j = 0; j < step; j++) sum += wave[i * step + j]
    x[i] = sum / step
    mean += x[i] / n
  }
  let power = 0
  for (let i = 0; i < n; i++) {
    x[i] -= mean
    power += x[i] * x[i]
  }
  if (Math.sqrt(power / n) < 0.005) return undefined // 조용함

  const rate = sampleRate / step
  const from = Math.floor(rate / 400)
  const to = Math.min(Math.ceil(rate / 75), n >> 1)
  const corr = new Float32Array(to + 1)
  let best = 0
  for (let lag = from; lag <= to; lag++) {
    let sum = 0
    let a = 0
    let b = 0
    for (let i = 0; i + lag < n; i++) {
      sum += x[i] * x[i + lag]
      a += x[i] * x[i]
      b += x[i + lag] * x[i + lag]
    }
    corr[lag] = sum / (Math.sqrt(a * b) || 1)
    if (corr[lag] > best) best = corr[lag]
  }
  if (best < 0.5) return undefined // 목청이 울리지 않는 소리
  // 가장 큰 봉우리가 두 배 주기(한 옥타브 아래)에서 잡히는 일이 흔하다. 거의 같은 높이의 봉우리 중 가장 짧은 주기를 고른다.
  for (let lag = from + 1; lag < to; lag++)
    if (corr[lag] >= 0.9 * best && corr[lag] >= corr[lag - 1] && corr[lag] >= corr[lag + 1]) return Math.log2(rate / lag)
  return undefined
}

// 한 토막의 특징. spectrumDb 는 getFloatFrequencyData(데시벨), wave 는 getFloatTimeDomainData.
export function frame(spectrumDb: Float32Array, wave: Float32Array, sampleRate: number): Frame | undefined {
  const pitch = pitchOf(wave, sampleRate)
  if (pitch === undefined) return undefined
  const binHz = sampleRate / 2 / spectrumDb.length
  const edges = Array.from({ length: BANDS + 2 }, (_, i) => hertz(mel(LOW) + ((mel(HIGH) - mel(LOW)) * i) / (BANDS + 1)))
  const energy: number[] = []
  for (let b = 0; b < BANDS; b++) {
    const [lo, mid, hi] = [edges[b], edges[b + 1], edges[b + 2]]
    let sum = 0
    for (let i = Math.ceil(lo / binHz); i * binHz < hi && i < spectrumDb.length; i++) {
      const hz = i * binHz
      const weight = hz < mid ? (hz - lo) / (mid - lo) : (hi - hz) / (hi - mid)
      sum += weight * 10 ** (spectrumDb[i] / 10)
    }
    energy.push(Math.log10(sum + 1e-12))
  }
  const mfcc = Array.from({ length: COEFFS }, (_, k) => energy.reduce((sum, e, b) => sum + e * Math.cos((Math.PI * (k + 1) * (b + 0.5)) / BANDS), 0))
  return { mfcc, pitch }
}

// 한 번의 말(토막 여럿)을 목소리 무늬 하나로. 결은 평균, 높낮이는 가운데 값(튀는 값에 덜 흔들린다).
export function utterance(frames: Frame[]): Print | undefined {
  if (frames.length < MIN_FRAMES) return undefined
  const mfcc = frames[0].mfcc.map((_, k) => frames.reduce((sum, f) => sum + f.mfcc[k], 0) / frames.length)
  const pitches = frames.map((f) => f.pitch).sort((a, b) => a - b)
  return { mfcc, pitch: pitches[pitches.length >> 1], frames: frames.length }
}

// 등록된 무늬에 새 말을 섞는다. 오래 들은 사람도 새 말이 조금씩은 반영되게 무게에 한도를 둔다.
export function learn(known: Print | undefined, heard: Print): Print {
  if (!known) return heard
  const weight = Math.min(known.frames, 300)
  const total = weight + heard.frames
  const mix = (a: number, b: number) => (a * weight + b * heard.frames) / total
  return { mfcc: known.mfcc.map((v, k) => mix(v, heard.mfcc[k])), pitch: mix(known.pitch, heard.pitch), frames: known.frames + heard.frames }
}

const gap = (a: number[], b: number[]) => Math.sqrt(a.reduce((sum, v, k) => sum + (v - b[k]) ** 2, 0))

// 등록된 사람 중 누구의 목소리인지. 두 명 이상 등록돼 있어야 하고, 확실하지 않으면 undefined.
// 눈금은 정해 두지 않고 '등록된 사람들끼리 얼마나 다른가'를 자로 쓴다. 마이크와 방이 바뀌어도 같은 기준이 된다.
export function who(prints: Record<string, Print>, heard: Print): string | undefined {
  const names = Object.keys(prints)
  if (names.length < 2) return undefined
  let timbre = 0
  let tone = 0
  let pairs = 0
  for (let i = 0; i < names.length; i++)
    for (let j = i + 1; j < names.length; j++) {
      timbre += gap(prints[names[i]].mfcc, prints[names[j]].mfcc)
      tone += Math.abs(prints[names[i]].pitch - prints[names[j]].pitch)
      pairs += 1
    }
  timbre = timbre / pairs || 1
  tone = Math.max(tone / pairs, 1 / 12) // 다들 비슷한 높이면 반음 하나를 자로 쓴다(작은 차이가 부풀지 않게)
  const scored = names
    .map((name) => ({ name, far: gap(prints[name].mfcc, heard.mfcc) / timbre + Math.abs(prints[name].pitch - heard.pitch) / tone }))
    .sort((a, b) => a.far - b.far)
  // 등록된 두 사람 사이의 거리는 평균 2쯤이다. 가장 가까운 사람이 충분히 가깝고, 둘째와 뚜렷이 벌어질 때만 이름을 붙인다.
  return scored[0].far < 1.2 && scored[0].far < 0.75 * scored[1].far ? scored[0].name : undefined
}

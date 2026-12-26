// 2페이지 배경: 분홍·보라·남색 빛이 가로로 낮게 번지는 파동.
// 저음이 세면 넓은 굴곡이 커지고, 고음이 세면 잔물결이 살아난다.
import { useEffect, useRef, type RefObject } from 'react'

// 목소리 세기 0~1. low 는 저음, high 는 고음.
export type Voice = { low: number; high: number }
export const SILENT: Voice = { low: 0, high: 0 }

// 마이크 분석기를 한 번 읽어 저음·고음 세기를 돌려준다.
export function readVoice(analyser: AnalyserNode, bins: Uint8Array<ArrayBuffer>): Voice {
  analyser.getByteFrequencyData(bins)
  const hz = analyser.context.sampleRate / analyser.fftSize
  const level = (lo: number, hi: number) => {
    const a = Math.round(lo / hz)
    const b = Math.max(a + 1, Math.round(hi / hz))
    // 평균을 내면 넓은 고음 대역에서 소리가 묻혀 0 이 된다(4kHz 시험에서 확인). 대역 안 가장 센 값을 쓴다.
    let peak = 0
    for (let i = a; i < b; i++) peak = Math.max(peak, bins[i])
    return peak / 255
  }
  const clamp = (v: number) => Math.min(1, Math.max(0, v))
  // 방 소음 정도는 바닥값으로 빼서 조용할 때는 0 이 되게 한다.
  return { low: clamp((level(70, 300) - 0.35) * 1.6), high: clamp((level(2000, 6000) - 0.3) * 1.6) }
}

// 왼쪽 분홍 → 가운데 연보라·흰빛 → 오른쪽 남색
const STOPS: [number, string][] = [
  [0, '#2a1033'],
  [0.1, '#c23a6e'],
  [0.28, '#c25fb8'],
  [0.45, '#b9a2ff'],
  [0.6, '#f4c6f0'],
  [0.78, '#8580ee'],
  [0.92, '#3a37a6'],
  [1, '#17153d'],
]
// [흐림, 굵기, 진하기]: 넓은 안개 → 빛 → 가운데 밝은 심지
const LAYERS: [number, number, number][] = [
  [40, 70, 0.22],
  [18, 26, 0.5],
  [7, 9, 0.7],
  [1.5, 2.5, 0.9],
]

export default function Wave({ voice, light }: { voice: RefObject<Voice>; light: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current!
    const g = canvas.getContext('2d')!
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches
    // 절반 해상도로 그린다. 어차피 흐린 빛이라 티가 안 나고, 그리는 양이 1/4 로 준다.
    const fit = () => {
      canvas.width = Math.max(1, Math.round(canvas.clientWidth / 2))
      canvas.height = Math.max(1, Math.round(canvas.clientHeight / 2))
    }
    fit()
    addEventListener('resize', fit)

    let id = 0
    let low = 0
    let high = 0
    const draw = (now: number) => {
      const t = now / 1000
      const v = voice.current
      // 커질 때는 빠르게, 작아질 때는 천천히 따라간다. 말이 끝나도 빛이 뚝 끊기지 않고 잔잔해진다.
      low += (v.low - low) * (v.low > low ? 0.2 : 0.025)
      high += (v.high - high) * (v.high > high ? 0.3 : 0.05)

      const w = canvas.width
      const h = canvas.height
      const mid = h * 0.64
      const grad = g.createLinearGradient(0, 0, w, 0)
      for (const [at, color] of STOPS) grad.addColorStop(at, color)
      g.clearRect(0, 0, w, h)
      g.globalCompositeOperation = light ? 'source-over' : 'lighter'
      g.strokeStyle = grad
      g.lineCap = 'round'
      g.lineJoin = 'round'
      for (const [blur, width, alpha] of LAYERS) {
        g.filter = `blur(${blur * (1 + low * 0.5)}px)`
        g.globalAlpha = alpha * (light ? 0.75 : 0.8 + low * 0.2)
        g.lineWidth = width * (1 + low * 0.9 + high * 0.2)
        g.beginPath()
        for (let x = 0; x <= w; x += 3) {
          const p = x / w
          const edge = Math.sin(Math.PI * p) ** 0.7 // 양 끝은 낮게, 가운데가 크게 움직인다
          const broad = 0.6 * Math.sin(p * 5 + t * 0.55) + 0.4 * Math.sin(p * 2.2 - t * 0.35)
          const ripple = 0.6 * Math.sin(p * 42 - t * 7) + 0.4 * Math.sin(p * 67 + t * 5)
          const y = mid + edge * h * ((0.03 + 0.15 * low) * broad + 0.04 * high * ripple)
          if (x) g.lineTo(x, y)
          else g.moveTo(x, y)
        }
        g.stroke()
      }
      if (!still) id = requestAnimationFrame(draw)
    }
    id = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(id)
      removeEventListener('resize', fit)
    }
  }, [voice, light])
  return <canvas ref={ref} className="wave" aria-hidden="true" />
}

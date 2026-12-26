// 사이드바 아래 작은 달력: 지금 고른 회사의 회의가 있는 날에 점을 찍고, 누르면 그 회의로 간다.
import { useState } from 'react'
import { go, type Ctx } from './App'
import type { Meeting } from './data'

// shortcut: mock 회의 날짜('12/01 (화) 14:00')에 해가 없어 2026년으로 본다. 서버가 날짜를 주면 그 해를 쓴다.
const SAMPLE_YEAR = 2026
const WEEK = '일월화수목금토'

const dayOf = (m: Meeting) => m.date.split(' ')[0].split('/').map(Number) as [number, number]
const open = (m: Meeting) => go(m.status === 'done' ? `/done/${m.id}` : `/live/${m.id}`)

export default function MiniCalendar({ ctx, here }: { ctx: Ctx; here?: string }) {
  const [today] = useState(() => new Date())
  const year = ctx.mode === 'demo' ? SAMPLE_YEAR : today.getFullYear()
  // 처음에는 가장 가까운 예정 회의가 있는 달을 연다(없으면 이번 달).
  const [month, setMonth] = useState(() => {
    const next = ctx.project.meetings.find((m) => m.status !== 'done')
    const mm = next && dayOf(next)[0]
    return mm && mm >= 1 && mm <= 12 ? mm - 1 : today.getMonth()
  })

  const byDay = new Map<number, Meeting>()
  for (const m of ctx.project.meetings) {
    const [mm, dd] = dayOf(m)
    if (mm === month + 1 && !byDay.has(dd)) byDay.set(dd, m)
  }
  const blanks = new Date(year, month, 1).getDay()
  const days = new Date(year, month + 1, 0).getDate()
  const isToday = (d: number) => today.getFullYear() === year && today.getMonth() === month && today.getDate() === d

  return (
    <section className="cal" aria-label="회의 달력">
      <div className="cal-head">
        <strong className="num">
          {year}년 {month + 1}월
        </strong>
        <span>
          <button type="button" className="icon-btn" aria-label="이전 달" onClick={() => setMonth((v) => Math.max(0, v - 1))}>‹</button>
          <button type="button" className="icon-btn" aria-label="다음 달" onClick={() => setMonth((v) => Math.min(11, v + 1))}>›</button>
        </span>
      </div>
      <div className="cal-grid">
        {[...WEEK].map((w) => (
          <span key={w} className="cal-w">{w}</span>
        ))}
        {Array.from({ length: blanks }, (_, i) => (
          <span key={'b' + i} />
        ))}
        {Array.from({ length: days }, (_, i) => {
          const d = i + 1
          const m = byDay.get(d)
          return m ? (
            <button key={d} type="button" className="cal-d num" data-has data-on={here === m.id} data-today={isToday(d)} title={`${m.topic}  ${m.date}`} onClick={() => open(m)}>
              {d}
            </button>
          ) : (
            <span key={d} className="cal-d num" data-today={isToday(d)}>
              {d}
            </span>
          )
        })}
      </div>
    </section>
  )
}

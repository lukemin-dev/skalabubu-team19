import { Icon } from '@astryxdesign/core/Icon'
import { useState, type ReactNode } from 'react'
import { pageHref, type Ctx } from '../App'
import { GAP } from '../ui'

// 4페이지 이용권. 숫자는 PRD 5장(무료 · 팀 · 회사)과 app/brain/pricing.py 에 맞춘다.
type Plan = { key: 'free' | 'team' | 'company'; name: string; hours: number; price: string; per?: string; for: string; features: string[]; icon: ReactNode }

const svg = (d: ReactNode) => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {d}
  </svg>
)

const PLANS: Plan[] = [
  {
    key: 'free',
    name: '무료',
    hours: 3,
    price: '0원',
    per: '/월',
    for: '처음 써 보는 작은 팀',
    features: ['한 달 회의 3시간', '결정 장부 1개', 'AI 알림은 카드로만'],
    icon: svg(<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" />),
  },
  {
    key: 'team',
    name: '팀',
    hours: 30,
    price: '59,000원',
    per: '/월',
    for: '매주 회의하는 프로젝트 팀',
    features: ['한 달 회의 30시간', '결정 장부 5개', 'AI가 목소리로 바로 알림', '자동 음성과 카드 우선 중 고르기'],
    icon: svg(
      <>
        <circle cx="9" cy="8" r="3" />
        <path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6" />
        <path d="M16 5.5a3 3 0 0 1 0 5M18 14c2 .8 3 2.8 3 6" />
      </>,
    ),
  },
  {
    key: 'company',
    name: '회사',
    hours: 300,
    price: '견적',
    for: '여러 팀이 함께 쓰는 회사',
    features: ['한 달 회의 300시간', '결정 장부 수는 계약으로', '권한별 장부 검색'],
    icon: svg(
      <>
        <path d="M4 21V5l8-2v18M12 21h8V9l-8-2" />
        <path d="M8 8h.01M8 12h.01M8 16h.01M16 12h.01M16 16h.01" />
      </>,
    ),
  },
]

// 지금 요금제 이름('무료 요금제' 등)에서 카드 하나를 고른다.
const current = (plan: string) => (plan.startsWith('무료') ? 'free' : plan.startsWith('팀') ? 'team' : 'company')
// PRD: 수요와 기능을 채우는 확정가 요금제 중 가장 싼 것. 회의는 음성을 쓰므로 무료(카드만)는 후보가 아니다.
const recommend = (usedHours: number) => (usedHours <= 30 ? 'team' : 'company')

export default function Plans({ ctx }: { ctx: Ctx }) {
  const { project } = ctx
  const now = current(project.plan)
  const best = recommend(project.usedHours)
  const [preview, setPreview] = useState<Plan>()

  function choose(p: Plan) {
    if (ctx.mode === 'live') return setPreview(p)
    ctx.setProject((x) => ({ ...x, plan: `${p.name} 요금제`, limitHours: p.hours }))
  }

  return (
    <div className="solo-screen">
      <header className="solo-bar">
        <a className="solo-back" href={pageHref('/')}>
          {svg(<path d="M19 12H5M11 6l-6 6 6 6" />)}
          회의로 돌아가기
        </a>
      </header>
      <main className="plans-page">
        <header className="plans-head">
          <h1>이용권</h1>
          <p>
            {project.name}{GAP}이번 달 <span className="num">{project.usedHours} / {project.limitHours}</span>시간 사용
          </p>
        </header>
        {preview && <p role="status">
          {preview.name} 요금제 이용 예시{GAP}월 {preview.hours}시간{GAP}
          현재 사용량 기준 {Math.abs(preview.hours - project.usedHours).toLocaleString('ko-KR')}시간 {preview.hours >= project.usedHours ? '남음' : '초과'}
        </p>}

        <div className="plans">
          {PLANS.map((p) => {
            const mine = p.key === now
            const top = p.key === best
            return (
              // 추천(팀) 카드는 늘 강조한다: 밝은 테두리, 점무늬 빛, 흰 버튼.
              <section key={p.key} className="plan" data-best={top} data-mine={mine} aria-labelledby={`plan-${p.key}`}>
                <div className="plan-top">
                  <span className="plan-icon">{p.icon}</span>
                  <h2 id={`plan-${p.key}`}>{p.name}</h2>
                  {mine && <span className="plan-mine">사용 중</span>}
                  {top && <em>추천</em>}
                </div>
                <div className="plan-price">
                  <b>{p.price}</b>
                  {p.per && <span>{p.per}</span>}
                </div>
                <p className="plan-for">{p.for}</p>
                {/* 버튼을 가격 바로 아래에 둔다(기능 목록과 버튼 사이가 뜨지 않게). 회사형은 PRD에서 설계만 있어 아직 못 바꾼다. */}
                <button type="button" className="plan-btn" data-v={top ? 'primary' : undefined} disabled={mine || p.key === 'company'} onClick={() => choose(p)}>
                  {mine ? '사용 중인 요금제' : p.key === 'company' ? '도입 문의 준비 중' : ctx.mode === 'live' ? `${p.name} 요금제와 비교` : `${p.name} 요금제로 바꾸기`}
                </button>
                <ul>
                  {p.features.map((f) => (
                    <li key={f}>
                      <Icon icon="check" size="sm" />
                      {f}
                    </li>
                  ))}
                </ul>
              </section>
            )
          })}
        </div>
      </main>
    </div>
  )
}

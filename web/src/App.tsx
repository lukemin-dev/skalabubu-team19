import { Theme } from '@astryxdesign/core/theme'
import { neutralTheme } from '@astryxdesign/theme-neutral/built'
import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from 'react'
import { PROJECTS, TRIAL, type Company, type Meeting, type Mode, type Project, type Provider } from './data'
import type { Profiles } from './speakerTurns'
import MiniCalendar from './MiniCalendar'
import MeetingDone from './pages/MeetingDone'
import MeetingList from './pages/MeetingList'
import MeetingLive from './pages/MeetingLive'
import MyPage from './pages/MyPage'
import Plans from './pages/Plans'
import Pricing from './pages/Pricing'
import Replay from './pages/Replay'
import { Btn, GAP, Tree, TreeItem } from './ui'

// 주소의 # 뒤만 본다: #/ , #/live/<id> , #/done/<id>(결과 보고서) , #/replay/<id>(회의 다시 보기) , #/plan(이용권) , #/me(마이페이지) , #/pricing(제공사 PM 요금제 설계)
// 로그인 전에는 주소와 상관없이 로그인 화면만 보인다.
const onHash = (cb: () => void) => {
  addEventListener('hashchange', cb)
  return () => removeEventListener('hashchange', cb)
}
const practicePath = /^#(\/practice\/([ABC]))(?=\/|$)/
export const pageHref = (path: string) => '#' + (location.hash.match(practicePath)?.[1] ?? '') + path
export const go = (path: string) => {
  location.hash = pageHref(path)
}

export type Ctx = {
  mode: Mode
  dark: boolean
  setDark: (d: boolean) => void
  company: Company
  member: Member
  saved: Workspace
  project: Project
  update: (id: string, change: (m: Meeting) => Meeting) => void
  add: (m: Meeting) => void
  setProject: (change: (p: Project) => Project) => void
  logout: () => Promise<void>
}

// 화면 색 바꾸기: 다크일 때는 해(밝게), 라이트일 때는 달(어둡게) 아이콘 하나.
export function ThemeButton({ ctx }: { ctx: Ctx }) {
  const label = ctx.dark ? '밝은 화면으로 바꾸기' : '어두운 화면으로 바꾸기'
  return (
    <button type="button" className="icon-btn" aria-label={label} title={label} onClick={() => ctx.setDark(!ctx.dark)}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
        {ctx.dark ? (
          <>
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
          </>
        ) : (
          <path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5Z" />
        )}
      </svg>
    </button>
  )
}

function Shell({ ctx, here, children }: { ctx: Ctx; here?: string; children: ReactNode }) {
  const { project } = ctx
  const [open, setOpen] = useState(true)
  return (
    <div className="shell">
      {/* 맨 위 띠: 왼쪽 로고, 오른쪽 화면 색 · 새 회의. 아래 가로선이 사이드바와 본문 위를 가른다. */}
      <header className="topbar">
        <a className="brand" href={pageHref('/')}>
          <span className="brand-mark" aria-hidden="true" />
          SKALabubu
        </a>
        <div className="tools">
          <ThemeButton ctx={ctx} />
          <Btn onClick={() => go('/new')}>+ 새 회의</Btn>
          {/* 내 이름 첫 글자: 누르면 마이페이지 */}
          {!TRIAL && <button type="button" className="avatar" aria-label="마이페이지" title="마이페이지" onClick={() => { location.hash = '#/me' }}>
            {ctx.member.provider === 'naver' ? 'N' : 'G'}
          </button>}
        </div>
      </header>
      <aside className="side">
        <nav>
          <Tree on open={open} title={project.name} onTitle={() => { setOpen(!open); go('/') }}>
            {open && project.meetings.map((m, i) => (
              <TreeItem key={m.id} i={i} on={here === m.id} onClick={() => go(m.status === 'done' ? `/done/${m.id}` : `/live/${m.id}`)}>
                {m.topic}
              </TreeItem>
            ))}
            {open && <TreeItem i={project.meetings.length} tone="add" onClick={() => go('/new')}>+ 새 회의</TreeItem>}
          </Tree>
          {ctx.mode === 'demo' && (Object.keys(PROJECTS) as Company[]).filter(c => c !== ctx.company).map(c =>
            <a key={c} className="side-link" href={`#/practice/${c}/`}>{PROJECTS[c].name} 연습</a>
          )}
        </nav>
        <MiniCalendar ctx={ctx} here={here} />
        {ctx.member.is_pm && <a className="side-link" href="#/pricing">요금제 설계와 분석 →</a>}
        {TRIAL && <a className="side-link" href="https://github.com/lukemin-dev/skalabubu-team19">GitHub에서 코드 보기</a>}
        {!TRIAL && <a className="side-link" href={ctx.mode === 'demo' ? '#/' : '#/practice/A/'}>
          {ctx.mode === 'demo' ? '내 장부로 돌아가기' : '예시 회의로 연습하기'}
        </a>}
        {!TRIAL && <button type="button" className="side-link" onClick={logout}>로그아웃</button>}
        {!TRIAL && <button type="button" className="side-foot" aria-current={here === 'plan' ? 'page' : undefined} onClick={() => go('/plan')}>
          <span>
            {project.plan}{GAP}이번 달 <span className="num">{project.usedHours} / {project.limitHours}</span>시간
          </span>
          <div className="meter">
            <i style={{ width: `${Math.min(100, (project.usedHours / project.limitHours) * 100)}%` }} />
          </div>
        </button>}
      </aside>
      <main className="main">{children}</main>
    </div>
  )
}

type Member = { member_id: string; provider: Provider; company: Company | null; is_pm: boolean }
export type Workspace = {
  revision: number
  policy: { mode: string }
  company: Company
  meetings: Meeting[]
  decision: string
  decisions: string[]
  meeting_number: number
  agenda: string[]
  history: { id: string; action: string; reason: string; text: string; agreed_text: string | null }[]
  proposals: { id: string; status: string; text: string }[]
  exceptions: { id: string; text: string; event: string; ends_at: string; active: boolean }[]
  usage: { seconds_used: number; seconds_limit: number; plan: 'team' | 'free' | 'quote' }
}

async function logout() {
  try {
    const res = await fetch('/meeting/auth/logout', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}',
    })
    if (res.ok || res.status === 401) return location.replace('/meeting/')
  } catch { /* Leave the session visible so the user can retry. */ }
  window.alert('로그아웃을 완료하지 못했어요. 다시 시도해 주세요.')
}

export default function App() {
  const [session, setSession] = useState<{ member: Member; workspace: Workspace }>()
  const [error, setError] = useState(false)
  useEffect(() => {
    let active = true
    async function load() {
      const me = await fetch('/meeting/auth/me', { cache: 'no-store' })
      if (me.status === 401) return location.replace('/meeting/')
      if (!me.ok) throw Error()
      const member: Member = await me.json()
      const state = await fetch('/meeting/api/state', { cache: 'no-store' })
      if (state.status === 401) return location.replace('/meeting/')
      if (!state.ok) throw Error()
      const workspace: Workspace = await state.json()
      const rounds = await fetch('/meeting/api/rounds', { cache: 'no-store' })
      if (rounds.status === 401) return location.replace('/meeting/')
      if (!rounds.ok) throw Error()
      workspace.meetings = await rounds.json()
      if (active) setSession({ member, workspace })
    }
    load().catch(() => { if (active) setError(true) })
    const refresh = (event: PageTransitionEvent) => { if (event.persisted) location.reload() }
    window.addEventListener('pageshow', refresh)
    return () => { active = false; window.removeEventListener('pageshow', refresh) }
  }, [])
  if (error) return <main><p role="alert">장부를 열 수 없어요.</p><button onClick={() => location.reload()}>다시 시도</button></main>
  if (!session) return <main aria-busy="true">장부를 여는 중이에요.</main>
  return <MemberApp {...session} />
}

const VISITOR: Member = { member_id: 'visitor', provider: 'google', company: null, is_pm: false }
const NO_LEDGER: Workspace = {
  revision: 0, policy: { mode: 'off' }, company: 'A', meetings: [], decision: '', decisions: [], meeting_number: 1,
  agenda: [], history: [], proposals: [], exceptions: [], usage: { seconds_used: 0, seconds_limit: 0, plan: 'free' },
}

// 체험 페이지에는 내 장부가 없으므로, 연습 주소가 아니면 A사 연습 회의로 연다.
export function TrialApp() {
  const hash = useSyncExternalStore(onHash, () => location.hash)
  const inside = practicePath.test(hash)
  useEffect(() => { if (!inside) location.replace('#/practice/A/') }, [inside])
  return inside ? <MemberApp member={VISITOR} workspace={NO_LEDGER} /> : null
}

function MemberApp({ member, workspace }: { member: Member; workspace: Workspace }) {
  const hash = useSyncExternalStore(onHash, () => location.hash)
  const practice = hash.match(practicePath)
  const mode: Mode = practice ? 'demo' : 'live'
  const [, page = '', id = ''] = hash.replace(practice?.[0] ?? /^#/, '').split('/')
  const company = practice ? practice[2] as Company : workspace.company
  const [dark, setDark] = useState(true)
  const voiceProfiles = useRef(new Map<string, Profiles>())
  const meetingKey = JSON.stringify([mode, company, id])
  function profilesForMeeting() {
    const profiles = voiceProfiles.current.get(meetingKey) ?? []
    voiceProfiles.current.set(meetingKey, profiles)
    return profiles
  }
  const [samples, setSamples] = useState(PROJECTS)
  const [live, setLive] = useState<Project>(() => ({
    name: member.company ? `${workspace.company}사 장부` : '나의 연습 장부',
    plan: { team: '팀 요금제', free: '무료 요금제', quote: '회사 요금제' }[workspace.usage.plan],
    decision: workspace.decision,
    decidedAt: '',
    exceptions: workspace.exceptions.filter(e => e.active).map(e => ({ text: e.text, event: e.event, endsAt: e.ends_at })),
    meetings: workspace.meetings,
    usedHours: Math.round(workspace.usage.seconds_used / 3600 * 10) / 10,
    limitHours: workspace.usage.seconds_limit / 3600,
  }))
  useEffect(() => {
    document.documentElement.dataset.mode = dark ? 'dark' : 'light'
  }, [dark])

  const setProject: Ctx['setProject'] = mode === 'live' ? setLive : change =>
    setSamples(projects => ({ ...projects, [company]: change(projects[company]) }))
  const ctx: Ctx = {
    mode,
    dark,
    setDark,
    company,
    member,
    logout,
    project: mode === 'live' ? live : { ...samples[company], name: `연습 · ${samples[company].name}` },
    saved: workspace,
    setProject,
    update: (mid, change) => setProject((p) => ({ ...p, meetings: p.meetings.map((m) => (m.id === mid ? change(m) : m)) })),
    add: (m) => setProject(p => ({
      ...p,
      meetings: [m, ...p.meetings.map(previous =>
        mode === 'live' && previous.status === 'live' ? { ...previous, status: 'done' as const } : previous
      )],
    })),
  }
  const meeting = ctx.project.meetings.find((m) => m.id === id)

  return (
    // Astryx 아이콘이 테마를 읽어서 감싸 둔다. 색은 app.css 가 정한다.
    <Theme theme={neutralTheme} mode={dark ? 'dark' : 'light'}>
      {page === 'live' && meeting && meeting.status !== 'done' ? (
        <MeetingLive key={meetingKey} ctx={ctx} meeting={meeting} profilesForMeeting={profilesForMeeting} />
      ) : page === 'pricing' && member.is_pm ? (
        <Shell ctx={ctx}><Pricing ctx={ctx} /></Shell>
      ) : page === 'done' && meeting ? (
        // 결과 보고서도 사이드바 없이 혼자 뜨는 화면
        <MeetingDone key={meetingKey} ctx={ctx} meeting={meeting} />
      ) : page === 'replay' && meeting ? (
        <Replay ctx={ctx} meeting={meeting} />
      ) : page === 'me' && !TRIAL ? (
        <MyPage ctx={ctx} />
      ) : page === 'plan' && !TRIAL ? (
        // 이용권은 사이드바 · 위쪽 띠 없이 혼자 뜨는 화면
        <Plans ctx={ctx} />
      ) : (
        // #/new 는 목록 위에 '새 회의' 창을 연 상태
        <Shell ctx={ctx}><MeetingList key={page} ctx={ctx} startNew={page === 'new'} /></Shell>
      )}
    </Theme>
  )
}

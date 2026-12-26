// 예시 데이터와 서버 호출. 화면은 이 파일만 보고 그린다.
// 데모 회의 기록은 src/mock (AMI 실제 회의를 한국어로 옮긴 것, 출처는 src/mock/README.md).

import type { Tone } from './ui'

export type Mode = 'demo' | 'live'
// 로그인한 사람. provider 는 어느 계정으로 들어왔는지.
export type Provider = 'naver' | 'google'
export type Company = 'A' | 'B' | 'C'
export type Action = 'keep' | 'change' | 'exception' | 'defer'
export const ACTION_LABEL: Record<Action, string> = {
  keep: '유지',
  change: '변경',
  exception: '이번만 예외',
  defer: '보류',
}

export type CardKind = 'conflict' | 'clarify' | 'off_topic' | 'extra' | 'loop'
export const KIND_LABEL: Record<CardKind, string> = {
  conflict: '지난 결정과 어긋남',
  clarify: '범위 확인',
  off_topic: '논점 벗어남',
  extra: '추가 논의 사항',
  loop: '반복되는 논의',
}

// 카드를 닫을 때 고른 결과의 색
export const OUTCOME_TONE: Record<string, Tone> = { 유지: 'ok', 변경: 'info', '이번만 예외': 'warn', 보류: 'info', '틀렸어요 신고': 'bad', 등록: 'ok' }

export type Card = {
  id: string
  kind: CardKind
  text: string // 방금 발언
  autoVoice?: boolean
  voiceRevision?: number
  prior?: string // 지난 합의 원문
  say: string // AI가 묻는 한 문장
  choices?: string[]
}
export type LogEntry = { kind: CardKind; text: string; outcome: string; reason: string; agenda: number }
export type Agenda = { title: string; subs: { text: string; done: boolean }[] }
// role: BE · FE · PM · ETC, steps: 그 일을 끝내는 세부 단계(Jira 하위 작업이 된다)
export type Task = { title: string; owner: string; due: string; evidence: string; epic?: string; role?: string; steps?: string[]; story?: string }
// 대화방 한 줄: 사람 말(받아 적은 글)과 AI가 한 말이 한 목록에 시간 순으로 쌓인다.
export type ChatMsg = { id: string; ai: boolean; speaker: string; text: string; outcome?: string; at?: string } // at: 회의 시작부터 지난 시간 mm:ss
export type Meeting = {
  id: string
  round?: number
  date: string
  topic: string
  status: 'planned' | 'live' | 'done'
  jiraRegistrationAvailable?: boolean
  people: string[]
  agendas: Agenda[]
  log: LogEntry[]
  tasks: Task[]
  summary?: string // 끝난 회의의 요약. 없으면 결과 보고서가 기록으로 짧게 만든다
  chat?: ChatMsg[] // 회의 중 대화(사람 말 · AI 말). '회의 다시 보기'가 이걸 그린다
  minutes: number
  jiraKey?: string // Jira 이슈로 오간 회의면 그 키(예: MEET-3)
  jiraUrl?: string
  epicKey?: string // 회의 일감의 상위 Jira 에픽. 할 일은 이 에픽 아래로 들어간다
  epicName?: string
}
export type Project = {
  name: string
  plan: string
  decision: string
  decidedAt: string
  exceptions: { text: string; event: string; endsAt: string }[]
  usedHours: number
  limitHours: number
  meetings: Meeting[]
}

// 체험 페이지(npm run build:trial): 서버와 로그인 없이 연습 회의만 보여 준다.
export const TRIAL = import.meta.env.VITE_TRIAL === '1'

// 데모(mock) 기록은 src/mock 에 있다. 화면은 여기서 함께 가져다 쓴다.
export { PROJECTS, SCRIPTS } from './mock'

// 데모에서 '예시 발언'을 누를 때마다 순서대로 나오는 말.
export type ScriptLine = { speaker: string; text: string; card?: Omit<Card, 'id' | 'text'>; done?: [number, number] }

// 데모에서 직접 입력한 말을 가르는 임시 규칙. 실제 판정은 서버(/utterances)가 한다.
export function demoJudge(text: string, decision: string, script: ScriptLine[]): Omit<Card, 'id' | 'text'> | undefined {
  const line = script.find((s) => s.text === text)
  if (line) return line.card
  if (/\?|아니|뜻은|예전에|했었/.test(text)) return undefined
  if (decision.includes('구글') && /구글/.test(text) && /빼|막|없애/.test(text) && !/데모|시연|이번/.test(text))
    return { kind: 'conflict', prior: decision, say: `잠깐만요. 지난 합의는 "${decision}"입니다. 바꾸는 건가요?` }
  return undefined
}

export const demoAgenda = (topic: string) => [`${topic}: 범위 정하기`, `${topic}: 예외와 일정`, '담당과 기한 확인']

// ---- 실제 연결: docs/WORK_SPLIT.md 4장의 주소 ----
const API = '/meeting/api'

// A microphone turn shares the time left after speech ends across STT, judgement and narration.
export function liveBudgetHeaders(deadline?: number): Record<string, string> {
  return deadline === undefined ? {} : { 'X-Meeting-Budget-Ms': String(Math.max(0, Math.floor(deadline - performance.now()))) }
}

export async function call<T = Record<string, unknown>>(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST', deadline?: number): Promise<T> {
  const r = await fetch(API + path, {
    method,
    headers: { 'Content-Type': 'application/json', ...liveBudgetHeaders(deadline) },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => {
    throw new Error('서버에 연결할 수 없습니다. 백 서버가 켜져 있는지 확인해 주세요.')
  })
  if (r.status === 401) location.replace('/meeting/')
  const json = await r.json().catch(() => ({}))
  if (!r.ok) throw Object.assign(new Error(typeof json.detail === 'string' ? json.detail : `서버 오류 (${r.status})`), { status: r.status })
  return json as T
}

type Proposal = { revision: number; old_quote: string; id: string; text: string; prior: string; status: string; say?: string; choices?: string[] }
type State = { revision: number; analysis_against?: string; policy: { mode: string }; company: Company; decision: string; analysis?: string; analysis_proposal_id?: string | null; proposals: Proposal[] }

export async function liveAgenda(topic: string, round: number) {
  return (await call<{ items: string[] }>('/agenda', { topic, meeting_number: round })).items
}

// 새 회의를 명시적으로 시작할 때만 회차를 넘긴다. 같은 회차 번호로 재시도하면 서버가 중복 진행을 막는다.
export async function startRound(current: number, items: string[], topic: string, source?: Meeting) {
  if (items.length > 12 || items.some(item => item.length > 300))
    throw new Error('안건은 최대 12개이며, 각 안건은 300자 이내로 입력해 주세요.')
  const { meeting_number } = await call<{ meeting_number: number }>('/next', {
    meeting_number: current, items, topic: topic.trim(), jira_key: source?.jiraKey,
    epic_key: source?.epicKey, epic_name: source?.epicName,
  })
  return meeting_number
}

// '12/02 18:00' → 시간대가 든 시각(서버가 받는 꼴). 올해 기준으로 이미 지났으면 내년으로 본다.
export function endsAtIso(text: string) {
  const m = text.trim().match(/^(\d{1,2})\s*\/\s*(\d{1,2})(?:\s+(\d{1,2})(?::(\d{2}))?)?$/)
  if (!m) throw new Error("언제까지는 '12/02 18:00' 처럼 월/일 시:분으로 적어 주세요.")
  const [month, day, hour, minute] = [Number(m[1]), Number(m[2]), m[3] === undefined ? 23 : Number(m[3]), m[4] === undefined ? (m[3] === undefined ? 59 : 0) : Number(m[4])]
  const now = new Date()
  const at = new Date(now.getFullYear(), month - 1, day, hour, minute)
  if (at.getMonth() !== month - 1 || at.getDate() !== day || hour > 23 || minute > 59) throw new Error('없는 날짜나 시각입니다. 다시 적어 주세요.')
  if (at <= now) at.setFullYear(at.getFullYear() + 1)
  return at.toISOString()
}

export async function liveJudge(text: string, round?: number, messageId?: string, speaker?: string, deadline?: number): Promise<Card | undefined> {
  const s = await call<State>('/utterances', { text, meeting_number: round, message_id: messageId, speaker }, 'POST', deadline)
  // 이번 발언으로 생긴 제안을 번호로 찾는다. 열린 제안 중 마지막을 집으면 앞서 닫지 않은 다른 제안이 잡힌다.
  // 같은 발언을 다시 넣으면 서버가 번호 없이 앞선 판정만 돌려주므로, 그때는 같은 글의 열린 제안을 찾는다.
  const p = s.proposals.find((x) => x.id === s.analysis_proposal_id) ?? s.proposals.findLast((x) => x.status === 'open' && x.text === text)
  const autoVoice = s.policy?.mode === 'auto_voice' && Boolean(s.analysis_proposal_id)
  const id = p?.id ?? crypto.randomUUID()
  // 서버가 모르는 값을 주면 아무것도 띄우지 않는다 (4-2).
  if (s.analysis === 'off_topic')
    return { id, autoVoice, kind: 'off_topic', text, say: p?.say || '안건에서 벗어난 이야기로 보입니다. 안건으로 돌아갈까요?' }
  if (s.analysis === 'new_decision')
    return { id, kind: 'extra', text, say: '장부에 없는 새 합의로 보입니다. 추가 논의 사항으로 적어 둘까요?' }
  if (s.analysis !== 'conflict' && s.analysis !== 'clarify') return undefined
  if (!p) return undefined
  return {
    id: p.id,
    kind: s.analysis,
    autoVoice,
    voiceRevision: s.analysis_against === 'decision' && p.old_quote === p.prior && p.revision === s.revision ? p.revision : undefined,
    text: p.text,
    prior: p.prior,
    say: p.say || (s.analysis === 'clarify' ? '어느 범위에 적용하는 말인지 골라 주세요.' : `지난 합의는 "${p.prior}"입니다. 바꾸는 건가요?`),
    choices: p.choices?.length ? p.choices : s.analysis === 'clarify' ? ['정식판', '고객 데모', '나중에 정함'] : undefined,
  }
}

export function tasksCsv(tasks: Task[]) {
  const q = (s: string) => `"${s.replaceAll('"', '""')}"`
  const rows = [['Summary', 'Assignee', 'Due Date', 'Description'], ...tasks.map((t) => [t.title, t.owner, t.due, `근거 발언: ${t.evidence}`])]
  return '﻿' + rows.map((r) => r.map(q).join(',')).join('\r\n')
}

// Jira 연결. 회의 = meeting 라벨 붙은 Jira 이슈. 서버(/meeting/api/jira)가 Jira를 대신 부른다.
export type JiraMeeting = { key: string; title: string; date: string; time: string; url: string; status: string; epic_key?: string; epic_name?: string; agenda?: string[] }
export type JiraPushed = {
  epics: { name: string; key: string; url: string }[]
  tasks: { title: string; key: string; url: string; epic: string; owner: string; assigned: boolean; role?: string; story?: string; steps?: { key: string; title: string; url: string }[] }[]
  stories?: { title: string; key: string; url: string; due: string }[]
}
export type JiraReceipt = { status: 'unregistered' | 'sending' | 'check_jira' | 'registered'; result: JiraPushed | null }
export const jira = {
  receipt: (round: number) => call<JiraReceipt>(`/jira/receipts/${round}`),
  status: () => call<{ connected: boolean; project: string; site: string }>('/jira/status'),
  meetings: () => call<{ meetings: JiraMeeting[] }>('/jira/meetings').then((r) => r.meetings),
  add: (title: string, date: string, time: string, round?: number) =>
    call<JiraMeeting>('/jira/meetings', { title, date, time, meeting_number: round }),
  push: (tasks: Task[], round: number, meetingKey = '', epicKey = '') =>
    call<JiraPushed>('/jira/push', {
      tasks: tasks.map(({ title, owner, due, evidence, epic, role, steps, story }) => ({ title, owner, due, evidence, epic: epic ?? '', role: role ?? '', steps: steps ?? [], story: story ?? '' })),
      meeting_number: round,
      meeting_key: meetingKey,
      epic_key: epicKey,
    }),
}

export function fromJira(j: JiraMeeting): Meeting {
  const d = j.date ? new Date(j.date + 'T00:00') : undefined
  const date = d ? `${String(d.getMonth() + 1).padStart(2, '0')}/${String(d.getDate()).padStart(2, '0')} (${'일월화수목금토'[d.getDay()]})${j.time ? ' ' + j.time : ''}` : '날짜 없음'
  const agendas = (j.agenda ?? []).map((title) => ({ title, subs: [] }))
  return { id: 'jira-' + j.key, jiraKey: j.key, jiraUrl: j.url, epicKey: j.epic_key || undefined, epicName: j.epic_name || undefined, date, topic: j.title, status: 'planned', people: [], agendas, log: [], tasks: [], minutes: 0 }
}

// 회의의 n+1번째 팀원. 결정은 확정하지 않고 답과 다음 걸음만 준다.
// 회의가 결론 없이 빙빙 도는지 AI 리더가 본다. 돌고 있으면 지금 정하자는 말과 선택지를 준다.
export const checkLoop = (agenda: string[], recent: string[], deadline?: number) =>
  call<{ looping: boolean; say: string; options: string[] }>('/loop', { agenda, recent }, 'POST', deadline)

export const askTeammate = (question: string, agenda: string[], recent: string[]) =>
  call<{ reply: string; next: string }>('/teammate', { question, agenda, recent })

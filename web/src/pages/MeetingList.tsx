import { Icon } from '@astryxdesign/core/Icon'
import { useEffect, useState } from 'react'
import { go, type Ctx, type Workspace } from '../App'
import { call, demoAgenda, fromJira, jira, liveAgenda, startRound, TRIAL, type Meeting } from '../data'
import { Btn, Field, GAP, Pill, Row, Seg, type Tone } from '../ui'

const STATUS: Record<Meeting['status'], [string, Tone]> = {
  planned: ['예정', 'info'],
  live: ['진행 중', 'live'],
  done: ['끝남', 'ok'],
}

function SavedLedger({ initial }: { initial: Workspace }) {
  const [ledger, setLedger] = useState(initial)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let active = true
    call<Workspace>('/state').then(s => { if (active) setLedger(s) })
      .catch(() => { if (active) setFailed(true) })
    return () => { active = false }
  }, [])
  return <section className="sec" aria-label="저장된 장부">
    <h2>저장된 장부</h2>
    {failed && <p role="alert">최신 장부를 불러오지 못했어요. 다시 열어 확인해 주세요.</p>}
    {ledger.decisions.map((d, i) => <p key={i}>현재 합의 · {d}</p>)}
    {ledger.agenda.length > 0 && <p>이번 회의 안건 · {ledger.agenda.join(' / ')}</p>}
    {ledger.proposals.map(p => <p key={p.id}>{p.status === 'deferred' ? '보류' : '검토 대기'} · {p.text}</p>)}
    {ledger.exceptions.filter(e => e.active).map(e => <p key={e.id}>이번만 예외 · {e.event} · {e.text}</p>)}
    {ledger.history.length > 0 && <details><summary>지난 결정 {ledger.history.length}건</summary>
      {ledger.history.map(h => <p key={h.id}>{h.agreed_text || h.text} · {h.reason}</p>)}
    </details>}
  </section>
}

export default function MeetingList({ ctx, startNew }: { ctx: Ctx; startNew?: boolean }) {
  const { project } = ctx
  const [open, setOpen] = useState(!!startNew)
  const [filter, setFilter] = useState<'all' | 'planned' | 'done'>('all')
  const meetings = project.meetings.filter((m) => filter === 'all' || (filter === 'done' ? m.status === 'done' : m.status !== 'done'))

  // Jira 연결: Jira의 회의(meeting 라벨)를 목록에 더한다. Jira가 원본이라 웹에서 추가한 회의도 여기로 다시 온다.
  const jiraAllowed = ctx.mode === 'live' && ctx.member.is_pm
  const [jiraOn, setJiraOn] = useState<{ project: string } | null>(null)
  const [jiraMsg, setJiraMsg] = useState('')
  const [form, setForm] = useState({ title: '', date: new Date().toLocaleDateString('sv-SE'), time: '' })
  async function pullJira() {
    try {
      const s = await jira.status()
      if (!s.connected) return setJiraMsg('Jira 연결이 설정되지 않았어요.')
      setJiraOn({ project: s.project })
      const found = (await jira.meetings()).map(fromJira)
      ctx.setProject((p) => ({
        ...p,
        meetings: [...p.meetings, ...found.filter((f) => !p.meetings.some((m) => m.jiraKey === f.jiraKey))],
      }))
      setJiraMsg(`Jira ${s.project} 연결됨: 회의 ${found.length}건`)
    } catch (e) {
      setJiraMsg((e as Error).message)
    }
  }
  useEffect(() => {
    if (jiraAllowed) pullJira()
    // 목록에 들어올 때 한 번 Jira를 다시 읽는다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jiraAllowed])
  async function addToJira() {
    try {
      await jira.add(form.title.trim(), form.date, form.time)
      setForm({ ...form, title: '' })
      await pullJira()
    } catch (e) {
      setJiraMsg((e as Error).message)
    }
  }

  async function start(m: Meeting) {
    if (m.status === 'done') return go(`/done/${m.id}`)
    if (jiraAllowed && m.jiraKey && m.round === undefined) {
      try {
        const current = project.meetings.find(item => item.round !== undefined)?.round ?? ctx.saved.meeting_number
        const round = await startRound(current, m.agendas.map(item => item.title), m.topic, m)
        const id = `round-${round}`
        ctx.setProject(p => ({ ...p, meetings: [
          { ...m, id, round, status: 'live' },
          ...p.meetings.filter(item => item.id !== m.id && item.id !== id).map(item =>
            item.status === 'live' ? { ...item, status: 'done' as const } : item),
        ] }))
        go(`/live/${id}`)
      } catch (e) {
        setJiraMsg((e as Error).message)
      }
      return
    }
    ctx.update(m.id, (x) => ({ ...x, status: 'live' }))
    go(`/live/${m.id}`)
  }

  return (
    <div className="wrap">
      <header className="head">
        <div>
          <h1>회의</h1>
          <p>{project.name}{GAP}회의 {project.meetings.length}건</p>
          {ctx.mode === 'demo' && !TRIAL && <p>예시 데이터로 연습 중이에요.</p>}
        </div>
      </header>

      {TRIAL && <p className="trial-note">
        예정된 회의를 열고 <b>예시 발언</b>을 여러 번 눌러 보세요. 지난 합의와 어긋나는 말이 나오면 카드가 뜹니다.
        이 페이지의 카드는 미리 적어 둔 예시이고, AI를 부르지 않습니다.
      </p>}
      {ctx.mode === 'live' && <SavedLedger initial={ctx.saved} />}
      {jiraAllowed && <section className="sec jira-sec" aria-label="Jira 회의">
        <p className="hint">{jiraMsg || 'Jira 확인 중'}</p>
        {jiraOn && (
          <div className="sheet-row">
            <Field label="Jira에 추가할 회의 제목" value={form.title} onValue={(v) => setForm({ ...form, title: v })} placeholder="예: 로그인 방식 확정 회의" />
            <Field label="날짜" type="date" value={form.date} onValue={(v) => setForm({ ...form, date: v })} />
            <Field label="시각" type="time" value={form.time} onValue={(v) => setForm({ ...form, time: v })} />
            <Btn onClick={addToJira} disabled={!form.title.trim() || !form.date}>Jira에 회의 추가</Btn>
          </div>
        )}
      </section>}

      <section className="sec">
        {/* 거르기: 알약 대신 글자만. 고른 것만 밝다. */}
        <Seg
          plain
          label="회의 거르기"
          value={filter}
          onChange={setFilter}
          options={[
            ['all', `전체 ${project.meetings.length}`],
            ['planned', `예정 ${project.meetings.filter((m) => m.status !== 'done').length}`],
            ['done', `끝남 ${project.meetings.filter((m) => m.status === 'done').length}`],
          ]}
        />
        <div className="rows">
          {meetings.map((m) => {
            const [label, tone] = STATUS[m.status]
            return (
                <Row
                  key={m.id}
                  done={m.status === 'done'}
                  title={m.topic}
                  sub={`${m.date}${GAP}안건 ${m.agendas.length}개${m.epicName ? `${GAP}에픽 ${m.epicName}` : ''}`}
                  meta={
                    <>
                      {m.status === 'done' && <span className="num">AI가 짚은 일 {m.log.length}건</span>}
                      {m.jiraKey && <Pill t="info">Jira {m.jiraKey}</Pill>}
                      <Pill t={tone} dot>{label}</Pill>
                      <Icon icon="chevronRight" size="sm" />
                    </>
                  }
                  onClick={() => start(m)}
                />
            )
          })}
        </div>
      </section>

      {open && (
        <NewMeeting
          ctx={ctx}
          jiraOn={jiraAllowed && !!jiraOn}
          onClose={() => {
            setOpen(false)
            if (startNew) go('/') // 사이드바에서 열었으면 주소도 목록으로 되돌린다
          }}
        />
      )}
    </div>
  )
}

// 회의 전: 큰 주제를 넣으면 안건을 추천하고, 진행자가 고쳐서 확정한다.
function NewMeeting({ ctx, onClose, jiraOn }: { ctx: Ctx; onClose: () => void; jiraOn?: boolean }) {
  const [topic, setTopic] = useState('')
  const [items, setItems] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const currentRound = ctx.project.meetings[0]?.round ?? ctx.saved.meeting_number

  async function suggest() {
    if (!topic.trim() || busy) return
    setError('')
    setBusy(true)
    try {
      setItems(ctx.mode === 'demo' ? demoAgenda(topic) : await liveAgenda(topic, currentRound))
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy(false)
  }

  async function create() {
    if (busy) return
    const titles = items.map(t => t.trim()).filter(Boolean)
    setBusy(true)
    setError('')
    try {
      const round = ctx.mode === 'live' ? await startRound(currentRound, titles, topic) : undefined
      const id = round ? `round-${round}` : crypto.randomUUID()
      const now = new Date()
      ctx.add({
        id, round,
        date: `${String(now.getMonth() + 1).padStart(2, '0')}/${String(now.getDate()).padStart(2, '0')} (${'일월화수목금토'[now.getDay()]}) ${now.toTimeString().slice(0, 5)}`,
        topic,
        status: 'live',
        people: ctx.mode === 'demo' ? ['박서연', '김도윤', '이하늘'] : [],
        agendas: titles.map(title => ({ title, subs: [] })),
        log: [],
        tasks: [],
        minutes: 0,
      })
      if (jiraOn) {
        jira.add(topic, now.toLocaleDateString('sv-SE'), now.toTimeString().slice(0, 5), round)
          .then(j => ctx.update(id, m => ({ ...m, jiraKey: j.key, jiraUrl: j.url })))
          .catch(() => undefined)
      }
      onClose()
      go(`/live/${id}`)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="sheet-bg" onClick={onClose}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label="새 회의" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.key === 'Escape' && onClose()}>
        <div>
          <h2>새 회의</h2>
          <p style={{ margin: '4px 0 0', color: 'var(--sub)' }}>주제를 넣으면 다룰 안건을 추천합니다.</p>
        </div>
        {error && <div className="err">{error}</div>}
        <div className="sheet-row">
          <Field label="오늘 회의의 큰 주제" value={topic} onValue={setTopic} placeholder="예: 로그인 방식 확정" autoFocus onKeyDown={(e) => e.key === 'Enter' && suggest()} />
          <Btn onClick={suggest} disabled={!topic.trim() || busy}>{busy ? '추천 중' : '안건 추천'}</Btn>
        </div>
        {items.length > 0 && (
          <div className="rows">
            {items.map((t, i) => (
              <div key={i} className="sheet-row">
                <Field label={`안건 ${i + 1}`} hideLabel value={t} onValue={(v) => setItems(items.map((x, j) => (j === i ? v : x)))} />
                <Btn v="ghost" aria-label={`안건 ${i + 1} 지우기`} icon="close" onClick={() => setItems(items.filter((_, j) => j !== i))} />
              </div>
            ))}
            <div>
              <Btn v="ghost" onClick={() => setItems([...items, ''])}>안건 추가</Btn>
            </div>
          </div>
        )}
        <div className="end">
          <Btn v="ghost" onClick={onClose}>취소</Btn>
          <Btn v="primary" disabled={busy || !topic.trim() || !items.some((t) => t.trim())} onClick={create}>회의 시작</Btn>
        </div>
      </div>
    </div>
  )
}

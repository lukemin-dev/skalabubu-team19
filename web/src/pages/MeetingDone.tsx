import { useEffect, useState } from 'react'
import { go, pageHref, ThemeButton, type Ctx } from '../App'
import { call, jira, KIND_LABEL, OUTCOME_TONE, tasksCsv, type JiraReceipt, type Meeting, type Task } from '../data'
import { Btn, GAP, Pill } from '../ui'

// 할 일은 Jira 백로그처럼 보인다: 에픽 → 스토리(사용자 이야기) → 태스크(역할, 담당, 기한). 스토리가 없는 예전 기록은 '그 밖의 할 일'.
const OTHER = '그 밖의 할 일'
const storyOf = (t: Task) => t.story?.trim() || OTHER
const stepsLine = (t: Task) => (t.steps ?? []).join(' → ')

// 03 결과 보고서. 사이드바 없이 혼자 뜨는 문서: 요약 → AI가 짚은 일 → 안건 → 할 일.
// 상자 · 바탕색 · 연결선 없이 글자와 간격만으로 나눈다.
export default function MeetingDone({ ctx, meeting }: { ctx: Ctx; meeting: Meeting }) {
  const [tasks, setTasks] = useState(meeting.tasks)
  const [summary, setSummary] = useState('')
  const [exportId, setExportId] = useState('')
  const [closing, setClosing] = useState(false)
  const [overLimit, setOverLimit] = useState(false)
  const [transcriptOnly, setTranscriptOnly] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [error, setError] = useState('')
  const closed = meeting.status === 'done'
  const [jiraOn, setJiraOn] = useState(false)
  const [jiraSite, setJiraSite] = useState({ site: '', project: '' })
  const [receipt, setReceipt] = useState<JiraReceipt>()
  const [jiraError, setJiraError] = useState('')
  const pushed = receipt?.result
  const [pushing, setPushing] = useState(false)
  const isLivePM = ctx.mode === 'live' && ctx.member.is_pm
  // 정리가 끝난 결과 화면에서 바로 등록할 수 있다: 아직 종료 전이면 누를 때 회의를 종료(보고서 저장)하고 이어서 등록한다
  const canClose = ctx.mode === 'live' && !closed && !!exportId && meeting.round !== undefined
  const canPushToJira = (closed ? !!meeting.jiraRegistrationAvailable : canClose) && isLivePM && jiraOn && !!meeting.round && receipt?.status === 'unregistered'
  useEffect(() => {
    if (!isLivePM || !meeting.round || pushing) return
    let active = true
    const round = meeting.round
    let timer: ReturnType<typeof setTimeout>
    async function check() {
      try {
        const [s, stored] = await Promise.all([jira.status(), jira.receipt(round)])
        if (!active) return
        setJiraOn(s.connected)
        setJiraSite({ site: s.site, project: s.project })
        setReceipt(stored)
        if (stored.status === 'sending') timer = setTimeout(check, 2500)
      } catch (e) {
        if (active) setJiraError((e as Error).message)
      }
    }
    void check()
    return () => { active = false; clearTimeout(timer) }
  }, [isLivePM, meeting.round, pushing])
  async function pushToJira() {
    if (!canPushToJira || pushing || !meeting.round) return
    setPushing(true)
    setJiraError('')
    try {
      if (!closed) await closeRound()
      const result = await jira.push(tasks, meeting.round, meeting.jiraKey, meeting.epicKey)
      setReceipt({ status: 'registered', result })
    } catch (e) {
      setJiraError((e as Error).message)
      setReceipt(undefined)
    } finally {
      setPushing(false)
    }
  }

  useEffect(() => {
    if (ctx.mode !== 'live' || closed) return
    let active = true
    setError('')
    setExportId('')
    call<{ summary: string; tasks: Task[]; export_url: string }>('/end', { meeting_number: meeting.round, transcript_only: transcriptOnly })
      .then((r) => {
        if (!active) return
        setOverLimit(false)
        setSummary(r.summary)
        setTasks(r.tasks)
        setExportId(r.export_url.split('/').pop()!.replace(/\.csv$/, ''))
      })
      .catch((e: Error & { status?: number }) => {
        if (active) { setOverLimit(e.status === 413); setError(e.message) }
      })
    return () => { active = false }
  }, [ctx.mode, closed, meeting.round, attempt, transcriptOnly])

  function exportCsv() {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([tasksCsv(tasks)], { type: 'text/csv' }))
    a.download = `${meeting.topic}_할일.csv`
    a.click()
    URL.revokeObjectURL(a.href)
  }

  // 회의를 종료해 보고서를 서버에 남긴다. Jira 등록은 이 저장본으로만 된다
  async function closeRound() {
    await call(`/rounds/${meeting.round}/close`, { export_id: exportId, chat: meeting.chat ?? [],
      agendas: meeting.agendas, log: meeting.log })
    ctx.update(meeting.id, (m) => ({ ...m, status: 'done', jiraRegistrationAvailable: true, tasks, summary: summary || m.summary }))
  }

  async function finish() {
    if (ctx.mode === 'live' && !closed) {
      if (closing || !exportId) return
      if (meeting.round === undefined) return setError('이 회의의 회차를 찾지 못해 종료할 수 없습니다. 회의 목록에서 다시 열어 주세요.')
      setClosing(true)
      try {
        await closeRound()
      } catch (e) {
        setError((e as Error).message)
        setClosing(false)
        return
      }
    } else {
      ctx.update(meeting.id, (m) => ({ ...m, status: 'done', jiraRegistrationAvailable: ctx.mode === 'live', tasks, summary: summary || m.summary }))
    }
    go('/')
  }

  const stories = [...new Set(tasks.map(storyOf))].sort((a, b) => Number(a === OTHER) - Number(b === OTHER))
  const subs = meeting.agendas.flatMap((a) => a.subs)
  const stats = [...(meeting.people.length ? [`참석 ${meeting.people.length}명`] : []), `안건 ${meeting.agendas.length}개`, `세부 안건 ${subs.filter((s) => s.done).length}/${subs.length}`, `AI가 짚은 일 ${meeting.log.length}건`]
  const localSummary =
    `안건 ${meeting.agendas.length}개, 세부 안건 ${subs.filter((s) => s.done).length}/${subs.length}개를 다뤘습니다. ` +
    (meeting.log.length ? `AI가 짚은 ${meeting.log.length}건은 ${meeting.log.map((l) => l.outcome).join(', ')}(으)로 정리했습니다. ` : 'AI가 짚은 일은 없었습니다. ') +
    (tasks.length ? `할 일 ${tasks.length}건을 ${[...new Set(tasks.map((t) => t.owner))].join(', ')}에게 나눴습니다.` : '')

  return (
    <div className="solo-screen">
      <header className="solo-bar">
        <a className="solo-back" href={pageHref('/')}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M19 12H5M11 6l-6 6 6 6" />
          </svg>
          회의 목록
        </a>
        <div className="tools">
          <ThemeButton ctx={ctx} />
          <Btn onClick={() => go(`/replay/${meeting.id}`)}>회의 다시 보기</Btn>
        </div>
      </header>

      <main className="report">
        <header className="report-head">
          <p className="eyebrow">{closed ? '결과 보고서' : '회의 정리 중'}</p>
          <h1>{meeting.topic}</h1>
          <p>{meeting.date}{GAP}{meeting.people.join(', ')}</p>
          <p className="report-stats num">{stats.join(GAP + GAP)}</p>
        </header>

        {error && <div className="err" role="alert">{error} {overLimit ? <Btn onClick={() => setTranscriptOnly(true)}>AI 요약 없이 원문 보관</Btn> : <Btn onClick={() => setAttempt(n => n + 1)}>다시 정리</Btn>}</div>}

        <section>
          <h2>요약</h2>
          <p className="report-summary">{summary || meeting.summary || localSummary}</p>
        </section>

        {meeting.log.length > 0 && (
          <section>
            <h2>AI가 짚은 일</h2>
            <ul className="report-list">
              {meeting.log.map((l, i) => (
                <li key={i}>
                  <p>“{l.text}”</p>
                  <span>
                    <Pill t={OUTCOME_TONE[l.outcome] ?? 'info'} dot>{l.outcome}</Pill>
                    {meeting.agendas[l.agenda]?.title}{GAP}{KIND_LABEL[l.kind]}
                    {l.reason && `${GAP}${l.reason}`}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section>
          <h2>안건</h2>
          <ol className="report-agendas">
            {meeting.agendas.map((a, i) => (
              <li key={i}>
                <p>
                  {a.title} <em className="num">{a.subs.filter((s) => s.done).length}/{a.subs.length}</em>
                </p>
                <span>
                  {a.subs.map((s, j) => (
                    <i key={j} data-done={s.done}>{s.text}</i>
                  ))}
                </span>
              </li>
            ))}
          </ol>
        </section>

        <section>
          <div className="report-h">
            <h2>할 일{GAP}스토리 {stories.length}개{GAP}태스크 {tasks.length}개</h2>
            <div className="tools">
              {canPushToJira && tasks.length > 0 && !pushed && <Btn v="primary" icon="upload" disabled={pushing} onClick={pushToJira}>{pushing ? 'Jira에 등록하는 중' : 'Jira에 등록'}</Btn>}
              {pushed && jiraSite.site && (
                <a className="btn-link" href={`${jiraSite.site}/jira/software/projects/${jiraSite.project}/timeline`} target="_blank" rel="noreferrer">Jira 타임라인 열기</a>
              )}
              {(!closed || (isLivePM && !meeting.jiraRegistrationAvailable)) && tasks.length > 0 && !pushed && <Btn icon="upload" onClick={exportCsv}>Jira 파일 내보내기</Btn>}
            </div>
          </div>
          {closed && isLivePM && !meeting.jiraRegistrationAvailable && tasks.length > 0 && <p>이전 버전에서 저장한 회의입니다. Jira에서 기존 업무를 확인한 뒤 필요한 할 일을 파일로 가져올 수 있습니다.</p>}
          {jiraError && <p role="alert">{jiraError}</p>}
          {receipt?.status === 'sending' && <p role="status">Jira 등록 결과를 기다리고 있습니다.</p>}
          {receipt?.status === 'check_jira' && <p role="status">일부 업무가 등록됐을 수 있습니다. <a href={`${jiraSite.site}/jira/software/projects/${jiraSite.project}`} target="_blank" rel="noreferrer">Jira에서 확인</a></p>}
          {pushed && (
            <p className="bl-done" role="status">
              Jira에 등록했습니다{GAP}스토리 {pushed.stories?.length ?? 0}개{GAP}태스크 {pushed.tasks.length}개
            </p>
          )}
          {tasks.length === 0 ? (
            <p className="hint">정한 할 일이 없습니다.</p>
          ) : (
            <div className="backlog">
              {(meeting.epicName || pushed?.epics[0]) && (
                <div className="bl-epic">
                  <i className="bl-icon epic" aria-hidden="true" />
                  <span className="bl-title">{meeting.epicName ?? pushed?.epics[0]?.name}</span>
                  {pushed?.epics[0] && <a className="bl-key" href={pushed.epics[0].url} target="_blank" rel="noreferrer">{pushed.epics[0].key}</a>}
                </div>
              )}
              {stories.map((story) => {
                const own = tasks.map((t, i) => [t, i] as const).filter(([t]) => storyOf(t) === story)
                const pushedStory = pushed?.stories?.find((s) => s.title === story)
                const due = own.map(([t]) => t.due).filter(Boolean).sort().at(-1)
                return (
                  <div className="bl-story" key={story}>
                    <div className="bl-row bl-story-row">
                      <i className="bl-icon story" aria-hidden="true" />
                      <span className="bl-title">{story}</span>
                      <span className="bl-meta num">태스크 {own.length}{due ? `${GAP}~${due}` : ''}</span>
                      {pushedStory ? <a className="bl-key" href={pushedStory.url} target="_blank" rel="noreferrer">{pushedStory.key}</a> : <span className="bl-key idle">등록 전</span>}
                    </div>
                    {own.map(([t, i]) => {
                      const registered = pushed?.tasks[i]
                      const done = registered?.title === t.title ? registered : undefined
                      return (
                        <div className="bl-row bl-task" key={i}>
                          <i className="bl-icon task" aria-hidden="true" />
                          <span className={`bl-role ${(t.role ?? '').toLowerCase()}`}>{t.role || '할 일'}</span>
                          <span className="bl-title">
                            {t.title}
                            {t.evidence && <small>근거 발언 · “{t.evidence}”</small>}
                            {stepsLine(t) && <small>{stepsLine(t)}</small>}
                          </span>
                          <span className="bl-owner">
                            {t.owner ? <><i className="bl-avatar" aria-hidden="true">{t.owner.slice(0, 1)}</i>{t.owner}</> : <span className="idle">담당자 지정</span>}
                          </span>
                          <span className="bl-due num">{t.due || '기한 없음'}</span>
                          {done ? <a className="bl-key" href={done.url} target="_blank" rel="noreferrer">{done.key}</a> : <span className="bl-key idle">등록 전</span>}
                        </div>
                      )
                    })}
                  </div>
                )
              })}
            </div>
          )}
        </section>
        {!closed && (
          <div className="report-end">
            <p>{isLivePM && tasks.length ? '회의를 종료한 뒤 결과 보고서에서 할 일을 Jira에 등록할 수 있습니다.' : '끝내면 결정과 사유가 장부에 남고, 다음 회의에서 다시 볼 수 있습니다.'}</p>
            <div className="tools">
              <Btn onClick={() => go(`/live/${meeting.id}`)}>회의로 돌아가기</Btn>
              <Btn v="primary" disabled={closing || (ctx.mode === 'live' && !exportId)} onClick={finish}>{closing ? '저장 중' : '회의 종료'}</Btn>
            </div>
          </div>
        )}
      </main>
    </div>
  )
}

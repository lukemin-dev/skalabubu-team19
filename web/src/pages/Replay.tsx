import { useRef } from 'react'
import { go, ThemeButton, type Ctx } from '../App'
import { type Meeting } from '../data'
import { Btn, GAP, Pill } from '../ui'
import Wave, { SILENT, type Voice } from '../Wave'

// 회의 다시 보기: 결과 보고서에서 여는 02 화면(파동 + 대화방). 읽기만 하고, 마이크 · 입력은 없다.

export default function Replay({ ctx, meeting }: { ctx: Ctx; meeting: Meeting }) {
  const voice = useRef<Voice>(SILENT) // 소리가 없으니 파동은 잔잔하게 머문다
  const chat = meeting.chat ?? []
  return (
    <div className="live" data-replay>
      <Wave voice={voice} light={!ctx.dark} />

      <header className="live-top">
        <div className="live-title">
          <Btn v="ghost" icon="chevronLeft" aria-label="결과 보고서로" onClick={() => go(`/done/${meeting.id}`)} />
          <span>{ctx.project.name}</span>
        </div>
        <Pill>다시 보기{GAP}{meeting.date}</Pill>
        <div className="tools">
          <ThemeButton ctx={ctx} />
        </div>
      </header>

      <div className="live-body">
        <section className="live-info" aria-label="회의 정보">
          <div className="live-name">
            <h1>{meeting.topic}</h1>
            <span>{meeting.people.join(', ')}</span>
          </div>
          <div className="agendas" aria-label="안건">
            {meeting.agendas.map((a, i) => (
              <span key={i}>
                {i + 1}. {a.title} <em className="num">{a.subs.filter((s) => s.done).length}/{a.subs.length}</em>
              </span>
            ))}
          </div>
        </section>

        <section className="chat" aria-label="회의 대화">
          {chat.length === 0 && <p className="hint">이 회의에는 남은 대화가 없습니다.</p>}
          {chat.map((m) => (
            <div key={m.id} className="msg" data-ai={m.ai}>
              <span>
                {m.at && <b className="num">{m.at}</b>}
                {m.speaker}
                {m.outcome && ` → ${m.outcome}`}
              </span>
              <p>{m.text}</p>
            </div>
          ))}
        </section>
      </div>
      <div className="live-foot" />
    </div>
  )
}

import { useEffect, useRef, useState } from 'react'
import { go, ThemeButton, type Ctx } from '../App'
import { ACTION_LABEL, askTeammate, call, checkLoop, demoJudge, endsAtIso, KIND_LABEL, liveBudgetHeaders, liveJudge, SCRIPTS, startRound, TRIAL, type Action, type Card, type ChatMsg, type Meeting } from '../data'
import { Btn, Field, GAP, Pill, Seg, type Tone } from '../ui'
import { TurnAudio, canCaptureMeetingAudio, microphoneWav, narrationOffset, speakerNumber, type Profiles } from '../speakerTurns'
import captureUrl from '../speakerCapture.js?url&no-inline'
import Wave, { readVoice, SILENT, type Voice } from '../Wave'

const KIND_TONE: Record<Card['kind'], Tone> = { conflict: 'bad', clarify: 'warn', off_topic: 'warn', extra: 'info', loop: 'warn' }

// 회의가 시작된 뒤 지난 시간 mm:ss
function Clock() {
  const [t, setT] = useState(0)
  useEffect(() => {
    const start = Date.now()
    const id = setInterval(() => setT(Math.floor((Date.now() - start) / 1000)), 1000)
    return () => clearInterval(id)
  }, [])
  return <span className="num">{String(Math.floor(t / 60)).padStart(2, '0')}:{String(t % 60).padStart(2, '0')}</span>
}

export default function MeetingLive({ ctx, meeting, profilesForMeeting }: { ctx: Ctx; meeting: Meeting; profilesForMeeting: () => Profiles }) {
  const demo = ctx.mode === 'demo'
  // Jira 회의인데 회차가 안 열렸으면(앞 회의를 종료하지 않음) 발언이 엉뚱한 회차에 쌓이므로 진행을 막는다
  const noRound = !demo && !!meeting.jiraKey && meeting.round === undefined
  const NO_ROUND = '앞 회의를 아직 종료하지 않아 이 회의를 열지 못했습니다. 진행 중인 회의의 결과 보고서에서 회의 종료를 누른 뒤 다시 들어와 주세요.'
  const [active, setActive] = useState(0)
  // 대화는 회의 기록에도 남겨 둔다. 결과 보고서의 '회의 다시 보기'가 이걸 그린다.
  const [chat, setChat] = useState<ChatMsg[]>(meeting.chat ?? [])
  useEffect(() => {
    if (chat !== meeting.chat) ctx.update(meeting.id, (m) => ({ ...m, chat }))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [chat])
  const [card, setCard] = useState<Card>()
  const [ai, setAi] = useState(false)
  const [quiet, setQuiet] = useState(TRIAL) // 체험 페이지에서는 소리를 꺼 두고 시작한다
  const [mic, setMic] = useState(false)
  const [typed, setTyped] = useState('')
  const [error, setError] = useState('')
  const [line, setLine] = useState(0)

  const voice = useRef<Voice>(SILENT)
  const talking = useRef(false) // 예시 발언이나 AI 목소리가 나오는 동안
  const aiRef = useRef(false)
  const narrationEnded = useRef(-Infinity)
  const mounted = useRef(true)
  const fresh = useRef(true) // 다음 글이 새 발언의 시작인지
  const typing = useRef('') // 지금 받아 적고 있는 사람 말의 id
  const bottom = useRef<HTMLDivElement>(null)
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: 'end' })
  }, [chat])
  const stopMic = useRef<() => void>(undefined)
  const [last, setLast] = useState<string>()
  // 마이크 없이 소리가 나는 동안(예시 발언, AI 목소리)은 말소리처럼 오르내리는 값을 만든다.
  useEffect(() => {
    mounted.current = true
    const id = setInterval(() => {
      const t = Date.now()
      if (talking.current) voice.current = { low: 0.45 + 0.35 * Math.sin(t / 310) * Math.sin(t / 130), high: 0.3 + 0.3 * Math.sin(t / 90) }
      else if (!stopMic.current) voice.current = SILENT
    }, 40)
    return () => {
      mounted.current = false
      clearInterval(id)
      stopMic.current?.()
      speechSynthesis.cancel()
    }
  }, [])

  // Jira에서 온 회의는 들어올 때 새 회차를 열고 그 회의의 안건을 보낸다. 판정과 회의 정리가 이 회차로 묶인다.
  const opening = useRef(false)
  useEffect(() => {
    if (demo || !meeting.jiraKey || meeting.round || opening.current) return
    opening.current = true
    startRound(ctx.project.meetings.find((m) => m.round)?.round ?? ctx.saved.meeting_number, meeting.agendas.map((a) => a.title), meeting.topic, meeting)
      .then((round) => ctx.update(meeting.id, (m) => ({ ...m, round })))
      .catch((e: Error) => setError(e.message))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [demo, meeting.id])

  // AI 팀원에게 묻기: 입력 칸의 말을 질문으로 보내고, 답과 다음 걸음을 대화에 올린다. 결정 확정은 진행자.
  async function ask() {
    const question = typed.trim()
    if (!question) return
    setTyped('')
    setChat((c) => [...c, { id: crypto.randomUUID(), ai: false, speaker: '나', text: question }])
    try {
      const r = await askTeammate(question, meeting.agendas.map((a) => a.title), chat.slice(-20).map((m) => m.text))
      setChat((c) => [...c, { id: crypto.randomUUID(), ai: true, speaker: 'AI 팀원', text: r.next ? `${r.reply} 다음: ${r.next}` : r.reply }])
    } catch (e) {
      setError((e as Error).message)
    }
  }

  // 받아 적은 글을 대화방에 올린다. 같은 발언이면 그 줄을 고치고, 새 발언이면 줄을 더한다.
  function show(speaker: string, text: string, final: boolean) {
    if (fresh.current) {
      const id = crypto.randomUUID()
      typing.current = id
      setChat((c) => [...c, { id, ai: false, speaker, text }])
    } else setChat((c) => c.map((m) => (m.id === typing.current ? { ...m, speaker, text } : m)))
    fresh.current = final
    return typing.current
  }

  const muted = useRef(quiet)
  const prepared = useRef<{ decision: string; revision: number; offset?: number; voice?: Blob }>(undefined)
  const playback = useRef<() => void>(undefined)
  useEffect(() => {
    muted.current = quiet
    if (quiet) playback.current?.()
    return () => playback.current?.()
  }, [quiet, meeting.id])

  useEffect(() => {
    const { decision, revision, policy } = ctx.saved
    if (demo || quiet || policy?.mode !== 'auto_voice' || !decision || decision !== ctx.project.decision) return
    const controller = new AbortController()
    const entry: { decision: string; revision: number; offset?: number; voice?: Blob } = { decision, revision }
    prepared.current = entry
    fetch('/meeting/api/speak/decision', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision, revision }), signal: controller.signal })
      .then(async r => {
        if (!r.ok) return
        entry.voice = await r.blob()
        const decoder = new OfflineAudioContext(1, 1, 24000)
        const sound = await decoder.decodeAudioData(await entry.voice.arrayBuffer())
        const offsets = Array.from({ length: sound.numberOfChannels }, (_, n) => narrationOffset(sound.getChannelData(n), sound.sampleRate))
        entry.offset = Math.min(...offsets)
      })
      .catch(() => { /* A confirmed proposal can still fetch its own narration. */ })
    return () => { controller.abort(); prepared.current = undefined }
  }, [ctx.saved, ctx.project.decision, demo, meeting.id, quiet])

  async function speak(c: Card, automatic = false, deadline?: number) {
    if (muted.current || (automatic && !demo && !c.autoVoice)) return
    playback.current?.()
    const controller = new AbortController()
    let sound: HTMLAudioElement | undefined
    let url: string | undefined
    const finish = () => {
      if (controller.signal.aborted) return
      controller.abort()
      sound?.pause()
      if (url) URL.revokeObjectURL(url)
      speechSynthesis.cancel()
      playback.current = undefined
      if (aiRef.current) narrationEnded.current = performance.now()
      talking.current = aiRef.current = false
      setAi(false)
    }
    playback.current = finish
    const speaking = () => { talking.current = aiRef.current = true; setAi(true) }
    if (!demo) {
      try {
        const ready = prepared.current
        let blob = automatic && c.kind === 'conflict' && ready?.decision === c.prior && ready?.revision === c.voiceRevision ? ready?.voice : undefined
        if (!blob) {
          // Leave a short window for the browser voice if the server narration is late.
          const cutoff = deadline === undefined ? undefined : deadline - 150
          if (cutoff !== undefined && performance.now() >= cutoff) throw Error()
          const signal = cutoff === undefined ? controller.signal : AbortSignal.any([
            controller.signal, AbortSignal.timeout(Math.max(0, Math.floor(cutoff - performance.now()))),
          ])
          const r = await fetch('/meeting/api/speak', { method: 'POST', signal,
            headers: { 'Content-Type': 'application/json', ...liveBudgetHeaders(cutoff) }, body: JSON.stringify({ id: c.id }) })
          if (!r.ok) throw Error()
          blob = await r.blob()
        }
        if (controller.signal.aborted) return
        url = URL.createObjectURL(blob)
        sound = new Audio(ready?.voice === blob && ready.offset ? url + `#t=${ready.offset.toFixed(3)}` : url)
        sound.onended = sound.onerror = finish
        speaking()
        await sound.play()
        return
      } catch { if (controller.signal.aborted) return }
    }
    const u = new SpeechSynthesisUtterance(c.say)
    u.lang = 'ko-KR'
    u.onend = u.onerror = finish
    speaking()
    speechSynthesis.speak(u)
  }

  // AI 리더: 발언이 4개 쌓이면, 다른 카드가 없는 발언마다 최근 발언이 결론 없이 빙빙 도는지 본다.
  const heard = useRef<string[]>([])
  const calm = useRef(0) // 지난 반복 카드 뒤 쌓인 발언 수. 다른 카드가 떠도 센다
  async function loopCheck(turnNumber: number, deadline?: number) {
    if (demo || calm.current < 4 || turnNumber !== heard.current.length) return
    try {
      const r = await checkLoop(meeting.agendas.map((a) => a.title), heard.current.slice(-8), deadline)
      if (!mounted.current || !r.looping || turnNumber !== heard.current.length) return
      calm.current = 0 // 짚은 뒤에는 다시 4개가 쌓일 때까지 조용히
      const c: Card = { id: crypto.randomUUID(), kind: 'loop', autoVoice: ctx.saved.policy?.mode === 'auto_voice', text: heard.current.at(-1) ?? '', say: r.say, choices: r.options }
      setCard(c)
      setChat((m) => [...m, { id: c.id, ai: true, speaker: `AI${GAP}${KIND_LABEL.loop}`, text: c.say }])
      speak(c, true, deadline)
    } catch {
      /* 리더 확인은 덤이다. 실패해도 회의는 그대로 */
    }
  }

  // 끝난 발언 하나를 판정하고, 걸리면 근거 카드를 띄운다.
  async function judge(text: string, speaker = '직접 입력', deadline?: number) {
    if (noRound) return setError(NO_ROUND)
    const turnNumber = heard.current.push(text)
    calm.current += 1
    setError('')
    try {
      const found = demo ? demoJudge(text, ctx.project.decision, SCRIPTS[ctx.company]) : await liveJudge(text, meeting.round, typing.current, speaker, deadline)
      if (!mounted.current) return
      if (!found) return loopCheck(turnNumber, deadline)
      const c: Card = { id: crypto.randomUUID(), text, ...found }
      setCard(c)
      setChat((m) => [...m, { id: c.id, ai: true, speaker: `AI${GAP}${KIND_LABEL[c.kind]}`, text: c.say }])
      // 범위를 묻거나 추가 논의를 적을 때는 말로 끼어들지 않는다.
      if (c.kind === 'conflict' || c.kind === 'off_topic' || c.kind === 'loop') speak(c, true, deadline)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  // 데모: 예시 발언이 글자 단위로 나오고, 다 나오면 판정한다.
  function playLine() {
    if (talking.current) return // 앞 발언이 아직 나오는 중
    const script = SCRIPTS[ctx.company]
    const s = script[line % script.length]
    setLine(line + 1)
    setCard(undefined)
    talking.current = true
    fresh.current = true
    let n = 0
    const id = setInterval(() => {
      n += 1
      show(s.speaker, s.text.slice(0, n), n === s.text.length)
      if (n < s.text.length) return
      clearInterval(id)
      talking.current = false
      if (s.done) check(s.done[0], s.done[1], true)
      judge(s.text, s.speaker)
    }, 55)
  }

  // 시연 녹화용 대본: 마이크로 받아 적듯 말한 사람 이름과 함께 한 글자씩 올리고, 다 나오면 판정한다.
  // 화면에 버튼은 없다. 녹화 도구가 window.__meetingSay(이름, 말)로 부른다. 서버에는 "이름: 말"로 보낸다.
  useEffect(() => {
    const w = window as unknown as { __meetingSay?: (speaker: string, text: string) => Promise<void> }
    w.__meetingSay = (speaker, text) =>
      new Promise((done) => {
        setCard(undefined)
        talking.current = true
        fresh.current = true
        let n = 0
        const id = setInterval(() => {
          n += 1
          show(speaker, text.slice(0, n), n === text.length)
          if (n < text.length) return
          clearInterval(id)
          talking.current = false
          judge(`${speaker}: ${text}`, speaker)
          done()
        }, 45)
      })
    return () => {
      delete w.__meetingSay
    }
  })

  async function toggleMic() {
    if (mic) {
      stopMic.current?.()
      stopMic.current = undefined
      return setMic(false)
    }
    if (stopMic.current) return
    let on = true
    let stream: MediaStream | undefined
    let audio: AudioContext | undefined
    let capture: AudioWorkletNode | undefined
    let meter: ReturnType<typeof setInterval> | undefined
    let rec: { stop: () => void } | undefined
    const abort = new AbortController()
    const stop = () => {
      on = false
      abort.abort()
      capture?.port.close()
      capture?.disconnect()
      clearInterval(meter)
      stream?.getTracks().forEach(t => t.stop())
      rec?.stop()
      if (audio && audio.state !== 'closed') void audio.close()
      voice.current = SILENT
    }
    stopMic.current = stop
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: demo ? true : {
        channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false,
      } })
      if (!on) {
        stream.getTracks().forEach(t => t.stop())
        return
      }
      audio = new AudioContext({ sampleRate: 16000 })
      // 마이크 → 분석기(AnalyserNode). 파동은 여기서 읽은 저음·고음 세기로 움직인다.
      const analyser = audio.createAnalyser()
      analyser.fftSize = 2048
      analyser.smoothingTimeConstant = 0.75
      const source = audio.createMediaStreamSource(stream)
      source.connect(analyser)
      const bins = new Uint8Array(analyser.frequencyBinCount)
      const profiles = profilesForMeeting()
      const turn = new TurnAudio(demo ? 12000 : 8320)
      const unknown = '화자 미확인'
      let pending = Promise.resolve()
      let segments: Promise<string>[] = []
      let transcribed = Promise.resolve()
      const finishSegment = () => {
        if (!turn.started) return
        const deadline = performance.now() + 4000 - turn.trailingQuietMs
        const pcm = turn.take(demo ? 12000 : 4000, !demo)
        if (!pcm) return
        const result = pending.then(async () => {
          if (!on || pcm.length < 12000) return unknown
          try {
            const response = await fetch('/meeting/api/speaker-embedding', {
              method: 'POST', body: pcm.buffer, headers: { 'Content-Type': 'application/octet-stream' },
              signal: AbortSignal.any([abort.signal, AbortSignal.timeout(8000)]),
            })
            if (!response.ok) return unknown
            const { embedding } = await response.json()
            return on ? speakerNumber(profiles, embedding) ?? unknown : unknown
          } catch { return unknown }
        })
        pending = result.then(name => {
          if (!on) return
          setLast(name)
          if (name !== unknown) ctx.update(meeting.id, m =>
            m.people.includes(name) ? m : { ...m, people: [...m.people, name] })
        })
        if (!demo) {
          const transcript = fetch('/meeting/api/transcribe?live=true', {
            method: 'POST', body: microphoneWav(pcm), headers: liveBudgetHeaders(deadline),
            signal: AbortSignal.any([abort.signal, AbortSignal.timeout(Math.max(0, Math.floor(deadline - performance.now())))]),
          }).then(async r => {
            const data = await r.json()
            if (!r.ok || !data.text) throw Error(data.detail || '전사에 실패했습니다.')
            return { text: data.text as string }
          }).catch((e: Error) => ({ error: e.name === 'TimeoutError' ? '음성 인식 시간이 지났습니다. 다시 말하거나 직접 입력해 주세요.' : e.message }))
          transcribed = transcribed.then(async () => {
            const data = await transcript
            if (!on) return
            if ('error' in data) { setError(data.error); return }
            const row = show(unknown, data.text, true)
            void result.then(name => {
              if (on && name !== unknown) setChat(rows => rows.map(m => m.id === row ? { ...m, speaker: name } : m))
            })
            await judge(data.text, unknown, deadline)
          })
          return
        }
        segments.push(result)
        if (segments.length > 32) segments = [Promise.resolve(unknown), ...segments.slice(-31)]
      }
      await audio.audioWorklet.addModule(captureUrl)
      if (!on) return
      capture = new AudioWorkletNode(audio, 'speaker-capture')
      capture.port.onmessage = ({ data }: MessageEvent<Float32Array>) => {
        if (!on || !canCaptureMeetingAudio(talking.current || aiRef.current, narrationEnded.current, performance.now())) {
          if (turn.started) turn.take()
          return
        }
        if (turn.append(data)) finishSegment()
      }
      source.connect(capture)
      capture.connect(audio.destination) // worklet outputs silence
      meter = setInterval(() => {
        if (!talking.current) voice.current = readVoice(analyser, bins)
      }, 40)

      // 연습 화면은 브라우저 인식, 실제 회의는 발화별 서버 전사를 쓴다.
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition
      if (demo && SR) {
        const r = new SR()
        const micTrack = stream.getAudioTracks()[0]
        r.lang = 'ko-KR'
        r.continuous = true
        r.interimResults = true
        let finalized = 0
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        r.onresult = (e: any) => {
          if (!on || aiRef.current) return // AI가 말하는 동안은 받아 적지 않는다
          for (let i = Math.max(e.resultIndex, finalized); i < e.results.length; i++) {
            const res = e.results[i]
            const text = res[0].transcript.trim()
            if (!res.isFinal) {
              if (text) show('듣는 중', text, false)
              break
            }
            finalized = i + 1
            finishSegment()
            // 여러 문장의 확정 결과가 한꺼번에 오면 음성과 문장을 개별 대응시킬 수 없다.
            const utteranceSegments = segments
            segments = []
            if (text) {
              const row = show(unknown, text, true)
              if (!e.results[i + 1]?.isFinal) {
                void Promise.all(utteranceSegments).then(names => {
                  if (!on || !names.length || !names.every(n => n === names[0])) return
                  setChat(rows => rows.map(m => m.id === row ? { ...m, speaker: names[0] } : m))
                })
              }
              judge(text, unknown)
            }
          }
        }
        r.onend = () => {
          segments = []
          finalized = 0
          if (on) r.start(micTrack)
        }
        r.start(micTrack)
        rec = r
      } else if (demo) setError('이 브라우저는 음성 받아 적기를 지원하지 않습니다. 아래 칸에 직접 입력해 주세요.')

      setMic(true)
    } catch {
      if (!on) return
      stop()
      stopMic.current = undefined
      setError('마이크를 쓸 수 없습니다. 아래 칸에 직접 입력해 주세요.')
    }
  }

  function check(a: number, s: number, done: boolean) {
    ctx.update(meeting.id, (m) => ({
      ...m,
      agendas: m.agendas.map((ag, i) => (i !== a ? ag : { ...ag, subs: ag.subs.map((x, j) => (j === s ? { ...x, done } : x)) })),
    }))
  }

  // 카드를 닫으면서 회의 기록에 남긴다.
  function resolve(outcome: string, reason = '') {
    if (!card) return
    ctx.update(meeting.id, (m) => ({
      ...m,
      log: [...m.log, { kind: card.kind, text: card.text, outcome, reason, agenda: active }],
      agendas: outcome !== '안건에 추가' ? m.agendas : m.agendas.map((a, i) => (i === active ? { ...a, subs: [...a.subs, { text: card.text, done: false }] } : a)),
    }))
    setChat((c) => c.map((m) => (m.id === card.id ? { ...m, outcome } : m)))
    playback.current?.()
    setCard(undefined)
  }

  const agenda = meeting.agendas[active]
  return (
    <div className="live">
      {/* 파동은 화면 전체의 배경이다. 나머지는 그 위에 올라간다. */}
      <Wave voice={voice} light={!ctx.dark} />

      <header className="live-top">
        <div className="live-title">
          <Btn v="ghost" icon="chevronLeft" aria-label="회의 목록으로" onClick={() => go('/')} />
          <span>{ctx.project.name}</span>
        </div>
        <Pill t={ai ? 'warn' : mic ? 'live' : undefined} dot>
          {ai ? 'AI가 말하는 중' : mic ? '듣는 중' : TRIAL ? '체험 중' : '마이크 꺼짐'}{GAP}<Clock />
        </Pill>
        <div className="tools">
          <ThemeButton ctx={ctx} />
          <Btn v="primary" disabled={noRound} onClick={() => go(`/done/${meeting.id}`)}>회의 끝</Btn>
        </div>
      </header>

      <div className="live-body">
        {/* 위: 회의명, 안건, 지금 안건의 세부 안건 */}
        <section className="live-info" aria-label="회의 정보">
          <div className="live-name">
            <h1>{meeting.topic}</h1>
            <div className="who" role="group" aria-label="말하는 사람">
              {last && <span className="who-chip" data-on="true" role="status">{last}</span>}
              {mic && !last && <small>말하면 참석자 번호가 자동으로 표시됩니다.</small>}
            </div>
          </div>
          <div className="agendas" role="group" aria-label="안건">
            {meeting.agendas.map((a, i) => (
              <button key={i} type="button" aria-pressed={i === active} onClick={() => setActive(i)}>
                <span>{i + 1}. {a.title}</span>
                <em className="num">{a.subs.filter((s) => s.done).length}/{a.subs.length}</em>
              </button>
            ))}
          </div>
          {agenda && agenda.subs.length > 0 && (
            <div className="subs" aria-label="세부 안건">
              {agenda.subs.map((s, j) => (
                <button key={s.text} type="button" className="sub" aria-pressed={s.done} onClick={() => check(active, j, !s.done)}>
                  {s.text}
                </button>
              ))}
            </div>
          )}
        </section>

        {/* 가운데: 대화방. 상자 없이 파동 위에 글자만. 사람 말은 왼쪽에 흐리게, AI 말은 오른쪽에 또렷하게. */}
        <section className="chat" aria-label="회의 대화" aria-live="polite">
          {chat.length === 0 && <p className="hint">{TRIAL ? '예시 발언을 누를 때마다 회의가 한 마디씩 이어집니다.' : '예시 발언을 누르거나, 마이크를 켜거나, 발언을 직접 입력해 보세요.'}</p>}
          {chat.map((m) => (
            <div key={m.id} className="msg" data-ai={m.ai}>
              <span>
                {m.speaker}
                {m.outcome && ` → ${m.outcome}`}
              </span>
              <p>{m.text}</p>
            </div>
          ))}
          <div ref={bottom} />
        </section>
      </div>

      {/* 아래: 입력. AI가 끼어들면 이 위로 카드가 올라온다. */}
      <div className="live-foot">
        {card && <Decide key={card.id} card={card} ctx={ctx} onResolve={resolve} onReplay={() => speak(card)} onError={setError} />}
        {error && (
          <div className="err" role="alert">
            {error}
          </div>
        )}
        <footer className="live-bar">
          {!TRIAL && <Btn className="btn mic" data-on={mic} icon="microphone" onClick={toggleMic}>{mic ? '마이크 끄기' : '마이크 켜기'}</Btn>}
          <Field
            label="발언 직접 입력"
            hideLabel
            placeholder="발언을 직접 입력하고 Enter"
            value={typed}
            onValue={setTyped}
            onKeyDown={(e) => {
              const text = typed.trim()
              if (e.key !== 'Enter' || e.nativeEvent.isComposing || !text) return
              setCard(undefined)
              fresh.current = true
              // "이름: 말"로 적으면 그 이름을 말한 사람으로 보인다. 서버에는 이름까지 그대로 보내 정리 때 누가 한 말인지 남긴다.
              const named = text.match(/^([^:：]{1,12})[:：]\s*(\S[\s\S]*)$/)
              show(named ? named[1].trim() : '직접 입력', named ? named[2] : text, true)
              judge(text, named ? named[1].trim() : '직접 입력')
              setTyped('')
            }}
          />
          {!demo && <Btn onClick={ask} disabled={!typed.trim()}>AI에게 묻기</Btn>}
          {/* 실제 연결에서도 예시 발언을 낼 수 있다. 그때는 준비된 카드가 아니라 서버의 AI가 판정한다. */}
          <Btn onClick={playLine}>예시 발언</Btn>
          <Seg label="AI 목소리" value={quiet ? 'off' : 'on'} onChange={(v) => setQuiet(v === 'off')} options={[['on', 'AI 목소리'], ['off', '끔']]} />
        </footer>
      </div>
    </div>
  )
}

// 근거 카드: AI는 근거를 보여 주고 묻기만 한다. 고르는 것은 진행자다.
function Decide({ card, ctx, onResolve, onReplay, onError }: { card: Card; ctx: Ctx; onResolve: (outcome: string, reason?: string) => void; onReplay: () => void; onError: (m: string) => void }) {
  const [action, setAction] = useState<Action>()
  const [reason, setReason] = useState('')
  const [agreed, setAgreed] = useState('')
  const [event, setEvent] = useState('12/2 고객 데모')
  const [endsAt, setEndsAt] = useState('12/02 18:00')
  const [busy, setBusy] = useState(false)

  async function confirm() {
    if (!action) return
    setBusy(true)
    try {
      if (ctx.mode === 'live')
        await call('/approve', {
          id: card.id,
          action,
          reason,
          ...(action === 'change' && { agreed_text: agreed }),
          ...(action === 'exception' && { event, ends_at: endsAtIso(endsAt) }),
        })
      if (action === 'change') ctx.setProject((p) => ({ ...p, decision: agreed, decidedAt: `오늘 회의, ${reason}` }))
      if (action === 'exception') ctx.setProject((p) => ({ ...p, exceptions: [...p.exceptions, { text: card.text, event, endsAt }] }))
      onResolve(ACTION_LABEL[action], reason)
    } catch (e) {
      onError((e as Error).message)
    }
    setBusy(false)
  }

  async function wrong() {
    if (ctx.mode === 'live') await call('/wrong', { id: card.id }).catch((e: Error) => onError(e.message))
    onResolve('틀렸어요 신고')
  }

  const ready = reason.trim() && (action !== 'change' || agreed.trim()) && (action !== 'exception' || (event.trim() && endsAt.trim()))
  return (
    <section className="ask" aria-live="polite">
      <div className="acts">
        <Pill t={KIND_TONE[card.kind]} dot>{KIND_LABEL[card.kind]}</Pill>
        <span className="spacer" />
        {card.kind === 'conflict' && <Btn v="ghost" icon="microphone" onClick={onReplay}>다시 듣기</Btn>}
      </div>
      <p className="ask-say">{card.say}</p>
      <div className="quotes">
        {card.prior && (
          <div className="quote">
            <small>지난 합의</small>
            {card.prior}
          </div>
        )}
        <div className="quote">
          <small>방금 발언</small>
          {card.text}
        </div>
      </div>

      {card.kind === 'conflict' && !action && (
        <div className="acts">
          {(Object.keys(ACTION_LABEL) as Action[]).map((a) => (
            <Btn key={a} v={a === 'keep' ? 'primary' : undefined} onClick={() => setAction(a)}>{ACTION_LABEL[a]}</Btn>
          ))}
          <span className="spacer" />
          <Btn v="ghost" onClick={wrong}>틀렸어요</Btn>
        </div>
      )}
      {(card.kind === 'conflict' || card.kind === 'clarify') && action && (
        <>
          {action === 'change' && <Field label="새 합의 문구" value={agreed} onValue={setAgreed} placeholder="예: 정식판은 카카오 로그인만 지원한다" />}
          {action === 'exception' && (
            <div className="two">
              <Field label="어느 행사" value={event} onValue={setEvent} />
              <Field label="언제까지" value={endsAt} onValue={setEndsAt} />
            </div>
          )}
          <Field label={`${ACTION_LABEL[action]} 사유`} value={reason} onValue={setReason} autoFocus placeholder="다음 회의에서 다시 볼 이유" onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && ready && confirm()} />
          <div className="end">
            <Btn v="ghost" onClick={() => setAction(undefined)}>뒤로</Btn>
            <Btn v="primary" disabled={!ready || busy} onClick={confirm}>{action === 'change' ? '변경으로' : `${ACTION_LABEL[action]}로`} 확정</Btn>
          </div>
        </>
      )}
      {card.kind === 'clarify' && !action && (
        <div className="acts">
          {/* 범위 선택지 세 개는 승인의 세 갈래(정식 적용 = 변경, 이번만 = 예외, 나중에 정함 = 보류)와 하나씩 맞는다 */}
          {card.choices?.map((c, i) => <Btn key={c} v={i === 0 ? 'primary' : undefined} onClick={() => setAction((['change', 'exception', 'defer'] as const).at(i) ?? 'defer')}>{c}</Btn>)}
          <span className="spacer" />
          <Btn v="ghost" onClick={wrong}>틀렸어요</Btn>
        </div>
      )}
      {card.kind === 'loop' && (
        <div className="acts">
          {card.choices?.map((c, i) => <Btn key={c} v={i === 0 ? 'primary' : undefined} onClick={() => onResolve(`결정: ${c}`)}>{c}</Btn>)}
          <span className="spacer" />
          <Btn v="ghost" onClick={() => onResolve('조금 더 이야기함')}>조금 더 이야기</Btn>
        </div>
      )}
      {card.kind === 'off_topic' && (
        <div className="acts">
          <Btn v="primary" onClick={() => onResolve('안건으로 돌아감')}>안건으로 돌아가기</Btn>
          <Btn onClick={() => onResolve('계속 이야기함')}>계속 이야기</Btn>
        </div>
      )}
      {card.kind === 'extra' && (
        <div className="acts">
          <Btn v="primary" onClick={() => onResolve('안건에 추가')}>안건에 추가</Btn>
          <Btn onClick={() => onResolve('다음 회의로 넘김')}>다음 회의로</Btn>
          <Btn v="ghost" onClick={() => onResolve('넘어감')}>넘어가기</Btn>
        </div>
      )}
    </section>
  )
}

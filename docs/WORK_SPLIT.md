# 화면, 서버, 판정 모듈이 주고받는 것

해커톤 때 정한 작업 분배 문서에서 4장과 5장만 옮겼습니다. ①은 화면, ②는 서버, ③은 판정 모듈입니다. 코드 주석에 나오는 장 번호는 이 문서의 번호입니다.

## 4. 프론트 ↔ 백: 주소 약속

공통 규칙
- 주소 앞머리는 지금 코드대로 `/meeting/api`다. 요청과 응답은 JSON이다.
- 누구의 어느 회사 프로젝트인지는 `session`이 심는 쿠키로 서버가 안다. 프론트는 회사 번호를 따로 보내지 않는다.
- 실패하면 `{"detail": "사람이 읽는 한국어 문구"}`가 온다. 프론트는 `detail`을 그대로 보여 준다.
- 요청에 약속에 없는 칸을 넣으면 서버가 거절한다(지금 코드가 그렇게 돼 있다).

### 4-1. 이미 있는 주소

| 주소 | 보내는 것 | 받는 것 |
|---|---|---|
| `POST /session` | `{"company": "A"}` 또는 `"B"` | 상태(아래) |
| `GET /state` | — | 상태 |
| `POST /utterances` | `{"text": "출시 때 카카오만 열죠"}` | 상태 + `"analysis": "clear" / "conflict" / "clarify"` |
| `POST /approve` | `{"id": "<제안 번호>", "action": "keep" / "change" / "defer", "reason": "…", "agreed_text": "변경일 때만"}` | 상태 |
| `POST /next` | — | 상태(다음 회의로 넘어감) |
| `POST /rehearsal` | — | 상태(예시 제안 하나를 넣음) |
| `POST /transcribe` | 녹음 파일(WAV) | `{"text": "…", "model": "…"}` |

상태의 모양(지금 코드 기준)

```json
{
  "company": "A",
  "decision": "정식판은 카카오와 구글 로그인을 모두 지원한다",
  "meeting_number": 1,
  "proposals": [{"id": "…", "text": "새 발언", "prior": "기존 결정", "old_quote": "…", "new_quote": "…", "status": "open", "source": "live", "reason": null}],
  "history": [{"id": "…", "action": "keep", "reason": "…", "text": "…", "prior": "…", "agreed_text": null, "meeting_number": 1, "created_at": "…"}]
}
```

### 4-2. 바꾸는 것(제안)

| 주소 | 바뀌는 점 |
|---|---|
| `POST /approve` | `action`에 `"exception"` 추가. 이때 `"event": "12/2 고객 데모"`, `"ends_at": "2026-12-02T18:00:00+09:00"`가 필수다 |
| `POST /utterances` | `analysis` 값이 두 개 는다: `"new_decision"`(장부에 없는 새 합의 후보), `"off_topic"`(안건에서 벗어남, 순위 2). 프론트는 모르는 값이 오면 아무것도 띄우지 않는다 |
| 상태의 `proposals` 항목 | `"say": "AI가 읽을 한 문장"`, `"choices": ["정식판", "고객 데모", "나중에"]`(범위를 물을 때만, 아니면 빈 목록)를 더한다 |
| 상태 | 아래 세 칸을 더한다 |

```json
{
  "exceptions": [{"id": "…", "text": "고객 데모에서는 카카오만", "event": "12/2 고객 데모", "ends_at": "2026-12-02T18:00:00+09:00", "reason": "…", "active": true}],
  "policy": {"mode": "card_first", "version": 2},
  "usage": {"seconds_used": 43200, "seconds_limit": 108000, "plan": "team"}
}
```

### 4-3. 새 주소(제안)

| 주소 | 보내는 것 | 받는 것 |
|---|---|---|
| `POST /wrong` | `{"id": "<제안 번호>", "note": "선택"}` | `{"report_id": "…"}` + 상태 |
| `POST /speak` | `{"id": "<제안 번호>"}` | 소리 파일(`audio/mpeg`). 알림 방식이 `card_first`여도 눌러서 부르면 준다 |
| `POST /agenda` | `{"topic": "로그인 방식 확정"}` | `{"items": ["…", "…"]}` |
| `POST /end` | — | `{"summary": "…", "decisions": […], "tasks": [{"title", "owner", "due", "evidence"}], "export_url": "…"}` |
| `GET /admin/reports` | — | `[{"report_id", "company", "text", "verdict", "policy_mode", "created_at"}]` |
| `PUT /admin/policy` | `{"company": "A", "mode": "auto_voice" / "card_first", "reason": "…", "expected_version": 2}` | `{"company", "mode", "version", "changed_at"}`. 버전이 다르면 409 |
| `GET /admin/policy-history` | — | `[{"company", "from", "to", "reason", "changed_at"}]` |
| `POST /pricing/simulate` | 아래 | 아래 |

요금 계산 — 보내는 것

```json
{"teams": 2, "price": 59000, "limit_hours": 30, "demand_hours": 30, "text_per_day": 0, "fx": 1400}
```

요금 계산 — 받는 것(위 입력이면 이 숫자가 나와야 한다)

```json
{"revenue": 118000, "cost": 70056, "margin": 47944, "shortfall_hours": 0, "recommended_plan": "team", "cost_per_minute": 19.5}
```

PM 화면 주소(`/admin/…`)는 예시 프로젝트 쿠키와 별개다. 시연용이라 로그인은 만들지 않는다([설계만]). 알림 방식은 회사(A · B) 단위로 둔다. 시연에서 “A사만 바뀐다”를 보여 주기 위해서다.

## 5. 백 ↔ 설계/판정: 함수 약속

`app/brain/`은 **계산과 판단만** 한다. DB를 읽거나 쓰지 않고, 주소를 만들지 않고, 쿠키를 모른다. 필요한 것은 전부 인자로 받고 결과는 딕셔너리로 돌려준다. 그래서 서버 없이도 혼자 시험할 수 있다.

- 서버가 `/app`에서 뜨므로 백은 `from brain.judge import judge`처럼 부른다.
- OpenAI 키는 백이 환경 변수에서 읽어 `api_key` 인자로 넘긴다. `brain/`은 환경 변수를 직접 읽지 않는다.
- OpenAI 응답을 못 믿을 때(응답 없음, 형식 틀림, 근거 인용이 원문에 없음) `brain.Unavailable`을 던진다. 백은 지금처럼 503 문구로 바꾼다(예외에 담긴 글은 원인 확인용이라 사용자에게 보여 주지 않는다).
- 새 패키지는 쓰지 않는다(표준 라이브러리만). `requirements.txt`를 건드릴 일이 없다.

### 5-1. 판정 — `brain/judge.py`

```python
judge(utterance, decisions, *, exceptions=(), agenda=(), now=None, api_key) -> dict
```

| 인자 | 내용 |
|---|---|
| `utterance` | 새 발언 한 덩어리(글) |
| `decisions` | 이 프로젝트의 현행 결정 문장 목록. 지금은 하나라 `[project["decision"]]` |
| `exceptions` | 상태의 `exceptions`와 같은 모양의 목록(`text`, `event`, `ends_at`). 끝난 예외를 걸러 내는 일은 `judge`가 `now`로 한다 |
| `agenda` | 확정한 안건 목록. 비어 있으면 주제 이탈은 보지 않는다 |
| `now` | 현재 시각(ISO 문자열). 비우면 서버 시각 |

돌려주는 것

```json
{
  "verdict": "clear | conflict | clarify | new_decision | off_topic",
  "old_quote": "어긋난 기준의 원문 구절(없으면 빈 글)",
  "new_quote": "이번 발언의 근거 구절",
  "against": "decision | exception | agenda | none",
  "say": "AI가 읽을 한 문장(conflict · off_topic일 때, 아니면 빈 글)",
  "choices": ["clarify일 때 물을 선택지, 아니면 빈 목록"],
  "calls_used": 1
}
```

- OpenAI 호출은 **한 발언에 최대 2번**(분류 1 + 걸렸을 때만 검증 1). 백의 호출 횟수 한도(`CALL_RESERVATION = 2`)와 맞춘 값이라, `calls_used`로 실제 쓴 횟수를 돌려준다.
- 어긋나지 않은 발언은 **안건을 넘겼거나 결정이 하나도 없을 때만** 한 번 더 물어 `off_topic` · `new_decision`을 본다. 안건을 넘기면 조용한 발언도 2회로 집계될 수 있다. 장부별 누적 횟수는 사용량 집계에 쓰고, 서비스 전체 예산은 `MEETING_GLOBAL_CALL_BUDGET`으로 관리한다.
- `off_topic`은 발언 하나만 보고 내는 판정이다. 카드는 연달아 두 번 나왔을 때 띄우기를 권한다(한 번의 곁말에 끼어들지 않게).
- `new_decision`이면 `new_quote`가 그 발언 전체다. 진행자가 ‘등록’을 눌러야 장부에 들어간다.
- `old_quote` · `new_quote`는 받은 원문 안에 실제로 있는 구절만 돌려준다. 백은 다시 검사하지 않고 제안 카드에 그대로 쓴다.
- **연결하는 법(백)**: `meeting.py`의 `analyze()`에서 `model_judgment(...)` 두 번과 `same_closed_choices(...)`를 부르는 부분을 `judge(...)` 한 번으로 바꾼다. `verdict == "conflict"`면 지금처럼 `add_proposal(...)`에 `old_quote` · `new_quote`를 넘기고, `say` · `choices`를 제안에 함께 저장한다. 그 전까지는 `meeting.py` 안의 지금 판정이 그대로 돈다. 바꾼 뒤 `meeting.py`에 남은 옛 판정 코드는 ②가 지운다.

### 5-2. 요금 계산 — `brain/pricing.py` (OpenAI 호출 없음)

```python
simulate(teams, price, limit_hours, demand_hours, text_per_day=0, fx=1400, judged_per_min=5) -> dict   # 4-3의 "받는 것" 모양 그대로
recommend(hours, ledgers, voice) -> "free" | "team" | "quote"
```

계산식은 PRD v0.13 5장이다. 1분 원가 = (전사 0.0045달러 + 판정 문장 수 × 0.00188달러) × 환율, 단독 텍스트 1건 3원, 한 달은 30일. 백의 `/pricing/simulate`는 받은 값을 `simulate()`에 넘기고 결과를 그대로 돌려준다.

`judged_per_min`(1분에 판정하는 문장 수)의 기본값은 5다. 실제 회의에서 잰 값이 아니라 가정이다. 판정 한 문장은 실측으로 약 0.0019달러(1,400원이면 약 2.6원)가 든다. 팀 2곳 · 30시간일 때 3 → 이익 66,894원, 5 → 47,944원, 12 → 음수. 요금 화면에 이 칸을 두면 “말이 많은 회의일수록 원가가 얼마나 느는지”를 보여 줄 수 있다(백의 요청 틀과 프론트 입력 칸에 한 줄씩 추가). **기본값이 바뀌어 예시 숫자도 바뀌었다(11/29 0시): 백의 `tests/test_meeting_admin.py`가 기대하는 29880 · 88120 · 8.3을 70056 · 47944 · 19.5로 고쳐야 한다.**

### 5-3. 안건 추천 · 회의 후 정리 (순위 2)

```python
brain.agenda.suggest(topic, decisions, *, api_key) -> list[str]                 # 안건 최대 6개, 호출 1번. 주제가 비면 []
brain.summary.summarize(utterances, approvals, *, api_key) -> dict              # 호출 1번. 발언이 없으면 0번
#   utterances: [{"text": "…", "at": "…"}]   approvals: 상태의 history 모양
#   → {"summary": "…", "decisions": [{"text", "action", "reason"}], "tasks": [{"title", "owner", "due", "evidence"}]}
```

`decisions`는 승인 기록에서 그대로 옮기고, `tasks`의 `evidence`에는 실제 발언 원문만 들어간다. 모델 이름은 `brain.MODEL` 한 곳에 있다. Jira에 넣을 파일을 만들어 `export_url`로 내주는 일은 백이 한다(`tasks`를 CSV로).

### 5-4. 모델 이름은 누가 쥐나

| 자리 | 모델(PRD v0.13) | 적는 곳 | 주인 |
|---|---|---|---|
| 받아 적기 | `gpt-transcribe` | `meeting_voice.py` | ② |
| 판정 · 안건 · 정리 | `gpt-4.1` (시험 문장 41개에서 통과. `gpt-6.1-terra`는 같은 시험에서 미달) | `brain/` | ③ |
| 말하기 | `gpt-4o-mini-tts`, 목소리 nova | `meeting_voice.py` | ② |

판정은 지금 코드 그대로 `gpt-4.1`이다. 받아 적기는 지금 `gpt-4o-transcribe`라 `gpt-transcribe`로 바꿔야 한다. 모델을 바꾸면 호출 인자가 달라질 수 있으니 각자 자기 시험으로 먼저 확인하고 올린다.

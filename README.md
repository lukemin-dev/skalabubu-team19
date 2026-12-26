# SKALabubu

회의에서 새로 나온 말이 지난번에 정한 내용과 어긋나면, 두 문장을 나란히 보여 주는 회의 도우미입니다. 2026년 11월 28~29일 Pre-SKALA 해커톤에서 19팀이 만들었습니다.

**[체험 페이지 열기](https://lukemin-dev.github.io/skalabubu-team19/)** · 로그인 없이 예시 회의를 따라가 볼 수 있습니다. 카드는 미리 적어 둔 예시이고, AI를 부르지는 않습니다.

![지난 합의와 방금 나온 발언을 나란히 보여 주는 카드](docs/img/card.jpg)

## 이렇게 씁니다

1. 회의에서 말하거나 글로 입력하면 발언이 차례로 쌓입니다.
2. 지난 합의를 뒤집는 말이 나오면 카드가 뜹니다. 바꿀지, 그대로 둘지, 이번만 예외로 할지는 진행자가 고릅니다. AI가 결정을 바꾸지는 않습니다.
3. 결정을 바꿀 때는 새 문구와 이유를 적습니다. 이 기록은 다음 회의에서도 볼 수 있습니다.
4. 회의를 끝내면 할 일을 담당자와 기한까지 정리해 Jira에 등록합니다.

<table>
<tr>
<td width="50%"><img src="docs/img/change.jpg" alt="새 합의 문구와 바꾸는 이유를 적는 화면"></td>
<td width="50%"><img src="docs/img/backlog.jpg" alt="회의에서 나온 할 일을 담당자와 기한별로 정리한 화면"></td>
</tr>
<tr>
<td>합의를 바꾸면서 이유를 적는 화면</td>
<td>회의가 끝난 뒤 정리된 할 일</td>
</tr>
</table>

화면에 나오는 회의 내용과 사람 이름은 예시입니다.

## 어떻게 만들었나

| 부분 | 쓴 것 | 코드 |
|---|---|---|
| 화면 | React, TypeScript, Vite | [`web/`](web) |
| 서버 | Python, FastAPI, PostgreSQL | [`app/`](app) |
| 발언 판정, 안건 추천, 회의 정리 | OpenAI API | [`app/brain/`](app/brain) |
| 음성 받아쓰기, 말한 사람 구분 | OpenAI API, sherpa-onnx | [`app/meeting_voice.py`](app/meeting_voice.py), [`app/speaker_embedding.py`](app/speaker_embedding.py) |
| Jira 등록 | Jira API | [`app/jira.py`](app/jira.py) |

판정은 두 번 합니다. 먼저 지난 합의와 어긋나는지 보고, 어긋난다고 나온 발언만 한 번 더 확인합니다. 화면과 서버, 판정 모듈이 주고받는 값은 [이 문서](docs/WORK_SPLIT.md)에 있습니다.

## 실행하기

Python 3.12와 PostgreSQL이 필요합니다. 말한 사람을 구분하는 모델은 파일이 커서 따로 받습니다.

```sh
pip install -r app/requirements.txt
curl -L -o app/models/eres2net/model.onnx \
  https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_eres2net_sv_en_voxceleb_16k.onnx

cd app
export DATABASE_URL=postgresql://postgres@localhost:5432/meeting
uvicorn main:app --port 8080
```

`http://localhost:8080/meeting/tour`를 열면 로그인하지 않고 예시를 볼 수 있습니다.

나머지 기능은 환경 변수를 넣어야 켜집니다.

| 기능 | 환경 변수 |
|---|---|
| 판정, 음성, 회의 정리 | `OPENAI_API_KEY` |
| Google, 네이버 로그인 | `MEETING_PUBLIC_ORIGIN`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET` |
| Jira | `JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, `JIRA_PROJECT_KEY` |

## 테스트

```sh
pip install -r requirements-dev.txt
python -m pytest
```

화면 테스트는 `web` 폴더에서 `npm ci && npm test`로 돌립니다. 코드를 올릴 때마다 GitHub Actions에서도 두 가지를 함께 돌립니다.

데이터베이스가 필요한 테스트는 `TEST_MEETING_DATABASE_URL`에 시험용 PostgreSQL 주소를 넣어야 돌아갑니다. 넣지 않으면 건너뜁니다.

AI 판정은 `python tools/eval_judge.py`로 따로 시험합니다. 예시 문장 41개를 실제 모델에 넣어 보기 때문에 `OPENAI_API_KEY`가 필요하고 비용이 듭니다.

## 아직 부족한 점

- 순서를 의논하는 말에도 카드가 뜰 때가 있습니다.
- 같은 이야기가 여러 번 오가도 알아채지 못할 때가 있습니다.
- 준비한 예시 문장 12개 가운데 11개를 예상대로 판정했습니다. 실제 회의에서 얼마나 맞는지는 재지 않았습니다. 자세한 내용은 [판정 기준과 시험 결과](docs/MEETING_EFFECTIVENESS.md)에 있습니다.

## 해커톤 뒤에 고친 점

- 로그인하지 않아도 예시 회의를 볼 수 있는 체험 페이지를 만들었습니다.
- 휴대폰에서 회의 화면이 옆으로 잘리지 않게 하고, 회의 목록을 달력보다 먼저 보여 줍니다.
- 코드를 올릴 때마다 테스트가 자동으로 돌아갑니다.

## 발표 자료

- [발표자료 (PowerPoint)](https://github.com/lukemin-dev/skalabubu-team19/releases/download/submission/SKALabubu-presentation.pptx)
- [사용자 매뉴얼 (PDF)](https://github.com/lukemin-dev/skalabubu-team19/releases/download/submission/SKALabubu-user-manual.pdf)

연습용 회의는 [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/)(CC BY 4.0)의 회의를 한국어로 옮기고 줄인 것입니다. 이름은 지어냈습니다.

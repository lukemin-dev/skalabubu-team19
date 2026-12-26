"""Public walkthrough. Only fixed fictional decisions and pure pricing calculations."""

from fastapi import APIRouter, Query
from fastapi.responses import HTMLResponse

from brain import pricing

router = APIRouter(prefix="/meeting/tour", include_in_schema=False)
TEAM_PRICE = 59_000
TEAM_HOURS = 30
FX = 1_400


def page(title, content):
    return HTMLResponse(f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · 회의 결정 장부</title><link rel="stylesheet" href="/meeting/static/tour.css"></head>
<body><header><nav aria-label="둘러보기"><a href="/meeting/tour"><strong>SKALabubu</strong></a>
<a href="/meeting/tour/pricing">요금 계산</a><a href="/meeting/">로그인</a></nav></header>
<main>{content}</main></body></html>""", headers={"Cache-Control": "no-store"})


@router.get("")
def tour():
    return page("심사위원 둘러보기", """
<h1>심사위원 둘러보기</h1>
<p>가상의 A사 회의를 따라가며, AI가 지난 결정과 다른 발언을 짚어 주는 과정을 확인해 보세요.</p>
<section><h2>금요일 출시를 수요일로 당길 수 있을까요?</h2>
<dl><dt>지난 회의에서 정한 일</dt><dd>검수를 마친 뒤 금요일에 출시한다.</dd>
<dt>이번 회의의 새 제안</dt><dd>고객 설명회에 맞춰 수요일에 제품을 공개하자.</dd>
<dt>AI가 짚은 점</dt><dd>기존 출시일과 이틀 차이가 있어요. 시연 날짜만 바꾸는 건가요?</dd></dl>
<details><summary>회의 대화 다시 보기</summary>
<ol><li><b>고객 담당자</b> “설명회가 수요일인데 그날 먼저 보여줄 수 있을까요?”</li>
<li><b>회의 AI</b> “지난번에 금요일 출시로 정했어요. 전체 출시와 설명회 시연 중 어느 일정이 바뀌나요?”</li>
<li><b>진행자</b> “일단 보류하고 담당자에게 확인할게요.”</li>
<li><b>다음 회의 · 진행자</b> “확인했습니다. 설명회에서만 수요일에 시연하고 정식 출시는 금요일로 유지합니다.”</li></ol>
</details></section>
<section><h2>결정 장부에 남은 내용</h2><p>정식 출시는 금요일입니다. 진행자가 승인한 수요일 시연은 이번 설명회에만 적용합니다.</p>
<p class="note">이 화면은 예시 기록을 읽는 체험입니다. 내 회의를 녹음하고 결정을 저장하려면 로그인하세요.</p></section>
<a class="action" href="/meeting/tour/pricing">요금 계산해 보기</a>""")


@router.get("/pricing")
def tour_pricing(hours: int = Query(30, ge=0, le=744), teams: int = Query(2, ge=1, le=1000),
                 ledgers: int = Query(2, ge=1, le=100), voice: bool = True):
    result = pricing.simulate(teams=teams, price=TEAM_PRICE, limit_hours=TEAM_HOURS,
                              demand_hours=hours, text_per_day=0, fx=FX)
    plan = pricing.recommend(hours, ledgers, voice, team_hours=TEAM_HOURS)
    labels = {"free": "무료 요금제 · 월 0원", "team": f"팀 요금제 · 팀당 월 {TEAM_PRICE:,}원",
              "quote": "회사 요금제 · 별도 견적"}
    covered = min(hours, TEAM_HOURS)
    return page("요금 계산", f"""
<h1>요금 계산</h1><p>예시 팀의 회의 시간과 이용 방식을 바꿔, 추천 요금제와 제공사 손익을 확인해 보세요.</p>
<form method="get" action="/meeting/tour/pricing"><fieldset><legend>한 달 이용 조건</legend>
<label>팀당 월 회의 시간<input type="number" name="hours" value="{hours}" min="0" max="744" required></label>
<label>가입 팀 수<input type="number" name="teams" value="{teams}" min="1" max="1000" required></label>
<label>팀당 장부 수<input type="number" name="ledgers" value="{ledgers}" min="1" max="100" required></label>
<label>목소리 안내<select name="voice"><option value="true" {'selected' if voice else ''}>사용</option>
<option value="false" {'' if voice else 'selected'}>카드만 사용</option></select></label>
</fieldset><button type="submit">다시 계산</button></form>
<section><h2>고객에게 권할 요금제</h2><p><strong>{labels[plan]}</strong></p>
<p>무료는 월 {pricing.FREE_HOURS}시간·장부 {pricing.FREE_LEDGERS}개·카드 안내, 팀은 월 {TEAM_HOURS}시간·장부 {pricing.TEAM_LEDGERS}개·목소리 안내까지 제공합니다.</p></section>
<section><h2>지금 팀 요금제를 쓰는 {teams:,}팀의 한 달</h2>
<dl><dt>고객 한 팀의 월 요금</dt><dd>{TEAM_PRICE:,}원</dd>
<dt>제공사 월 매출 · {teams:,}팀 요금 합계</dt><dd>{result['revenue']:,}원</dd>
<dt>예상 변동원가</dt><dd>{result['cost']:,}원</dd>
<dt>예상 기여이익 · 매출에서 변동원가를 뺀 금액</dt><dd>{result['margin']:,}원</dd>
<dt>팀당 자동으로 받아쓸 수 있는 시간</dt><dd>{covered}시간 / 요청 {hours}시간</dd>
<dt>팀당 한도를 넘어 별도 견적이 필요한 시간</dt><dd>{result['shortfall_hours']:g}시간</dd></dl>
<p class="note">별도 견적 금액은 위 매출에 포함되지 않습니다. 원가는 환율 {FX:,}원/달러, 분당 AI 판정 {pricing.JUDGED_PER_MIN}문장, 별도 글 입력 0건을 가정합니다. 음성 합성과 서버 고정비는 원가 추정에서 제외했습니다.</p></section>
<a href="/meeting/tour">예시 회의로 돌아가기</a>""")

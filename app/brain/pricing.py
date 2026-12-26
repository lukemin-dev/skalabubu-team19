"""요금 계산식. OpenAI를 부르지 않는다. 숫자의 근거는 PRD 5장."""

USD_PER_MIN = 0.0045     # gpt-transcribe 공개 단가(2026-11-28 확인)
# 판정 1문장의 실측 비용: 입력 769 · 출력 42.8토큰(시험 문장 41개 평균, 호출 약 1.3번)
# × gpt-4.1 단가(입력 2 · 출력 8달러/100만 토큰, 2026-11-28 확인). 장부가 길어지면 늘어난다.
USD_PER_JUDGED = 0.00188
JUDGED_PER_MIN = 5       # 1분에 판정하는 문장 수. 실제 회의에서 재지 못한 가정
WON_PER_TEXT = 3         # 음성 없이 글만 넣은 판정 1건. 팀 가정
TEXT_PER_DAY_LIMIT = 100  # 장부당 하루 한도
DAYS = 30
FREE_HOURS, FREE_LEDGERS, TEAM_LEDGERS = 3, 1, 5


def recommend(hours, ledgers=1, voice=False, team_hours=30):
    """수요와 기능을 채우는 확정가 요금제 중 가장 싼 것. 없으면 "quote"(회사형 견적)."""
    if hours <= FREE_HOURS and ledgers <= FREE_LEDGERS and not voice:
        return "free"
    if hours <= team_hours and ledgers <= TEAM_LEDGERS:
        return "team"
    return "quote"


def simulate(teams, price, limit_hours, demand_hours, text_per_day=0, fx=1400, judged_per_min=JUDGED_PER_MIN):
    """팀형 가입 팀들의 한 달 매출 · 변동원가 · 기여이익. 금액은 원, 시간은 팀 하나 기준.

    judged_per_min: 1분에 판정하는 문장 수. 말이 많은 회의일수록 판정 비용이 는다. 비우면 기본값.
    음성 합성 비용은 재지 못해 들어 있지 않다.
    """
    judged = JUDGED_PER_MIN if judged_per_min is None else judged_per_min
    per_min = (USD_PER_MIN + judged * USD_PER_JUDGED) * fx
    served_minutes = min(demand_hours, limit_hours) * 60
    texts = min(text_per_day, TEXT_PER_DAY_LIMIT) * DAYS
    revenue = teams * price
    cost = teams * (served_minutes * per_min + texts * WON_PER_TEXT)
    return {
        "revenue": round(revenue),
        "cost": round(cost),
        "margin": round(revenue - cost),
        "shortfall_hours": max(0, demand_hours - limit_hours),
        # 팀형은 음성 상품이라 무료형(카드만)은 후보에서 빠진다. 한도가 수요보다 작으면 견적.
        "recommended_plan": recommend(demand_hours, voice=True, team_hours=limit_hours),
        "cost_per_minute": round(per_min, 1),
    }

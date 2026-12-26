from brain.pricing import recommend, simulate


def test_prd_table_rows():
    # PRD 5장 손익 표의 세 줄. 1분에 5문장을 판정한다고 본다: 전사 6.3원 + 판정 13.16원 = 19.46원/분
    full = simulate(teams=2, price=59000, limit_hours=30, demand_hours=30)
    assert full == {"revenue": 118000, "cost": 70056, "margin": 47944, "shortfall_hours": 0,
                    "recommended_plan": "team", "cost_per_minute": 19.5}

    short = simulate(teams=2, price=59000, limit_hours=10, demand_hours=30)
    assert (short["cost"], short["margin"], short["shortfall_hours"]) == (23352, 94648, 20)
    assert short["recommended_plan"] == "quote"  # 한도가 수요에 못 미치면 추천에서 빠진다

    text_only = simulate(teams=1, price=59000, limit_hours=30, demand_hours=0, text_per_day=10)
    assert (text_only["cost"], text_only["margin"]) == (900, 58100)


def test_exchange_rate_and_text_limit():
    assert simulate(1, 59000, 30, 30, fx=2000)["cost_per_minute"] == 27.8
    assert simulate(1, 59000, 30, 0, text_per_day=99)["cost"] == 99 * 30 * 3
    assert simulate(1, 59000, 30, 0, text_per_day=101)["cost"] == 100 * 30 * 3


def test_talkative_meetings_cost_more():
    quiet = simulate(2, 59000, 30, 30, judged_per_min=0)
    assert (quiet["cost_per_minute"], quiet["cost"]) == (6.3, 22680)  # 판정이 없으면 전사비만
    assert simulate(2, 59000, 30, 30, judged_per_min=3)["margin"] == 66894
    # 1분에 12문장이면 팀형을 다 쓰는 팀에서 변동원가가 가격을 넘는다
    assert simulate(2, 59000, 30, 30, judged_per_min=12)["margin"] < 0
    # 비워 두면 기본값(5문장)
    assert simulate(2, 59000, 30, 30, judged_per_min=None) == simulate(2, 59000, 30, 30)


def test_recommend():
    assert recommend(12, ledgers=2, voice=True) == "team"
    assert recommend(2, ledgers=1, voice=False) == "free"
    assert recommend(2, ledgers=1, voice=True) == "team"  # 음성은 팀형부터
    assert recommend(120, ledgers=2, voice=True) == "quote"

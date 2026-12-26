"""Provider policy updates, customer reports and the PRD pricing contract."""
from concurrent.futures import ThreadPoolExecutor

import meeting
from member_helpers import member_client

API = "/meeting/api"


def test_reports_preserve_company_and_policy_at_detection(isolated_db):
    a, b, pm = member_client("A"), member_client("B"), member_client(is_pm=True)
    for client, company in ((a, "A"), (b, "B")):
        initial = client.post(API + "/session", json={"company": company})
        assert initial.status_code == 200, initial.text
        assert initial.json()["policy"] == {"mode": "card_first", "version": 1}
    proposal, = a.post(API + "/rehearsal", json={}).json()["proposals"]
    policy = {"company": "A", "mode": "auto_voice", "reason": "진행자 요청", "expected_version": 1}
    assert pm.put(API + "/admin/policy", json=policy).json()["version"] == 2
    assert a.get(API + "/state").json()["policy"]["mode"] == "auto_voice"
    assert b.get(API + "/state").json()["policy"] == {"mode": "card_first", "version": 1}
    report = {"id": proposal["id"], "note": "시연에만 적용되는 말이었어요."}
    assert b.post(API + "/wrong", json=report).status_code == 404
    result = a.post(API + "/wrong", json=report)
    assert result.status_code == 200, result.text
    state = result.json()
    assert state["decision"] == meeting.SEED["A"] and state["proposals"] == [] and state["history"] == []
    assert a.post(API + "/wrong", json=report).json()["report_id"] == state["report_id"]
    assert a.post(API + "/wrong", json={**report, "note": "다른 사유"}).status_code == 409
    rows = pm.get(API + "/admin/reports").json()
    entry, = rows
    assert entry["report_id"] == state["report_id"] and entry["company"] == "A"
    assert entry["text"] == proposal["text"] and entry["verdict"] == "conflict"
    assert entry["note"] == report["note"] and entry["policy_mode"] == "card_first" and entry["created_at"]
    assert a.post(API + "/approve", json={"id": proposal["id"], "action": "keep", "reason": "유지"}).status_code == 409


def test_policy_optimistic_updates_are_atomic(isolated_db):
    pm = member_client(is_pm=True)
    body = {"company": "A", "mode": "auto_voice", "expected_version": 1, "reason": "정책 시험"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        editors = (pm, member_client(is_pm=True))
        codes = list(pool.map(lambda editor: editor.put(API + "/admin/policy", json=body).status_code, editors))
    assert sorted(codes) == [200, 409]
    invalid = pm.put(API + "/admin/policy", json={**body, "reason": " "})
    assert invalid.status_code == 422
    history, = pm.get(API + "/admin/policy-history").json()
    assert (history["company"], history["from"], history["to"], history["reason"]) == ("A", "card_first", "auto_voice", "정책 시험")
    assert history["changed_at"]


def test_pm_can_simulate_pricing_without_opening_a_customer_ledger(isolated_db):
    client = member_client(is_pm=True)
    args = {"teams": 2, "price": 59000, "limit_hours": 30, "demand_hours": 30, "text_per_day": 0, "fx": 1400}
    assert client.post(API + "/pricing/simulate", json=args).json() == {
        "revenue": 118000, "cost": 70056, "margin": 47944, "shortfall_hours": 0,
        "recommended_plan": "team", "cost_per_minute": 19.5,
    }
    assert client.post(API + "/pricing/simulate", json={**args, "limit_hours": 10}).json()["margin"] == 94648
    assert client.post(API + "/pricing/simulate", json={**args, "teams": 1, "demand_hours": 0, "text_per_day": 10}).json()["margin"] == 58100
    for field, value in [("teams", -1), ("unknown", 9), ("price", True), ("demand_hours", "nan")]:
        assert client.post(API + "/pricing/simulate", json={**args, field: value}).status_code == 422


def test_pm_reads_current_company_policies_without_opening_customer_session(isolated_db):
    pm = member_client(is_pm=True)
    rows = pm.get(API + "/admin/policies")
    assert rows.status_code == 200
    assert [(r["company"], r["mode"], r["version"]) for r in rows.json()] == [
        ("A", "card_first", 1), ("B", "card_first", 1),
    ]
    saved = pm.put(API + "/admin/policy", json={
        "company": "A", "mode": "auto_voice", "expected_version": 1, "reason": "회의실 시연",
    }).json()
    a, b = pm.get(API + "/admin/policies").json()
    assert a == saved
    assert b == rows.json()[1]


def test_customer_recommendation_prices_only_plans_that_cover_the_request(isolated_db):
    client = member_client()
    path = API + "/pricing/recommend"
    free = {"hours": 2, "ledgers": 1, "voice": False}
    team = {"hours": 12, "ledgers": 2, "voice": True}
    result = client.post(path, json=free)
    assert result.status_code == 200
    assert result.json() == {"recommended_plan": "free", "monthly_price": 0, "remaining_hours": 1}
    assert client.post(path, json=team).json() == {
        "recommended_plan": "team", "monthly_price": 59000, "remaining_hours": 18,
    }
    assert client.post(path, json={**free, "voice": True, "price": 45000}).json() == {
        "recommended_plan": "team", "monthly_price": 45000, "remaining_hours": 28,
    }
    for changes in ({"limit_hours": 10}, {"ledgers": 6}):
        assert client.post(path, json={**team, **changes}).json() == {
            "recommended_plan": "quote", "monthly_price": None, "remaining_hours": None,
        }
    for changes in ({"voice": "false"}, {"ledgers": 0}, {"hours": -1}, {"extra": 1}):
        assert client.post(path, json={**free, **changes}).status_code == 422

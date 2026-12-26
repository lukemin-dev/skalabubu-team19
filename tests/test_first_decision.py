"""First and subsequent decisions enter the project ledger only after human approval."""
from datetime import datetime

from member_helpers import member_client

import meeting
from test_meeting_ledger import api, ledger


def test_first_decision_survives_defer_retry_and_next_meeting(ledger, monkeypatch):
    first = "직원 때문에 정식판은 두 로그인을 지원하기로 합시다."
    second = "정식 출시는 화요일로 확정합시다."
    change = "정식 출시를 수요일로 옮깁시다."
    calls = []

    def judge(text, decisions, **kwargs):
        calls.append(decisions)
        if text == change:
            return dict(verdict="conflict", old_quote=second, new_quote=text, say="확인할까요?",
                        choices=[], calls_used=2, against="decision")
        return dict(verdict="new_decision", old_quote="", new_quote=text, say="",
                    choices=[], calls_used=1, against="none")

    monkeypatch.setattr(meeting, "judge", judge)
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")
    start = ledger.post(api + "session", json={"company": "A", "empty": True})
    assert start.status_code == 200
    assert start.json()["decision"] == "" and start.json()["decisions"] == []

    def utter(text):
        response = ledger.post(api + "utterances", json={"text": text})
        response.raise_for_status()
        return response.json()

    pending = utter(first)
    proposal, = pending["proposals"]
    assert pending["history"] == [] and pending["decisions"] == [] and calls == [[]]
    assert proposal["new_quote"] == first and proposal["created_at"]
    with meeting.database() as conn:
        source = conn.execute("SELECT received_at FROM meeting_demo_analysis WHERE text=%s", (first,)).fetchone()
        assert datetime.fromisoformat(proposal["created_at"]) == source["received_at"]
    assert utter(first)["proposals"] == [proposal] and calls == [[]]
    registration = {"id": proposal["id"], "action": "register", "reason": "직원 계정 유지"}
    wrong = {**registration, "action": "keep"}
    assert ledger.post(api + "approve", json=wrong).status_code == 409
    outsider = member_client("B")
    outsider.post(api + "session", json={"company": "B"}).raise_for_status()
    assert outsider.post(api + "approve", json=registration).status_code == 404
    deferred = ledger.post(api + "approve", json={**registration, "action": "defer"}).json()
    assert deferred["history"] == [] and deferred["decision"] == ""
    assert ledger.post(api + "next", json={}).json()["proposals"][0]["status"] == "deferred"
    approved = ledger.post(api + "approve", json=registration).json()
    assert approved["decision"] == first and approved["decisions"] == [first]
    entry, = approved["history"]
    assert (entry["action"], entry["reason"], entry["agreed_text"], entry["meeting_number"]) == (
        "register", registration["reason"], first, 2)
    assert entry["new_quote"] == first and entry["uttered_at"] and entry["approved_by"]
    assert ledger.post(api + "approve", json=registration).json() == approved
    assert ledger.post(api + "approve", json={**registration, "reason": "다른 요청"}).status_code == 409
    assert ledger.get(api + "state").json() == approved

    new = utter(second)["proposals"][0]
    assert calls[-1] == [first]
    result = ledger.post(api + "approve", json={**registration, "id": new["id"]}).json()
    assert result["decisions"] == [first, second] and result["decision"] == first
    duplicate = utter(second)
    assert duplicate["analysis"] == "clear" and duplicate["proposals"] == []
    changed = utter(change)["proposals"][-1]
    assert calls[-1] == [first, second] and changed["prior"] == second
    result = ledger.post(api + "approve", json={
        "id": changed["id"], "action": "change", "reason": "고객 일정", "agreed_text": change}).json()
    assert result["decisions"] == [first, change] and result["decision"] == first
    assert ledger.post(api + "next", json={}).json()["decisions"] == [first, change]
    assert outsider.get(api + "state").json()["decisions"] == [meeting.SEED["B"]]


def test_seeded_conflict_cannot_be_registered(ledger):
    seeded = ledger.post(api + "session", json={"company": "A"}).json()
    assert seeded["decision"] == meeting.SEED["A"]
    item, = ledger.post(api + "rehearsal", json={}).json()["proposals"]
    reg = {"id": item["id"], "action": "register", "reason": "직원 로그인"}
    assert ledger.post(api + "approve", json=reg).status_code == 409
    assert ledger.post(api + "approve", json={**reg, "action": "keep"}).json()["decision"] == seeded["decision"]


def test_register_and_change_only_invalidate_affected_cards(ledger, monkeypatch):
    login = "직원에게 구글 로그인을 제공합니다."
    release = "출시는 화요일입니다."
    revised_release = "출시는 금요일입니다."
    changing = {"출시를 금요일로 옮기죠.": release, "출시를 토요일로 옮기죠.": release,
                "구글 로그인을 제거하죠.": login}

    def judge(text, decisions, **kwargs):
        old = changing.get(text)
        return dict(verdict="conflict" if old else "new_decision", old_quote=old or "", new_quote=text,
                    say="", choices=[], calls_used=1, against="decision" if old else "none")

    monkeypatch.setattr(meeting, "judge", judge)
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")
    ledger.post(api + "session", json={"company": "A", "empty": True}).raise_for_status()

    def utter(text):
        result = ledger.post(api + "utterances", json={"text": text})
        result.raise_for_status()
        return result.json()["analysis_proposal_id"]

    def approve(proposal, action, **extra):
        return ledger.post(api + "approve", json={"id": proposal, "action": action, "reason": "확인", **extra})

    x, y = utter(login), utter(release)
    approve(y, "defer").raise_for_status()
    after_x = approve(x, "register").json()
    assert [(p["id"], p["status"]) for p in after_x["proposals"]] == [(y, "deferred")]
    later = ledger.post(api + "next", json={}).json()
    assert later["proposals"][0]["id"] == y
    assert utter(release) == y
    assert len(ledger.get(api + "state").json()["proposals"]) == 1
    assert approve(y, "register").json()["decisions"] == [login, release]

    change, old, other = [utter(text) for text in changing]
    approve(other, "defer").raise_for_status()
    changed = approve(change, "change", agreed_text=revised_release).json()
    assert changed["decisions"] == [login, revised_release]
    assert [(p["id"], p["status"]) for p in changed["proposals"]] == [(other, "deferred")]
    assert approve(old, "change", agreed_text="출시는 토요일입니다.").status_code == 409
    assert approve(other, "keep").json()["decisions"] == [login, revised_release]

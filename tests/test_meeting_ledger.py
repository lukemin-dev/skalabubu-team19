"""The ledger API persists approvals in an isolated PostgreSQL schema."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

import pytest

import meeting
from member_helpers import member_client


@pytest.fixture
def ledger(isolated_db):
    return member_client("A")


api = "/meeting/api/"


def test_event_exception_is_idempotent_and_scoped(ledger, monkeypatch):
    original = ledger.post(api + "session", json={"company": "A"}).json()
    assert original["exceptions"] == []
    assert original["usage"] == {"seconds_used": 0, "seconds_limit": 108000, "plan": "team",
                                 "text_used_today": 0, "text_limit_per_day": 100}
    proposal, = ledger.post(api + "rehearsal", json={}).json()["proposals"]
    assert proposal["say"] and proposal["choices"] == []
    end = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    payload = {"id": proposal["id"], "action": "exception", "reason": "고객 데모", "event": "12/2 데모", "ends_at": end}
    assert ledger.post(api + "approve", json={k: v for k, v in payload.items() if k != "event"}).status_code == 422
    for bad in ({"event": ""}, {"ends_at": None}, {"ends_at": "2000-01-01T10:00:00Z"}, {"ends_at": "2099-01-01T00:00:00"}):
        assert ledger.post(api + "approve", json={**payload, **bad}).status_code == 422
    other = member_client("B")
    other.post(api + "session", json={"company": "B"})
    assert other.post(api + "approve", json=payload).status_code == 404
    approved = ledger.post(api + "approve", json=payload).json()
    assert approved["decision"] == original["decision"]
    exc, = approved["exceptions"]
    assert exc["active"] and exc["event"] == "12/2 데모" and exc["text"] == proposal["text"]
    assert len(approved["history"]) == 1
    assert ledger.get(api + "state").json() == approved
    assert ledger.post(api + "approve", json=payload).json() == approved
    assert ledger.post(api + "approve", json={**payload, "event": "다른 행사"}).status_code == 409
    assert other.get(api + "state").json()["exceptions"] == []

    seen = []
    def judge(text, decisions, **kwargs):
        seen.append(kwargs)
        return dict(verdict="clarify", old_quote=decisions[0], new_quote=text, say="", choices=["정식판", "데모"], calls_used=1, against="decision")
    monkeypatch.setattr(meeting, "judge", judge)
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")
    body = {"text": "카카오만 할까요?"}
    result = ledger.post(api + "utterances", json=body).json()
    assert result["analysis"] == "clarify" and result["proposals"][0]["choices"] == ["정식판", "데모"]
    assert seen[0]["exceptions"][0]["event"] == exc["event"] and isinstance(seen[0]["now"], str)
    assert result.pop("analysis_proposal_id") == result["proposals"][0]["id"]
    assert result.pop("analysis_against") == "decision"
    assert ledger.post(api + "utterances", json=body).json() == result and len(seen) == 1
    with meeting.database() as conn:
        assert conn.execute("SELECT calls_reserved FROM meeting_demo_call_budget").fetchone()["calls_reserved"] == 1
        conn.execute("UPDATE meeting_demo_proposals SET ends_at=now()-interval '1 second' WHERE id=%s", (proposal["id"],))
    assert not ledger.get(api + "state").json()["exceptions"][0]["active"]
    ledger.post(api + "utterances", json=body).raise_for_status()
    assert len(seen) == 2 and not seen[-1]["exceptions"][0]["active"]
    ledger.post(api + "next", json={}).raise_for_status()
    ledger.post(api + "utterances", json=body).raise_for_status()
    assert len(seen) == 3


def test_judge_failure_and_midflight_agenda_change_never_become_cached_silence(ledger, monkeypatch):
    ledger.post(api + "session", json={"company": "A"}).raise_for_status()
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")
    attempts = []

    def judge(text, decisions, **kwargs):
        attempts.append(kwargs["agenda"])
        if len(attempts) == 1:
            raise meeting.Unavailable()
        if len(attempts) == 2:
            with meeting.database() as conn:
                conn.execute("UPDATE meeting_demo_projects SET agenda=ARRAY['제품 출시']")
        return dict(verdict="clear", old_quote="", new_quote="", say="", choices=[], calls_used=1, against="none")

    monkeypatch.setattr(meeting, "judge", judge)
    body = {"text": "같은 발언"}
    assert ledger.post(api + "utterances", json=body).status_code == 503
    assert ledger.post(api + "utterances", json=body).status_code == 409
    actual = ledger.post(api + "utterances", json=body).json()
    assert actual["analysis"] == "clear" and actual["proposals"] == []
    assert attempts == [[], [], ["제품 출시"]]


def test_retry_preserves_initial_utterance_order(ledger, monkeypatch):
    ledger.post(api + "session", json={"company": "A"}).raise_for_status()
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")
    calls = []

    def judge(text, decisions, **kwargs):
        calls.append(text)
        if len(calls) == 1:
            raise meeting.Unavailable()
        return dict(verdict="clear", old_quote="", new_quote="", say="", choices=[], calls_used=1, against="none")

    monkeypatch.setattr(meeting, "judge", judge)
    first = {"text": "먼저 말한 안건"}
    second = {"text": "나중에 말한 안건"}
    assert ledger.post(api + "utterances", json=first).status_code == 503
    with meeting.database() as conn:
        received = conn.execute("SELECT received_at FROM meeting_demo_analysis").fetchone()["received_at"]
    ledger.post(api + "utterances", json=second).raise_for_status()
    ledger.post(api + "utterances", json=first).raise_for_status()
    with meeting.database() as conn:
        rows = conn.execute("SELECT text, received_at, updated_at FROM meeting_demo_analysis ORDER BY received_at").fetchall()
    assert [r["text"] for r in rows] == [first["text"], second["text"]]
    assert rows[0]["received_at"] == received
    assert rows[0]["updated_at"] > rows[1]["updated_at"]


def test_agenda_reply_cannot_confirm_in_later_meeting(ledger, monkeypatch):
    import main
    ledger.post(api + "session", json={"company": "A"}).raise_for_status()

    def slow(topic, decisions, *, api_key):
        ledger.post(api + "next", json={}).raise_for_status()
        return ["이전 회의 안건"]

    monkeypatch.setattr(main.agenda, "suggest", slow)
    assert ledger.post(api + "agenda", json={"topic": "이전 주제"}).status_code == 409
    assert ledger.put(api + "agenda", json={"items": ["이전 안건"], "meeting_number": 1}).status_code == 409
    assert ledger.get(api + "state").json()["agenda"] == []
    repeated = ledger.post(api + "next", json={"meeting_number": 1})
    assert repeated.status_code == 200 and repeated.json()["meeting_number"] == 2


def test_new_meeting_validates_agenda_before_advancing(ledger):
    ledger.get(api + "state").raise_for_status()
    ledger.put(api + "agenda", json={"items": ["이전 안건"]}).raise_for_status()
    original = ledger.get(api + "state").json()
    for invalid in ({"items": []}, {"meeting_number": 1, "items": None},
                    {"meeting_number": 1, "items": ["   "]}, {"meeting_number": 1, "items": ["가" * 301]},
                    {"meeting_number": 1, "items": ["안건"] * 13}):
        assert ledger.post(api + "next", json=invalid).status_code == 422
        assert ledger.get(api + "state").json() == original

    payload = {"meeting_number": 1, "items": []}
    new = ledger.post(api + "next", json=payload)
    assert new.status_code == 200 and new.json()["agenda"] == [] and new.json()["meeting_number"] == 2
    assert ledger.post(api + "next", json=payload).json() == new.json()


def test_concurrent_new_meetings_keep_one_agenda_and_allow_its_retry(ledger):
    other = member_client("A")
    original = ledger.get(api + "state").json()
    assert other.get(api + "state").json() == original
    start = Barrier(2)
    topics = ["  일정 확정 ", " 예산 확정 "]

    def propose(client, item):
        start.wait(timeout=10)
        return client.post(api + "next", json={"meeting_number": original["meeting_number"], "items": [item]})

    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(propose, client, item) for client, item in zip((ledger, other), topics)]
        responses = [future.result() for future in futures]
    assert sorted(reply.status_code for reply in responses) == [200, 409]
    topic, winner = next((topic, reply.json()) for topic, reply in zip(topics, responses) if reply.status_code == 200)
    assert winner["agenda"] == [topic.strip()]
    assert winner["meeting_number"] == original["meeting_number"] + 1
    assert ledger.get(api + "state").json() == winner
    assert ledger.post(api + "next", json={"meeting_number": original["meeting_number"],
                                          "items": [topic]}).json() == winner


def test_summary_retries_and_changes_during_generation(ledger, monkeypatch):
    import main
    ledger.post(api + "session", json={"company": "A"}).raise_for_status()
    item, = ledger.post(api + "rehearsal", json={}).json()["proposals"]
    report_calls = []

    def summarize(utterances, approvals, *, api_key):
        report_calls.append(approvals)
        if len(report_calls) == 1:
            assert ledger.post(api + "end", json={}).status_code == 409
            ledger.post(api + "approve", json={"id": item["id"], "action": "keep", "reason": "직원 접속"}).raise_for_status()
        return {"summary": "확인", "decisions": [e["reason"] for e in approvals], "tasks": []}

    monkeypatch.setattr(main.summary, "summarize", summarize)
    assert ledger.post(api + "end", json={}).status_code == 409
    report = ledger.post(api + "end", json={}).json()
    assert report["decisions"] == ["직원 접속"]
    assert ledger.post(api + "end", json={}).json() == report and len(report_calls) == 2
    assert ledger.post(api + "next", json={"meeting_number": 1}).json()["meeting_number"] == 2
    assert ledger.post(api + "end", json={"meeting_number": 1}).status_code == 409
    assert ledger.post(api + "end", json={}).json()["decisions"] == []
    assert ledger.get(report["export_url"]).status_code == 200


def test_agenda_and_summary_budget_only_when_provider_is_called(ledger, monkeypatch):
    import main
    ledger.post(api + "session", json={"company": "A"}).raise_for_status()
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")
    def reserved():
        with meeting.database() as conn:
            return conn.execute("SELECT calls_reserved FROM meeting_demo_projects").fetchone()["calls_reserved"]
    assert ledger.post(api + "end", json={}).status_code == 200 and reserved() == 0
    monkeypatch.setattr(main.agenda, "chat", lambda *args, **kwargs: {"items": ["일정 확인"]})
    assert ledger.post(api + "agenda", json={"topic": "출시일"}).status_code == 200 and reserved() == 1
    monkeypatch.setattr(meeting, "judge", lambda *args, **kwargs: dict(
        verdict="clear", old_quote="", new_quote="", say="", choices=[], calls_used=1, against="none"))
    ledger.post(api + "utterances", json={"text": "오늘 안건 확인"}).raise_for_status()
    assert reserved() == 2
    monkeypatch.setattr(main.summary, "chat", lambda *args, **kwargs: {"summary": "확인", "tasks": []})
    result = ledger.post(api + "end", json={}).json()
    assert result["summary"] == "확인" and reserved() == 3
    assert ledger.post(api + "end", json={}).json() == result and reserved() == 3


def test_ambiguous_or_missing_decision_target_never_attaches_to_first_rule(ledger, monkeypatch):
    ledger.post(api + "session", json={"company": "A"}).raise_for_status()
    shared = "승인 후 출시한다."
    with meeting.database() as conn:
        conn.execute("UPDATE meeting_demo_projects SET decision=%s, additional_decisions=%s",
                     ("서비스 A. " + shared, ["서비스 B. " + shared]))
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")
    for quote in (shared, "장부에 없는 문장"):
        monkeypatch.setattr(meeting, "judge", lambda *args, **kwargs: dict(
            verdict="conflict", old_quote=quote, new_quote="승인을 생략하죠.", say="확인?",
            choices=[], calls_used=2, against="decision"))
        assert ledger.post(api + "utterances", json={"text": "승인을 생략하죠."}).status_code == 503
    assert ledger.get(api + "state").json()["proposals"] == []

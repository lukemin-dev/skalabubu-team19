"""Integration boundaries for the demo's daily typed inputs and monthly voice allowance."""
import meeting
from member_helpers import member_client
from test_meeting_ledger import ledger

API = "/meeting/api/"


def test_daily_texts_are_successful_standalone_inputs_per_ledger(isolated_db, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    calls = []
    def judge(text, decisions, **kwargs):
        calls.append(text)
        if text == "실패":
            raise meeting.Unavailable()
        return dict(verdict="clear", calls_used=1, against="none", old_quote="", new_quote="", say="", choices=[])
    monkeypatch.setattr(meeting, "judge", judge)
    a, b = member_client(), member_client()
    for visitor in (a, b):
        state = visitor.post(API + "session", json={"company": "A"}).json()
        assert state["usage"]["text_limit_per_day"] == 100
    def send(visitor, text):
        return visitor.post(API + "utterances", json={"text": text})
    assert send(a, "실패").status_code == 503
    for i in range(100):
        send(a, f"직접 작성 {i}").raise_for_status()
    before = len(calls)
    repeated = send(a, "직접 작성 99")
    repeated.raise_for_status()
    assert repeated.json()["usage"]["text_used_today"] == 100
    assert len(calls) == before
    extra = send(a, "추가 요청")
    assert extra.status_code == 429 and "100건" in extra.json()["detail"]
    assert len(calls) == before
    send(b, "추가 요청").raise_for_status()
    assert b.get(API + "state").json()["usage"]["text_used_today"] == 1
    with meeting.database() as conn:
        conn.execute("UPDATE meeting_demo_analysis SET standalone_on=standalone_on-1")
    send(a, "새 날짜").raise_for_status()
    assert a.get(API + "state").json()["usage"]["text_used_today"] == 1


def test_audio_transcript_gets_one_free_analysis_and_checks_meeting(ledger, monkeypatch):
    import usage
    import pytest
    from fastapi import HTTPException
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    monkeypatch.setattr(meeting, "judge", lambda *a, **k: dict(verdict="clear", calls_used=1, against="none"))
    ledger.post(API + "session", json={"company": "A"}).raise_for_status()
    with meeting.database() as conn:
        owner = conn.execute("SELECT owner_hash FROM meeting_demo_projects").fetchone()["owner_hash"]
    utterance = {"text": "전사와 같은 문장"}
    usage.remember_transcript(owner, 1, utterance["text"])
    for _ in range(2):
        result = ledger.post(API + "utterances", json=utterance)
        assert result.json()["usage"]["text_used_today"] == 0
    ledger.put(API + "agenda", json={"items": ["새 논의"]}).raise_for_status()
    assert ledger.post(API + "utterances", json=utterance).json()["usage"]["text_used_today"] == 1
    ledger.post(API + "next", json={}).raise_for_status()
    with pytest.raises(HTTPException) as stale:
        usage.remember_transcript(owner, 1, utterance["text"])
    assert stale.value.status_code == 409


def test_new_month_resets_voice_seconds_preserving_ledger(ledger):
    state = ledger.post(API + "session", json={"company": "A"}).json()
    with meeting.database() as conn:
        conn.execute("UPDATE meeting_demo_projects SET seconds_used=42")
    assert float(ledger.get(API + "state").json()["usage"]["seconds_used"]) == 42
    with meeting.database() as conn:
        conn.execute("UPDATE meeting_demo_projects SET usage_month=usage_month - interval '1 month'")
    current = ledger.get(API + "state").json()
    assert float(current["usage"]["seconds_used"]) == 0
    assert current["decision"] == state["decision"]

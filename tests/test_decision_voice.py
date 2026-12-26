import meeting
import meeting_voice
from member_helpers import member_client
from test_meeting_ledger import api, ledger


def test_preparation_reads_only_current_approved_decision(ledger, monkeypatch):
    state = ledger.post(api + "session", json={"company": "A"}).json()
    body = {"revision": state["revision"], "decision": state["decision"]}
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    spoken = []
    def record(key, text):
        spoken.append(text)
        return b"speech"
    monkeypatch.setattr(meeting_voice, "synthesize", record)
    assert ledger.post(api + "speak/decision", json=body).status_code == 409
    member_client(is_pm=True).put(api + "admin/policy", json={"company": "A", "mode": "auto_voice",
               "reason": "자동 안내 시험", "expected_version": 1}).raise_for_status()
    for mismatch in ({"revision": 2}, {"decision": "다른 프로젝트 합의"}):
        assert ledger.post(api + "speak/decision", json={**body, **mismatch}).status_code == 409
    assert not spoken
    response = ledger.post(api + "speak/decision", json=body)
    assert response.status_code == 200 and response.content == b"speech"
    assert len(spoken) == 1 and spoken[0].startswith(body["decision"])
    second = member_client("B")
    second.post(api + "session", json={"company": "B"}).raise_for_status()
    assert second.post(api + "speak/decision", json=body).status_code == 409
    assert len(spoken) == 1


def test_only_new_utterance_identifies_a_proposal_for_playback(ledger, monkeypatch):
    state = ledger.post(api + "session", json={"company": "A"}).json()
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    text = "정식판에서는 구글 계정을 빼죠."
    monkeypatch.setattr(meeting, "judge", lambda *a, **k: {
        "verdict": "conflict", "old_quote": state["decision"], "new_quote": text,
        "against": "decision", "say": text, "choices": [], "calls_used": 1})
    result = ledger.post(api + "utterances", json={"text": text}).json()
    card, = result["proposals"]
    assert card["id"] == result["analysis_proposal_id"] and card["revision"] == state["revision"]
    assert result["analysis_against"] == "decision"
    duplicate = ledger.post(api + "utterances", json={"text": text}).json()
    assert duplicate["analysis"] == "conflict" and not duplicate.get("analysis_proposal_id")

import pytest

import meeting
from brain import summary
from member_helpers import member_client


def test_long_meeting_keeps_first_assignment_and_last_correction(monkeypatch):
    turns = [{"text": "12월 3일까지 연락망을 확인해 주세요.", "at": "2026-11-29T14:00:00+09:00"}]
    turns += [{"text": f"점검 항목 {n} 논의"} for n in range(235)]
    turns.append({"text": "연락망 담당은 지원팀으로 변경합니다."})

    def reply(key, prompt, material, *args, **kwargs):
        words = material["utterances"]
        assert list(words.values()) == [turn["text"] for turn in turns]
        return {"summary": "연락망 담당 변경", "tasks": [
            {"title": "연락망 확인", "owner": "지원팀", "due": "12월 3일",
             "evidence_id": len(turns), "due_evidence_id": 1}]}

    monkeypatch.setattr(summary, "chat", reply)
    task, = summary.summarize(turns, [], api_key="fixture")["tasks"]
    assert (task["owner"], task["due"], task["evidence"]) == ("지원팀", "2026-12-03", turns[-1]["text"])


def test_oversize_report_has_clear_http_error_without_spending_quota(isolated_db, monkeypatch):
    import main

    client = member_client("A")
    client.get("/meeting/api/state").raise_for_status()
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    turns = [{"text": "가" * 1000} for _ in range(121)]
    monkeypatch.setattr(main, "summary_inputs", lambda *args: (turns, []))
    monkeypatch.setattr(summary, "chat", lambda *a, **k: pytest.fail("oversized input reached the model"))
    response = client.post("/meeting/api/end", json={"meeting_number": 1})
    assert response.status_code == 413
    assert "120,000" in response.json()["detail"]
    with meeting.database() as conn:
        assert conn.execute("SELECT calls_reserved FROM meeting_demo_call_budget").fetchone()["calls_reserved"] == 0
        assert conn.execute("SELECT count(*) AS n FROM meeting_demo_exports").fetchone()["n"] == 0


def test_unfinished_long_meeting_recomputes_earlier_truncated_preview(isolated_db, monkeypatch):
    import hashlib
    import json
    from uuid import uuid4

    import main
    from psycopg.types.json import Jsonb

    client = member_client("A")
    client.get("/meeting/api/state").raise_for_status()
    inputs = ([{"text": f"발언 {n}"} for n in range(201)], [])
    monkeypatch.setattr(main, "summary_inputs", lambda *a: inputs)
    monkeypatch.setattr(summary, "chat", lambda *a, **kw: {"summary": "전체 발언 확인", "tasks": []})
    old_digest = hashlib.sha256(json.dumps((1, inputs), default=str).encode()).hexdigest()
    with meeting.database() as conn:
        conn.execute("""INSERT INTO meeting_demo_exports(id, owner_hash, csv_text, input_hash, report)
                        SELECT %s, owner_hash, '', %s, %s FROM meeting_demo_projects""",
                     (uuid4(), old_digest, Jsonb({"summary": "후반부만 사용"})))
    response = client.post("/meeting/api/end", json={"meeting_number": 1})
    response.raise_for_status()
    assert response.json()["summary"] == "전체 발언 확인"


def test_oversize_meeting_can_be_archived_with_explicit_choice(isolated_db, monkeypatch):
    import main
    client = member_client("A")
    client.get("/meeting/api/state").raise_for_status()
    turns = [{"text": "긴 발언"*400} for _ in range(121)]
    monkeypatch.setattr(main, "summary_inputs", lambda *args: (turns, []))
    monkeypatch.setattr(summary, "chat", lambda *a, **k: pytest.fail("manual archive reached model"))
    report = client.post("/meeting/api/end", json={"meeting_number": 1, "transcript_only": True})
    report.raise_for_status()
    data = report.json()
    assert data["tasks"] == [] and "원문" in data["summary"]
    export = data["export_url"].rsplit("/",1)[1][:-4]
    client.post("/meeting/api/rounds/1/close", json={"export_id":export}).raise_for_status()
    client.post("/meeting/api/next", json={"meeting_number": 1, "topic":"다음 회의", "items":[]}).raise_for_status()

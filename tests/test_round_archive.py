from uuid import UUID

import meeting
from member_helpers import member_client
from test_meeting_ledger import api, ledger  # noqa: F401


def test_round_report_reopens_for_its_workspace_only(ledger, monkeypatch):
    ledger.get(api + "state").raise_for_status()
    started = {"meeting_number": 1, "items": ["배송"], "topic": "배송 점검", "jira_key": "QA-8"}
    ledger.post(api + "next", json=started).raise_for_status()
    ledger.post(api + "next", json=started).raise_for_status()
    assert ledger.post(api + "next", json={**started, "topic": "다른 회의"}).status_code == 409
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    monkeypatch.setattr(meeting, "judge", lambda *a, **k: {"verdict": "clear", "calls_used": 1})
    spoken = "내일 배송을 확인합니다."
    ledger.post(api + "utterances", json={"meeting_number": 2, "text": spoken}).raise_for_status()
    from brain import summary
    monkeypatch.setattr(summary, "chat", lambda *a, **k: {"summary": "배송 확인", "tasks": [
        {"title": "배송 확인", "owner": "PM", "due": "내일", "evidence_id": 1}]})
    current = ledger.get(api + "rounds").json()[0]
    assert current["topic"] == "배송 점검" and current["chat"][0]["text"] == spoken
    report = ledger.post(api + "end", json={"meeting_number": 2}).json()
    body = {"export_id": str(UUID(report["export_url"].rsplit("/", 1)[1][:-4]))}
    peer, other, private = member_client("A"), member_client("B"), member_client()
    for client in [peer, other, private]:
        client.get(api + "state").raise_for_status()
    for client in [other, private]:
        client.post(api + "next", json={"meeting_number": 1, "items": [], "topic": "별도 장부"}).raise_for_status()
        assert client.post(api + "rounds/2/close", json=body).status_code == 409
        assert all(not m["chat"] and not m["tasks"] and m["topic"] != "배송 점검" for m in client.get(api + "rounds").json())
    for _ in range(2):
        peer.post(api + "rounds/2/close", json=body).raise_for_status()
    assert ledger.post(api + "utterances", json={"meeting_number": 2, "text": "닫힌 회의"}).status_code == 409
    ledger.post(api + "next", json={"meeting_number": 2, "items": [], "topic": "후속 회의"}).raise_for_status()
    assert ledger.post(api + "utterances", json={"meeting_number": 2, "text": "낡은 탭"}).status_code == 409
    following, restored, _ = peer.get(api + "rounds").json()
    assert following["status"] == "live" and not following["tasks"] and not following["chat"]
    assert restored["status"] == "done" and restored["topic"] == current["topic"]
    assert restored["summary"] == "배송 확인" and restored["tasks"] == report["tasks"]
    assert restored["jiraRegistrationAvailable"] is True
    assert restored["tasks"][0]["evidence"] == spoken
    assert restored["jiraKey"] == "QA-8" and restored["agendas"][0]["title"] == "배송"


def test_new_jira_meeting_remains_attached_to_its_round(isolated_db, monkeypatch):
    import jira
    client = member_client("A", is_pm=True)
    client.get(api + "state").raise_for_status()
    client.post(api + "next", json={"meeting_number": 1, "items": [], "topic": "일정 회의"}).raise_for_status()
    monkeypatch.setattr(jira, "configured", lambda: True)
    monkeypatch.setattr(jira, "create_meeting", lambda *args: {"key": "QA-123", "title": "일정 회의"})
    created = client.post(api + "jira/meetings", json={
        "title": "일정 회의", "date": "2026-11-29", "meeting_number": 2})
    created.raise_for_status()
    assert client.get(api + "rounds").json()[0]["jiraKey"] == "QA-123"


def test_new_round_requires_finishing_earlier_work(ledger, monkeypatch):
    ledger.get(api + "state").raise_for_status()
    ledger.post(api + "next", json={"meeting_number": 1, "items": ["하나"], "topic": "진행 회의"}).raise_for_status()
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    monkeypatch.setattr(meeting, "judge", lambda *a, **k: {"verdict": "clear", "calls_used": 1})
    ledger.post(api + "utterances", json={"meeting_number": 2, "text": "유지할 내용"}).raise_for_status()
    assert ledger.post(api + "next", json={"meeting_number": 2, "items": [], "topic": "다음 회의"}).status_code == 409
    assert ledger.get(api + "rounds").json()[0]["status"] == "live"


def test_one_jira_creation_during_concurrent_linking(isolated_db, monkeypatch):
    import jira
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    client = member_client("A", is_pm=True)
    client.get(api + "state").raise_for_status()
    client.post(api + "next", json={"meeting_number": 1, "items": [], "topic": "한 번만"}).raise_for_status()
    monkeypatch.setattr(jira, "configured", lambda: True)
    entered, release = Event(), Event()
    calls = []
    def create(*args):
        calls.append(args)
        entered.set()
        assert release.wait(3)
        return {"key": "QA-923"}
    monkeypatch.setattr(jira, "create_meeting", create)
    body = {"title": "한 번만", "date": "2026-11-29", "meeting_number": 2}
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(client.post, api + "jira/meetings", json=body)
        assert entered.wait(3)
        try:
            assert client.post(api + "jira/meetings", json=body).status_code == 409
        finally:
            release.set()
        first.result().raise_for_status()
    assert len(calls) == 1


def test_pending_analysis_blocks_summary_and_close_and_late_result_cannot_add_card(ledger, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from brain import summary
    ledger.get(api + "state").raise_for_status()
    ledger.post(api + "next", json={"meeting_number": 1, "items": [], "topic": "경합"}).raise_for_status()
    earlier = ledger.post(api + "end", json={"meeting_number": 2}).json()["export_url"]
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    entered, release = Event(), Event()
    def slow(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return dict(verdict="new_decision", old_quote="", new_quote="오직 하나", say="추가할까요?",
                    choices=[], calls_used=1, against="none")
    monkeypatch.setattr(meeting, "judge", slow)
    monkeypatch.setattr(summary, "chat", lambda *a, **k: {"summary": "확인", "tasks": []})
    with ThreadPoolExecutor() as pool:
        worker = pool.submit(ledger.post, api + "utterances", json={"meeting_number": 2, "text": "오직 하나"})
        assert entered.wait(3)
        try:
            preview = ledger.post(api + "end", json={"meeting_number": 2})
            assert preview.status_code == 409 and "분석" in preview.json()["detail"]
            close = ledger.post(api + "rounds/2/close", json={"export_id": earlier.split("/")[-1][:-4]})
            assert close.status_code == 409 and "분석" in close.json()["detail"]
            with meeting.database() as conn:
                conn.execute("UPDATE meeting_demo_analysis SET updated_at=now()-interval '3 minutes'")
            report = ledger.post(api + "end", json={"meeting_number": 2})
            report.raise_for_status()
            export_id = report.json()["export_url"].split("/")[-1][:-4]
            ledger.post(api + "rounds/2/close", json={"export_id": export_id}).raise_for_status()
        finally:
            release.set()
        assert worker.result().status_code == 409
    assert ledger.get(api + "state").json()["proposals"] == []


def test_restores_report_and_words_created_before_archive_existed(ledger, monkeypatch):
    from brain import summary
    ledger.get(api + "state").raise_for_status()
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    monkeypatch.setattr(meeting, "judge", lambda *a, **k: {"verdict": "clear", "calls_used": 1})
    monkeypatch.setattr(summary, "chat", lambda *a, **k: {"summary": "이전 버전 보고서", "tasks": []})
    ledger.post(api + "utterances", json={"text": "기존 발언"}).raise_for_status()
    ledger.post(api + "end", json={}).raise_for_status()
    # Pre-migration shape: only exports, analysis and the latest project counter existed.
    with meeting.database() as conn:
        conn.execute("UPDATE meeting_demo_projects SET meeting_number=2")
    latest, old = ledger.get(api + "rounds").json()
    assert not latest["summary"] and latest["status"] == "live"
    assert old["status"] == "done" and old["summary"] == "이전 버전 보고서"
    assert old["jiraRegistrationAvailable"] is False
    assert [m["text"] for m in old["chat"]] == ["기존 발언"]


def test_repeated_words_and_unanalyzed_utterances_keep_their_order_and_identity(ledger, monkeypatch):
    from uuid import uuid4
    from round_archive import summary_inputs
    ledger.get(api + "state").raise_for_status()
    monkeypatch.setenv("OPENAI_API_KEY", "fixture")
    calls = []
    def judge(*a, **k):
        calls.append(1)
        return {"verdict": "clear", "calls_used": 1}
    monkeypatch.setattr(meeting, "judge", judge)
    first, second, third = [str(uuid4()) for _ in range(3)]
    body = {"text": "지수: 확인했어요", "meeting_number": 1, "message_id": first, "speaker": "지수"}
    for key in (first, second, first):
        ledger.post(api + "utterances", json={**body, "message_id": key}).raise_for_status()
    assert len(calls) == 1
    monkeypatch.delenv("OPENAI_API_KEY")
    failed = {**body, "message_id": third, "text": "남겨둘 메모", "speaker": "직접 입력"}
    assert ledger.post(api + "utterances", json=failed).status_code == 503
    archived = ledger.get(api + "rounds").json()[0]["chat"]
    assert [(line["id"], line["speaker"], line["text"]) for line in archived] == [
        (first, "지수", "확인했어요"), (second, "지수", "확인했어요"), (third, "직접 입력", "남겨둘 메모")]
    with meeting.database() as conn:
        owner = conn.execute("SELECT owner_hash FROM meeting_demo_projects").fetchone()["owner_hash"]
        assert [u["text"] for u in summary_inputs(conn, owner, 1)[0]] == [body["text"], body["text"], failed["text"]]

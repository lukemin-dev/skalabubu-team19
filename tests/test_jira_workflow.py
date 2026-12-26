import jira
from member_helpers import member_client

ROOT = "/meeting/api/jira"
TASK = {"title": "연락망 갱신", "owner": "운영팀", "due": "2026-12-03", "evidence": "운영팀이 연락망을 갱신합니다."}


def pm(monkeypatch=None):
    client = member_client(is_pm=True)
    assert client.post("/meeting/api/session", json={"empty": True, "company": "A"}).status_code == 200
    if monkeypatch:
        from brain import summary
        monkeypatch.setattr(summary, "summarize", lambda *a, **k: {"summary": "연락망 갱신", "decisions": [], "tasks": [TASK]})
        report = client.post("/meeting/api/end", json={"meeting_number": 1}).json()
        export_id = report["export_url"].split("/")[-1].removesuffix(".csv")
        client.post("/meeting/api/rounds/1/close", json={"export_id": export_id}).raise_for_status()
    return client


def test_review_push_retry_and_reopen_in_own_ledger(isolated_db, monkeypatch):
    client = pm(monkeypatch)
    other = pm()
    calls = []
    receipt = {"tasks": [{"key": "QA-12", "title": TASK["title"]}], "epics": []}
    monkeypatch.setattr(jira, "configured", lambda: True)
    monkeypatch.setattr(jira, "push_tasks", lambda *a, **k: calls.append(1) or receipt)
    body = {"meeting_number": 1, "tasks": [TASK]}
    for _ in range(2):
        assert client.post(ROOT + "/push", json=body).json() == receipt
    assert calls == [1]
    assert client.get(ROOT + "/receipts/1").json()["result"] == receipt
    assert other.get(ROOT + "/receipts/1").json()["status"] == "unregistered"
    assert member_client("A").get(ROOT + "/receipts/1").status_code == 403
    updated = {**body, "tasks": [{**TASK, "due": "2026-12-04"}]}
    assert client.post(ROOT + "/push", json=updated).status_code == 409
    assert client.post(ROOT + "/push", json={**body, "meeting_number": 2}).status_code == 409
    assert calls == [1]


def test_partial_jira_error_does_not_duplicate_external_writes(isolated_db, monkeypatch):
    client = pm(monkeypatch)
    calls = []
    def partial(*args, **kwargs):
        calls.append(1)
        raise jira.JiraError("중간에 연결이 끊겼습니다.")
    monkeypatch.setattr(jira, "configured", lambda: True)
    monkeypatch.setattr(jira, "push_tasks", partial)
    body = {"meeting_number": 1, "tasks": [TASK]}
    assert client.post(ROOT + "/push", json=body).status_code == 502
    assert client.get(ROOT + "/receipts/1").json()["status"] == "check_jira"
    assert client.post(ROOT + "/push", json=body).status_code == 409
    assert calls == [1]


def test_parallel_registration_has_one_sender(isolated_db, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from fastapi.testclient import TestClient
    from main import app

    client = pm(monkeypatch)
    second = TestClient(app, base_url="https://testserver", cookies=client.cookies)
    sent, release = Event(), Event()
    calls = []

    def slow(*args, **kwargs):
        calls.append(1)
        sent.set()
        assert release.wait(5)
        return {"tasks": [{"key": "QA-13", "title": TASK["title"]}], "epics": []}

    monkeypatch.setattr(jira, "configured", lambda: True)
    monkeypatch.setattr(jira, "push_tasks", slow)
    body = {"meeting_number": 1, "tasks": [TASK]}
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, ROOT + "/push", json=body)
        try:
            assert sent.wait(5)
            assert second.get(ROOT + "/receipts/1").json()["status"] == "sending"
            assert second.post(ROOT + "/push", json=body).status_code == 409
        finally:
            release.set()
        assert first.result().status_code == 200
    assert calls == [1]
    assert second.get(ROOT + "/receipts/1").json()["result"]["tasks"][0]["key"] == "QA-13"

def test_only_final_tasks_can_be_registered(isolated_db, monkeypatch):
    monkeypatch.setattr(jira, "configured", lambda: True)
    sent = []
    monkeypatch.setattr(jira, "push_tasks", lambda *a, **k: sent.append(1) or {})
    body = {"meeting_number": 1, "tasks": [TASK]}
    assert pm().post(ROOT + "/push", json=body).status_code == 409
    stale = {**body, "tasks": [{**TASK, "due": "2026-12-01"}]}
    assert pm(monkeypatch).post(ROOT + "/push", json=stale).status_code == 409
    assert not sent

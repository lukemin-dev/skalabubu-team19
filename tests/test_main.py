from fastapi.testclient import TestClient

from main import app
from member_helpers import member_client

client = TestClient(app)


def test_healthz():
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_root():
    r = client.get("/")
    assert r.status_code == 200
    assert r.json()["team"] == "psh-19"


def test_team_pages_and_validation(isolated_db):
    member = member_client("A", is_pm=True)
    for path in ("/meeting/admin", "/meeting/ledger"):
        r = member.get(path)
        assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert client.get("/meeting/static/absent.js").status_code == 404
    bad = member.post("/meeting/api/agenda", json={"topic": "", "company": "A"})
    assert bad.status_code == 422 and isinstance(bad.json()["detail"], str)
    assert client.post("/meeting/api/end", json={}).status_code == 401


def test_meeting_summary_csv_and_agenda(isolated_db, monkeypatch):
    import main
    import meeting

    a, b = member_client("A"), member_client("B")
    for visitor, company in [(a, "A"), (b, "B")]:
        assert visitor.post("/meeting/api/session", json={"company": company}).status_code == 200
    assert a.post("/meeting/api/transcribe", content=b"bad", headers={"content-type": "audio/mpeg"}).status_code == 415
    monkeypatch.setattr(main.agenda, "chat", lambda *args, **kwargs: {
        "items": ["로그인 합의 확인", "지원 범위 결정", "담당자 지정"]})
    r = a.post("/meeting/api/agenda", json={"topic": "로그인"})
    assert r.status_code == 200 and len(r.json()["items"]) == 3
    items = ["로그인 확정"]
    assert a.put("/meeting/api/agenda", json={"items": items}).json() == {"items": items}
    for path, body in (("agenda", {"topic": " "}), ("utterances", {"text": " "})):
        assert a.post("/meeting/api/" + path, json=body).status_code == 422
    proposal, = a.post("/meeting/api/rehearsal", json={}).json()["proposals"]
    approval = {"id": proposal["id"], "action": "exception", "event": "고객 데모",
                "ends_at": "2099-12-02T12:00:00+09:00", "reason": "당일 행사"}
    assert a.post("/meeting/api/approve", json=approval).status_code == 200
    assert a.post("/meeting/api/wrong", json={"id": proposal["id"]}).status_code == 409
    end = a.post("/meeting/api/end", json={}).json()
    assert proposal["text"] in end["decisions"][0]["text"]
    assert "고객 데모 한정" in end["decisions"][0]["text"]
    spoken = "서버 없이도 근거를 확인"
    monkeypatch.setenv("OPENAI_API_KEY", "test-placeholder")
    monkeypatch.setattr(meeting, "judge", lambda *args, **kwargs: dict(
        verdict="clear", old_quote="", new_quote="", say="", choices=[], calls_used=1, against="none"))
    a.post("/meeting/api/utterances", json={"text": spoken}).raise_for_status()
    def summarize(utterances, approvals, *, api_key):
        return {"summary": "정리", "decisions": [], "tasks": [
            {"title": "=1+1", "owner": "담당, 1", "due": None, "evidence": spoken}]}
    monkeypatch.setattr(main.summary, "summarize", summarize)
    report = a.post("/meeting/api/end", json={})
    assert report.status_code == 200, report.text
    url = report.json()["export_url"]
    data = a.get(url)
    assert data.status_code == 200 and "'=1+1" in data.text and spoken in data.text
    assert b.get(url).status_code == 404
    assert a.post("/meeting/api/next", json={}).status_code == 200
    assert a.get(url).content == data.content


def test_database_status_unavailable_preserves_liveness(monkeypatch):
    from main import psycopg
    monkeypatch.delenv("DATABASE_URL", raising=False)
    for configured in (False, True):
        if configured:
            monkeypatch.setenv("DATABASE_URL", "unused")
            def offline(*args, **kwargs):
                raise psycopg.OperationalError("internal connection diagnostic")
            monkeypatch.setattr(psycopg, "connect", offline)
        result = TestClient(app, raise_server_exceptions=False).get("/db")
        assert result.status_code == 503
        assert isinstance(result.json()["detail"], str)
        assert "internal" not in result.text and "DATABASE_URL" not in result.text
        assert client.get("/healthz").status_code == 200

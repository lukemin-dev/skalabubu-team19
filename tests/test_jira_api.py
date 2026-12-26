from fastapi.testclient import TestClient

import pytest

import jira
import meeting
from member_helpers import member_client
import jira_api
from brain import Unavailable
from main import app

@pytest.fixture
def client(isolated_db):
    return member_client(is_pm=True)


def test_external_services_require_the_right_account(isolated_db, monkeypatch):
    monkeypatch.setattr(jira, "configured", lambda: True)
    visitor = TestClient(app)
    for actor, expected in [(visitor, 401), (member_client("A"), 403), (member_client("B"), 403)]:
        for path in ("status", "meetings"):
            assert actor.get("/meeting/api/jira/" + path).status_code == expected
        assert actor.post("/meeting/api/jira/meetings", json={"title": "회의", "date": "2026-11-30"}).status_code == expected
        assert actor.post("/meeting/api/jira/push", json={"tasks": [{"title":"확인"}]}).status_code == expected
    assert visitor.post("/meeting/api/teammate", json={"question":"누가 할까?"}).status_code == 401


def test_status_when_not_configured(client, monkeypatch):
    monkeypatch.delenv("JIRA_API_TOKEN", raising=False)
    assert client.get("/meeting/api/jira/status").json()["connected"] is False
    assert client.get("/meeting/api/jira/meetings").status_code == 503


def test_add_meeting_validates_input(client, monkeypatch):
    monkeypatch.setattr(jira, "configured", lambda: True)
    assert client.post("/meeting/api/jira/meetings", json={"title": " ", "date": "2026-11-30"}).status_code == 422
    assert client.post("/meeting/api/jira/meetings", json={"title": "회의", "date": "내일"}).status_code == 422
    assert client.post("/meeting/api/jira/meetings",
                       json={"title": "회의", "date": "2026-11-30", "time": "25시"}).status_code == 422


def test_jira_error_becomes_502(client, monkeypatch):
    monkeypatch.setattr(jira, "configured", lambda: True)

    def broken(*args, **kwargs):
        raise jira.JiraError("Jira 인증에 실패했습니다. 토큰을 확인해 주세요.")
    monkeypatch.setattr(jira, "list_meetings", broken)
    r = client.get("/meeting/api/jira/meetings")
    assert r.status_code == 502 and r.json()["detail"].startswith("Jira 인증")


def test_add_and_push_pass_through(client, monkeypatch):
    monkeypatch.setattr(jira, "configured", lambda: True)
    monkeypatch.setattr(jira, "create_meeting", lambda t, d, h="": {"key": "MEET-1", "title": t, "date": d, "time": h})
    r = client.post("/meeting/api/jira/meetings", json={"title": "디자인 회의", "date": "2026-11-30", "time": "14:00"})
    assert r.status_code == 200 and r.json()["key"] == "MEET-1"
    seen = {}
    monkeypatch.setattr(jira, "push_tasks", lambda tasks, meeting_key="", epic_key="": seen.update(n=len(tasks), k=meeting_key, e=epic_key) or {"epics": [], "tasks": []})
    task = {"title": "로그인 점검", "owner": "김하늘", "due": "", "evidence": "그거 해 줘", "epic": "로그인"}
    assert client.post("/meeting/api/jira/push", json={"tasks": [task], "meeting_key": "MEET-1", "epic_key": "MEET-9"}).status_code == 200
    assert seen == {"n": 1, "k": "MEET-1", "e": "MEET-9"}
    assert client.post("/meeting/api/jira/push", json={"tasks": [task], "epic_key": "bad key"}).status_code == 422
    assert client.post("/meeting/api/jira/push", json={"tasks": []}).status_code == 422


def test_teammate(isolated_db, monkeypatch):
    client = member_client()
    assert client.post("/meeting/api/session", json={"company": "A", "empty": True}).status_code == 200
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setattr(jira_api.teammate, "reply", lambda q, agenda, recent, api_key: {"reply": "좋아요", "next": "담당 정하기"})
    body = {"question": "다음엔 뭐 할까?", "agenda": ["로그인"], "recent": ["카카오만 하죠"]}
    assert client.post("/meeting/api/teammate", json=body).json() == {"reply": "좋아요", "next": "담당 정하기"}
    assert client.post("/meeting/api/teammate", json={**body, "question": " "}).status_code == 422

    def down(*a, **k):
        raise Unavailable("x")
    monkeypatch.setattr(jira_api.teammate, "reply", down)
    assert client.post("/meeting/api/teammate", json=body).status_code == 503
    monkeypatch.delenv("OPENAI_API_KEY")
    assert client.post("/meeting/api/teammate", json=body).status_code == 503


def test_teammate_keeps_counting_after_300_calls(isolated_db, monkeypatch):
    client = member_client()
    assert client.post("/meeting/api/session", json={"company": "A", "empty": True}).status_code == 200
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setattr(jira_api.teammate, "reply", lambda *args, **kwargs: {"reply": "확인했어요", "next": ""})
    monkeypatch.setattr(meeting, "GLOBAL_CALL_BUDGET", 301)
    with meeting.database() as conn:
        conn.execute("UPDATE meeting_demo_projects SET calls_reserved=300")
        conn.execute("UPDATE meeting_demo_call_budget SET calls_reserved=300")

    body = {"question": "다음엔 뭘 할까?"}
    assert client.post("/meeting/api/teammate", json=body).status_code == 200
    blocked = client.post("/meeting/api/teammate", json=body)
    assert blocked.status_code == 429 and "전체" in blocked.json()["detail"]
    with meeting.database() as conn:
        assert conn.execute("SELECT calls_reserved FROM meeting_demo_projects").fetchone()["calls_reserved"] == 301
        assert conn.execute("SELECT calls_reserved FROM meeting_demo_call_budget").fetchone()["calls_reserved"] == 301


def test_loop_requires_login():
    r = TestClient(app).post("/meeting/api/loop", json={"recent": ["a"]}, headers={"Origin": "http://testserver"})
    assert r.status_code == 401  # 로그인 없이 AI를 부를 수 없다


def test_loop(isolated_db, monkeypatch):
    client = member_client()
    assert client.post("/meeting/api/session", json={"company": "A", "empty": True}).status_code == 200
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    seen = {}

    def fake(agenda, recent, api_key):
        seen.update(agenda=agenda, recent=recent)
        return {"looping": True, "say": "같은 이야기가 세 번째예요. 지금 정할까요?", "options": ["구글 먼저", "네이버 먼저"]}
    monkeypatch.setattr(jira_api.teammate, "loop_check", fake)
    body = {"agenda": ["순서 ", " "], "recent": ["구글 먼저 하죠", "네이버 먼저요", "그래도 구글이요", "네이버 먼저요"]}
    r = client.post("/meeting/api/loop", json=body)
    assert r.status_code == 200 and r.json()["options"] == ["구글 먼저", "네이버 먼저"]
    assert seen["agenda"] == ["순서"] and len(seen["recent"]) == 4
    monkeypatch.delenv("OPENAI_API_KEY")
    assert client.post("/meeting/api/loop", json={"recent": ["구글", "네이버", "구글"]}).json() == {
        "looping": False, "say": "", "options": []}
    assert client.post("/meeting/api/loop", json={"recent": []}).status_code == 422


def test_loop_check_drops_one_option(monkeypatch):
    from brain import teammate
    monkeypatch.setattr(teammate, "chat", lambda *a, **k: {"looping": True, "say": "정할까요?", "options": ["구글 먼저"]})
    assert teammate.loop_check([], ["a"], api_key="x") == {"looping": False, "say": "", "options": []}


def test_criteria_lookup_needs_login_but_no_model_budget(isolated_db, monkeypatch):
    client = member_client()
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(jira_api.meeting, "reserve_calls", lambda *args: pytest.fail("no model call"))
    r = client.post("/meeting/api/teammate", json={"question": "언제 반복이라고 판단해요?"})
    assert r.status_code == 200 and "두 대안" in r.json()["reply"]

"""화면이 제공한 시작 결정은 로그인한 회원의 새 장부에만 적용된다."""
from fastapi.testclient import TestClient

import meeting
from main import app
from member_helpers import member_client
from test_meeting_ledger import api, ledger  # noqa: F401


def test_signed_out_browser_cannot_start_a_ledger():
    response = TestClient(app).post(api + "session", json={"company": "A", "decision": "시작 결정"})
    assert response.status_code == 401


def test_too_long_decision_is_rejected_before_the_database():
    response = TestClient(app).post(api + "session", json={"company": "A", "decision": "가" * 301})
    assert response.status_code == 422 and isinstance(response.json()["detail"], str)


def test_first_start_uses_screen_decision_and_another_start_preserves_it(ledger):  # noqa: F811
    shown = "키네틱(흔들어 충전) 배터리와 고무 버튼을 쓰고, LCD 화면은 넣지 않는다."
    started = ledger.post(api + "session", json={"company": "A", "decision": "  " + shown + " "})
    started.raise_for_status()
    assert started.json()["decisions"] == [shown]
    assert ledger.post(api + "session", json={"company": "A", "decision": "다른 시작 문장"}).json() == started.json()
    assert ledger.post(api + "session", json={"company": "A", "empty": True}).json() == started.json()
    assert ledger.post(api + "session", json={"company": "B", "decision": shown}).status_code == 403
    other = member_client("B")
    assert other.post(api + "session", json={"company": "B", "decision": "   "}).json()["decision"] == meeting.SEED["B"]


def test_empty_start_ignores_the_screen_decision_and_missing_uses_default(isolated_db):
    private = member_client()
    assert private.post(api + "session", json={"company": "A", "empty": True, "decision": "예시"}).json()["decisions"] == []
    another = member_client()
    assert another.post(api + "session", json={"company": "A"}).json()["decisions"] == [meeting.SEED["A"]]

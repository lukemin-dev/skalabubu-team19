import json

import pytest

import jira


class FakeJira:
    """Jira 서버 흉내. routes: (method, path 앞부분) → (status, 응답 dict). sent: 받은 요청."""
    routes = {}
    sent = []
    made = 0

    def __init__(self, host, timeout=None):
        self.host = host

    def request(self, method, path, body=None, headers=None):
        FakeJira.sent.append({"method": method, "path": path, "body": json.loads(body) if body else None,
                              "headers": headers})
        self.reply = next((v for (m, p), v in FakeJira.routes.items() if m == method and path.startswith(p)),
                          (404, {"errorMessages": ["없음"]}))

    def getresponse(self):
        status, data = self.reply
        if data is None:  # 만든 이슈마다 MEET-1, MEET-2 …
            FakeJira.made += 1
            data = {"key": f"MEET-{FakeJira.made}"}
        return type("R", (), {"status": status, "read": lambda self, n=None: json.dumps(data).encode()})()

    def close(self):
        pass


@pytest.fixture
def fake(monkeypatch):
    for name, value in {"JIRA_BASE_URL": "https://x.atlassian.net", "JIRA_EMAIL": "a@b.c",
                        "JIRA_API_TOKEN": "t", "JIRA_PROJECT_KEY": "MEET"}.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(jira.http.client, "HTTPSConnection", FakeJira)
    FakeJira.routes, FakeJira.sent, FakeJira.made = {}, [], 0
    return FakeJira


def test_list_meetings_reads_label_and_time(fake):
    fake.routes[("POST", "/rest/api/3/search/jql")] = (200, {"issues": [
        {"key": "MEET-3", "fields": {"summary": "[14:00] 디자인 회의", "duedate": "2026-11-30",
                                     "status": {"name": "할 일"},
                                     "parent": {"key": "MEET-1", "fields": {"summary": "로그인"}},
                                     "description": {"type": "doc", "version": 1, "content": [
                                         {"type": "paragraph", "content": [{"type": "text", "text": "오늘 정할 것"}]},
                                         {"type": "paragraph", "content": [{"type": "text", "text": "- 로그인 수단 확정"}]}]}}},
        {"key": "MEET-4", "fields": {"summary": "날짜 없는 회의", "duedate": None, "status": {"name": "완료"}}}]})
    meetings = jira.list_meetings()
    assert meetings[0] == {"key": "MEET-3", "title": "디자인 회의", "date": "2026-11-30", "time": "14:00",
                           "url": "https://x.atlassian.net/browse/MEET-3", "status": "할 일",
                           "epic_key": "MEET-1", "epic_name": "로그인", "agenda": ["로그인 수단 확정"]}
    assert meetings[1]["date"] == "" and meetings[1]["time"] == "" and meetings[1]["epic_key"] == ""
    jql = fake.sent[0]["body"]["jql"]
    assert "labels = meeting" in jql and 'project = "MEET"' in jql
    assert fake.sent[0]["headers"]["Authorization"].startswith("Basic ")


def test_create_meeting_sends_label_and_due(fake):
    fake.routes[("POST", "/rest/api/3/issue")] = (201, {"key": "MEET-9"})
    made = jira.create_meeting("디자인 회의", "2026-11-30", "14:00")
    fields = fake.sent[0]["body"]["fields"]
    assert fields["labels"] == ["meeting"] and fields["duedate"] == "2026-11-30"
    assert fields["summary"] == "[14:00] 디자인 회의" and fields["issuetype"] == {"name": "Task"}
    assert fields["project"] == {"key": "MEET"}
    assert made == {"key": "MEET-9", "title": "디자인 회의", "date": "2026-11-30", "time": "14:00",
                    "url": "https://x.atlassian.net/browse/MEET-9", "status": "",
                    "epic_key": "", "epic_name": "", "agenda": []}


def test_auth_failure_is_friendly(fake):
    fake.routes[("POST", "/rest/api/3/search/jql")] = (401, {"errorMessages": ["Unauthorized"]})
    with pytest.raises(jira.JiraError, match="Jira 인증에 실패했습니다"):
        jira.list_meetings()


def test_not_configured(monkeypatch):
    monkeypatch.delenv("JIRA_API_TOKEN", raising=False)
    assert jira.configured() is False
    with pytest.raises(jira.JiraError):
        jira.list_meetings()


def issue_counter(fake):
    fake.routes[("POST", "/rest/api/3/issue")] = (201, None)


def created(fake):
    return [s["body"]["fields"] for s in fake.sent if s["path"] == "/rest/api/3/issue"]


def test_push_groups_by_epic_once(fake):
    issue_counter(fake)
    fake.routes[("GET", "/rest/api/3/user/assignable/search")] = (200, [])
    result = jira.push_tasks([
        {"title": "로그인 점검", "owner": "", "due": "", "evidence": "a", "epic": "로그인"},
        {"title": "데모 화면", "owner": "", "due": "", "evidence": "b", "epic": "로그인"},
        {"title": "회의록 공유", "owner": "", "due": "", "evidence": "c", "epic": ""}], meeting_key="MEET-9")
    kinds = [f["issuetype"]["name"] for f in created(fake)]
    assert kinds == ["Epic", "Task", "Task", "Epic", "Task"]
    assert [t["epic"] for t in result["tasks"]] == ["로그인", "로그인", jira.DEFAULT_EPIC]
    assert created(fake)[1]["parent"] == created(fake)[2]["parent"] == {"key": "MEET-1"}
    assert [e["name"] for e in result["epics"]] == ["로그인", jira.DEFAULT_EPIC]


def test_push_assigns_found_user_and_skips_missing(fake):
    issue_counter(fake)
    fake.routes[("GET", "/rest/api/3/user/assignable/search?project=MEET&query=%EA%B9%80%ED%95%98%EB%8A%98")] = (
        200, [{"accountId": "acc-1", "accountType": "atlassian", "active": True}])
    fake.routes[("GET", "/rest/api/3/user/assignable/search")] = (200, [])
    result = jira.push_tasks([
        {"title": "A", "owner": "김하늘", "due": "", "evidence": "", "epic": "E"},
        {"title": "B", "owner": "없는사람", "due": "", "evidence": "", "epic": "E"}])
    tasks = [f for f in created(fake) if f["issuetype"]["name"] == "Task"]
    assert tasks[0]["assignee"] == {"accountId": "acc-1"} and "assignee" not in tasks[1]
    assert [t["assigned"] for t in result["tasks"]] == [True, False]
    # 담당은 Jira 멤버든 아니든 보드 카드에서 보이게 제목 앞에 붙인다
    assert tasks[0]["summary"] == "[김하늘] A" and tasks[1]["summary"] == "[없는사람] B"


def test_push_due_to_date(fake):
    issue_counter(fake)
    fake.routes[("GET", "/rest/api/3/user/assignable/search")] = (200, [])
    jira.push_tasks([{"title": "A", "owner": "", "due": "2026-12-02", "evidence": "", "epic": "E"},
                     {"title": "B", "owner": "", "due": "금요일", "evidence": "", "epic": "E"},
                     {"title": "C", "owner": "", "due": "12/01", "evidence": "", "epic": "E"}])
    tasks = [f for f in created(fake) if f["issuetype"]["name"] == "Task"]
    assert tasks[0]["duedate"] == "2026-12-02" and "duedate" not in tasks[1]
    assert tasks[2]["duedate"].endswith("-12-01")
    texts = [c["content"][0]["text"] for c in tasks[1]["description"]["content"]]
    assert "기한: 금요일" in texts


@pytest.mark.parametrize("text, expected", [
    ("2026-12-02", "2026-12-02"), ("12/01", "2026-12-01"), ("12/1(화)", "2026-12-01"),
    ("12월 3일", "2026-12-03"), ("1/5", "2027-01-05"), ("11/20", "2026-11-20"),
    ("내일", "2026-11-30"), ("모레까지", "2026-12-01"), ("오늘 중", "2026-11-29"),
    ("2026-12-02까지", "2026-12-02"), ("3일 후까지", "2026-12-02"),
    ("다음 주 화요일까지", "2026-12-01"), ("12월 3일 오후 3시까지", "2026-12-03"), ("금요일", None), ("13/40", None), ("", None)])
def test_due_date(text, expected):
    from datetime import date
    assert jira.due_date(text, today=date(2026, 11, 29)) == expected


def test_push_into_meeting_epic_with_steps(fake):
    # 가짜 서버는 앞부분이 맞는 첫 길을 고르므로 더 긴 길(bulk)을 먼저 적는다
    fake.routes[("POST", "/rest/api/3/issue/bulk")] = (201, {"issues": [{"key": "MEET-31"}, {"key": "MEET-32"}]})
    issue_counter(fake)
    fake.routes[("GET", "/rest/api/3/issue/MEET-1")] = (200, {"fields": {"summary": "사용자는 로그인할 수 있다"}})
    fake.routes[("GET", "/rest/api/3/user/assignable/search")] = (200, [])
    result = jira.push_tasks([{"title": "카카오 로그인 연동", "owner": "", "due": "", "evidence": "", "epic": "딴 이름",
                               "role": "BE", "steps": ["앱 등록", "키 발급"]}], meeting_key="MEET-2", epic_key="MEET-1")
    tasks = created(fake)
    assert [f["issuetype"]["name"] for f in tasks] == ["Task"]  # 새 에픽을 만들지 않는다
    assert tasks[0]["parent"] == {"key": "MEET-1"} and tasks[0]["summary"] == "[BE] 카카오 로그인 연동"
    assert "be" in tasks[0]["labels"]
    bulk = next(s["body"] for s in fake.sent if s["path"] == "/rest/api/3/issue/bulk")["issueUpdates"]
    assert [u["fields"]["summary"] for u in bulk] == ["앱 등록", "키 발급"]
    assert all(u["fields"]["parent"] == {"key": "MEET-1"} for u in bulk)  # 첫 작업 번호(issue_counter)
    assert all(u["fields"]["issuetype"] == {"name": "Subtask"} for u in bulk)
    assert result["epics"] == [{"name": "사용자는 로그인할 수 있다", "key": "MEET-1", "url": "https://x.atlassian.net/browse/MEET-1"}]
    assert [s["key"] for s in result["tasks"][0]["steps"]] == ["MEET-31", "MEET-32"]


def test_push_story_tasks_as_subtasks_with_schedule(fake):
    fake.routes[("GET", "/rest/api/3/issue/MEET-1")] = (200, {"fields": {"summary": "로그인"}})
    issue_counter(fake)
    fake.routes[("GET", "/rest/api/3/user/assignable/search")] = (200, [])
    fake.routes[("GET", "/rest/api/3/field")] = (200, [{"id": "customfield_10015", "name": "Start date"}])
    fake.routes[("PUT", "/rest/api/3/issue/")] = (204, None)
    story = "사용자는 카카오 계정으로 로그인할 수 있다"
    result = jira.push_tasks([
        {"title": "카카오 연동", "owner": "박서연", "due": "12/05", "evidence": "", "role": "BE", "story": story, "steps": ["앱 등록", "키 발급"]},
        {"title": "카카오 버튼", "owner": "김도윤", "due": "12/04", "evidence": "", "role": "FE", "story": story, "steps": []}],
        meeting_key="MEET-2", epic_key="MEET-1")
    made = created(fake)
    assert [f["issuetype"]["name"] for f in made] == ["Task", "Subtask", "Subtask"]  # 스토리 1 + 태스크 2
    assert made[0]["summary"] == story and made[0]["parent"] == {"key": "MEET-1"}
    assert made[1]["parent"] == {"key": "MEET-1"} and made[1]["summary"] == "[박서연] 카카오 연동"  # 첫 번호가 스토리
    assert "be" in made[1]["labels"]
    texts = [c["content"][0]["text"] for c in made[1]["description"]["content"]]
    assert "1. 앱 등록" in texts and "2. 키 발급" in texts
    put = next(s for s in fake.sent if s["method"] == "PUT")
    assert put["body"]["fields"]["duedate"].endswith("-12-05") and "customfield_10015" in put["body"]["fields"]
    assert result["stories"][0]["title"] == story and len(result["stories"][0]["tasks"]) == 2

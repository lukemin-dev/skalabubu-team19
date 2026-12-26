"""Jira Cloud 연결. 회의 = `meeting` 라벨 붙은 Task, 회의 날짜 = duedate, 시작 시각은 제목 앞 [HH:MM].

Jira가 회의 목록의 원본이다. 웹에서 추가하면 Jira에 만들고, 목록은 Jira에서 읽는다.
환경 변수 JIRA_BASE_URL, JIRA_EMAIL, JIRA_API_TOKEN, JIRA_PROJECT_KEY. 토큰은 어디에도 남기지 않는다.
"""
import base64
import http.client
import json
import os
import re
from datetime import date
from urllib.parse import quote, urlparse

from brain.dates import due_date

ENV = ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN", "JIRA_PROJECT_KEY")
TIMED = re.compile(r"^\[(\d{1,2}:\d{2})\]\s*")
DEFAULT_EPIC = "회의 후속 작업"


class JiraError(Exception):
    """사용자에게 그대로 보여 줄 한국어 안내."""


def configured():
    return all(os.getenv(name) for name in ENV)


def base_url():
    return os.getenv("JIRA_BASE_URL", "").rstrip("/")


def project_key():
    return os.getenv("JIRA_PROJECT_KEY", "")


def browse_url(key):
    return f"{base_url()}/browse/{key}"


def request(method, path, body=None):
    if not configured():
        raise JiraError("Jira가 연결되지 않았습니다. 환경 변수를 확인해 주세요.")
    host = urlparse(base_url()).netloc
    auth = base64.b64encode(f"{os.getenv('JIRA_EMAIL')}:{os.getenv('JIRA_API_TOKEN')}".encode()).decode()
    server = http.client.HTTPSConnection(host, timeout=15)
    try:
        server.request(method, path, body=json.dumps(body).encode() if body is not None else None,
                       headers={"Authorization": "Basic " + auth, "Accept": "application/json",
                                "Content-Type": "application/json"})
        response = server.getresponse()
        raw = response.read(1_000_000)
    except (OSError, http.client.HTTPException) as error:
        raise JiraError("Jira에 접속할 수 없습니다.") from error
    finally:
        server.close()
    if response.status in (401, 403):
        raise JiraError("Jira 인증에 실패했습니다. 토큰을 확인해 주세요.")
    if response.status >= 400:
        print("jira error", response.status, raw[:600])  # 원인은 서버 로그에만 남긴다
        raise JiraError(f"Jira가 요청을 받지 않았습니다 (HTTP {response.status}).")
    return json.loads(raw) if raw else {}


def paragraph(text):
    """Jira 설명 칸은 ADF(문서 형식)만 받는다. 줄마다 한 문단."""
    lines = [line for line in str(text).splitlines() if line.strip()] or [" "]
    return {"type": "doc", "version": 1,
            "content": [{"type": "paragraph", "content": [{"type": "text", "text": line}]} for line in lines]}


def adf_lines(doc):
    """ADF 설명을 문단(목록 항목 포함)별 글 한 줄로 편다."""
    lines = []

    def walk(node):
        if node.get("type") in ("paragraph", "heading"):
            text = "".join(c.get("text", "") for c in node.get("content", []) if c.get("type") == "text").strip()
            if text:
                lines.append(text)
            return
        for child in node.get("content", []) or []:
            walk(child)
    if isinstance(doc, dict):
        walk(doc)
    return lines


def as_meeting(key, summary, due, status="", parent=None, description=None):
    """회의 일감 → 화면의 회의. 상위 에픽이 있으면 같이 주고, 설명의 '- ' 줄은 안건으로 읽는다."""
    timed = TIMED.match(summary or "")
    parent = parent or {}
    agenda = [line[2:].strip() for line in adf_lines(description) if line.startswith("- ")][:12]
    return {"key": key, "title": TIMED.sub("", summary or ""), "date": due or "",
            "time": timed.group(1) if timed else "", "url": browse_url(key), "status": status,
            "epic_key": parent.get("key", ""), "epic_name": (parent.get("fields") or {}).get("summary", ""),
            "agenda": agenda}


def list_meetings():
    jql = f'project = "{project_key()}" AND labels = meeting ORDER BY duedate ASC'
    found = request("POST", "/rest/api/3/search/jql",
                    {"jql": jql, "fields": ["summary", "duedate", "status", "parent", "description"], "maxResults": 100})
    return [as_meeting(i["key"], i["fields"].get("summary"), i["fields"].get("duedate"),
                       (i["fields"].get("status") or {}).get("name", ""), i["fields"].get("parent"),
                       i["fields"].get("description")) for i in found.get("issues", [])]


def create_issue(fields):
    return request("POST", "/rest/api/3/issue", {"fields": {"project": {"key": project_key()}, **fields}})["key"]


def create_meeting(title, date, time=""):
    summary = f"[{time}] {title}" if time else title
    key = create_issue({"issuetype": {"name": "Task"}, "summary": summary, "labels": ["meeting"],
                        "duedate": date, "description": paragraph(f"회의 결정 장부에서 만든 회의입니다.\n날짜: {date} {time}")})
    return as_meeting(key, summary, date)


def find_account(name):
    if not name.strip():
        return None
    # 프로젝트에 배정할 수 없는 사람을 넣으면 Jira가 업무 만들기를 통째로 거절한다
    users = request("GET", f"/rest/api/3/user/assignable/search?project={quote(project_key())}&query={quote(name.strip())}")
    people = [u for u in users if u.get("accountType") == "atlassian" and u.get("active", True)]
    return people[0]["accountId"] if people else None


ROLE_NAMES = {"BE": "BE", "FE": "FE", "PM": "PM"}


def create_steps(task_key, steps):
    """세부 단계를 하위 작업으로 한 번에 만든다."""
    if not steps:
        return []
    updates = [{"fields": {"project": {"key": project_key()}, "issuetype": {"name": "Subtask"},
                           "parent": {"key": task_key}, "summary": step[:250]}} for step in steps]
    made = request("POST", "/rest/api/3/issue/bulk", {"issueUpdates": updates}).get("issues", [])
    return [{"key": m["key"], "title": s, "url": browse_url(m["key"])} for m, s in zip(made, steps)]


def push_tasks(tasks, meeting_key="", epic_key=""):
    """할 일을 에픽 아래 작업으로, 세부 단계를 그 아래 하위 작업으로 만든다.

    epic_key가 있으면(회의가 Jira 에픽 아래에 있으면) 모든 일을 그 에픽에 붙이고 새 에픽을 만들지 않는다.
    없으면 할 일의 에픽 이름마다 에픽을 한 번씩 만든다.
    """
    epics, made, stories = {}, [], {}
    accounts = {}
    fixed = ""
    if epic_key:
        fixed = request("GET", f"/rest/api/3/issue/{quote(epic_key)}?fields=summary")["fields"]["summary"]
        epics[fixed] = epic_key
    for task in tasks:
        epic = fixed or (task.get("epic") or "").strip() or DEFAULT_EPIC
        if epic not in epics:
            epics[epic] = create_issue({"issuetype": {"name": "Epic"}, "summary": epic,
                                        "description": paragraph(f"회의 {meeting_key}에서 나온 작업 묶음")})
        owner = (task.get("owner") or "").strip()
        if owner not in accounts:
            accounts[owner] = find_account(owner)
        due = (task.get("due") or "").strip()
        due_iso = due_date(due)
        notes = [f"근거 발언: {task.get('evidence') or ''}", f"담당: {owner or '미정'}"]
        if meeting_key:
            notes.append(f"회의: {meeting_key}")
        if due and not due_iso:
            notes.append(f"기한: {due}")
        role = ROLE_NAMES.get(task.get("role") or "", "")
        # 보드 카드에서 누구 일인지 바로 보이게 담당을 제목 앞에 붙인다(Jira 멤버가 아니어도). 역할은 라벨로
        summary = f"[{owner}] {task['title']}" if owner else f"[{role}] {task['title']}" if role else task["title"]
        labels = ["from-meeting"] + ([role.lower()] if role else [])
        steps = [str(s).strip() for s in (task.get("steps") or []) if str(s).strip()]
        story = (task.get("story") or "").strip()
        if story:
            # 스토리가 있으면 에픽 → 스토리(작업) → 태스크(하위 작업). 세부 단계는 태스크 설명의 번호 목록이 된다.
            if story not in stories:
                stories[story] = {"key": create_issue({"issuetype": {"name": "Task"}, "summary": story,
                                                       "parent": {"key": epics[epic]}, "labels": ["from-meeting", "story"],
                                                       "description": paragraph(f"회의 {meeting_key}에서 정한 사용자 이야기")}),
                                  "dues": [], "tasks": []}
            notes += [f"{i}. {s}" for i, s in enumerate(steps, 1)]
            fields = {"issuetype": {"name": "Subtask"}, "summary": summary, "parent": {"key": stories[story]["key"]},
                      "labels": labels, "description": paragraph("\n".join(notes))}
        else:
            fields = {"issuetype": {"name": "Task"}, "summary": summary, "parent": {"key": epics[epic]},
                      "labels": labels, "description": paragraph("\n".join(notes))}
        if due_iso:
            fields["duedate"] = due_iso
        if accounts[owner]:
            fields["assignee"] = {"accountId": accounts[owner]}
        key = create_issue(fields)
        row = {"title": task["title"], "key": key, "url": browse_url(key), "epic": epic, "role": role, "story": story,
               "owner": owner, "assigned": bool(accounts[owner]), "due": due_iso or due,
               "steps": [] if story else create_steps(key, steps)}
        made.append(row)
        if story:
            stories[story]["tasks"].append(row)
            stories[story]["dues"] += [due_iso] if due_iso else []
    schedule_stories(stories)
    return {"epics": [{"name": n, "key": k, "url": browse_url(k)} for n, k in epics.items()], "tasks": made,
            "stories": [{"title": t, "key": s["key"], "url": browse_url(s["key"]), "due": max(s["dues"], default=""),
                         "tasks": s["tasks"]} for t, s in stories.items()]}


def start_date_field():
    """팀 관리형 프로젝트의 '시작 날짜' 칸 id. 없으면 빈 문자열."""
    for field in request("GET", "/rest/api/3/field"):
        if field.get("name") in ("Start date", "시작 날짜", "시작일"):
            return field["id"]
    return ""


def schedule_stories(stories):
    """스토리마다 오늘부터 태스크 중 가장 늦은 기한까지를 일정으로 넣는다. Jira 타임라인에 막대로 보인다."""
    dated = {t: s for t, s in stories.items() if s["dues"]}
    if not dated:
        return
    start = start_date_field()
    today = date.today().isoformat()
    for s in dated.values():
        fields = {"duedate": max(s["dues"])}
        if start:
            fields[start] = min(today, max(s["dues"]))
        request("PUT", f"/rest/api/3/issue/{s['key']}", {"fields": fields})

"""Jira 회의 연동과 AI 팀원 API. 회의 목록의 원본은 Jira다."""
import hashlib
import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field
from psycopg.types.json import Jsonb

import jira
from openai_retry import live_request_budget
import meeting
from admin import require_pm
from brain import Unavailable, interventions, teammate

router = APIRouter(prefix="/meeting/api", dependencies=[Depends(meeting.same_origin_json), Depends(meeting.no_store)])


class NewMeeting(meeting.Payload):
    meeting_number: meeting.MeetingNumber | None = None
    title: str = Field(min_length=1, max_length=200, pattern=r"\S")
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    time: str = Field(default="", pattern=r"^$|^([01]?\d|2[0-3]):[0-5]\d$")


class Task(meeting.Payload):
    title: str = Field(min_length=1, max_length=250)
    owner: str = Field(default="", max_length=100)
    due: str = Field(default="", max_length=100)
    evidence: str = Field(default="", max_length=2000)
    epic: str = Field(default="", max_length=200)
    role: str = Field(default="", max_length=10)
    story: str = Field(default="", max_length=250)  # 이 일이 이루는 사용자 이야기. 있으면 스토리 아래 태스크가 된다
    steps: list[Annotated[str, Field(max_length=250)]] = Field(default=[], max_length=8)  # 하위 작업으로 만들 세부 단계


class Push(meeting.Payload):
    meeting_number: int | None = Field(default=None, ge=1)
    tasks: list[Task] = Field(min_length=1, max_length=50)
    meeting_key: str = Field(default="", max_length=40)
    epic_key: str = Field(default="", max_length=40, pattern=r"^$|^[A-Z][A-Z0-9]+-\d+$")  # 회의가 걸린 Jira 에픽


class Ask(meeting.Payload):
    question: str = Field(min_length=1, max_length=500, pattern=r"\S")
    agenda: list[str] = Field(default=[], max_length=12)
    recent: list[str] = Field(default=[], max_length=40)


class Loop(meeting.Payload):
    agenda: list[str] = Field(default=[], max_length=12)
    recent: list[str] = Field(min_length=1, max_length=40)


def connected(_=Depends(require_pm)):
    if not jira.configured():
        raise HTTPException(503, "Jira가 연결되지 않았습니다.")


def call(work):
    try:
        return work()
    except jira.JiraError as error:
        raise HTTPException(502, str(error)) from None


@router.get("/jira/status", dependencies=[Depends(require_pm)])
def status():
    return {"connected": jira.configured(), "project": jira.project_key(), "site": jira.base_url()}


@router.get("/jira/meetings", dependencies=[Depends(connected)])
def meetings():
    return {"meetings": call(jira.list_meetings)}


@router.post("/jira/meetings", dependencies=[Depends(connected)])
def add_meeting(body: NewMeeting, request: Request):
    if body.meeting_number is None:
        return call(lambda: jira.create_meeting(body.title.strip(), body.date, body.time))
    owner = meeting.owner_hash(request)
    with meeting.database() as conn:
        claimed = conn.execute("""
            UPDATE meeting_rounds SET jira_link_pending=true WHERE owner_hash=%s AND meeting_number=%s
                AND jira_key='' AND NOT jira_link_pending RETURNING 1
        """, (owner, body.meeting_number)).fetchone()
        if not claimed:
            raise HTTPException(409, "연결할 회의를 다시 확인해 주세요.")
    # A timeout may follow a successful Jira write. Preserve the claim for a manual check.
    issue = call(lambda: jira.create_meeting(body.title.strip(), body.date, body.time))
    with meeting.database() as conn:
        conn.execute("""UPDATE meeting_rounds SET jira_key=%s, jira_link_pending=false WHERE owner_hash=%s AND meeting_number=%s""",
                     (issue["key"], owner, body.meeting_number))
    return issue


@router.post("/jira/push", dependencies=[Depends(connected)])
def push(body: Push, request: Request):
    def send():
        return jira.push_tasks([t.model_dump() for t in body.tasks], meeting_key=body.meeting_key,
                               epic_key=body.epic_key)

    if body.meeting_number is None:  # Older clients do not send the ledger round.
        return call(send)
    owner = meeting.owner_hash(request)
    key = (owner, body.meeting_number)
    fingerprint = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
    with meeting.database() as conn:
        finalized = conn.execute("""
            SELECT e.report FROM meeting_rounds r JOIN meeting_demo_exports e
              ON e.id=r.export_id AND e.owner_hash=r.owner_hash
            WHERE r.owner_hash=%s AND r.meeting_number=%s
        """, key).fetchone()
        if not finalized:
            raise HTTPException(409, "회의를 종료하고 저장된 보고서에서 Jira에 등록해 주세요.")
        saved_tasks = [Task.model_validate(t) for t in finalized["report"]["tasks"]]
        if saved_tasks != body.tasks:
            raise HTTPException(409, "저장된 할 일과 다릅니다. 결과 보고서를 다시 열어 주세요.")
        claimed = conn.execute("""
            INSERT INTO meeting_jira_receipts (owner_hash, meeting_number, fingerprint, status)
            VALUES (%s,%s,%s,'sending') ON CONFLICT DO NOTHING RETURNING 1
        """, (*key, fingerprint)).fetchone()
        if not claimed:
            receipt = conn.execute("""
                SELECT status, result, fingerprint FROM meeting_jira_receipts
                WHERE owner_hash=%s AND meeting_number=%s
            """, key).fetchone()
            if receipt["status"] == "registered" and receipt["fingerprint"] == fingerprint:
                return receipt["result"]
            raise HTTPException(409, "이 회의의 Jira 등록 기록이 있습니다. 기존 업무를 확인해 주세요.")
    # Jira can accept a subset before a timeout. Keep the claim across retries and restarts.
    try:
        result = send()
    except jira.JiraError as error:
        with meeting.database() as conn:
            conn.execute("""UPDATE meeting_jira_receipts SET status='check_jira'
                            WHERE owner_hash=%s AND meeting_number=%s""", key)
        raise HTTPException(502, "Jira에서 이미 만들어진 업무를 확인해 주세요. " + str(error)) from None
    with meeting.database() as conn:
        conn.execute("""UPDATE meeting_jira_receipts SET status='registered', result=%s
                        WHERE owner_hash=%s AND meeting_number=%s""", (Jsonb(result), *key))
    return result


@router.get("/jira/receipts/{meeting_number}", dependencies=[Depends(require_pm)])
def jira_receipt(meeting_number: int, request: Request):
    owner = meeting.owner_hash(request)
    with meeting.database() as conn:
        row = conn.execute("""
            SELECT CASE WHEN status='sending' AND started_at < now()-interval '5 minutes'
                        THEN 'check_jira' ELSE status END AS status, result
            FROM meeting_jira_receipts WHERE owner_hash=%s AND meeting_number=%s
        """, (owner, meeting_number)).fetchone()
    return row or {"status": "unregistered", "result": None}


@router.post("/teammate")
def ask_teammate(body: Ask, request: Request):
    owner = meeting.owner_hash(request)
    direct = interventions.policy_answer(body.question.strip(), interventions.read_policy())
    if direct:
        return direct
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(503, "AI 팀원을 부를 수 없습니다.")
    with meeting.database() as conn:
        meeting.reserve_calls(conn, meeting.project(conn, owner))
    try:
        return teammate.reply(body.question.strip(), body.agenda, body.recent, api_key=key)
    except Unavailable:
        raise HTTPException(503, "AI 팀원이 지금 답할 수 없습니다. 다시 물어봐 주세요.") from None


@router.post("/loop", dependencies=[Depends(live_request_budget)])
def loop(body: Loop, request: Request):
    """회의가 결론 없이 빙빙 도는지 AI 리더가 본다. 돌고 있으면 진행자에게 지금 정하자고 할 말과 선택지를 준다.

    AI 팀원과 같이 로그인한 회원만 부르고, 그 장부의 AI 호출 한도에서 한 번을 쓴다.
    """
    owner = meeting.owner_hash(request)
    turns = [r.strip()[:500] for r in body.recent if r.strip()]
    if len(turns) < 4:
        return {"looping": False, "say": "", "options": []}
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(503, "AI 리더를 부를 수 없습니다.")
    with meeting.database() as conn:
        meeting.reserve_calls(conn, meeting.project(conn, owner))
    try:
        return teammate.loop_check([a.strip() for a in body.agenda if a.strip()], turns, api_key=key)
    except Unavailable:
        raise HTTPException(503, "AI 리더가 지금 답할 수 없습니다.") from None

"""Provider settings and reported interventions for the A/B rehearsal projects."""
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

import accounts
import meeting
from brain import pricing

router = APIRouter(prefix="/meeting/api", dependencies=[
    Depends(meeting.same_origin_json), Depends(meeting.no_store),
])

DDL = """
CREATE TABLE IF NOT EXISTS meeting_demo_policy (
    company text PRIMARY KEY CHECK (company IN ('A','B')),
    mode text NOT NULL DEFAULT 'card_first' CHECK (mode IN ('card_first','auto_voice')),
    version integer NOT NULL DEFAULT 1,
    changed_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO meeting_demo_policy (company) VALUES ('A'),('B') ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS meeting_demo_policy_history (
    company text NOT NULL REFERENCES meeting_demo_policy(company),
    version integer NOT NULL, previous_mode text NOT NULL, next_mode text NOT NULL,
    reason text NOT NULL, changed_at timestamptz NOT NULL,
    PRIMARY KEY(company,version)
);
CREATE TABLE IF NOT EXISTS meeting_demo_reports (
    report_id uuid PRIMARY KEY, proposal_id uuid NOT NULL UNIQUE REFERENCES meeting_demo_proposals(id),
    company text NOT NULL REFERENCES meeting_demo_policy(company), text text NOT NULL,
    verdict text NOT NULL, policy_mode text NOT NULL, note text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
"""


def policy(conn, company):
    return conn.execute(
        "SELECT mode, version FROM meeting_demo_policy WHERE company=%s", (company,)
    ).fetchone()


class ReportBody(meeting.Payload):
    id: UUID
    note: str = Field(default="", max_length=300)


class PolicyBody(meeting.Payload):
    company: Literal["A", "B"]
    mode: Literal["auto_voice", "card_first"]
    reason: str = Field(min_length=1, max_length=300)
    expected_version: int = Field(strict=True, ge=1)


class SimulationBody(meeting.Payload):
    teams: int = Field(strict=True, ge=0)
    price: int = Field(strict=True, ge=0)
    limit_hours: float = Field(strict=True, ge=0, allow_inf_nan=False)
    demand_hours: float = Field(strict=True, ge=0, allow_inf_nan=False)
    text_per_day: int = Field(default=0, strict=True, ge=0)
    fx: float = Field(default=1400, strict=True, gt=0, allow_inf_nan=False)


class RecommendationBody(meeting.Payload):
    hours: float = Field(strict=True, ge=0, allow_inf_nan=False)
    ledgers: int = Field(strict=True, ge=1)
    voice: bool = Field(strict=True)
    limit_hours: float = Field(default=30, strict=True, ge=0, allow_inf_nan=False)
    price: int = Field(default=59000, strict=True, ge=0)


def require_pm(request: Request):
    if not accounts.identity(request)["is_pm"]:
        raise HTTPException(403, "제공사 PM만 이용할 수 있습니다.")


@router.post("/wrong")
def report_wrong(body: ReportBody, request: Request):
    member = accounts.identity(request)
    if not member["company"]:
        raise HTTPException(403, "오판 신고는 소속 회사의 장부에서 할 수 있습니다.")
    owner = member["workspace_key"]
    note = body.note.strip()
    with meeting.database() as conn:
        project = meeting.project(conn, owner)
        proposal = conn.execute("""
            SELECT id, text, status, verdict, policy_mode FROM meeting_demo_proposals
            WHERE owner_hash=%s AND id=%s FOR UPDATE
        """, (owner, body.id)).fetchone()
        if not proposal:
            raise HTTPException(404, "이 프로젝트의 제안을 찾을 수 없습니다.")
        previous = conn.execute("""
            SELECT report_id, note FROM meeting_demo_reports WHERE proposal_id=%s
        """, (body.id,)).fetchone()
        if previous:
            if previous["note"] != note:
                raise HTTPException(409, "이 제안은 이미 다른 내용으로 신고했습니다.")
            return {**meeting.state(conn, owner), "report_id": previous["report_id"]}
        if proposal["status"] not in ("open", "deferred"):
            raise HTTPException(409, "이미 처리가 끝난 제안입니다.")
        report_id = uuid4()
        conn.execute("""
            INSERT INTO meeting_demo_reports
              (report_id, proposal_id, company, text, verdict, policy_mode, note)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
        """, (report_id, body.id, project["company"], proposal["text"],
              proposal["verdict"], proposal["policy_mode"], note))
        conn.execute("UPDATE meeting_demo_proposals SET status='superseded' WHERE id=%s", (body.id,))
        return {**meeting.state(conn, owner), "report_id": report_id}


@router.get("/admin/reports", dependencies=[Depends(require_pm)])
def list_reports():
    with meeting.database() as conn:
        return conn.execute("""
            SELECT report_id, company, text, verdict, policy_mode, note, created_at
            FROM meeting_demo_reports ORDER BY created_at DESC, report_id
        """).fetchall()


@router.get("/admin/policies", dependencies=[Depends(require_pm)])
def list_policies():
    with meeting.database() as conn:
        return conn.execute("""
            SELECT company, mode, version, changed_at FROM meeting_demo_policy ORDER BY company
        """).fetchall()


@router.put("/admin/policy", dependencies=[Depends(require_pm)])
def update_policy(body: PolicyBody):
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(422, "정책을 바꾸는 이유를 입력해 주세요.")
    with meeting.database() as conn:
        current = conn.execute("""
            SELECT company, mode, version, changed_at FROM meeting_demo_policy WHERE company=%s FOR UPDATE
        """, (body.company,)).fetchone()
        if current["version"] != body.expected_version:
            raise HTTPException(409, "정책이 먼저 변경됐습니다. 새 버전을 확인해 주세요.")
        if current["mode"] == body.mode:
            return current
        changed = conn.execute("""
            UPDATE meeting_demo_policy SET mode=%s, version=version+1, changed_at=now() WHERE company=%s
            RETURNING company, mode, version, changed_at
        """, (body.mode, body.company)).fetchone()
        conn.execute("""
            INSERT INTO meeting_demo_policy_history
                (company, version, previous_mode, next_mode, reason, changed_at)
            VALUES (%s,%s,%s,%s,%s,%s)
        """, (body.company, changed["version"], current["mode"], body.mode, reason, changed["changed_at"]))
        return changed


@router.get("/admin/policy-history", dependencies=[Depends(require_pm)])
def policy_history():
    with meeting.database() as conn:
        return conn.execute("""
            SELECT company, previous_mode AS "from", next_mode AS "to", reason, version, changed_at
            FROM meeting_demo_policy_history ORDER BY changed_at DESC, company, version DESC
        """).fetchall()


@router.post("/pricing/simulate", dependencies=[Depends(require_pm)])
def simulate_price(body: SimulationBody):
    try:
        return pricing.simulate(**body.model_dump())
    except (OverflowError, ValueError):
        raise HTTPException(422, "입력한 숫자가 계산 가능한 범위를 넘었습니다.") from None


@router.post("/pricing/recommend", dependencies=[Depends(accounts.identity)])
def recommend_price(body: RecommendationBody):
    plan = pricing.recommend(body.hours, body.ledgers, body.voice, team_hours=body.limit_hours)
    if plan == "quote":
        return {"recommended_plan": plan, "monthly_price": None, "remaining_hours": None}
    price, limit = (0, pricing.FREE_HOURS) if plan == "free" else (body.price, body.limit_hours)
    return {"recommended_plan": plan, "monthly_price": price, "remaining_hours": limit - body.hours}

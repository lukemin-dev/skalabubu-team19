"""Browser-owned rehearsal projects for the meeting decision ledger."""
import hashlib
import json
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from psycopg.rows import dict_row
from pydantic import AwareDatetime, BaseModel, Field, field_validator

import accounts
from openai_retry import live_request_budget
import round_archive
import usage
from brain import Unavailable
from brain.judge import evidence_passages, judge

SEED = {
    "A": "정식판에서는 카카오와 구글 로그인을 둘 다 지원한다.",
    "B": "정식판에서는 카카오 로그인만 지원한다.",
}
SAMPLE = "정식 출시 때는 구글 로그인을 빼고 카카오 로그인만 열죠."
# Entire installation, including abandoned projects and failed calls. The screen now talks to the provider by
# default, so every typed or spoken sentence reserves CALL_RESERVATION; 160 covered about 80 sentences in total.
GLOBAL_CALL_BUDGET = int(os.getenv("MEETING_GLOBAL_CALL_BUDGET", "2000"))
CALL_RESERVATION = 2  # One classification and, for candidates only, an independent verification.
_schema_ready = False
_schema_lock = threading.Lock()


def same_origin_json(request: Request):
    if request.method not in ("POST", "PUT"):
        return
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "JSON 형식으로 요청해 주세요.")
    same_origin(request)


def same_origin(request: Request):
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "같은 사이트에서만 요청할 수 있습니다.")
    if origin:
        external = os.environ.get("MEETING_PUBLIC_ORIGIN")
        if external:
            # The team ingress terminates external TLS before forwarding to this service.
            if origin != external:
                raise HTTPException(403, "같은 사이트에서만 요청할 수 있습니다.")
            return
        expected_scheme = public_scheme(request)
        try:
            parsed = urlsplit(origin)
            valid = (parsed.scheme == expected_scheme and parsed.netloc.lower() ==
                     request.headers.get("host", "").lower() and not parsed.path and
                     not parsed.query and not parsed.fragment and not parsed.username)
        except ValueError:
            valid = False
        if not valid:
            raise HTTPException(403, "같은 사이트에서만 요청할 수 있습니다.")


def public_scheme(request):
    external = os.environ.get("MEETING_PUBLIC_ORIGIN")
    if external:
        return urlsplit(external).scheme
    return "https" if (request.url.scheme == "https" or
                       request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https") else "http"


def no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/meeting/api", dependencies=[Depends(same_origin_json), Depends(no_store)])


class Payload(BaseModel):
    class Config:
        extra = "forbid"


class SessionBody(Payload):
    company: Literal["A", "B"]
    empty: bool = False
    # The screen's sample project already carries a previously approved decision; start the ledger from
    # that sentence so the judge compares against what the facilitator sees. Omitted: the built-in SEED.
    decision: str | None = Field(default=None, max_length=300)


MeetingNumber = Annotated[int, Field(ge=1, strict=True)]


class MeetingTurn(Payload):
    meeting_number: MeetingNumber | None = None

    def check(self, current):
        if self.meeting_number is not None and self.meeting_number != current["meeting_number"]:
            raise HTTPException(409, "회의 회차가 바뀌었습니다. 현재 회의를 확인해 주세요.")


class AgendaItems(MeetingTurn):
    items: list[str] = Field(max_length=12)

    @field_validator("items")
    @classmethod
    def clean_items(cls, items):
        items = [item.strip() for item in items]
        if any(not item or len(item) > 300 for item in items):
            raise HTTPException(422, "각 안건은 1~300자로 입력해 주세요.")
        return items


class StartWithAgenda(AgendaItems):
    meeting_number: MeetingNumber
    topic: str = Field(default="", max_length=300)
    jira_key: str = Field(default="", max_length=100)
    epic_key: str = Field(default="", max_length=100)
    epic_name: str = Field(default="", max_length=300)


class UtteranceBody(MeetingTurn):
    message_id: UUID | None = None
    speaker: str = Field(default="발언", max_length=300)
    text: str = Field(min_length=1, max_length=1200)


class ApprovalBody(Payload):
    id: UUID
    action: Literal["keep", "change", "defer", "exception", "register"]
    reason: str = Field(min_length=1, max_length=300)
    agreed_text: str | None = Field(default=None, max_length=300)
    event: str | None = Field(default=None, max_length=120)
    ends_at: AwareDatetime | None = None


DDL = """
CREATE TABLE IF NOT EXISTS meeting_demo_projects (
    owner_hash text PRIMARY KEY, company text NOT NULL CHECK (company IN ('A','B')),
    decision text NOT NULL, revision integer NOT NULL DEFAULT 1,
    meeting_number integer NOT NULL DEFAULT 1, calls_reserved integer NOT NULL DEFAULT 0,
    expires_at timestamptz NOT NULL
);
CREATE TABLE IF NOT EXISTS meeting_demo_proposals (
    id uuid PRIMARY KEY, owner_hash text NOT NULL REFERENCES meeting_demo_projects(owner_hash),
    revision integer NOT NULL, text text NOT NULL, prior text NOT NULL,
    old_quote text NOT NULL, new_quote text NOT NULL,
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','deferred','closed','superseded')),
    source text NOT NULL CHECK (source IN ('sample','live')),
    action text, reason text, agreed_text text, resolved_at timestamptz,
    meeting_number integer, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS meeting_demo_proposals_owner_idx ON meeting_demo_proposals(owner_hash);
CREATE TABLE IF NOT EXISTS meeting_demo_analysis (
    owner_hash text NOT NULL REFERENCES meeting_demo_projects(owner_hash),
    revision integer NOT NULL, input_hash text NOT NULL, attempt uuid NOT NULL,
    verdict text NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_hash, revision, input_hash)
);
CREATE TABLE IF NOT EXISTS meeting_demo_call_budget (
    id integer PRIMARY KEY CHECK (id = 1), calls_reserved integer NOT NULL
);
ALTER TABLE meeting_demo_projects
    ADD COLUMN IF NOT EXISTS additional_decisions text[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS agenda text[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS seconds_used numeric(16,6) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS seconds_limit bigint NOT NULL DEFAULT 108000;
ALTER TABLE meeting_demo_proposals
    ADD COLUMN IF NOT EXISTS decision_slot integer NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS verdict text NOT NULL DEFAULT 'conflict',
    ADD COLUMN IF NOT EXISTS say text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS choices text[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS policy_mode text NOT NULL DEFAULT 'card_first',
    ADD COLUMN IF NOT EXISTS event text,
    ADD COLUMN IF NOT EXISTS ends_at timestamptz,
    ADD COLUMN IF NOT EXISTS approved_member uuid;
ALTER TABLE meeting_demo_analysis
    ADD COLUMN IF NOT EXISTS text text,
    ADD COLUMN IF NOT EXISTS meeting_number integer,
    ADD COLUMN IF NOT EXISTS received_at timestamptz;
UPDATE meeting_demo_analysis SET received_at=updated_at WHERE received_at IS NULL;
ALTER TABLE meeting_demo_analysis
    ALTER COLUMN received_at SET DEFAULT now(),
    ALTER COLUMN received_at SET NOT NULL;
CREATE TABLE IF NOT EXISTS meeting_jira_receipts (
    owner_hash text NOT NULL REFERENCES meeting_demo_projects(owner_hash),
    meeting_number integer NOT NULL, fingerprint text NOT NULL,
    status text NOT NULL CHECK (status IN ('sending','registered','check_jira')),
    result jsonb, started_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_hash, meeting_number)
);
CREATE TABLE IF NOT EXISTS meeting_demo_exports (
    id uuid PRIMARY KEY, owner_hash text NOT NULL REFERENCES meeting_demo_projects(owner_hash), csv_text text NOT NULL
);
ALTER TABLE meeting_demo_exports
    ADD COLUMN IF NOT EXISTS input_hash text,
    ADD COLUMN IF NOT EXISTS report jsonb;
CREATE UNIQUE INDEX IF NOT EXISTS meeting_demo_export_inputs ON meeting_demo_exports(owner_hash, input_hash);
UPDATE meeting_demo_proposals SET say='지난 합의와 달라요. 확인할까요?'
WHERE verdict='conflict' AND say='' AND status IN ('open','deferred');
INSERT INTO meeting_demo_call_budget (id,calls_reserved) VALUES (1,0) ON CONFLICT DO NOTHING;
"""


def init_schema(conn):
    global _schema_ready
    if _schema_ready:
        return
    with _schema_lock:
        if _schema_ready:
            return
        with conn.transaction():
            # All replicas use this transaction lock during initial DDL.
            conn.execute("SELECT pg_advisory_xact_lock(195519, 831)")
            from admin import DDL as admin_ddl
            conn.execute(DDL)
            conn.execute(round_archive.DDL)
            conn.execute(usage.DDL)
            conn.execute(admin_ddl)
            from social_auth import DDL as flow_ddl
            conn.execute(accounts.DDL)
            conn.execute(flow_ddl)
        _schema_ready = True


@contextmanager
def database():
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise HTTPException(503, "회의 장부 데이터베이스 연결이 설정되지 않았습니다.")
    try:
        with psycopg.connect(dsn, connect_timeout=5, row_factory=dict_row) as conn:
            init_schema(conn)
            yield conn
    except psycopg.Error:
        raise HTTPException(503, "회의 장부 데이터베이스를 사용할 수 없습니다.") from None


def owner_hash(request):
    return accounts.identity(request)["workspace_key"]


def project(conn, owner):
    row = conn.execute("""
        SELECT *, date_trunc('month', now() AT TIME ZONE 'Asia/Seoul')::date AS _this_month
        FROM meeting_demo_projects WHERE owner_hash=%s AND (expires_at IS NULL OR expires_at > now()) FOR UPDATE
    """, (owner,)).fetchone()
    if not row:
        raise HTTPException(401, "예시 프로젝트를 다시 시작해 주세요.")
    return usage.current_period(conn, row)


def approved_decisions(current):
    return ([current["decision"]] if current["decision"] else []) + current["additional_decisions"]


def exceptions(conn, owner):
    rows = conn.execute("""
        SELECT id, text, event, ends_at, reason, decision_slot, ends_at > clock_timestamp() AS active
        FROM meeting_demo_proposals
        WHERE owner_hash=%s AND status='closed' AND action='exception'
        ORDER BY resolved_at, id
    """, (owner,)).fetchall()
    return [{**row, "id": str(row["id"]), "ends_at": row["ends_at"].isoformat()} for row in rows]


def project_policy(conn, current):
    from admin import policy

    if current["owner_hash"] == accounts.company_workspace(current["company"]):
        return policy(conn, current["company"])
    return {"mode": "card_first", "version": 1}


def state(conn, owner):
    current = project(conn, owner)
    pending = conn.execute("""
        SELECT id, revision, text, prior, old_quote, new_quote, status, source, reason, verdict, say, choices, created_at
        FROM meeting_demo_proposals WHERE owner_hash=%s AND status IN ('open','deferred')
        ORDER BY created_at, id
    """, (owner,)).fetchall()
    history = conn.execute("""
        SELECT id, action, reason, text, prior, agreed_text, old_quote, new_quote, event, ends_at,
            meeting_number, created_at AS uttered_at, resolved_at AS created_at,
            '진행자-' || left(COALESCE(approved_member::text, owner_hash), 8) AS approved_by
        FROM meeting_demo_proposals WHERE owner_hash=%s AND status='closed'
        ORDER BY resolved_at DESC, id
    """, (owner,)).fetchall()
    return {"company": current["company"], "decision": current["decision"],
            "decisions": approved_decisions(current), "revision": current["revision"],
            "meeting_number": current["meeting_number"], "proposals": pending, "history": history,
            "exceptions": exceptions(conn, owner), "policy": project_policy(conn, current),
            "agenda": current["agenda"], "usage": {"seconds_used": current["seconds_used"],
                "seconds_limit": current["seconds_limit"], "plan": "team", **usage.text_state(conn, owner)}}


@router.post("/session")
def start(body: SessionBody, request: Request):
    member = accounts.identity(request)
    with database() as conn:
        owner = accounts.account_project(conn, member, body.company, body.empty, body.decision)
        return state(conn, owner)


@router.get("/state")
def read_state(request: Request):
    member = accounts.identity(request)
    with database() as conn:
        owner = accounts.account_project(conn, member)
        return state(conn, owner)


@router.get("/rounds")
def read_rounds(request: Request):
    member = accounts.identity(request)
    with database() as conn:
        owner = accounts.account_project(conn, member)
        return round_archive.list_rounds(conn, project(conn, owner))


@router.post("/next")
def next_meeting(request: Request, body: MeetingTurn | StartWithAgenda | None = None):
    owner = owner_hash(request)
    items = body.items if isinstance(body, StartWithAgenda) else None
    with database() as conn:
        current = project(conn, owner)
        if body is not None:
            if body.meeting_number == current["meeting_number"] - 1:
                if isinstance(body, StartWithAgenda):
                    row = conn.execute("""
                        SELECT topic,jira_key,epic_key,epic_name FROM meeting_rounds
                        WHERE owner_hash=%s AND meeting_number=%s
                    """, (owner, current["meeting_number"])).fetchone()
                    if row and any(row[key] != getattr(body, key) for key in row):
                        raise HTTPException(409, "이미 다른 회의가 시작되었습니다.")
                if items is not None and items != current["agenda"]:
                    raise HTTPException(409, "이미 다른 안건으로 회의가 시작되었습니다. 현재 회의를 확인해 주세요.")
                return state(conn, owner)
            body.check(current)
        round_archive.record_start(conn, current, items, body)
        conn.execute("UPDATE meeting_demo_projects SET meeting_number=meeting_number+1, agenda=%s WHERE owner_hash=%s",
                     (items or [], owner))
        return state(conn, owner)


def add_proposal(conn, current, text, source, old_quote, new_quote, *, verdict, say, choices, decision_slot=0, received_at=None):
    if verdict == "new_decision":
        pending = conn.execute("""
            SELECT id FROM meeting_demo_proposals WHERE owner_hash=%s AND revision=%s
                AND verdict='new_decision' AND text=%s AND status IN ('open','deferred')
            ORDER BY created_at, id LIMIT 1
        """, (current["owner_hash"], current["revision"], text)).fetchone()
        if pending:
            return pending["id"]
    mode = project_policy(conn, current)["mode"]
    proposal_id = uuid4()
    decisions = approved_decisions(current)
    prior = decisions[decision_slot] if decisions and verdict != "new_decision" else ""
    conn.execute("""
        INSERT INTO meeting_demo_proposals
            (id,owner_hash,revision,text,prior,source,old_quote,new_quote,verdict,say,choices,policy_mode,decision_slot,created_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,COALESCE(%s, now()))
    """, (proposal_id, current["owner_hash"], current["revision"], text, prior,
          source, old_quote, new_quote, verdict, say, choices, mode, decision_slot, received_at))
    return proposal_id


@router.post("/rehearsal")
def rehearse(request: Request, body: Payload | None = None):
    owner = owner_hash(request)
    with database() as conn:
        current = project(conn, owner)
        if current["company"] == "A" and current["decision"] == SEED["A"]:
            found = conn.execute("""
                SELECT id FROM meeting_demo_proposals WHERE owner_hash=%s AND revision=%s
                    AND source='sample' AND status IN ('open','deferred')
            """, (owner, current["revision"])).fetchone()
            if not found:
                add_proposal(conn, current, SAMPLE, "sample", current["decision"], SAMPLE,
                             verdict="conflict", say="지난 합의와 달라요. 확인할까요?", choices=[])
        return state(conn, owner)


@router.post("/approve")
def approve(body: ApprovalBody, request: Request):
    member = accounts.identity(request)
    owner = member["workspace_key"]
    reason = body.reason.strip()
    agreed = (body.agreed_text or "").strip() or None
    event = body.event.strip() if body.event else None
    if body.action == "exception":
        if not event or body.ends_at is None:
            raise HTTPException(422, "예외를 적용할 행사와 시간대가 있는 종료 시각을 입력해 주세요.")
    elif body.event is not None or body.ends_at is not None:
        raise HTTPException(422, "행사와 종료 시각은 이번만 예외에만 사용할 수 있습니다.")
    if not reason or (body.action == "change") != bool(agreed):
        raise HTTPException(422, "사유를 입력하고, 변경하는 경우 새 합의 문구도 작성해 주세요.")
    with database() as conn:
        current = project(conn, owner)
        item = conn.execute("""
            SELECT * FROM meeting_demo_proposals WHERE owner_hash=%s AND id=%s FOR UPDATE
        """, (owner, body.id)).fetchone()
        if not item:
            raise HTTPException(404, "제안을 찾을 수 없습니다.")
        if body.action == "register":
            agreed = item["text"]
        if item["status"] in ("closed", "deferred") and (
            item["action"], item["reason"], item["agreed_text"], item["event"], item["ends_at"]
        ) == (body.action, reason, agreed, event, body.ends_at):
            return state(conn, owner)
        if item["status"] in ("closed", "superseded") or item["revision"] != current["revision"]:
            raise HTTPException(409, "이미 처리됐거나 현행 합의가 바뀐 제안입니다.")
        if item["status"] == "deferred" and body.action == "defer":
            raise HTTPException(409, "이미 다른 사유로 보류했습니다.")
        if body.action == "exception" and body.ends_at <= datetime.now(timezone.utc):
            raise HTTPException(422, "예외 종료 시각은 현재보다 뒤여야 합니다.")
        if body.action != "defer":
            if item["verdict"] == "off_topic":
                raise HTTPException(409, "안건 이탈 알림은 합의로 승인할 수 없습니다.")
            if (body.action == "register") != (item["verdict"] == "new_decision"):
                raise HTTPException(409, "새 합의 후보는 등록하고, 기존 합의의 제안은 유지·변경·예외로 처리해 주세요.")
        if body.action in ("change", "register"):
            decisions = approved_decisions(current)
            if body.action == "register":
                if agreed in decisions:
                    raise HTTPException(409, "이미 등록된 합의입니다.")
                decisions.append(agreed)
            else:
                decisions[item["decision_slot"]] = agreed
                if len(set(decisions)) != len(decisions):
                    raise HTTPException(409, "같은 문구의 다른 현행 합의가 있습니다.")
            conn.execute("""
                UPDATE meeting_demo_projects SET decision=%s, additional_decisions=%s, revision=revision+1
                WHERE owner_hash=%s
            """, (decisions[0], decisions[1:], owner))
            conn.execute("""
                UPDATE meeting_demo_proposals
                SET status=CASE
                        WHEN verdict='new_decision' AND text=ANY(%s) THEN 'superseded'
                        WHEN %s AND verdict IN ('conflict','clarify') AND decision_slot=%s THEN 'superseded'
                        ELSE status END,
                    revision=revision+1
                WHERE owner_hash=%s AND revision=%s AND id<>%s AND status IN ('open','deferred')
            """, (decisions, body.action == "change", item["decision_slot"], owner, current["revision"], body.id))
        conn.execute("""
            UPDATE meeting_demo_proposals
            SET status=%s,action=%s,reason=%s,agreed_text=%s,event=%s,ends_at=%s,resolved_at=now(),meeting_number=%s,approved_member=%s
            WHERE owner_hash=%s AND id=%s
        """, ("deferred" if body.action == "defer" else "closed", body.action, reason,
              agreed, event, body.ends_at, current["meeting_number"], member["member_id"], owner, body.id))
        return state(conn, owner)


def reserve_calls(conn, current, count=1):
    """Reserve provider calls in the same transaction as a locked project() row."""
    if count < 1:
        raise ValueError("count must be positive")
    budget = conn.execute("""
        UPDATE meeting_demo_call_budget SET calls_reserved=calls_reserved+%s
        WHERE id=1 AND calls_reserved+%s<=%s RETURNING id
    """, (count, count, GLOBAL_CALL_BUDGET)).fetchone()
    if not budget:
        raise HTTPException(429, "시연 전체의 실시간 분석 한도를 사용했습니다.")
    conn.execute("UPDATE meeting_demo_projects SET calls_reserved=calls_reserved+%s WHERE owner_hash=%s",
                 (count, current["owner_hash"]))


def reserve_analysis(conn, current, digest, attempt, text, message_id):
    owner, revision = current["owner_hash"], current["revision"]
    existing = conn.execute("""
        SELECT verdict, updated_at > now()-interval '2 minutes' AS fresh
        FROM meeting_demo_analysis WHERE owner_hash=%s AND revision=%s AND input_hash=%s
    """, (owner, revision, digest)).fetchone()
    if existing:
        if existing["verdict"] in ("clear", "conflict", "clarify", "new_decision", "off_topic"):
            return existing["verdict"]
        if existing["verdict"] == "pending" and existing["fresh"]:
            raise HTTPException(409, "같은 발언을 분석하고 있습니다.")
    standalone_on = usage.reserve_text(conn, current, text, digest)
    reserve_calls(conn, current, CALL_RESERVATION)
    conn.execute("""
        INSERT INTO meeting_demo_analysis (owner_hash,revision,input_hash,attempt,verdict,text,meeting_number,standalone_on,transcript_id)
        VALUES (%s,%s,%s,%s,'pending',%s,%s,%s,%s)
        ON CONFLICT (owner_hash,revision,input_hash) DO UPDATE
        SET attempt=EXCLUDED.attempt,verdict='pending',updated_at=now(),standalone_on=EXCLUDED.standalone_on
    """, (owner, revision, digest, attempt, text, current["meeting_number"], standalone_on, message_id))
    return None


def target_slot(result, current, previous):
    if result["verdict"] not in ("conflict", "clarify"):
        return 0
    if result["against"] == "exception":
        rules = [(e["decision_slot"], e["text"]) for e in previous if e["active"]]
    else:
        rules = enumerate(approved_decisions(current))
    matches = [i for i, text in rules if result["old_quote"] in evidence_passages(text)]
    if len(matches) != 1:
        raise Unavailable("근거가 가리키는 합의를 하나로 특정할 수 없습니다.")
    return matches[0]


@router.post("/utterances", dependencies=[Depends(live_request_budget)])
def analyze(body: UtteranceBody, request: Request):
    owner = owner_hash(request)
    text = body.text.strip()
    if not text:
        raise HTTPException(422, "분석할 발언을 입력해 주세요.")
    attempt = uuid4()
    with database() as conn:
        base = project(conn, owner)
        body.check(base)
        if round_archive.closed_export(conn, owner, base["meeting_number"]):
            raise HTTPException(409, "이미 종료한 회의입니다.")
        if body.message_id:
            round_archive.capture_line(conn, owner, base["meeting_number"], body.message_id, text, body.speaker)
        try:
            # Roll back partial usage reservations on a rejected analysis, keeping the participant's original words.
            with conn.transaction():
                api_key = os.getenv("OPENAI_API_KEY")
                if not api_key:
                    raise HTTPException(503, "서버에 AI 연결이 설정되지 않아 이 발언을 분석할 수 없습니다.")
                previous = exceptions(conn, owner)
                active = [e["id"] for e in previous if e["active"]]
                context = [text, base["meeting_number"], base["agenda"], active]
                digest = hashlib.sha256(json.dumps(context, ensure_ascii=False).encode()).hexdigest()
                cached = reserve_analysis(conn, base, digest, attempt, text, body.message_id)
        except HTTPException:
            conn.commit()
            raise
        if cached:
            return {**state(conn, owner), "analysis": cached}

    # External I/O is outside all database transactions. Reserved slots survive a worker crash.
    # Unavailable does not report the number of attempts; keep the full reservation on failure.
    proposal_id = None
    used = CALL_RESERVATION
    verdict = "failed"
    try:
        result = judge(text, approved_decisions(base), exceptions=previous, agenda=base["agenda"],
                       now=datetime.now(timezone.utc).isoformat(), api_key=api_key)
        used = result["calls_used"]
        slot = target_slot(result, base, previous)
        verdict = result["verdict"]
        if verdict == "new_decision" and text in approved_decisions(base):
            verdict = "clear"
    except Unavailable:
        pass

    with database() as conn:
        current = project(conn, owner)
        updated = conn.execute("""
            UPDATE meeting_demo_analysis SET verdict=%s,updated_at=now()
            WHERE owner_hash=%s AND revision=%s AND input_hash=%s AND attempt=%s AND verdict='pending'
            RETURNING received_at
        """, (verdict, owner, base["revision"], digest, attempt)).fetchone()
        if not updated:
            raise HTTPException(409, "더 최근에 접수된 분석을 확인해 주세요.")
        unused = CALL_RESERVATION - used
        if unused:
            conn.execute("UPDATE meeting_demo_projects SET calls_reserved=calls_reserved-%s WHERE owner_hash=%s",
                         (unused, owner))
            conn.execute("UPDATE meeting_demo_call_budget SET calls_reserved=calls_reserved-%s WHERE id=1",
                         (unused,))
        stale = (current["revision"] != base["revision"] or current["meeting_number"] != base["meeting_number"]
                 or round_archive.closed_export(conn, owner, base["meeting_number"])
                 or current["agenda"] != base["agenda"] or
                 [e["id"] for e in exceptions(conn, owner) if e["active"]] != active)
        if stale:
            # A result that never reached its project must not be served as a completed duplicate.
            conn.execute("""
                UPDATE meeting_demo_analysis SET verdict='failed' WHERE owner_hash=%s AND revision=%s
                    AND input_hash=%s AND attempt=%s
            """, (owner, base["revision"], digest, attempt))
        elif verdict in ("conflict", "clarify", "off_topic", "new_decision"):
            proposal_id = add_proposal(
                conn, current, text, "live", result["old_quote"], result["new_quote"],
                verdict=verdict, say=result["say"], choices=result["choices"], decision_slot=slot,
                received_at=updated["received_at"])
        result_state = state(conn, owner)
    # Raise after committing the attempt's outcome and cost.
    if stale:
        raise HTTPException(409, "분석 중 회차 또는 현행 합의가 바뀌었습니다. 발언을 다시 확인해 주세요.")
    if verdict == "failed":
        raise HTTPException(503, "AI 응답 또는 원문 인용을 검증할 수 없어 이 발언의 분석을 완료하지 못했습니다.")
    return {**result_state, "analysis": verdict, "analysis_proposal_id": proposal_id,
            "analysis_against": result.get("against")}

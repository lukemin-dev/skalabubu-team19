"""Meeting list and replay for the authenticated workspace."""
import hashlib
import json
import re
from collections import defaultdict
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

DDL = """
CREATE TABLE IF NOT EXISTS meeting_rounds (
    owner_hash text NOT NULL REFERENCES meeting_demo_projects(owner_hash),
    meeting_number integer NOT NULL,
    topic text NOT NULL DEFAULT '', agenda text[] NOT NULL DEFAULT '{}',
    started_at timestamptz NOT NULL DEFAULT now(),
    jira_key text NOT NULL DEFAULT '', epic_key text NOT NULL DEFAULT '', epic_name text NOT NULL DEFAULT '',
    export_id uuid REFERENCES meeting_demo_exports(id),
    chat jsonb, log jsonb, agendas jsonb,
    jira_link_pending boolean NOT NULL DEFAULT false,
    PRIMARY KEY (owner_hash, meeting_number)
);
CREATE TABLE IF NOT EXISTS meeting_transcript (
    owner_hash text NOT NULL REFERENCES meeting_demo_projects(owner_hash), meeting_number integer NOT NULL,
    message_id uuid NOT NULL, text text NOT NULL, speaker text NOT NULL, received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(owner_hash,meeting_number,message_id)
);
ALTER TABLE meeting_demo_analysis ADD COLUMN IF NOT EXISTS transcript_id uuid;
CREATE OR REPLACE VIEW meeting_recorded_utterances AS
    SELECT owner_hash,meeting_number,message_id,text,speaker,received_at,true AS captured FROM meeting_transcript
    UNION ALL
    SELECT owner_hash,meeting_number,attempt,text,'발언',received_at,false FROM meeting_demo_analysis
    WHERE transcript_id IS NULL AND text IS NOT NULL AND meeting_number IS NOT NULL;
"""


class ChatLine(BaseModel):
    id: str = Field(max_length=128)
    text: str = Field(max_length=6000)
    speaker: str = Field(max_length=300)
    ai: bool
    outcome: str | None = Field(default=None, max_length=120)
    at: str | None = Field(default=None, max_length=40)


class LogEntry(BaseModel):
    kind: str = Field(max_length=40)
    text: str = Field(max_length=1800)
    outcome: str = Field(max_length=120)
    reason: str = Field(max_length=500)
    agenda: int = Field(ge=0)


class SubAgenda(BaseModel):
    text: str = Field(max_length=1800)
    done: bool


class Agenda(BaseModel):
    title: str = Field(max_length=300)
    subs: list[SubAgenda] = Field(max_length=500)


class CloseRound(BaseModel):
    export_id: UUID
    chat: list[ChatLine] = Field(default_factory=list, max_length=10000)
    log: list[LogEntry] = Field(default_factory=list, max_length=5000)
    agendas: list[Agenda] | None = Field(default=None, max_length=12)


def capture_line(conn, owner, number, message_id, text, speaker):
    saved = conn.execute("""
        SELECT text FROM meeting_transcript WHERE owner_hash=%s AND meeting_number=%s AND message_id=%s
    """, (owner, number, message_id)).fetchone()
    if saved:
        if saved["text"] != text:
            raise HTTPException(409, "발언 내용이 이미 저장되었습니다.")
        return
    count = conn.execute("SELECT count(*) AS n FROM meeting_transcript WHERE owner_hash=%s AND meeting_number=%s",
                         (owner, number)).fetchone()["n"]
    if count >= 10000:
        raise HTTPException(422, "회의 발언 10,000개를 저장했습니다. 다음 회의를 시작해 주세요.")
    conn.execute("""
        INSERT INTO meeting_transcript (owner_hash,meeting_number,message_id,text,speaker) VALUES (%s,%s,%s,%s,%s)
    """, (owner, number, message_id, text, speaker))


def record_start(conn, current, items, body):
    owner, number = current["owner_hash"], current["meeting_number"]
    # Legacy clients advance rounds without the report-confirmation screen. Keep their API contract.
    named = bool(getattr(body, "topic", ""))
    status = conn.execute("""
        SELECT topic, export_id FROM meeting_rounds WHERE owner_hash=%s AND meeting_number=%s
    """, (owner, number)).fetchone()
    if (named or (status and status["topic"])) and not (status and status["export_id"]):
        has_content = conn.execute("""
            SELECT EXISTS(SELECT 1 FROM meeting_recorded_utterances WHERE owner_hash=%s AND meeting_number=%s)
                OR EXISTS(SELECT 1 FROM meeting_demo_proposals WHERE owner_hash=%s AND meeting_number=%s) AS found
        """, (owner, number, owner, number)).fetchone()["found"]
        if has_content:
            raise HTTPException(409, "현재 회의에 발언 또는 결정이 있습니다. 결과 보고서에서 회의를 종료한 뒤 새 회의를 시작해 주세요.")
    conn.execute("""
        INSERT INTO meeting_rounds (owner_hash,meeting_number,agenda) VALUES (%s,%s,%s)
        ON CONFLICT (owner_hash,meeting_number) DO UPDATE SET agenda=EXCLUDED.agenda
    """, (owner, number, current["agenda"]))
    conn.execute("""
        INSERT INTO meeting_rounds (owner_hash,meeting_number,agenda,topic,jira_key,epic_key,epic_name)
        VALUES (%s,%s,%s,%s,%s,%s,%s)
    """, (owner, number + 1, items or [], *(getattr(body, field, "") for field in
                                              ("topic", "jira_key", "epic_key", "epic_name"))))


def closed_export(conn, owner, number):
    row = conn.execute("SELECT export_id FROM meeting_rounds WHERE owner_hash=%s AND meeting_number=%s",
                       (owner, number)).fetchone()
    return row and row["export_id"]


def require_analysis_finished(conn, owner, number):
    pending = conn.execute("""
        SELECT 1 FROM meeting_demo_analysis WHERE owner_hash=%s AND meeting_number=%s
            AND verdict='pending' AND updated_at > now()-interval '2 minutes' LIMIT 1
    """, (owner, number)).fetchone()
    if pending:
        raise HTTPException(409, "발언을 분석하고 있습니다. 잠시 뒤 다시 정리해 주세요.")


def close(conn, current, number, body, digest):
    owner = current["owner_hash"]
    previous = closed_export(conn, owner, number)
    if previous == body.export_id:
        return
    if number != current["meeting_number"] or previous:
        raise HTTPException(409, "현재 진행 중인 회의를 확인해 주세요.")
    require_analysis_finished(conn, owner, number)
    report = conn.execute("""
        SELECT id FROM meeting_demo_exports WHERE id=%s AND owner_hash=%s AND input_hash=%s
    """, (body.export_id, owner, digest)).fetchone()
    if not report:
        raise HTTPException(409, "회의 내용이 바뀌었습니다. 다시 정리한 뒤 종료해 주세요.")
    def snapshot(items):
        return Jsonb([item.model_dump(exclude_none=True) for item in items])
    conn.execute("""
        INSERT INTO meeting_rounds (owner_hash,meeting_number,agenda,export_id,chat,log,agendas)
        VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (owner_hash,meeting_number) DO UPDATE
        SET agenda=EXCLUDED.agenda, export_id=EXCLUDED.export_id, chat=EXCLUDED.chat,
            log=EXCLUDED.log, agendas=EXCLUDED.agendas
    """, (owner, number, current["agenda"], body.export_id, snapshot(body.chat), snapshot(body.log),
          snapshot(body.agendas) if body.agendas is not None else None))


def summary_inputs(conn, owner, number):
    rows = conn.execute("""
        SELECT text, received_at FROM meeting_recorded_utterances
        WHERE owner_hash=%s AND meeting_number=%s ORDER BY received_at, message_id
    """, (owner, number)).fetchall()
    utterances = [{"text": row["text"], "at": row["received_at"].isoformat()} for row in rows]
    approvals = conn.execute("""
        SELECT action, reason, prior, agreed_text, event, ends_at, text
        FROM meeting_demo_proposals WHERE owner_hash=%s AND meeting_number=%s AND status='closed'
        ORDER BY resolved_at, id
    """, (owner, number)).fetchall()
    for entry in approvals:
        if entry["action"] == "exception":
            entry["agreed_text"] = f"{entry['event']} 한정 ({entry['ends_at'].isoformat()}까지) — {entry['text']}"
    return utterances, approvals


def report_digest(number, inputs, *, legacy=False):
    # A live round must never reuse an older preview that silently omitted its first turns.
    key = (number, inputs)
    if len(inputs[0]) > 200 and not legacy:
        key = ("full-transcript", number, inputs)
    return hashlib.sha256(json.dumps(key, default=str).encode()).hexdigest()


def list_rounds(conn, current):
    owner = current["owner_hash"]
    rows = conn.execute("""
        SELECT r.*, e.report, to_char(r.started_at AT TIME ZONE 'Asia/Seoul','MM/DD HH24:MI') AS date
        FROM meeting_rounds r LEFT JOIN meeting_demo_exports e
          ON e.id=r.export_id AND e.owner_hash=r.owner_hash WHERE r.owner_hash=%s
    """, (owner,)).fetchall()
    records = {r["meeting_number"]: r for r in rows}
    chats = defaultdict(list)
    for row in conn.execute("""
        SELECT meeting_number,message_id,text,speaker,captured FROM meeting_recorded_utterances
        WHERE owner_hash=%s ORDER BY received_at,message_id
    """, (owner,)):
        named = re.match(r"^([^:：]{1,12})[:：]\s*(\S[\s\S]*)$", row["text"])
        speaker = row["speaker"]
        text = row["text"]
        if named and (not row["captured"] or named[1].strip() == speaker):
            speaker, text = named[1].strip(), named[2]
        chats[row["meeting_number"]].append({"id": str(row["message_id"]), "ai": False, "speaker": speaker,
                                              "text": text, "captured": row["captured"]})
    # Older exports carry a digest of (round, inputs) but no round foreign key.
    prior_reports = {row["input_hash"]: row["report"] for row in conn.execute("""
        SELECT e.input_hash,e.report FROM meeting_demo_exports e LEFT JOIN meeting_rounds r
          ON r.owner_hash=e.owner_hash AND r.export_id=e.id
        WHERE e.owner_hash=%s AND e.report IS NOT NULL AND r.export_id IS NULL
    """, (owner,))}
    proposal_rounds = {row["meeting_number"] for row in conn.execute("""
        SELECT DISTINCT meeting_number FROM meeting_demo_proposals WHERE owner_hash=%s AND meeting_number IS NOT NULL
    """, (owner,))}
    meetings = []
    numbers = {current["meeting_number"], *records, *chats, *proposal_rounds}
    for number in sorted(numbers, reverse=True):
        record = records.get(number, {})
        live = number == current["meeting_number"] and not record.get("export_id")
        titles = current["agenda"] if live else record.get("agenda", [])
        report = record.get("report") or {}
        if not report and not live and prior_reports:
            inputs = summary_inputs(conn, owner, number)
            report = prior_reports.get(report_digest(number, inputs), {})
            if not report and len(inputs[0]) > 200:
                report = prior_reports.get(report_digest(number, inputs, legacy=True), {})
        chat = list(record.get("chat") or [])
        # A second participant's utterance may be absent from the closing browser's transcript.
        words = {line["text"] for line in chat if not line["ai"]}
        words.update(f"{line['speaker']}: {line['text']}" for line in chat if not line["ai"])
        ids = {line["id"] for line in chat}
        for line in chats[number]:
            captured = line.pop("captured")
            if line["id"] not in ids and (captured or line["text"] not in words):
                chat.append(line)
        meetings.append({
            "id": f"round-{number}", "round": number, "topic": record.get("topic") or f"{number}차 회의",
            "status": "live" if live else "done", "date": record.get("date") or "",
            "agendas": record.get("agendas") or [{"title": t, "subs": []} for t in titles],
            "chat": chat, "log": record.get("log") or [], "people": [], "minutes": 0,
            "jiraRegistrationAvailable": bool(record.get("export_id")),
            "tasks": report.get("tasks", []), "summary": report.get("summary", ""),
            **{key: record[column] for key, column in (
                ("jiraKey", "jira_key"), ("epicKey", "epic_key"), ("epicName", "epic_name")
            ) if record.get(column)},
        })
    return meetings

"""Demo ledger quotas. Calendar boundaries use the meeting's Korean time zone."""
from hashlib import sha256

from fastapi import HTTPException

from brain.pricing import TEXT_PER_DAY_LIMIT


DDL = """
ALTER TABLE meeting_demo_projects ADD COLUMN IF NOT EXISTS usage_month date NOT NULL
    DEFAULT date_trunc('month', now() AT TIME ZONE 'Asia/Seoul')::date;
ALTER TABLE meeting_demo_analysis ADD COLUMN IF NOT EXISTS standalone_on date;
CREATE INDEX IF NOT EXISTS meeting_demo_text_usage ON meeting_demo_analysis (owner_hash, standalone_on)
    WHERE standalone_on IS NOT NULL;
CREATE TABLE IF NOT EXISTS meeting_demo_transcript_inputs (
    owner_hash text NOT NULL REFERENCES meeting_demo_projects(owner_hash),
    meeting_number integer NOT NULL, text_hash bytea NOT NULL, analysis_key text,
    PRIMARY KEY (owner_hash, meeting_number, text_hash)
);
"""


def current_period(conn, row):
    """Called while holding the project row lock. Carry legacy balances into their first interval."""
    month = row.pop("_this_month")
    if row["usage_month"] != month:
        conn.execute("UPDATE meeting_demo_projects SET usage_month=%s, seconds_used=0 WHERE owner_hash=%s",
                     (month, row["owner_hash"]))
        row.update(usage_month=month, seconds_used=0)
    return row


def remember_transcript(owner, meeting_number, text):
    from meeting import database, project

    with database() as conn:
        if project(conn, owner)["meeting_number"] != meeting_number:
            raise HTTPException(409, "받아쓰는 동안 회의가 바뀌었습니다. 현재 회의를 확인해 주세요.")
        conn.execute("""
            INSERT INTO meeting_demo_transcript_inputs (owner_hash, meeting_number, text_hash)
            VALUES (%s,%s,%s) ON CONFLICT (owner_hash, meeting_number, text_hash)
            DO UPDATE SET analysis_key=NULL
        """, (owner, meeting_number, sha256(text.strip().encode()).digest()))


def _daily_texts(conn, owner):
    return conn.execute("""
        SELECT (now() AT TIME ZONE 'Asia/Seoul')::date AS day, count(*) AS used
        FROM meeting_demo_analysis
        WHERE owner_hash=%s AND standalone_on=(now() AT TIME ZONE 'Asia/Seoul')::date
          AND verdict <> 'failed'
          AND (verdict <> 'pending' OR updated_at > now()-interval '2 minutes')
    """, (owner,)).fetchone()


def text_state(conn, owner):
    return {"text_used_today": _daily_texts(conn, owner)["used"], "text_limit_per_day": TEXT_PER_DAY_LIMIT}


def reserve_text(conn, current, text, digest):
    """Use a server-produced transcript once per analysis context, otherwise reserve today's typed slot."""
    owner = current["owner_hash"]
    analysis_key = f"{current['revision']}:{digest}"
    voice_input = conn.execute("""
        UPDATE meeting_demo_transcript_inputs SET analysis_key=%s
        WHERE owner_hash=%s AND meeting_number=%s AND text_hash=%s
          AND (analysis_key IS NULL OR analysis_key=%s)
        RETURNING 1
    """, (analysis_key, owner, current["meeting_number"], sha256(text.encode()).digest(), analysis_key)).fetchone()
    if voice_input:
        return None
    today = _daily_texts(conn, owner)
    if today["used"] >= TEXT_PER_DAY_LIMIT:
        raise HTTPException(429, f"오늘의 직접 입력 분석 {TEXT_PER_DAY_LIMIT}건을 모두 사용했습니다. 작성한 메모를 보관해 주세요.")
    return today["day"]

"""Verified provider accounts, revocable browser sessions, and durable meeting ledgers."""
import argparse
import hashlib
import secrets
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response

import meeting


COOKIE = "meeting_member_session"
SESSION_AGE = 7 * 24 * 3600
DDL = """
CREATE TABLE IF NOT EXISTS meeting_members (
    member_id uuid PRIMARY KEY,
    provider text NOT NULL CHECK (provider IN ('google','naver')),
    subject_hash text NOT NULL,
    company text CHECK (company IN ('A','B')),
    is_pm boolean NOT NULL DEFAULT false,
    UNIQUE (provider, subject_hash)
);
CREATE TABLE IF NOT EXISTS meeting_member_sessions (
    token_hash text PRIMARY KEY,
    member_id uuid NOT NULL REFERENCES meeting_members(member_id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS meeting_member_sessions_expiry ON meeting_member_sessions(expires_at);
ALTER TABLE meeting_demo_projects ALTER COLUMN expires_at DROP NOT NULL;
"""

router = APIRouter(prefix="/meeting/auth")


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _cookie_hash(request):
    token = request.cookies.get(COOKIE, "")
    if len(token) == 43 and token.isascii():
        return _digest(token)
    return None


def company_workspace(company):
    return _digest("meeting/company/" + company)


def _member(row):
    member_id = str(row["member_id"])
    owner = company_workspace(row["company"]) if row["company"] else _digest("meeting/practice/" + member_id)
    return {**row, "member_id": member_id, "workspace_key": owner}


def _login_required():
    return HTTPException(401, "로그인해 주세요.", headers={"Cache-Control": "no-store"})


def sign_in(conn, provider, subject, response, request):
    """Call only after the provider verifies the subject, inside the callback's transaction."""
    if (provider not in ("google", "naver") or not isinstance(subject, str)
            or not subject.strip() or len(subject) > 255):
        raise HTTPException(400, "로그인 계정을 확인할 수 없습니다.")
    subject_hash = _digest(subject)
    conn.execute("""
        INSERT INTO meeting_members (member_id, provider, subject_hash)
        VALUES (%s, %s, %s) ON CONFLICT (provider, subject_hash) DO NOTHING
    """, (uuid4(), provider, subject_hash))
    member = conn.execute("""
        SELECT member_id, provider, company, is_pm FROM meeting_members
        WHERE provider=%s AND subject_hash=%s
    """, (provider, subject_hash)).fetchone()
    # Re-authentication rotates the current browser's bearer; other devices keep their sessions.
    conn.execute("DELETE FROM meeting_member_sessions WHERE token_hash=%s OR expires_at <= now()",
                 (_cookie_hash(request),))
    token = secrets.token_urlsafe(32)
    conn.execute("""
        INSERT INTO meeting_member_sessions (token_hash, member_id, expires_at)
        VALUES (%s, %s, now() + %s * interval '1 second')
    """, (_digest(token), member["member_id"], SESSION_AGE))
    response.set_cookie(COOKIE, token, max_age=SESSION_AGE, path="/meeting", httponly=True,
                        secure=meeting.public_scheme(request) == "https", samesite="lax")
    return _member(member)


def identity(request: Request):
    token_hash = _cookie_hash(request)
    if not token_hash:
        raise _login_required()
    with meeting.database() as conn:
        row = conn.execute("""
            SELECT m.member_id, m.provider, m.company, m.is_pm
            FROM meeting_member_sessions s JOIN meeting_members m USING (member_id)
            WHERE s.token_hash=%s AND s.expires_at > now()
        """, (token_hash,)).fetchone()
    if not row:
        raise _login_required()
    return _member(row)


def account_project(conn, member, requested_company=None, empty=False, initial_decision=None):
    # Hold the current assignment through this transaction, including first creation.
    current = conn.execute("""
        SELECT member_id, company FROM meeting_members WHERE member_id=%s FOR SHARE
    """, (member["member_id"],)).fetchone()
    if not current:
        raise _login_required()
    company = current["company"] or "A"
    if requested_company is not None and requested_company != company:
        raise HTTPException(403, "배정된 프로젝트만 열 수 있습니다.")
    owner = _member(current)["workspace_key"]
    decision = "" if empty else (initial_decision or "").strip() or meeting.SEED[company]
    conn.execute("""
        INSERT INTO meeting_demo_projects (owner_hash, company, decision, expires_at)
        VALUES (%s, %s, %s, NULL) ON CONFLICT (owner_hash) DO NOTHING
    """, (owner, company, decision))
    return owner


@router.get("/me")
def me(request: Request, response: Response):
    meeting.no_store(response)
    member = identity(request)
    return {key: member[key] for key in ("member_id", "provider", "company", "is_pm")}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    meeting.same_origin_json(request)
    meeting.no_store(response)
    token_hash = _cookie_hash(request)
    if token_hash:
        with meeting.database() as conn:
            conn.execute("DELETE FROM meeting_member_sessions WHERE token_hash=%s", (token_hash,))
    response.delete_cookie(COOKIE, path="/meeting", httponly=True,
                           secure=meeting.public_scheme(request) == "https", samesite="lax")


def provision():
    """Trusted operator entry point. Database access is required to assign or revoke privileges."""
    parser = argparse.ArgumentParser(description="회원 번호로 고객사 또는 PM 권한을 설정합니다.")
    parser.add_argument("member_id", type=UUID)
    parser.add_argument("--company", choices=["A", "B", "none"])
    parser.add_argument("--pm", choices=["yes", "no"])
    args = parser.parse_args()
    if args.company is None and args.pm is None:
        parser.error("--company 또는 --pm을 지정해 주세요.")
    company = None if args.company == "none" else args.company
    with meeting.database() as conn:
        row = conn.execute("""
            UPDATE meeting_members
            SET company=CASE WHEN %s THEN %s ELSE company END,
                is_pm=CASE WHEN %s THEN %s ELSE is_pm END
            WHERE member_id=%s RETURNING member_id, company, is_pm
        """, (args.company is not None, company, args.pm is not None, args.pm == "yes", args.member_id)).fetchone()
        if not row:
            parser.error("회원 번호를 찾을 수 없습니다.")
    print(f"{row['member_id']}  company={row['company'] or 'none'}  pm={row['is_pm']}")


if __name__ == "__main__":
    provision()

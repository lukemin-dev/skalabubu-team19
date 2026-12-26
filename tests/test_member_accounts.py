"""Use verified synthetic subjects in a test-only app; account and ledger data live in PostgreSQL."""
import hashlib
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient

import meeting
from main import app as production_app


@pytest.fixture
def member_app(isolated_db):
    import accounts

    app = FastAPI()
    app.include_router(accounts.router)

    @app.post("/meeting/verified/{provider}/{subject}")
    def verified(provider: str, subject: str, request: Request, response: Response):
        with meeting.database() as conn:
            accounts.sign_in(conn, provider, subject, response, request)
        return {}

    @app.post("/meeting/open")
    def open_workspace(request: Request, company: str | None = None, empty: bool = False):
        member = accounts.identity(request)
        with meeting.database() as conn:
            owner = accounts.account_project(conn, member, company, empty)
            return {"owner": owner, **meeting.state(conn, owner)}

    return app


def browser(app):
    return TestClient(app, base_url="https://testserver")


def login(client, provider="google", subject="synthetic-subject"):
    response = client.post(f"/meeting/verified/{provider}/{subject}")
    response.raise_for_status()
    return response


def assign(member_id, *options):
    result = subprocess.run([sys.executable, str(Path(meeting.__file__).with_name("accounts.py")),
                             member_id, *options], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr


def test_membership_is_scoped_to_verified_provider_and_subject(member_app):
    first, other, returning = [browser(member_app) for _ in range(3)]
    assert first.get("/meeting/auth/me").status_code == 401
    # An unrelated browser-owned project or suggested privileges confer no membership.
    first.cookies.set("meeting_demo_session", "a" * 43)
    response = first.post("/meeting/verified/google/example?company=B&is_pm=true")
    response.raise_for_status()
    cookie = response.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("httponly", "secure", "samesite=lax", "path=/meeting"))
    me = first.get("/meeting/auth/me")
    assert me.headers["cache-control"] == "no-store"
    member_id = me.json()["member_id"]
    assert me.json() == {"member_id": member_id, "provider": "google", "company": None, "is_pm": False}
    login(returning, "google", "example")
    assert returning.get("/meeting/auth/me").json() == me.json()
    login(other, "naver", "example")
    assert other.get("/meeting/auth/me").json()["member_id"] != member_id
    login(other, "google", "different")
    assert other.get("/meeting/auth/me").json()["member_id"] != member_id


def test_logout_replacement_and_expiry_invalidate_bearers_on_server(member_app):
    import accounts

    client, replay = browser(member_app), browser(member_app)
    login(client)
    original = client.cookies[accounts.COOKIE]
    replay.cookies.set(accounts.COOKIE, original)
    login(client)
    assert replay.get("/meeting/auth/me").status_code == 401
    replacement = client.cookies[accounts.COOKIE]
    assert replacement != original
    assert client.post("/meeting/auth/logout", json={}, headers={"origin": "https://elsewhere.example"}).status_code == 403
    assert client.get("/meeting/auth/me").status_code == 200
    with meeting.database() as conn:
        rows = conn.execute("SELECT token_hash FROM meeting_member_sessions").fetchall()
        assert [row["token_hash"] for row in rows] == [hashlib.sha256(replacement.encode()).hexdigest()]
    replay.cookies.set(accounts.COOKIE, replacement)
    logged_out = client.post("/meeting/auth/logout", json={}, headers={"origin": "https://testserver"})
    assert logged_out.status_code == 204
    assert accounts.COOKIE not in client.cookies
    assert replay.get("/meeting/auth/me").status_code == 401
    login(client)
    with meeting.database() as conn:
        conn.execute("UPDATE meeting_member_sessions SET expires_at=now()-interval '1 second'")
    assert client.get("/meeting/auth/me").status_code == 401


def test_private_workspace_survives_logout_and_shared_ledger_requires_assignment(member_app):
    first, second = browser(member_app), browser(member_app)
    first.cookies.set("meeting_demo_session", "b" * 43)
    login(first, subject="one")
    login(second, subject="two")
    member_one = first.get("/meeting/auth/me").json()["member_id"]
    member_two = second.get("/meeting/auth/me").json()["member_id"]
    practice_one = first.post("/meeting/open").json()
    practice_two = second.post("/meeting/open").json()
    assert practice_one["decision"] == meeting.SEED["A"]
    assert practice_one["owner"] != practice_two["owner"]
    assert practice_one["owner"] != hashlib.sha256(("b" * 43).encode()).hexdigest()
    assert first.post("/meeting/open?company=B").status_code == 403
    with meeting.database() as conn:
        conn.execute("UPDATE meeting_demo_projects SET decision='practice note' WHERE owner_hash=%s",
                     (practice_one["owner"],))
    first.post("/meeting/auth/logout", json={}).raise_for_status()
    login(first, subject="one")
    assert first.post("/meeting/open?empty=true").json()["decision"] == "practice note"
    assign(member_one, "--company", "B")
    assert first.get("/meeting/auth/me").json()["is_pm"] is False
    assert first.post("/meeting/open?company=A").status_code == 403
    shared = first.post("/meeting/open?company=B").json()
    assert shared["decision"] == meeting.SEED["B"]
    assert shared["owner"] not in {practice_one["owner"], practice_two["owner"]}
    assert second.post("/meeting/open?company=B").status_code == 403
    assign(member_two, "--company", "B", "--pm", "yes")
    assert second.post("/meeting/open?empty=true").json() == shared
    assign(member_two, "--company", "none")
    assert second.get("/meeting/auth/me").json()["is_pm"] is True
    assert second.post("/meeting/open?company=B").status_code == 403
    assert second.post("/meeting/open").json()["owner"] == practice_two["owner"]
    assign(member_two, "--pm", "no")
    assert second.get("/meeting/auth/me").json()["is_pm"] is False
    second.post("/meeting/auth/logout", json={}).raise_for_status()
    login(second, subject="two")
    restored = second.get("/meeting/auth/me").json()
    assert restored == {"member_id": member_two, "provider": "google", "company": None, "is_pm": False}
    assert second.post("/meeting/open?company=B").status_code == 403
    assert second.post("/meeting/open").json()["owner"] == practice_two["owner"]


def test_concurrent_first_logins_share_one_member_and_one_durable_project(member_app):
    def open_as_member(_):
        with browser(member_app) as client:
            login(client)
            info = client.get("/meeting/auth/me").json()
            return (info["member_id"], client.post("/meeting/open").json()["owner"])

    with ThreadPoolExecutor(max_workers=4) as executor:
        identities = list(executor.map(open_as_member, range(4)))
    assert len(set(identities)) == 1
    with meeting.database() as conn:
        row = conn.execute("SELECT count(*) AS total, count(expires_at) AS expiring FROM meeting_demo_projects").fetchone()
        assert row == {"total": 1, "expiring": 0}


def test_installed_account_routes_reject_anonymous_browser(isolated_db):
    result = browser(production_app).get("/meeting/auth/me")
    assert result.status_code == 401
    assert result.headers["cache-control"] == "no-store"

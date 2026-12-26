"""Issue a real session for a synthetic, already verified subject inside the isolated DB."""
from uuid import uuid4

import httpx
from fastapi import Request, Response
from fastapi.testclient import TestClient

import accounts
import meeting
from main import app


def member_client(company=None, *, is_pm=False):
    client = TestClient(app, base_url="https://testserver")
    url = "/meeting/auth/google/callback"
    request = Request({"type": "http", "method": "GET", "scheme": "https",
                       "path": url, "headers": [(b"host", b"testserver")]})
    response = Response()
    with meeting.database() as conn:
        member = accounts.sign_in(conn, "google", str(uuid4()), response, request)
        if company or is_pm:
            conn.execute("UPDATE meeting_members SET company=%s, is_pm=%s WHERE member_id=%s",
                         (company, is_pm, member["member_id"]))
    client.cookies.extract_cookies(httpx.Response(
        200, headers=response.raw_headers, request=client.build_request("GET", url)))
    return client

"""Server-side Google and Naver sign-in for meeting members."""
import hashlib
import os
import re
import secrets
from functools import partial
from typing import Literal
from urllib.parse import urlencode, urlsplit

import requests
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.id_token import verify_oauth2_token

import meeting

router = APIRouter(prefix="/meeting/auth")
Provider = Literal["google", "naver"]
AUTHORIZE = {"google": "https://accounts.google.com/o/oauth2/v2/auth",
             "naver": "https://nid.naver.com/oauth2.0/authorize"}
TOKEN_URL = {"google": "https://oauth2.googleapis.com/token",
             "naver": "https://nid.naver.com/oauth2.0/token"}
FLOW_COOKIE = "meeting_oauth_browser"
FLOW_SECONDS = 600
RANDOM_TOKEN = re.compile(r"[a-zA-Z0-9_-]{43}")
HTTP_TIMEOUT = 8

DDL = """
CREATE TABLE IF NOT EXISTS meeting_oauth_flows (
    state_hash text PRIMARY KEY, provider text NOT NULL,
    browser_hash text NOT NULL, nonce_hash text NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS meeting_oauth_expiry ON meeting_oauth_flows(expires_at);
"""


def configuration(provider):
    if provider not in AUTHORIZE:
        return None
    origin = os.getenv("MEETING_PUBLIC_ORIGIN", "")
    try:
        url = urlsplit(origin)
        local_http = url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}
        if (not url.hostname or url.username is not None or url.password is not None
                or (url.scheme != "https" and not local_http)
                or origin != f"{url.scheme}://{url.netloc}"
                or any(c.isspace() or c == "\\" for c in origin)):
            return None
        # Accessing port validates the configured port number.
        _ = url.port
    except ValueError:
        return None
    client_id = os.getenv(provider.upper() + "_CLIENT_ID", "").strip()
    secret = os.getenv(provider.upper() + "_CLIENT_SECRET", "").strip()
    if client_id and secret:
        return origin, client_id, secret
    return None


def provider_available(provider):
    return configuration(provider) is not None


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def redirect(location):
    return RedirectResponse(location, status_code=303, headers={
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
    })


def failure(reason):
    return redirect("/meeting/?login_error=" + reason)


@router.get("/{provider}/start")
def start(provider: Provider, request: Request):
    config = configuration(provider)
    if not config:
        return failure("unavailable")
    origin, client_id, _ = config
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32) if provider == "google" else ""
    browser = request.cookies.get(FLOW_COOKIE, "")
    if not RANDOM_TOKEN.fullmatch(browser):
        browser = secrets.token_urlsafe(32)
    params = {"client_id": client_id, "redirect_uri": f"{origin}/meeting/auth/{provider}/callback",
              "response_type": "code", "state": state}
    if provider == "google":
        params.update(scope="openid profile", nonce=nonce)
    try:
        with meeting.database() as conn:
            conn.execute("DELETE FROM meeting_oauth_flows WHERE expires_at <= now()")
            conn.execute("""
                INSERT INTO meeting_oauth_flows(state_hash, provider, browser_hash, nonce_hash, expires_at)
                VALUES (%s, %s, %s, %s, now() + %s * interval '1 second')
            """, (digest(state), provider, digest(browser), digest(nonce), FLOW_SECONDS))
    except HTTPException:
        return failure("unavailable")
    response = redirect(AUTHORIZE[provider] + "?" + urlencode(params))
    response.set_cookie(FLOW_COOKIE, browser, path=f"/meeting/auth/{provider}", max_age=FLOW_SECONDS,
                        httponly=True, secure=origin.startswith("https://"), samesite="lax")
    return response


def json_object(response):
    if response.status_code != 200:
        raise ValueError("provider response")
    data = response.json()
    if not isinstance(data, dict) or "error" in data:
        raise ValueError("provider response")
    return data


def exchange(provider, config, code, state, nonce_hash):
    origin, client_id, secret = config
    body = {"grant_type": "authorization_code", "code": code, "client_id": client_id,
            "client_secret": secret, "redirect_uri": f"{origin}/meeting/auth/{provider}/callback"}
    if provider == "naver":
        body["state"] = state
    with requests.Session() as session:
        token = json_object(session.post(TOKEN_URL[provider], data=body, timeout=HTTP_TIMEOUT,
                                         allow_redirects=False))
        if provider == "google":
            cert_request = partial(GoogleRequest(session), timeout=HTTP_TIMEOUT, allow_redirects=False)
            claims = verify_oauth2_token(token["id_token"], cert_request, audience=client_id)
            nonce = claims.get("nonce")
            if not isinstance(nonce, str) or not secrets.compare_digest(digest(nonce), nonce_hash):
                raise ValueError("invalid nonce")
            if claims.get("azp", client_id) != client_id:
                raise ValueError("invalid authorized party")
            subject = claims.get("sub")
        else:
            access_token = token.get("access_token")
            if (not isinstance(access_token, str) or not access_token
                    or str(token.get("token_type", "")).lower() != "bearer"):
                raise ValueError("invalid Naver access token")
            profile = json_object(session.get("https://openapi.naver.com/v1/nid/me",
                                  headers={"Authorization": "Bearer " + access_token},
                                  timeout=HTTP_TIMEOUT, allow_redirects=False))
            if profile.get("resultcode") != "00" or not isinstance(profile.get("response"), dict):
                raise ValueError("invalid Naver profile")
            subject = profile["response"].get("id")
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 255:
        raise ValueError("invalid subject")
    return subject


@router.get("/{provider}/callback")
def callback(provider: Provider, request: Request):
    params = request.query_params
    # Uvicorn logs the request URL on response. Do not include a provider's code or state.
    request.scope["query_string"] = b""
    state = params.get("state", "")
    browser = request.cookies.get(FLOW_COOKIE, "")
    if not RANDOM_TOKEN.fullmatch(state) or not RANDOM_TOKEN.fullmatch(browser):
        return failure("expired")
    try:
        # Commit consumption before any provider call, including denied and failed attempts.
        with meeting.database() as conn:
            flow = conn.execute("""
                DELETE FROM meeting_oauth_flows
                WHERE state_hash=%s AND provider=%s AND browser_hash=%s AND expires_at>now()
                RETURNING nonce_hash
            """, (digest(state), provider, digest(browser))).fetchone()
    except HTTPException:
        return failure("unavailable")
    if not flow:
        return failure("expired")
    if "error" in params:
        return failure("canceled" if params["error"] == "access_denied" else "failed")
    config = configuration(provider)
    if not config:
        return failure("unavailable")
    code = params.get("code", "")
    if not code or len(code) > 4096:
        return failure("failed")
    try:
        subject = exchange(provider, config, code, state, flow["nonce_hash"])
    except (ValueError, TypeError, KeyError, GoogleAuthError, requests.RequestException):
        return failure("failed")

    import accounts
    response = redirect("/meeting/")
    try:
        with meeting.database() as conn:
            accounts.sign_in(conn, provider, subject, response, request)
    except HTTPException:
        return failure("unavailable")
    return response

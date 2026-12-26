"""Social login through the HTTP routes with local PostgreSQL and simulated providers."""
import hashlib
import json
import time
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from google.auth import crypt, jwt

import meeting
from main import app

ORIGIN = "https://meet.example.test"
AUTH = "/meeting/auth/"
AUTHORIZE = {"google": "https://accounts.google.com/o/oauth2/v2/auth",
             "naver": "https://nid.naver.com/oauth2.0/authorize"}
TOKEN = {"google": "https://oauth2.googleapis.com/token",
         "naver": "https://nid.naver.com/oauth2.0/token"}


@pytest.fixture
def site(isolated_db, monkeypatch):
    monkeypatch.setenv("MEETING_PUBLIC_ORIGIN", ORIGIN)
    for provider in AUTHORIZE:
        monkeypatch.setenv(provider.upper() + "_CLIENT_ID", provider + "-test-id")
        monkeypatch.setenv(provider.upper() + "_CLIENT_SECRET", provider + "-test-secret")
    return TestClient(app, base_url=ORIGIN, follow_redirects=False)


def start(site, provider):
    response = site.get(AUTH + provider + "/start", headers={"X-Forwarded-Host": "elsewhere.test"})
    assert response.status_code == 303
    target = response.headers["location"]
    assert target.split("?")[0] == AUTHORIZE[provider]
    query = {key: values[0] for key, values in parse_qs(urlsplit(target).query).items()}
    assert query["redirect_uri"] == ORIGIN + AUTH + provider + "/callback"
    assert query["client_id"] == provider + "-test-id" and query["response_type"] == "code"
    assert len(query["state"]) >= 32 and "client_secret" not in query
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "secure" in cookie
    assert response.headers["cache-control"] == "no-store"
    return query


def returned(site, provider, state, **params):
    return site.get(AUTH + provider + "/callback", params={"state": state, **params})


def assert_error(response, reason):
    assert response.status_code == 303
    assert response.headers["location"] == "/meeting/?login_error=" + reason
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "meeting_member_session=" not in response.headers.get("set-cookie", "")


@pytest.mark.parametrize(("variable", "value"), [
    ("GOOGLE_CLIENT_SECRET", ""), ("GOOGLE_CLIENT_ID", ""),
    ("NAVER_CLIENT_SECRET", ""), ("MEETING_PUBLIC_ORIGIN", ""),
    ("MEETING_PUBLIC_ORIGIN", "http://external.test"),
    ("MEETING_PUBLIC_ORIGIN", "https://site.test/other"),
])
def test_unconfigured_login_stays_on_meeting_page(site, monkeypatch, variable, value):
    monkeypatch.setenv(variable, value)
    provider = "naver" if variable.startswith("NAVER") else "google"
    assert_error(site.get(AUTH + provider + "/start"), "unavailable")


def reply(request, payload, status=200):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(payload).encode()
    response.url = request.url
    return response


def naver(monkeypatch, flow, profile):
    def serve(session, request, **kwargs):
        if request.url == TOKEN["naver"]:
            assert request.method == "POST"
            body = parse_qs(request.body)
            assert body["code"] == ["test-code"] and body["state"] == [flow["state"]]
            assert body["client_secret"] == ["naver-test-secret"]
            return reply(request, {"access_token": "mock-naver-token", "token_type": "bearer"})
        assert request.url == "https://openapi.naver.com/v1/nid/me"
        assert request.headers["Authorization"] == "Bearer mock-naver-token"
        return reply(request, profile)

    monkeypatch.setattr(requests.Session, "send", serve)


def test_naver_uses_server_profile_and_rejects_reused_flow(site, monkeypatch):
    flow = start(site, "naver")
    naver(monkeypatch, flow, {"resultcode": "00", "response": {"id": "fake-naver-subject"}})
    cookie = next(iter(site.cookies.jar))
    result = returned(site, "naver", flow["state"], code="test-code", sub="untrusted")
    assert result.status_code == 303 and result.headers["location"] == "/meeting/"
    assert site.get(AUTH + "me").json()["provider"] == "naver"
    with meeting.database() as conn:
        stored = conn.execute("SELECT subject_hash FROM meeting_members WHERE provider='naver'").fetchone()
    assert stored["subject_hash"] == hashlib.sha256(b"fake-naver-subject").hexdigest()
    site.cookies.jar.set_cookie(cookie)
    assert_error(returned(site, "naver", flow["state"], code="test-code"), "expired")


@pytest.fixture(scope="module")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.mark.parametrize("invalid", [None, "nonce", "iss", "aud", "azp", "exp", "signature", "sub"])
def test_google_checks_signed_identity_before_sign_in(site, monkeypatch, signing_key, invalid):
    flow = start(site, "google")
    assert len(flow["nonce"]) >= 32 and flow["scope"] == "openid profile"
    now = int(time.time())
    claims = {"iss": "https://accounts.google.com", "sub": "fake-google-subject",
              "aud": "google-test-id", "azp": "google-test-id", "iat": now - 30, "exp": now + 300, "nonce": flow["nonce"]}
    if invalid in claims:
        claims[invalid] = {"exp": now - 5, "sub": ""}.get(invalid, "mismatch")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048) if invalid == "signature" else signing_key
    token = jwt.encode(crypt.RSASigner(key, "fake-key"), claims).decode()
    public_key = signing_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()

    def serve(session, request, **kwargs):
        if request.url == TOKEN["google"]:
            body = parse_qs(request.body)
            assert request.method == "POST" and body["redirect_uri"] == [flow["redirect_uri"]]
            assert body["client_secret"] == ["google-test-secret"] and body["code"] == ["test-code"]
            return reply(request, {"id_token": token})
        assert request.url == "https://www.googleapis.com/oauth2/v1/certs"
        return reply(request, {"fake-key": public_key})

    monkeypatch.setattr(requests.Session, "send", serve)
    result = returned(site, "google", flow["state"], code="test-code")
    if invalid:
        assert_error(result, "failed")
        assert site.get(AUTH + "me").status_code == 401
    else:
        assert result.status_code == 303 and result.headers["location"] == "/meeting/"
        assert site.get(AUTH + "me").json()["provider"] == "google"


def test_wrong_browser_or_provider_cannot_consume_state(site):
    flow = start(site, "google")
    other = TestClient(app, base_url=ORIGIN, follow_redirects=False)
    assert_error(returned(other, "google", flow["state"], code="unused"), "expired")
    browser = next(iter(site.cookies.jar))
    site.cookies.set(browser.name, browser.value, domain=browser.domain, path="/meeting/auth/naver")
    assert_error(returned(site, "naver", flow["state"], code="unused"), "expired")
    assert_error(returned(site, "google", flow["state"], error="access_denied"), "canceled")
    assert_error(returned(site, "google", flow["state"], code="unused"), "expired")


def test_expired_flow_cannot_sign_in(site):
    flow = start(site, "naver")
    with meeting.database() as conn:
        conn.execute("UPDATE meeting_oauth_flows SET expires_at = now() - interval '1 second'")
    assert_error(returned(site, "naver", flow["state"], code="unused"), "expired")


@pytest.mark.parametrize("profile", [{"resultcode": "99", "response": {"id": "ignored"}},
                                     {"resultcode": "00", "response": {}},
                                     {"resultcode": "00", "response": []}])
def test_naver_invalid_profile_preserves_current_account(site, monkeypatch, profile):
    initial = start(site, "naver")
    naver(monkeypatch, initial, {"resultcode": "00", "response": {"id": "fake-existing-subject"}})
    assert returned(site, "naver", initial["state"], code="test-code").headers["location"] == "/meeting/"
    member = site.get(AUTH + "me").json()
    flow = start(site, "naver")
    naver(monkeypatch, flow, profile)
    assert_error(returned(site, "naver", flow["state"], code="test-code"), "failed")
    assert site.get(AUTH + "me").json() == member


def test_provider_network_failure_consumes_flow_and_returns_recoverable_error(site, monkeypatch):
    flow = start(site, "google")

    def offline(session, request, **kwargs):
        raise requests.Timeout()

    monkeypatch.setattr(requests.Session, "send", offline)
    assert_error(returned(site, "google", flow["state"], code="test-code"), "failed")
    assert_error(returned(site, "google", flow["state"], code="test-code"), "expired")
    assert site.get(AUTH + "me").status_code == 401


def test_state_browser_and_nonce_are_stored_as_hashes(site):
    flow = start(site, "google")
    browser = next(iter(site.cookies.jar)).value
    with meeting.database() as conn:
        row = conn.execute("SELECT state_hash, browser_hash, nonce_hash FROM meeting_oauth_flows").fetchone()
    assert row == {
        "state_hash": hashlib.sha256(flow["state"].encode()).hexdigest(),
        "browser_hash": hashlib.sha256(browser.encode()).hexdigest(),
        "nonce_hash": hashlib.sha256(flow["nonce"].encode()).hexdigest(),
    }

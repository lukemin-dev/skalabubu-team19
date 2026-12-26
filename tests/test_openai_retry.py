import asyncio
from contextlib import asynccontextmanager

import httpx
import pytest

import openai_retry as retry


@pytest.mark.parametrize("statuses,body,expected", [
    ([429] * 5 + [200], {}, 6),
    ([503] * 6, {}, 6),
    ([500, 502, 504, 200], {}, 4),
    ([429], {"error": {"code": "insufficient_quota"}}, 1),
    ([429], {"error": {"type": "billing_hard_limit_reached"}}, 1),
    ([400], {}, 1), ([401], {}, 1), ([403], {}, 1), ([422], {}, 1),
    ([501], {}, 1),
])
def test_http_retries_transient_responses(monkeypatch, statuses, body, expected):
    requests, waits = [], []
    def handle(request):
        requests.append(request)
        return httpx.Response(statuses[len(requests)-1], headers={"Retry-After": "1"}, json=body)
    async def sleep(delay):
        waits.append(delay)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(retry.httpx, "AsyncClient", lambda **kwargs: client)
    monkeypatch.setattr(retry.asyncio, "sleep", sleep)
    assert retry.post("/test", b"payload", {}, 18, 100)[0] == statuses[-1]
    assert len(requests) == expected and all(r.content == b"payload" for r in requests)
    assert len(waits) == expected - 1 and all(1 <= w <= 1.2 for w in waits)


def test_long_retry_after_is_not_retried_early():
    assert retry.retry_delay(0, {"Retry-After": "120"}, b"limited", 4) is None


def test_network_timeout_then_success(monkeypatch):
    attempts = []
    def handle(request):
        attempts.append(1)
        if len(attempts) == 1:
            raise httpx.ReadTimeout("busy")
        return httpx.Response(200, content=b"done")
    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(retry.httpx, "AsyncClient", lambda **kwargs: client)
    monkeypatch.setattr(retry, "retry_delay", lambda *args: 0)
    assert retry.post("/test", b"", {}, 4, 100) == (200, b"done")
    assert len(attempts) == 2


def test_deadline_cancels_slow_response_without_retry(monkeypatch):
    attempts = []
    async def handle(request):
        attempts.append(1)
        await asyncio.sleep(2)
        return httpx.Response(200)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(retry.httpx, "AsyncClient", lambda **kwargs: client)
    with pytest.raises(TimeoutError):
        retry.post("/test", b"", {}, .03, 100)
    assert attempts == [1]


def test_realtime_handshake_retries_only_before_audio(monkeypatch):
    from websockets.datastructures import Headers
    from websockets.exceptions import InvalidStatus
    from websockets.http11 import Response
    import meeting_voice

    attempts = []
    @asynccontextmanager
    async def connect(*args, **kwargs):
        attempts.append(1)
        if len(attempts) < 6:
            raise InvalidStatus(Response(503, "Busy", Headers(), b"{}"))
        yield "connected"

    async def exercise():
        with pytest.raises(TimeoutError):
            async with meeting_voice.open_realtime("test") as connection:
                assert connection == "connected"
                raise TimeoutError("session lost after audio")
    monkeypatch.setattr(meeting_voice, "connect", connect)
    monkeypatch.setattr(meeting_voice, "retry_delay", lambda *args: 0)
    asyncio.run(exercise())
    assert len(attempts) == 6


def test_live_budget_is_shared_by_all_model_calls(isolated_db, monkeypatch):
    import time
    import meeting_voice
    from member_helpers import member_client
    client = member_client(is_pm=True)
    client.post("/meeting/api/session", json={"empty": True, "company": "A"}).raise_for_status()
    sampled = []
    def transcribe(owner, data, live):
        sampled.append(retry.request_deadline(30) - time.monotonic())
        return {"text": "회의", "model": "test"}
    monkeypatch.setattr(meeting_voice, "transcribe", transcribe)
    for ms in ("250", "100000", "0"):
        client.post("/meeting/api/transcribe?live=true", content=b"wav",
                    headers={"Content-Type": "audio/wav", "X-Meeting-Budget-Ms": ms}).raise_for_status()
    assert 0 < sampled[0] <= .25 and 3 < sampled[1] <= 4 and sampled[2] <= 0


def test_backoff_respects_server_ms_http_date_and_remaining_budget(monkeypatch):
    from email.utils import formatdate
    monkeypatch.setattr(retry.time, "time", lambda: 1_800_000_000)
    monkeypatch.setattr(retry.random, "uniform", lambda *_: .1)
    assert retry.retry_delay(0, {"retry-after-ms": "1500"}, b"", 2) == 1.6
    when = formatdate(1_800_000_002, usegmt=True)
    assert retry.retry_delay(0, {"Retry-After": when}, b"", 3) == 2.1
    assert retry.retry_delay(0, {"Retry-After": when}, b"", 2) is None
    assert retry.retry_delay(3, {}, b"", 5) == pytest.approx(1.7)


def test_cancelled_inference_never_restarts(monkeypatch):
    attempts = []
    async def handle(request):
        attempts.append(1)
        raise asyncio.CancelledError()
    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(retry.httpx, "AsyncClient", lambda **kwargs: client)
    with pytest.raises(asyncio.CancelledError):
        retry.post("/test", b"", {}, 2, 100)
    assert attempts == [1]

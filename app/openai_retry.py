"""Bound retries for OpenAI inference and pre-audio WebSocket handshakes."""
import asyncio
from contextvars import ContextVar
from email.utils import parsedate_to_datetime
import json
import math
import random
import time

import httpx
from fastapi import Request


MAX_RETRIES = 5
TRANSIENT_STATUS = {429, 500, 502, 503, 504}
live_deadline = ContextVar("live_deadline", default=None)


async def live_request_budget(request: Request):
    raw = request.headers.get("X-Meeting-Budget-Ms")
    if raw is None and request.query_params.get("live") != "true":
        yield
        return
    try:
        ms = min(4000, max(0, int(raw))) if raw is not None else 4000
    except ValueError:
        ms = 0
    token = live_deadline.set(time.monotonic() + ms / 1000)
    try:
        yield
    finally:
        live_deadline.reset(token)


def request_deadline(timeout):
    deadline = time.monotonic() + timeout
    live = live_deadline.get()
    return min(deadline, live) if live is not None else deadline


def retry_delay(attempt, headers, body, remaining):
    if attempt >= MAX_RETRIES:
        return None
    try:
        error = json.loads(body)["error"]
        if isinstance(error, dict) and any(error.get(k) in ("insufficient_quota", "billing_hard_limit_reached")
                                           for k in ("code", "type")):
            return None
    except (ValueError, KeyError, TypeError, UnicodeError):
        pass
    raw_ms = headers.get("retry-after-ms")
    raw = headers.get("Retry-After")
    try:
        delay = float(raw_ms) / 1000 if raw_ms is not None else float(raw)
    except (TypeError, ValueError):
        try:
            delay = parsedate_to_datetime(raw).timestamp() - time.time()
        except (TypeError, ValueError, OverflowError, AttributeError):
            delay = .2 * 2**attempt
    if not math.isfinite(delay):
        return None
    delay = max(0, delay) + random.uniform(0, .2)
    return delay if delay < remaining else None


async def _post(path, body, headers, timeout, limit):
    deadline = request_deadline(timeout)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("OpenAI request deadline elapsed")
    # Includes connecting, reading the entire body, every backoff and all retries.
    async with asyncio.timeout(remaining), httpx.AsyncClient(trust_env=False) as client:
        for attempt in range(MAX_RETRIES + 1):
            try:
                async with client.stream("POST", "https://api.openai.com" + path, content=body, headers=headers,
                                         timeout=min(timeout, deadline - time.monotonic())) as response:
                    status = response.status_code
                    cap = limit if status == 200 else 4096
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk[:cap - len(data)])
                        if len(data) >= cap:
                            break
                if status not in TRANSIENT_STATUS:
                    return status, bytes(data)
                delay = retry_delay(attempt, response.headers, data, deadline - time.monotonic())
                if delay is None:
                    return status, bytes(data)
            except (httpx.TimeoutException, httpx.ReadError, httpx.WriteError, httpx.RemoteProtocolError) as error:
                delay = retry_delay(attempt, {}, b"", deadline - time.monotonic())
                if delay is None:
                    raise OSError("OpenAI connection interrupted") from error
            except httpx.HTTPError as error:
                raise OSError("OpenAI request failed") from error
            await asyncio.sleep(delay)


def post(path, body, headers, timeout, limit):
    return asyncio.run(_post(path, body, headers, timeout, limit))

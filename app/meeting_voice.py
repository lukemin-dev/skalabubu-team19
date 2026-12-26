"""Transcribe a single, presenter-initiated Korean utterance without storing the audio."""
import asyncio
import base64
from contextlib import AsyncExitStack, asynccontextmanager
import http.client
import io
import json
import math
import os
import secrets
import struct
import threading
from datetime import date
from decimal import Decimal
from typing import NamedTuple
from uuid import UUID
import wave

from anyio import CancelScope
from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import Field
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus, WebSocketException
from openai_retry import MAX_RETRIES, TRANSIENT_STATUS, live_request_budget, post, retry_delay
from starlette.concurrency import run_in_threadpool

from meeting import Payload, approved_decisions, database, no_store, owner_hash, project, reserve_calls, same_origin

from usage import remember_transcript

router = APIRouter(prefix="/meeting/api")
http_checks = [Depends(same_origin), Depends(no_store), Depends(live_request_budget)]
SAMPLE_RATE = 16000
MAX_FRAMES = 12 * SAMPLE_RATE
MAX_BYTES = MAX_FRAMES * 2 + 4096
MODEL = "gpt-transcribe"


def clean_wav(data):
    """Validate the stream and send only decoded audio frames to the provider."""
    try:
        with wave.open(io.BytesIO(data), "rb") as source:
            frames = source.getnframes()
            if (source.getnchannels() != 1 or source.getsampwidth() != 2
                    or source.getframerate() != SAMPLE_RATE or source.getcomptype() != "NONE"
                    or not SAMPLE_RATE // 4 <= frames <= MAX_FRAMES):
                raise ValueError
            pcm = source.readframes(frames)
            if len(pcm) != frames * 2:
                raise ValueError
    except (EOFError, OSError, ValueError, struct.error, wave.Error):
        raise HTTPException(422, "0.25~12초 길이의 16kHz 모노 WAV가 필요합니다.") from None
    out = io.BytesIO()
    with wave.open(out, "wb") as target:
        target.setparams((1, 2, SAMPLE_RATE, frames, "NONE", "not compressed"))
        target.writeframes(pcm)
    return out.getvalue()


def trim_capture_silence(wav, *, live=False):
    """Remove a long mic-start pad while retaining quiet word onsets and endings."""
    with wave.open(io.BytesIO(wav), "rb") as src:
        pcm = src.readframes(src.getnframes())
    # The validated format is signed little-endian 16-bit mono.
    onset = next((i for i, (v,) in enumerate(struct.iter_unpack("<h", pcm)) if abs(v) >= 48), None)
    if onset is None or (not live and onset < SAMPLE_RATE // 4):
        return wav
    frames = len(pcm) // 2
    last = next(i for i in range(frames - 1, onset - 1, -1)
                if abs(struct.unpack_from("<h", pcm, i * 2)[0]) >= 48)
    # AudioWorklet blocks can begin a few milliseconds apart on the same sound.
    # Align live clips to their signal and preserve the capture's quiet consonant margins.
    lead, tail = 2400, 5600
    start = max(0, onset - lead)
    end = min(frames, last + 1 + tail)
    data = pcm[start * 2:end * 2]
    if live:
        data = bytes(2 * max(0, lead - onset)) + data + bytes(2 * max(0, last + 1 + tail - frames))
        if len(data) > MAX_FRAMES * 2:
            return wav
    out = io.BytesIO()
    with wave.open(out, "wb") as dst:
        dst.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        dst.writeframes(data)
    return out.getvalue()


def provider_key():
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise HTTPException(503, "음성 서비스가 설정되지 않았습니다.")
    return key


class VoiceReservation(NamedTuple):
    seconds: Decimal
    decision_text: str
    meeting_number: int
    month: date


def reserve_voice(owner, seconds, *, count_call=True, minimum=0):
    with database() as conn:
        current = project(conn, owner)
        available = max(Decimal(0), current["seconds_limit"] - current["seconds_used"])
        granted = min(seconds, available)
        if available <= 0 or granted < minimum:
            raise HTTPException(429, "음성 사용 한도에 도달했습니다. 글로 입력해 주세요.")
        if count_call:
            reserve_calls(conn, current)
        if granted:
            conn.execute("UPDATE meeting_demo_projects SET seconds_used=seconds_used+%s WHERE owner_hash=%s",
                         (granted, owner))
        return VoiceReservation(granted, " ".join(approved_decisions(current)),
                                current["meeting_number"], current["usage_month"])


def release_seconds(owner, seconds, month):
    if seconds:
        with database() as conn:
            conn.execute("""
                UPDATE meeting_demo_projects SET seconds_used=GREATEST(0, seconds_used-%s)
                WHERE owner_hash=%s AND usage_month=%s
            """, (seconds, owner, month))


def transcribe(owner, audio, live=False):
    clean = clean_wav(audio)
    key = provider_key()
    with wave.open(io.BytesIO(clean), "rb") as recording:
        seconds = Decimal(recording.getnframes()) / SAMPLE_RATE
    reservation = reserve_voice(owner, seconds, minimum=Decimal(".25"))
    granted = reservation.seconds
    try:
        if granted < seconds:
            with wave.open(io.BytesIO(clean), "rb") as src:
                pcm = src.readframes(int(granted * SAMPLE_RATE))
            out = io.BytesIO()
            with wave.open(out, "wb") as dst:
                dst.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
                dst.writeframes(pcm)
            clean = out.getvalue()
        clean = trim_capture_silence(clean, live=live)
        result = transcribe_with_fallback(key, owner, clean, transcription_prompt(reservation.decision_text))
        remember_transcript(owner, reservation.meeting_number, result["text"])
        return result
    except Exception:
        release_seconds(owner, granted, reservation.month)
        raise


def transcribe_with_fallback(key, owner, audio, prompt):
    primary, score = file_transcription(key, audio, prompt, MODEL)
    # Log probabilities are a signal for an optional second listen, never a rewrite rule.
    if score is None or score >= math.log(0.8):
        return primary
    try:
        with database() as conn:
            reserve_calls(conn, project(conn, owner))
        alternate, confidence = file_transcription(key, audio, prompt, "gpt-4o-transcribe")
    except HTTPException as e:
        if e.status_code in (422, 429, 502):
            return primary
        raise
    if confidence is not None and confidence >= math.log(0.82) and confidence - score >= 0.07:
        return alternate
    return primary


def project_terms(decision):
    terms = []
    if any(word in decision for word in ("출시", "정식", "배포", "운영 버전")):
        terms.extend(("출시본", "정식판", "운영 버전"))
    terms.extend(word for word in ("로그인", "구글", "카카오", "계정", "결제", "교육", "시연", "배포")
                 if word in decision)
    return terms


def transcription_prompt(decision):
    terms = project_terms(decision)
    glossary = "회의 안건에 나오는 단어: " + ", ".join(terms) + ". " if terms else ""
    return glossary + "발화의 단어와 조사를 있는 그대로 받아 적습니다."


def file_transcription(key, clean, prompt, model):
    boundary = secrets.token_hex(24)
    pieces = []
    fields = {"model": model, "language": "ko", "response_format": "json",
              "temperature": "0", "include[]": "logprobs", "prompt": prompt}
    for name, value in fields.items():
        pieces.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    pieces.extend([f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="speech.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode(),
                   clean, f'\r\n--{boundary}--\r\n'.encode()])
    try:
        status, data = post("/v1/audio/transcriptions", b"".join(pieces),
                            {"Authorization": "Bearer " + key, "Content-Type": "multipart/form-data; boundary=" + boundary},
                            30 if model == MODEL else 2, 64000)
        if status != 200:
            raise HTTPException(502, "받아쓰기에 실패했습니다. 다시 녹음하거나 직접 입력해 주세요.")
        result = json.loads(data)
        text = result.get("text") if isinstance(result, dict) else None
    except (OSError, ValueError, http.client.HTTPException):
        raise HTTPException(502, "전사 서비스 응답을 확인할 수 없습니다.") from None
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > 1200:
        raise HTTPException(422, "발언을 읽을 수 없습니다. 다시 녹음하거나 직접 입력해 주세요.")
    return {"text": text.strip(), "model": model}, transcription_confidence(result.get("logprobs"))


def transcription_confidence(tokens):
    # A single uncertain verb can invert an otherwise confident transcription.
    values = sorted(item["logprob"] for item in tokens or []
                    if isinstance(item, dict) and type(item.get("logprob")) in (float, int)
                    and math.isfinite(item["logprob"]) and item["logprob"] <= 0)
    weakest = values[:math.ceil(len(values) / 4)]
    return sum(weakest) / len(weakest) if weakest else None


@router.post("/transcribe", dependencies=http_checks)
async def transcribe_audio(request: Request, live: bool = False):
    owner = owner_hash(request)
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "audio/wav":
        raise HTTPException(415, "WAV 음성으로 요청해 주세요.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "한 발언은 최대 12초입니다.")
        data.extend(chunk)
    return await run_in_threadpool(transcribe, owner, bytes(data), live)


class SpeechRequest(Payload):
    id: UUID


def synthesize(key, text):
    body = json.dumps({"model": "gpt-4o-mini-tts", "voice": "nova", "input": text,
                       "response_format": "mp3"}).encode()
    try:
        status, data = post("/v1/audio/speech", body, {"Authorization": "Bearer " + key,
                            "Content-Type": "application/json"}, 30, 2_000_001)
        if status != 200:
            raise HTTPException(502, "음성을 만들지 못했습니다. 근거 카드를 확인해 주세요.")
        if not data or len(data) > 2_000_000:
            raise HTTPException(502, "안내 음성을 읽지 못했습니다.")
        return data
    except (OSError, http.client.HTTPException):
        raise HTTPException(502, "음성 서비스에 연결하지 못했습니다.") from None


class DecisionSpeechRequest(Payload):
    revision: int = Field(ge=1, strict=True)
    decision: str = Field(min_length=1, max_length=300)


@router.post("/speak/decision", dependencies=http_checks)
def prepare_decision_speech(body: DecisionSpeechRequest, request: Request):
    from admin import policy
    with database() as conn:
        current = project(conn, owner_hash(request))
        if (body.revision != current["revision"] or body.decision not in approved_decisions(current)
                or policy(conn, current["company"])["mode"] != "auto_voice"):
            raise HTTPException(409, "현재 승인된 합의와 음성 설정을 다시 확인해 주세요.")
        key = provider_key()
        reserve_calls(conn, current)
    speech = synthesize(key, f"{body.decision} 이 합의와 방금 제안이 다릅니다.")
    return Response(speech, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


@router.post("/speak", dependencies=http_checks)
def speak(body: SpeechRequest, request: Request):
    owner = owner_hash(request)
    with database() as conn:
        current = project(conn, owner)
        row = conn.execute("SELECT say, status FROM meeting_demo_proposals WHERE owner_hash=%s AND id=%s",
                           (owner, body.id)).fetchone()
        if not row:
            raise HTTPException(404, "제안을 찾을 수 없습니다.")
        if row["status"] != "open" or not row["say"]:
            raise HTTPException(409, "지금 읽을 안내가 없습니다.")
        key = provider_key()
        reserve_calls(conn, current)
    return Response(synthesize(key, row["say"]), media_type="audio/mpeg",
                    headers={"Cache-Control": "no-store"})


_cue = None
_cue_lock = threading.Lock()


@router.get("/speak/cue", dependencies=http_checks)
def fixed_cue(request: Request):
    """Call once when entering the meeting to prewarm the non-sensitive fixed phrase."""
    global _cue
    owner = owner_hash(request)
    with _cue_lock:
        with database() as conn:
            current = project(conn, owner)
            if _cue is None:
                key = provider_key()
                reserve_calls(conn, current)
        if _cue is None:
            _cue = synthesize(key, "잠깐만요.")
    return Response(_cue, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"})


def live_session(decision=""):
    transcription = {"model": "gpt-live-transcribe", "language": "ko"}
    terms = project_terms(decision)
    if terms:
        transcription["keywords"] = terms
    return {"type": "session.update", "session": {"type": "transcription", "audio": {"input": {
        "format": {"type": "audio/pcm", "rate": 24000}, "turn_detection": None,
        "transcription": transcription
    }}}}


class LiveInputError(Exception):
    pass


async def captions(browser, provider):
    partial = ""
    while True:
        event = json.loads(await provider.recv())
        kind = event["type"]
        if kind == "conversation.item.input_audio_transcription.delta":
            if event.get("delta"):
                partial += event["delta"]
                if len(partial) > 4000:
                    raise LiveInputError("한 발언의 자막이 너무 깁니다.")
                await browser.send_json({"type": "partial", "text": partial})
        elif kind == "conversation.item.input_audio_transcription.completed":
            text = event.get("transcript")
            if not isinstance(text, str) or not text.strip() or len(text) > 1200:
                raise LiveInputError("발언을 읽지 못했습니다. 다시 말하거나 직접 입력해 주세요.")
            return text.strip()
        elif kind == "error" or kind.endswith(".failed"):
            raise LiveInputError("실시간 자막 서비스가 발언을 처리하지 못했습니다.")


async def stream_turn(browser, provider, owner, first, already_counted):
    # The first connection reserves its initial call; subsequent turns reserve on first audio.
    billed = Decimal(0)
    refundable = {}
    meeting_number = None
    frames = 0
    done = False
    reader = asyncio.create_task(captions(browser, provider))
    try:
        message = first
        while True:
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(message.get("code", 1000))
            pcm = message.get("bytes")
            if pcm is None:
                if (message.get("text") is None or json.loads(message["text"]) != {"type": "commit"}
                        or frames < 2400):
                    raise LiveInputError("0.1초 이상 녹음한 뒤 commit을 보내 주세요.")
                cutoff = False
                break
            if not pcm or len(pcm) % 2 or len(pcm) > 48_000 or frames + len(pcm)//2 > 24_000*12:
                raise LiveInputError("24kHz 모노 PCM16을 한 번에 최대 1초, 발언당 12초까지 보내 주세요.")
            next_frames = frames + len(pcm)//2
            # Difference of cumulative values avoids billing drift between small chunks.
            charge = (Decimal(next_frames)/24000).quantize(Decimal(".000001")) - billed
            try:
                reservation = await run_in_threadpool(reserve_voice, owner, charge,
                                                      count_call=not (already_counted or frames))
            except HTTPException as exc:
                if exc.status_code == 429 and frames >= 2400:
                    cutoff = True
                    break
                raise
            if meeting_number is None:
                meeting_number = reservation.meeting_number
            granted = reservation.seconds
            billed += granted
            refundable[reservation.month] = refundable.get(reservation.month, Decimal(0)) + granted
            cutoff = granted < charge
            if cutoff:
                pcm = pcm[:int(granted * 24000)*2]
            frames += len(pcm)//2
            await provider.send(json.dumps({"type": "input_audio_buffer.append",
                                            "audio": base64.b64encode(pcm).decode("ascii")}))
            if cutoff:
                if frames < 2400:
                    raise LiveInputError("잔여 시간이 실시간 전사에 부족합니다. 글로 입력해 주세요.")
                break
            if reader.done():
                await reader
                raise LiveInputError("발언이 끝나기 전에 자막이 종료되었습니다.")
            message = await asyncio.wait_for(browser.receive(), timeout=20)
        await provider.send('{"type":"input_audio_buffer.commit"}')
        text = await asyncio.wait_for(reader, timeout=25)
        await run_in_threadpool(remember_transcript, owner, meeting_number, text)
        done = True
        await browser.send_json({"type": "final", "text": text})
        return cutoff
    finally:
        # WebSocket teardown can cancel the request while the pending audio is refunded.
        with CancelScope(shield=True):
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
            if not done:
                for month, seconds in refundable.items():
                    await run_in_threadpool(release_seconds, owner, seconds, month)


@asynccontextmanager
async def open_realtime(key):
    async with AsyncExitStack() as stack:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 10
        async with asyncio.timeout_at(deadline):
            for attempt in range(MAX_RETRIES + 1):
                try:
                    provider = await stack.enter_async_context(connect(
                        "wss://api.openai.com/v1/realtime?intent=transcription",
                        additional_headers={"Authorization": "Bearer " + key},
                        open_timeout=deadline - loop.time(), close_timeout=2, max_size=1_000_000))
                    break
                except InvalidStatus as exc:
                    response = exc.response
                    if response.status_code not in TRANSIENT_STATUS:
                        raise
                    delay = retry_delay(attempt, response.headers, response.body, deadline - loop.time())
                    if delay is None:
                        raise
                except (TimeoutError, ConnectionResetError):
                    delay = retry_delay(attempt, {}, b"", deadline - loop.time())
                    if delay is None:
                        raise
                await asyncio.sleep(delay)
        yield provider


@router.websocket("/live")
async def realtime(browser: WebSocket):
    """Send 24kHz mono PCM16 binary chunks, then {"type":"commit"} per utterance."""
    # Resolve browser origin through the same HTTPS ingress rules as the HTTP routes.
    request = Request({**browser.scope, "type": "http", "method": "GET",
                       "scheme": "https" if browser.url.scheme == "wss" else "http"})
    try:
        same_origin(request)
        owner = await run_in_threadpool(owner_hash, request)
    except HTTPException:
        await browser.close(code=1008)
        return
    await browser.accept()
    try:
        key = provider_key()
        reservation = await run_in_threadpool(reserve_voice, owner, 0)
        async with open_realtime(key) as provider:
            await provider.send(json.dumps(live_session(reservation.decision_text)))
            async with asyncio.timeout(10):
                while True:
                    event = json.loads(await provider.recv())
                    if event["type"] == "session.updated":
                        break
                    if event["type"] == "error":
                        raise LiveInputError("실시간 자막 설정을 적용할 수 없습니다.")
            first_turn = True
            while True:
                first = await asyncio.wait_for(browser.receive(), timeout=30)
                if first["type"] == "websocket.disconnect":
                    return
                if await run_in_threadpool(owner_hash, request) != owner:
                    raise HTTPException(403, "장부 접근 권한이 변경되었습니다.")
                if await stream_turn(browser, provider, owner, first, first_turn):
                    await browser.close(code=1000, reason="음성 한도 소진")
                    return
                first_turn = False
    except WebSocketDisconnect:
        return
    except (OSError, TimeoutError, WebSocketException, HTTPException, LiveInputError, ValueError, KeyError) as exc:
        detail = (exc.detail if isinstance(exc, HTTPException) else str(exc) if isinstance(exc, LiveInputError)
                  else "실시간 자막 연결이 끝났습니다. 다시 연결하거나 파일로 전사해 주세요.")
        await browser.send_json({"type": "error", "detail": detail})
        await browser.close(code=1008 if isinstance(exc, (LiveInputError, HTTPException, ValueError)) else 1011)

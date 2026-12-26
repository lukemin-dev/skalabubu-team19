from datetime import date
import io
import wave

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from main import app
from member_helpers import member_client
from meeting_voice import clean_wav
from test_meeting_ledger import ledger



def sample(frames, rate=16000):
    stream = io.BytesIO()
    with wave.open(stream, "wb") as out:
        out.setparams((1, 2, rate, frames, "NONE", "not compressed"))
        out.writeframes(b"\x01\x00" * frames)
    return stream.getvalue()


def test_clean_wav():
    data = sample(16000)
    assert clean_wav(data + b"ignored metadata") == data


@pytest.mark.parametrize("invalid", [b"", sample(16000)[:-32], sample(1), sample(192001), sample(16000, 44100)])
def test_invalid_recordings(invalid):
    with pytest.raises(HTTPException) as error:
        clean_wav(invalid)
    assert error.value.status_code == 422


def test_short_recording_is_rejected_before_provider_configuration(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    client = TestClient(app)
    monkeypatch.setattr("meeting_voice.owner_hash", lambda request: "validated-project")
    headers = {"Content-Type": "audio/wav"}
    short = client.post("/meeting/api/transcribe", content=sample(3999), headers=headers)
    assert short.status_code == 422 and "0.25" in short.json()["detail"]
    valid = client.post("/meeting/api/transcribe", content=sample(4000), headers=headers)
    assert valid.status_code == 503 and "설정" in valid.json()["detail"]


def test_session_required_for_voice():
    response = TestClient(app).post("/meeting/api/transcribe", content=sample(16000),
                                    headers={"Content-Type": "audio/wav"})
    assert response.status_code == 401


def test_browser_origin_behind_tls_ingress(monkeypatch):
    from starlette.requests import Request
    from meeting import public_scheme, same_origin

    public = "https://hack2026-team19.pre-skala.com"
    monkeypatch.setenv("MEETING_PUBLIC_ORIGIN", public)
    request = Request({"type": "http", "method": "POST", "path": "/meeting/api/session",
                       "scheme": "http", "headers": [(b"host", b"app:8080"), (b"origin", public.encode())]})
    same_origin(request)
    assert public_scheme(request) == "https"
    foreign = Request({**request.scope, "headers": [(b"origin", b"https://example.invalid")]})
    with pytest.raises(HTTPException) as error:
        same_origin(foreign)
    assert error.value.status_code == 403


def test_transcription_hints_use_only_the_current_projects_vocabulary(ledger, monkeypatch):
    import meeting_voice as voice
    from meeting import database

    received = []
    monkeypatch.setenv("OPENAI_API_KEY", "test-fixture")
    def capture(key, audio, prompt, model):
        received.append(prompt)
        return {"text": "테스트", "model": model}, 0
    monkeypatch.setattr(voice, "file_transcription", capture)
    for company, client in (("A", ledger), ("B", member_client("B"))):
        client.post("/meeting/api/session", json={"company": company}).raise_for_status()
        with database() as conn:
            if company == "B":
                conn.execute("UPDATE meeting_demo_projects SET decision='교육 공지에는 사내 지침을 따른다' WHERE company='B'")
        client.post("/meeting/api/transcribe", content=sample(4000), headers={"content-type": "audio/wav"}).raise_for_status()
    assert all(word in received[0] for word in ("출시본", "운영 버전", "카카오", "구글"))
    assert "교육" in received[1] and "구글" not in received[1] and "카카오" not in received[1]
    assert "사내 지침" not in received[1]


def test_file_model_and_provider_sessions():
    import meeting_voice as voice
    assert voice.MODEL == "gpt-transcribe"
    config = voice.live_session()["session"]["audio"]["input"]
    assert config["format"] == {"type": "audio/pcm", "rate": 24000}
    assert config["transcription"]["model"] == "gpt-live-transcribe"
    assert config["turn_detection"] is None


def test_speak_requires_project_and_forbids_client_supplied_text():
    client = TestClient(app)
    pid = "e1ad1330-c15b-4e77-86a7-586118da7215"
    assert client.post("/meeting/api/speak", json={"id": pid}).status_code == 401
    assert client.post("/meeting/api/speak", json={"id": pid, "say": "외부 문장"}).status_code == 422


def test_live_requires_project_and_same_origin():
    from starlette.websockets import WebSocketDisconnect
    client = TestClient(app)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/meeting/api/live") as ws:
            ws.receive_json()
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/meeting/api/live", headers={"origin": "https://example.invalid"}) as ws:
            ws.receive_json()


def test_live_forwards_streamed_audio_and_caption_events(monkeypatch):
    import meeting_voice as voice
    peer = CaptionProvider()
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    monkeypatch.setattr(voice, "connect", lambda *args,**kw: peer)
    changes = []
    def reserve(owner, seconds, **kw):
        changes.append(seconds)
        return voice.VoiceReservation(seconds, "테스트", 1, date.today())
    monkeypatch.setattr(voice, "reserve_voice", reserve)
    monkeypatch.setattr(voice, "release_seconds", lambda owner, seconds, month: changes.append(-seconds))
    monkeypatch.setattr(voice, "remember_transcript", lambda owner, meeting_number, text: None)
    client = TestClient(app)
    monkeypatch.setattr(voice, "owner_hash", lambda request: "validated-project")
    with client.websocket_connect("/meeting/api/live", headers={"origin":"http://testserver"}) as ws:
        ws.send_bytes(b"\x02\x00"*12000)
        assert ws.receive_json() == {"type":"partial","text":"교육"}
        ws.send_json({"type":"commit"})
        assert ws.receive_json() == {"type":"final","text":"교육"}
        ws.send_bytes(b"\x02\x00"*12000)
        assert ws.receive_json()["type"] == "partial"
        ws.send_json({"type":"commit"})
        assert ws.receive_json()["type"] == "final"
    assert sum(changes) == 1
    assert peer.message_types == ["session.update"] + ["input_audio_buffer.append","input_audio_buffer.commit"] * 2


def test_speech_uses_only_project_text_and_reuses_cue(ledger, monkeypatch):
    import meeting_voice as voice
    client = ledger
    prefix = "/meeting/api/"
    a = client.post(prefix+"session", json={"company": "A"})
    assert a.status_code == 200, a.text
    card, = client.post(prefix+"rehearsal", json={}).json()["proposals"]
    received = []
    def fake_tts(key, text):
        received.append(text)
        return b"ID3example"
    monkeypatch.setenv("OPENAI_API_KEY", "test-fixture")
    monkeypatch.setattr(voice,"synthesize",fake_tts)
    monkeypatch.setattr(voice,"_cue",None)
    b = member_client("B")
    b.post(prefix+"session", json={"company":"B"}).raise_for_status()
    assert b.post(prefix+"speak",json={"id":card["id"]}).status_code == 404
    reply = client.post(prefix+"speak", json={"id":card["id"]})
    assert reply.headers["content-type"] == "audio/mpeg" and reply.content == b"ID3example"
    for _ in range(2):
        assert client.get(prefix+"speak/cue").content == b"ID3example"
    assert received == [card["say"], "잠깐만요."]


def test_audio_only_bills_successful_seconds_and_stops_at_limit(ledger, monkeypatch):
    import meeting_voice as voice
    from meeting import database
    prefix = "/meeting/api/"
    ledger.post(prefix+"session",json={"company":"A"}).raise_for_status()
    monkeypatch.setenv("OPENAI_API_KEY", "test-fixture")
    with database() as conn:
        conn.execute("UPDATE meeting_demo_projects SET seconds_limit=1")
    frames_seen = []
    def model(key, audio, prompt, model):
        with wave.open(io.BytesIO(audio)) as recording: frames_seen.append(recording.getnframes())
        return {"text":"테스트", "model":model}, 0
    def upload(n):
        return ledger.post(prefix+"transcribe", content=sample(n), headers={"content-type":"audio/wav"})
    monkeypatch.setattr(voice,"file_transcription",model)
    upload(4000).raise_for_status()
    def failing_model(key, audio, prompt, model):
        raise HTTPException(502,"실패")
    monkeypatch.setattr(voice,"file_transcription",failing_model)
    assert upload(8000).status_code == 502
    assert ledger.get(prefix+"state").json()["usage"]["seconds_used"] == .25
    monkeypatch.setattr(voice,"file_transcription",model)
    upload(16000).raise_for_status()
    assert frames_seen == [4000, 12000]
    assert ledger.get(prefix+"state").json()["usage"]["seconds_used"] == 1
    assert upload(4000).status_code == 429


@pytest.mark.parametrize("alternate_score, expected_model", [(-0.02, "gpt-4o-transcribe"), (-0.08, "gpt-4o-transcribe"), (-0.25, "gpt-transcribe"), (None, "gpt-transcribe")])
def test_uncertain_audio_is_checked_once_and_billed_once(ledger, monkeypatch, alternate_score, expected_model):
    import meeting_voice as voice
    from meeting import database
    ledger.post("/meeting/api/session", json={"company":"A"}).raise_for_status()
    monkeypatch.setenv("OPENAI_API_KEY", "test-fixture")
    requests = []
    def decode(key, audio, prompt, model):
        requests.append(model)
        if len(requests)==2 and alternate_score is None:
            raise HTTPException(502, "음성 서비스 오류")
        score = -0.4 if len(requests)==1 else alternate_score
        return {"text":"업무 발언", "model":model}, score
    monkeypatch.setattr(voice,"file_transcription",decode)
    response = ledger.post("/meeting/api/transcribe", content=sample(4000), headers={"content-type":"audio/wav"})
    assert response.json() == {"text":"업무 발언", "model":expected_model}
    assert requests == ["gpt-transcribe", "gpt-4o-transcribe"]
    with database() as conn:
        usage=conn.execute("SELECT calls_reserved, seconds_used FROM meeting_demo_projects").fetchone()
    assert usage["seconds_used"] == 0.25 and usage["calls_reserved"] == 2


def test_speech_recording_trims_capture_silence_without_cutting_soft_onset():
    import struct
    import meeting_voice as voice

    # The first quiet 50ms of the word is below the detector threshold.
    pcm = b"\0\0" * 7200 + struct.pack("<h", 24) * 800 + struct.pack("<h", 400) * 16000 + b"\0\0" * 8000
    buf = io.BytesIO()
    with wave.open(buf, "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(pcm)
    cropped = voice.trim_capture_silence(buf.getvalue())
    with wave.open(io.BytesIO(cropped)) as src:
        assert src.readframes(src.getnframes()) == pcm[(8000 - 2400)*2 : (24000 + 5600)*2]
    assert voice.trim_capture_silence(sample(4000)) == sample(4000)


def test_one_uncertain_verb_can_trigger_a_second_listen():
    import math
    from meeting_voice import transcription_confidence

    confident = [{"token": "단어", "logprob": -0.01}] * 11
    uncertain_verb = {"token": "막", "logprob": -1.1}
    assert transcription_confidence(confident + [uncertain_verb]) < math.log(0.8)
    assert transcription_confidence(confident) > math.log(0.8)
    assert transcription_confidence([{"logprob": None}]) is None


class CaptionProvider:
    """A local transcription peer that acknowledges configuration, audio and commits."""
    def __init__(self):
        import asyncio
        self.events = asyncio.Queue()
        self.config = None
        self.message_types = []
        self.audio = bytearray()

    async def send(self, raw):
        import base64
        import json
        message = json.loads(raw)
        self.message_types.append(message["type"])
        if message["type"] == "session.update":
            self.config = message["session"]["audio"]["input"]["transcription"]
            event = {"type": "session.updated"}
        elif message["type"] == "input_audio_buffer.append":
            self.audio.extend(base64.b64decode(message["audio"]))
            event = {"type": "conversation.item.input_audio_transcription.delta", "delta": "교육"}
        else:
            assert message["type"] == "input_audio_buffer.commit"
            event = {"type": "conversation.item.input_audio_transcription.completed", "transcript": "교육"}
        self.events.put_nowait(json.dumps(event))

    async def recv(self):
        return await self.events.get()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass


def test_live_disconnect_refunds_pending_audio_and_reconnect_honors_limit(isolated_db, monkeypatch):
    ledger = member_client("B")
    import meeting_voice as voice
    from meeting import database
    peer = CaptionProvider()
    monkeypatch.setenv("OPENAI_API_KEY", "test-fixture")
    monkeypatch.setattr(voice, "connect", lambda *a, **kw: peer)
    ledger.post("/meeting/api/session", json={"company": "B"}).raise_for_status()
    with database() as conn:
        conn.execute("UPDATE meeting_demo_projects SET seconds_limit=1, decision='교육 자료를 준비한다'")
    with ledger.websocket_connect("wss://testserver/meeting/api/live") as ws:
        ws.send_bytes(b"\x02\x00" * 12000)
        assert ws.receive_json()["type"] == "partial"
    state = ledger.get("/meeting/api/state").json()
    assert state["usage"]["seconds_used"] == 0
    assert "교육" in peer.config.get("keywords", [])
    assert "카카오" not in peer.config.get("keywords", [])
    peer = CaptionProvider()
    with ledger.websocket_connect("wss://testserver/meeting/api/live") as ws:
        ws.send_bytes(b"\x02\x00" * 12000)
        assert ws.receive_json()["type"] == "partial"
        ws.send_bytes(b"\x02\x00" * 24000)
        assert ws.receive_json()["type"] == "partial"
        assert ws.receive_json() == {"type": "final", "text": "교육"}
    assert len(peer.audio) == 2 * 24000
    assert ledger.get("/meeting/api/state").json()["usage"]["seconds_used"] == 1
    with ledger.websocket_connect("wss://testserver/meeting/api/live") as ws:
        assert ws.receive_json()["type"] == "error"
    assert ledger.get("/meeting/api/state").json()["usage"]["seconds_used"] == 1


def test_additional_approved_decision_can_be_read_and_supplies_project_terms(ledger, monkeypatch):
    import meeting_voice as voice
    from meeting import database
    api = "/meeting/api/"
    state = ledger.post(api + "session", json={"company": "A", "empty": True}).json()
    member_client(is_pm=True).put(api + "admin/policy", json={"company": "A", "mode": "auto_voice",
               "reason": "안내를 켭니다", "expected_version": 1}).raise_for_status()
    extra = "교육 자료는 고객에게 먼저 보낸다"
    request = {"revision": state["revision"], "decision": extra}
    monkeypatch.setenv("OPENAI_API_KEY", "test-fixture")
    texts = []
    monkeypatch.setattr(voice, "synthesize", lambda key, text: texts.append(text) or b"audio")
    assert ledger.post(api + "speak/decision", json=request).status_code == 409
    with database() as conn:
        conn.execute("UPDATE meeting_demo_projects SET decision='계정 정보는 보관하지 않는다', additional_decisions=%s", ([extra],))
    assert ledger.post(api + "speak/decision", json=request).status_code == 200
    assert texts == [f"{extra} 이 합의와 방금 제안이 다릅니다."]
    prompts = []
    def capture(key, audio, prompt, model):
        prompts.append(prompt)
        return {"text": "교육", "model": model}, 0
    monkeypatch.setattr(voice, "file_transcription", capture)
    ledger.post(api + "transcribe", content=sample(4000), headers={"content-type": "audio/wav"}).raise_for_status()
    assert "교육" in prompts[0] and "계정" in prompts[0] and "카카오" not in prompts[0]


def test_meeting_changed_during_transcription_refunds_unusable_audio(ledger, monkeypatch):
    import meeting_voice as voice
    ledger.post("/meeting/api/session", json={"company": "A"}).raise_for_status()
    monkeypatch.setenv("OPENAI_API_KEY", "test-fixture")
    def advance(key, audio, prompt, model):
        ledger.post("/meeting/api/next", json={}).raise_for_status()
        return {"text": "이전 회의의 발언", "model": model}, 0
    monkeypatch.setattr(voice, "file_transcription", advance)
    result = ledger.post("/meeting/api/transcribe", content=sample(4000), headers={"content-type": "audio/wav"})
    assert result.status_code == 409
    assert ledger.get("/meeting/api/state").json()["usage"]["seconds_used"] == 0


def test_previous_month_refund_cannot_deduct_this_months_audio(ledger):
    from datetime import timedelta
    from decimal import Decimal
    from meeting import database
    from meeting_voice import release_seconds
    ledger.post("/meeting/api/session", json={"company": "A"}).raise_for_status()
    with database() as conn:
        row = conn.execute("""
            UPDATE meeting_demo_projects SET seconds_used=2 RETURNING owner_hash, usage_month
        """).fetchone()
    previous = (row["usage_month"] - timedelta(days=1)).replace(day=1)
    release_seconds(row["owner_hash"], Decimal("0.5"), previous)
    assert ledger.get("/meeting/api/state").json()["usage"]["seconds_used"] == 2
    release_seconds(row["owner_hash"], Decimal("0.5"), row["usage_month"])
    assert ledger.get("/meeting/api/state").json()["usage"]["seconds_used"] == 1.5


def test_live_final_from_closed_meeting_is_discarded(ledger, monkeypatch):
    import meeting_voice as voice
    from meeting import database
    peer = CaptionProvider()
    monkeypatch.setenv("OPENAI_API_KEY", "test-fixture")
    monkeypatch.setattr(voice, "connect", lambda *a, **kw: peer)
    ledger.post("/meeting/api/session", json={"company": "A", "empty": True}).raise_for_status()
    with ledger.websocket_connect("wss://testserver/meeting/api/live") as ws:
        ws.send_bytes(b"\x02\x00" * 6000)
        assert ws.receive_json()["type"] == "partial"
        assert "keywords" not in peer.config
        ledger.post("/meeting/api/next", json={}).raise_for_status()
        ws.send_json({"type": "commit"})
        error = ws.receive_json()
        assert error["type"] == "error" and "회의가 바뀌었" in error["detail"]
    assert ledger.get("/meeting/api/state").json()["usage"]["seconds_used"] == 0
    with database() as conn:
        assert not conn.execute("SELECT 1 FROM meeting_demo_transcript_inputs").fetchone()


def test_live_microphone_preserves_words_and_normalizes_worklet_alignment():
    import meeting_voice as voice
    import struct
    speech = struct.pack("<h", 1000) * 8000
    quiet = struct.pack("<h", 20) * 200
    def decode(leading, trailing):
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", ""))
            w.writeframes(bytes(leading * 2) + quiet + speech + quiet + bytes(trailing * 2))
        return voice.trim_capture_silence(out.getvalue(), live=True)
    first = decode(2610, 3160)
    assert first == decode(2810, 3080)
    with wave.open(io.BytesIO(first)) as w:
        assert w.readframes(w.getnframes()) == bytes((2400-200)*2) + quiet + speech + quiet + bytes((5600-200)*2)

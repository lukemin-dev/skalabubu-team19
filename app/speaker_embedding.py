"""Compute a meeting-local speaker feature from one in-memory microphone clip."""
import asyncio
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from threading import BoundedSemaphore

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from meeting import no_store, owner_hash, same_origin

router = APIRouter(prefix="/meeting/api", dependencies=[Depends(same_origin), Depends(no_store)])
RATE = 16000
MAX_BYTES = RATE * 2 * 12
OVERLAP_RUN_FRAMES = 15  # About 250 ms at the model’s 16.875 ms step.
# Each production pod has one CPU. Reject busy requests so a burst cannot
# run concurrent CPU inferences or accumulate a queue of private recordings.
slot = BoundedSemaphore(1)


@lru_cache(maxsize=1)
def extractor():
    import sherpa_onnx

    model = Path(__file__).resolve().parent / "models" / "eres2net" / "model.onnx"
    cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(model), num_threads=1, provider="cpu")
    return sherpa_onnx.SpeakerEmbeddingExtractor(cfg)


@lru_cache(maxsize=1)
def segmenter():
    import onnxruntime as ort

    model = Path(__file__).resolve().parent / "models" / "segmentation" / "model.int8.onnx"
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    return ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])


def check_single_speaker(samples):
    import numpy as np

    session = segmenter()
    window = 10 * RATE  # model training window
    found_voice = False
    for start in sorted({0, max(0, len(samples) - window)}):
        audio = samples[start:start + window]
        padded = np.pad(audio, (0, window - len(audio)))
        logits = session.run(None, {"x": padded[None, None, :]})[0][0]
        # The seven powerset classes are silence, three single speakers and
        # three overlapping pairs. Ignore predictions beyond real audio.
        frames = max(1, (len(audio) - 991) // 270 + 1)
        labels = logits[:frames].argmax(axis=1)
        counts = np.bincount(labels, minlength=7)
        voiced = len(labels) - counts[0]
        found_voice |= voiced >= 12  # about 200 ms of speech
        minimum = max(8, voiced * .1)
        # A sustained second voice can occupy only a small fraction of a long
        # utterance. Ignore isolated uncertain frames.
        sustained = any(
            sum(1 for _ in run) >= OVERLAP_RUN_FRAMES
            for overlap, run in groupby(labels >= 4) if overlap
        )
        if sustained or counts[4:].sum() >= minimum or sum(counts[1:4] >= minimum) >= 2:
            raise HTTPException(422, "여러 사람의 목소리가 함께 들립니다.")
    if not found_voice:
        raise HTTPException(422, "목소리가 충분히 들리지 않습니다.")


def compute(data):
    import numpy as np

    samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
    if np.std(samples) < .003:
        raise HTTPException(422, "목소리가 충분히 들리지 않습니다.")
    if not slot.acquire(blocking=False):
        raise HTTPException(429, "다른 발언을 분석하고 있습니다.")
    try:
        check_single_speaker(samples)
        model = extractor()
        stream = model.create_stream()
        stream.accept_waveform(sample_rate=RATE, waveform=samples)
        stream.input_finished()
        if not model.is_ready(stream):
            raise HTTPException(422, "목소리가 너무 짧습니다.")
        features = np.asarray(model.compute(stream), dtype=np.float32)
        length = np.linalg.norm(features)
        if not np.isfinite(length) or length < 1e-6:
            raise HTTPException(422, "목소리를 구분할 수 없습니다.")
        return (features / length).tolist()
    finally:
        slot.release()


@router.post("/speaker-embedding")
async def speaker_embedding(request: Request):
    await run_in_threadpool(owner_hash, request)
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/octet-stream":
        raise HTTPException(415, "16kHz 모노 PCM16 음성으로 요청해 주세요.")
    pcm = bytearray()
    try:
        async with asyncio.timeout(15):
            async for chunk in request.stream():
                if len(pcm) + len(chunk) > MAX_BYTES:
                    raise HTTPException(413, "한 번에 12초까지 분석할 수 있습니다.")
                pcm.extend(chunk)
    except TimeoutError:
        raise HTTPException(408, "음성 전송 시간이 초과되었습니다.") from None
    if len(pcm) < RATE or len(pcm) % 2:
        raise HTTPException(422, "0.5초 이상의 완전한 PCM16 샘플이 필요합니다.")
    return {"embedding": await run_in_threadpool(compute, pcm)}

import struct
from unittest.mock import patch

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)
URL = "/meeting/api/speaker-embedding"
HEADERS = {"content-type": "application/octet-stream"}


def test_anonymous_audio_rejected():
    assert client.post(URL, content=b"", headers=HEADERS).status_code == 401


def test_authenticated_audio_limits():
    with patch("speaker_embedding.owner_hash", return_value="member"):
        assert client.post(URL, content=b"", headers=HEADERS).status_code == 422
        assert client.post(URL, content=b"0" * 384001, headers=HEADERS).status_code == 413
        assert client.post(URL, content=b"0" * 16001, headers=HEADERS).status_code == 422
        assert client.post(URL, content=b"", headers={"content-type": "audio/webm"}).status_code == 415
        assert client.post(URL, content=bytes(16000), headers=HEADERS).status_code == 422


def test_embedding_response_is_uncached():
    pcm = struct.pack("<hh", 2000, -2000) * 4000
    with patch("speaker_embedding.owner_hash", return_value="member"), patch("speaker_embedding.compute", return_value=[1., 0.]):
        response = client.post(URL, content=pcm, headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"embedding": [1., 0.]}
    assert response.headers["cache-control"] == "no-store"


def test_overlap_and_change_of_speaker_are_rejected():
    import numpy as np

    import pytest
    from fastapi import HTTPException
    from speaker_embedding import check_single_speaker

    samples = np.ones(16000, dtype=np.float32)
    for classes, expected in (([0] * 5 + [1] * 51, False),
                              ([1] * 26 + [4] * 30, True),
                              ([1] * 26 + [2] * 30, True),
                              ([1] * 55 + [4], False),
                              ([0] * 56, True)):
        output = np.eye(7, dtype=np.float32)[classes][None, :, :]
        with patch("speaker_embedding.segmenter") as model:
            model.return_value.run.return_value = [output]
            if expected:
                with pytest.raises(HTTPException) as exc:
                    check_single_speaker(samples)
                assert exc.value.status_code == 422
            else:
                check_single_speaker(samples)


def test_cross_site_rejected_before_inference():
    headers = {**HEADERS, "sec-fetch-site": "cross-site"}
    assert client.post(URL, content=b"", headers=headers).status_code == 403


def test_sustained_overlap_in_long_turn_rejected_but_scattered_frames_allowed():
    import numpy as np
    import pytest
    from fastapi import HTTPException
    from speaker_embedding import check_single_speaker

    # About 7s, of which ~0.25s overlaps. A percentage-only gate misses it.
    speech = np.ones(112000, dtype=np.float32)
    with patch("speaker_embedding.segmenter") as model:
        for labels in ([1] * 395 + [4] * 14, ([1] * 15 + [4]) * 24):
            model.return_value.run.return_value = [np.eye(7)[labels][None]]
            check_single_speaker(speech)

        labels = [1] * 394 + [4] * 15
        model.return_value.run.return_value = [np.eye(7)[labels][None]]
        with pytest.raises(HTTPException) as exc:
            check_single_speaker(speech)
        assert exc.value.status_code == 422

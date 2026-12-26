"""말한 사람 구분 계산(web/src/voiceprint.ts)의 시험을 pytest 에서도 돌린다. 본 시험은 web/voiceprint.test.mjs."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_voiceprint_math_with_synthetic_voices():
    node = shutil.which("node")
    if not node:
        pytest.skip("node 가 없어 건너뜀")
    # .ts 를 그대로 읽는 기능은 Node 22.18 부터 기본으로 켜져 있다.
    major, minor = (int(part) for part in subprocess.run([node, "--version"], capture_output=True, text=True).stdout.lstrip("v").split(".")[:2])
    if (major, minor) < (22, 18):
        pytest.skip("Node 22.18 이상이 필요함")
    done = subprocess.run([node, "--test", "voiceprint.test.mjs"], cwd=ROOT / "web", capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-1000:]

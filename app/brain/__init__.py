"""판단과 계산만 하는 곳. DB, 주소, 환경 변수를 건드리지 않는다.

필요한 것은 전부 인자로 받고 결과는 딕셔너리로 돌려준다. 약속은 docs/WORK_SPLIT.md 5장.
"""
import http.client
import json
from openai_retry import post

MODEL = "gpt-4.1"  # 지금 서버와 같은 모델. 바꾸는 것은 tools/eval_judge.py로 잰 뒤에.


class Unavailable(Exception):
    """OpenAI 응답을 믿을 수 없을 때 던진다. 서버는 503 안내 문구로 바꾼다."""


def strict(name, fields):
    """정해 둔 칸만, 빠짐없이 채운 JSON으로 답하게 하는 틀."""
    return {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": {
        "type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}}}


def chat(api_key, system, material, response_format, max_tokens=480):
    """모델에 한 번 묻고 JSON 답을 딕셔너리로 돌려준다. 끝까지 답하지 못했으면 Unavailable."""
    payload = {
        # max_completion_tokens: 새 모델은 max_tokens를 거부한다(gpt-4.1은 둘 다 받는다).
        "model": MODEL, "max_completion_tokens": max_tokens, "response_format": response_format,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": json.dumps(material, ensure_ascii=False)}],
    }
    if MODEL.startswith("gpt-4"):  # 새 모델은 temperature 기본값(1)만 받는다.
        payload["temperature"] = 0
    try:
        status, data = post("/v1/chat/completions", json.dumps(payload).encode(),
                            {"Content-Type": "application/json", "Authorization": "Bearer " + api_key}, 18, 65537)
        if status != 200:
            raise Unavailable(f"HTTP {status}")
        completion = json.loads(data)["choices"][0]
        if completion["finish_reason"] != "stop":
            raise Unavailable(f"끝까지 답하지 못함: {completion['finish_reason']}")
        return json.loads(completion["message"]["content"])
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, IndexError) as error:
        raise Unavailable(type(error).__name__) from None

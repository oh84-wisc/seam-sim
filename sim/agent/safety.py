"""안전 검사 (safety check): 사용자 메시지마다 답하기 전에 한 번 부르는 분류 호출 (ADR 0012, 스펙 'Model calls').

classify(client, message, history, prompts, config) -> settings.SAFETY_CLASSES 중 하나.

요청 모양 (call_type "safety_check"; model, max_tokens, output_config.effort="low" 는 ModelClient 가 설정에서 채운다):
    system   = prompts["safety_check"]
    messages = [{"role": "user", "content": JSON 글 {"recent_turns": [{"role", "text"}...], "message": 새 메시지}}]
    output_config.format = 네 가지 class 중 하나만 고르는 엄격한 JSON 스키마 {"class": enum}
- recent_turns: 대화(session.conversation)의 마지막 config["safety_history_turns"] 개 항목.
  여기서 "턴 하나" = 대화 목록의 항목 하나 (사용자 말 하나 또는 답 하나).
- 모델에게는 문맥만 주고, 분류할 것은 언제나 새 메시지다 (프롬프트에 적혀 있다).

응답을 읽을 수 없을 때 (JSON 이 아님, 모양이 틀림, 모르는 class, max_tokens 로 잘림):
    "none" 으로 치지 않는다. ModelError("api_error") 를 던져서 그 턴은 고정 오류 문구로 끝난다.
    (확인 못 한 메시지에 그냥 답하지 않는다. 안전 경로로 보내지도 않는다: 한 번 켜면 로그아웃까지
     꺼지지 않으므로, 응답 고장 하나로 세션을 바꾸지 않는다.)
ModelError / BudgetReached 는 그대로 위로 올라간다 (turn.py 가 오류 키로 바꾼다).
"""
import json

from agent import settings as agent_settings
from agent.model_client import ModelError

CALL_TYPE = "safety_check"


def response_schema():
    """구조화 출력 스키마: {"class": 네 가지 중 하나}. 다른 칸은 금지."""
    return {
        "type": "object",
        "properties": {"class": {"type": "string", "enum": list(agent_settings.SAFETY_CLASSES)}},
        "required": ["class"],
        "additionalProperties": False,
    }


def _entry_text(entry):
    # 대화 항목의 글만 꺼낸다 (글자열이면 그대로, 블록 목록이면 text 블록만 이어 붙인다)
    content = entry.get("content")
    if isinstance(content, str):
        return content
    parts = []
    for b in content or []:
        if isinstance(b, dict) and b.get("type") == "text":
            parts.append(b.get("text") or "")
    return "".join(parts)


def recent_turns(history, n):
    """대화의 마지막 n 개 항목 -> [{"role", "text"}] (n 이 0 이하면 빈 목록)."""
    if not history or n <= 0:
        return []
    return [{"role": e.get("role"), "text": _entry_text(e)} for e in list(history)[-n:]]


def build_request(message, history, prompts, config):
    """safety_check 요청 dict."""
    n = int(config.get("safety_history_turns", 0))
    payload = {"recent_turns": recent_turns(history, n), "message": message}
    return {
        "system": prompts["safety_check"],
        "messages": [{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        "output_config": {"format": {"type": "json_schema", "schema": response_schema()}},
    }


def parse_class(response):
    """응답 -> class 문자열. 읽을 수 없으면 None."""
    if getattr(response, "stop_reason", None) not in ("end_turn", "stop_sequence"):
        return None
    texts = [b.text for b in (getattr(response, "content", None) or []) if getattr(b, "type", None) == "text"]
    if not texts:
        return None
    try:
        data = json.loads(texts[0])
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    c = data.get("class")
    return c if c in agent_settings.SAFETY_CLASSES else None


def classify(client, message, history, prompts, config):
    """안전 검사 한 번 -> class. 응답 고장은 ModelError("api_error") (모듈 설명 참고)."""
    resp = client.create(CALL_TYPE, **build_request(message, history, prompts, config))
    c = parse_class(resp)
    if c is None:
        # 확인하지 못했으면 답하지 않는다: 모델 오류로 끝낸다
        raise ModelError("api_error")
    return c

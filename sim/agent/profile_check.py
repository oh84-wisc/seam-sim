"""건강 프로필 검사 (ADR 0010): 빠진 곳과 서로 다른 내용만 짚는다. 위험, 적합성, 필요는 절대 판단하지 않는다.

순서:
1. 코드 검사 (모델 없이, 항상):
   - '없음'을 고르고 글도 적은 필드     -> none_with_text   {"field": 필드, "value": 적은 글}
   - 답하지 않은 필드 ('없음'도 글도 없음) -> not_answered     {"field": 필드}   (저장은 그대로 된다)
2. 프로필 검사 호출 한 번 (call_type "profile_check", 구조화 출력, effort 는 설정의 low):
   필드끼리 서로 다른 내용만 찾는다.     -> contradiction    {"field", "value", "other_field", "other_value"}
   호출을 건너뛰는 때: 답한 필드가 2개 미만이거나, 적힌 글이 하나도 없을 때 (비교할 것이 없다).
   건너뛰면 check_unavailable 도 붙이지 않는다 (확인할 것이 없었을 뿐이다).
3. 모델 오류 / 예산 초과 / 거절 / 모양이 틀린 응답 / 모델 클라이언트 없음
                                         -> 코드 결과 + check_unavailable  {}

결과 하나의 모양 (화면이 strings.json 의 자리표시자를 채운다):
    {"key": "profile.finding.<종류>", "fields": {...}}
    fields 의 "field"/"other_field" 는 필드 이름 (surgeries 등; 화면은 profile.field.<이름> 으로 바꿔 보여 준다),
    "value"/"other_value" 는 프로필에 실제로 있는 글을 그대로 옮긴 짧은 인용이다.

모델 결과를 믿지 않는 규칙 (AC-C6):
- 응답 스키마에는 자유 글 칸이 없다 (필드 이름은 enum, 값은 인용뿐).
- 인용이 그 필드의 실제 값(글의 일부, 또는 '없음'을 고른 필드의 "없음")이 아니면 버린다.
- 모르는 필드, 같은 필드끼리, 답하지 않은 필드, 너무 긴 인용, 금지어(필요/추천/적합/need/suitable/recommend)가
  든 인용도 버린다. 모델이 준 다른 글은 어디에도 옮기지 않는다.
결과는 저장하지 않는다 (저장 응답에만 돌려준다). 추적 기록에는 결과의 키만 남기고 프로필 글은 남기지 않는다.
"""
import json
import time

from agent import settings as agent_settings
from agent import trace as agent_trace
from agent.model_client import BudgetReached, ModelError

CALL_TYPE = "profile_check"
ROUTE = "profile_check"
NONE_WORD = "없음"          # 화면의 profile.none 과 같은 말 (모델에게 '없음'을 고른 필드를 보여 줄 때 쓴다)
MAX_QUOTE = 80             # 지시문은 40자까지라고 하지만, 조금 넘는 정확한 인용은 받아 준다
BANNED_WORDS = ("필요", "추천", "적합", "need", "suitable", "recommend")

# 상태 (추적 기록의 model_call 칸)
CALL_OK = "ok"
CALL_SKIPPED = "skipped"
CALL_UNAVAILABLE = "unavailable"


def finding_keys(config=None):
    """결과 종류 -> 문자열 키 (설정의 profile_finding_keys)."""
    cfg = config if config is not None else agent_settings.load_agent_config()
    return dict(cfg["profile_finding_keys"])


def _finding(keys, kind, **fields):
    return {"key": keys[kind], "fields": fields}


# ---------------- 1. 코드 검사 ----------------

def code_findings(profile, config=None):
    """코드만으로 찾는 결과. profile 은 accounts.validate_profile 을 거친 dict ({필드: {none, text}})."""
    keys = finding_keys(config)
    out = []
    for field in agent_settings.PROFILE_FIELDS:   # 필드 순서대로
        v = profile.get(field)
        if v is None:
            # '없음'도 글도 없으면 답하지 않은 것 (저장은 그대로 된다)
            out.append(_finding(keys, "not_answered", field=field))
        elif v.get("none") and v.get("text"):
            # '없음'을 골랐는데 글도 적었다
            out.append(_finding(keys, "none_with_text", field=field, value=v["text"]))
    return out


# ---------------- 2. 프로필 검사 호출 ----------------

def needs_model_check(profile):
    """비교할 것이 있을 때만 모델을 부른다: 답한 필드가 2개 이상이고, 적힌 글이 하나 이상."""
    answered = [f for f in agent_settings.PROFILE_FIELDS if profile.get(f) is not None]
    has_text = any(profile[f].get("text") for f in answered)
    return len(answered) >= 2 and has_text


def response_schema():
    """구조화 출력 스키마 (엄격: 모든 칸 필수, 다른 칸 금지). 자유 글 칸은 없다."""
    fields = list(agent_settings.PROFILE_FIELDS)
    item = {
        "type": "object",
        "properties": {
            "field": {"type": "string", "enum": fields},
            "value": {"type": "string"},
            "other_field": {"type": "string", "enum": fields},
            "other_value": {"type": "string"},
        },
        "required": ["field", "value", "other_field", "other_value"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"contradictions": {"type": "array", "items": item}},
        "required": ["contradictions"],
        "additionalProperties": False,
    }


def model_input(profile):
    """모델에게 보내는 내용: 답한 프로필 필드만 (계정 id, 생년월일, 비밀번호는 없다).

    -> {"profile": {필드: {"none": bool, "text": str|None}}}  ('없음'을 고른 필드는 none=true)
    """
    return {"profile": {f: {"none": bool(profile[f].get("none")), "text": profile[f].get("text")}
                        for f in agent_settings.PROFILE_FIELDS if profile.get(f) is not None}}


def build_request(profile, prompt):
    """profile_check 요청 (model, max_tokens, effort 는 ModelClient 가 설정에서 채운다)."""
    return {
        "system": prompt,
        "messages": [{"role": "user", "content": json.dumps(model_input(profile), ensure_ascii=False)}],
        "output_config": {"format": {"type": "json_schema", "schema": response_schema()}},
    }


def _has_banned(text):
    low = text.lower()
    return any(w in low for w in BANNED_WORDS)


def _quote_ok(profile, field, quote):
    """인용이 그 필드의 실제 값인가: 적힌 글의 일부, 또는 '없음'을 고른 필드의 '없음'."""
    v = profile.get(field)
    if v is None or not isinstance(quote, str):
        return False
    q = quote.strip()
    if not q or len(q) > MAX_QUOTE or _has_banned(q):
        return False
    if q == NONE_WORD and v.get("none"):
        return True
    text = v.get("text") or ""
    return q in text


def parse_contradictions(response, profile, config=None):
    """모델 응답 -> contradiction 결과 목록. 응답 모양이 틀리면 ValueError (호출한 쪽이 check_unavailable 로 바꾼다).

    응답 안의 하나하나는 규칙(모듈 설명)에 맞을 때만 남기고, 아니면 조용히 버린다.
    """
    if getattr(response, "stop_reason", None) not in ("end_turn", "stop_sequence"):
        raise ValueError("profile check: unexpected stop_reason")   # 예: max_tokens 로 잘림
    texts = [b.text for b in (getattr(response, "content", None) or []) if getattr(b, "type", None) == "text"]
    if not texts:
        raise ValueError("profile check: no text block")
    data = json.loads(texts[0])   # JSON 이 아니면 ValueError
    if not isinstance(data, dict) or not isinstance(data.get("contradictions"), list):
        raise ValueError("profile check: wrong shape")
    keys = finding_keys(config)
    out, seen = [], set()
    for item in data["contradictions"]:
        if not isinstance(item, dict):
            continue
        f1, v1 = item.get("field"), item.get("value")
        f2, v2 = item.get("other_field"), item.get("other_value")
        # 모르는 필드, 같은 필드끼리는 버린다
        if f1 not in agent_settings.PROFILE_FIELDS or f2 not in agent_settings.PROFILE_FIELDS or f1 == f2:
            continue
        # 인용이 프로필에 실제로 없으면 버린다 (모델이 지어낸 글은 내보내지 않는다)
        if not _quote_ok(profile, f1, v1) or not _quote_ok(profile, f2, v2):
            continue
        v1, v2 = v1.strip(), v2.strip()
        sig = tuple(sorted([(f1, v1), (f2, v2)]))
        if sig in seen:
            continue   # 같은 짝을 두 번 말하면 한 번만
        seen.add(sig)
        # 새 dict 를 만든다: 모델이 덧붙인 다른 칸은 하나도 옮기지 않는다
        out.append(_finding(keys, "contradiction", field=f1, value=v1, other_field=f2, other_value=v2))
    return out


def run_check(profile, model_client, prompt=None, config=None):
    """코드 검사 + (필요할 때) 모델 호출 한 번. -> (findings, model_call 상태, 오류 종류 또는 None).

    profile 은 validate_profile 을 거친 dict. 모델 쪽 실패는 모두 check_unavailable 로 끝난다.
    """
    cfg = config if config is not None else (model_client.config if model_client is not None
                                             else agent_settings.load_agent_config())
    keys = finding_keys(cfg)
    findings = code_findings(profile, cfg)
    if not needs_model_check(profile):
        return findings, CALL_SKIPPED, None
    if model_client is None:
        return findings + [_finding(keys, "check_unavailable")], CALL_UNAVAILABLE, "no_client"
    if prompt is None:
        prompt = agent_settings.load_prompts()["profile_check"]
    failure = None
    try:
        resp = model_client.create(CALL_TYPE, **build_request(profile, prompt))
        found = parse_contradictions(resp, profile, cfg)
    except BudgetReached:
        failure = "budget_reached"
    except ModelError as e:
        failure = e.kind            # api_error | refusal | timeout
    except ValueError:
        failure = "bad_response"    # JSON 이 아니거나 모양이 틀림
    if failure is not None:
        return findings + [_finding(keys, "check_unavailable")], CALL_UNAVAILABLE, failure
    return findings + found, CALL_OK, None


def check_profile(profile, model_client, data_root, session_id, secrets=(), prompt=None, config=None):
    """run_check 를 하고 추적 기록 한 줄(route profile_check)을 쓴다. -> findings 목록.

    추적 한 줄: message "" (프로필 글은 남기지 않는다), safety_class None, model_call, error_kind,
    finding_keys (결과의 키 목록만), duration_s. secrets 는 지울 비밀 값 (API 키, 비밀번호가 있다면).
    """
    t0 = time.monotonic()
    findings, status, error_kind = run_check(profile, model_client, prompt, config)
    rec = agent_trace.trace_record(
        session_id, "", ROUTE, duration_s=round(time.monotonic() - t0, 3),
        model_call=status, error_kind=error_kind, finding_keys=[f["key"] for f in findings])
    agent_trace.write_trace(data_root, rec, secrets)
    return findings

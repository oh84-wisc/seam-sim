"""대화 턴 추적 기록: <데이터 루트>/agent/traces.jsonl 에 턴마다 한 줄 (git 무시, 로컬 전용).

한 줄의 필드 (스펙 "Turn trace log"):
    time            기록 시각 (UTC, 코드가 넣는다)
    session_id      무작위 세션 id (new_session_id(); 계정 id 가 아니다)
    message         사용자 메시지
    safety_class    안전 검사 결과 (settings.SAFETY_CLASSES 중 하나, 검사 전에 실패했으면 None)
    tool_calls      도구 호출 목록 [{"name", "input", ...}]
    citations       인용 목록 [{"source_id", "passage_hash"}]  (passage_hash = passage_hash(인용된 원문))
    citation_check  인용 검사 결과 (목록/dict, 검사를 안 했으면 None)
    route           경로 라벨 (settings.ROUTE_LABELS 중 하나)
    tool_call_count 이 턴의 도구 호출 수 (0 이상 정수)
    duration_s      턴에 걸린 시간 (초, 0 이상)
다른 필드를 더 넣어도 된다 (예: 평가 사례 id, 오류 종류).

비밀 지우기: 쓰기 전에 모든 문자열(키 포함)을 훑어서 secrets 의 값(API 키, 비밀번호)이 들어 있으면
"[removed]" 로 바꾼다. 이름이 api_key, password 같은 필드는 통째로 뺀다.
"""
import hashlib
import json
import secrets as pysecrets
from datetime import datetime, timezone

from agent import paths as agent_paths
from agent import settings as agent_settings

TRACE_FIELDS = ("session_id", "message", "safety_class", "tool_calls", "citations", "citation_check",
                "route", "tool_call_count", "duration_s")
REMOVED = "[removed]"
# 이 이름의 필드는 값과 상관없이 빼 버린다 (소문자로 비교)
SECRET_FIELD_NAMES = ("api_key", "apikey", "x-api-key", "authorization", "password", "password_hash", "salt",
                      "anthropic_api_key")


class TraceError(ValueError):
    """추적 기록 한 줄이 스펙 모양이 아니다."""


def new_session_id():
    """무작위 세션 id (32자리 16진수). 계정 id 와 아무 관계가 없다."""
    return pysecrets.token_hex(16)


def passage_hash(text):
    """인용된 원문 구절의 sha256 (원문 대신 이것만 기록한다)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def trace_record(session_id, message, route, safety_class=None, tool_calls=(), citations=(),
                 citation_check=None, duration_s=0.0, **extra):
    """추적 한 줄(dict)을 만든다. tool_call_count 는 tool_calls 의 길이."""
    rec = {
        "session_id": session_id,
        "message": message,
        "safety_class": safety_class,
        "tool_calls": list(tool_calls),
        "citations": list(citations),
        "citation_check": citation_check,
        "route": route,
        "tool_call_count": len(tool_calls),
        "duration_s": duration_s,
    }
    rec.update(extra)
    return rec


def _need(cond, field, problem):
    if not cond:
        raise TraceError("trace: %s: %s" % (field, problem))


def validate_trace(record):
    """스펙 필드가 모두 있고 모양이 맞는지 본다. 틀리면 TraceError (오류 문장에 값은 넣지 않는다)."""
    _need(isinstance(record, dict), "(record)", "must be a dict")
    for k in TRACE_FIELDS:
        _need(k in record, k, "missing field")
    _need(isinstance(record["session_id"], str) and record["session_id"], "session_id", "must be a non-empty string")
    _need(isinstance(record["message"], str), "message", "must be a string")
    _need(record["route"] in agent_settings.ROUTE_LABELS, "route",
          "unknown route label (allowed: %s)" % list(agent_settings.ROUTE_LABELS))
    sc = record["safety_class"]
    _need(sc is None or sc in agent_settings.SAFETY_CLASSES, "safety_class", "unknown safety class (allowed: None or %s)" % list(agent_settings.SAFETY_CLASSES))
    _need(isinstance(record["tool_calls"], list), "tool_calls", "must be a list")
    _need(isinstance(record["citations"], list), "citations", "must be a list")
    for i, c in enumerate(record["citations"]):
        _need(isinstance(c, dict) and isinstance(c.get("source_id"), str) and isinstance(c.get("passage_hash"), str),
              "citations[%d]" % i, "must be {source_id: str, passage_hash: str}")
    n = record["tool_call_count"]
    _need(isinstance(n, int) and not isinstance(n, bool) and n >= 0, "tool_call_count", "must be an integer >= 0")
    d = record["duration_s"]
    _need(isinstance(d, (int, float)) and not isinstance(d, bool) and d >= 0, "duration_s", "must be a number >= 0")


def scrub(value, secrets=()):
    """비밀 값을 지운 사본. 비밀이 들어 있는 문자열은 "[removed]", 비밀 이름의 필드는 뺀다."""
    found = [s for s in secrets if isinstance(s, str) and s]   # 빈 값은 비밀로 치지 않는다

    def clean_str(s):
        return REMOVED if any(x in s for x in found) else s

    def walk(v):
        if isinstance(v, dict):
            out = {}
            for k, x in v.items():
                ks = str(k)
                if ks.lower() in SECRET_FIELD_NAMES:
                    continue   # 이름부터 비밀인 필드는 통째로 뺀다
                out[clean_str(ks)] = walk(x)
            return out
        if isinstance(v, (list, tuple)):
            return [walk(x) for x in v]
        if isinstance(v, str):
            return clean_str(v)
        return v

    return walk(value)


def write_trace(data_root, record, secrets=()):
    """추적 한 줄을 검사하고, 비밀을 지우고, traces.jsonl 끝에 붙인다. 실제로 쓴 dict 를 돌려준다."""
    validate_trace(record)
    rec = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    rec.update(scrub(record, secrets))
    path = agent_paths.trace_log_path(data_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    # default=str: 예상 못 한 값(예: 날짜)도 문자열로 남긴다 (그 문자열도 한 번 더 비밀 검사)
    text = json.dumps(rec, ensure_ascii=False, default=str)
    found = [s for s in secrets if isinstance(s, str) and s]
    if any(s in text for s in found):
        # 마지막 안전망: JSON 으로 바꾼 뒤에도 비밀이 보이면 쓰지 않는다
        raise TraceError("trace: (record): a secret value survived scrubbing; not written")
    with open(path, "a", encoding="utf-8") as f:
        f.write(text + "\n")
    return rec

"""모델 호출 사용량 기록 (usage.jsonl)과 비용 추정. 네트워크 없음.

<데이터 루트>/agent/usage.jsonl 에 호출마다 한 줄:
    {"time", "call_type", "model", "input", "cache_read", "cache_write", "output", "usd"}

비용 추정은 일부러 높게 잡는다 (스펙 "Usage log and cap"):
캐시 읽기·캐시 쓰기를 포함한 모든 입력 토큰을 입력 요금으로, 출력 토큰은 출력 요금으로 센다.
    usd = (input + cache_read + cache_write) * 입력요금 / 1e6 + output * 출력요금 / 1e6
요금은 agent_config.json 의 rates_usd_per_million 에 있다.

깨진 줄(JSON이 아니거나 필드가 이상한 줄)이 있으면 total_usd 가 UsageLogError 를 던진다.
지출을 알 수 없으면 더 쓰지 않는 쪽이 안전하므로, 모델 클라이언트는 이것을 상한 도달로 다룬다.
파일이 없으면 지출은 0 이다.
"""
import json
import math
from datetime import datetime, timezone

from agent import paths as agent_paths

LINE_FIELDS = ("time", "call_type", "model", "input", "cache_read", "cache_write", "output", "usd")
TOKEN_FIELDS = ("input", "cache_read", "cache_write", "output")


class UsageLogError(ValueError):
    """사용량 기록을 읽을 수 없다 (깨진 줄). 메시지에는 줄 번호만 있고 줄 내용은 없다."""


def _int0(v):
    # None(필드 없음)은 0 토큰으로 본다
    return int(v or 0)


def estimate_usd(input_tokens, cache_read, cache_write, output_tokens, rates):
    """토큰 수 -> 예상 비용(USD). 캐시 토큰도 입력 요금으로 센다 (일부러 높게)."""
    all_input = _int0(input_tokens) + _int0(cache_read) + _int0(cache_write)
    return (all_input * float(rates["input"]) + _int0(output_tokens) * float(rates["output"])) / 1_000_000


def usage_line(call_type, model, input_tokens, cache_read, cache_write, output_tokens, rates, usd=None, now=None):
    """기록 한 줄(dict)을 만든다. usd 를 주지 않으면 요금으로 계산한다."""
    now = now or datetime.now(timezone.utc)
    line = {
        "time": now.isoformat(timespec="seconds"),
        "call_type": call_type,
        "model": model,
        "input": _int0(input_tokens),
        "cache_read": _int0(cache_read),
        "cache_write": _int0(cache_write),
        "output": _int0(output_tokens),
    }
    if usd is None:
        usd = estimate_usd(line["input"], line["cache_read"], line["cache_write"], line["output"], rates)
    line["usd"] = float(usd)
    return line


def append_usage(data_root, line):
    """기록 파일 끝에 한 줄을 붙인다 (폴더가 없으면 만든다). 붙인 줄을 돌려준다."""
    missing = [k for k in LINE_FIELDS if k not in line]
    if missing:
        raise ValueError("usage line is missing fields: %s" % missing)
    path = agent_paths.usage_log_path(data_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({k: line[k] for k in LINE_FIELDS}, ensure_ascii=False) + "\n"
    # 한 번의 write 로 한 줄 전체를 쓴다 (append 모드)
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)
    return line


def read_usage(data_root):
    """기록의 모든 줄 (list of dict). 파일이 없으면 []. 깨진 줄이 있으면 UsageLogError."""
    path = agent_paths.usage_log_path(data_root)
    if not path.exists():
        return []
    lines = []
    with open(path, encoding="utf-8") as f:
        for n, raw in enumerate(f, start=1):
            if not raw.strip():
                continue   # 빈 줄은 건너뛴다
            try:
                d = json.loads(raw)
            except json.JSONDecodeError:
                raise UsageLogError("usage.jsonl: line %d: not valid JSON" % n) from None
            usd = d.get("usd") if isinstance(d, dict) else None
            # usd 는 0 이상인 유한한 숫자여야 한다 (bool 은 숫자로 치지 않는다)
            if (not isinstance(usd, (int, float)) or isinstance(usd, bool)
                    or not math.isfinite(usd) or usd < 0):
                raise UsageLogError("usage.jsonl: line %d: usd must be a number >= 0" % n)
            lines.append(d)
    return lines


def total_usd(data_root):
    """기록된 예상 비용의 합 (USD). 소수 9자리로 반올림해서 부동소수 오차로 상한을 비껴가지 않게 한다."""
    return round(math.fsum(d["usd"] for d in read_usage(data_root)), 9)

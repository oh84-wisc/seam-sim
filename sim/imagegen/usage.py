"""이미지 호출 사용량 기록 (image_usage.jsonl)과 비용 추정, 상한. 네트워크 없음.

<데이터 루트>/builder/image_usage.jsonl 에 호출마다 한 줄 (sim/data/ 아래라서 git 이 무시한다):
    {"time", "kind", "model", "input_text", "input_image", "output", "usd", "error"}
- kind: "generate" 또는 "edit"
- input_text / input_image / output: 토큰 수
- error: 성공이면 null, 실패면 오류 종류 ("api_error", "timeout", "no_image")

비용 추정은 일부러 높게 잡는다:
    usd = input_text * 텍스트입력요금 / 1e6 + input_image * 이미지입력요금 / 1e6 + output * 출력요금 / 1e6
요금은 image_config.json 의 rates_usd_per_million 에 있다 (OpenAI 페이지에서 다시 확인할 값).

깨진 줄이 있으면 total_usd 가 ImageUsageLogError 를 던진다. 지출을 모르면 더 쓰지 않는 것이 안전하므로,
클라이언트는 이것을 상한 도달(ImageBudgetReached)로 다룬다. 파일이 없으면 지출은 0 이다.
"""
import json
import math
from datetime import datetime, timezone

from simulator import paths as sim_paths

KINDS = ("generate", "edit")
LINE_FIELDS = ("time", "kind", "model", "input_text", "input_image", "output", "usd", "error")


class ImageUsageLogError(ValueError):
    """사용량 기록을 읽을 수 없다 (깨진 줄). 메시지에는 줄 번호만 있고 줄 내용은 없다."""


class ImageBudgetReached(Exception):
    """기록된 이미지 비용이 상한 이상이다 (또는 기록이 깨져서 알 수 없다). 전송은 부르지 않았다."""

    def __init__(self, spent_usd=None, cap_usd=None, reason="cap_reached"):
        # reason: "cap_reached" (합이 상한 이상) 또는 "usage_log_unreadable" (기록이 깨짐)
        super().__init__("image budget reached (%s)" % reason)
        self.spent_usd = spent_usd
        self.cap_usd = cap_usd
        self.reason = reason


def usage_path(root=None):
    """이미지 사용량 기록 파일: <데이터 루트>/builder/image_usage.jsonl."""
    return sim_paths.data_root(root) / "builder" / "image_usage.jsonl"


def _int0(v):
    # None(값 없음)은 0 토큰으로 본다
    return int(v or 0)


def estimate_usd(input_text, input_image, output, rates):
    """토큰 수 -> 예상 비용(USD). 요금은 100만 토큰당 USD."""
    return (_int0(input_text) * float(rates["text_input"])
            + _int0(input_image) * float(rates["image_input"])
            + _int0(output) * float(rates["output"])) / 1_000_000


def usage_line(kind, model, input_text, input_image, output, rates, usd=None, error=None, now=None):
    """기록 한 줄(dict)을 만든다. usd 를 주지 않으면 요금으로 계산한다."""
    if kind not in KINDS:
        raise ValueError("unknown image call kind %r" % (kind,))
    now = now or datetime.now(timezone.utc)
    line = {
        "time": now.isoformat(timespec="seconds"),
        "kind": kind,
        "model": model,
        "input_text": _int0(input_text),
        "input_image": _int0(input_image),
        "output": _int0(output),
    }
    if usd is None:
        usd = estimate_usd(line["input_text"], line["input_image"], line["output"], rates)
    line["usd"] = float(usd)
    line["error"] = error
    return line


def append_usage(data_root, line):
    """기록 파일 끝에 한 줄을 붙인다 (폴더가 없으면 만든다). 붙인 줄을 돌려준다."""
    missing = [k for k in LINE_FIELDS if k not in line]
    if missing:
        raise ValueError("image usage line is missing fields: %s" % missing)
    path = usage_path(data_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({k: line[k] for k in LINE_FIELDS}, ensure_ascii=False) + "\n"
    # 한 번의 write 로 한 줄 전체를 쓴다 (append 모드)
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)
    return line


def read_usage(data_root):
    """기록의 모든 줄 (list of dict). 파일이 없으면 []. 깨진 줄이 있으면 ImageUsageLogError."""
    path = usage_path(data_root)
    # 파일을 읽을 수 없으면(폴더가 있음, 권한 없음, UTF-8 아님) 깨진 기록과 똑같이 다룬다
    try:
        if not path.exists():
            return []
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise ImageUsageLogError("image_usage.jsonl: cannot read (%s)" % type(e).__name__) from None
    lines = []
    # 줄 나누기는 "\n" 만 쓴다 (기록을 쓸 때와 같은 기준)
    for n, raw in enumerate(text.split("\n"), start=1):
        if not raw.strip():
            continue   # 빈 줄은 건너뛴다
        try:
            d = json.loads(raw)
        except json.JSONDecodeError:
            raise ImageUsageLogError("image_usage.jsonl: line %d: not valid JSON" % n) from None
        usd = d.get("usd") if isinstance(d, dict) else None
        # usd 는 0 이상인 유한한 숫자여야 한다 (bool 은 숫자로 치지 않는다)
        if (not isinstance(usd, (int, float)) or isinstance(usd, bool)
                or not math.isfinite(usd) or usd < 0):
            raise ImageUsageLogError("image_usage.jsonl: line %d: usd must be a number >= 0" % n)
        lines.append(d)
    return lines


def total_usd(data_root):
    """기록된 예상 비용의 합 (USD). 소수 9자리로 반올림해서 부동소수 오차로 상한을 비껴가지 않게 한다."""
    return round(math.fsum(d["usd"] for d in read_usage(data_root)), 9)


def check_appendable(data_root):
    """기록 파일에 줄을 붙일 수 있는지 미리 본다 (폴더를 만들고, append 로 열었다 닫는다).

    붙일 수 없으면 ImageUsageLogError. 돈이 드는 호출이 기록 없이 나가지 않게 하려고 쓴다.
    """
    path = usage_path(data_root)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8"):
            pass
    except OSError as e:
        raise ImageUsageLogError("image_usage.jsonl: cannot append (%s)" % type(e).__name__) from None


def check_budget(data_root, cap_usd):
    """호출 전에 부른다. 합이 상한 이상이거나, 기록을 읽을 수 없거나, 기록에 줄을 붙일 수 없으면
    ImageBudgetReached. 아니면 지금까지의 합을 돌려준다 (돈이 드는 호출이 기록 없이 나가지 않게)."""
    unreadable = False
    try:
        spent = total_usd(data_root)
        check_appendable(data_root)
    except ImageUsageLogError:
        unreadable = True
    # except 블록 밖에서 던져서 __context__ 에 원래 예외가 남지 않게 한다
    if unreadable:
        raise ImageBudgetReached(None, cap_usd, reason="usage_log_unreadable")
    if spent >= float(cap_usd):
        raise ImageBudgetReached(spent, cap_usd)
    return spent

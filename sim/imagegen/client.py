"""이미지 클라이언트: sim/ 안에서 openai SDK 를 import 하는 유일한 모듈 (얼굴 빌더, ADR 0016).

구조 (진짜와 가짜가 같은 작은 전송(transport) 모양을 쓴다):
    transport.generate(**request) -> SDK ImagesResponse 처럼 생긴 응답 (.data[0].b64_json, .usage)
    transport.edit(**request)     -> 같은 모양 (request 에 "image": PNG 바이트가 더 있다)
진짜 전송은 real_transport(api_key), 가짜 전송은 imagegen.fake.FakeImageTransport.
openai 는 진짜 전송을 만들거나 진짜 전송이 실패를 바꿀 때만 import 한다 (늦은 import).
그래서 가짜 전송과 테스트는 openai 클라이언트를 만들지 않는다.

ImageClient(transport, data_root, config) 가 모든 호출을 감싼다:
1. 입력을 본다: prompt 는 비지 않은 문자열, edit 의 이미지는 PNG 바이트.
2. 사용량 기록(image_usage.jsonl)을 더한다. 합이 cap_usd 이상이면 ImageBudgetReached (전송을 부르지 않는다).
   기록이 깨졌거나 읽을 수 없을 때, 기록에 줄을 붙일 수 없을 때도 ImageBudgetReached
   (돈이 드는 호출이 기록 없이 나가지 않게).
3. 요청을 만든다: model, quality, size, output_format, n=1, timeout 은 모두 설정(image_config.json)에서 온다.
   보내는 것은 승인된 프롬프트 글과 이미지뿐이다 (계정 id, 사용자 정보는 넣지 않는다).
4. 전송을 부른다.
5. 사용량 한 줄을 붙인다 (실패한 호출도 토큰 0, usd 0, error=종류 로 한 줄).
6. 응답의 첫 이미지(base64)를 PNG 바이트로 풀어서 ImageResult(png, usage) 로 돌려준다.

비밀 지키기: ImageError 의 문장은 고정 문구이고 원래 예외를 __cause__/__context__ 로 달지 않는다
(SDK 예외의 request 에는 API 키 헤더가 들어 있다). 남기는 것은 상태 코드, 오류 종류, request id 뿐이다.
"""
import base64
import binascii
import copy
import json
import math
from collections import namedtuple
from pathlib import Path

from imagegen import usage as usage_log
from imagegen.usage import ImageBudgetReached, ImageUsageLogError  # noqa: F401 (여기서도 쓰게 다시 내보낸다)

CONFIG_PATH = Path(__file__).resolve().parents[1] / "image_config.json"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ERROR_KINDS = ("api_error", "timeout", "no_image")
REQUIRED_CONFIG = ("model", "quality", "size", "output_format", "cap_usd", "rates_usd_per_million",
                   "request_timeout_s")
REQUIRED_RATES = ("text_input", "image_input", "output")
ENV_KEY_NAME = "OPENAI_API_KEY"

# 호출 한 번의 결과: png = PNG 바이트, usage = 기록한 사용량 한 줄(dict)
ImageResult = namedtuple("ImageResult", ["png", "usage"])


class ImageConfigError(ValueError):
    """image_config.json 이 없거나 필드가 빠졌다."""


class ImageError(Exception):
    """이미지 호출 실패. str() 은 언제나 고정 문구라서 키나 제공자 원문이 들어가지 않는다."""

    def __init__(self, kind, status_code=None, error_type=None, request_id=None):
        if kind not in ERROR_KINDS:
            raise ValueError("unknown image error kind %r" % (kind,))
        super().__init__("image call failed: %s" % kind)
        self.kind = kind
        # 비밀이 아닌 진단 정보만 남긴다
        self.status_code = status_code
        self.error_type = error_type
        self.request_id = request_id


# ---------- 전송이 던지는 중립 예외 (진짜·가짜 공통) ----------
class TransportError(Exception):
    """전송 실패 (API 오류, 연결 오류). 메시지는 고정 문구."""

    kind = "api_error"

    def __init__(self, status_code=None, error_type=None, request_id=None):
        super().__init__("image transport failed: %s" % self.kind)
        self.status_code = status_code
        self.error_type = error_type
        self.request_id = request_id


class TransportTimeout(TransportError):
    """전송 시간 초과."""

    kind = "timeout"


def _safe_str(v):
    # 짧은 식별 문자열만 남긴다 (request id, 오류 종류 같은 것)
    return v if isinstance(v, str) and len(v) <= 128 else None


def _safe_status(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


# ---------- 설정 ----------
def load_image_config(path=None):
    """image_config.json 을 읽고 꼭 필요한 필드가 있는지 본다."""
    p = Path(path) if path is not None else CONFIG_PATH
    try:
        with open(p, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ImageConfigError("cannot read image config %s: %s" % (p.name, type(e).__name__)) from None
    _check_config(cfg)
    return cfg


def _check_config(cfg):
    if not isinstance(cfg, dict):
        raise ImageConfigError("image config must be an object")
    missing = [k for k in REQUIRED_CONFIG if k not in cfg]
    if missing:
        raise ImageConfigError("image config is missing fields: %s" % missing)
    rates = cfg["rates_usd_per_million"]
    if not isinstance(rates, dict) or any(k not in rates for k in REQUIRED_RATES):
        raise ImageConfigError("image config rates need %s" % list(REQUIRED_RATES))
    # 상한은 0 보다 큰 유한한 숫자, 요금은 0 이상인 유한한 숫자 (bool 은 숫자로 치지 않는다)
    if not _is_number(cfg["cap_usd"]) or cfg["cap_usd"] <= 0:
        raise ImageConfigError("image config cap_usd must be a finite number > 0")
    for k in REQUIRED_RATES:
        if not _is_number(rates[k]) or rates[k] < 0:
            raise ImageConfigError("image config rate %s must be a finite number >= 0" % k)


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ---------- 진짜 전송 (openai SDK) ----------
def _transport_error_from_sdk(exc, openai_mod):
    """SDK 예외 -> 중립 예외 (원문 메시지, 본문, 요청 헤더는 버린다)."""
    status = _safe_status(getattr(exc, "status_code", None))
    err_type = _safe_str(getattr(exc, "type", None))
    req_id = _safe_str(getattr(exc, "request_id", None))
    if isinstance(exc, openai_mod.APITimeoutError):
        return TransportTimeout(status, err_type, req_id)
    return TransportError(status, err_type, req_id)


class RealTransport:
    """openai.OpenAI 를 감싼 진짜 전송. 키는 SDK 클라이언트 안에만 있고 이 객체의 repr 에 나오지 않는다."""

    def __init__(self, client):
        self._client = client

    def __repr__(self):
        return "RealTransport()"

    def _call(self, fn, request):
        import openai  # 늦은 import: 진짜 전송을 쓸 때만

        failure = None
        try:
            return fn(**request)
        except openai.OpenAIError as e:
            # except 블록 안에서 다시 던지면 원래 예외가 __context__ 로 붙으므로, 밖에서 던진다
            failure = _transport_error_from_sdk(e, openai)
        raise failure

    def generate(self, **request):
        return self._call(self._client.images.generate, request)

    def edit(self, **request):
        req = dict(request)
        # SDK 는 파일을 (파일 이름, 바이트, MIME) 튜플로 받는다
        req["image"] = ("image.png", req["image"], "image/png")
        return self._call(self._client.images.edit, req)


def real_transport(api_key, max_retries=2):
    """진짜 전송을 만든다 (네트워크는 첫 호출 때 쓴다). 키는 호출한 쪽이 .env 에서 읽어서 넘긴다."""
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("an API key is required")
    import openai  # 늦은 import: 가짜 전송과 테스트는 여기에 오지 않는다

    return RealTransport(openai.OpenAI(api_key=api_key.strip(), max_retries=int(max_retries)))


def real_transport_from_config(api_key, config=None):
    """설정(image_config.json)의 max_retries 로 진짜 전송을 만든다."""
    cfg = config if config is not None else load_image_config()
    retries = cfg.get("max_retries", 2)
    if not isinstance(retries, int) or isinstance(retries, bool) or retries < 0:
        raise ImageConfigError("image config max_retries must be an integer >= 0")
    return real_transport(api_key, max_retries=retries)


def read_api_key(env_path):
    """주어진 .env 파일에서 OPENAI_API_KEY 값을 읽는다. 파일이나 값이 없으면 None.

    agent.model_client.read_api_key 와 같은 규칙. 다른 곳(환경 변수, 프로필)은 보지 않는다.
    값은 출력하거나 기록하지 않는다.
    """
    try:
        with open(env_path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except FileNotFoundError:
        return None
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        name, sep, value = line.partition("=")
        if not sep or name.strip() != ENV_KEY_NAME:
            continue
        value = value.strip()
        # 따옴표로 감싼 값이면 벗긴다
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        return value or None
    return None


# ---------- 클라이언트 ----------
def _usage_tokens(resp):
    """응답의 usage -> (입력 텍스트, 입력 이미지, 출력) 토큰. 내역이 없으면 입력 전부를 이미지 요금으로 (높게)."""
    u = getattr(resp, "usage", None)
    if u is None:
        return 0, 0, 0
    total_in = int(getattr(u, "input_tokens", 0) or 0)
    output = int(getattr(u, "output_tokens", 0) or 0)
    details = getattr(u, "input_tokens_details", None)
    if details is None:
        return 0, total_in, output
    text = int(getattr(details, "text_tokens", 0) or 0)
    image = int(getattr(details, "image_tokens", 0) or 0)
    # 내역 합이 전체보다 작으면 남는 토큰은 이미지 요금으로 센다
    if text + image < total_in:
        image += total_in - text - image
    return text, image, output


def _first_png(resp):
    """응답의 첫 이미지 -> PNG 바이트. 없거나 PNG 가 아니면 None."""
    data = getattr(resp, "data", None) or []
    if not data:
        return None
    b64 = getattr(data[0], "b64_json", None)
    if not isinstance(b64, str) or not b64:
        return None
    try:
        png = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        return None
    return png if png.startswith(PNG_SIGNATURE) else None


class ImageClient:
    """모든 이미지 호출의 입구. config 는 load_image_config() 가 돌려준 dict."""

    def __init__(self, transport, data_root=None, config=None):
        self.transport = transport
        self.data_root = data_root
        self.config = config if config is not None else load_image_config()
        _check_config(self.config)
        self.model = self.config["model"]
        self.cap_usd = float(self.config["cap_usd"])
        self.rates = self.config["rates_usd_per_million"]

    # ---------- 공개 메서드 ----------
    def spent_usd(self):
        """지금까지 기록된 예상 비용 (기록이 깨졌으면 ImageUsageLogError)."""
        return usage_log.total_usd(self.data_root)

    def generate(self, prompt):
        """프롬프트로 이미지 한 장을 만든다 -> ImageResult(png, usage)."""
        _check_prompt(prompt)
        usage_log.check_budget(self.data_root, self.cap_usd)
        req = self._request(prompt)
        return self._run("generate", self.transport.generate, req)

    def edit(self, prompt, image_png):
        """이미지 한 장(PNG 바이트)을 프롬프트로 고친다 (예: 정면 -> 옆모습) -> ImageResult(png, usage)."""
        _check_prompt(prompt)
        if not isinstance(image_png, (bytes, bytearray)) or not bytes(image_png).startswith(PNG_SIGNATURE):
            raise ValueError("image_png must be PNG bytes")
        usage_log.check_budget(self.data_root, self.cap_usd)
        req = self._request(prompt)
        req["image"] = bytes(image_png)
        return self._run("edit", self.transport.edit, req)

    # ---------- 내부 단계 ----------
    def _request(self, prompt):
        """설정 값으로 요청을 만든다. 프롬프트 말고는 모두 설정에서 온다."""
        return {
            "model": self.model,
            "prompt": prompt,
            "quality": self.config["quality"],
            "size": self.config["size"],
            "output_format": self.config["output_format"],
            "n": 1,
            "timeout": self.config["request_timeout_s"],
        }

    def _run(self, kind, fn, req):
        """전송을 부르고, 사용량을 적고, PNG 를 꺼낸다."""
        failure = None
        try:
            resp = fn(**copy.copy(req))
        except Exception as e:  # noqa: BLE001 (전송 경계: 어떤 예외든 고정 문구 오류로 바꾼다)
            failure = _image_error_from(e)
        if failure is not None:
            # 실패한 호출도 한 줄 남긴다 (토큰 0, usd 0). 예외 원문은 적지 않는다.
            self._log(kind, 0, 0, 0, error=failure.kind)
            # except 블록 밖에서 던져서 __context__ 에 원래 예외가 남지 않게 한다
            raise failure
        text, image, output = _usage_tokens(resp)
        png = _first_png(resp)
        line = self._log(kind, text, image, output, error=None if png is not None else "no_image")
        if png is None:
            raise ImageError("no_image")
        return ImageResult(png, line)

    def _log(self, kind, text, image, output, error=None):
        line = usage_log.usage_line(kind, self.model, text, image, output, self.rates, error=error)
        return usage_log.append_usage(self.data_root, line)


def _check_prompt(prompt):
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")


def _image_error_from(exc):
    """전송 예외 -> ImageError. 중립 예외는 진단 정보를 옮기고, 그 밖의 예외는 종류 이름만 남긴다."""
    if isinstance(exc, TransportError):
        return ImageError(exc.kind, _safe_status(exc.status_code), _safe_str(exc.error_type),
                          _safe_str(exc.request_id))
    # SDK 예외가 바뀌지 않고 올라온 경우 (openai 를 import 하지 않고 모듈 이름으로 본다)
    module = type(exc).__module__ or ""
    if module.split(".")[0] == "openai":
        kind = "timeout" if type(exc).__name__ == "APITimeoutError" else "api_error"
        return ImageError(kind, _safe_status(getattr(exc, "status_code", None)),
                          _safe_str(getattr(exc, "type", None)), _safe_str(getattr(exc, "request_id", None)))
    # 그 밖의 예외: 문장과 속성에 무엇이 들었는지 모르므로 클래스 이름만 남긴다
    return ImageError("api_error", error_type=_safe_str(type(exc).__name__))

"""모델 클라이언트: sim/ 안에서 anthropic SDK 를 import 하고 api.anthropic.com 과 이야기하는 유일한 모듈.

구조 (진짜와 가짜가 같은 작은 전송(transport) 모양을 쓴다):
    transport.create(**request)        -> SDK Message 처럼 생긴 응답
    transport.count_tokens(**request)  -> .input_tokens 가 있는 응답
진짜 전송은 real_transport(api_key), 가짜 전송은 agent.fake_client.FakeTransport.

ModelClient(transport, data_root, config) 가 모든 호출을 감싼다:
1. 호출 종류(call_type)가 settings.CALL_TYPES 안에 있는지 본다.
2. 사용량 기록(usage.jsonl)을 더한다. 합이 cap_usd 이상이면 BudgetReached (전송을 부르지 않는다).
   기록이 깨져서 합을 알 수 없을 때도 BudgetReached (모르면 쓰지 않는다).
3. 요청 기본값을 채운다 (이미 있으면 그대로): model = 설정의 모델, timeout = request_timeout_s,
   create 만: max_tokens = 설정의 호출 종류별 값, output_config.effort = 설정의 값(null 이면 넣지 않음).
   설정과 다른 모델을 요청하면 ValueError (다른 모델은 SPEND.md 와 주인의 허락이 필요하다).
4. 전송을 부른다. SDK 기본 재시도(2번)는 그대로 켜져 있다.
5. 사용량 한 줄을 붙인다 (거절 응답도 토큰이 쓰였으므로 기록한다).
6. 실패는 ModelError(kind) 로 바꾼다: api_error | refusal (stop_reason == "refusal") | timeout.

비밀 지키기: ModelError 의 문장은 고정 문구이고 원래 예외를 __cause__/__context__ 로 달지 않는다
(SDK 예외의 request 에는 API 키 헤더가 들어 있다). 남기는 것은 상태 코드, 오류 종류, request id 뿐이다.

count_tokens 기록: 토큰 세기 엔드포인트는 무료라서 usd 는 0 으로 적는다. input 칸에는 센 토큰 수,
output 은 0. (스펙: "free; it still goes through the usage log")
"""
import copy

import anthropic

from agent import settings as agent_settings
from agent import usage as usage_log

KINDS = ("api_error", "refusal", "timeout")
# 오류 종류 -> 화면에 보일 문자열 키 (sim/strings.json)
ERROR_KEYS = {
    "api_error": "error.E_MODEL_API",
    "refusal": "error.E_MODEL_REFUSAL",
    "timeout": "error.E_MODEL_TIMEOUT",
}
BUDGET_KEY = "error.E_BUDGET_REACHED"
COUNT_TOKENS = "count_tokens"


class BudgetReached(Exception):
    """기록된 비용이 상한 이상이다. 라우트와 평가는 error.E_BUDGET_REACHED 로 바꾼다."""

    error_key = BUDGET_KEY

    def __init__(self, spent_usd=None, cap_usd=None, reason="cap_reached"):
        # reason: "cap_reached" (합이 상한 이상) 또는 "usage_log_unreadable" (기록이 깨짐)
        super().__init__("model budget reached (%s)" % reason)
        self.spent_usd = spent_usd
        self.cap_usd = cap_usd
        self.reason = reason


class ModelError(Exception):
    """모델 호출 실패. str() 은 언제나 고정 문구라서 키나 제공자 원문이 들어가지 않는다."""

    def __init__(self, kind, status_code=None, error_type=None, request_id=None):
        if kind not in KINDS:
            raise ValueError("unknown model error kind %r" % (kind,))
        super().__init__("model call failed: %s" % kind)
        self.kind = kind
        self.error_key = ERROR_KEYS[kind]
        # 비밀이 아닌 진단 정보만 남긴다
        self.status_code = status_code
        self.error_type = error_type
        self.request_id = request_id


# ---------- 전송이 던지는 중립 예외 (진짜·가짜 공통) ----------
class TransportError(Exception):
    """전송 실패 (API 오류, 연결 오류). 메시지는 고정 문구."""

    kind = "api_error"

    def __init__(self, status_code=None, error_type=None, request_id=None):
        super().__init__("transport failed: %s" % self.kind)
        self.status_code = status_code
        self.error_type = error_type
        self.request_id = request_id


class TransportTimeout(TransportError):
    """전송 시간 초과."""

    kind = "timeout"


def _safe_str(v):
    # 짧은 식별 문자열만 남긴다 (request id, 오류 종류 같은 것)
    return v if isinstance(v, str) and len(v) <= 128 else None


def _transport_error_from_sdk(exc):
    """SDK 예외 -> 중립 예외 (원문 메시지, 본문, 요청 헤더는 버린다)."""
    status = getattr(exc, "status_code", None)
    status = status if isinstance(status, int) else None
    err_type = _safe_str(getattr(exc, "type", None))
    req_id = _safe_str(getattr(exc, "request_id", None))
    if isinstance(exc, anthropic.APITimeoutError):
        return TransportTimeout(status, err_type, req_id)
    return TransportError(status, err_type, req_id)


class RealTransport:
    """anthropic.Anthropic 을 감싼 진짜 전송. 키는 SDK 클라이언트 안에만 있고 이 객체의 repr 에 나오지 않는다."""

    def __init__(self, client):
        self._client = client

    def __repr__(self):
        return "RealTransport()"

    def _call(self, fn, request):
        failure = None
        try:
            return fn(**request)
        except anthropic.AnthropicError as e:
            # except 블록 안에서 다시 던지면 원래 예외가 __context__ 로 붙으므로, 밖에서 던진다
            failure = _transport_error_from_sdk(e)
        raise failure

    def create(self, **request):
        return self._call(self._client.messages.create, request)

    def count_tokens(self, **request):
        return self._call(self._client.messages.count_tokens, request)


def real_transport(api_key):
    """진짜 전송을 만든다 (네트워크는 첫 호출 때 쓴다). SDK 기본 재시도(max_retries=2)는 그대로."""
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("an API key is required")
    return RealTransport(anthropic.Anthropic(api_key=api_key.strip()))


def read_api_key(env_path):
    """주어진 .env 파일에서 ANTHROPIC_API_KEY 값을 읽는다. 파일이나 값이 없으면 None.

    다른 곳(환경 변수, 프로필)은 보지 않는다. 값은 출력하거나 기록하지 않는다.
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
        if not sep or name.strip() != "ANTHROPIC_API_KEY":
            continue
        value = value.strip()
        # 따옴표로 감싼 값이면 벗긴다
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        return value or None
    return None


def _kind_of(exc):
    """예외 -> ModelError 종류. 모델 호출 실패가 아니면 None (프로그램 버그는 그대로 올라간다)."""
    if isinstance(exc, TransportError):
        return exc.kind
    if isinstance(exc, anthropic.APITimeoutError):
        return "timeout"
    if isinstance(exc, anthropic.AnthropicError):
        return "api_error"
    return None


class ModelClient:
    """모든 모델 호출의 입구. config 는 settings.load_agent_config() 가 돌려준 dict."""

    def __init__(self, transport, data_root=None, config=None):
        self.transport = transport
        self.data_root = data_root
        self.config = config if config is not None else agent_settings.load_agent_config()
        self.model = self.config["model"]
        self.cap_usd = float(self.config["cap_usd"])
        self.rates = self.config["rates_usd_per_million"]
        self.timeout_s = self.config["request_timeout_s"]

    # ---------- 공개 메서드 ----------
    def spent_usd(self):
        """지금까지 기록된 예상 비용 (기록이 깨졌으면 UsageLogError)."""
        return usage_log.total_usd(self.data_root)

    def create(self, call_type, **request):
        """messages.create 한 번. 응답(SDK Message 모양)을 돌려준다."""
        if call_type == COUNT_TOKENS:
            raise ValueError("use count_tokens() for the count_tokens call type")
        self._check_call_type(call_type)
        self._check_budget()
        req = self._with_defaults(call_type, request, for_count=False)
        resp = self._send(self.transport.create, req)
        # 응답이 왔으면(거절이어도) 토큰을 기록한다
        u = getattr(resp, "usage", None)
        self._log(call_type, req["model"],
                  getattr(u, "input_tokens", 0), getattr(u, "cache_read_input_tokens", 0),
                  getattr(u, "cache_creation_input_tokens", 0), getattr(u, "output_tokens", 0))
        if getattr(resp, "stop_reason", None) == "refusal":
            raise ModelError("refusal", request_id=_safe_str(getattr(resp, "id", None)))
        return resp

    def count_tokens(self, call_type=COUNT_TOKENS, **request):
        """messages.count_tokens 한 번 (무료). 응답(.input_tokens)을 돌려준다."""
        self._check_call_type(call_type)
        self._check_budget()
        req = self._with_defaults(call_type, request, for_count=True)
        resp = self._send(self.transport.count_tokens, req)
        # 무료 엔드포인트: usd 0, input 칸에 센 토큰 수
        self._log(call_type, req["model"], getattr(resp, "input_tokens", 0), 0, 0, 0, usd=0.0)
        return resp

    # ---------- 내부 단계 ----------
    def _check_call_type(self, call_type):
        if call_type not in agent_settings.CALL_TYPES:
            raise ValueError("unknown call type %r (allowed: %s)" % (call_type, list(agent_settings.CALL_TYPES)))

    def _check_budget(self):
        """기록을 더해서 상한 이상이면 BudgetReached. 기록이 깨졌어도 BudgetReached."""
        try:
            spent = usage_log.total_usd(self.data_root)
        except usage_log.UsageLogError:
            raise BudgetReached(None, self.cap_usd, reason="usage_log_unreadable") from None
        if spent >= self.cap_usd:
            raise BudgetReached(spent, self.cap_usd)

    def _with_defaults(self, call_type, request, for_count):
        """요청 사본에 기본값을 채운다. 호출한 쪽의 dict 는 바꾸지 않는다."""
        req = copy.deepcopy(request)
        model = req.setdefault("model", self.model)
        if model != self.model:
            raise ValueError("model %r is not the configured model %r" % (model, self.model))
        req.setdefault("timeout", self.timeout_s)
        if not for_count:
            max_tokens = self.config.get("max_tokens", {}).get(call_type)
            if max_tokens is not None:
                req.setdefault("max_tokens", max_tokens)
            effort = self.config.get("effort", {}).get(call_type)
            if effort is not None:
                oc = dict(req.get("output_config") or {})
                oc.setdefault("effort", effort)
                req["output_config"] = oc
        return req

    def _send(self, fn, req):
        """전송을 부르고, 실패를 ModelError 로 바꾼다 (원래 예외는 달지 않는다)."""
        failure = None
        try:
            return fn(**req)
        except Exception as e:  # noqa: BLE001 (종류를 보고 모델 실패만 바꾼다)
            kind = _kind_of(e)
            if kind is None:
                raise   # 모델 실패가 아닌 버그는 그대로
            if isinstance(e, TransportError):
                failure = ModelError(kind, e.status_code, e.error_type, e.request_id)
            else:
                st = getattr(e, "status_code", None)
                failure = ModelError(kind, st if isinstance(st, int) else None,
                                     _safe_str(getattr(e, "type", None)), _safe_str(getattr(e, "request_id", None)))
        # except 블록 밖에서 던져서 __context__ 에 원래 예외가 남지 않게 한다
        raise failure

    def _log(self, call_type, model, input_tokens, cache_read, cache_write, output_tokens, usd=None):
        line = usage_log.usage_line(call_type, model, input_tokens, cache_read, cache_write, output_tokens,
                                    self.rates, usd=usd)
        usage_log.append_usage(self.data_root, line)

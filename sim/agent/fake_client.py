"""가짜 전송(fake transport): 테스트와 평가 전용. 네트워크도 API 키도 쓰지 않는다.

진짜 전송과 같은 모양:
    FakeTransport(script).create(**request)        -> 대본의 다음 응답
    FakeTransport(script).count_tokens(**request)  -> 대본의 다음 응답 (또는 token_count 기본값)
보낸 요청은 모두 깊은 사본으로 .requests 에 남는다 (.calls 에는 (메서드 이름, 요청)).

대본(script) 한 칸은 다음 중 하나다:
- 응답 객체 (아래 만들기 함수들)            -> 그대로 돌려준다
- 예외 객체 (api_error(), timeout_error())  -> 던진다
- 함수 f(request)                            -> f 가 돌려준 응답을 쓴다 (f 가 예외를 던져도 된다)
대본이 떨어지면 FakeScriptExhausted 를 던진다.

응답 객체는 SDK Message 처럼 생겼다:
    .content (블록 목록: .type "text"(.text, .citations) / "tool_use"(.id, .name, .input)),
    .stop_reason, .stop_details, .usage(.input_tokens, .output_tokens, .cache_read_input_tokens,
    .cache_creation_input_tokens), .model, .id, .role, .type. 블록과 응답에는 model_dump() 가 있다.
만드는 응답은 모두 가상(FICTIONAL)이다.

예:
    t = FakeTransport([
        text_response(cited_text("쌍꺼풀 수술 뒤 붓기는 ...", cited="붓기는 ...", document_index=0, document_title="출처 A")),
        tool_use_response("suggest_handoff", {"reason": "비용 문의"}),
        json_response({"class": "none"}),
        refusal_response(), api_error(), timeout_error(),
    ])
"""
import copy
import itertools
import json

from agent.model_client import TransportError, TransportTimeout

IS_TEST_DOUBLE = True
DEFAULT_MODEL = "claude-haiku-5-5"
_ids = itertools.count(1)


class FakeScriptExhausted(AssertionError):
    """대본에 남은 응답이 없다 (테스트가 예상보다 많이 불렀다)."""


def _dump(v):
    # model_dump 가 있는 객체는 dict 로, 목록은 안쪽까지 바꾼다
    if hasattr(v, "model_dump"):
        return v.model_dump()
    if isinstance(v, list):
        return [_dump(x) for x in v]
    return copy.deepcopy(v)


class _Obj:
    """속성 몇 개를 가진 단순 객체. model_dump() 는 SDK 처럼 dict 를 돌려준다."""

    _fields = ()

    def model_dump(self, **_ignored):
        return {k: _dump(getattr(self, k)) for k in self._fields}

    def __repr__(self):
        return "%s(%s)" % (type(self).__name__, ", ".join("%s=%r" % (k, getattr(self, k)) for k in self._fields))

    def __eq__(self, other):
        return type(self) is type(other) and self.model_dump() == other.model_dump()


class FakeCitation(_Obj):
    """텍스트 출처 인용 (SDK CitationCharLocation 모양)."""

    _fields = ("type", "cited_text", "document_index", "document_title", "start_char_index", "end_char_index")

    def __init__(self, cited_text, document_index=0, document_title=None, start_char_index=0, end_char_index=None):
        self.type = "char_location"
        self.cited_text = cited_text
        self.document_index = document_index
        self.document_title = document_title
        self.start_char_index = start_char_index
        self.end_char_index = start_char_index + len(cited_text) if end_char_index is None else end_char_index


class FakeTextBlock(_Obj):
    _fields = ("type", "text", "citations")

    def __init__(self, text, citations=None):
        self.type = "text"
        self.text = text
        self.citations = list(citations) if citations else None   # SDK 처럼 인용이 없으면 None


class FakeToolUseBlock(_Obj):
    _fields = ("type", "id", "name", "input")

    def __init__(self, name, input, id=None):
        self.type = "tool_use"
        self.id = id or "toolu_fake_%d" % next(_ids)
        self.name = name
        self.input = copy.deepcopy(input)


class FakeUsage(_Obj):
    _fields = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")

    def __init__(self, input_tokens=100, output_tokens=20, cache_read_input_tokens=0, cache_creation_input_tokens=0):
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cache_read_input_tokens = cache_read_input_tokens
        self.cache_creation_input_tokens = cache_creation_input_tokens


class FakeStopDetails(_Obj):
    _fields = ("type", "category", "explanation")

    def __init__(self, category=None, explanation=None):
        self.type = "refusal"
        self.category = category
        self.explanation = explanation


class FakeMessage(_Obj):
    _fields = ("id", "type", "role", "model", "content", "stop_reason", "stop_details", "usage")

    def __init__(self, content, stop_reason="end_turn", usage=None, model=DEFAULT_MODEL, stop_details=None, id=None):
        self.id = id or "msg_fake_%d" % next(_ids)
        self.type = "message"
        self.role = "assistant"
        self.model = model
        self.content = list(content)
        self.stop_reason = stop_reason
        self.stop_details = stop_details
        self.usage = usage if usage is not None else FakeUsage()


class FakeTokenCount(_Obj):
    _fields = ("input_tokens",)

    def __init__(self, input_tokens):
        self.input_tokens = input_tokens


# ---------- 만들기 함수 (대본 쓰기용) ----------
def usage(input_tokens=100, output_tokens=20, cache_read=0, cache_write=0):
    """토큰 사용량. cache_read = cache_read_input_tokens, cache_write = cache_creation_input_tokens."""
    return FakeUsage(input_tokens, output_tokens, cache_read, cache_write)


def citation(cited_text, document_index=0, document_title=None, start_char_index=0, end_char_index=None):
    """인용 하나 (end_char_index 가 없으면 start + len(cited_text))."""
    return FakeCitation(cited_text, document_index, document_title, start_char_index, end_char_index)


def text_block(text, citations=None):
    """텍스트 블록. citations 는 citation(...) 목록 (없으면 인용 없음)."""
    return FakeTextBlock(text, citations)


def cited_text(text, cited=None, document_index=0, document_title=None, start_char_index=0, end_char_index=None):
    """인용 하나가 달린 텍스트 블록. cited(인용된 원문)가 없으면 text 를 그대로 쓴다."""
    c = citation(text if cited is None else cited, document_index, document_title, start_char_index, end_char_index)
    return FakeTextBlock(text, [c])


def tool_use_block(name, input, id=None):
    """도구 호출 블록 (id 가 없으면 toolu_fake_<n>)."""
    return FakeToolUseBlock(name, input, id)


def message(content, stop_reason="end_turn", usage=None, model=DEFAULT_MODEL, stop_details=None):
    """아무 응답. content 안의 문자열은 인용 없는 텍스트 블록으로 바꾼다."""
    blocks = [FakeTextBlock(b) if isinstance(b, str) else b for b in content]
    return FakeMessage(blocks, stop_reason, usage, model, stop_details)


def text_response(*blocks, usage=None, stop_reason="end_turn"):
    """최종 답 (stop_reason end_turn). blocks 는 문자열 또는 text_block/cited_text 블록."""
    return message(blocks, stop_reason, usage)


def tool_use_response(name, input, id=None, text=None, usage=None):
    """도구 하나를 부르는 응답 (stop_reason tool_use). text 가 있으면 앞에 텍스트 블록을 둔다."""
    blocks = ([FakeTextBlock(text)] if text else []) + [FakeToolUseBlock(name, input, id)]
    return FakeMessage(blocks, "tool_use", usage)


def tool_uses_response(*tool_blocks, text=None, usage=None):
    """도구 여러 개를 한 번에 부르는 응답. tool_blocks 는 tool_use_block(...) 들."""
    blocks = ([FakeTextBlock(text)] if text else []) + list(tool_blocks)
    return FakeMessage(blocks, "tool_use", usage)


def json_response(obj, usage=None):
    """구조화 출력(output_config.format) 응답: 첫 블록이 JSON 텍스트."""
    return FakeMessage([FakeTextBlock(json.dumps(obj, ensure_ascii=False))], "end_turn", usage)


def refusal_response(usage=None, category=None):
    """안전 분류기의 거절 (stop_reason refusal, 내용 없음)."""
    return FakeMessage([], "refusal", usage or FakeUsage(100, 0), stop_details=FakeStopDetails(category))


def token_count(n):
    """count_tokens 응답."""
    return FakeTokenCount(n)


def api_error(status_code=500, error_type="api_error"):
    """대본에 넣으면 던져지는 API 오류 (진짜 전송이 SDK 오류를 바꾼 것과 같은 모양)."""
    return TransportError(status_code, error_type, "req_fake")


def timeout_error():
    """대본에 넣으면 던져지는 시간 초과."""
    return TransportTimeout(None, None, None)


class FakeTransport:
    """대본대로 답하고 받은 요청을 모두 적어 두는 가짜 전송.

    script: 응답/예외/함수 목록 (create 와 count_tokens 가 함께 쓴다, 앞에서부터 하나씩).
    token_count: 주면 count_tokens 는 대본을 쓰지 않고 언제나 이 수를 돌려준다.
    """

    def __init__(self, script=(), token_count=None):
        self.script = list(script)
        self.token_count = token_count
        self.requests = []   # 받은 요청의 깊은 사본 (순서대로)
        self.calls = []      # (메서드 이름, 요청 사본)

    def add(self, *items):
        """대본 끝에 더한다."""
        self.script.extend(items)

    def _next(self, method, request):
        rec = copy.deepcopy(request)
        self.requests.append(rec)
        self.calls.append((method, rec))
        if not self.script:
            raise FakeScriptExhausted("fake transport script ran out at call %d (%s)" % (len(self.calls), method))
        item = self.script.pop(0)
        if callable(item) and not isinstance(item, (BaseException, _Obj)):
            item = item(copy.deepcopy(request))   # 함수 칸: 요청을 보고 응답을 만든다
        if isinstance(item, BaseException):
            raise item
        return item

    def create(self, **request):
        return self._next("create", request)

    def count_tokens(self, **request):
        if self.token_count is not None:
            rec = copy.deepcopy(request)
            self.requests.append(rec)
            self.calls.append(("count_tokens", rec))
            return FakeTokenCount(self.token_count)
        return self._next("count_tokens", request)

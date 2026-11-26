"""테스트용 가짜 이미지 전송. 네트워크도, openai SDK 도, API 키도 쓰지 않는다.

진짜 전송과 같은 모양:
    FakeImageTransport(script).generate(**request) -> 대본의 다음 응답
    FakeImageTransport(script).edit(**request)     -> 대본의 다음 응답
보낸 요청은 모두 사본으로 .requests 에 남는다 (.calls 에는 (호출 종류, 요청)).

대본(script) 한 칸은 다음 중 하나다:
- None                  -> 기본 응답 (fake_png() 이미지 한 장, 고정 사용량)
- bytes (PNG)           -> 그 PNG 로 만든 응답
- 응답 객체 (fake_response())
- 예외 객체 (api_error(), timeout_error()) -> 던진다
- 함수 f(kind, request) -> f 가 돌려준 칸을 쓴다 (f 가 예외를 던져도 된다)
script 를 주지 않으면 언제나 기본 응답이다. 대본이 떨어지면 FakeScriptExhausted.

만드는 이미지는 PIL 로 칠한 단색 사각형이다 (가상 FICTIONAL, 얼굴이 아니다).
"""
import base64
import copy
import io

from PIL import Image

from imagegen.client import TransportError, TransportTimeout

IS_TEST_DOUBLE = True
# 고정 사용량 (가상 값): generate 는 텍스트만, edit 는 텍스트 + 입력 이미지
FAKE_USAGE = {
    "generate": {"text": 60, "image": 0, "output": 1056},
    "edit": {"text": 70, "image": 1056, "output": 1056},
}
_COLORS = [(200, 170, 150), (180, 150, 130), (160, 190, 200), (210, 200, 170)]


class FakeScriptExhausted(AssertionError):
    """대본에 남은 응답이 없다 (테스트가 예상보다 많이 불렀다)."""


def fake_png(size=64, color=(200, 170, 150)):
    """단색 PNG 바이트 (가상 이미지)."""
    buf = io.BytesIO()
    Image.new("RGB", (size, size), color).save(buf, format="PNG")
    return buf.getvalue()


class _Obj:
    """속성 몇 개를 가진 단순 객체 (SDK 응답 모양 흉내)."""

    def __init__(self, **fields):
        self.__dict__.update(fields)

    def __repr__(self):
        return "%s(%s)" % (type(self).__name__, ", ".join("%s=%r" % kv for kv in sorted(self.__dict__.items())))


class FakeImagesResponse(_Obj):
    """SDK ImagesResponse 모양: .data[0].b64_json, .usage(.input_tokens, .output_tokens, .input_tokens_details)."""


def fake_response(png=None, text_tokens=60, image_tokens=0, output_tokens=1056):
    """응답 하나를 만든다. png 를 주지 않으면 fake_png()."""
    png = fake_png() if png is None else png
    details = _Obj(text_tokens=text_tokens, image_tokens=image_tokens)
    usage = _Obj(input_tokens=text_tokens + image_tokens, output_tokens=output_tokens,
                 total_tokens=text_tokens + image_tokens + output_tokens, input_tokens_details=details)
    return FakeImagesResponse(created=0, data=[_Obj(b64_json=base64.b64encode(png).decode("ascii"))],
                              usage=usage, output_format="png")


def empty_response(text_tokens=60, image_tokens=0, output_tokens=0):
    """이미지가 없는 응답 (no_image 오류 확인용)."""
    resp = fake_response(text_tokens=text_tokens, image_tokens=image_tokens, output_tokens=output_tokens)
    resp.data = []
    return resp


def api_error(status_code=500, error_type="server_error", request_id="req_fake_1"):
    """API 오류 (중립 예외)."""
    return TransportError(status_code, error_type, request_id)


def timeout_error():
    """시간 초과 (중립 예외)."""
    return TransportTimeout()


class FakeImageTransport:
    """대본대로 답하는 가짜 전송. 요청을 기록한다."""

    def __init__(self, script=None):
        self._script = None if script is None else list(script)
        self.calls = []
        self._n = 0

    @property
    def requests(self):
        return [req for _, req in self.calls]

    def generate(self, **request):
        return self._answer("generate", request)

    def edit(self, **request):
        return self._answer("edit", request)

    def _answer(self, kind, request):
        # 요청 사본을 남긴다 (바이트는 그대로 복사된다)
        self.calls.append((kind, copy.deepcopy(request)))
        if self._script is None:
            item = None
        elif self._script:
            item = self._script.pop(0)
        else:
            raise FakeScriptExhausted("fake image script is empty (call %d)" % (len(self.calls),))
        if callable(item) and not isinstance(item, BaseException):
            item = item(kind, request)
        if isinstance(item, BaseException):
            raise item
        return self._to_response(kind, item)

    def _to_response(self, kind, item):
        if item is None or isinstance(item, (bytes, bytearray)):
            u = FAKE_USAGE[kind]
            # 호출마다 색을 바꿔서 후보 이미지가 서로 다르게 보이게 한다
            png = bytes(item) if item is not None else fake_png(color=_COLORS[self._n % len(_COLORS)])
            self._n += 1
            return fake_response(png, u["text"], u["image"], u["output"])
        return item

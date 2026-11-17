"""모든 방법(method)이 함께 쓰는 하나의 인터페이스와, methods.json 의 runner 이름으로 클래스를 찾는 기능.

방법을 만드는 법 (모든 방법이 같다):
    m = make_method(method_id, entry, settings)   # entry = methods.json 의 그 방법 항목, settings = simulator_config.json
    info = m.prepare()                            # 딱 한 번 (모델 읽기 등). 정보 dict 를 돌려준다
    raw = m.generate(face_input, visible_change_id, visible_change, edit_prompt, seed)   # 여러 번
    m.close()

generate 의 약속:
- face_input = {"image": HxWx3 uint8 RGB, "landmarks": (478, 2) float, 그 이미지의 픽셀 좌표, ...}.
  이미지 크기는 방법의 작업 크기(entry["working_size"])다. 크기 바꾸기(원래 크기 -> 작업 크기 -> 원래 크기)는
  러너(T7)가 한다. AI 방법은 작업 크기 이미지를 받는다. 방법 A 는 working_size 가 얼굴 입력 크기(1024)와
  같으므로 실제로는 원래 크기 그대로 받는다 (방법 A 는 어떤 크기든 받은 크기 그대로 처리한다).
- 돌려주는 값: 받은 이미지와 같은 크기의 HxWx3 uint8 "날 것(raw)" 이미지. 합성(composite)과 드리프트 검사는
  러너가 한다. 방법은 부위 바깥을 지키지 않아도 된다 (합성이 지킨다). 방법 A 는 스스로도 D 바깥을 지킨다.
- seed: 시드를 쓰는 방법만 쓴다 (entry["seeded"]). 방법 A 는 무시한다. edit_prompt 도 쓰는 방법만 쓴다.
- 이 방법이 지원하지 않는 보이는 변화면 NotSupported 를 던진다.

runner 이름: "simulator.methods.<모듈>" (모듈의 METHOD_CLASS 를 쓴다) 또는
"simulator.methods.<모듈>:<클래스>" (그 클래스를 쓴다). 모듈은 쓸 때만 import 하므로, 이 파일을 읽어도
torch 같은 모델 패키지는 import 되지 않는다. 새 모델을 더하거나 빼는 일은 methods.json 을 고치는 일이고,
새 모듈은 methods/ 안에만 둔다.
"""
import importlib
import time

import numpy as np

RUNNER_PREFIX = "simulator.methods."
FAKE_MODULE = "simulator.methods.fake"   # 테스트 대역 모듈: 진짜 methods.json 에는 절대 나오면 안 된다


class MethodError(Exception):
    """방법 쪽 오류의 기본 클래스."""


class NotSupported(MethodError):
    """이 방법은 이 보이는 변화를 만들 수 없다 (예: 방법 A 와 쌍꺼풀)."""


class UnknownRunner(MethodError):
    """runner 이름으로 방법 클래스를 찾을 수 없다."""


class Method:
    """모든 방법의 기본 클래스. 하위 클래스는 generate 를 꼭, prepare 는 필요하면 고친다."""

    def __init__(self, method_id, entry, settings):
        self.method_id = method_id    # 예: "A", "B2"
        self.entry = dict(entry)      # methods.json 의 이 방법 항목 (복사본)
        self.settings = dict(settings or {})   # simulator_config.json 내용
        self.prepared = False
        self.last_notes = {}          # 마지막 generate 가 남긴 메모 (worker 결과의 "notes" 로 나간다)

    def prepare(self):
        """한 번만 부른다. 모델을 읽는 방법은 여기서 읽는다. -> 정보 dict (예: {"model_id": ...})."""
        self.prepared = True
        return {}

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        """-> 받은 이미지와 같은 크기의 HxWx3 uint8 raw 이미지."""
        raise NotImplementedError

    # 메모리 측정 고리: GPU 메모리를 따로 잴 수 있는 방법만 고친다. 기본은 측정 안 함(None).
    def memory_begin(self):
        pass

    def memory_end(self):
        return None

    def close(self):
        pass


def split_runner(runner):
    """"simulator.methods.x" 또는 "simulator.methods.x:Cls" -> (모듈 이름, 클래스 이름 또는 None)."""
    if not isinstance(runner, str) or not runner.startswith(RUNNER_PREFIX):
        raise UnknownRunner("runner must start with %r, got %r" % (RUNNER_PREFIX, runner))
    module, _, cls = runner.partition(":")
    return module, (cls or None)


def is_fake_runner(runner):
    """runner 가 테스트 대역(fake) 모듈을 가리키면 True."""
    try:
        module, _ = split_runner(runner)
    except UnknownRunner:
        return False
    return module == FAKE_MODULE


def method_class(runner, allow_fake=False):
    """runner 이름 -> Method 하위 클래스. 테스트가 아니면 fake 모듈은 거절한다 (allow_fake=False)."""
    module_name, cls_name = split_runner(runner)
    if module_name == FAKE_MODULE and not allow_fake:
        raise UnknownRunner("test-only fake runner %r is not allowed here" % runner)
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as e:
        if e.name == module_name:
            raise UnknownRunner("no method module %r" % module_name) from e
        raise   # 모듈 안에서 다른 패키지(예: 모델 패키지)가 없으면 그 오류를 그대로 보여 준다
    cls = getattr(module, cls_name or "METHOD_CLASS", None)
    if not (isinstance(cls, type) and issubclass(cls, Method)):
        raise UnknownRunner("%r does not name a Method class" % runner)
    return cls


def make_method(method_id, entry, settings, allow_fake=False):
    """methods.json 항목으로 방법 객체를 만든다 (아직 prepare 하지 않음)."""
    cls = method_class(entry["runner"], allow_fake=allow_fake)
    return cls(method_id, entry, settings)


def find_method(methods, method_id, settings, allow_fake=False):
    """{id: entry} (config.load_methods 결과 또는 같은 모양의 dict) 에서 하나를 찾아 만든다."""
    if method_id not in methods:
        raise UnknownRunner("unknown method id %r" % method_id)
    return make_method(method_id, methods[method_id], settings, allow_fake=allow_fake)


def check_raw(raw, face_input):
    """raw 이미지가 받은 이미지와 같은 크기의 HxWx3 uint8 인지 확인하고 돌려준다."""
    raw = np.asarray(raw)
    shape = np.asarray(face_input["image"]).shape
    if raw.dtype != np.uint8 or raw.shape != shape:
        raise MethodError("raw image must be uint8 %s, got %s %s" % (shape, raw.dtype, raw.shape))
    return raw


def run_generate(method, face_input, visible_change_id, visible_change, edit_prompt, seed):
    """generate 한 번을 재고, 예외를 오류 결과로 바꾼다. 같은 프로세스(방법 A)와 worker 가 함께 쓴다.

    성공: {"ok": True, "image": raw, "gen_seconds": float, "gpu_mem_peak_mb": float|None, "notes": dict}
    실패: {"ok": False, "reason": "error", "error_type": 예외 이름, "message": str, "gen_seconds": float,
           "gpu_mem_peak_mb": None, "notes": dict}
    (NotSupported 는 reason "not_supported")
    """
    method.last_notes = {}
    t0 = time.perf_counter()
    try:
        method.memory_begin()
        raw = method.generate(face_input, visible_change_id, visible_change, edit_prompt, seed)
        gen_s = time.perf_counter() - t0   # 생성 시간은 generate 만 잰다 (파일 저장 제외)
        gpu = method.memory_end()
        raw = check_raw(raw, face_input)
        return {"ok": True, "image": raw, "gen_seconds": gen_s, "gpu_mem_peak_mb": gpu,
                "notes": dict(method.last_notes)}
    except Exception as e:   # 보통 예외: 실패 결과로 바꾸고 계속 간다
        reason = "not_supported" if isinstance(e, NotSupported) else "error"
        return {"ok": False, "reason": reason, "error_type": type(e).__name__, "message": str(e)[:500],
                "gen_seconds": time.perf_counter() - t0, "gpu_mem_peak_mb": None,
                "notes": dict(method.last_notes)}

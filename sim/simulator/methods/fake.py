"""테스트 대역(fake) 방법들. 테스트 전용이다.

!!! 이 모듈은 진짜 sim/methods.json 에 절대 나오면 안 된다. !!!
테스트는 임시 설정 사본(또는 config dict)에 "runner": "simulator.methods.fake:<클래스>" 로 등록하고,
찾기 기능에 allow_fake=True 를 준다. allow_fake 없이는 base.method_class 가 이 모듈을 거절한다.

모델을 읽지 않고, 네트워크도 쓰지 않는다. 만드는 이미지는 모두 가상(FICTIONAL)이다.

설정 항목(entry)에서 읽는 테스트용 키 (모두 선택):
- "fake_fail_calls": [1, 3]  -> FakeRaise / FakeExit 가 이 번째(1부터) 호출에서만 실패. 없으면 매번 실패.
- "fake_exit_code": 7        -> FakeExit 의 종료 코드.
- "fake_sleep_s": 30         -> FakeHang 이 잠자는 시간.
- "test_post_composite_drift": 40  -> 합성 "뒤"에 D 바깥 픽셀을 이만큼 바꾸라는 표시 (아래 설명).

드리프트 주입에 대해 (T7 러너용):
합성이 올바르면 D 바깥 픽셀은 원본과 비트 단위로 같다. 그래서 raw 이미지 바깥을 망가뜨리는 FakeOutsideDrift 로는
drift 를 만들 수 없다 (합성이 지운다; 그것을 확인하는 테스트에 쓴다). AC-A11 의 "주입된 드리프트"는 이렇게 만든다:
러너는 합성 직후, 드리프트 검사 직전에
    amount = fake.post_composite_drift(entry)
    if amount: result = fake.apply_post_composite_drift(result, geometry.outside, amount)
를 부른다. post_composite_drift 는 runner 가 이 fake 모듈일 때만 0 이 아닌 값을 돌려주므로, 진짜 방법에는
아무 영향이 없다. 값은 설정 항목에 있으므로 같은 프로세스든 worker 든 똑같이 동작한다.
"""
import os
import sys
import time

import numpy as np

from .base import Method, is_fake_runner

IS_TEST_DOUBLE = True
MODEL_MODULES = ("torch", "mflux", "diffusers", "transformers", "mlx")
OFFLINE_VARS = ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE")
WORKER_FLAG = "SIM_WORKER_PROCESS"   # worker.py 가 worker 프로세스 안에서 "1"로 둔다


def loaded_model_modules():
    """지금 이 프로세스에 import 된 모델 패키지 이름들."""
    return sorted(m for m in MODEL_MODULES if m in sys.modules)


def post_composite_drift(entry):
    """합성 뒤 주입할 드리프트 양 (0..255). fake runner 가 아니면 언제나 0."""
    if not is_fake_runner(entry.get("runner")):
        return 0
    return int(entry.get("test_post_composite_drift") or 0)


def apply_post_composite_drift(image, outside_mask, amount):
    """D 바깥(outside_mask) 픽셀에 amount 를 더한 새 이미지 (테스트 전용)."""
    out = np.asarray(image).astype(np.int16)
    out[outside_mask] += int(amount)
    return np.clip(out, 0, 255).astype(np.uint8)


class FakeMethod(Method):
    """모든 fake 의 기본. 호출 횟수를 센다."""

    fake = True

    def __init__(self, method_id, entry, settings):
        super().__init__(method_id, entry, settings)
        self.calls = 0
        self.prepare_calls = 0

    def prepare(self):
        self.prepare_calls += 1
        self.prepared = True
        return {"model_id": "fake:" + type(self).__name__, "pid": os.getpid()}

    def _count(self, edit_prompt, seed):
        self.calls += 1
        self.last_notes = {"calls": self.calls, "prepare_calls": self.prepare_calls, "seed": seed,
                           "edit_prompt": edit_prompt, "pid": os.getpid()}

    def _fails_now(self):
        fail = self.entry.get("fake_fail_calls")
        return fail is None or self.calls in fail


class FakeWholeChange(FakeMethod):
    """이미지 전체를 바꾼다 (색 반전). 합성이 부위 바깥을 지키는지 볼 때 쓴다 (AC-A9)."""

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        self._count(edit_prompt, seed)
        return 255 - np.asarray(face_input["image"])


class FakeOutsideDrift(FakeMethod):
    """부위 안은 그대로 두고, 부위에서 먼 바깥 픽셀만 바꾼다. 합성 후에는 지워져야 한다.
    (합성 뒤 드리프트를 만들려면 "test_post_composite_drift" 를 쓴다 — 모듈 설명 참고.)"""

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        from .. import compose, regions
        self._count(edit_prompt, seed)
        img = np.asarray(face_input["image"])
        lm = np.asarray(face_input["landmarks"], dtype=np.float64)
        region = regions.region_mask(visible_change["region"], lm, size=img.shape[:2])
        geo = compose.build_geometry(region, regions.face_width(lm), self.settings.get("D_frac_of_W"))
        out = img.astype(np.int16)
        out[geo.outside] += 40
        return np.clip(out, 0, 255).astype(np.uint8)


class FakeRaise(FakeMethod):
    """정해진 호출에서 예외를 던진다. 그 밖의 호출은 원본 복사본을 돌려준다."""

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        self._count(edit_prompt, seed)
        if self._fails_now():
            raise RuntimeError("fake method failure (test)")
        return np.asarray(face_input["image"]).copy()


class FakeExit(FakeMethod):
    """정해진 호출에서 worker 프로세스를 바로 끝낸다. worker 밖(같은 프로세스)에서는 끝내지 않고 예외를 던진다."""

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        self._count(edit_prompt, seed)
        if self._fails_now():
            if os.environ.get(WORKER_FLAG) == "1":
                os._exit(int(self.entry.get("fake_exit_code", 7)))
            raise RuntimeError("fake exit outside a worker process (test)")
        return np.asarray(face_input["image"]).copy()


class FakeHang(FakeMethod):
    """오래 잠든다 (멈춘 worker 흉내). 시간 제한 테스트용."""

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        self._count(edit_prompt, seed)
        time.sleep(float(self.entry.get("fake_sleep_s", 3600)))
        return np.asarray(face_input["image"]).copy()


class FakePrepareRaise(FakeMethod):
    """prepare 에서 실패한다 (모델 읽기 실패 흉내)."""

    def prepare(self):
        self.prepare_calls += 1
        raise RuntimeError("fake prepare failure (test)")

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        raise RuntimeError("not prepared")


class FakeCounting(FakeWholeChange):
    """호출 횟수를 notes 로 알려 준다 (이미지 전체 변경). 재시도 횟수 검사용."""


class FakeEnv(FakeMethod):
    """프로세스 환경을 notes 로 알려 준다: 오프라인 변수 3개, 불려 온 모델 패키지, pid."""

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        self._count(edit_prompt, seed)
        self.last_notes["env"] = {k: os.environ.get(k) for k in OFFLINE_VARS + (WORKER_FLAG,)}
        self.last_notes["model_modules"] = loaded_model_modules()
        return np.asarray(face_input["image"]).copy()


METHOD_CLASS = FakeWholeChange

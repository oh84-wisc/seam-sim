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

한 장면에서만 드리프트 (T5, AC-A11 용): FakeDriftOnView 항목은 "fake_drift_view": "profile" 을 가진다.
그러면 post_composite_drift(entry, view) 는 그 장면일 때만 0 이 아닌 값을 돌려준다
(양은 "test_post_composite_drift", 없으면 DEFAULT_VIEW_DRIFT). 러너는 장면을 함께 넘겨야 한다:
    amount = fake.post_composite_drift(entry, view)
view 를 넘기지 않으면 "front" 로 본다. 선택 키 "fake_drift_seeds": [1000] 이면 그 시드에서만 드리프트한다
(post_composite_drift(entry, view, seed)); 없으면 그 장면의 모든 시드에서 드리프트한다.
"""
import os
import sys
import time

import numpy as np

from .base import FRONT, VIEWS, Method, face_input_view, is_fake_runner

IS_TEST_DOUBLE = True
MODEL_MODULES = ("torch", "mflux", "diffusers", "transformers", "mlx")
OFFLINE_VARS = ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE")
WORKER_FLAG = "SIM_WORKER_PROCESS"   # worker.py 가 worker 프로세스 안에서 "1"로 둔다


def loaded_model_modules():
    """지금 이 프로세스에 import 된 모델 패키지 이름들."""
    return sorted(m for m in MODEL_MODULES if m in sys.modules)


DEFAULT_VIEW_DRIFT = 40   # FakeDriftOnView 의 기본 드리프트 양 (0..255)


def post_composite_drift(entry, view=None, seed=None):
    """합성 뒤 주입할 드리프트 양 (0..255). fake runner 가 아니면 언제나 0.

    entry 에 "fake_drift_view" 가 있으면 그 장면(view, 없으면 "front")일 때만 드리프트한다.
    "fake_drift_seeds" 가 있으면 그 시드일 때만 드리프트한다.
    """
    if not is_fake_runner(entry.get("runner")):
        return 0
    only_view = entry.get("fake_drift_view")
    if only_view is not None:
        # 이 장면에서만 드리프트: 다른 장면이면 0
        if (view or FRONT) != only_view:
            return 0
        seeds = entry.get("fake_drift_seeds")
        if seeds is not None and seed not in seeds:
            return 0
        return int(entry.get("test_post_composite_drift") or DEFAULT_VIEW_DRIFT)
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
        self._count(edit_prompt, seed)
        img = np.asarray(face_input["image"])
        geo = self.geometry(face_input, visible_change)   # 장면별 부위와 W
        out = img.astype(np.int16)
        out[geo.outside] += 40
        return np.clip(out, 0, 255).astype(np.uint8)


class FakeDriftOnView(FakeMethod):
    """한 장면(view)에서만 드리프트하는 fake (T5 의 AC-A11: 측면만 다시 시도되는지 확인).

    러너에서: 항목 {"runner": "simulator.methods.fake:FakeDriftOnView", "fake_drift_view": "profile"}.
    테스트에서 바로: FakeDriftOnView("profile") (항목을 알아서 만든다).
    generate 는 부위 안을 바꾸고(색 반전), 드리프트 장면이면 D 바깥도 바꾼 raw 를 돌려준다.
    합성은 D 바깥을 지우므로, 러너의 드리프트 검사에 보이는 드리프트는 post_composite_drift(entry, view) 로 넣는다.
    """

    def __init__(self, method_id, entry=None, settings=None):
        if entry is None and method_id in VIEWS:
            # FakeDriftOnView("profile") 처럼 장면 이름만 주면 테스트용 항목을 만든다
            entry = {"runner": "simulator.methods.fake:FakeDriftOnView", "fake_drift_view": method_id}
            method_id = "FAKE_DRIFT_ON_VIEW"
        super().__init__(method_id, entry or {}, settings)
        self.drift_view = self.entry.get("fake_drift_view")
        if self.drift_view not in VIEWS:
            raise ValueError("FakeDriftOnView needs fake_drift_view in %s, got %r"
                             % (list(VIEWS), self.drift_view))

    def drifts_on(self, view, seed=None):
        """이 장면(과 시드)에서 드리프트하면 True."""
        return post_composite_drift(self.entry, view, seed) > 0

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        self._count(edit_prompt, seed)
        view = face_input_view(face_input)
        img = np.asarray(face_input["image"])
        geo = self.geometry(face_input, visible_change)
        out = img.copy()
        out[geo.region] = 255 - img[geo.region]   # 부위 안은 언제나 바꾼다
        drift = self.drifts_on(view, seed)
        if drift:
            # 드리프트 장면: D 바깥도 바꾼다 (합성 전 raw; 합성 뒤 드리프트는 post_composite_drift 가 넣는다)
            out = apply_post_composite_drift(out, geo.outside, post_composite_drift(self.entry, view, seed))
        self.last_notes.update(view=view, fake_drift=bool(drift))
        return out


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

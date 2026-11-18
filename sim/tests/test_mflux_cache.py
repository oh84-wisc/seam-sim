"""mflux 러너의 MLX 캐시 한도 (2026-11-18 추가).

진짜 mlx / mflux 는 부르지 않는다: 가짜 모듈을 sys.modules 에 잠깐 넣고, 부른 순서만 기록한다.
- load(): 모델을 만들기 "전에" 캐시 한도(1 GB)를 정하고, 만든 뒤 캐시를 비운다.
- generate(): 그림 한 장이 끝나면 (실패해도) 캐시를 비운다.
- QWEN21 low-RAM: mflux MemorySaver 를 붙이고, 텍스트 인코더가 내려갔으면 다음 그림 전에 모델을 다시 올린다.
"""
import sys
import types
import unittest
from unittest import mock

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

import numpy as np

from simulator import config
from simulator.methods import flux2_klein
from simulator.methods.flux3_klein import Flux3ImageKlein
from simulator.methods.qwen_image import QwenImage21

SETTINGS = config.load_settings()
METHODS = config.load_methods()


def fake_modules(calls):
    """가짜 mlx.core, mflux 모듈. 부른 것을 calls 에 차례로 적는다."""
    mx = types.ModuleType("mlx.core")
    mx.set_cache_limit = lambda n: calls.append(("set_cache_limit", n))
    mx.clear_cache = lambda: calls.append(("clear_cache",))
    mx.get_peak_memory = lambda: 3 * 1024 * 1024
    mlx = types.ModuleType("mlx")
    mlx.core = mx

    class FakeModelConfig:
        @staticmethod
        def flux3_image_klein():
            return "cfg"

        @staticmethod
        def qwen_image_21():
            return "cfg"

    class FakeRegistry:
        def register(self, cb):
            calls.append(("register", type(cb).__name__))

    class FakeEdit:
        def __init__(self, **kw):
            calls.append(("model_init",))
            self.callbacks = FakeRegistry()
            self.text_encoder = "loaded"

    class FakeMemorySaver:
        def __init__(self, **kw):
            calls.append(("memory_saver", kw["keep_transformer"], kw["cache_limit_bytes"], kw["num_seeds"]))

    saver_mod = types.ModuleType("mflux.callbacks.instances.memory_saver")
    saver_mod.MemorySaver = FakeMemorySaver

    cfg_mod = types.ModuleType("mflux.models.common.config")
    cfg_mod.ModelConfig = FakeModelConfig
    variants = types.ModuleType("mflux.models.flux3.variants")
    variants.Flux3KleinEdit = FakeEdit
    qwen = types.ModuleType("mflux.models.qwen21.variants.edit.qwen_image_21_edit")
    qwen.QwenImage21Edit = FakeEdit
    return {"mlx": mlx, "mlx.core": mx, "mflux.models.common.config": cfg_mod,
            "mflux.models.flux3.variants": variants, "mflux.callbacks.instances.memory_saver": saver_mod,
            "mflux.models.qwen21.variants.edit.qwen_image_21_edit": qwen}


class MlxCacheLimitTest(unittest.TestCase):
    def make(self, calls):
        m = Flux3ImageKlein("FLUX3K", METHODS["FLUX3K"], SETTINGS)
        with mock.patch.dict(sys.modules, fake_modules(calls)):
            info = m.load("/nonexistent-model-path")
        return m, info

    def test_limit_is_set_before_the_model_is_built(self):
        calls = []
        m, info = self.make(calls)
        self.assertEqual(calls[0], ("set_cache_limit", flux2_klein.MLX_CACHE_LIMIT_BYTES))
        self.assertEqual(flux2_klein.MLX_CACHE_LIMIT_BYTES, 1000 ** 3)
        self.assertLess(calls.index(("set_cache_limit", 1000 ** 3)), calls.index(("model_init",)))
        self.assertEqual(calls[-1], ("clear_cache",))   # 모델을 올린 뒤 비운다
        self.assertEqual(info["mlx_cache_limit_bytes"], 1000 ** 3)

    def prepared(self, calls, run):
        m, _ = self.make(calls)
        m.prepared = True
        m.run = run
        m.region_mask = lambda face_input, vc: np.zeros((8, 8), dtype=bool)
        m.to_input_shape = lambda image, face_input: np.asarray(image)
        return m

    def test_cache_is_cleared_after_each_image(self):
        calls = []
        out = types.SimpleNamespace(image=np.zeros((8, 8, 3), dtype=np.uint8))
        m = self.prepared(calls, lambda *a: out)
        face = {"image": np.zeros((8, 8, 3), dtype=np.uint8)}
        for _ in range(2):
            del calls[:]
            m.generate(face, "P-03", {}, "fictional test prompt", 1)
            self.assertEqual(calls, [("clear_cache",)])

    def test_cache_is_cleared_when_the_model_fails(self):
        calls = []

        def boom(*a):
            raise RuntimeError("fictional failure")
        m = self.prepared(calls, boom)
        del calls[:]
        with self.assertRaises(RuntimeError):
            m.generate({"image": np.zeros((8, 8, 3), dtype=np.uint8)}, "P-03", {}, "fictional test prompt", 1)
        self.assertEqual(calls, [("clear_cache",)])


class LowRamTest(unittest.TestCase):
    """QWEN21 만 low-RAM: MemorySaver 를 붙이고, 텍스트 인코더가 내려가면 다음 그림 전에 다시 올린다."""

    def setUp(self):
        self.calls = []
        self.modules = mock.patch.dict(sys.modules, fake_modules(self.calls))
        self.modules.start()
        self.addCleanup(self.modules.stop)

    def test_flux3k_does_not_use_low_ram(self):
        m = Flux3ImageKlein("FLUX3K", METHODS["FLUX3K"], SETTINGS)
        info = m.load("/nonexistent-model-path")
        self.assertFalse(info["low_ram"])
        self.assertNotIn("memory_saver", [c[0] for c in self.calls])

    def test_qwen21_attaches_the_memory_saver_after_the_peak_recorder(self):
        m = QwenImage21("QWEN21", METHODS["QWEN21"], SETTINGS)
        info = m.load("/nonexistent-model-path")
        self.assertTrue(info["low_ram"])
        names = [c for c in self.calls if c[0] in ("register", "memory_saver")]
        # 기록기가 먼저 (텍스트 인코더가 내려가기 전 값을 적도록), 그다음 MemorySaver
        self.assertEqual(names, [("register", "PeakBeforeLoop"), ("memory_saver", True, 1000 ** 3, 1),
                                 ("register", "FakeMemorySaver")])

    def test_qwen21_reloads_only_when_the_text_encoder_was_released(self):
        m = QwenImage21("QWEN21", METHODS["QWEN21"], SETTINGS)
        m.model_path = "/nonexistent-model-path"
        m.load(m.model_path)
        m.prepared = True
        m.region_mask = lambda face_input, vc: np.zeros((8, 8), dtype=bool)
        m.to_input_shape = lambda image, face_input: np.asarray(image)
        out = types.SimpleNamespace(image=np.zeros((8, 8, 3), dtype=np.uint8))

        def run(*a):
            m.peak_recorder.call_before_loop(1, "p", None, None)
            m.model.text_encoder = None   # MemorySaver 가 하는 일 흉내
            return out
        m.run = run
        face = {"image": np.zeros((8, 8, 3), dtype=np.uint8)}
        del self.calls[:]
        m.generate(face, "P-03", {}, "fictional test prompt", 1)
        self.assertNotIn(("model_init",), self.calls)          # 첫 장: 다시 올리지 않는다
        self.assertFalse(m.last_notes["reloaded"])
        self.assertEqual(m.last_notes["peak_before_loop_mb"], 3.0)
        del self.calls[:]
        m.generate(face, "P-03", {}, "fictional test prompt", 1)
        self.assertEqual(self.calls.count(("model_init",)), 1)  # 둘째 장: 인코더가 없으니 다시 올린다
        self.assertTrue(m.last_notes["reloaded"])
        self.assertEqual(m.last_notes["low_ram"], True)


if __name__ == "__main__":
    unittest.main()

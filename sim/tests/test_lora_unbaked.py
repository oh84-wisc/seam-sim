"""LoRA 방법은 mflux 에 bake_lora=False 를 넘긴다 (파이프라인 확인 2026-11-23).

4-bit 모델에 구워 넣으면 LoRA 변화의 52% 만 남고 메모리가 14.6 GB 까지 늘었다. 그래서 굽지 않는다.
진짜 mflux 는 부르지 않는다: test_lora_method 의 가짜 모듈과 임시(FICTIONAL) 체크포인트를 그대로 쓴다.
"""
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from simulator.methods import flux2_klein_lora
from test_lora_method import LoraFixture


class UnbakedLoraTest(LoraFixture):
    def test_constant_is_false(self):
        self.assertIs(flux2_klein_lora.LORA_BAKE, False)

    def test_4b_and_9b_pass_bake_lora_false(self):
        # 두 LoRA 방법 모두 모델을 만들 때 bake_lora=False 를 넘긴다
        for mid in ("FLUX2K4L", "FLUX2K9L"):
            with self.subTest(method=mid):
                m = self.make(mid, strength=1.0)
                calls = []
                self.prepare(m, calls)
                init = [c[1] for c in calls if c[0] == "model_init"]
                self.assertEqual(len(init), 1)
                self.assertIn("bake_lora", init[0])
                self.assertIs(init[0]["bake_lora"], False)
                self.assertEqual(init[0]["lora_scales"], [1.0])


if __name__ == "__main__":
    unittest.main()

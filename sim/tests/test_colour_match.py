"""합성 전 색 맞추기 (compose.match_colour, 2026-11-18 추가).

가상(FICTIONAL) 그림만 쓴다: 무늬 있는 64x64 가짜 이미지와 원형 부위.
- 모델이 사진 전체를 밝고 따뜻하게 바꿔도, 맞춘 뒤에는 부위 바깥 띠의 색 차이가 거의 0 이다.
- 부위 안의 "진짜 편집"(색 이동과 다른 변화)은 남는다.
- 모델이 바깥 일부를 크게 바꿔도 (머리카락 등) 그 픽셀은 맞춤에서 빠진다.
- 색 이동이 없으면 아무것도 바뀌지 않는다. 띠가 너무 작으면 맞추지 않는다.
- colour_match 는 methods.json 의 AI 방법 셋에만 켜져 있다.
"""
import unittest

import numpy as np

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from simulator import compose, config


def fake_scene(size=96):
    """무늬가 있는 가짜 원본과 가운데 원형 부위."""
    rng = np.random.default_rng(7)
    yy, xx = np.mgrid[0:size, 0:size]
    base = np.stack([90 + 60 * np.sin(xx / 9.0), 110 + 50 * np.cos(yy / 7.0), 80 + 40 * np.sin((xx + yy) / 11.0)], -1)
    original = np.clip(base + rng.normal(0, 4, base.shape), 0, 255).astype(np.uint8)
    region = (xx - size / 2) ** 2 + (yy - size / 2) ** 2 < (size / 8) ** 2
    geo = compose.build_geometry(region, W=size, d_frac=0.05)
    return original, geo


def shifted(image, gain=(1.08, 1.05, 1.0), offset=(9.0, 6.0, 2.0)):
    """모델의 전체 색 이동 흉내: 밝고 따뜻하게."""
    out = image.astype(np.float32) * np.array(gain, np.float32) + np.array(offset, np.float32)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def ring_of(geo, frac=0.25):
    return (geo.dist > geo.D) & (geo.dist <= geo.D + frac * geo.W)


class MatchColourTest(unittest.TestCase):
    def test_removes_a_whole_photo_shift(self):
        original, geo = fake_scene()
        raw = shifted(original)
        ring = ring_of(geo)
        before = np.abs(raw[ring].astype(float) - original[ring]).mean()
        fixed, info = compose.match_colour(original, raw, geo, 0.25)
        after = np.abs(fixed[ring].astype(float) - original[ring]).mean()
        self.assertGreater(before, 5)
        self.assertLess(after, 1.0)
        self.assertTrue(info["applied"])
        self.assertEqual(len(info["gain"]), 3)
        self.assertLess(max(abs(v) for v in info["shift_after"]), 1.0)

    def test_keeps_the_real_edit_inside_the_region(self):
        original, geo = fake_scene()
        edited = original.copy()
        edited[geo.region] = 200            # 진짜 편집: 부위 안을 다른 색으로
        raw = shifted(edited)
        fixed, _ = compose.match_colour(original, raw, geo, 0.25)
        # 이동을 없애면 부위 안은 편집한 값(200) 으로 돌아온다 (반올림, 잘림 오차 조금)
        self.assertLess(np.abs(fixed[geo.region].astype(float) - 200).mean(), 3.0)

    def test_ignores_pixels_the_model_really_changed_outside(self):
        original, geo = fake_scene()
        raw = shifted(original)
        ring = ring_of(geo)
        ys, xs = np.nonzero(ring)
        cut = len(ys) // 10                 # 띠의 10% 를 엉뚱한 색으로 (모델이 머리카락을 바꾼 것처럼)
        raw[ys[:cut], xs[:cut]] = 0
        fixed, _ = compose.match_colour(original, raw, geo, 0.25)
        rest = ring.copy()
        rest[ys[:cut], xs[:cut]] = False
        self.assertLess(np.abs(fixed[rest].astype(float) - original[rest]).mean(), 1.5)

    def test_no_shift_means_no_change(self):
        original, geo = fake_scene()
        fixed, info = compose.match_colour(original, original.copy(), geo, 0.25)
        self.assertTrue(info["applied"])
        self.assertLessEqual(int(np.abs(fixed.astype(int) - original).max()), 1)

    def test_too_small_ring_is_left_alone(self):
        original, geo = fake_scene(size=40)
        raw = shifted(original)
        fixed, info = compose.match_colour(original, raw, geo, 0.01)
        self.assertFalse(info["applied"])
        self.assertTrue(np.array_equal(fixed, raw))

    def test_shape_mismatch_is_an_error(self):
        original, geo = fake_scene()
        with self.assertRaises(ValueError):
            compose.match_colour(original, original[:10], geo)


class ColourMatchConfigTest(unittest.TestCase):
    def test_only_the_three_ai_methods_turn_it_on(self):
        methods = config.load_methods()
        on = sorted(mid for mid, m in methods.items() if m.get("colour_match"))
        self.assertEqual(on, ["FLUX2K4", "FLUX2K4L", "FLUX2K9", "FLUX2K9L", "FLUX3K", "QWEN21"])  # FLUX2K9 추가 (2026-11-20), LoRA 방법 2개 추가

    def test_ring_width_setting(self):
        self.assertEqual(config.load_settings()["colour_ring_frac_of_W"], 0.05)
        doc = dict(config.load_settings(), colour_ring_frac_of_W=0.9)
        with self.assertRaises(Exception):
            config.validate_settings(doc)


if __name__ == "__main__":
    unittest.main()

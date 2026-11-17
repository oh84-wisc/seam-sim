"""T5: 라벨 띠, 합성, 드리프트 검사 테스트.

모든 이미지와 마스크는 가상(FICTIONAL)이다. 얼굴 이미지도, 모델도 쓰지 않는다.
라벨 글꼴(sim/models/fonts_dl, 읽기만)은 반드시 있어야 한다: 없으면 건너뛰지 않고 실패한다.
"""
import unittest

import numpy as np

import sim_support  # noqa: F401  (sim/을 sys.path에 넣는다)
from sim_support import FICTIONAL, synthetic_image, synthetic_face_shapes

from simulator import compose, config, labels


def disc_mask(size, cx, cy, r):
    """가상 원형 영역 마스크 (bool)."""
    y, x = np.mgrid[0:size, 0:size]
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


class LabelTests(unittest.TestCase):
    """AC-A10. data: %s""" % FICTIONAL

    @classmethod
    def setUpClass(cls):
        # 글꼴이 없으면 여기서 실패한다 (skip 아님)
        assert labels.FONT_PATH.is_file(), "label font missing: %s" % labels.FONT_PATH
        cls.strings = config.load_strings()
        cls.font = labels.load_font()

    def test_result_strip_keeps_rows_and_text(self):
        img = synthetic_image(1024, 1024, seed=1)
        out, lines = labels.add_label(img, "result", self.strings, font=self.font)
        self.assertEqual(out.shape, (1024 + labels.STRIP_H, 1024, 3))
        self.assertTrue(np.array_equal(out[:1024], img))
        self.assertEqual(list(lines), self.strings["ko"]["label.result"])
        self.assertEqual(list(lines), self.strings["en"]["label.result"])
        # 띠에 글자가 실제로 그려졌다 (배경색만 있는 게 아니다)
        strip = out[1024:]
        self.assertTrue((strip != np.array(labels.STRIP_BG, np.uint8)).any())

    def test_original_same_final_size(self):
        img = synthetic_face_shapes(1024)
        res, _ = labels.add_label(img, "result", self.strings, font=self.font)
        orig, lines = labels.add_label(img, "original", self.strings, font=self.font)
        self.assertEqual(res.shape, orig.shape)
        self.assertTrue(np.array_equal(orig[:1024], img))
        self.assertEqual(list(lines), self.strings["ko"]["label.original"])

    def test_overlay_strip(self):
        img = synthetic_image(1024, 1024, seed=2)
        out, lines = labels.add_label(img, "overlay", self.strings, font=self.font)
        self.assertEqual(out.shape[0], 1024 + labels.STRIP_H)
        self.assertEqual(list(lines), self.strings["ko"]["label.overlay"])

    def test_default_font_path_loads(self):
        img = synthetic_image(1024, 1024, seed=3)
        out, _ = labels.add_label(img, "result", self.strings)
        self.assertEqual(out.shape[0], 1024 + labels.STRIP_H)

    def test_line_too_wide_raises(self):
        img = synthetic_image(200, 200, seed=4)
        with self.assertRaises(labels.LabelTooWide):
            labels.add_label(img, "result", self.strings, font=self.font)

    def test_missing_font_raises(self):
        with self.assertRaises(FileNotFoundError):
            labels.load_font("/nonexistent/font.ttf")

    def test_unknown_kind_and_bad_format(self):
        with self.assertRaises(ValueError):
            labels.label_lines("after", self.strings)
        bad = {"ko": {"label.result": "one line only"}, "en": {}}
        with self.assertRaises(ValueError):
            labels.label_lines("result", bad)


class ComposeTests(unittest.TestCase):
    """AC-A9, 드리프트 검사, 깃털 한계. data: %s""" % FICTIONAL

    SIZE = 512

    def setUp(self):
        self.settings = config.load_settings()
        self.region = disc_mask(self.SIZE, 256, 256, 60)
        self.W = 400.0
        self.geom = compose.build_geometry(self.region, self.W)
        self.original = synthetic_image(self.SIZE, self.SIZE, seed=5)

    def test_geometry_fields(self):
        g = self.geom
        self.assertAlmostEqual(g.D, self.settings["D_frac_of_W"] * self.W)
        self.assertAlmostEqual(g.D, 20.0)
        self.assertTrue(np.array_equal(g.region, self.region))
        self.assertTrue((g.dist[self.region] == 0).all())
        self.assertTrue(np.array_equal(g.dilated, g.dist <= g.D))
        self.assertTrue(np.array_equal(g.outside, ~g.dilated))
        self.assertTrue(g.dilated[self.region].all())
        # 반지름 60 + D 20: 82 픽셀 거리는 바깥, 78은 안쪽
        self.assertTrue(g.outside[256, 256 + 82])
        self.assertTrue(g.dilated[256, 256 + 78])

    def test_empty_region_raises(self):
        with self.assertRaises(ValueError):
            compose.build_geometry(np.zeros((64, 64), bool), 50)

    def test_ac_a9_whole_image_change_outside_exact(self):
        raw = 255 - self.original  # 이미지 전체를 바꾸는 가짜 방법 출력
        out = compose.composite(self.original, raw, self.geom, 0.03)
        self.assertTrue(np.array_equal(out[self.geom.outside], self.original[self.geom.outside]))
        # 영역 안은 바뀌었다
        self.assertTrue(np.array_equal(out[self.region], raw[self.region]))

    def test_feather_never_past_D(self):
        raw = 255 - self.original
        for frac in (0.01, 0.03, 0.05, None):
            out = compose.composite(self.original, raw, self.geom, frac)
            beyond = self.geom.dist > self.geom.D
            self.assertTrue(np.array_equal(out[beyond], self.original[beyond]), frac)
            at_or_beyond = self.geom.dist >= self.geom.D
            self.assertTrue(np.array_equal(out[at_or_beyond], self.original[at_or_beyond]), frac)

    def test_feather_is_linear_and_rejects_too_wide(self):
        D = self.geom.D
        a = compose.feather_alpha(np.array([0.0, D - 12, D - 6, D - 0.001, D, D + 5], np.float32), D, 12.0)
        self.assertEqual(a[0], 1.0)
        self.assertAlmostEqual(float(a[1]), 1.0, places=5)
        self.assertAlmostEqual(float(a[2]), 0.5, places=5)
        self.assertEqual(a[4], 0.0)
        self.assertEqual(a[5], 0.0)
        with self.assertRaises(ValueError):
            compose.composite(self.original, self.original, self.geom, 0.06)  # 0.06 W > D

    def test_drift_check_ok_inside_only(self):
        raw = 255 - self.original
        out = compose.composite(self.original, raw, self.geom, 0.03)
        r = compose.drift_check(self.original, out, self.geom)
        self.assertEqual(r["status"], compose.OK)
        self.assertEqual(r["drift_outside_mean"], 0.0)
        self.assertGreater(r["change_inside_mean"], 10.0)
        self.assertEqual(r["tolerance"], self.settings["drift_tolerance_mean_abs"])

    def test_drift_check_flags_outside_change(self):
        raw = 255 - self.original
        out = compose.composite(self.original, raw, self.geom, 0.03)
        out[0:40, 0:40] = 0  # 영역 바깥에 주입한 드리프트
        r = compose.drift_check(self.original, out, self.geom)
        self.assertEqual(r["status"], compose.DRIFT)
        self.assertGreater(r["drift_outside_mean"], r["tolerance"])
        self.assertIsInstance(r["change_inside_mean"], float)

    def test_drift_tolerance_units_0_255(self):
        # 바깥 픽셀 몇 개만 1씩 바뀌면 평균이 0.01 아래 -> ok (0..255 단위)
        out = self.original.copy()
        ys, xs = np.nonzero(self.geom.outside)
        out[ys[0], xs[0], 0] ^= 1
        r = compose.drift_check(self.original, out, self.geom, 0.01)
        self.assertEqual(r["status"], compose.OK)
        self.assertGreater(r["drift_outside_mean"], 0.0)

    def test_resize_round_trip(self):
        work = compose.to_working(self.original, 256)
        self.assertEqual(work.shape, (256, 256, 3))
        back = compose.from_working(work, self.original.shape)
        self.assertEqual(back.shape, self.original.shape)
        self.assertEqual(back.dtype, np.uint8)
        m = compose.resize_mask(self.region, 256)
        self.assertEqual(m.shape, (256, 256))
        self.assertEqual(m.dtype, bool)
        self.assertTrue(m[128, 128] and not m[0, 0])

    def test_shape_mismatch_raises(self):
        with self.assertRaises(ValueError):
            compose.composite(self.original, self.original[:100], self.geom, 0.03)


if __name__ == "__main__":
    unittest.main()

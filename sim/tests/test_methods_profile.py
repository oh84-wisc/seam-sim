"""T4 테스트: 측면(profile) 얼굴 입력 위의 방법들 (AC-A13, AC-A14, 장면별 부위 마스크, FakeDriftOnView).

모든 이미지와 랜드마크는 가상(FICTIONAL)이다: 합성 이미지 + stub_profile_landmarks. 모델을 읽지 않는다.
"""
import sys
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, stub_landmarks, stub_profile_landmarks, synthetic_image

import numpy as np

from simulator import compose, config, regions
from simulator.methods import base, fake, method_a

MODEL_PACKAGES = ("torch", "mflux", "diffusers")
SETTINGS = config.load_settings()
VCS = config.load_visible_changes()
METHODS = config.load_methods(visible_changes=VCS)
WIDEN = SETTINGS["profile_widen_frac_of_W"]
PROFILE_WARP_CHANGES = ("P-03", "P-06", "P-07")
FAKE_ENTRY = {"runner": "simulator.methods.fake:FakeWholeChange", "settings_source": FICTIONAL}


def profile_face(size=1024, seed=11):
    """가상 측면 얼굴 입력 (FICTIONAL): 합성 이미지 + 측면 stub 랜드마크."""
    return {"image": synthetic_image(size, size, seed=seed), "landmarks": stub_profile_landmarks(),
            "view": "profile"}


def front_face(seed=12):
    """가상 정면 얼굴 입력 (FICTIONAL), view 키 없음 (예전 얼굴 입력 모양)."""
    return {"image": synthetic_image(1024, 1024, seed=seed), "landmarks": stub_landmarks()}


def profile_geometry(vc_id, face):
    """T3 의 측면 부위 (넓힌 마스크) + 측면 W 로 만든 기대 기하."""
    lm = face["landmarks"]
    region = regions.view_mask(VCS[vc_id], lm, face["image"].shape[:2], "profile", WIDEN)
    return compose.build_geometry(region, regions.face_width(lm, "profile"), SETTINGS["D_frac_of_W"])


class NoModelLoadedTest(unittest.TestCase):
    def test_no_model_package_imported(self):
        for name in MODEL_PACKAGES:
            self.assertNotIn(name, sys.modules, name)


class RegionMaskByViewTest(unittest.TestCase):
    def setUp(self):
        self.m = base.make_method("FAKE", FAKE_ENTRY, SETTINGS, allow_fake=True)

    def test_profile_mask_equals_t3_view_mask(self):
        face = profile_face()
        for vc_id, vc in VCS.items():
            got = self.m.region_mask(face, vc)
            want = regions.view_mask(vc, face["landmarks"], 1024, "profile", WIDEN)
            np.testing.assert_array_equal(got, want, vc_id)
            # 넓히기 전 측면 부위(region_for(vc, "profile"))를 모두 품는다
            plain = regions.region_mask(regions.region_for(vc, "profile"), face["landmarks"], 1024, "profile")
            self.assertTrue(np.all(got[plain]), vc_id)
            self.assertGreater(got.sum(), plain.sum(), vc_id)   # 오른쪽으로 넓혀졌다

    def test_no_view_key_gives_front_region(self):
        face = front_face()
        for vc_id, vc in VCS.items():
            got = self.m.region_mask(face, vc)
            want = regions.region_mask(regions.region_for(vc, "front"), face["landmarks"], 1024)
            np.testing.assert_array_equal(got, want, vc_id)

    def test_widen_comes_from_settings(self):
        face = profile_face()
        vc = VCS["P-06"]
        wider = base.make_method("FAKE", FAKE_ENTRY, dict(SETTINGS, profile_widen_frac_of_W=0.2), allow_fake=True)
        self.assertGreater(wider.region_mask(face, vc).sum(), self.m.region_mask(face, vc).sum())
        # 설정에 없으면 simulator_config.json 의 값을 쓴다 (D_frac_of_W 와 같은 규칙)
        bare = base.make_method("FAKE", FAKE_ENTRY, {}, allow_fake=True)
        np.testing.assert_array_equal(bare.region_mask(face, vc), self.m.region_mask(face, vc))

    def test_profile_geometry_uses_profile_W(self):
        face = profile_face()
        geo = self.m.geometry(face, VCS["P-03"])
        self.assertAlmostEqual(geo.W, regions.face_width(face["landmarks"], "profile"))
        self.assertAlmostEqual(geo.D, SETTINGS["D_frac_of_W"] * geo.W)


class MethodAProfileTest(unittest.TestCase):
    """AC-A13 (US22): 방법 A 측면 워프."""

    def setUp(self):
        self.m = base.find_method(METHODS, "A", SETTINGS)

    def test_profile_warps_stay_inside_dilated_region(self):
        face = profile_face()
        for vc_id in PROFILE_WARP_CHANGES:
            out = self.m.generate(face, vc_id, VCS[vc_id], None, None)
            self.assertEqual(out.shape, face["image"].shape, vc_id)
            self.assertEqual(out.dtype, np.uint8, vc_id)
            geo = profile_geometry(vc_id, face)
            self.assertTrue(np.array_equal(out[geo.outside], face["image"][geo.outside]), vc_id)
            self.assertTrue(np.any(out[geo.region] != face["image"][geo.region]), vc_id)
            self.assertEqual(self.m.last_notes["view"], "profile")
            self.assertEqual(self.m.last_notes["warp_kind"], METHODS["A"]["profile_warp"][vc_id]["kind"])

    def test_profile_uses_profile_warp_not_front_warp(self):
        face = profile_face()
        self.assertEqual(self.m.warp_for("P-06", "profile")["kind"], "bridge_outward")
        self.assertEqual(self.m.warp_for("P-06")["kind"], "bridge_raise")
        with self.assertRaises(base.NotSupported):
            self.m.generate(face, "P-01", VCS["P-01"], None, None)

    def test_profile_warp_directions(self):
        region = np.zeros((200, 200), bool)
        region[50:150, 50:150] = True
        pts = np.array([[100.0, 100.0], [140.0, 140.0], [60.0, 140.0]])
        for kind in ("bridge_outward", "lips_outward"):
            d = method_a.control_displacements(kind, region, {"amplitude_frac_of_region_width": 0.1}, pts, 100)
            self.assertGreater(d[0, 0], 0, kind)   # 가운데 점은 +x (얼굴 앞쪽) 로
            self.assertGreater(d[0, 0], d[1, 0], kind)   # 가운데가 가장 많이
        d = method_a.control_displacements("jaw_angle_in", region, {"amplitude_frac_of_region_width": 0.1},
                                           pts, 100, centre=(100.0, 0.0))
        self.assertLess(d[2, 1], 0)                       # 뒤쪽 아래 점은 얼굴 가운데(위) 쪽으로
        self.assertGreater(np.abs(d[2]).sum(), np.abs(d[1]).sum())   # 턱 모서리(왼쪽)가 턱끝 쪽보다 많이

    def test_front_without_view_key_unchanged(self):
        # view 키가 없는 정면 입력: 예전과 같은 정면 부위로 D 바깥이 그대로
        face = front_face()
        out = self.m.generate(face, "P-03", VCS["P-03"], None, None)
        region = regions.region_mask(VCS["P-03"]["region"], face["landmarks"], 1024)
        geo = compose.build_geometry(region, regions.face_width(face["landmarks"]), SETTINGS["D_frac_of_W"])
        self.assertTrue(np.array_equal(out[geo.outside], face["image"][geo.outside]))
        self.assertEqual(self.m.last_notes["view"], "front")


class CompositeProfileTest(unittest.TestCase):
    """AC-A14 (US29): 측면에서 색 맞추기 + 합성."""

    def test_colour_match_and_composite_keep_outside(self):
        face = profile_face()
        original = face["image"]
        raw = 255 - original   # 모든 픽셀을 바꾸는 raw
        for vc_id in VCS:
            geo = profile_geometry(vc_id, face)
            fixed, info = compose.match_colour(original, raw, geo, SETTINGS.get("colour_ring_frac_of_W"))
            self.assertEqual(fixed.shape, original.shape)
            out = compose.composite(original, fixed, geo, METHODS["B2"]["feather_frac_of_W"])
            self.assertTrue(np.array_equal(out[geo.outside], original[geo.outside]), vc_id)
            self.assertTrue(np.any(out[geo.region] != original[geo.region]), vc_id)
            self.assertEqual(compose.drift_check(original, out, geo, SETTINGS["drift_tolerance_mean_abs"])
                             ["status"], compose.OK, vc_id)

    def test_ring_clipped_by_image_edge_still_works(self):
        # 부위가 그림 오른쪽 끝에 붙어 색 맞춤 띠가 잘려도 오류 없이 돌고, D 바깥은 그대로
        face = profile_face(size=1024)
        lm = face["landmarks"] + np.array([1024 - 740, 0.0])   # 얼굴을 오른쪽 끝까지 민다 (가상)
        face = dict(face, landmarks=lm)
        geo = base.view_geometry(face, VCS["P-06"], SETTINGS)
        raw = 255 - face["image"]
        fixed, info = compose.match_colour(face["image"], raw, geo, SETTINGS.get("colour_ring_frac_of_W"))
        out = compose.composite(face["image"], fixed, geo, 0.03)
        self.assertTrue(np.array_equal(out[geo.outside], face["image"][geo.outside]))


class FakeDriftOnViewTest(unittest.TestCase):
    def run_pipeline(self, m, face, vc_id, seed=1000):
        """러너가 할 일을 흉내: generate -> 합성 -> 합성 뒤 드리프트 주입 -> 드리프트 검사."""
        vc = VCS[vc_id]
        raw = m.generate(face, vc_id, vc, "fictional prompt", seed)
        geo = m.geometry(face, vc)
        out = compose.composite(face["image"], raw, geo, 0.03)
        amount = fake.post_composite_drift(m.entry, base.face_input_view(face), seed)
        if amount:
            out = fake.apply_post_composite_drift(out, geo.outside, amount)
        return compose.drift_check(face["image"], out, geo, SETTINGS["drift_tolerance_mean_abs"])

    def test_profile_drift_only_on_profile(self):
        m = fake.FakeDriftOnView("profile")
        self.assertTrue(base.is_fake_runner(m.entry["runner"]))
        self.assertTrue(m.drifts_on("profile"))
        self.assertFalse(m.drifts_on("front"))
        self.assertFalse(m.drifts_on(None))   # 장면을 안 주면 정면으로 본다
        self.assertEqual(self.run_pipeline(m, profile_face(), "P-03")["status"], compose.DRIFT)
        self.assertEqual(self.run_pipeline(m, front_face(), "P-03")["status"], compose.OK)
        self.assertEqual(self.run_pipeline(m, dict(front_face(), view="front"), "P-03")["status"], compose.OK)

    def test_made_from_entry_like_the_runner(self):
        entry = {"runner": "simulator.methods.fake:FakeDriftOnView", "fake_drift_view": "front",
                 "fake_drift_seeds": [1000], "test_post_composite_drift": 25}
        m = base.make_method("FAKE_DRIFT", entry, SETTINGS, allow_fake=True)
        self.assertIsInstance(m, fake.FakeDriftOnView)
        self.assertEqual(fake.post_composite_drift(entry, "front", 1000), 25)
        self.assertEqual(fake.post_composite_drift(entry, "front", 1001), 0)   # 다음 시드는 드리프트 없음
        self.assertEqual(fake.post_composite_drift(entry, "profile", 1000), 0)
        self.assertEqual(self.run_pipeline(m, front_face(), "P-06", 1000)["status"], compose.DRIFT)
        self.assertEqual(self.run_pipeline(m, front_face(), "P-06", 1001)["status"], compose.OK)

    def test_old_entries_unchanged(self):
        self.assertEqual(fake.post_composite_drift({"runner": "simulator.methods.fake",
                                                    "test_post_composite_drift": 40}), 40)
        self.assertEqual(fake.post_composite_drift({"runner": "simulator.methods.method_a",
                                                    "fake_drift_view": "front"}, "front"), 0)

    def test_bad_view_rejected(self):
        with self.assertRaises(ValueError):
            fake.FakeDriftOnView("FAKE", {"runner": "simulator.methods.fake:FakeDriftOnView"}, SETTINGS)


if __name__ == "__main__":
    unittest.main()

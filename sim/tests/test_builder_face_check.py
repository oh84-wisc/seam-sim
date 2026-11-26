"""얼굴 만들기 T3 테스트: 얼굴 확인 한 장 (코드 부분 + 에이전트 판정 검사), AC-6.

모든 이미지와 랜드마크는 가상(FICTIONAL)이다: 단색 PNG 와 sim_support 의 가짜 랜드마크.
검출기는 가짜 함수라 mediapipe 를 읽지 않는다. 네트워크, API 호출 없음.
"""
import sys
import unittest

import numpy as np

import sim_support as S

from builder import face_check as FC
from builder import picks as P
from imagegen.fake import fake_png
from simulator import config

MEDIAPIPE_BEFORE = "mediapipe" in sys.modules
SETTINGS = config.load_settings()
TRAITS = list(P.TRAIT_ORDER)


def detector_of(*faces):
    """언제나 같은 얼굴 목록을 돌려주는 가짜 검출기. 받은 이미지 크기도 적어 둔다."""
    seen = []

    def detect(img):
        seen.append(img.shape)
        return [np.array(f) for f in faces]
    detect.seen = seen
    return detect


FRONT_LM = S.stub_profile_landmarks(turn=0.0)
PROFILE_LM = S.stub_profile_landmarks(turn=1.0)
LEFT_LM = S.stub_profile_landmarks(turn=1.0, mirrored=True)
PNG = fake_png(64)


def verdicts(view, result="yes", **override):
    out = [{"item": i, "result": result, "reason": "FICTIONAL"} for i in FC.items_for(view)]
    out += [{"item": t, "result": result, "reason": "FICTIONAL"} for t in TRAITS]
    for v in out:
        if v["item"] in override:
            v["result"] = override[v["item"]]
    return out


class CodeCheck(unittest.TestCase):
    def test_front_passes_and_image_is_squared_to_face_input_size(self):
        det = detector_of(FRONT_LM)
        r = FC.code_check(PNG, "front", det, SETTINGS)
        self.assertTrue(r["ok"])
        self.assertIsNone(r["reason"])
        self.assertTrue(r["landmarks_found"])
        self.assertEqual(r["faces_found"], 1)
        size = SETTINGS["face_input_size"]
        self.assertEqual(det.seen, [(size, size, 3)])

    def test_profile_facing_right_passes(self):
        r = FC.code_check(PNG, "profile", detector_of(PROFILE_LM), SETTINGS)
        self.assertTrue(r["ok"], r)
        self.assertGreater(r["offset_frac"], 0)

    def test_two_faces_fail_in_code(self):
        """AC-6: 얼굴이 둘이면 코드에서 실패 (랜드마크도 찾지 못한 것으로 친다)."""
        for view, lm in (("front", FRONT_LM), ("profile", PROFILE_LM)):
            r = FC.code_check(PNG, view, detector_of(lm, lm), SETTINGS)
            self.assertFalse(r["ok"])
            self.assertEqual(r["reason"], "multiple_faces")
            self.assertEqual(r["faces_found"], 2)
            self.assertFalse(r["landmarks_found"])

    def test_profile_facing_left_fails_in_code(self):
        """AC-6: 왼쪽을 향한 측면은 wrong_direction 으로 실패 (부호 있는 offset)."""
        r = FC.code_check(PNG, "profile", detector_of(LEFT_LM), SETTINGS)
        self.assertFalse(r["ok"])
        self.assertEqual(r["reason"], "wrong_direction")
        self.assertTrue(r["landmarks_found"])
        self.assertLess(r["offset_frac"], 0)

    def test_wrong_view_fails(self):
        self.assertEqual(FC.code_check(PNG, "profile", detector_of(FRONT_LM), SETTINGS)["reason"], "not_profile")
        self.assertEqual(FC.code_check(PNG, "front", detector_of(PROFILE_LM), SETTINGS)["reason"], "not_frontal")

    def test_no_face_bad_image_bad_landmarks(self):
        r = FC.code_check(PNG, "front", detector_of(), SETTINGS)
        self.assertEqual((r["ok"], r["reason"], r["landmarks_found"]), (False, "no_face", False))
        r = FC.code_check(b"not a png", "front", detector_of(FRONT_LM), SETTINGS)
        self.assertEqual((r["ok"], r["reason"]), (False, "bad_image"))
        r = FC.code_check(PNG, "front", detector_of(np.zeros((10, 2))), SETTINGS)
        self.assertEqual((r["ok"], r["reason"], r["landmarks_found"]), (False, "bad_landmarks", False))

    def test_unknown_view_raises(self):
        with self.assertRaises(ValueError):
            FC.code_check(PNG, "side", detector_of(FRONT_LM), SETTINGS)

    def test_public_summary_has_no_landmark_array(self):
        r = FC.public_code_check(FC.code_check(PNG, "front", detector_of(FRONT_LM), SETTINGS))
        self.assertNotIn("landmarks", r)
        self.assertEqual(set(r), {"view", "ok", "reason", "faces_found", "landmarks_found", "offset_frac"})


class Report(unittest.TestCase):
    def test_all_yes_passes(self):
        for view in ("front", "profile"):
            err, vs, passed = FC.check_report(view, verdicts(view), TRAITS)
            self.assertIsNone(err)
            self.assertTrue(passed)
            self.assertEqual(len(vs), len(FC.items_for(view)) + len(TRAITS))

    def test_one_no_fails(self):
        err, _, passed = FC.check_report("front", verdicts("front", nose="no"), TRAITS)
        self.assertIsNone(err)
        self.assertFalse(passed)

    def test_not_in_frame_only_for_body_and_hair(self):
        err, _, passed = FC.check_report("front", verdicts("front", body_build="not_in_frame",
                                                           hairstyle="not_in_frame"), TRAITS)
        self.assertIsNone(err)
        self.assertTrue(passed)
        err, _, _ = FC.check_report("front", verdicts("front", nose="not_in_frame"), TRAITS)
        self.assertIn("not_in_frame", err)

    def test_profile_needs_its_own_items(self):
        err, _, _ = FC.check_report("profile", verdicts("front"), TRAITS)
        self.assertIsNotNone(err)

    def test_bad_inputs_are_errors_not_exceptions(self):
        good = verdicts("front")
        cases = [
            None, "yes", [1], good[:-1],                                   # 종류, 빠진 항목
            good + [dict(good[0])],                                        # 같은 항목 두 번
            good[:-1] + [{"item": "mood", "result": "yes", "reason": ""}],  # 모르는 항목
            [dict(v, result="maybe") if i == 0 else v for i, v in enumerate(good)],
            [dict(v, reason=5) if i == 0 else v for i, v in enumerate(good)],
            [dict(v, item=3) if i == 0 else v for i, v in enumerate(good)],
        ]
        for bad in cases:
            err, vs, passed = FC.check_report("front", bad, TRAITS)
            self.assertIsInstance(err, str, bad)
            self.assertEqual((vs, passed), ([], False))
        self.assertIsNotNone(FC.check_report("side", good, TRAITS)[0])

    def test_view_passes_needs_code_and_report(self):
        ok = FC.code_check(PNG, "front", detector_of(FRONT_LM), SETTINGS)
        two = FC.code_check(PNG, "front", detector_of(FRONT_LM, FRONT_LM), SETTINGS)
        self.assertTrue(FC.view_passes(ok, True))
        self.assertFalse(FC.view_passes(ok, False))
        # AC-6: 판정이 yes 여도 코드 확인이 실패하면 통과가 아니다
        self.assertFalse(FC.view_passes(two, True))
        self.assertFalse(FC.view_passes(None, True))


class NoMediapipe(unittest.TestCase):
    def test_fake_detector_does_not_load_mediapipe(self):
        if not MEDIAPIPE_BEFORE:
            self.assertNotIn("mediapipe", sys.modules)


if __name__ == "__main__":
    unittest.main()

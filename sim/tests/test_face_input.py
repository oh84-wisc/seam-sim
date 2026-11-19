"""T4 테스트: 얼굴 입력, 부위(region) 마스크와 면적 검사, 얼굴 특징 비교 시트.

여기의 이미지, 랜드마크, 등록부 항목은 모두 가상(FICTIONAL)이다. 실제 얼굴도 샘플 얼굴도 아니다.
검출기는 가짜 함수를 넣으므로 mediapipe 를 읽지 않는다. 파일은 임시 데이터 루트에만 쓴다.
"""
import hashlib
import os
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import sim_support as S

from simulator import config, face_input, paths, regions, registry, trait_sheet

SETTINGS = config.load_settings()
SIZE = SETTINGS["face_input_size"]


# ---------------- 저장소 안에 아무것도 쓰지 않는지 보기 위한 파일 목록 ----------------
def repo_snapshot():
    """sim/ 아래 파일 목록과 수정 시각 (모델 폴더와 __pycache__ 는 뺀다)."""
    snap = {}
    for dirpath, dirnames, filenames in os.walk(S.SIM_DIR):
        dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "models")]
        for f in filenames:
            p = os.path.join(dirpath, f)
            snap[p] = os.stat(p).st_mtime_ns
    return snap


SNAPSHOT_BEFORE = repo_snapshot()
MEDIAPIPE_BEFORE = "mediapipe" in sys.modules


# ---------------- 가상 데이터 ----------------
def fictional_face(fid, sha, role="rated", status="approved"):
    """가상 등록부 항목 (FICTIONAL). 승인이면 해시와 주인의 두 확인이 모두 있어야 한다 (T3 규칙)."""
    approved = status == "approved"
    # 두 장면 모양: sha 는 정면 해시. 측면 해시는 승인일 때만 가상 값으로 채운다.
    return {
        "id": fid, "role": role, "source": "FICTIONAL test",
        "views": {
            "front": {"file": fid + ".png", "generated_on": None, "face_prompt": S.FICTIONAL, "follow_ups": [],
                      "image_sha256": sha},
            "profile": {"file": fid + "-90.png", "generated_on": None, "face_prompt": S.FICTIONAL,
                        "follow_ups": [], "made_from": fid + ".png",
                        "image_sha256": hashlib.sha256(("FICTIONAL profile " + fid).encode()).hexdigest()
                        if approved else None},
        },
        "owner_checks": {"adult_looking": True if approved else None,
                         "not_real_person": True if approved else None},
        "status": status, "note": "",
        "traits": {"eyelid": {"value": "monolid", "confirmed": False},
                   "nose_bridge": {"value": "low", "confirmed": False},
                   "jaw": {"value": "wide", "confirmed": False},
                   "skin": {"value": "lines", "confirmed": False},
                   "lips": {"value": "thin", "confirmed": False}},
    }


def make_registry(*faces):
    return registry.validate_registry({"faces_folder": "sim/data/faces", "faces": list(faces)})


def save_png(img, path):
    Image.fromarray(img).save(path, format="PNG")
    return path


def full_landmarks(seed=0):
    """478 점 모두 위치가 있는 가상 랜드마크: 얼굴 타원 안에 흩뿌리고, 윤곽/234/454 는 stub 그대로.
    코끝(1)은 234/454 가운데에 둔다 (정면)."""
    rng = np.random.default_rng(seed)
    lm = np.zeros((478, 2))
    lm[:, 0] = rng.uniform(380, 644, 478)
    lm[:, 1] = rng.uniform(300, 760, 478)
    st = S.stub_landmarks()
    for idx in regions.FACE_OVAL + [234, 454]:
        lm[idx] = st[idx]
    lm[1] = (512, 540)
    # 470~473: 큰 정사각형 (200 x 200), 474~477: 작은 정사각형 (40 x 40), 큰 것 안쪽
    lm[470:474] = [(412, 412), (612, 412), (612, 612), (412, 612)]
    lm[474:478] = [(492, 492), (532, 492), (532, 532), (492, 532)]
    return lm


BIG = {"form": "polygons", "parts": [[470, 471, 472, 473]]}
SMALL = {"form": "polygons", "parts": [[474, 475, 476, 477]]}


def vc(region, lo, hi):
    """테스트용 보이는 변화 (부위와 면적 범위만)."""
    return {"region": region, "min_area_pct": lo, "max_area_pct": hi}


def fake_detector(results, calls=None):
    """가짜 검출기: 받은 이미지 모양을 기록하고 미리 정한 랜드마크 목록을 돌려준다."""
    def detect(img):
        if calls is not None:
            calls.append(img.shape)
        return [np.array(r, dtype=np.float64) for r in results]
    return detect


class TempRootCase(unittest.TestCase):
    def setUp(self):
        self.root = S.make_temp_root("sim-t4-")
        self.src = self.root / "src"      # 가상 원본 이미지 폴더 (얼굴 폴더 아님)
        self.src.mkdir()

    def tearDown(self):
        S.remove_temp_root(self.root)

    def image_and_registry(self, img, fid="face-t1", name="in.png"):
        p = save_png(img, self.src / name)
        sha = registry.sha256_of_file(p)
        return p, make_registry(fictional_face(fid, sha))


# ---------------- AC-A1 ----------------
class FaceInputOkTest(TempRootCase):
    def test_square_input_becomes_face_input(self):
        img = S.synthetic_image(SIZE, SIZE, seed=1)
        p, reg = self.image_and_registry(img)
        lm = full_landmarks()
        calls = []
        res = face_input.make_face_input(p, reg, fake_detector([lm], calls), SETTINGS, root=self.root)
        self.assertEqual(res["status"], "ok")
        self.assertIsNone(res["reason"])
        self.assertEqual(res["face_id"], "face-t1")
        self.assertEqual(calls, [(SIZE, SIZE, 3)])
        self.assertTrue(res["written"])
        folder = paths.face_input_dir("face-t1", "front", self.root)
        self.assertEqual(folder, self.root / "face_inputs" / "face-t1" / "front")   # 장면마다 폴더 하나
        self.assertEqual(Path(res["dir"]), folder)
        loaded = face_input.load_face_input("face-t1", self.root)
        self.assertEqual(loaded["image"].shape, (1024, 1024, 3))
        self.assertEqual(loaded["landmarks"].shape, (478, 2))
        np.testing.assert_array_equal(loaded["image"], img)        # 이미 정사각형 1024 -> 그대로
        np.testing.assert_allclose(loaded["landmarks"], lm)
        self.assertEqual(loaded["meta"]["image_sha256"], registry.sha256_of_file(p))
        self.assertEqual(sorted(os.listdir(folder)), ["image.png", "landmarks.json", "meta.json"])

    def test_wide_input_is_centre_cropped_then_resized(self):
        # 1200 x 800 (너비 x 높이): 가운데 800 x 800 이 남고 1.28 배로 커진다
        img = np.full((800, 1200, 3), 128, np.uint8)
        img[:, :200] = (0, 0, 255)               # 왼쪽 띠(파랑): 잘려 나가야 한다
        img[:, 1000:] = (0, 0, 255)              # 오른쪽 띠(파랑): 잘려 나가야 한다
        img[360:440, 560:640] = (255, 0, 0)      # 빨강: 가운데 -> (512, 512)
        img[10:50, 210:250] = (0, 255, 0)        # 초록: 잘린 이미지의 (10..50, 10..50) -> 약 (13..64)
        p, reg = self.image_and_registry(img)
        calls = []
        res = face_input.make_face_input(p, reg, fake_detector([full_landmarks()], calls), SETTINGS,
                                         root=self.root)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(calls, [(SIZE, SIZE, 3)])
        out = face_input.load_face_input("face-t1", self.root)["image"]
        self.assertEqual(out.shape, (1024, 1024, 3))
        np.testing.assert_array_equal(out[512, 512], (255, 0, 0))
        np.testing.assert_array_equal(out[38, 38], (0, 255, 0))
        blue = (out[:, :, 2] > 200) & (out[:, :, 0] < 60) & (out[:, :, 1] < 60)
        self.assertFalse(blue.any())

    def test_tall_input_is_centre_cropped(self):
        img = np.full((900, 600, 3), 90, np.uint8)
        img[:150] = (0, 0, 255)                 # 위쪽 띠: 잘려 나감
        img[750:] = (0, 0, 255)                 # 아래쪽 띠: 잘려 나감
        img[430:470, 280:320] = (255, 0, 0)     # 가운데 -> (512, 512)
        p, reg = self.image_and_registry(img)
        res = face_input.make_face_input(p, reg, fake_detector([full_landmarks()]), SETTINGS, root=self.root)
        self.assertEqual(res["status"], "ok")
        out = face_input.load_face_input("face-t1", self.root)["image"]
        np.testing.assert_array_equal(out[512, 512], (255, 0, 0))
        blue = (out[:, :, 2] > 200) & (out[:, :, 0] < 60)
        self.assertFalse(blue.any())

    def test_load_missing_face_input(self):
        with self.assertRaises(FileNotFoundError):
            face_input.load_face_input("face-none", self.root)

    def test_check_only_writes_nothing(self):
        img = S.synthetic_image(SIZE, SIZE, seed=2)
        p, reg = self.image_and_registry(img)
        vcs = {"X": vc(BIG, 1.0, 10.0)}
        res = face_input.check_face_input(p, reg, fake_detector([full_landmarks()]), SETTINGS, vcs)
        self.assertEqual(res["status"], "ok")
        self.assertFalse(res["written"])
        self.assertIsNone(res["dir"])
        self.assertEqual(res["regions"]["X"]["status"], "ok")
        self.assertFalse(paths.face_inputs_dir(self.root).exists())


# ---------------- AC-A2 ----------------
class FaceInputRejectTest(TempRootCase):
    def assert_rejected(self, res, reason):
        self.assertEqual(res["status"], "rejected")
        self.assertEqual(res["reason"], reason)
        self.assertFalse(res["written"])
        self.assertFalse(paths.face_inputs_dir(self.root).exists())   # 거절이면 아무것도 쓰지 않는다

    def test_no_face(self):
        p, reg = self.image_and_registry(S.synthetic_image(SIZE, SIZE))
        res = face_input.make_face_input(p, reg, fake_detector([]), SETTINGS, root=self.root)
        self.assert_rejected(res, "no_face")
        self.assertEqual(res["faces_found"], 0)

    def test_multiple_faces(self):
        p, reg = self.image_and_registry(S.synthetic_image(SIZE, SIZE))
        res = face_input.make_face_input(p, reg, fake_detector([full_landmarks(1), full_landmarks(2)]),
                                         SETTINGS, root=self.root)
        self.assert_rejected(res, "multiple_faces")
        self.assertEqual(res["faces_found"], 2)

    def test_not_frontal(self):
        p, reg = self.image_and_registry(S.synthetic_image(SIZE, SIZE))
        lm = full_landmarks()
        W = regions.face_width(lm)
        lm[1, 0] = 512 + 0.05 * W        # 5% 치우침 > 한계 3%
        res = face_input.make_face_input(p, reg, fake_detector([lm]), SETTINGS, root=self.root)
        self.assert_rejected(res, "not_frontal")
        self.assertAlmostEqual(res["frontal_offset_frac_W"], 0.05, places=6)

    def test_offset_just_under_limit_is_ok(self):
        p, reg = self.image_and_registry(S.synthetic_image(SIZE, SIZE))
        lm = full_landmarks()
        lm[1, 0] = 512 - 0.029 * regions.face_width(lm)
        res = face_input.make_face_input(p, reg, fake_detector([lm]), SETTINGS, root=self.root)
        self.assertEqual(res["status"], "ok")

    def test_raw_stub_landmarks_are_not_frontal(self):
        # s3 의 stub 은 코끝(1)이 (450, 450) 이라 치우쳐 있다
        p, reg = self.image_and_registry(S.synthetic_image(SIZE, SIZE))
        res = face_input.make_face_input(p, reg, fake_detector([S.stub_landmarks()]), SETTINGS, root=self.root)
        self.assert_rejected(res, "not_frontal")

    def test_not_registered_hash_absent(self):
        p = save_png(S.synthetic_image(SIZE, SIZE, seed=3), self.src / "other.png")
        reg = make_registry(fictional_face("face-a", hashlib.sha256(b"FICTIONAL other").hexdigest()))
        calls = []
        res = face_input.make_face_input(p, reg, fake_detector([full_landmarks()], calls), SETTINGS,
                                         root=self.root)
        self.assert_rejected(res, "not_registered")
        self.assertEqual(calls, [])       # 등록이 안 되면 검출기를 부르지 않는다
        self.assertIsNone(res["face_id"])

    def test_not_registered_when_not_approved(self):
        p = save_png(S.synthetic_image(SIZE, SIZE, seed=4), self.src / "rej.png")
        sha = registry.sha256_of_file(p)
        for status in ("rejected", None):
            reg = make_registry(fictional_face("face-b", sha, status=status))
            res = face_input.make_face_input(p, reg, fake_detector([full_landmarks()]), SETTINGS, root=self.root)
            self.assert_rejected(res, "not_registered")

    def test_hash_is_of_original_bytes(self):
        # 같은 그림이라도 다른 바이트(다른 형식)면 등록되지 않은 것으로 본다
        img = S.synthetic_image(SIZE, SIZE, seed=5)
        p, reg = self.image_and_registry(img)
        p2 = self.src / "same.bmp"
        Image.fromarray(img).save(p2, format="BMP")
        res = face_input.make_face_input(p2, reg, fake_detector([full_landmarks()]), SETTINGS, root=self.root)
        self.assert_rejected(res, "not_registered")

    def test_reason_is_a_code(self):
        p, reg = self.image_and_registry(S.synthetic_image(SIZE, SIZE))
        res = face_input.check_face_input(p, reg, fake_detector([]), SETTINGS)
        self.assertRegex(res["reason"], r"^[a-z_]+$")

    def test_bad_detector_output_raises(self):
        p, reg = self.image_and_registry(S.synthetic_image(SIZE, SIZE))
        with self.assertRaises(ValueError):
            face_input.make_face_input(p, reg, fake_detector([np.zeros((10, 2))]), SETTINGS, root=self.root)


# ---------------- 부위: 형태, 면적, AC-A3 ----------------
class RegionsTest(unittest.TestCase):
    def setUp(self):
        self.lm = full_landmarks()

    def test_face_width(self):
        self.assertEqual(regions.face_width(self.lm), 424.0)

    def test_area_pct_definition(self):
        # 면적 % = 100 * 픽셀 수 / 전체 픽셀 수
        m = regions.region_mask(BIG, self.lm, 1024)
        self.assertEqual(m.dtype, bool)
        self.assertEqual(m.shape, (1024, 1024))
        self.assertAlmostEqual(regions.area_pct(m), 100.0 * m.sum() / (1024 * 1024))
        self.assertAlmostEqual(regions.area_pct(m), 100.0 * 201 * 201 / 1024 ** 2, places=2)

    def test_hull_matches_square(self):
        hull = {"form": "hull", "indices": [470, 471, 472, 473, 474, 475]}   # 안쪽 점은 무시된다
        np.testing.assert_array_equal(regions.region_mask(hull, self.lm), regions.region_mask(BIG, self.lm))

    def test_minus_excludes_parts(self):
        minus = {"form": "minus", "include": [BIG], "exclude": [SMALL]}
        m = regions.region_mask(minus, self.lm)
        small = regions.region_mask(SMALL, self.lm)
        self.assertTrue(small.any())
        self.assertFalse(m[small].any())                 # 뺀 다각형 안의 픽셀은 모두 0
        self.assertTrue(m[450, 450])                     # 큰 사각형의 나머지는 1
        self.assertFalse(m[100, 100])
        self.assertEqual(m.sum(), regions.region_mask(BIG, self.lm).sum() - small.sum())

    def test_minus_with_hull_exclude(self):
        minus = {"form": "minus", "include": [BIG],
                 "exclude": [{"form": "hull", "indices": [474, 475, 476, 477]}]}
        m = regions.region_mask(minus, self.lm)
        self.assertFalse(m[500:525, 500:525].any())

    def test_band_lies_inside_face(self):
        band = {"form": "band", "polyline": [93, 132, 58, 172, 136, 150, 149, 176, 148, 152, 377, 400,
                                             378, 379, 365, 397, 288, 361, 323],
                "width_frac_W": 0.12, "side": "inward"}
        m = regions.region_mask(band, self.lm)
        self.assertTrue(m.any())
        oval = regions.region_mask({"form": "polygons", "parts": [regions.FACE_OVAL]}, self.lm)
        # 띠는 얼굴 안쪽으로 그려진다: 거의 모든 픽셀이 얼굴 윤곽 안
        self.assertGreater((m & oval).sum() / m.sum(), 0.95)

    def test_unknown_form_raises(self):
        with self.assertRaises(ValueError):
            regions.region_mask({"form": "circle"}, self.lm)

    def test_bounds_mark_only_that_change(self):
        # AC-A3: 범위를 벗어난 변화만 region_out_of_bounds, 같은 얼굴의 다른 변화는 ok
        vcs = {"X": vc(BIG, 1.0, 10.0), "Y": vc(BIG, 0.1, 1.0), "Z": vc(SMALL, 1.0, 5.0), "Q": vc(SMALL, 0.05, 0.5)}
        out = regions.check_face_regions(vcs, self.lm, 1024)
        self.assertEqual(out["X"]["status"], "ok")
        self.assertIsNone(out["X"]["bound"])
        self.assertEqual(out["Q"]["status"], "ok")
        self.assertEqual((out["Y"]["status"], out["Y"]["bound"]), ("region_out_of_bounds", "above_max"))
        self.assertEqual((out["Z"]["status"], out["Z"]["bound"]), ("region_out_of_bounds", "below_min"))

    def test_real_visible_changes_run(self):
        vcs = config.load_visible_changes()
        out = regions.check_face_regions(vcs, self.lm, 1024)
        self.assertEqual(set(out), set(vcs))
        for r in out.values():
            self.assertIn(r["status"], ("ok", "region_out_of_bounds"))
            self.assertGreaterEqual(r["area_pct"], 0.0)

    def test_draw_outline(self):
        img = S.synthetic_face_shapes(1024)
        before = img.copy()
        out = regions.draw_outline(img, BIG, self.lm, color=(255, 0, 255))
        np.testing.assert_array_equal(img, before)       # 원본은 그대로
        changed = np.any(out != img, axis=2)
        self.assertTrue(changed.any())
        ys, xs = np.nonzero(changed)
        # 바뀐 픽셀은 사각형 테두리 근처에만 있다
        self.assertTrue(np.all((xs >= 405) & (xs <= 619) & (ys >= 405) & (ys <= 619)))
        self.assertFalse(changed[512, 512])


class RegionOutOfBoundsInFaceInputTest(TempRootCase):
    def test_face_input_ok_with_one_change_out_of_bounds(self):
        p, reg = self.image_and_registry(S.synthetic_image(SIZE, SIZE))
        vcs = {"X": vc(BIG, 1.0, 10.0), "Y": vc(BIG, 0.1, 1.0)}
        res = face_input.make_face_input(p, reg, fake_detector([full_landmarks()]), SETTINGS,
                                         root=self.root, visible_changes=vcs)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["regions"]["X"]["status"], "ok")
        self.assertEqual(res["regions"]["Y"]["status"], "region_out_of_bounds")
        meta = face_input.load_face_input("face-t1", self.root)["meta"]
        self.assertEqual(meta["regions"]["Y"]["bound"], "above_max")


# ---------------- 얼굴 특징 비교 시트 ----------------
class TraitSheetTest(TempRootCase):
    def test_sheet_from_approved_face_inputs(self):
        # 두 장면: 얼굴마다 정면 줄과 측면 줄 (가상 그림, 가짜 검출기)
        faces, imgs = [], {}
        for i, fid in enumerate(("face-01", "face-02")):
            img = S.synthetic_face_shapes(SIZE, seed=i)
            img[0, 0] = (i, i, i)    # 해시가 겹치지 않게
            p = save_png(img, self.src / (fid + ".png"))
            img[0, 1] = (9, 9, 9)    # 측면 그림 (가상): 정면과 바이트가 다르게
            pp = save_png(img, self.src / (fid + "-90.png"))
            e = fictional_face(fid, registry.sha256_of_file(p))
            e["views"]["profile"]["image_sha256"] = registry.sha256_of_file(pp)
            faces.append(e)
            imgs[fid] = (p, pp)
        faces.append(fictional_face("face-03", hashlib.sha256(b"FICTIONAL 3").hexdigest()))   # 얼굴 입력 없음
        faces.append(fictional_face("face-04", None, status=None))                            # 승인 안 됨
        reg = make_registry(*faces)
        for fid, (p, pp) in imgs.items():
            res = face_input.make_face_input(p, reg, fake_detector([full_landmarks()]), SETTINGS, root=self.root)
            self.assertEqual(res["status"], "ok")
            res = face_input.make_face_input(pp, reg, fake_detector([S.stub_profile_landmarks()]), SETTINGS,
                                             root=self.root, view="profile")
            self.assertEqual(res["status"], "ok")
        out = trait_sheet.make_trait_sheet(reg, root=self.root)
        self.assertEqual(out["path"], str(paths.trait_sheet_path(self.root)))
        self.assertEqual(out["faces"], ["face-01", "face-02"])
        self.assertEqual(out["rows"], [["face-01", "front"], ["face-01", "profile"],
                                       ["face-02", "front"], ["face-02", "profile"]])
        self.assertEqual(out["missing"], ["face-03"])
        with Image.open(out["path"]) as im:
            w, h = im.size
        self.assertEqual(h, trait_sheet.GAP + 4 * (trait_sheet.CELL_H + trait_sheet.GAP))
        self.assertEqual(w, trait_sheet.ID_COL_W + trait_sheet.GAP + 4 * (trait_sheet.CELL_W + trait_sheet.GAP))

    def test_no_face_inputs_writes_nothing(self):
        reg = make_registry(fictional_face("face-01", hashlib.sha256(b"FICTIONAL 1").hexdigest()))
        out = trait_sheet.make_trait_sheet(reg, root=self.root)
        self.assertIsNone(out["path"])
        self.assertEqual(out["missing"], ["face-01"])
        self.assertEqual(out["missing_views"], [["face-01", "front"], ["face-01", "profile"]])
        self.assertFalse(paths.trait_sheet_path(self.root).exists())

    def test_part_boxes_inside_image(self):
        lm = S.stub_landmarks()     # 많은 점이 0 이어도 상자는 이미지 안에 있다
        for part in trait_sheet.PART_ORDER:
            x0, y0, x1, y1 = trait_sheet.part_box(lm, part, SIZE)
            self.assertTrue(0 <= x0 < x1 <= SIZE and 0 <= y0 < y1 <= SIZE)


# ---------------- 마지막: 모델을 읽지 않았고, 저장소 안에 쓰지 않았다 ----------------
class ZzSideEffectsTest(unittest.TestCase):
    def test_mediapipe_not_imported(self):
        self.assertFalse(MEDIAPIPE_BEFORE)
        self.assertNotIn("mediapipe", sys.modules)

    def test_nothing_written_in_repo(self):
        self.assertEqual(repo_snapshot(), SNAPSHOT_BEFORE)


if __name__ == "__main__":
    unittest.main()

"""T3 테스트: 장면(view)마다 얼굴 입력, 정면/측면 검사, 측면 부위 넓히기, 두 장면 부위 검사, intake 두 장면.

여기의 이미지, 랜드마크, 등록부 항목은 모두 가상(FICTIONAL)이다: 실제 얼굴도 샘플 얼굴도 아니다.
측면 랜드마크는 sim_support.stub_profile_landmarks (가짜), 이미지는 합성 그림이다. 검출기는 가짜 함수라
mediapipe 를 읽지 않는다. 파일은 임시 데이터 루트에만 쓴다.
설정 값(profile_limit_frac, profile_widen_frac_of_W)은 설정 파일에서 읽고, 초안 값을 여기 적지 않는다
(T12 가 profile_limit_frac 를 바꿀 수 있다).
"""
import copy
import hashlib
import io
import json
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import sim_support as S

from simulator import commands, config, face_input, fit, paths, regions, registry, trait_sheet

MEDIAPIPE_BEFORE = "mediapipe" in sys.modules
SETTINGS = config.load_settings()
SIZE = SETTINGS["face_input_size"]
LIMIT = float(SETTINGS["profile_limit_frac"])
WIDEN = float(SETTINGS["profile_widen_frac_of_W"])
VCS = config.load_visible_changes()
FORBIDDEN_WORDS = ("need", "필요", "추천", "recommend")


# ---------------- 가상 데이터 ----------------
def front_lm():
    """가짜 정면 랜드마크: 돌리지 않은 stub (코끝이 234/454 가운데)."""
    return S.stub_profile_landmarks(turn=0.0)


def profile_lm():
    """가짜 측면 랜드마크: 90도, 코가 오른쪽 가장자리를 향함."""
    return S.stub_profile_landmarks(turn=1.0)


def too_little_turn():
    """측면 기준(LIMIT)에 못 미치는 가장 많이 돌린 stub (설정 값이 바뀌어도 맞게 고른다)."""
    for t in (0.5, 0.25, 0.1, 0.05, 0.02):
        lm = S.stub_profile_landmarks(turn=t)
        if 0 < face_input.profile_offset_frac(lm) < LIMIT:
            return t, lm
    raise AssertionError("no stub turn below the profile limit %s" % LIMIT)


def fictional_face(fid, front_sha, profile_sha, status="approved"):
    """가상 등록부 항목 (두 장면)."""
    approved = status == "approved"
    return {
        "id": fid, "role": "rated", "source": "FICTIONAL test",
        "views": {
            "front": {"file": fid + ".png", "generated_on": None, "face_prompt": S.FICTIONAL, "follow_ups": [],
                      "image_sha256": front_sha},
            "profile": {"file": fid + "-90.png", "generated_on": None, "face_prompt": S.FICTIONAL,
                        "follow_ups": [], "made_from": fid + ".png", "image_sha256": profile_sha},
        },
        "owner_checks": {"adult_looking": True if approved else None, "not_real_person": True if approved else None},
        "status": status, "note": "FICTIONAL",
        "traits": {"eyelid": {"value": "monolid", "confirmed": True},
                   "nose_bridge": {"value": "low", "confirmed": True},
                   "jaw": {"value": "wide", "confirmed": True},
                   "skin": {"value": "lines", "confirmed": True},
                   "lips": {"value": "thin", "confirmed": True}},
    }


def table_detector(table, calls=None):
    """가짜 검출기: 정사각형 이미지 바이트의 해시 -> 미리 정한 랜드마크 목록."""
    def detect(img):
        key = hashlib.sha256(np.ascontiguousarray(img).tobytes()).hexdigest()
        if calls is not None:
            calls.append(key)
        return [np.array(x, dtype=np.float64) for x in table[key]]
    return detect


def square_key(path):
    sq = face_input.square_image(face_input.read_rgb(path), SIZE)
    return hashlib.sha256(np.ascontiguousarray(sq).tobytes()).hexdigest()


class Views(unittest.TestCase):
    """임시 루트에 가상 얼굴 두 개 (정면 + 측면 그림)와 등록부, 설정 사본을 만든다."""

    PROFILES = None   # {face id: 측면 랜드마크 목록}; None 이면 둘 다 profile_lm()

    def setUp(self):
        self.root = S.make_temp_root("sim-t3-")
        self.addCleanup(S.remove_temp_root, self.root)
        self.faces_dir = self.root / "faces"
        self.faces_dir.mkdir()
        self.cfg = S.copy_config_dir(self.root / "config")
        self.table, faces = {}, []
        for i, fid in enumerate(("face-01", "face-02")):
            front = S.synthetic_face_shapes(SIZE, seed=i)
            front[0, 0] = (i, 1, 2)                 # 해시가 겹치지 않게
            prof = S.synthetic_image(SIZE, SIZE, seed=10 + i)   # 가상 '측면' 그림 (얼굴 아님)
            fp, pp = self.faces_dir / (fid + ".png"), self.faces_dir / (fid + "-90.png")
            Image.fromarray(front).save(fp)
            Image.fromarray(prof).save(pp)
            self.table[square_key(fp)] = [front_lm()]
            plist = (self.PROFILES or {}).get(fid, [profile_lm()])
            self.table[square_key(pp)] = plist
            faces.append(fictional_face(fid, registry.sha256_of_file(fp), registry.sha256_of_file(pp)))
        self.reg_doc = {"_note": S.FICTIONAL, "faces_folder": str(self.faces_dir), "faces": faces}
        self.reg_path = self.root / registry.REGISTRY_FILE
        self.reg_path.write_text(json.dumps(self.reg_doc, indent=1), encoding="utf-8")
        self.reg = registry.validate_registry(json.loads(json.dumps(self.reg_doc)))

    def run_cmd(self, *argv, calls=None):
        out, err = io.StringIO(), io.StringIO()
        rc = commands.main(list(argv) + ["--data-root", str(self.root)], out=out, err=err,
                           detector=table_detector(self.table, calls), swap_reader=lambda: 1.0)
        return rc, out.getvalue(), err.getvalue()


# ---------------- AC-A2: 장면 검사 ----------------
class ViewCheckTest(unittest.TestCase):
    def test_front_stub_passes_front_check(self):
        reason, off = face_input.view_check(front_lm(), "front", SETTINGS)
        self.assertIsNone(reason)
        self.assertLessEqual(off, SETTINGS["frontal_limit_frac_W"])

    def test_profile_with_nose_far_right_passes(self):
        lm = profile_lm()
        reason, off = face_input.view_check(lm, "profile", SETTINGS)
        self.assertIsNone(reason)
        self.assertGreaterEqual(off, LIMIT)
        # 정의: (코끝 x - 234/454 가운데 x) / 478 점 전체의 가로 폭
        expect = (lm[1, 0] - (lm[234, 0] + lm[454, 0]) / 2) / (lm[:, 0].max() - lm[:, 0].min())
        self.assertAlmostEqual(off, expect, places=12)

    def test_profile_turned_too_little_is_not_profile(self):
        _, lm = too_little_turn()
        self.assertEqual(face_input.view_check(lm, "profile", SETTINGS)[0], "not_profile")

    def test_mirrored_profile_is_wrong_direction(self):
        lm = S.stub_profile_landmarks(turn=1.0, mirrored=True)
        reason, off = face_input.view_check(lm, "profile", SETTINGS)
        self.assertEqual(reason, "wrong_direction")
        self.assertLess(off, 0)

    def test_frontal_face_given_as_profile_is_not_profile(self):
        self.assertEqual(face_input.view_check(front_lm(), "profile", SETTINGS)[0], "not_profile")

    def test_profile_given_as_front_is_not_frontal(self):
        self.assertEqual(face_input.view_check(S.stub_profile_landmarks(0.5), "front", SETTINGS)[0], "not_frontal")

    def test_limit_boundary(self):
        self.assertIsNone(face_input.profile_reason(LIMIT, LIMIT))
        self.assertEqual(face_input.profile_reason(LIMIT * 0.999, LIMIT), "not_profile")
        self.assertEqual(face_input.profile_reason(-LIMIT, LIMIT), "wrong_direction")
        self.assertEqual(face_input.profile_reason(-LIMIT * 0.999, LIMIT), "not_profile")
        self.assertEqual(face_input.profile_reason(0.0, LIMIT), "not_profile")

    def test_profile_width_is_landmark_span(self):
        lm = profile_lm()
        self.assertEqual(regions.face_width(lm, "profile"), float(lm[:, 0].max() - lm[:, 0].min()))
        self.assertEqual(regions.face_width(lm), float(abs(lm[454, 0] - lm[234, 0])))   # 정면 규칙 그대로
        with self.assertRaises(ValueError):
            regions.face_width(lm, "side")


class FaceInputPerViewTest(Views):
    def file(self, fid, view):
        return self.faces_dir / registry.view_file_name(fid, view)

    def test_make_both_views(self):
        # AC-A3 (직접): 장면마다 1024 x 1024 + 랜드마크 478 이 face_inputs/<face>/<view>/ 에
        for view in ("front", "profile"):
            res = face_input.make_face_input(self.file("face-01", view), self.reg, table_detector(self.table),
                                             SETTINGS, root=self.root, visible_changes=VCS, view=view)
            self.assertEqual((res["status"], res["view"]), ("ok", view))
            self.assertEqual(Path(res["dir"]), self.root / "face_inputs" / "face-01" / view)
            self.assertEqual(Path(res["dir"]), paths.face_input_dir("face-01", view, self.root))
            fi = face_input.load_face_input("face-01", self.root, view)
            self.assertEqual(fi["image"].shape, (1024, 1024, 3))
            self.assertEqual(fi["landmarks"].shape, (478, 2))
            self.assertEqual(fi["view"], view)
            self.assertEqual(fi["meta"]["view"], view)
            self.assertTrue(face_input.face_input_exists("face-01", self.root, view))
            # 측면 결과의 부위 검사는 측면 범위로 한다
            self.assertEqual({c["view"] for c in res["regions"].values()}, {view})
        self.assertFalse(face_input.face_input_exists("face-02", self.root, "profile"))

    def test_front_image_given_as_profile_is_not_registered(self):
        calls = []
        res = face_input.make_face_input(self.file("face-01", "front"), self.reg, table_detector(self.table, calls),
                                         SETTINGS, root=self.root, view="profile")
        self.assertEqual((res["status"], res["reason"]), ("rejected", "not_registered"))
        self.assertEqual(calls, [])                      # 등록이 안 되면 검출기를 부르지 않는다
        res = face_input.check_face_input(self.file("face-01", "profile"), self.reg, table_detector(self.table),
                                          SETTINGS, view="front")
        self.assertEqual(res["reason"], "not_registered")
        self.assertFalse(paths.face_inputs_dir(self.root).exists())

    def test_profile_rejections_write_nothing(self):
        mirrored = S.stub_profile_landmarks(turn=1.0, mirrored=True)
        for lms, reason in (([mirrored], "wrong_direction"), ([too_little_turn()[1]], "not_profile"),
                            ([front_lm()], "not_profile"), ([], "no_face"), ([profile_lm(), profile_lm()],
                                                                               "multiple_faces")):
            self.table[square_key(self.file("face-02", "profile"))] = lms
            res = face_input.make_face_input(self.file("face-02", "profile"), self.reg, table_detector(self.table),
                                             SETTINGS, root=self.root, view="profile")
            self.assertEqual((res["status"], res["reason"]), ("rejected", reason))
            self.assertFalse(res["written"])
        self.assertFalse(paths.face_inputs_dir(self.root).exists())

    def test_unknown_view_raises(self):
        with self.assertRaises(ValueError):
            face_input.make_face_input(self.file("face-01", "front"), self.reg, table_detector(self.table),
                                       SETTINGS, root=self.root, view="side")
        with self.assertRaises(ValueError):
            paths.face_input_dir("face-01", "side", self.root)

    def test_old_positional_root_still_means_front(self):
        self.assertEqual(paths.face_input_dir("face-01", self.root), self.root / "face_inputs" / "face-01" / "front")


# ---------------- AC-A4: 측면 부위 넓히기 ----------------
class ProfileRegionTest(unittest.TestCase):
    def test_region_for_picks_view(self):
        vc = VCS["P-06"]
        self.assertIs(regions.region_for(vc, "front"), vc["region"])
        self.assertIs(regions.region_for(vc, "profile"), vc["profile_region"])
        self.assertEqual(regions.area_bounds(vc, "profile"),
                         (vc["profile_min_area_pct"], vc["profile_max_area_pct"]))
        with self.assertRaises(ValueError):
            regions.region_for({"region": vc["region"]}, "profile")

    def test_widened_toward_right_edge_by_configured_fraction(self):
        lm = profile_lm()
        W = regions.face_width(lm, "profile")
        d = WIDEN * W
        for vc_id, vc in VCS.items():
            with self.subTest(vc=vc_id):
                base = regions.region_mask(vc["profile_region"], lm, SIZE, "profile")
                wide = regions.view_mask(vc, lm, SIZE, "profile", WIDEN)
                self.assertTrue(base.any())
                self.assertEqual(wide.shape, (SIZE, SIZE))
                self.assertTrue(np.all(wide[base]))                   # 원래 부위는 그대로 들어 있다
                bx = np.nonzero(base.any(axis=0))[0]
                wx = np.nonzero(wide.any(axis=0))[0]
                # 오른쪽으로만 넓어진다: 왼쪽 끝은 같고, 오른쪽 끝은 W x 비율만큼 (1 픽셀 안)
                self.assertEqual(wx.min(), bx.min())
                self.assertLessEqual(abs((wx.max() - bx.max()) - d), 1.0)

    def test_nose_region_extends_past_its_outline(self):
        # 콧대 부위 (hull) 는 그 부위 랜드마크의 가장 오른쪽 x 보다 W x 비율만큼 더 오른쪽까지 (1 픽셀 안)
        lm = profile_lm()
        vc = VCS["P-06"]
        idx = vc["profile_region"]["indices"]
        outline_x = lm[idx, 0].max()
        wide = regions.view_mask(vc, lm, SIZE, "profile", WIDEN)
        right = np.nonzero(wide.any(axis=0))[0].max()
        self.assertLessEqual(abs(right - (outline_x + WIDEN * regions.face_width(lm, "profile"))), 1.0)
        self.assertGreater(right, outline_x)

    def test_clipped_to_image(self):
        # 얼굴을 오른쪽 가장자리 쪽으로 옮기면 넓힌 부위는 이미지 안에서 잘린다 (왼쪽으로 넘어가지 않는다)
        lm = profile_lm()
        vc = VCS["P-06"]
        idx = vc["profile_region"]["indices"]
        lm[:, 0] += (SIZE - 3) - lm[idx, 0].max()
        wide = regions.view_mask(vc, lm, SIZE, "profile", WIDEN)
        self.assertEqual(wide.shape, (SIZE, SIZE))
        self.assertTrue(wide[:, SIZE - 1].any())
        self.assertFalse(wide[:, :10].any())

    def test_profile_needs_widen_value(self):
        with self.assertRaises(ValueError):
            regions.view_mask(VCS["P-06"], profile_lm(), SIZE, "profile")

    def test_band_uses_profile_width(self):
        # 측면에서 234/454 가 겹쳐도 band (P-07) 는 측면 W 로 띠 너비를 정해 비지 않는다
        lm = profile_lm()
        self.assertEqual(regions.face_width(lm), 0.0)
        self.assertTrue(regions.region_mask(VCS["P-07"]["profile_region"], lm, SIZE, "profile").any())


# ---------------- AC-A5: 한 장면만 범위 밖 ----------------
def bounds_around(vcs, lm_by_view, out_vc=None, out_view=None):
    """잰 면적을 둘러싸는 범위로 바꾼 사본. out_vc x out_view 만 범위 밖 (최솟값이 면적보다 크게)."""
    vcs = copy.deepcopy(vcs)
    for view, lm in lm_by_view.items():
        widen = WIDEN if view == "profile" else None
        for vc_id, vc in vcs.items():
            a = regions.area_pct(regions.view_mask(vc, lm, SIZE, view, widen))
            lo, hi = (a * 2 + 0.1, a * 3 + 0.2) if (vc_id, view) == (out_vc, out_view) else (a * 0.5, a * 2 + 0.1)
            if view == "profile":
                vc["profile_min_area_pct"], vc["profile_max_area_pct"] = round(lo, 4), round(hi, 4)
            else:
                vc["min_area_pct"], vc["max_area_pct"] = round(lo, 4), round(hi, 4)
    return vcs


class TwoViewBoundsTest(unittest.TestCase):
    def test_out_of_bounds_only_in_profile_marks_that_change(self):
        lms = {"front": front_lm(), "profile": profile_lm()}
        vcs = bounds_around(VCS, lms, "P-03", "profile")
        out = regions.check_face_views(vcs, lms, SIZE, WIDEN)
        self.assertEqual(set(out), set(vcs))
        self.assertEqual(out["P-03"]["status"], "region_out_of_bounds")
        self.assertEqual(out["P-03"]["out_of_bounds_views"], ["profile"])
        self.assertEqual(out["P-03"]["views"]["front"]["status"], "ok")
        self.assertEqual(out["P-03"]["views"]["profile"]["bound"], "below_min")
        for vc_id in set(vcs) - {"P-03"}:
            self.assertEqual(out[vc_id]["status"], "ok", vc_id)
            self.assertEqual(out[vc_id]["out_of_bounds_views"], [])

    def test_all_in_bounds_is_ok(self):
        lms = {"front": front_lm(), "profile": profile_lm()}
        out = regions.check_face_views(bounds_around(VCS, lms), lms, SIZE, WIDEN)
        self.assertTrue(all(r["status"] == "ok" for r in out.values()))


class IntakeBoundsTest(Views):
    def test_intake_fit_report_marks_profile_out_of_bounds(self):
        lms = {"front": front_lm(), "profile": profile_lm()}
        vcs_doc = json.loads((self.cfg / "visible_changes.json").read_text(encoding="utf-8"))
        fixed = bounds_around(VCS, lms, "P-03", "profile")
        for vc_id, vc in vcs_doc["visible_changes"].items():
            for k in ("min_area_pct", "max_area_pct", "profile_min_area_pct", "profile_max_area_pct"):
                vc[k] = fixed[vc_id][k]
        (self.cfg / "visible_changes.json").write_text(json.dumps(vcs_doc, ensure_ascii=False, indent=1),
                                                       encoding="utf-8")
        rc, out, err = self.run_cmd("intake")
        self.assertEqual(rc, 0, out + err)
        self.assertRegex(out, r"face-01\s+lip_filler\s+P-03\s+fits\s+lips=thin\s+out of bounds in profile: "
                              r"front [0-9.]+%, profile below_min")
        self.assertRegex(out, r"face-01\s+rhinoplasty\s+P-06\s+fits\s+nose_bridge=low\s+ok front [0-9.]+%, "
                              r"profile [0-9.]+%")


# ---------------- AC-A3, overlays, trait sheet, AC-A6: intake 두 장면 ----------------
class IntakeViewsTest(Views):
    def test_intake_writes_two_face_inputs_overlays_and_sheet(self):
        rc, out, err = self.run_cmd("intake")
        self.assertEqual(rc, 0, out + err)
        for fid in ("face-01", "face-02"):
            for view in ("front", "profile"):
                folder = self.root / "face_inputs" / fid / view
                fi = face_input.load_face_input(fid, self.root, view)
                self.assertEqual(Path(fi["dir"]), folder)
                self.assertEqual(fi["image"].shape, (1024, 1024, 3))
                self.assertEqual(fi["landmarks"].shape, (478, 2))
                # 모든 보이는 변화의 부위 윤곽 그림이 두 장면 모두에 (label.overlay 띠)
                for vc_id in VCS:
                    p = commands.intake_overlay_path(fid, view, vc_id, self.root)
                    self.assertEqual(p, self.root / "overlays" / "intake" / fid / view / (vc_id + ".png"))
                    with Image.open(p) as im:
                        self.assertEqual(im.size, (1024, 1024 + 80))
        # 특징 시트: 얼굴마다 정면 줄과 측면 줄
        sheet = paths.trait_sheet_path(self.root)
        with Image.open(sheet) as im:
            self.assertEqual(im.size[1], trait_sheet.GAP + 4 * (trait_sheet.CELL_H + trait_sheet.GAP))
        self.assertIn("rows: face-01 front, face-01 profile, face-02 front, face-02 profile", out)
        # 쓴 파일은 모두 임시 루트 아래
        for p in self.root.rglob("*"):
            self.assertTrue(str(p).startswith(str(self.root)))

    def test_profile_overlay_shows_widened_region(self):
        rc, out, err = self.run_cmd("intake")
        self.assertEqual(rc, 0, out + err)
        fi = face_input.load_face_input("face-01", self.root, "profile")
        with Image.open(commands.intake_overlay_path("face-01", "profile", "P-06", self.root)) as im:
            drawn = np.array(im.convert("RGB"))[:SIZE]
        changed = np.any(drawn != fi["image"], axis=2)
        wide = regions.view_mask(VCS["P-06"], fi["landmarks"], SIZE, "profile", WIDEN)
        right = np.nonzero(wide.any(axis=0))[0].max()
        # 윤곽선은 넓힌 부위의 오른쪽 끝 근처까지 그려진다
        self.assertTrue(changed[:, right - 2:right + 3].any())

    def test_fit_is_per_face_not_per_view(self):
        rc, out, err = self.run_cmd("intake")
        self.assertEqual(rc, 0, out + err)
        faces = list(self.reg["faces"].values())
        before = fit.fit_registry(self.reg, VCS, faces)
        for view in ("front", "profile"):
            face_input.load_face_input("face-01", self.root, view)
            self.assertEqual(fit.fit_registry(self.reg, VCS, faces), before)
        # 맞음 표는 얼굴 x 시술마다 한 줄 (장면별로 나뉘지 않는다)
        n_treatments = len(before["face-01"])
        rows = [ln for ln in out.splitlines() if ln.startswith("face-01 ") and " P-0" in ln]
        self.assertEqual(len(rows), n_treatments)
        low = out.lower()
        for w in FORBIDDEN_WORDS:
            self.assertNotIn(w, low)
        for r in before.values():
            for v in r.values():
                for w in FORBIDDEN_WORDS:
                    self.assertNotIn(w, json.dumps(v, ensure_ascii=False).lower())


class IntakeRejectViewsTest(Views):
    PROFILES = {"face-02": [S.stub_profile_landmarks(turn=1.0, mirrored=True)]}

    def test_wrong_direction_profile_is_reported_and_not_written(self):
        rc, out, err = self.run_cmd("intake")
        self.assertEqual(rc, 1)
        self.assertRegex(out, r"face-02\s+REJECTED wrong_direction \(profile view")
        self.assertTrue(face_input.face_input_exists("face-02", self.root, "front"))
        self.assertFalse(face_input.face_input_exists("face-02", self.root, "profile"))
        self.assertFalse((self.root / "overlays" / "intake" / "face-02" / "profile").exists())
        # 한 장면이 없으면 부위 칸은 'no face input'
        self.assertRegex(out, r"face-02\s+lip_filler\s+P-03\s+fits\s+lips=thin\s+no face input")

    def test_check_reports_each_view_and_writes_nothing(self):
        before = sorted(str(p) for p in self.root.rglob("*"))
        calls = []
        rc, out, err = self.run_cmd("intake", "--check", calls=calls)
        self.assertEqual(rc, 1)
        self.assertEqual(sorted(str(p) for p in self.root.rglob("*")), before)
        self.assertEqual(len(calls), 4)                 # 얼굴 두 개 x 장면 두 개
        self.assertRegex(out, r"face-01\s+status=approved, hash matches, [0-9.]+ s: one face, frontal")
        self.assertRegex(out, r"face-01 \(profile\) status=approved, hash matches, [0-9.]+ s: one face, "
                              r"profile facing the right edge")
        self.assertRegex(out, r"face-02 \(profile\) status=approved, hash matches, [0-9.]+ s: wrong_direction")
        for w in FORBIDDEN_WORDS:
            self.assertNotIn(w, out.lower())


class IntakeNotProfileTest(Views):
    PROFILES = {"face-01": [S.stub_profile_landmarks(turn=0.0)]}   # 정면 그림을 측면 자리에 둔 것

    def test_frontal_face_in_profile_slot_is_not_profile(self):
        rc, out, err = self.run_cmd("intake")
        self.assertEqual(rc, 1)
        self.assertRegex(out, r"face-01\s+REJECTED not_profile \(profile view")
        self.assertFalse(face_input.face_input_exists("face-01", self.root, "profile"))
        rc, out, err = self.run_cmd("intake", "--check")
        self.assertEqual(rc, 1)
        self.assertRegex(out, r"face-01 \(profile\) status=approved, hash matches, [0-9.]+ s: not_profile")
        for w in FORBIDDEN_WORDS:
            self.assertNotIn(w, out.lower())


# ---------------- 마지막: 모델을 읽지 않았다 ----------------
class ZzNoModelTest(unittest.TestCase):
    def test_mediapipe_not_imported(self):
        self.assertFalse(MEDIAPIPE_BEFORE)
        self.assertNotIn("mediapipe", sys.modules)


if __name__ == "__main__":
    unittest.main()

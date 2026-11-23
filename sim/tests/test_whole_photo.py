"""ADR 0007 테스트: AI 방법은 사진 전체를 편집한다 (합성 없음, 드리프트는 기록만, 한 번만), 색 맞추기는 부위 바깥 전체.
그리고 ADR 0008 의 FLUX2K9 설정.

모든 이미지, 랜드마크, 등록부, 설정은 가상(FICTIONAL)이다. 모델을 읽지 않는다 (fake 방법만).
설정과 데이터는 임시 폴더에만 쓴다. 얼굴 입력 만들기 같은 도우미는 test_runner 에서 빌려 쓴다.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, copy_config_dir

import numpy as np

import test_runner as tr   # 도우미만 쓴다 (이 모듈 안에 test_runner 의 테스트 클래스는 들어오지 않는다)
from simulator import cells, compose, config, paths, registry, runner

PROMPT = "FICTIONAL whole-photo test prompt"
# 사진 전체 편집 fake: 모든 장면에서 바깥에 큰 드리프트(40)를 넣는다. 합성 방법이면 실패할 양이다.
WHOLE_METHODS = {
    "WPDRIFT": dict(tr.FAKE_BASE, runner="simulator.methods.fake:FakeCounting", test_post_composite_drift=40,
                    whole_photo=True),
    "WPCHANGE": dict(tr.FAKE_BASE, runner="simulator.methods.fake:FakeWholeChange", whole_photo=True),
    "CPCHANGE": dict(tr.FAKE_BASE, runner="simulator.methods.fake:FakeWholeChange"),   # 비교용: 합성 방법
}


def write_whole_config(dst):
    """임시 설정 폴더: 진짜 visible_changes 사본 + 위 fake 방법 + P-03 셀 (고정 전) + 큰 시드."""
    copy_config_dir(dst)
    (dst / "methods.json").write_text(json.dumps({"methods": WHOLE_METHODS}, indent=1), encoding="utf-8")
    cs = [{"cell": "P-03.%s" % m, "visible_change": "P-03", "method": m, "version": 1, "edit_prompt": PROMPT,
           "prompt_source": "FICTIONAL", "frozen": False, "frozen_at": None} for m in WHOLE_METHODS]
    (dst / "cells.json").write_text(json.dumps({"_note": FICTIONAL, "cells": cs}, indent=1), encoding="utf-8")
    s = json.loads((dst / "simulator_config.json").read_text(encoding="utf-8"))
    s["base_seed"] = tr.TEST_BASE_SEED
    (dst / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
    return dst


OWN_TEMPLATE = {}


def own_face_inputs():
    """이 모듈만의 가상 얼굴 입력 묶음 (test_runner 의 것을 같이 쓰면 그 모듈이 먼저 지울 수 있다)."""
    if "dir" not in OWN_TEMPLATE:
        t = Path(tempfile.mkdtemp(prefix="sim-wp-faces-"))
        (t / "FICTIONAL.txt").write_text(FICTIONAL)
        for i, fid in enumerate(tr.WITH_INPUT):
            tr.write_face_input(t, fid, seed=10 + i)
        OWN_TEMPLATE.update(dir=paths.face_inputs_dir(t), tmp=t)
    return OWN_TEMPLATE["dir"]


def tearDownModule():
    if "tmp" in OWN_TEMPLATE:
        shutil.rmtree(OWN_TEMPLATE["tmp"], ignore_errors=True)


class WholeEnv(tr.Env):
    """test_runner.Env 와 같지만 설정은 위의 사진 전체 편집 fake 방법들이다."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-wp-"))
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.config_dir = write_whole_config(self.tmp / "config")
        self.cells_path = self.config_dir / "cells.json"
        self.root = self.tmp / "data"
        shutil.copytree(own_face_inputs(), paths.face_inputs_dir(self.root))
        self.reg = registry.validate_registry({"faces_folder": "sim/data/faces", "faces": tr.FACES})


class WholePhotoRunTest(unittest.TestCase):
    def setUp(self):
        self.env = WholeEnv()

    def tearDown(self):
        self.env.close()

    def test_drift_is_recorded_but_never_fails_and_no_retry(self):
        self.env.freeze("P-03.WPDRIFT")
        self.env.batch(["P-03.WPDRIFT"])
        recs = self.env.records()
        self.assertTrue(recs)
        for r in recs:
            self.assertEqual(r["status"], "ok", r.get("reason"))
            for v in tr.VIEWS:
                view = r["views"][v]
                self.assertEqual(view["attempts"], 1)                     # 다시 하지 않는다
                self.assertGreater(view["drift_outside_mean"], 0.01)     # 바깥 변화는 기록된다
                self.assertTrue(view["notes"]["whole_photo"])
                self.assertIsNotNone(view["files"]["illustration"])

    def test_output_is_not_pasted_back(self):
        # 같은 fake (사진 전체를 바꾼다) 를 합성 방법과 사진 전체 방법으로 돌린다:
        # 합성 방법은 D 바깥이 원본 그대로, 사진 전체 방법은 D 바깥도 바뀐다
        self.env.freeze("P-03.WPCHANGE", "P-03.CPCHANGE")
        self.env.batch(["P-03.WPCHANGE", "P-03.CPCHANGE"])
        for cell_id, expect_outside_changed in (("P-03.WPCHANGE", True), ("P-03.CPCHANGE", False)):
            rec = self.env.records(cell=cell_id)[0]
            self.assertEqual(rec["status"], "ok", (cell_id, rec.get("reason")))
            fi, geo = tr.geometry_for("P-03", rec["face_id"], self.env.root)
            ill = tr.read_png(self.env.root / rec["views"]["front"]["files"]["illustration"])   # 경로는 데이터 루트 기준
            ill = ill[:fi["image"].shape[0]]   # 아래에 붙은 라벨 띠는 빼고 사진 부분만 비교한다
            outside_changed = compose.mean_abs_diff(fi["image"], ill, geo.outside) > 0.5
            self.assertEqual(outside_changed, expect_outside_changed, cell_id)


class ColourMatchAllOutsideTest(unittest.TestCase):
    def test_all_outside_uses_every_pixel_beyond_D(self):
        region = np.zeros((200, 200), bool)
        region[80:120, 80:120] = True
        geo = compose.build_geometry(region, W=100, d_frac=0.05)
        rng = np.random.default_rng(1)
        original = rng.integers(40, 200, (200, 200, 3), dtype=np.uint8)
        raw = np.clip(original.astype(np.int16) + 12, 0, 255).astype(np.uint8)   # 사진 전체가 밝아짐
        fixed, info = compose.match_colour(original, raw, geo, all_outside=True)
        self.assertEqual(info["ring"], "all_outside")
        self.assertEqual(info["ring_px"], int(geo.outside.sum()))
        self.assertTrue(info["applied"])
        self.assertLess(compose.mean_abs_diff(original, fixed, geo.outside), 1.0)
        _, near = compose.match_colour(original, raw, geo)
        self.assertEqual(near["ring"], "near")
        self.assertLess(near["ring_px"], info["ring_px"])


class RealConfigTest(unittest.TestCase):
    """진짜 sim/methods.json, sim/cells.json (읽기만)."""

    def test_ai_methods_edit_whole_photo_and_a_does_not(self):
        ms = config.load_methods()
        on = sorted(mid for mid, m in ms.items() if m.get("whole_photo"))
        self.assertEqual(on, ["FLUX2K4", "FLUX2K4L", "FLUX2K9", "FLUX2K9L", "FLUX3K", "QWEN21"])
        self.assertFalse(ms["A"].get("whole_photo", False))
        self.assertIs(ms["QWEN21"]["native_mask"], False)   # Qwen 에 마스크를 주지 않는다

    def test_flux2k9_matches_flux2k4_settings(self):
        ms = config.load_methods()
        k4, k9 = ms["FLUX2K4"], ms["FLUX2K9"]
        for k in ("working_size", "steps", "guidance", "quantization", "colour_match", "whole_photo"):
            self.assertEqual(k9[k], k4[k], k)
        self.assertEqual(k9["model_folder"], "flux2-klein-9b-4bit")
        self.assertEqual(k9["runner"], "simulator.methods.flux2_klein_9b")

    def test_every_flux2k4_change_has_a_flux2k9_cell(self):
        # 9B 셀은 4B 프롬프트에서 시작했지만, 조정 라운드에서 따로 바뀔 수 있다 (2026-11-20 P-01, P-03, P-06)
        cur = list(cells.current_cells(cells.load_cells()).values())
        by_id = {c["cell"]: c for c in cur}
        k4 = [c for c in cur if c["method"] == "FLUX2K4"]
        self.assertEqual(len(k4), 5)
        for c in k4:
            n = by_id[c["visible_change"] + ".FLUX2K9"]
            self.assertTrue(n["edit_prompt"].strip() and n["profile_edit_prompt"].strip(), n["cell"])
            self.assertEqual((n["version"], n["frozen"], n["dropped"]), (1, False, False))

    def test_flux2k9_runner_uses_9b_config_and_low_ram(self):
        from simulator.methods import flux2_klein_9b
        cls = flux2_klein_9b.METHOD_CLASS
        self.assertEqual(cls.model_config_name, "flux2_klein_9b")
        self.assertTrue(cls.low_ram)


if __name__ == "__main__":
    unittest.main()

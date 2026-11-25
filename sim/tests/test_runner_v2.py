"""T5 테스트 (simulator v2): 조율(tune), 고정(freeze), 일괄 실행(batch) 을 두 장면(정면, 측면)에서.

모든 이미지, 랜드마크, 등록부, 설정은 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
모델을 읽지 않는다. 방법은 테스트 대역(fake)만 쓰고 (FakeDriftOnView 포함), 설정과 데이터는 임시 폴더에만 쓴다.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, SIM_DIR, copy_config_dir, synthetic_image

import numpy as np
from PIL import Image

from simulator import cells, commands, config, face_input, fixture, labels, manifest, paths, registry, runner

VCS = config.load_visible_changes()
STRINGS = config.load_strings()
VIEWS = ("front", "profile")
BASE_SEED = 987654321                       # 큰 시드: 무작위 id 에 우연히 들어갈 일이 없다
OFFSET = config.load_settings()["profile_seed_offset"]
PROFILE_SEED = BASE_SEED + OFFSET
TUNING_FACE = "face-05"
FRONT_LM = fixture.fixture_landmarks(VCS)            # 가상 정면 랜드마크 (FICTIONAL)
PROFILE_LM = fixture.fixture_profile_landmarks(VCS)  # 가상 측면 랜드마크 (FICTIONAL)
PROMPT_F = "FICTIONAL front edit prompt v1"
PROMPT_P = "FICTIONAL profile edit prompt v1"


# ---------------- 저장소 안에 아무것도 쓰지 않는지 보기 ----------------
def repo_snapshot():
    snap = {}
    for dirpath, dirnames, filenames in os.walk(SIM_DIR):
        dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "models")]
        for f in filenames:
            p = os.path.join(dirpath, f)
            snap[p] = os.stat(p).st_mtime_ns
    return snap


SNAPSHOT = {}
TEMPLATE = {}


def setUpModule():
    SNAPSHOT.update(repo_snapshot())


def tearDownModule():
    if "tmp" in TEMPLATE:
        shutil.rmtree(TEMPLATE["tmp"], ignore_errors=True)
    after = repo_snapshot()
    if after != SNAPSHOT:
        changed = sorted(set(after.items()) ^ set(SNAPSHOT.items()))
        raise AssertionError("test_runner_v2 wrote inside sim/: %s" % changed[:5])


# ---------------- 가상 설정 ----------------
FAKE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake:FakeWholeChange", "process": "in_process",
    "model_folder": None, "working_size": 256, "steps": None, "guidance": None, "quantization": None,
    "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": None, "settings_source": FICTIONAL,
}
DRIFT_ON_PROFILE = dict(FAKE, runner="simulator.methods.fake:FakeDriftOnView", fake_drift_view="profile")
METHODS = {
    "FW": FAKE,
    "FDV": DRIFT_ON_PROFILE,                                        # 측면에서 언제나 드리프트
    "FDVS": dict(DRIFT_ON_PROFILE, fake_drift_seeds=[PROFILE_SEED]),   # 측면 첫 시드에서만 드리프트
    "FDVNS": dict(DRIFT_ON_PROFILE, seeded=False, deterministic=True),  # 시드 없음 (방법 A 처럼)
    "FNS": dict(FAKE, seeded=False, deterministic=True),
    "FRAISE": dict(FAKE, runner="simulator.methods.fake:FakeRaise", fake_fail_calls=[2]),   # 두 번째 = 측면
    "FDROP": FAKE,
}
CELL_PLAN = [("P-03", "FW"), ("P-06", "FW"), ("P-07", "FW"), ("P-01", "FW"), ("P-03", "FDV"), ("P-03", "FDVS"),
             ("P-03", "FDVNS"), ("P-03", "FNS"), ("P-03", "FRAISE"), ("P-03", "FDROP")]
DROPPED = {"P-03.FDROP"}


def write_config(dst):
    """임시 설정 폴더: 진짜 visible_changes 사본 + fake 방법 + fake 셀 (두 프롬프트, 모두 고정 전) + 큰 시드."""
    copy_config_dir(dst)
    (dst / "methods.json").write_text(json.dumps({"methods": METHODS}, indent=1), encoding="utf-8")
    cs = []
    for v, m in CELL_PLAN:
        cid = "%s.%s" % (v, m)
        cs.append({"cell": cid, "visible_change": v, "method": m, "version": 1, "edit_prompt": PROMPT_F,
                   "prompt_source": "FICTIONAL", "profile_edit_prompt": PROMPT_P,
                   "profile_prompt_source": "FICTIONAL", "dropped": cid in DROPPED,
                   "frozen": False, "frozen_at": None})
    (dst / "cells.json").write_text(json.dumps({"_note": FICTIONAL, "cells": cs}, indent=1), encoding="utf-8")
    s = json.loads((dst / "simulator_config.json").read_text(encoding="utf-8"))
    s["base_seed"] = BASE_SEED
    s["tuning_face"] = TUNING_FACE
    (dst / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
    return dst


# ---------------- 가상 얼굴 ----------------
def traits(**over):
    base = {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"}
    base.update(over)
    return {t: {"value": v, "confirmed": True} for t, v in base.items()}


def fictional_face(fid, n, status="approved", **over):
    views = {"front": {"file": fid + ".png", "generated_on": None, "face_prompt": FICTIONAL, "follow_ups": [],
                       "image_sha256": "%064x" % n},
             "profile": {"file": fid + "-90.png", "generated_on": None, "face_prompt": FICTIONAL, "follow_ups": [],
                         "image_sha256": "%064x" % (n + 1000), "made_from": fid + ".png"}}
    approved = status == "approved"
    return {"id": fid, "role": "rated", "source": "FICTIONAL test", "views": views,
            "owner_checks": {"adult_looking": approved or None, "not_real_person": approved or None},
            "status": status, "note": "", "traits": traits(**over)}


# face-05 = 조율 얼굴 (모든 변화가 맞음). face-02: 턱이 이미 갸름 (P-07 맞지 않음). face-06: 입술 도톰 (P-03 맞지 않음).
FACES = [
    fictional_face("face-02", 2, jaw="narrow"),
    fictional_face("face-05", 5),
    fictional_face("face-06", 6, lips="full"),
    fictional_face("face-09", 9, status="rejected"),
]
WITH_INPUT = ("face-02", "face-05", "face-06", "face-09")


def write_face_input(root, fid, view, lm, seed):
    """얼굴 입력 (장면 하나) 을 face_input 모듈과 같은 모양으로 쓴다 (가상 이미지 + 가상 랜드마크)."""
    d = paths.face_input_dir(fid, view, root)
    d.mkdir(parents=True, exist_ok=True)
    Image.fromarray(synthetic_image(1024, 1024, seed=seed)).save(d / face_input.IMAGE_FILE, compress_level=1)
    (d / face_input.LANDMARKS_FILE).write_text(json.dumps({"count": 478, "size": 1024,
                                                           "landmarks": np.asarray(lm).tolist()}))
    # meta 의 이미지 해시 = 등록부(FACES)의 그 얼굴, 그 장면 해시 (러너의 해시 검사를 통과하게)
    sha = next(f["views"][view]["image_sha256"] for f in FACES if f["id"] == fid)
    (d / face_input.META_FILE).write_text(json.dumps({"face_id": fid, "view": view, "image_sha256": sha,
                                                      "note": FICTIONAL}))


def face_inputs_template():
    if "dir" not in TEMPLATE:
        t = Path(tempfile.mkdtemp(prefix="sim-t5-faces-"))
        (t / "FICTIONAL.txt").write_text(FICTIONAL)
        for i, fid in enumerate(WITH_INPUT):
            write_face_input(t, fid, "front", FRONT_LM, 20 + i)
            write_face_input(t, fid, "profile", PROFILE_LM, 40 + i)
        TEMPLATE["dir"] = paths.face_inputs_dir(t)
        TEMPLATE["tmp"] = t
    return TEMPLATE["dir"]


class Env:
    """임시 폴더 하나: <tmp>/config (설정 사본), <tmp>/data (데이터 루트), <tmp>/face_registry.json."""

    def __init__(self, faces=None):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t5-"))
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.config_dir = write_config(self.tmp / "config")
        self.cells_path = self.config_dir / "cells.json"
        self.root = self.tmp / "data"
        shutil.copytree(face_inputs_template(), paths.face_inputs_dir(self.root))
        self.reg_doc = {"_note": FICTIONAL, "faces_folder": str(self.tmp / "faces"), "faces": faces or FACES}
        (self.tmp / "faces").mkdir()
        self.reg_path = self.tmp / "face_registry.json"
        self.reg_path.write_text(json.dumps(self.reg_doc, indent=1), encoding="utf-8")
        self.reg = registry.validate_registry(json.loads(json.dumps(self.reg_doc)))

    def freeze(self, *cell_ids):
        for c in cell_ids:
            cells.freeze(c, path=self.cells_path, today="2026-11-18")

    def kwargs(self, **extra):
        kw = dict(root=self.root, config_dir=self.config_dir, registry_doc=self.reg, allow_fake=True)
        kw.update(extra)
        return kw

    def batch(self, cell_ids=None, **extra):
        return runner.run_batch(cell_ids, **self.kwargs(**extra))

    def tune(self, cell_ids=None, **extra):
        return runner.run_tune(cell_ids, **self.kwargs(**extra))

    def records(self, **where):
        return manifest.query(manifest.load(self.root), **where)

    def cmd(self, *argv, stdin=None):
        out, err = io.StringIO(), io.StringIO()
        rc = commands.main(list(argv) + ["--data-root", str(self.root), "--config-dir", str(self.config_dir)],
                           out=out, err=err, stdin=stdin, run_options={"allow_fake": True})
        return rc, out.getvalue(), err.getvalue()

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def image_files(root):
    """데이터 루트의 예시 그림, 원본, 윤곽선 폴더 아래 모든 png (상대 경로)."""
    out = []
    for folder in (paths.illustrations_dir(root), paths.originals_dir(root), paths.overlays_dir(root)):
        if folder.exists():
            out += [p.relative_to(root).as_posix() for p in folder.rglob("*.png")]
    return sorted(out)


def read_png(path):
    return np.asarray(Image.open(path).convert("RGB"))


class EnvCase(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.addCleanup(self.env.close)

    def assert_no_files(self, rec):
        """실패 기록: 두 장면 모두 기록에도, 디스크에도 파일이 없다."""
        for v in VIEWS:
            self.assertEqual(set(rec["views"][v]["files"].values()), {None}, v)
        self.assertEqual(image_files(self.env.root), [])


# ---------------- AC-A7, AC-A8: 조율 ----------------
class TuneTest(EnvCase):
    def test_ac_a7_tune_runs_on_tuning_face_in_both_views_and_keeps_old_records(self):
        s = self.env.tune(["P-03.FW"])
        self.assertEqual((s["tuning_face"], s["faces"], s["ran"], s["ok"]), (TUNING_FACE, [TUNING_FACE], 1, 1))
        recs = self.env.records()
        self.assertEqual(len(recs), 1)
        r = recs[0]
        self.assertEqual((r["face_id"], r["kind"], r["status"], r["cell"], r["cell_version"]),
                         (TUNING_FACE, "tuning", "ok", "P-03.FW", 1))
        # 두 장면의 프롬프트가 그대로 적혔다
        self.assertEqual(r["views"]["front"]["edit_prompt"], PROMPT_F)
        self.assertEqual(r["views"]["profile"]["edit_prompt"], PROMPT_P)
        for v in VIEWS:
            self.assertEqual(r["views"][v]["attempts"], 1)
            self.assertEqual(r["views"][v]["notes"]["edit_prompt"], PROMPT_F if v == "front" else PROMPT_P)
            for k in manifest.FILE_KINDS:
                self.assertTrue(manifest.file_path(r, k, self.env.root, v).is_file())
        # 프롬프트를 고치고 다시 조율: 첫 기록은 그대로 남고, 새 기록은 새 프롬프트를 가진다
        cells.change_prompt("P-03.FW", "FICTIONAL profile edit prompt v2", view="profile", path=self.env.cells_path)
        self.env.tune(["P-03.FW"])
        recs = self.env.records(kind="tuning")
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0], r)
        self.assertNotEqual(recs[1]["id"], r["id"])
        self.assertEqual(recs[1]["cell_version"], 1)   # 고정 전 셀은 같은 버전에서 고친다
        self.assertEqual((recs[1]["views"]["front"]["edit_prompt"], recs[1]["views"]["profile"]["edit_prompt"]),
                         (PROMPT_F, "FICTIONAL profile edit prompt v2"))
        self.assertEqual(self.env.records(kind="final"), [])

    def test_tune_without_cells_runs_every_unfrozen_not_dropped_cell(self):
        self.env.freeze("P-06.FW")
        s = self.env.tune(None, post_composite=lambda result, geometry, entry: result)
        ran = {r["cell"] for r in self.env.records()}
        expected = {"%s.%s" % c for c in CELL_PLAN} - DROPPED - {"P-06.FW"}
        self.assertEqual(ran, expected)
        reasons = {x["cell"]: x["reason"] for x in s["skipped"]}
        self.assertEqual(reasons["P-03.FDROP"], "dropped")
        self.assertEqual(reasons["P-06.FW"], "frozen")
        self.assertEqual({r["face_id"] for r in self.env.records()}, {TUNING_FACE})

    def test_ac_a8_tune_refuses_frozen_and_dropped_cells(self):
        self.env.freeze("P-03.FW")
        with self.assertRaises(runner.FrozenCellError) as cm:
            self.env.tune(["P-06.FW", "P-03.FW"])
        self.assertEqual(cm.exception.error_key, "error.E_FROZEN_CELL")
        with self.assertRaises(runner.DroppedCellError) as cm2:
            self.env.tune(["P-03.FDROP"])
        self.assertEqual(cm2.exception.error_key, "error.E_DROPPED_CELL")
        for e in (cm.exception, cm2.exception):
            for lang in ("ko", "en"):
                self.assertTrue(STRINGS[lang].get(e.error_key))
        self.assertFalse(paths.manifest_path(self.env.root).exists())   # 아무것도 만들지 않았다

    def test_ac_a8_tune_skips_cell_that_does_not_fit_tuning_face(self):
        faces = [fictional_face("face-05", 5, nose_bridge="high")]
        env = Env(faces)
        self.addCleanup(env.close)
        s = env.tune(["P-06.FW", "P-03.FW"])
        self.assertEqual([r["cell"] for r in env.records()], ["P-03.FW"])
        self.assertIn({"face_id": "face-05", "cell": "P-06.FW", "version": 1, "reason": "does_not_fit"},
                      s["skipped"])

    def test_missing_tuning_face_is_an_error(self):
        env = Env([fictional_face("face-02", 2), fictional_face("face-05", 5, status="rejected")])
        self.addCleanup(env.close)
        with self.assertRaises(runner.NoTuningFaceError) as cm:
            env.tune(["P-03.FW"])
        self.assertEqual(cm.exception.error_key, "error.E_NO_TUNING_FACE")
        self.assertIn("face-05", str(cm.exception))
        for lang in ("ko", "en"):
            self.assertTrue(STRINGS[lang].get(cm.exception.error_key))


# ---------------- AC-A9, 이어 하기: 일괄 실행 ----------------
class BatchTest(EnvCase):
    def test_ac_a9_batch_refuses_unfrozen_and_dropped(self):
        with self.assertRaises(runner.UnfrozenCellError) as cm:
            self.env.batch(["P-03.FW"])
        self.assertEqual(cm.exception.error_key, "error.E_UNFROZEN_CELL")
        with self.assertRaises(runner.DroppedCellError):
            self.env.batch(["P-03.FDROP"])
        with self.assertRaises(cells.DroppedCellError) as cm2:
            self.env.freeze("P-03.FDROP")                # 버린 셀은 고정조차 할 수 없다
        self.assertEqual(cm2.exception.error_key, "error.E_DROPPED_CELL")
        self.assertFalse(cells.current(cells.load_cells(self.env.cells_path), "P-03.FDROP")["frozen"])
        self.assertFalse(paths.manifest_path(self.env.root).exists())
        s = self.env.batch()
        self.assertEqual(s["ran"], 0)
        reasons = {x["cell"]: x["reason"] for x in s["skipped"]}
        self.assertEqual(reasons["P-03.FDROP"], "dropped")
        self.assertEqual(reasons["P-03.FW"], "unfrozen")

    def test_ac_a9_one_final_record_per_fitting_face_and_frozen_cell_with_both_views(self):
        self.env.freeze("P-03.FW", "P-06.FW", "P-07.FW")
        s = self.env.batch()
        recs = self.env.records()
        pairs = sorted((r["face_id"], r["cell"]) for r in recs)
        self.assertEqual(pairs, sorted([("face-02", "P-03.FW"), ("face-05", "P-03.FW"),
                                        ("face-02", "P-06.FW"), ("face-05", "P-06.FW"), ("face-06", "P-06.FW"),
                                        ("face-05", "P-07.FW"), ("face-06", "P-07.FW")]))
        self.assertEqual((s["ran"], s["ok"], s["failed"]), (7, 7, 0))
        for r in recs:
            self.assertEqual((r["kind"], r["status"]), ("final", "ok"))
            self.assertEqual(set(r["views"]), set(VIEWS))
            for v in VIEWS:
                self.assertEqual(r["views"][v]["attempts"], 1)
                for k in manifest.FILE_KINDS:
                    self.assertTrue(manifest.file_path(r, k, self.env.root, v).is_file())
        skipped = {(x["face_id"], x["cell"]): x["reason"] for x in s["skipped"]}
        self.assertEqual(skipped[("face-06", "P-03.FW")], "does_not_fit")
        self.assertEqual(skipped[("face-02", "P-07.FW")], "does_not_fit")
        self.assertNotIn("face-09", {r["face_id"] for r in recs})   # 승인 안 된 얼굴
        self.assertEqual(len(image_files(self.env.root)), 7 * 2 * 3)  # 짝 x 장면 x 파일 종류

    def test_rerun_skips_ok_pairs_and_makes_no_duplicates(self):
        self.env.freeze("P-03.FW", "P-06.FW")
        first = self.env.batch()
        before = (paths.manifest_path(self.env.root).read_bytes(), image_files(self.env.root))
        again = self.env.batch()
        self.assertEqual((again["ran"], again["records"]), (0, []))
        self.assertEqual(sum(1 for x in again["skipped"] if x["reason"] == "done"), first["ok"])
        self.assertEqual((paths.manifest_path(self.env.root).read_bytes(), image_files(self.env.root)), before)
        # 중간에 멈춘 것처럼 기록 하나를 지우면 그 짝만 다시 만든다
        doc = manifest.load(self.env.root)
        gone = doc["records"].pop(0)
        manifest.save(doc, self.env.root)
        third = self.env.batch()
        self.assertEqual(third["ran"], 1)
        keys = [(r["face_id"], r["cell"], r["cell_version"]) for r in self.env.records()]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertIn((gone["face_id"], gone["cell"], gone["cell_version"]), keys)

    def test_region_out_of_bounds_in_profile_only_skips_that_change(self):
        # face-06 의 측면에서 콧대 점들을 한 점으로 모은다 (FICTIONAL): P-06 측면 부위가 너무 작아진다
        lm = PROFILE_LM.copy()
        for idx in VCS["P-06"]["profile_region"]["indices"]:
            lm[idx] = lm[VCS["P-06"]["profile_region"]["indices"][0]]
        write_face_input(self.env.root, "face-06", "profile", lm, 99)
        self.env.freeze("P-06.FW", "P-07.FW")
        s = self.env.batch()
        skipped = [x for x in s["skipped"] if x["face_id"] == "face-06"]
        self.assertEqual(skipped, [{"face_id": "face-06", "cell": "P-06.FW", "version": 1,
                                    "reason": "region_out_of_bounds", "views": ["profile"]}])
        self.assertIn(("face-06", "P-07.FW"), {(r["face_id"], r["cell"]) for r in self.env.records()})

    def test_missing_profile_face_input_skips_the_face(self):
        shutil.rmtree(paths.face_input_dir("face-02", "profile", self.env.root))
        self.env.freeze("P-03.FW")
        s = self.env.batch()
        self.assertEqual({r["face_id"] for r in self.env.records()}, {"face-05"})
        self.assertIn({"face_id": "face-02", "cell": "P-03.FW", "version": 1, "reason": "no_face_input"},
                      s["skipped"])


# ---------------- AC-A10: 새 버전 ----------------
class VersionTest(EnvCase):
    def test_ac_a10_changing_either_prompt_of_frozen_cell_makes_next_version(self):
        self.env.freeze("P-03.FW")
        self.env.batch(["P-03.FW"])
        old = self.env.records()
        # 측면 프롬프트만 바꿔도 다음 버전 (정면 프롬프트는 그대로 옮겨진다)
        new = cells.change_prompt("P-03.FW", "FICTIONAL profile edit prompt v2", view="profile",
                                  path=self.env.cells_path)
        self.assertEqual((new["version"], new["frozen"], new["edit_prompt"], new["profile_edit_prompt"]),
                         (2, False, PROMPT_F, "FICTIONAL profile edit prompt v2"))
        v1 = cells.find_version(cells.load_cells(self.env.cells_path), "P-03.FW", 1)
        self.assertEqual((v1["frozen"], v1["profile_edit_prompt"]), (True, PROMPT_P))
        # 정면 프롬프트를 바꿔도 (고정 전 v2 이므로) 같은 버전에서 고친다
        e = cells.change_prompt("P-03.FW", "FICTIONAL front edit prompt v2", path=self.env.cells_path)
        self.assertEqual(e["version"], 2)
        self.env.freeze("P-03.FW")
        # 고정된 v2 의 정면 프롬프트를 바꾸면 v3
        e3 = cells.change_prompt("P-03.FW", "FICTIONAL front edit prompt v3", view="front", path=self.env.cells_path)
        self.assertEqual(e3["version"], 3)
        cells.change_prompt("P-03.FW", "FICTIONAL front edit prompt v2", view="front", path=self.env.cells_path)
        self.env.freeze("P-03.FW")
        self.env.batch(["P-03.FW"])
        recs = self.env.records()
        for r in recs:
            if r["id"] in {x["id"] for x in old}:
                self.assertEqual((r["cell_version"], r["views"]["profile"]["edit_prompt"]), (1, PROMPT_P))
            else:
                self.assertEqual(r["cell_version"], 3)
                self.assertEqual(r["views"]["profile"]["edit_prompt"], "FICTIONAL profile edit prompt v2")
        self.assertEqual(len([r for r in recs if r["cell_version"] == 1]), len(old))
        self.assertEqual(len(recs), 2 * len(old))

    def test_change_prompt_bad_view_changes_nothing(self):
        before = self.env.cells_path.read_bytes()
        with self.assertRaises(ValueError):
            cells.change_prompt("P-03.FW", "FICTIONAL x", view="side", path=self.env.cells_path)
        self.assertEqual(self.env.cells_path.read_bytes(), before)


# ---------------- AC-A11, AC-A12: 장면별 시드, 재시도, 실패 ----------------
class SeedAndFailureTest(EnvCase):
    def test_ac_a11_each_view_has_its_own_seed(self):
        self.env.tune(["P-03.FW"])
        r = self.env.records()[0]
        self.assertEqual(r["views"]["front"]["seed"], BASE_SEED)
        self.assertEqual(r["views"]["profile"]["seed"], PROFILE_SEED)
        self.assertEqual(r["views"]["front"]["notes"]["seed"], BASE_SEED)       # 방법이 받은 시드
        self.assertEqual(r["views"]["profile"]["notes"]["seed"], PROFILE_SEED)

    def test_ac_a11_profile_drift_retries_only_profile_with_next_seed(self):
        # 측면 첫 시드에서만 드리프트: 측면을 한 번 더 (다음 시드), 정면은 딱 한 번
        self.env.tune(["P-03.FDVS"])
        r = self.env.records()[0]
        front, prof = r["views"]["front"], r["views"]["profile"]
        self.assertEqual(r["status"], "ok")
        self.assertEqual((front["attempts"], front["seed"], front["notes"]["calls"]), (1, BASE_SEED, 1))
        self.assertEqual((prof["attempts"], prof["seed"], prof["notes"]["calls"]), (2, PROFILE_SEED + 1, 3))
        self.assertEqual(prof["notes"]["view"], "profile")
        self.assertEqual(front["notes"]["view"], "front")
        self.assertEqual(front["drift_outside_mean"], 0.0)

    def test_ac_a12_profile_failure_fails_the_pair_and_keeps_no_file(self):
        self.env.tune(["P-03.FDV"])
        r = self.env.records()[0]
        self.assertEqual((r["status"], r["reason"], r["detail"]), ("failed", "drift", "profile:drift"))
        self.assertTrue(r["message"].startswith("profile"))
        self.assertEqual(manifest.failed_view(r), "profile")
        self.assertEqual(manifest.view_status(r, "front"), "ok")
        self.assertEqual(manifest.view_status(r, "profile"), "failed")
        self.assertEqual(r["views"]["front"]["attempts"], 1)                     # 정면은 다시 하지 않았다
        self.assertEqual(r["views"]["profile"]["attempts"], 2)                   # 측면만 한 번 더
        self.assertEqual(r["views"]["profile"]["seed"], PROFILE_SEED + 1)
        self.assertGreater(r["views"]["profile"]["drift_outside_mean"], 0.01)
        self.assert_no_files(r)

    def test_ac_a12_profile_exception_fails_the_pair(self):
        self.env.tune(["P-03.FRAISE"])
        r = self.env.records()[0]
        self.assertEqual((r["status"], r["reason"], r["detail"]), ("failed", "error", "profile:exception"))
        self.assertIn("RuntimeError", r["message"])
        self.assert_no_files(r)

    def test_ac_a12_front_failure_does_not_run_profile(self):
        def drift_front(result, geometry, entry):   # 바깥 고리: 모든 장면에서 드리프트
            out = result.copy()
            out[geometry.outside] ^= 1
            return out
        self.env.tune(["P-03.FW"], post_composite=drift_front)
        r = self.env.records()[0]
        self.assertEqual((r["status"], r["reason"], r["detail"]), ("failed", "drift", "front:drift"))
        self.assertEqual((r["views"]["front"]["attempts"], r["views"]["profile"]["attempts"]), (2, 0))
        self.assertEqual(r["views"]["profile"]["edit_prompt"], PROMPT_P)
        self.assertEqual(manifest.view_status(r, "profile"), "not_run")
        self.assert_no_files(r)

    def test_unseeded_method_gets_no_retry_in_either_view(self):
        self.env.tune(["P-03.FNS", "P-03.FDVNS"])
        recs = {r["method"]: r for r in self.env.records()}
        ok = recs["FNS"]
        self.assertEqual(ok["status"], "ok")
        for v in VIEWS:
            self.assertEqual((ok["views"][v]["seed"], ok["views"][v]["attempts"]), (None, 1))
        bad = recs["FDVNS"]
        self.assertEqual((bad["status"], bad["detail"]), ("failed", "profile:drift"))
        self.assertEqual((bad["views"]["profile"]["seed"], bad["views"]["profile"]["attempts"]), (None, 1))


# ---------------- 라벨, id ----------------
class LabelsAndIdsTest(EnvCase):
    def test_every_saved_illustration_and_original_has_label_strip_in_both_views(self):
        self.env.tune(["P-03.FW", "P-06.FW"])
        font = labels.load_font()
        strips = {k: labels.make_strip(1024, labels.label_lines(k, STRINGS), font=font)
                  for k in ("result", "original", "overlay")}
        recs = self.env.records()
        self.assertEqual(len(recs), 2)
        for r in recs:
            for v in VIEWS:
                fi = face_input.load_face_input(r["face_id"], self.env.root, view=v)
                ill = read_png(manifest.file_path(r, "illustration", self.env.root, v))
                orig = read_png(manifest.file_path(r, "original", self.env.root, v))
                over = read_png(manifest.file_path(r, "overlay", self.env.root, v))
                self.assertEqual(ill.shape, (1024 + labels.STRIP_H, 1024, 3))
                self.assertTrue(np.array_equal(ill[1024:], strips["result"]), (r["id"], v))
                self.assertTrue(np.array_equal(orig[1024:], strips["original"]), (r["id"], v))
                self.assertTrue(np.array_equal(over[1024:], strips["overlay"]), (r["id"], v))
                self.assertTrue(np.array_equal(orig[:1024], fi["image"]))
                self.assertFalse(np.array_equal(ill[:1024], fi["image"]))
                # 파일은 <종류>/<장면>/<id>.png
                self.assertEqual(r["views"][v]["files"]["illustration"], "illustrations/%s/%s.png" % (v, r["id"]))

    def test_ac_a15_ids_hide_method_version_seed_and_view_across_200_ids(self):
        doc = manifest.empty_doc()
        methods = list(METHODS)
        for i in range(200):
            m = methods[i % len(methods)]
            views = {"front": {"seed": BASE_SEED}, "profile": {"seed": PROFILE_SEED}}
            r = manifest.make_record(doc, face_id="face-%03d" % i, visible_change="P-03", method=m, cell="P-03." + m,
                                     cell_version=1 + i % 3, kind=manifest.KINDS[i % 2], status="ok", views=views)
            manifest.put(doc, r)
        ids = [r["id"] for r in doc["records"]]
        self.assertEqual(len(ids), 200)
        self.assertEqual(len(set(ids)), 200)
        for r in doc["records"]:
            self.assertRegex(r["id"], r"^[0-9a-f]{16}$")
            for secret in (r["method"].lower(), "v%d" % r["cell_version"], str(BASE_SEED), str(PROFILE_SEED),
                           "front", "profile"):
                self.assertNotIn(secret, r["id"])
        # 러너가 만든 기록도 같다
        self.env.tune(["P-03.FW"])
        r = self.env.records()[0]
        self.assertRegex(r["id"], r"^[0-9a-f]{16}$")


# ---------------- manifest 형식 ----------------
class ManifestV2Test(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t5-man-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_version_1_manifest_is_rejected_clearly(self):
        paths.manifest_path(self.tmp).write_text(json.dumps({"format_version": 1, "records": []}))
        with self.assertRaises(manifest.ManifestFormatError) as cm:
            manifest.load(self.tmp)
        self.assertIn("format_version 1", str(cm.exception))
        self.assertIn("aside", str(cm.exception))

    def test_tuning_records_are_appended_final_records_replaced(self):
        doc = manifest.load(self.tmp)
        self.assertEqual(doc, {"format_version": 2, "records": []})
        kw = dict(face_id="face-05", visible_change="P-03", method="FW", cell="P-03.FW", cell_version=1)
        t1 = manifest.make_record(doc, kind="tuning", status="ok", **kw)
        t2 = manifest.make_record(doc, kind="tuning", status="ok", **kw)
        self.assertIsNone(manifest.put(doc, t1))
        self.assertIsNone(manifest.put(doc, t2))
        f1 = manifest.make_record(doc, kind="final", status="failed", reason="error", detail="front:exception", **kw)
        f2 = manifest.make_record(doc, kind="final", status="ok", **kw)
        self.assertIsNone(manifest.put(doc, f1))
        self.assertIs(manifest.put(doc, f2), f1)
        self.assertEqual([r["id"] for r in doc["records"]], [t1["id"], t2["id"], f2["id"]])
        self.assertIs(manifest.find_pair(doc, "face-05", "P-03", "FW", 1, "final"), f2)
        self.assertIs(manifest.find_pair(doc, "face-05", "P-03", "FW", 1, "tuning"), t2)
        for bad in ("rated", "practice"):
            with self.assertRaises(ValueError):
                manifest.make_record(doc, kind=bad, status="ok", views={}, **kw)
        with self.assertRaises(TypeError):
            manifest.make_record(doc, kind="final", status="ok", views={"front": {"colour": 1}}, **kw)


# ---------------- 명령 ----------------
class CommandTest(EnvCase):
    def setUp(self):
        super().setUp()
        self.env.reg_path.write_text(json.dumps(self.env.reg_doc, indent=1), encoding="utf-8")

    def run_cmd(self, *argv, stdin=None):
        return self.env.cmd(*argv, "--registry", str(self.env.reg_path), stdin=stdin) if argv[0] != "freeze" \
            else self.env.cmd(*argv, stdin=stdin)

    def test_help_lists_tune_and_not_practice(self):
        py = sys.executable
        r = subprocess.run([py, "-m", "simulator", "tune", "--help"], cwd=str(SIM_DIR), capture_output=True,
                           text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--data-root", r.stdout)
        r = subprocess.run([py, "-m", "simulator", "--help"], cwd=str(SIM_DIR), capture_output=True, text=True,
                           timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"(?m)^    tune ")
        self.assertNotRegex(r.stdout, r"(?m)^    practice\b")   # 연습 명령은 없어졌다
        self.assertNotIn("practice", commands.COMMANDS)
        r = subprocess.run([py, "-m", "simulator", "practice", "--help"], cwd=str(SIM_DIR), capture_output=True,
                           text=True, timeout=120)
        self.assertNotEqual(r.returncode, 0)

    def test_tune_freeze_batch_print_per_view_results(self):
        rc, out, err = self.run_cmd("tune", "P-03.FW")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("tuning face: face-05", out)
        self.assertIn("tuning face-05 P-03.FW v1: ok", out)
        self.assertRegex(out, r"(?m)^  front +ok +seed %d, attempts 1" % BASE_SEED)
        self.assertRegex(out, r"(?m)^  profile +ok +seed %d, attempts 1" % PROFILE_SEED)
        # 고정: 두 프롬프트와 이 버전의 조율 기록(장면별)을 보여 주고, 셀 id 를 쳐야 고정한다
        rc, out, err = self.run_cmd("freeze", "P-03.FW", stdin=io.StringIO("P-03.FW\n"))
        self.assertEqual(rc, 0, out + err)
        self.assertIn(PROMPT_F, out)
        self.assertIn(PROMPT_P, out)
        self.assertRegex(out, r"front +ok +seed %d" % BASE_SEED)
        self.assertRegex(out, r"profile +ok +seed %d" % PROFILE_SEED)
        self.assertIn("frozen P-03.FW version 1 on", out)
        e = cells.current(cells.load_cells(self.env.cells_path), "P-03.FW")
        self.assertTrue(e["frozen"])
        self.assertRegex(e["frozen_at"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual((e["edit_prompt"], e["profile_edit_prompt"]), (PROMPT_F, PROMPT_P))
        # tune 은 이제 이 셀을 거절한다
        rc, out, err = self.run_cmd("tune", "P-03.FW")
        self.assertEqual(rc, 2)
        self.assertIn("error.E_FROZEN_CELL", err)
        rc, out, err = self.run_cmd("batch", "P-03.FW")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("final face-02 P-03.FW v1: ok", out)
        self.assertIn("final face-05 P-03.FW v1: ok", out)
        self.assertEqual(len(re.findall(r"(?m)^  front +ok", out)), 2)
        self.assertEqual(len(re.findall(r"(?m)^  profile +ok", out)), 2)

    def test_freeze_refuses_dropped_cell(self):
        before = self.env.cells_path.read_bytes()
        rc, out, err = self.run_cmd("freeze", "P-03.FDROP", stdin=io.StringIO("P-03.FDROP\n"))
        self.assertEqual(rc, 2)
        self.assertIn("error.E_DROPPED_CELL", err)
        self.assertEqual(self.env.cells_path.read_bytes(), before)

    def test_failed_view_is_named_in_output(self):
        rc, out, err = self.run_cmd("tune", "P-03.FDV")
        self.assertEqual(rc, 1)
        self.assertIn("tuning face-05 P-03.FDV v1: failed (drift)", out)
        self.assertRegex(out, r"(?m)^  profile +failed +seed %d, attempts 2.*\[profile:drift\]" % (PROFILE_SEED + 1))

    def test_old_manifest_stops_batch(self):
        paths.manifest_path(self.env.root).write_text(json.dumps({"format_version": 1, "records": []}))
        self.env.freeze("P-03.FW")
        rc, out, err = self.run_cmd("batch")
        self.assertEqual(rc, 2)
        self.assertIn("format_version 1", err)


if __name__ == "__main__":
    unittest.main()

"""T7 테스트: 셀(고정, 새 버전), 예시 그림 기록(manifest), 러너(일괄 실행). 두 장면 판 (simulator v2, T5).

모든 이미지, 랜드마크, 등록부, 설정은 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
모델을 읽지 않는다. 방법은 테스트 대역(fake)만 쓰고, 설정과 데이터는 임시 폴더에만 쓴다.
진짜 sim/cells.json, sim/methods.json, sim/data/ 는 읽기만 하거나 건드리지 않는다.
"""
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, SIM_DIR, copy_config_dir, synthetic_image

import numpy as np
from PIL import Image

from simulator import cells, compose, config, face_input, fixture, labels, manifest, paths, regions, registry, runner
from simulator.methods import base

VCS = config.load_visible_changes()
STRINGS = config.load_strings()
TEST_BASE_SEED = 987654321   # 큰 시드: 무작위 id 에 우연히 들어갈 일이 없다
SETTINGS = config.load_settings()
PROFILE_SEED = TEST_BASE_SEED + SETTINGS["profile_seed_offset"]   # 측면 시드
VIEWS = ("front", "profile")
PROFILE_LM = fixture.fixture_profile_landmarks(VCS)   # 가상 측면 랜드마크 (FICTIONAL): 측면 부위가 범위 안

# ---------------- 저장소 안에 아무것도 쓰지 않는지 보기 ----------------
def repo_snapshot():
    """sim/ 아래 파일 목록과 수정 시각 (모델 폴더와 __pycache__ 는 뺀다)."""
    snap = {}
    for dirpath, dirnames, filenames in os.walk(SIM_DIR):
        dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "models")]
        for f in filenames:
            p = os.path.join(dirpath, f)
            snap[p] = os.stat(p).st_mtime_ns
    return snap


SNAPSHOT = {}


def setUpModule():
    SNAPSHOT.update(repo_snapshot())


def tearDownModule():
    if "tmp" in TEMPLATE:
        shutil.rmtree(TEMPLATE["tmp"], ignore_errors=True)
    after = repo_snapshot()
    if after != SNAPSHOT:
        changed = sorted(set(after.items()) ^ set(SNAPSHOT.items()))
        raise AssertionError("test_runner wrote inside sim/: %s" % changed[:5])


# ---------------- 가상 설정: fake 방법과 셀 ----------------
FAKE_BASE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake", "process": "in_process",
    "model_folder": None, "working_size": 256, "steps": None, "guidance": None, "quantization": None,
    "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": None, "settings_source": FICTIONAL,
}
WORKER_BASE = dict(FAKE_BASE, process="worker", model_folder="fake-none")
FAKE_METHODS = {
    "FW": dict(FAKE_BASE, runner="simulator.methods.fake:FakeWholeChange"),
    "FW2": dict(FAKE_BASE, runner="simulator.methods.fake:FakeCounting", working_size=128),
    "FDRIFT": dict(FAKE_BASE, runner="simulator.methods.fake:FakeCounting", test_post_composite_drift=40),
    "FDRIFTNS": dict(FAKE_BASE, runner="simulator.methods.fake:FakeCounting", test_post_composite_drift=40,
                     seeded=False, deterministic=True),
    "FRAISE": dict(FAKE_BASE, runner="simulator.methods.fake:FakeRaise", fake_fail_calls=[1]),
    "FOFF": dict(FAKE_BASE, runner="simulator.methods.fake:FakeWholeChange", run_locally=False),
    # 짝마다 두 번 부른다 (정면, 측면): 세 번째 작업 = 두 번째 짝(face-b)의 정면에서 worker 가 끝난다
    "WEXIT": dict(WORKER_BASE, runner="simulator.methods.fake:FakeExit", fake_fail_calls=[3], fake_exit_code=7),
    "WWHOLE": dict(WORKER_BASE, runner="simulator.methods.fake:FakeWholeChange"),
}
CELL_PLAN = [("P-03", m) for m in FAKE_METHODS] + [("P-06", "FW"), ("P-01", "FW"), ("P-07", "FW")]
PROMPT = "FICTIONAL test edit prompt v1"


def write_config(dst):
    """임시 설정 폴더: 진짜 visible_changes 사본 + fake 방법 + fake 셀 (모두 고정 전) + 큰 시드."""
    copy_config_dir(dst)
    (dst / "methods.json").write_text(json.dumps({"methods": FAKE_METHODS}, indent=1), encoding="utf-8")
    cs = [{"cell": "%s.%s" % (v, m), "visible_change": v, "method": m, "version": 1, "edit_prompt": PROMPT,
           "prompt_source": "FICTIONAL", "frozen": False, "frozen_at": None} for v, m in CELL_PLAN]
    (dst / "cells.json").write_text(json.dumps({"_note": FICTIONAL, "cells": cs}, indent=1), encoding="utf-8")
    s = json.loads((dst / "simulator_config.json").read_text(encoding="utf-8"))
    s["base_seed"] = TEST_BASE_SEED
    (dst / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
    return dst


# ---------------- 가상 얼굴 ----------------
def face_stub_landmarks():
    """가상 랜드마크: s3 stub 위에 입술과 콧대 점을 놓는다 (FICTIONAL). P-03, P-06, P-07 은 범위 안,
    P-01 은 범위 밖(너무 작음)이 된다."""
    lm = sim_support.stub_landmarks().copy()
    lips = VCS["P-03"]["region"]["parts"][0]
    for i, idx in enumerate(lips):
        a = 2 * np.pi * i / len(lips)
        lm[idx] = (512 + 70 * np.cos(a), 680 + 25 * np.sin(a))
    nose = VCS["P-06"]["region"]["indices"]
    for i, idx in enumerate(nose):
        a = 2 * np.pi * i / len(nose)
        lm[idx] = (512 + 28 * np.cos(a), 470 + 75 * np.sin(a))
    return lm


def traits(**confirmed):
    """확인된 특징만 confirmed=true. 나머지는 확인 전."""
    base = {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"}
    return {t: {"value": confirmed.get(t, v), "confirmed": t in confirmed} for t, v in base.items()}


def fictional_face(fid, n, role="rated", status="approved", **confirmed):
    approved = status == "approved"
    # 두 장면 모양 (정면 해시 n, 측면 해시 n + 1000)
    views = {"front": {"file": fid + ".png", "generated_on": None, "face_prompt": FICTIONAL, "follow_ups": [],
                       "image_sha256": "%064x" % n},
             "profile": {"file": fid + "-90.png", "generated_on": None, "face_prompt": FICTIONAL, "follow_ups": [],
                         "image_sha256": "%064x" % (n + 1000), "made_from": fid + ".png"}}
    return {"id": fid, "role": role, "source": "FICTIONAL test", "views": views,
            "owner_checks": {"adult_looking": approved or None, "not_real_person": approved or None},
            "status": status, "note": "", "traits": traits(**confirmed)}


ALL_FITS = dict(eyelid="monolid", nose_bridge="low", jaw="wide", lips="thin")
FACES = [
    fictional_face("face-a", 1, **ALL_FITS),                                   # P-03, P-06 fit
    fictional_face("face-b", 2, lips="thin", nose_bridge="high"),             # P-03 fits, P-06 does not
    fictional_face("face-c", 3, status="rejected", **ALL_FITS),               # 승인 안 됨
    fictional_face("face-d", 4, **ALL_FITS),                                   # 얼굴 입력 없음
    fictional_face("face-e", 5, lips="thin"),                                  # P-03 fits, P-06 확인 전
]
# (연습 얼굴 face-p 는 simulator v2 에서 없어졌다: 등록부에 연습 역할이 없다)
WITH_INPUT = ("face-a", "face-b", "face-c", "face-e")


def write_face_input(root, fid, seed):
    """두 장면의 얼굴 입력 파일을 face_input 모듈과 같은 모양으로 쓴다 (가상 이미지 + stub 랜드마크).
    정면은 face_stub_landmarks, 측면은 fixture 의 가상 측면 랜드마크."""
    for k, (view, lm) in enumerate((("front", face_stub_landmarks()), ("profile", PROFILE_LM))):
        d = paths.face_input_dir(fid, view, root)
        d.mkdir(parents=True, exist_ok=True)
        Image.fromarray(synthetic_image(1024, 1024, seed=seed + 100 * k)).save(d / face_input.IMAGE_FILE,
                                                                               compress_level=1)
        (d / face_input.LANDMARKS_FILE).write_text(
            json.dumps({"count": 478, "size": 1024, "landmarks": np.asarray(lm).tolist()}))
        # meta 의 이미지 해시 = 등록부(FACES)의 그 얼굴, 그 장면 해시 (러너의 해시 검사를 통과하게)
        sha = next(f["views"][view]["image_sha256"] for f in FACES if f["id"] == fid)
        (d / face_input.META_FILE).write_text(json.dumps({"face_id": fid, "view": view, "image_sha256": sha,
                                                          "note": FICTIONAL}))


def low_swap():
    """가짜 swap 읽기: 언제나 0 MB (실제 psutil 값을 쓰지 않는다)."""
    return 0.0


TEMPLATE = {}


def face_inputs_template():
    """가상 얼굴 입력 묶음을 임시 폴더에 한 번 만든다 (tearDownModule 에서 지운다)."""
    if "dir" not in TEMPLATE:
        t = Path(tempfile.mkdtemp(prefix="sim-t7-faces-"))
        (t / "FICTIONAL.txt").write_text(FICTIONAL)
        for i, fid in enumerate(WITH_INPUT):
            write_face_input(t, fid, seed=10 + i)
        TEMPLATE["dir"] = paths.face_inputs_dir(t)
        TEMPLATE["tmp"] = t
    return TEMPLATE["dir"]


class Env:
    """임시 폴더 하나: <tmp>/config (설정 사본), <tmp>/data (데이터 루트)."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t7-"))
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.config_dir = write_config(self.tmp / "config")
        self.cells_path = self.config_dir / "cells.json"
        self.root = self.tmp / "data"
        # 얼굴 입력은 한 번만 만들어 두고 복사한다 (PNG 압축이 느려서)
        shutil.copytree(face_inputs_template(), paths.face_inputs_dir(self.root))
        self.reg = registry.validate_registry({"faces_folder": "sim/data/faces", "faces": FACES})

    def freeze(self, *cell_ids):
        for c in cell_ids:
            cells.freeze(c, path=self.cells_path, today="2026-11-17")

    def kwargs(self, **extra):
        # swap 읽기는 기본으로 낮은 값(0 MB): 이 컴퓨터의 실제 swap 상태와 상관없이 worker 가 시작된다.
        # swap 게이트를 보는 테스트만 높은 값을 따로 넣는다 (extra 가 이 기본값을 덮어쓴다).
        kw = dict(root=self.root, config_dir=self.config_dir, registry_doc=self.reg, allow_fake=True,
                  swap_reader=low_swap)
        kw.update(extra)
        return kw

    def batch(self, cell_ids=None, **extra):
        return runner.run_batch(cell_ids, **self.kwargs(**extra))

    def records(self, **where):
        return manifest.query(manifest.load(self.root), **where)

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def read_png(path):
    return np.asarray(Image.open(path).convert("RGB"))


def geometry_for(vc_id, fid, root, view="front"):
    fi = face_input.load_face_input(fid, root, view=view)
    return fi, base.view_geometry(fi, VCS[vc_id], dict(SETTINGS, D_frac_of_W=0.05))


def image_files(folder):
    """그림 폴더 아래 모든 png (장면 폴더 포함), 폴더 기준 상대 경로."""
    return sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*.png")) if Path(folder).exists() else []


# ---------------- 셀 ----------------
class CellsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t7-cells-"))
        self.cfg = write_config(self.tmp / "config")
        self.path = self.cfg / "cells.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_freeze_records_date_and_keeps_version(self):
        e = cells.freeze("P-03.FW", path=self.path, today="2026-11-17")
        self.assertTrue(e["frozen"])
        self.assertEqual(e["frozen_at"], "2026-11-17")
        self.assertEqual(e["version"], 1)
        cur = cells.current(cells.load_cells(self.path), "P-03.FW")
        self.assertEqual((cur["frozen"], cur["frozen_at"], cur["version"]), (True, "2026-11-17", 1))
        # 다시 고정해도 처음 날짜를 지킨다
        cells.freeze("P-03.FW", path=self.path, today="2030-01-01")
        self.assertEqual(cells.current(cells.load_cells(self.path), "P-03.FW")["frozen_at"], "2026-11-17")

    def test_changing_frozen_prompt_adds_next_version(self):
        cells.freeze("P-03.FW", path=self.path, today="2026-11-17")
        new = cells.change_prompt("P-03.FW", "FICTIONAL prompt v2", path=self.path)
        self.assertEqual((new["version"], new["frozen"], new["frozen_at"]), (2, False, None))
        all_cells = cells.load_cells(self.path)
        old = cells.find_version(all_cells, "P-03.FW", 1)
        self.assertEqual((old["edit_prompt"], old["frozen"], old["frozen_at"]), (PROMPT, True, "2026-11-17"))
        self.assertEqual(cells.current(all_cells, "P-03.FW")["version"], 2)
        self.assertEqual([c["version"] for c in cells.versions_of(all_cells, "P-03.FW")], [1, 2])

    def test_changing_unfrozen_prompt_edits_in_place(self):
        e = cells.change_prompt("P-03.FW", "FICTIONAL tuned prompt", path=self.path)
        self.assertEqual(e["version"], 1)
        self.assertEqual(len(cells.versions_of(cells.load_cells(self.path), "P-03.FW")), 1)
        self.assertEqual(cells.current(cells.load_cells(self.path), "P-03.FW")["edit_prompt"],
                         "FICTIONAL tuned prompt")

    def test_bad_change_leaves_file_unchanged(self):
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            cells.change_prompt("P-03.FW", "  ", path=self.path)
        with self.assertRaises(KeyError):
            cells.freeze("P-99.FW", path=self.path)
        self.assertEqual(self.path.read_bytes(), before)

    def test_real_cells_file_is_readable(self):
        cur = cells.current_cells(cells.load_cells())
        self.assertEqual(len(cur), 32)  # FLUX2K9 셀 5개 추가 (2026-11-20), LoRA 셀 4개 추가


# ---------------- 일괄 실행: 한 번 돌리고 여러 가지를 본다 ----------------
class BatchOnceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = Env()
        cls.env.freeze("P-03.FW", "P-06.FW", "P-01.FW", "P-03.FW2")
        cls.summary = cls.env.batch()
        cls.doc = manifest.load(cls.env.root)
        cls.ok = [r for r in cls.doc["records"] if r["status"] == "ok"]

    @classmethod
    def tearDownClass(cls):
        cls.env.close()

    def test_ac_a5_only_fitting_approved_rated_faces_one_per_pair(self):
        pairs = sorted((r["face_id"], r["cell"]) for r in self.doc["records"])
        expected = sorted([("face-a", "P-03.FW"), ("face-a", "P-06.FW"), ("face-b", "P-03.FW"),
                           ("face-e", "P-03.FW"), ("face-a", "P-03.FW2"), ("face-b", "P-03.FW2"),
                           ("face-e", "P-03.FW2")])
        self.assertEqual(pairs, expected)                      # 하나의 짝에 기록 하나
        self.assertEqual(len(self.ok), len(expected))
        self.assertTrue(all(r["kind"] == "final" for r in self.doc["records"]))
        faces = {r["face_id"] for r in self.doc["records"]}
        self.assertNotIn("face-p", faces)                      # 연습 얼굴은 절대 아님
        self.assertNotIn("face-c", faces)                      # 승인 안 된 얼굴
        skipped = {(s["face_id"], s["cell"]): s["reason"] for s in self.summary["skipped"]}
        self.assertEqual(skipped[("face-b", "P-06.FW")], "does_not_fit")
        self.assertEqual(skipped[("face-e", "P-06.FW")], "unconfirmed")
        self.assertEqual(skipped[("face-d", "P-03.FW")], "no_face_input")
        self.assertEqual(skipped[("face-a", "P-01.FW")], "region_out_of_bounds")
        self.assertEqual(skipped[(None, "P-07.FW")], "unfrozen")   # 고정 전 셀은 돌리지 않는다
        self.assertEqual((self.summary["ran"], self.summary["ok"], self.summary["failed"]), (7, 7, 0))

    def test_ac_a9_whole_image_fake_unchanged_beyond_dilated_region(self):
        for r in self.ok:
            for view in VIEWS:   # 두 장면 모두
                fi, geo = geometry_for(r["visible_change"], r["face_id"], self.env.root, view)
                ill = read_png(manifest.file_path(r, "illustration", self.env.root, view))[:1024]
                self.assertTrue(np.array_equal(ill[geo.outside], fi["image"][geo.outside]), (r["id"], view))
                self.assertGreater(r["views"][view]["change_inside_mean"], 10)    # 부위 안은 바뀌었다
                self.assertEqual(r["views"][view]["drift_outside_mean"], 0.0)

    def test_ac_a10_label_strips_and_same_size(self):
        font = labels.load_font()
        strips = {k: labels.make_strip(1024, labels.label_lines(k, STRINGS), font=font)
                  for k in ("result", "original", "overlay")}
        for r in self.ok:
            for view in VIEWS:   # 두 장면 모두
                fi = face_input.load_face_input(r["face_id"], self.env.root, view=view)
                ill = read_png(manifest.file_path(r, "illustration", self.env.root, view))
                orig = read_png(manifest.file_path(r, "original", self.env.root, view))
                over = read_png(manifest.file_path(r, "overlay", self.env.root, view))
                self.assertEqual(ill.shape, (1024 + labels.STRIP_H, 1024, 3))
                self.assertEqual(orig.shape, ill.shape)
                self.assertEqual(over.shape, ill.shape)
                self.assertTrue(np.array_equal(ill[1024:], strips["result"]))
                self.assertTrue(np.array_equal(orig[1024:], strips["original"]))
                self.assertTrue(np.array_equal(over[1024:], strips["overlay"]))
                self.assertTrue(np.array_equal(orig[:1024], fi["image"]))   # 원본은 그대로
                self.assertFalse(np.array_equal(over[:1024], fi["image"]))  # 윤곽선이 그려졌다

    def test_ac_a13_rerun_skips_ok_pairs(self):
        before = (paths.manifest_path(self.env.root).read_bytes(),
                  image_files(paths.illustrations_dir(self.env.root)))
        s = self.env.batch()
        self.assertEqual((s["ran"], s["records"]), (0, []))
        self.assertEqual(sum(1 for x in s["skipped"] if x["reason"] == "done"), 7)
        after = (paths.manifest_path(self.env.root).read_bytes(),
                 image_files(paths.illustrations_dir(self.env.root)))
        self.assertEqual(before, after)

    def test_ac_a13_two_methods_each_prepared_once_and_grouped(self):
        for mid, n in (("FW", 4), ("FW2", 3)):
            info = self.summary["methods"][mid]
            self.assertEqual((info["starts"], info["pairs"]), (1, n))
            notes = [r["views"][v]["notes"] for r in self.doc["records"] if r["method"] == mid for v in VIEWS]
            self.assertEqual({x["prepare_calls"] for x in notes}, {1})
            # 짝마다 두 번 (정면, 측면) 불렸다: 같은 준비된 객체
            self.assertEqual(sorted(x["calls"] for x in notes), list(range(1, 2 * n + 1)))
        order = [r["method"] for r in self.doc["records"]]
        self.assertEqual(order, sorted(order, key=["FW", "FW2"].index))   # 방법별로 묶여 있다

    def test_ac_a14_ids_are_method_blind(self):
        ids = [r["id"] for r in self.doc["records"]]
        self.assertEqual(len(set(ids)), len(ids))
        for r in self.doc["records"]:
            self.assertRegex(r["id"], r"^[0-9a-f]{16}$")
            for secret in (r["method"], r["cell"], str(r["views"]["front"]["seed"]),
                           str(r["views"]["profile"]["seed"]), "v%d" % r["cell_version"], "front", "profile"):
                self.assertNotIn(secret.lower(), r["id"])
            for v in VIEWS:
                for k in manifest.FILE_KINDS:   # 파일 이름은 id 만
                    self.assertEqual(Path(r["views"][v]["files"][k]).name, r["id"] + ".png")
        # 장면마다 자기 시드: 정면 base_seed, 측면 base_seed + profile_seed_offset
        self.assertEqual({r["views"]["front"]["seed"] for r in self.doc["records"]}, {TEST_BASE_SEED})
        self.assertEqual({r["views"]["profile"]["seed"] for r in self.doc["records"]}, {PROFILE_SEED})

    def test_every_record_has_all_fields_and_files_stay_under_root(self):
        spec_fields = {"id", "face_id", "visible_change", "method", "cell_version", "kind", "status",
                       "reason", "created_at", "views"}
        view_fields = {"seed", "change_inside_mean", "drift_outside_mean", "gen_seconds", "peak_rss_mb",
                       "gpu_mem_peak_mb", "files"}
        root = self.env.root.resolve()
        for r in self.doc["records"]:
            self.assertEqual(set(r), set(manifest.RECORD_FIELDS))
            self.assertTrue(spec_fields <= set(r))
            self.assertIsNone(r["reason"])
            self.assertEqual(set(r["views"]), set(VIEWS))
            for v in VIEWS:
                vr = r["views"][v]
                self.assertEqual(set(vr), set(manifest.VIEW_FIELDS))
                self.assertTrue(view_fields <= set(vr))
                self.assertIsInstance(vr["gen_seconds"], float)
                self.assertEqual(vr["attempts"], 1)
                for k in manifest.FILE_KINDS:
                    p = manifest.file_path(r, k, self.env.root, v).resolve()
                    self.assertTrue(p.is_file())
                    self.assertTrue(str(p).startswith(str(root) + os.sep))
        # 데이터 루트에 남은 그림 파일 = ok 기록의 파일뿐 (장면마다 한 장)
        for folder in (paths.illustrations_dir(self.env.root), paths.originals_dir(self.env.root),
                       paths.overlays_dir(self.env.root)):
            self.assertEqual(image_files(folder), sorted("%s/%s.png" % (v, r["id"]) for r in self.ok for v in VIEWS))
        self.assertFalse((self.env.root / ".worker_tmp").exists())


# ---------------- 고정 전 셀, 연습 실행, 새 버전 ----------------
class EnvCase(unittest.TestCase):
    def setUp(self):
        self.env = Env()

    def tearDown(self):
        self.env.close()


class FreezeAndPracticeTest(EnvCase):
    def test_ac_a6_batch_refuses_unfrozen_cell_practice_runs_it(self):
        # 일괄 실행이 고정 전 셀을 거절하는 부분만 남긴다 (연습 실행은 없어졌다; 조율 tune 은 T5)
        with self.assertRaises(runner.UnfrozenCellError) as cm:
            self.env.batch(["P-03.FW"])
        self.assertEqual(cm.exception.error_key, "error.E_UNFROZEN_CELL")
        self.assertIn("P-03.FW", str(cm.exception))
        for lang in ("ko", "en"):
            self.assertTrue(STRINGS[lang].get(cm.exception.error_key))
        self.assertFalse(paths.manifest_path(self.env.root).exists())   # 아무것도 만들지 않았다

    def test_unknown_cell_is_refused(self):
        with self.assertRaises(runner.UnknownCellError):
            self.env.batch(["P-03.NOPE"])

    def test_ac_a7_new_version_keeps_old_records(self):
        self.env.freeze("P-03.FW")
        self.env.batch(["P-03.FW"])
        old_ids = {r["id"] for r in self.env.records()}
        cells.change_prompt("P-03.FW", "FICTIONAL prompt v2", path=self.env.cells_path)
        # 새 버전은 고정 전: 고르면 거절, 안 고르면 건너뜀
        with self.assertRaises(runner.UnfrozenCellError):
            self.env.batch(["P-03.FW"])
        s = self.env.batch()
        self.assertEqual(s["ran"], 0)
        self.env.freeze("P-03.FW")
        self.env.batch(["P-03.FW"])
        recs = self.env.records()
        self.assertEqual(len(recs), 6)
        for r in recs:
            if r["id"] in old_ids:
                self.assertEqual((r["cell_version"], r["views"]["front"]["edit_prompt"]), (1, PROMPT))
            else:
                self.assertEqual((r["cell_version"], r["views"]["front"]["edit_prompt"]), (2, "FICTIONAL prompt v2"))
        self.assertEqual(len([r for r in recs if r["cell_version"] == 1]), 3)

    def test_run_locally_false_is_skipped(self):
        self.env.freeze("P-03.FOFF")
        s = self.env.batch(["P-03.FOFF"])
        self.assertEqual(s["ran"], 0)
        self.assertEqual([x["reason"] for x in s["skipped"]], ["not_run_locally"])
        self.assertEqual(self.env.records(), [])


# ---------------- 드리프트, 오류 ----------------
class DriftAndErrorTest(EnvCase):
    def assert_no_showable_image(self, r):
        for v in VIEWS:
            self.assertEqual(r["views"][v]["files"], {"illustration": None, "original": None, "overlay": None})
        self.assertEqual(image_files(paths.illustrations_dir(self.env.root)), [])

    def test_ac_a11_injected_drift_seeded_retries_once(self):
        self.env.freeze("P-03.FDRIFT")
        self.env.batch(["P-03.FDRIFT"])
        recs = self.env.records()
        self.assertEqual(len(recs), 3)
        for i, r in enumerate(recs):
            # 이 fake 는 모든 장면에서 드리프트한다: 정면이 두 번 실패하면 측면은 부르지 않는다
            front = r["views"]["front"]
            self.assertEqual((r["status"], r["reason"]), ("failed", "drift"))
            self.assertEqual(front["attempts"], 2)                     # 많아야 두 번
            self.assertEqual(front["notes"]["calls"], 2 * (i + 1))    # 짝마다 두 번 불렸다 (같은 객체)
            self.assertEqual(front["seed"], TEST_BASE_SEED + 1)       # 다시 할 때는 다음 시드
            self.assertEqual(front["notes"]["seed"], TEST_BASE_SEED + 1)
            self.assertGreater(front["drift_outside_mean"], 0.01)
            self.assertEqual(r["views"]["profile"]["attempts"], 0)
            self.assert_no_showable_image(r)

    def test_ac_a11_unseeded_method_gets_no_retry(self):
        self.env.freeze("P-03.FDRIFTNS")
        self.env.batch(["P-03.FDRIFTNS"])
        recs = self.env.records()
        self.assertEqual([r["views"]["front"]["attempts"] for r in recs], [1, 1, 1])
        self.assertEqual([r["views"]["front"]["notes"]["calls"] for r in recs], [1, 2, 3])
        for r in recs:
            self.assertEqual((r["status"], r["reason"], r["views"]["front"]["seed"]), ("failed", "drift", None))
            self.assert_no_showable_image(r)

    def test_injected_hook_parameter(self):
        # 바깥에서 넣는 고리도 같은 길을 간다
        self.env.freeze("P-03.FW")
        calls = []

        def hook(result, geometry, entry):
            calls.append(entry["runner"])
            out = result.copy()
            out[geometry.outside] ^= 1
            return out
        self.env.batch(["P-03.FW"], post_composite=hook)
        self.assertEqual(len(calls), 6)                                # 3 짝 x 2 시도
        self.assertEqual({r["reason"] for r in self.env.records()}, {"drift"})

    def test_ac_a12_raising_method_fails_and_batch_goes_on(self):
        self.env.freeze("P-03.FRAISE", "P-03.FW")
        s = self.env.batch()
        recs = {(r["face_id"], r["method"]): r for r in self.env.records()}
        bad = recs[("face-a", "FRAISE")]
        self.assertEqual((bad["status"], bad["reason"], bad["detail"]), ("failed", "error", "front:exception"))
        self.assertIn("RuntimeError", bad["message"])
        self.assert_no_showable_image_for(bad)
        self.assertEqual(recs[("face-b", "FRAISE")]["status"], "ok")   # 다음 짝은 계속 간다
        self.assertEqual(recs[("face-e", "FRAISE")]["status"], "ok")
        self.assertTrue(all(recs[(f, "FW")]["status"] == "ok" for f in ("face-a", "face-b", "face-e")))
        self.assertEqual((s["ok"], s["failed"]), (5, 1))
        # 다시 돌리면 실패한 짝만 다시 하고, 그 기록 자리를 바꾼다 (짝 하나에 기록 하나)
        s2 = self.env.batch()
        self.assertEqual((s2["ran"], s2["retried_failed"]), (1, 1))
        self.assertEqual(len(self.env.records()), 6)

    def test_rerun_keeps_drift_failures_and_retries_only_errors(self):
        # ADR-0001: 드리프트 실패는 다시 만들지 않는다 (여러 장 중 고르기 금지). 오류 실패만 다시 한다.
        self.env.freeze("P-03.FDRIFT", "P-03.FRAISE")
        self.env.batch()
        before = {(r["face_id"], r["method"]): dict(r) for r in self.env.records()}
        drift = {k: r for k, r in before.items() if k[1] == "FDRIFT"}
        self.assertEqual({r["reason"] for r in drift.values()}, {"drift"})
        self.assertEqual(before[("face-a", "FRAISE")]["reason"], "error")
        seen = []

        def no_drift(result, geometry, entry):   # 드리프트를 넣지 않는 고리: 불린 방법만 적는다
            seen.append(entry["runner"])
            return result
        s = self.env.batch(post_composite=no_drift)
        # FDRIFT 는 실행기조차 만들지 않았다 = generate 0 번. FRAISE 는 다시 불렸지만 또 예외라 합성까지 가지 않았다
        self.assertNotIn("FDRIFT", s["methods"])
        self.assertEqual(seen, [])
        self.assertEqual((s["methods"]["FRAISE"]["pairs"], s["methods"]["FRAISE"]["failed"]), (1, 1))
        reasons = {(x["face_id"], x["cell"]): x["reason"] for x in s["skipped"]}
        for f in ("face-a", "face-b", "face-e"):
            self.assertEqual(reasons[(f, "P-03.FDRIFT")], "failed_drift")
        after = {(r["face_id"], r["method"]): r for r in self.env.records()}
        for k, r in drift.items():
            self.assertEqual(after[k], r)                                  # id, 상태, 드리프트 숫자 그대로
        self.assertEqual((s["retried_failed"], s["ran"]), (1, 1))         # 오류 짝 하나만 다시 했다
        self.assertNotEqual(after[("face-a", "FRAISE")]["id"], before[("face-a", "FRAISE")]["id"])
        self.assertEqual(len(after), len(before))

    def assert_no_showable_image_for(self, r):
        for v in VIEWS:
            self.assertEqual(set(r["views"][v]["files"].values()), {None})

    def test_ac_a12_worker_exit_fails_pair_then_restarts(self):
        self.env.freeze("P-03.WEXIT")
        s = self.env.batch(["P-03.WEXIT"], swap_reader=low_swap,
                           worker_options={"start_timeout_s": 60, "job_timeout_s": 60})
        recs = {r["face_id"]: r for r in self.env.records()}
        # 두 번째 작업에서 worker 가 끝난다: face-a ok, face-b failed / error, face-e 는 새 worker 로 ok
        self.assertEqual(recs["face-a"]["status"], "ok")
        bad = recs["face-b"]
        self.assertEqual((bad["status"], bad["reason"], bad["detail"]), ("failed", "error", "front:worker_exit"))
        self.assertIn("7", bad["message"])                             # 종료 코드
        self.assert_no_showable_image_for(bad)
        self.assertEqual(recs["face-e"]["status"], "ok")
        self.assertEqual(s["methods"]["WEXIT"]["starts"], 2)
        self.assertNotEqual(recs["face-a"]["views"]["front"]["notes"]["pid"],
                            recs["face-e"]["views"]["front"]["notes"]["pid"])
        for v in VIEWS:
            self.assertIsInstance(recs["face-a"]["views"][v]["peak_rss_mb"], float)    # worker 는 메모리를 잰다
        self.assertFalse((self.env.root / ".worker_tmp").exists())

    def test_worker_not_started_when_swap_high_other_methods_go_on(self):
        self.env.freeze("P-03.WWHOLE", "P-03.FW")
        s = self.env.batch(swap_reader=lambda: 10 ** 9)
        recs = self.env.records()
        w = [r for r in recs if r["method"] == "WWHOLE"]
        self.assertEqual(len(w), 3)
        for r in w:
            self.assertEqual((r["status"], r["reason"], r["detail"], r["views"]["front"]["attempts"]),
                             ("failed", "error", "front:swap_high", 0))
        self.assertEqual({r["status"] for r in recs if r["method"] == "FW"}, {"ok"})
        self.assertEqual(s["methods"]["WWHOLE"]["starts"], 1)          # 한 번만 시도한다


# ---------------- manifest ----------------
class ManifestTest(unittest.TestCase):
    def test_atomic_save_load_and_one_record_per_pair(self):
        tmp = Path(tempfile.mkdtemp(prefix="sim-t7-man-"))
        try:
            doc = manifest.load(tmp)
            self.assertEqual(doc, manifest.empty_doc())
            views = {"front": {"edit_prompt": PROMPT, "seed": 1}, "profile": {"edit_prompt": PROMPT, "seed": 1001}}
            kw = dict(face_id="face-a", visible_change="P-03", method="FW", cell="P-03.FW", cell_version=1,
                      views=views, kind="final")
            r1 = manifest.make_record(doc, status="failed", reason="drift", detail="profile:drift", **kw)
            self.assertIsNone(manifest.put(doc, r1))
            r2 = manifest.make_record(doc, status="ok", **kw)
            self.assertIs(manifest.put(doc, r2), r1)
            manifest.save(doc, tmp)
            back = manifest.load(tmp)
            self.assertEqual(back["records"], [r2])
            self.assertEqual(manifest.get(back, r2["id"])["status"], "ok")
            self.assertEqual(manifest.query(back, kind="tuning"), [])
            self.assertEqual([p.name for p in tmp.iterdir()], ["manifest.json"])   # 임시 파일이 남지 않는다
            with self.assertRaises(ValueError):
                manifest.make_record(doc, status="maybe", **kw)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

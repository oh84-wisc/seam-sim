"""T8 테스트: 편집 LoRA 방법과 LoRA 셀이 진짜 설정에 들어가고, 조율, 일괄 실행, measure 가 LoRA 셀을 돌린다
(edit-LoRA 스펙 AC-2.1, AC-2.2, 이야기 28, 32, 33, 36, 41).

진짜 sim/methods.json, sim/cells.json, sim/lora_config.json 은 읽기만 한다.
러너 테스트는 임시 설정 사본에 가상(FICTIONAL) 방법, 가상 LoRA 셀, 가상 체크포인트 이름을 넣고,
worker 프로세스 대신 같은 프로세스에서 도는 가짜 클라이언트(FakeClient)를 쓴다. 모델도 가중치도 읽지 않는다.
얼굴, 이미지, 랜드마크, 등록부는 모두 가상이다 (실제 얼굴 아님). 데이터는 임시 폴더에만 쓴다.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, SIM_DIR, copy_config_dir, synthetic_image

import numpy as np

from simulator import cells, config, lora_config, manifest, measure, registry, runner, worker
from simulator.methods import base
from test_runner import PROFILE_LM, face_stub_landmarks, fictional_face, write_face_input

VIEWS = ("front", "profile")
LORA_METHODS = {"FLUX2K4L": "FLUX2K4", "FLUX2K9L": "FLUX2K9"}
SHARED_KEYS = ("model_folder", "working_size", "steps", "guidance", "quantization", "feather_frac_of_W",
               "colour_match", "whole_photo", "seeded", "deterministic", "native_mask", "uses_edit_prompt",
               "process")

# 가상 방법: 같은 프로세스 가짜 클라이언트가 fake 방법으로 그림을 만든다 (worker 프로세스는 띄우지 않는다)
FAKE_BASE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake:FakeWholeChange", "process": "worker",
    "model_folder": "fake-none", "working_size": 256, "steps": None, "guidance": None, "quantization": None,
    "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": None, "settings_source": FICTIONAL,
}
FAKE_METHODS = {"WBASE": FAKE_BASE, "WLORA": dict(FAKE_BASE, edit_lora=True, base_method="WBASE")}
CK_A = {"folder": "fictional-lora-p03", "file": "fictional_000400.safetensors"}
CK_B = {"folder": "fictional-lora-p06", "file": "fictional_000800.safetensors"}
PROMPT_F = "FICTIONAL front caption"
PROMPT_P = "FICTIONAL profile caption"
# P-03 이 맞는 승인된 평가용 얼굴 (가상). face-c 는 승인 안 됨, face-d 는 얼굴 입력 없음.
FACES = [
    fictional_face("face-a", 1, lips="thin", nose_bridge="low"),
    fictional_face("face-b", 2, lips="thin"),
    fictional_face("face-c", 3, status="rejected", lips="thin"),
    fictional_face("face-d", 4, lips="thin"),
]
WITH_INPUT = ("face-a", "face-b", "face-c")

REAL_FILES = {}


def setUpModule():
    for name in ("methods.json", "cells.json", "lora_config.json", "measurements.json"):
        p = SIM_DIR / name
        REAL_FILES[name] = p.read_bytes() if p.exists() else None


def tearDownModule():
    for name, data in REAL_FILES.items():
        p = SIM_DIR / name
        if (p.read_bytes() if p.exists() else None) != data:
            raise AssertionError("test_lora_live changed the real sim/%s" % name)


# ---------------- 가짜 worker 클라이언트 ----------------
class FakeClient:
    """WorkerClient 대역: 받은 인자(lora 포함)와 시작/닫기 순서를 EVENTS 에 적고, fake 방법으로 그림을 만든다."""

    EVENTS = []
    INSTANCES = []
    START_ERROR = None   # 주면 start() 가 이 오류를 낸다

    def __init__(self, method_id, settings, config_dir=None, allow_fake=False, lora=None, **kw):
        self.method_id = method_id
        self.lora = lora
        self.kw = kw
        self.started = False
        self.closed = False
        entry = dict(FAKE_METHODS.get(method_id, FAKE_BASE))
        self.method = base.make_method(method_id, entry, settings, allow_fake=True)
        FakeClient.INSTANCES.append(self)

    def alive(self):
        return self.started and not self.closed

    def start(self):
        FakeClient.EVENTS.append(("start", len(FakeClient.INSTANCES) - 1, self.lora))
        if FakeClient.START_ERROR is not None:
            raise FakeClient.START_ERROR
        self.method.prepare()
        self.started = True
        return {"prepare_seconds": 0.0}

    def generate(self, face_in, vc_id, vc, edit_prompt, seed):
        r = base.run_generate(self.method, face_in, vc_id, vc, edit_prompt, seed)
        r.setdefault("peak_rss_mb", None)
        return r

    def close(self):
        if not self.closed:
            FakeClient.EVENTS.append(("close", FakeClient.INSTANCES.index(self), self.lora))
        self.closed = True


def reset_fake():
    FakeClient.EVENTS = []
    FakeClient.INSTANCES = []
    FakeClient.START_ERROR = None


def lora_cell(vc, method="WLORA", checkpoint=None, strength=None, frozen=False):
    return {"cell": "%s.%s" % (vc, method), "visible_change": vc, "method": method, "version": 1,
            "edit_prompt": PROMPT_F, "prompt_source": FICTIONAL, "profile_edit_prompt": PROMPT_P,
            "profile_prompt_source": FICTIONAL, "dropped": False, "frozen": frozen,
            "frozen_at": "2026-11-23" if frozen else None, "lora_checkpoint": checkpoint, "lora_strength": strength}


class Env:
    """임시 폴더: config (진짜 visible_changes 사본 + 가상 방법 + 가상 LoRA 셀), data (얼굴 입력)."""

    def __init__(self, cell_list):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t8-lora-"))
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.cfg = copy_config_dir(self.tmp / "config")
        (self.cfg / "methods.json").write_text(json.dumps({"methods": FAKE_METHODS}, indent=1), encoding="utf-8")
        vcs = config.load_visible_changes(self.cfg / "visible_changes.json")
        methods = config.load_methods(self.cfg / "methods.json", vcs)
        # cells.save_doc 로 쓴다: LoRA 셀 검사를 거친다
        cells.save_doc({"_note": FICTIONAL, "cells": cell_list}, self.cfg / "cells.json", vcs, methods)
        s = json.loads((self.cfg / "simulator_config.json").read_text(encoding="utf-8"))
        s["tuning_face"] = "face-a"
        (self.cfg / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
        self.root = self.tmp / "data"
        for i, fid in enumerate(WITH_INPUT):
            write_face_input(self.root, fid, seed=40 + i)
        self.reg = registry.validate_registry({"faces_folder": "sim/data/faces", "faces": FACES})
        reset_fake()

    def kwargs(self):
        return dict(root=self.root, config_dir=self.cfg, registry_doc=self.reg, allow_fake=True,
                    swap_reader=lambda: 0.0)

    def run(self, fn, cell_ids=None):
        with mock.patch.object(worker, "WorkerClient", FakeClient):
            return fn(cell_ids, **self.kwargs())

    def records(self):
        return manifest.load(self.root)["records"]

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


# ---------------- 진짜 설정 (읽기만) ----------------
class CommittedConfigTest(unittest.TestCase):
    def test_ac_2_1_lora_methods_copy_base_settings(self):
        ms = config.load_methods()
        for mid, base_id in LORA_METHODS.items():
            m, b = ms[mid], ms[base_id]
            self.assertIs(m["edit_lora"], True)
            self.assertEqual(m["base_method"], base_id)
            self.assertIsNone(m["run_locally"])
            self.assertEqual(m["name_key"], "method.%s.name" % mid)
            self.assertIn("ADR 0008", m["settings_source"])
            for k in SHARED_KEYS:
                self.assertEqual(m.get(k), b.get(k), (mid, k))
        self.assertEqual(ms["FLUX2K4L"]["runner"], "simulator.methods.flux2_klein_lora")
        self.assertEqual(ms["FLUX2K9L"]["runner"], "simulator.methods.flux2_klein_9b_lora")

    def test_ac_2_2_four_unfrozen_lora_cells_with_training_captions(self):
        cur = cells.current_cells(cells.load_cells())
        lora_cells = {cid: c for cid, c in cur.items() if cells.is_lora_cell(c)}
        self.assertEqual(sorted(lora_cells), sorted(["P-01.FLUX2K4L", "P-03.FLUX2K4L", "P-01.FLUX2K9L",
                                                     "P-03.FLUX2K9L"]))
        cfg = lora_config.load_lora_config()
        for cid, c in lora_cells.items():
            self.assertIn(c["method"], LORA_METHODS)
            self.assertEqual(c["version"], 1)
            self.assertIs(c["frozen"], False)
            self.assertIsNone(c["frozen_at"])
            self.assertIs(c["dropped"], False)
            self.assertIsNone(c["lora_checkpoint"])
            self.assertIsNone(c["lora_strength"])
            # 이야기 28: 앞, 옆 지시문 = 학습 캡션 그대로
            self.assertEqual(c["edit_prompt"], cfg["captions"][c["visible_change"]]["front"])
            self.assertEqual(c["profile_edit_prompt"], cfg["captions"][c["visible_change"]]["profile"])
            self.assertEqual(c["prompt_source"], "training caption (lora_config.json)")
            self.assertEqual(c["profile_prompt_source"], "training caption (lora_config.json)")

    def test_committed_lora_cells_are_skipped_not_run(self):
        # 진짜 설정의 LoRA 셀은 아직 체크포인트가 없다: 고르는 단계에서 건너뛴다 (아무것도 돌리지 않음)
        vcs = config.load_visible_changes()
        ctx = {"cells": cells.load_cells(), "methods": config.load_methods(None, vcs)}
        chosen, skipped = runner._choose_cells(ctx, None, runner.TUNING)
        self.assertFalse(any(cells.is_lora_cell(c) for c in chosen))
        why = {s["cell"]: s for s in skipped}
        for cid in ("P-01.FLUX2K4L", "P-03.FLUX2K4L", "P-01.FLUX2K9L", "P-03.FLUX2K9L"):
            self.assertEqual(why[cid]["reason"], runner.SKIP_LORA_NOT_SET)
            self.assertEqual(why[cid]["missing"], ["lora_checkpoint", "lora_strength"])
            self.assertEqual(why[cid]["error_key"], "error.E_LORA_NOT_SET")


# ---------------- 일괄 실행 / 조율 ----------------
class BatchLoraTest(unittest.TestCase):
    """이야기 41: 고정된 LoRA 셀은 맞는 모든 평가용 얼굴에서 두 장면 모두 돈다. 기록에 체크포인트와 강도."""

    @classmethod
    def setUpClass(cls):
        cls.env = Env([lora_cell("P-03", checkpoint=CK_A, strength=0.8, frozen=True)])
        cls.summary = cls.env.run(runner.run_batch)
        cls.recs = cls.env.records()
        cls.events = list(FakeClient.EVENTS)

    @classmethod
    def tearDownClass(cls):
        cls.env.close()

    def test_runs_every_fitting_rated_face_both_views(self):
        self.assertEqual(sorted(r["face_id"] for r in self.recs), ["face-a", "face-b"])
        self.assertEqual((self.summary["ran"], self.summary["ok"], self.summary["failed"]), (2, 2, 0))
        for r in self.recs:
            self.assertEqual(r["status"], "ok", r)
            self.assertEqual(r["kind"], "final")
            for v in VIEWS:
                self.assertEqual(manifest.view_status(r, v), "ok")

    def test_records_note_checkpoint_and_strength(self):
        for r in self.recs:
            for v in VIEWS:
                n = r["views"][v]["notes"]
                self.assertEqual((n["lora_folder"], n["lora_file"], n["lora_strength"]),
                                 (CK_A["folder"], CK_A["file"], 0.8), (r["id"], v))

    def test_worker_started_once_with_cells_lora_option(self):
        expected = {"folder": CK_A["folder"], "file": CK_A["file"], "strength": 0.8, "visible_change": "P-03"}
        self.assertEqual([e for e in self.events if e[0] == "start"], [("start", 0, expected)])
        self.assertEqual(self.events[-1], ("close", 0, expected))
        self.assertEqual(self.summary["methods"]["WLORA"]["starts"], 1)


class LoraNotSetTest(unittest.TestCase):
    def setUp(self):
        self.env = Env([lora_cell("P-03"), lora_cell("P-06", checkpoint=CK_B, strength=None)])

    def tearDown(self):
        self.env.close()

    def test_tune_skips_null_lora_cells_with_reason(self):
        s = self.env.run(runner.run_tune)
        self.assertEqual(s["ran"], 0)
        self.assertEqual(self.env.records(), [])
        self.assertEqual(FakeClient.INSTANCES, [])   # worker 를 시작하지도 않는다
        why = {x["cell"]: x for x in s["skipped"]}
        self.assertEqual(why["P-03.WLORA"]["reason"], "lora_not_set")
        self.assertEqual(why["P-03.WLORA"]["missing"], ["lora_checkpoint", "lora_strength"])
        self.assertEqual(why["P-06.WLORA"]["missing"], ["lora_strength"])

    def test_tune_named_null_lora_cell_is_skipped_too(self):
        s = self.env.run(runner.run_tune, ["P-03.WLORA"])
        self.assertEqual(s["ran"], 0)
        self.assertEqual([x["reason"] for x in s["skipped"]], ["lora_not_set"])

    def test_batch_does_not_run_null_lora_cell(self):
        s = self.env.run(runner.run_batch)
        self.assertEqual(s["ran"], 0)
        self.assertEqual(FakeClient.INSTANCES, [])


class TwoLoraSettingsTest(unittest.TestCase):
    """worker 는 (방법, 체크포인트, 강도) 하나마다 하나: 설정이 바뀌면 앞 worker 를 닫고 새로 연다 (이야기 36)."""

    def setUp(self):
        self.env = Env([lora_cell("P-03", checkpoint=CK_A, strength=0.8),
                        lora_cell("P-06", checkpoint=CK_B, strength=1.0)])

    def tearDown(self):
        self.env.close()

    def test_previous_worker_closed_before_next_setting(self):
        s = self.env.run(runner.run_tune)
        self.assertEqual((s["ran"], s["ok"]), (2, 2))   # 조율 얼굴 face-a: P-03, P-06 모두 맞음
        kinds = [(e[0], e[1]) for e in FakeClient.EVENTS]
        self.assertEqual(kinds, [("start", 0), ("close", 0), ("start", 1), ("close", 1)])
        self.assertEqual(sorted(c.lora["strength"] for c in FakeClient.INSTANCES), [0.8, 1.0])
        self.assertEqual(s["methods"]["WLORA"]["starts"], 2)
        self.assertEqual(s["methods"]["WLORA"]["pairs"], 2)
        # 조율 기록마다 그때 쓴 체크포인트와 강도 (이야기 36)
        by_cell = {r["cell"]: r for r in self.env.records()}
        self.assertEqual(by_cell["P-03.WLORA"]["views"]["profile"]["notes"]["lora_file"], CK_A["file"])
        self.assertEqual(by_cell["P-06.WLORA"]["views"]["front"]["notes"]["lora_strength"], 1.0)
        self.assertTrue(all(r["kind"] == "tuning" for r in by_cell.values()))

    def test_start_error_key_and_params_reach_the_record(self):
        FakeClient.START_ERROR = worker.WorkerStartError("prepare_failed", "LoraMissing: gone",
                                                         error_key="error.E_LORA_MISSING",
                                                         params={"file": CK_A["file"]})
        s = self.env.run(runner.run_tune, ["P-03.WLORA"])
        self.assertEqual(s["failed"], 1)
        r = self.env.records()[0]
        self.assertEqual(r["detail"], "front:worker_start")
        n = r["views"]["front"]["notes"]
        self.assertEqual(n["error_key"], "error.E_LORA_MISSING")
        self.assertEqual(n["params"], {"file": CK_A["file"]})
        self.assertEqual(n["lora_file"], CK_A["file"])

    def test_start_failed_keeps_old_shape(self):
        e = runner.StartFailed("swap_high", "msg")
        self.assertEqual((e.detail, e.message, e.error_key, e.params), ("swap_high", "msg", None, {}))


# ---------------- measure ----------------
class MeasureLoraTest(unittest.TestCase):
    """이야기 32: measure 는 LoRA 방법을 셀의 체크포인트와 강도로 시작한다."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t8-measure-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.mpath = self.tmp / "measurements.json"
        self.mpath.write_text(json.dumps(measure.empty_measurements()), encoding="utf-8")
        fi = {"front": {"image": synthetic_image(1024, 1024, seed=7), "landmarks": face_stub_landmarks(),
                        "face_id": "face-a"},
              "profile": {"image": synthetic_image(1024, 1024, seed=8), "landmarks": np.asarray(PROFILE_LM),
                          "face_id": "face-a"}}
        self.face_inputs = fi
        reset_fake()

    def config_with(self, cell_list):
        env = Env(cell_list)
        self.addCleanup(env.close)
        return env.cfg

    def run_measure(self, cfg, mid="WLORA"):
        return measure.measure(mid, config_dir=cfg, measurements_path=self.mpath, face_inputs=self.face_inputs,
                               swap_reader=lambda: 0.0, sample_interval_s=0.05, allow_fake=True,
                               client_factory=FakeClient, write_methods=False)

    def test_measure_starts_worker_with_cells_lora(self):
        cfg = self.config_with([lora_cell("P-03", checkpoint=CK_A, strength=0.6)])
        rec = self.run_measure(cfg)
        self.assertEqual(rec["status"], "ok", rec)
        self.assertEqual(len(FakeClient.INSTANCES), 1)
        self.assertEqual(FakeClient.INSTANCES[0].lora, {"folder": CK_A["folder"], "file": CK_A["file"],
                                                         "strength": 0.6, "visible_change": "P-03"})
        self.assertEqual(rec["cell"], "P-03.WLORA")
        for v in VIEWS:
            self.assertEqual(rec["views"][v]["notes"]["lora_strength"], 0.6)
        self.assertEqual(rec["notes"]["lora_folder"], CK_A["folder"])

    def test_measure_plain_method_gets_no_lora(self):
        plain = {k: v for k, v in lora_cell("P-03", method="WBASE").items() if k not in cells.LORA_FIELDS}
        cfg = self.config_with([plain])
        rec = self.run_measure(cfg, "WBASE")
        self.assertEqual(rec["status"], "ok", rec)
        self.assertIsNone(FakeClient.INSTANCES[0].lora)   # 보통 방법에는 lora 를 넘기지 않는다
        self.assertNotIn("lora_folder", rec["notes"])

    def test_measure_refuses_null_lora(self):
        cfg = self.config_with([lora_cell("P-03", checkpoint=CK_A, strength=None)])
        with self.assertRaises(measure.MeasureError) as cm:
            self.run_measure(cfg)
        self.assertIn("lora_strength", str(cm.exception))
        self.assertEqual(FakeClient.INSTANCES, [])
        self.assertEqual(json.loads(self.mpath.read_text())["measurements"], [])

    def test_committed_lora_methods_refuse_to_measure_while_null(self):
        cfg = copy_config_dir(self.tmp / "real-copy")
        for mid in LORA_METHODS:
            with self.assertRaises(measure.MeasureError) as cm:
                self.run_measure(cfg, mid)
            self.assertIn("lora_checkpoint", str(cm.exception))
        self.assertEqual(FakeClient.INSTANCES, [])


if __name__ == "__main__":
    unittest.main()

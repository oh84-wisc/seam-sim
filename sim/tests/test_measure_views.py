"""T6 테스트 (simulator v2): measure 를 조율 얼굴(tuning face)의 두 장면(정면, 측면)에서 잰다.

모든 이미지, 랜드마크, 등록부, 설정은 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
모델을 읽지 않는다. 방법은 테스트 대역(fake)만 쓰고, 진짜 worker 하위 프로세스로 돌린다.
설정, 등록부, 데이터, 측정 기록은 임시 폴더에만 쓴다 (sim/measurements.json, sim/methods.json 은 그대로).
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, SIM_DIR, copy_config_dir, synthetic_image

import numpy as np
from PIL import Image

from simulator import config, face_input, fixture, measure, paths, regions, registry, worker
from simulator.methods import base

VCS = config.load_visible_changes()
SETTINGS = config.load_settings()
LIMITS = SETTINGS["measure_limits"]
VIEWS = ("front", "profile")
TUNING_FACE = "face-05"
FRONT_LM = fixture.fixture_landmarks(VCS)            # 가상 정면 랜드마크 (FICTIONAL)
PROFILE_LM = fixture.fixture_profile_landmarks(VCS)  # 가상 측면 랜드마크 (FICTIONAL)
PROMPT_F = "FICTIONAL front edit prompt"
PROMPT_P = "FICTIONAL profile edit prompt"

# worker 로 도는 테스트 대역 방법 (임시 설정 사본에만 넣는다)
FAKE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake:FakeDriftOnView", "fake_drift_view": "profile",
    "process": "worker", "model_folder": "fake-none", "working_size": 256, "steps": None, "guidance": None,
    "quantization": None, "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": None, "settings_source": FICTIONAL,
}
FAKES = {
    "FAKE_V": FAKE,                                                                       # 장면을 notes 에 적는다
    "FAKE_V_RAISE": dict(FAKE, runner="simulator.methods.fake:FakeRaise", fake_fail_calls=[2]),   # 측면에서 실패
}


# ---------------- 가상 등록부와 얼굴 입력 ----------------
def fictional_face(fid, n, status="approved"):
    views = {"front": {"file": fid + ".png", "generated_on": None, "face_prompt": FICTIONAL, "follow_ups": [],
                       "image_sha256": "%064x" % n},
             "profile": {"file": fid + "-90.png", "generated_on": None, "face_prompt": FICTIONAL, "follow_ups": [],
                         "image_sha256": "%064x" % (n + 1000), "made_from": fid + ".png"}}
    ok = status == "approved"
    traits = {t: {"value": v, "confirmed": True} for t, v in
              {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"}.items()}
    return {"id": fid, "role": "rated", "source": "FICTIONAL test", "views": views,
            "owner_checks": {"adult_looking": ok or None, "not_real_person": ok or None},
            "status": status, "note": "", "traits": traits}


def write_face_input(root, fid, view, lm, seed):
    """얼굴 입력 (장면 하나) 을 face_input 모듈과 같은 모양으로 쓴다 (가상 이미지 + 가상 랜드마크)."""
    d = paths.face_input_dir(fid, view, root)
    d.mkdir(parents=True, exist_ok=True)
    Image.fromarray(synthetic_image(1024, 1024, seed=seed)).save(d / face_input.IMAGE_FILE, compress_level=1)
    (d / face_input.LANDMARKS_FILE).write_text(json.dumps({"count": 478, "size": 1024,
                                                           "landmarks": np.asarray(lm).tolist()}))
    # meta 의 이미지 해시 = fictional_face(fid, n) 의 해시 (n 은 id 끝 숫자: face-05 -> 5), 측정의 해시 검사를 통과하게
    sha = fictional_face(fid, int(fid.rsplit("-", 1)[1]))["views"][view]["image_sha256"]
    (d / face_input.META_FILE).write_text(json.dumps({"face_id": fid, "view": view, "image_sha256": sha,
                                                      "note": FICTIONAL}))


class SlowViewClient(worker.WorkerClient):
    """진짜 worker 를 쓰되, 정해진 장면의 gen_seconds 만 바꾼다 (그 장면만 느린 모델 흉내, 테스트 전용)."""

    inject = {}

    def generate(self, face_in, *a, **kw):
        r = super().generate(face_in, *a, **kw)
        view = face_in.get("view") or "front"
        if r.get("ok") and view in self.inject:
            r["gen_seconds"] = self.inject[view]
        return r


def slow_views(**seconds):
    def factory(*a, **kw):
        c = SlowViewClient(*a, **kw)
        c.inject = dict(seconds)
        return c
    return factory


def reads(*values):
    """정해진 순서로 값을 돌려주는 가짜 swap 읽기 함수 (끝나면 마지막 값을 계속)."""
    vals = list(values)
    state = {"i": 0}

    def read():
        i = min(state["i"], len(vals) - 1)
        state["i"] += 1
        return vals[i]
    return read


class Env:
    """임시 폴더: config (설정 사본 + fake 방법 + fake 셀), data (face_inputs), 등록부, 측정 기록."""

    def __init__(self, faces=None, inputs=(("face-05", "front"), ("face-05", "profile"))):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t6-measure-"))
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.cfg = copy_config_dir(self.tmp / "config")
        mdoc = json.loads((self.cfg / "methods.json").read_text(encoding="utf-8"))
        mdoc["methods"].update(FAKES)
        (self.cfg / "methods.json").write_text(json.dumps(mdoc, indent=2) + "\n", encoding="utf-8")
        cdoc = json.loads((self.cfg / "cells.json").read_text(encoding="utf-8"))
        for mid in FAKES:
            cdoc["cells"].append({"cell": "P-03." + mid, "visible_change": "P-03", "method": mid, "version": 1,
                                  "edit_prompt": PROMPT_F, "prompt_source": "FICTIONAL",
                                  "profile_edit_prompt": PROMPT_P, "profile_prompt_source": "FICTIONAL",
                                  "dropped": False, "frozen": False, "frozen_at": None})
        (self.cfg / "cells.json").write_text(json.dumps(cdoc, indent=1), encoding="utf-8")
        s = json.loads((self.cfg / "simulator_config.json").read_text(encoding="utf-8"))
        s["tuning_face"] = TUNING_FACE
        (self.cfg / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
        self.root = self.tmp / "data"
        for i, (fid, view) in enumerate(inputs):
            write_face_input(self.root, fid, view, FRONT_LM if view == "front" else PROFILE_LM, 30 + i)
        faces = faces if faces is not None else [fictional_face("face-02", 2), fictional_face(TUNING_FACE, 5)]
        (self.tmp / "faces").mkdir()
        self.reg_doc = {"_note": FICTIONAL, "faces_folder": str(self.tmp / "faces"), "faces": faces}
        self.reg_path = self.tmp / "face_registry.json"
        self.reg_path.write_text(json.dumps(self.reg_doc, indent=1), encoding="utf-8")
        self.reg = registry.validate_registry(json.loads(json.dumps(self.reg_doc)))
        self.mpath = self.tmp / "measurements.json"
        self.mpath.write_text(json.dumps(measure.empty_measurements()), encoding="utf-8")

    def measure(self, mid="FAKE_V", swap=None, interval=0.05, **kw):
        kw.setdefault("worker_options", {"swap_reader": lambda: 100.0, "start_timeout_s": 60, "job_timeout_s": 60,
                                         "stderr_path": self.tmp / "stderr.log", "tmp_root": self.tmp})
        return measure.measure(mid, config_dir=self.cfg, measurements_path=self.mpath, root=self.root,
                               registry_doc=self.reg, swap_reader=swap or (lambda: 1500.0),
                               sample_interval_s=interval, allow_fake=True, **kw)

    def run_locally(self, mid="FAKE_V"):
        return json.loads((self.cfg / "methods.json").read_text(encoding="utf-8"))["methods"][mid]["run_locally"]

    def saved(self):
        return json.loads(self.mpath.read_text(encoding="utf-8"))["measurements"]

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class EnvCase(unittest.TestCase):
    def setUp(self):
        self.real = {n: (SIM_DIR / n).read_bytes() for n in ("measurements.json", "methods.json")}

    def tearDown(self):
        # 진짜 sim/measurements.json 과 sim/methods.json 은 그대로다
        for n, b in self.real.items():
            self.assertEqual((SIM_DIR / n).read_bytes(), b, n)

    def env(self, **kw):
        e = Env(**kw)
        self.addCleanup(e.close)
        return e


# ---------------- AC-A16: 조율 얼굴, 두 장면 ----------------
class TuningFaceTest(EnvCase):
    def test_measures_tuning_face_in_both_views(self):
        e = self.env()
        rec = e.measure()
        self.assertEqual(rec["status"], "ok")
        self.assertEqual(rec["face_id"], TUNING_FACE)   # 설정의 tuning_face (가상 face-05)
        self.assertEqual(rec["cell"], "P-03.FAKE_V")
        self.assertEqual(set(rec["views"]), set(VIEWS))
        for v in VIEWS:
            vr = rec["views"][v]
            self.assertEqual(vr["status"], "ok", v)
            for k in ("gen_seconds", "wall_seconds", "peak_rss_mb", "peak_memory_mb", "swap_growth_mb"):
                self.assertIsNotNone(vr[k], "%s %s" % (v, k))
            self.assertEqual(set(vr), set(measure.MEASURE_VIEW_FIELDS))
        # 같은 worker 세션: 모델은 한 번 읽고, 두 번째 호출이 측면이다
        nf, np_ = rec["views"]["front"]["notes"], rec["views"]["profile"]["notes"]
        self.assertEqual((nf["view"], np_["view"]), ("front", "profile"))
        self.assertEqual((nf["calls"], np_["calls"]), (1, 2))
        self.assertEqual(nf["pid"], np_["pid"])
        self.assertEqual(np_["prepare_calls"], 1)
        # 장면마다 그 장면의 프롬프트
        self.assertEqual((nf["edit_prompt"], np_["edit_prompt"]), (PROMPT_F, PROMPT_P))
        # 합계
        t = rec["totals"]
        self.assertEqual(set(t), set(measure.MEASURE_TOTAL_FIELDS))
        secs = [rec["views"][v]["gen_seconds"] for v in VIEWS]
        self.assertAlmostEqual(t["gen_seconds"], sum(secs))
        self.assertEqual(t["slowest_view_seconds"], max(secs))
        self.assertEqual(rec["gen_seconds"], max(secs))
        self.assertEqual(t["peak_memory_mb"], max(rec["views"][v]["peak_memory_mb"] for v in VIEWS))
        self.assertEqual(rec["swap_growth_mb"], t["swap_growth_mb"])
        self.assertIs(rec["run_locally"], True)
        self.assertIs(e.run_locally(), True)
        # 저장된 기록도 새 모양이고 검사를 통과한다
        saved = e.saved()
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["views"]["profile"]["status"], "ok")
        measure.load_measurements(e.mpath)

    def test_registry_file_and_file_shaped_doc_work_like_commands(self):
        # commands.py 는 registry_path 만 넘긴다; 파일 모양 dict (faces 목록) 도 받는다
        e = self.env()
        kw = dict(config_dir=e.cfg, measurements_path=e.mpath, root=e.root, swap_reader=lambda: 0.0,
                  sample_interval_s=0.05, allow_fake=True,
                  worker_options={"swap_reader": lambda: 0.0, "stderr_path": e.tmp / "stderr.log", "tmp_root": e.tmp})
        rec = measure.measure("FAKE_V", registry_path=e.reg_path, **kw)
        self.assertEqual((rec["status"], rec["face_id"]), ("ok", TUNING_FACE))
        rec = measure.measure("FAKE_V", registry_doc=json.loads(json.dumps(e.reg_doc)), **kw)
        self.assertEqual((rec["status"], rec["face_id"]), ("ok", TUNING_FACE))

    def test_tuning_face_comes_from_settings_not_code(self):
        e = self.env(faces=[fictional_face("face-02", 2), fictional_face(TUNING_FACE, 5)],
                     inputs=(("face-02", "front"), ("face-02", "profile")))
        s = json.loads((e.cfg / "simulator_config.json").read_text(encoding="utf-8"))
        s["tuning_face"] = "face-02"
        (e.cfg / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
        self.assertEqual(e.measure()["face_id"], "face-02")

    def test_no_approved_tuning_face(self):
        e = self.env(faces=[fictional_face("face-02", 2), fictional_face(TUNING_FACE, 5, status="rejected")])
        with self.assertRaises(measure.MeasureError) as cm:
            e.measure()
        self.assertIn(TUNING_FACE, str(cm.exception))
        self.assertIn("tuning_face", str(cm.exception))
        self.assertEqual(e.saved(), [])

    def test_tuning_face_missing_from_registry(self):
        e = self.env(faces=[fictional_face("face-02", 2)])
        with self.assertRaises(measure.MeasureError) as cm:
            e.measure()
        self.assertIn(TUNING_FACE, str(cm.exception))

    def test_missing_profile_face_input(self):
        e = self.env(inputs=(("face-05", "front"),))
        with self.assertRaises(measure.MeasureError) as cm:
            e.measure()
        msg = str(cm.exception)
        self.assertIn(TUNING_FACE, msg)
        self.assertIn("profile face input", msg)
        self.assertEqual(e.saved(), [])

    def test_missing_front_face_input(self):
        e = self.env(inputs=(("face-05", "profile"),))
        with self.assertRaises(measure.MeasureError) as cm:
            e.measure()
        self.assertIn("front face input", str(cm.exception))

    def test_missing_tuning_face_setting(self):
        e = self.env()
        s = json.loads((e.cfg / "simulator_config.json").read_text(encoding="utf-8"))
        del s["tuning_face"]
        (e.cfg / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
        with self.assertRaises((measure.MeasureError, config.ConfigError)) as cm:
            e.measure()
        self.assertIn("tuning_face", str(cm.exception))

    def test_explicit_face_inputs_need_both_views(self):
        e = self.env()
        fi = face_input.load_face_input(TUNING_FACE, e.root, view="front")
        with self.assertRaises(measure.MeasureError) as cm:
            e.measure(face_inputs={"front": fi})
        self.assertIn("profile", str(cm.exception))

    def test_profile_failure_is_recorded_on_the_profile_view(self):
        e = self.env()
        rec = e.measure("FAKE_V_RAISE")
        self.assertEqual((rec["status"], rec["reason"], rec["failed_view"]), ("failed", "error", "profile"))
        self.assertEqual(rec["views"]["front"]["status"], "ok")
        self.assertEqual(rec["views"]["profile"]["status"], "failed")
        self.assertIsNone(rec["run_locally"])


# ---------------- 판정: 느린 장면, 합친 swap ----------------
class JudgeViewsTest(EnvCase):
    def test_slow_profile_alone_sets_false(self):
        e = self.env()
        rec = e.measure(client_factory=slow_views(profile=LIMITS["slow_s"] + 1, front=1.0))
        self.assertEqual(rec["status"], "ok")
        self.assertEqual(rec["views"]["front"]["gen_seconds"], 1.0)
        self.assertEqual(rec["totals"]["slowest_view"], "profile")
        self.assertEqual(rec["exceeded"], [measure.EXCEEDED_SLOW])
        self.assertIs(rec["run_locally"], False)
        self.assertIs(e.run_locally(), False)

    def test_slow_front_alone_sets_false(self):
        e = self.env()
        rec = e.measure(client_factory=slow_views(front=LIMITS["slow_s"] + 1, profile=1.0))
        self.assertEqual(rec["totals"]["slowest_view"], "front")
        self.assertIs(rec["run_locally"], False)

    def test_both_views_within_limits_sets_true(self):
        e = self.env()
        # 두 장면 모두 한도 바로 안 (합치면 slow_s 를 넘지만, 판정은 더 느린 장면 하나로 한다)
        rec = e.measure(client_factory=slow_views(front=LIMITS["slow_s"], profile=LIMITS["slow_s"] - 1))
        self.assertEqual(rec["exceeded"], [])
        self.assertGreater(rec["totals"]["gen_seconds"], LIMITS["slow_s"])
        self.assertIs(rec["run_locally"], True)
        self.assertIs(e.run_locally(), True)

    def test_total_swap_growth_is_judged(self):
        e = self.env()
        half = LIMITS["swap_growth_mb"] * 0.6   # 장면 하나는 한도 안, 두 장면 합은 한도 넘음
        # 읽기 순서: 전체 기준, 정면 시작, 정면 끝, 측면 시작, 측면 끝, 전체 끝 (주기 읽기는 끈다)
        swap = reads(0.0, 0.0, half, half, 2 * half, 2 * half)
        rec = e.measure(swap=swap, interval=10_000)
        self.assertEqual(rec["views"]["front"]["swap_growth_mb"], half)
        self.assertEqual(rec["views"]["profile"]["swap_growth_mb"], half)
        self.assertEqual(rec["swap_growth_mb"], 2 * half)
        self.assertEqual(rec["totals"]["swap_growth_mb"], 2 * half)
        self.assertEqual(rec["exceeded"], [measure.EXCEEDED_SWAP])
        self.assertIs(rec["run_locally"], False)

    def test_slowest_view_helper(self):
        self.assertEqual(measure.slowest_view({"front": {"gen_seconds": 3}, "profile": {"gen_seconds": 5}}),
                         ("profile", 5.0))
        self.assertEqual(measure.slowest_view({"front": {"gen_seconds": 3}, "profile": {"gen_seconds": None}}),
                         ("front", 3.0))
        self.assertEqual(measure.slowest_view({"front": {}, "profile": {}}), (None, None))


# ---------------- 측정 기록 파일 검사 ----------------
class MeasurementFileTest(unittest.TestCase):
    def test_committed_one_view_entries_still_valid(self):
        # 2026-11-20 소유자 승인으로 바꿈: 옛 한 장면 기록은 그대로 유효해야 하고,
        # measure 가 새로 쓰는 두 장면 기록은 정면, 측면과 합계를 모두 가져야 한다
        doc = measure.load_measurements(SIM_DIR / "measurements.json")
        for i, rec in enumerate(doc["measurements"]):
            measure.validate_measurement(rec, i)
            if "views" in rec:
                self.assertEqual(set(rec["views"]), set(VIEWS), rec["id"])
                self.assertIn("totals", rec, rec["id"])

    def test_new_shape_needs_both_views_and_totals(self):
        rec = {"id": "x", "method": "B2", "status": "ok", "verdict": measure.RUNS_LOCALLY, "run_locally": True,
               "views": {v: {k: None for k in measure.MEASURE_VIEW_FIELDS} for v in VIEWS},
               "totals": {k: None for k in measure.MEASURE_TOTAL_FIELDS}}
        measure.validate_measurement(rec)
        bad = json.loads(json.dumps(rec))
        del bad["views"]["profile"]
        with self.assertRaises(config.ConfigError):
            measure.validate_measurement(bad)
        bad = json.loads(json.dumps(rec))
        del bad["totals"]
        with self.assertRaises(config.ConfigError):
            measure.validate_measurement(bad)
        bad = json.loads(json.dumps(rec))
        del bad["views"]["front"]["swap_growth_mb"]
        with self.assertRaises(config.ConfigError):
            measure.validate_measurement(bad)

    def test_measure_does_not_import_model_packages(self):
        src = (SIM_DIR / "simulator" / "measure.py").read_text(encoding="utf-8")
        for pkg in ("torch", "mflux", "diffusers"):
            self.assertNotRegex(src, r"(?m)^\s*(import|from)\s+%s\b" % pkg, pkg)


# ---------------- (a) AI 방법은 장면별 부위 마스크를 물려받는다 ----------------
class AIRunner(measure.LocalModelMethod):
    """AI 러너 모양의 테스트 대역 (모델을 읽지 않는다)."""

    def load(self, model_path):
        return {}

    def generate(self, face_in, visible_change_id, visible_change, edit_prompt, seed):
        return np.asarray(face_in["image"])


class AIRegionMaskTest(unittest.TestCase):
    def setUp(self):
        self.m = AIRunner("FAKE_AI", {"model_folder": "fake-none", "working_size": 1024}, SETTINGS)
        self.vc = VCS["P-03"]
        self.img = synthetic_image(1024, 1024, seed=5)

    def test_profile_face_input_gets_the_profile_mask(self):
        lm = np.asarray(PROFILE_LM, dtype=np.float64)
        got = self.m.region_mask({"image": self.img, "landmarks": lm, "view": "profile"}, self.vc)
        want = regions.view_mask(self.vc, lm, (1024, 1024), "profile", SETTINGS["profile_widen_frac_of_W"])
        np.testing.assert_array_equal(got, want)
        front_region = regions.region_mask(self.vc["region"], lm, (1024, 1024))
        self.assertFalse(np.array_equal(got, front_region))

    def test_front_face_input_gets_the_front_mask(self):
        lm = np.asarray(FRONT_LM, dtype=np.float64)
        for fi in ({"image": self.img, "landmarks": lm, "view": "front"}, {"image": self.img, "landmarks": lm}):
            got = self.m.region_mask(fi, self.vc)
            np.testing.assert_array_equal(got, regions.view_mask(self.vc, lm, (1024, 1024), "front"))
            np.testing.assert_array_equal(got, regions.region_mask(self.vc["region"], lm, (1024, 1024)))

    def test_ai_runner_classes_inherit_the_view_aware_mask(self):
        self.assertIs(measure.LocalModelMethod.region_mask, base.Method.region_mask)
        methods = config.load_methods(visible_changes=VCS)
        for mid in ("B2", "QWEN21", "FLUX3K", "FLUX2K4"):
            cls = base.method_class(methods[mid]["runner"])
            self.assertIs(cls.region_mask, base.Method.region_mask, mid)


# ---------------- (b) worker 프로토콜이 장면을 넘긴다 ----------------
class WorkerViewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t6-worker-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cfg = copy_config_dir(self.tmp / "config")
        doc = json.loads((self.cfg / "methods.json").read_text(encoding="utf-8"))
        doc["methods"]["FAKE_V"] = FAKE
        (self.cfg / "methods.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")

    def test_profile_face_input_reaches_the_method_as_profile(self):
        c = worker.WorkerClient("FAKE_V", SETTINGS, config_dir=self.cfg, swap_reader=lambda: 0.0, allow_fake=True,
                                start_timeout_s=60, job_timeout_s=60, stderr_path=self.tmp / "stderr.log",
                                tmp_root=self.tmp)
        img = synthetic_image(256, 256, seed=7)
        scale = np.array([256 / 1024.0, 256 / 1024.0])
        with c:
            c.start()
            prof = c.generate({"image": img, "landmarks": np.asarray(PROFILE_LM) * scale, "view": "profile"},
                              "P-03", VCS["P-03"], PROMPT_P, 1)
            front = c.generate({"image": img, "landmarks": np.asarray(FRONT_LM) * scale}, "P-03", VCS["P-03"],
                               PROMPT_F, 1)
        self.assertTrue(prof["ok"], prof)
        self.assertEqual(prof["notes"]["view"], "profile")
        self.assertTrue(front["ok"], front)
        self.assertEqual(front["notes"]["view"], "front")   # "view" 가 없으면 정면


if __name__ == "__main__":
    unittest.main()

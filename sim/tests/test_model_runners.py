"""T8 테스트: AI 방법 러너(B2, QWEN21, FLUX3K, FLUX2K4), 모델 등록부, 연습 얼굴 측정(measure).

모든 이미지와 랜드마크는 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
진짜 모델은 읽지 않는다 (prepare 는 모델 폴더가 없는 경우만 부른다). 내려받기도, 네트워크도 없다.
측정 테스트는 테스트 대역(fake) 방법을 진짜 worker 프로세스로 돌리고, 임시 폴더에만 쓴다.
sim/models/ 아래 파일은 하나도 만들거나 바꾸거나 지우지 않는다 (모듈 시작과 끝에서 목록을 비교한다).
"""
import copy
import hashlib
import json
import os
import socket
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, SIM_DIR, copy_config_dir, make_temp_root, remove_temp_root, synthetic_image

import numpy as np

from simulator import config, measure, paths, worker
from simulator.methods import base

MODEL_PACKAGES = ("torch", "mflux", "diffusers", "mlx", "transformers")
RUNNER_MODULES = ("simulator.methods.sdxl_inpaint", "simulator.methods.flux2_klein",
                  "simulator.methods.qwen_image", "simulator.methods.flux3_klein")
AI_METHODS = ("B2", "QWEN21", "FLUX3K", "FLUX2K4")
SETTINGS = config.load_settings()
VCS = config.load_visible_changes()
METHODS = config.load_methods(visible_changes=VCS)
OFFLINE = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1"}


# ---------------------------------------------------------------- sim/models 보호 검사
def models_snapshot():
    """sim/models 아래 모든 파일과 폴더의 (경로, 크기, 수정 시각) 목록. 읽기만 한다."""
    root = paths.MODELS_DIR
    if not root.exists():
        return []
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            st = p.lstat()
            out.append((str(p.relative_to(root)), st.st_size, st.st_mtime_ns))
    return sorted(out)


_MODELS_BEFORE = None


def setUpModule():
    global _MODELS_BEFORE
    _MODELS_BEFORE = models_snapshot()


def tearDownModule():
    after = models_snapshot()
    if after != _MODELS_BEFORE:
        raise AssertionError("sim/models changed during T8 tests: %s"
                             % sorted(set(after) ^ set(_MODELS_BEFORE))[:10])


# ---------------------------------------------------------------- 네트워크 가드
class NetworkGuard:
    """소켓 연결 시도를 모두 막고 센다. 연결 시도가 있으면 테스트가 실패한다."""

    def __init__(self):
        self.attempts = []
        self._patches = []

    def _fail(self, *args, **kwargs):
        self.attempts.append(args[1:] if len(args) > 1 else args)
        raise OSError("network access blocked by the T8 test guard")

    def __enter__(self):
        guard = self

        def connect(sock, address):
            return guard._fail(sock, address)

        def create_connection(address, *a, **kw):
            return guard._fail(None, address)
        for target, new in (("socket.socket.connect", connect), ("socket.socket.connect_ex", connect),
                            ("socket.create_connection", create_connection)):
            p = mock.patch(target, new)
            p.start()
            self._patches.append(p)
        return self

    def __exit__(self, *exc):
        for p in reversed(self._patches):
            p.stop()
        return False


# ---------------------------------------------------------------- 가상 얼굴
def face_stub_landmarks():
    """가상 랜드마크: s3 stub 위에 입술과 콧대 점을 그럴듯한 자리에 놓는다 (FICTIONAL)."""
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


def fictional_face(size=512):
    return {"face_id": "fictional-test-face", "image": synthetic_image(size, size, seed=11),
            "landmarks": face_stub_landmarks() * (size / 1024.0)}


# ---------------------------------------------------------------- 1. import 가 가볍다
class ImportTest(unittest.TestCase):
    def test_runner_modules_do_not_import_model_packages(self):
        code = ("import sys, json; sys.path.insert(0, %r)\n"
                "import importlib\n"
                "mods = %r\n"
                "for m in mods: importlib.import_module(m)\n"
                "import simulator.measure\n"
                "from simulator.methods import base\n"
                "classes = [base.method_class(m).__name__ for m in mods]\n"
                "print(json.dumps({'loaded': [p for p in %r if p in sys.modules], 'classes': classes}))"
                % (str(SIM_DIR), RUNNER_MODULES, MODEL_PACKAGES))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                             cwd=str(SIM_DIR), env=dict(os.environ, **OFFLINE))
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(res["loaded"], [])
        self.assertEqual(res["classes"], ["SdxlInpaint", "Flux2Klein4B", "QwenImage21", "Flux3ImageKlein"])

    def test_methods_json_runners_find_these_classes(self):
        for mid in AI_METHODS:
            cls = base.method_class(METHODS[mid]["runner"])
            self.assertTrue(issubclass(cls, measure.LocalModelMethod), mid)


# ---------------------------------------------------------------- 2. 모델 폴더가 없으면
class MissingModelTest(unittest.TestCase):
    def setUp(self):
        self.root = make_temp_root("sim-t8-models-")
        self.addCleanup(remove_temp_root, self.root)
        self.empty_models = self.root / "models"
        self.empty_models.mkdir()

    def prepare_error(self, mid, models_root):
        m = base.make_method(mid, METHODS[mid], SETTINGS)
        m.models_root = models_root
        before = set(sys.modules)
        with mock.patch.dict(os.environ, OFFLINE), NetworkGuard() as guard:
            with self.assertRaises(measure.ModelMissing) as cm:
                m.prepare()
            self.assertEqual(guard.attempts, [], "a network connection was attempted")
            for k, v in OFFLINE.items():
                self.assertEqual(os.environ.get(k), v)
        new = set(sys.modules) - before
        self.assertEqual([p for p in MODEL_PACKAGES if p in new], [])
        self.assertFalse(m.prepared)
        return cm.exception

    def test_each_method_names_the_model_and_asks_for_approval(self):
        for mid in AI_METHODS:
            with self.subTest(method=mid):
                e = self.prepare_error(mid, self.empty_models)
                folder = METHODS[mid]["model_folder"]
                text = str(e)
                self.assertIn(mid, text)
                self.assertIn("register entry %r" % folder, text)
                self.assertIn("owner's approval", text)
                self.assertIn("nothing was downloaded", text)
                self.assertEqual(e.register_key, folder)
                self.assertEqual(e.error_key, "error.E_MODEL_MISSING")
                self.assertFalse((self.empty_models / folder).exists())   # 폴더를 만들지 않았다

    def test_awaiting_models_are_missing_in_the_real_models_folder(self):
        # QWEN21 / FLUX3K 는 아직 내려받지 않았다: 진짜 sim/models 로도 같은 오류 (아무것도 만들지 않음)
        for mid in ("QWEN21", "FLUX3K"):
            if (paths.MODELS_DIR / METHODS[mid]["model_folder"]).exists():
                self.skipTest("%s folder exists on this machine" % mid)
            with self.subTest(method=mid):
                self.prepare_error(mid, None)

    def test_incomplete_folder_is_reported(self):
        (self.empty_models / "sdxl-inpaint").mkdir()
        e = self.prepare_error("B2", self.empty_models)
        self.assertIn("incomplete", str(e))
        self.assertIn("unet/diffusion_pytorch_model.fp16.safetensors", str(e))

    def test_unknown_folder_says_no_register_entry(self):
        entry = dict(METHODS["FLUX2K4"], model_folder="not-registered-test-folder")
        m = base.make_method("FLUX2K4", entry, SETTINGS)
        m.models_root = self.empty_models
        with NetworkGuard():
            with self.assertRaises(measure.ModelMissing) as cm:
                m.prepare()
        self.assertIn("no register entry", str(cm.exception))
        self.assertIn("owner's approval", str(cm.exception))

    def test_on_disk_models_pass_the_folder_check_without_loading(self):
        # B2 와 FLUX2K4 는 이 Mac 에 있다: 폴더 검사만 한다 (모델은 읽지 않는다)
        for mid in ("B2", "FLUX2K4"):
            if not (paths.MODELS_DIR / METHODS[mid]["model_folder"]).is_dir():
                self.skipTest("%s weights are not on this machine" % mid)
            with self.subTest(method=mid):
                p = measure.require_model_folder(mid, METHODS[mid])
                self.assertEqual(p, (paths.MODELS_DIR / METHODS[mid]["model_folder"]).resolve())

    def test_worker_reports_prepare_failed_for_a_missing_model(self):
        cfg = copy_config_dir(self.root / "config")
        c = worker.WorkerClient("QWEN21", SETTINGS, config_dir=cfg, swap_reader=lambda: 0.0,
                                start_timeout_s=120, stderr_path=self.root / "stderr.log", tmp_root=self.root)
        self.addCleanup(c.close)
        if (paths.MODELS_DIR / METHODS["QWEN21"]["model_folder"]).exists():
            self.skipTest("QWEN21 folder exists on this machine")
        with self.assertRaises(worker.WorkerStartError) as cm:
            c.start()
        self.assertEqual(cm.exception.reason, "prepare_failed")
        self.assertIn("ModelMissing", cm.exception.message)
        self.assertIn("owner's approval", cm.exception.message)


# ---------------------------------------------------------------- 3. 모델 등록부
class RegisterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(measure.DEFAULT_REGISTER_PATH.read_text(encoding="utf-8"))
        cls.reg = measure.load_register()

    def test_on_disk_entries_are_complete(self):
        on_disk = {k: e for k, e in self.reg.items() if e["status"] == measure.ON_DISK}
        self.assertEqual(set(on_disk), {"sdxl-inpaint", "flux2-klein-4b-4bit"})
        for key, e in on_disk.items():
            with self.subTest(model=key):
                for f in ("source", "revision", "license"):
                    self.assertTrue(e[f])
                self.assertRegex(e["revision"], r"^[0-9a-f]{40}$")
                self.assertEqual(e["size_bytes"], sum(f["size"] for f in e["files"]))
                weights = [f for f in e["files"] if f["path"].endswith(".safetensors")]
                self.assertGreaterEqual(len(weights), 3)
                for f in weights:
                    self.assertRegex(f["sha256"], r"^[0-9a-f]{64}$")
                    self.assertTrue(f["weight"])
        self.assertTrue(on_disk["flux2-klein-4b-4bit"]["community_build"])
        self.assertIn("D35a", on_disk["flux2-klein-4b-4bit"]["exception"])
        self.assertEqual(on_disk["flux2-klein-4b-4bit"]["revision"], "1cebb9b45c21ece14a42615b16bf5fa4de9b56da")
        self.assertEqual(on_disk["sdxl-inpaint"]["revision"], "115134f363124c53c7d878647567d04daf26e41e")

    def test_awaiting_entries(self):
        for key in ("qwen-image-2.1-4bit", "flux3-image-klein-4bit"):
            e = self.reg[key]
            self.assertEqual(e["status"], measure.AWAITING_APPROVAL)
            self.assertEqual(e["files"], [])
            self.assertTrue(e["source"] and e["license"])

    def test_every_ai_method_has_its_register_entry(self):
        for mid in AI_METHODS:
            e = self.reg.get(METHODS[mid]["model_folder"])
            self.assertIsNotNone(e, mid)
            self.assertIn(mid, e["methods"])

    def test_sdxl_hashes_match_the_sha256sums_file(self):
        sums_path = paths.MODELS_DIR / "sdxl-inpaint" / "SHA256SUMS"
        if not sums_path.is_file():
            self.skipTest("SHA256SUMS not on this machine")
        sums = dict(reversed(line.split()) for line in sums_path.read_text().splitlines() if line.strip())
        for f in self.reg["sdxl-inpaint"]["files"]:
            self.assertEqual(sums[f["path"]], f["sha256"], f["path"])

    def test_files_on_disk_have_the_registered_sizes(self):
        for key, e in self.reg.items():
            if e["status"] == measure.ON_DISK:
                if not (paths.MODELS_DIR / key).is_dir():
                    continue
                self.assertEqual(measure.check_on_disk(e), [], key)

    def broken(self, change):
        doc = copy.deepcopy(self.doc)
        change(doc["models"])
        with self.assertRaises(config.ConfigError) as cm:
            measure.validate_register(doc)
        return cm.exception

    def test_validator_rejects_bad_entries(self):
        def drop_sha(m):
            del m["flux2-klein-4b-4bit"]["files"][1]["sha256"]
        self.assertIn("sha256", self.broken(drop_sha).field)

        def no_license(m):
            m["sdxl-inpaint"]["license"] = ""
        self.assertIn("license", self.broken(no_license).field)

        def awaiting_with_hashes(m):
            m["qwen-image-2.1-4bit"]["files"] = [dict(m["sdxl-inpaint"]["files"][0])]
        self.assertIn("files", self.broken(awaiting_with_hashes).field)

        def wrong_size(m):
            m["sdxl-inpaint"]["size_bytes"] += 1
        self.assertIn("size_bytes", self.broken(wrong_size).field)

        def no_revision(m):
            m["flux2-klein-4b-4bit"]["revision"] = None
        self.assertIn("revision", self.broken(no_revision).field)

        def no_weights(m):
            m["sdxl-inpaint"]["files"] = [f for f in m["sdxl-inpaint"]["files"] if not f["weight"]]
            m["sdxl-inpaint"]["size_bytes"] = sum(f["size"] for f in m["sdxl-inpaint"]["files"])
        self.assertIn("files", self.broken(no_weights).field)

        def bad_status(m):
            m["sdxl-inpaint"]["status"] = "downloaded"
        self.assertIn("status", self.broken(bad_status).field)

    def test_verify_hashes_reads_and_compares(self):
        # 가상 모델 폴더 (FICTIONAL) 에서 해시 비교 기능만 확인한다
        root = make_temp_root("sim-t8-hash-")
        self.addCleanup(remove_temp_root, root)
        (root / "m").mkdir()
        data = b"FICTIONAL weights"
        (root / "m" / "w.safetensors").write_bytes(data)
        e = {"model_folder": "m", "files": [{"path": "w.safetensors", "size": len(data),
                                             "sha256": hashlib.sha256(data).hexdigest(), "weight": True}]}
        self.assertEqual(measure.verify_hashes(e, root), [])
        self.assertEqual(measure.check_on_disk(e, root), [])
        e["files"][0]["sha256"] = "0" * 64
        self.assertEqual(measure.verify_hashes(e, root), ["w.safetensors"])


# ---------------------------------------------------------------- 4. methods.json 의 run_locally 쓰기
class SetRunLocallyTest(unittest.TestCase):
    def test_only_that_value_changes_and_the_real_file_is_untouched(self):
        real = SIM_DIR / "methods.json"
        real_hash = hashlib.sha256(real.read_bytes()).hexdigest()
        root = make_temp_root("sim-t8-methods-")
        self.addCleanup(remove_temp_root, root)
        cfg = copy_config_dir(root / "config")
        p = cfg / "methods.json"
        old = p.read_text(encoding="utf-8")
        methods = measure.set_run_locally(p, "FLUX2K4", False)
        self.assertIs(methods["FLUX2K4"]["run_locally"], False)
        new = p.read_text(encoding="utf-8")
        self.assertEqual(len(new.splitlines()), len(old.splitlines()))
        changed = [(a, b) for a, b in zip(old.splitlines(), new.splitlines()) if a != b]
        self.assertEqual(len(changed), 1)
        self.assertIn('"run_locally": false', changed[0][1])
        doc = json.loads(new)
        for mid in METHODS:
            if mid != "FLUX2K4":
                self.assertIsNone(doc["methods"][mid]["run_locally"])
        measure.set_run_locally(p, "B2", True)
        self.assertIs(config.load_methods(p)["B2"]["run_locally"], True)
        self.assertEqual(sorted(x.name for x in cfg.iterdir()), sorted(config.CONFIG_FILES.values()))  # 임시 파일 없음
        with self.assertRaises(measure.MeasureError):
            measure.set_run_locally(p, "NOPE", True)
        self.assertEqual(hashlib.sha256(real.read_bytes()).hexdigest(), real_hash)


# ---------------------------------------------------------------- 5. 측정
FAKE_TEMPLATE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake:FakeWholeChange", "process": "worker",
    "model_folder": "fake-none", "working_size": 256, "steps": None, "guidance": None, "quantization": None,
    "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": None, "settings_source": FICTIONAL,
}
FAKES = {
    "FAKE_M": {},
    "FAKE_M_RAISE": {"runner": "simulator.methods.fake:FakeRaise"},
    "FAKE_M_EXIT": {"runner": "simulator.methods.fake:FakeExit", "fake_exit_code": 9},
}


class InjectedClient(worker.WorkerClient):
    """진짜 worker 를 쓰되, 결과의 gen_seconds 를 정해진 값으로 바꾼다 (느린 모델 흉내, 테스트 전용)."""

    inject_seconds = None

    def generate(self, *a, **kw):
        r = super().generate(*a, **kw)
        if self.inject_seconds is not None and r.get("ok"):
            r["gen_seconds"] = self.inject_seconds
        return r


def injected(seconds):
    def factory(*a, **kw):
        c = InjectedClient(*a, **kw)
        c.inject_seconds = seconds
        return c
    return factory


def swap_sequence(first, rest):
    """첫 읽기(기준값)는 first, 그 뒤는 rest 를 돌려주는 가짜 swap 읽기 함수."""
    calls = {"n": 0}

    def read():
        calls["n"] += 1
        return first if calls["n"] == 1 else rest
    return read


class MeasureTest(unittest.TestCase):
    def setUp(self):
        self.root = make_temp_root("sim-t8-measure-")
        self.addCleanup(remove_temp_root, self.root)
        self.cfg = copy_config_dir(self.root / "config")
        doc = json.loads((self.cfg / "methods.json").read_text(encoding="utf-8"))
        for mid, extra in FAKES.items():
            e = dict(FAKE_TEMPLATE)
            e.update(extra)
            doc["methods"][mid] = e
        (self.cfg / "methods.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        self.mpath = self.root / "measurements.json"
        self.mpath.write_text(json.dumps(measure.empty_measurements()), encoding="utf-8")
        self.real_measurements = (SIM_DIR / "measurements.json").read_bytes()
        self.real_methods = (SIM_DIR / "methods.json").read_bytes()

    def tearDown(self):
        # 진짜 sim/measurements.json 과 sim/methods.json 은 그대로다
        self.assertEqual((SIM_DIR / "measurements.json").read_bytes(), self.real_measurements)
        self.assertEqual((SIM_DIR / "methods.json").read_bytes(), self.real_methods)

    def run_measure(self, mid="FAKE_M", swap=None, **kw):
        kw.setdefault("worker_options", {"swap_reader": lambda: 100.0, "start_timeout_s": 60,
                                         "job_timeout_s": 60, "stderr_path": self.root / "stderr.log",
                                         "tmp_root": self.root})
        return measure.measure(mid, visible_change_id="P-03", edit_prompt="FICTIONAL test prompt",
                               config_dir=self.cfg, measurements_path=self.mpath, face_input=fictional_face(),
                               swap_reader=swap or (lambda: 1500.0), sample_interval_s=0.05, allow_fake=True, **kw)

    def run_locally(self, mid):
        return json.loads((self.cfg / "methods.json").read_text(encoding="utf-8"))["methods"][mid]["run_locally"]

    def saved(self):
        return json.loads(self.mpath.read_text(encoding="utf-8"))["measurements"]

    def test_within_limits_writes_numbers_and_sets_true(self):
        rec = self.run_measure()
        self.assertEqual(rec["status"], "ok")
        self.assertIs(rec["run_locally"], True)
        self.assertEqual(rec["verdict"], measure.RUNS_LOCALLY)
        self.assertEqual(rec["exceeded"], [])
        self.assertIs(self.run_locally("FAKE_M"), True)
        saved = self.saved()
        self.assertEqual(len(saved), 1)
        s = saved[0]
        for k in ("gen_seconds", "peak_memory_mb", "peak_rss_mb", "swap_growth_mb", "swap_before_mb",
                  "swap_max_mb", "prepare_seconds", "wall_seconds"):
            self.assertIsNotNone(s[k], k)
        self.assertEqual(s["swap_growth_mb"], 0.0)
        self.assertEqual(s["face_id"], "fictional-test-face")
        self.assertEqual(s["working_size"], 256)
        self.assertEqual(s["seed"], SETTINGS["base_seed"])
        self.assertEqual(s["limits"], SETTINGS["measure_limits"])
        self.assertTrue(s["methods_updated"])

    def test_slow_result_sets_false(self):
        rec = self.run_measure(client_factory=injected(SETTINGS["measure_limits"]["slow_s"] + 1))
        self.assertEqual(rec["status"], "ok")
        self.assertEqual(rec["exceeded"], [measure.EXCEEDED_SLOW])
        self.assertIs(rec["run_locally"], False)
        self.assertEqual(rec["verdict"], measure.NOT_RUN_LOCALLY)
        self.assertIs(self.run_locally("FAKE_M"), False)
        self.assertEqual(self.saved()[0]["gen_seconds"], SETTINGS["measure_limits"]["slow_s"] + 1)

    def test_swap_growth_sets_false(self):
        limit = SETTINGS["measure_limits"]["swap_growth_mb"]
        rec = self.run_measure(swap=swap_sequence(100.0, 100.0 + limit + 1))
        self.assertEqual(rec["exceeded"], [measure.EXCEEDED_SWAP])
        self.assertEqual(rec["swap_growth_mb"], limit + 1)
        self.assertIs(rec["run_locally"], False)
        self.assertIs(self.run_locally("FAKE_M"), False)

    def test_true_after_false_when_measured_again_within_limits(self):
        self.run_measure(client_factory=injected(10_000))
        self.assertIs(self.run_locally("FAKE_M"), False)
        self.run_measure()
        self.assertIs(self.run_locally("FAKE_M"), True)
        self.assertEqual(len(self.saved()), 2)

    def test_judge_limits_are_strict(self):
        lim = SETTINGS["measure_limits"]
        self.assertEqual(measure.judge(lim["slow_s"], lim["swap_growth_mb"], lim), ([], True))
        self.assertEqual(measure.judge(lim["slow_s"] + 0.1, 0, lim), (["slow"], False))
        self.assertEqual(measure.judge(1, lim["swap_growth_mb"] + 0.1, lim), (["swap"], False))
        self.assertEqual(measure.judge(None, None, lim, worker_died=True), (["worker_exit"], False))
        self.assertEqual(measure.judge(None, None, lim, timed_out=True), (["slow"], False))

    def test_worker_exit_sets_false(self):
        rec = self.run_measure("FAKE_M_EXIT")
        self.assertEqual(rec["status"], "failed")
        self.assertEqual(rec["reason"], worker.WORKER_EXIT)
        self.assertIn(measure.EXCEEDED_WORKER_EXIT, rec["exceeded"])
        self.assertIs(self.run_locally("FAKE_M_EXIT"), False)

    def test_error_is_recorded_but_not_judged(self):
        rec = self.run_measure("FAKE_M_RAISE")
        self.assertEqual((rec["status"], rec["reason"]), ("failed", "error"))
        self.assertIsNone(rec["run_locally"])
        self.assertEqual(rec["verdict"], measure.UNDECIDED)
        self.assertFalse(rec["methods_updated"])
        self.assertIsNone(self.run_locally("FAKE_M_RAISE"))
        self.assertEqual(len(self.saved()), 1)

    def test_high_swap_at_start_is_not_judged(self):
        opts = {"swap_reader": lambda: 5000.0, "stderr_path": self.root / "stderr.log", "tmp_root": self.root}
        rec = self.run_measure(worker_options=opts)
        self.assertEqual((rec["status"], rec["reason"]), ("not_started", "swap_high"))
        self.assertIsNone(self.run_locally("FAKE_M"))

    def test_missing_model_start_failure_is_not_judged(self):
        opts = {"swap_reader": lambda: 0.0, "start_timeout_s": 120, "stderr_path": self.root / "stderr.log",
                "tmp_root": self.root}
        if (paths.MODELS_DIR / METHODS["QWEN21"]["model_folder"]).exists():
            self.skipTest("QWEN21 folder exists on this machine")
        rec = measure.measure("QWEN21", config_dir=self.cfg, measurements_path=self.mpath,
                              face_input=fictional_face(768), swap_reader=lambda: 0.0, sample_interval_s=0.05,
                              worker_options=opts)
        self.assertEqual((rec["status"], rec["reason"], rec["detail"]), ("failed", "start_failed", "prepare_failed"))
        self.assertIn("owner's approval", rec["message"])
        self.assertIsNone(self.run_locally("QWEN21"))
        self.assertEqual(rec["cell"], "P-01.QWEN21")   # 방법의 첫 셀과 그 프롬프트를 쓴다

    def test_write_methods_false_leaves_methods_json(self):
        before = (self.cfg / "methods.json").read_bytes()
        rec = self.run_measure(write_methods=False)
        self.assertIs(rec["run_locally"], True)
        self.assertFalse(rec["methods_updated"])
        self.assertEqual((self.cfg / "methods.json").read_bytes(), before)

    def test_method_a_and_unknown_are_refused(self):
        with self.assertRaises(measure.MeasureError):
            measure.measure("A", config_dir=self.cfg, measurements_path=self.mpath, face_input=fictional_face())
        with self.assertRaises(measure.MeasureError):
            measure.measure("NOPE", config_dir=self.cfg, measurements_path=self.mpath, face_input=fictional_face())
        self.assertEqual(self.saved(), [])

    def test_practice_face_from_registry(self):
        # 가상 연습 얼굴을 임시 데이터 루트에 둔다 (FICTIONAL; 진짜 연습 얼굴 이미지가 아님)
        from PIL import Image
        reg = json.loads((SIM_DIR / "face_registry.json").read_text(encoding="utf-8"))
        for f in reg["faces"]:
            if f["role"] == "practice":
                f.update(status="approved", image_sha256="0" * 64,
                         owner_checks={"adult_looking": True, "not_real_person": True})
                practice_id = f["id"]
        face = fictional_face(512)
        folder = paths.face_input_dir(practice_id, self.root)
        folder.mkdir(parents=True)
        Image.fromarray(face["image"]).save(folder / "image.png")
        (folder / "landmarks.json").write_text(json.dumps({"count": 478, "size": 512,
                                                           "landmarks": face["landmarks"].tolist()}))
        rec = measure.measure("FAKE_M", visible_change_id="P-03", edit_prompt="FICTIONAL test prompt",
                              config_dir=self.cfg, measurements_path=self.mpath, root=self.root, registry_doc=reg,
                              swap_reader=lambda: 0.0, sample_interval_s=0.05, allow_fake=True,
                              worker_options={"swap_reader": lambda: 0.0, "stderr_path": self.root / "stderr.log",
                                              "tmp_root": self.root})
        self.assertEqual(rec["face_id"], practice_id)
        self.assertEqual(rec["status"], "ok")

    def test_committed_measurements_file_is_valid(self):
        doc = measure.load_measurements(SIM_DIR / "measurements.json")
        self.assertEqual(doc["format_version"], 1)
        self.assertIsInstance(doc["measurements"], list)


if __name__ == "__main__":
    unittest.main()

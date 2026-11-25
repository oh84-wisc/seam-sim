"""T7 테스트: LoRA 방법 러너 FLUX2K4L / FLUX2K9L (klein + 편집 LoRA) 와 worker 의 LoRA 옵션.

진짜 mlx / mflux / torch 는 부르지 않는다: 가짜 모듈을 sys.modules 에 잠깐 넣고, 받은 인자만 기록한다.
LoRA 체크포인트는 가상(FICTIONAL) 바이트로 만든 임시 파일이고, 등록부도 임시 사본이다.
sim/models/ 와 sim/model_register.json 은 읽기만 한다 (worker 테스트의 '등록 안 됨' 경우만 진짜 등록부를 읽는다).
"""
import copy
import json
import os
import subprocess
import sys
import types
import unittest
from unittest import mock

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, SIM_DIR, copy_config_dir, make_temp_root, remove_temp_root

import numpy as np

from simulator import config, lora_register, measure, worker
from simulator.methods import base
from simulator.methods.flux2_klein_9b_lora import Flux2Klein9BLora
from simulator.methods.flux2_klein_lora import Flux2Klein4BLora, LoraPrepareError

SETTINGS = config.load_settings()
METHODS = config.load_methods()
REAL_REGISTER = SIM_DIR / "model_register.json"
MODEL_PACKAGES = ("torch", "mflux", "mlx")
RUNNERS = {"FLUX2K4L": ("simulator.methods.flux2_klein_lora", "FLUX2K4"),
           "FLUX2K9L": ("simulator.methods.flux2_klein_9b_lora", "FLUX2K9")}
OFFLINE = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1"}


def lora_entry(mid):
    """바탕 방법을 베낀 가상 LoRA 방법 항목 (methods.json 에 T8 이 넣을 모양과 같다)."""
    runner, base_id = RUNNERS[mid]
    e = copy.deepcopy(METHODS[base_id])
    e.update(runner=runner, edit_lora=True, base_method=base_id, name_key="method.%s.name" % mid,
             settings_source=FICTIONAL)
    return e


def fake_modules(calls):
    """가짜 mlx.core, mflux 모듈. 모델 클래스가 받은 인자와 부른 것을 calls 에 적는다."""
    mx = types.ModuleType("mlx.core")
    mx.set_cache_limit = lambda n: calls.append(("set_cache_limit", n))
    mx.clear_cache = lambda: None
    mx.get_peak_memory = lambda: 3 * 1024 * 1024
    mx.reset_peak_memory = lambda: None
    mlx = types.ModuleType("mlx")
    mlx.core = mx

    class FakeModelConfig:
        @staticmethod
        def flux2_klein_4b():
            return "cfg-4b"

        @staticmethod
        def flux2_klein_9b():
            return "cfg-9b"

    class FakeRegistry:
        def register(self, cb):
            calls.append(("register", type(cb).__name__))

    class FakeKleinEdit:
        def __init__(self, **kw):
            calls.append(("model_init", kw))
            self.callbacks = FakeRegistry()
            self.text_encoder = "loaded"

        def generate_image(self, **kw):
            calls.append(("generate_image", kw))
            return types.SimpleNamespace(image=np.full((8, 8, 3), 7, dtype=np.uint8))

    class FakeMemorySaver:
        def __init__(self, **kw):
            calls.append(("memory_saver", kw["keep_transformer"], kw["num_seeds"]))

    saver = types.ModuleType("mflux.callbacks.instances.memory_saver")
    saver.MemorySaver = FakeMemorySaver
    cfg = types.ModuleType("mflux.models.common.config")
    cfg.ModelConfig = FakeModelConfig
    variants = types.ModuleType("mflux.models.flux2.variants")
    variants.Flux2KleinEdit = FakeKleinEdit
    return {"mlx": mlx, "mlx.core": mx, "mflux.models.common.config": cfg,
            "mflux.models.flux2.variants": variants, "mflux.callbacks.instances.memory_saver": saver}


class LoraFixture(unittest.TestCase):
    """임시 models 폴더에 가상 LoRA 체크포인트 둘(P-01x4B, P-01x9B)을 만들고 임시 등록부에 등록한다."""

    def setUp(self):
        self.root = make_temp_root("sim-t7-lora-")
        self.addCleanup(remove_temp_root, self.root)
        self.models = self.root / "models"
        self.base_dir = self.root / "base-model"   # 바탕 모델 폴더 대신 (모델은 읽지 않는다)
        self.base_dir.mkdir()
        doc = json.loads(REAL_REGISTER.read_text(encoding="utf-8"))
        # 진짜로 학습해 등록한 LoRA 는 빼고, 테스트용 가짜 LoRA 만 둔다
        doc["edit_loras"] = {}
        for folder, vc, bm in (("P-01x4B", "P-01", "FLUX2K4"), ("P-01x9B", "P-01", "FLUX2K9")):
            d = self.models / folder
            d.mkdir(parents=True)
            (d / (folder + ".safetensors")).write_bytes(("FICTIONAL test LoRA %s" % folder).encode())
            (d / "run-summary.json").write_text('{"_note": "%s"}' % FICTIONAL, encoding="utf-8")
            doc["edit_loras"][folder] = lora_register.make_entry(doc, folder, vc, bm, models_root=self.models,
                                                                 today="2026-11-23")
        self.register = self.root / "model_register.json"
        self.register.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        lora_register.load_lora_register(self.register)   # 임시 등록부도 규칙에 맞는다

    def make(self, mid="FLUX2K4L", folder=None, file=None, strength=0.8, vc="P-01"):
        folder = folder or ("P-01x4B" if mid == "FLUX2K4L" else "P-01x9B")
        e = lora_entry(mid)
        e["lora"] = {"folder": folder, "file": file or (folder + ".safetensors"), "strength": strength,
                     "visible_change": vc}
        m = base.make_method(mid, e, SETTINGS)
        m.models_root = self.models
        m.register_path = self.register
        return m

    def prepare(self, m, calls):
        """가짜 mflux 로 prepare. 바탕 모델 폴더 확인은 임시 폴더를 돌려주게 바꾼다 (부른 횟수를 센다)."""
        folder_calls = self.folder_calls = []   # 오류로 끝나도 셀 수 있게 객체에 둔다

        def fake_folder(*a, **kw):
            folder_calls.append(a)
            return self.base_dir
        with mock.patch.dict(sys.modules, fake_modules(calls)), \
                mock.patch.object(measure, "require_model_folder", fake_folder):
            info = m.prepare()
        return info, folder_calls

    @staticmethod
    def move_away(p):
        """체크포인트 파일을 다른 이름으로 옮긴다 (임시 폴더 안: 파일이 없어진 것과 같다)."""
        p.rename(p.with_name("moved-away.bin"))

    def prepare_error(self, m):
        calls = []
        with self.assertRaises(LoraPrepareError) as cm:
            self.prepare(m, calls)
        self.assertFalse(m.prepared)
        self.assertEqual([c for c in calls if c[0] == "model_init"], [])   # 모델을 만들지 않았다
        self.assertEqual(self.folder_calls, [])   # LoRA 확인이 모델 폴더 확인보다 먼저다
        return cm.exception


# ---------------------------------------------------------------- AC-2.5 / 스토리 33
class PrepareAndGenerateTest(LoraFixture):
    def generate(self, m, calls, vc_id="P-01"):
        m.region_mask = lambda face_input, vc: np.zeros((8, 8), dtype=bool)
        face = {"image": np.zeros((8, 8, 3), dtype=np.uint8), "landmarks": np.zeros((478, 2)), "view": "front"}
        with mock.patch.dict(sys.modules, fake_modules(calls)):
            return m.generate(face, vc_id, {}, "fictional test prompt", 1)

    def test_4b_passes_the_registered_absolute_path_and_strength(self):
        m = self.make("FLUX2K4L", strength=0.8)
        calls = []
        info, folder_calls = self.prepare(m, calls)
        self.assertEqual(len(folder_calls), 1)   # 보통의 모델 폴더 확인도 했다
        want = (self.models / "P-01x4B" / "P-01x4B.safetensors").resolve()
        init = [c[1] for c in calls if c[0] == "model_init"]
        self.assertEqual(len(init), 1)
        self.assertEqual(init[0]["lora_paths"], [str(want)])
        self.assertTrue(os.path.isabs(init[0]["lora_paths"][0]))
        self.assertEqual(init[0]["lora_scales"], [0.8])
        self.assertEqual(init[0]["model_config"], "cfg-4b")
        self.assertEqual(init[0]["model_path"], str(self.base_dir))
        self.assertFalse(info["low_ram"])
        self.assertEqual((info["lora_folder"], info["lora_file"], info["lora_strength"]),
                         ("P-01x4B", "P-01x4B.safetensors", 0.8))
        raw = self.generate(m, calls)
        self.assertEqual(raw.shape, (8, 8, 3))
        self.assertEqual(len([c for c in calls if c[0] == "generate_image"]), 1)
        # 스토리 33: 메모에 체크포인트와 강도
        self.assertEqual(m.last_notes["lora_folder"], "P-01x4B")
        self.assertEqual(m.last_notes["lora_file"], "P-01x4B.safetensors")
        self.assertEqual(m.last_notes["lora_strength"], 0.8)

    def test_9b_keeps_low_ram_and_attaches_the_memory_saver(self):
        m = self.make("FLUX2K9L", strength=1.25)
        self.assertTrue(m.low_ram)
        calls = []
        info, _ = self.prepare(m, calls)
        init = [c[1] for c in calls if c[0] == "model_init"]
        self.assertEqual(init[0]["lora_paths"], [str((self.models / "P-01x9B" / "P-01x9B.safetensors").resolve())])
        self.assertEqual(init[0]["lora_scales"], [1.25])
        self.assertEqual(init[0]["model_config"], "cfg-9b")
        self.assertTrue(info["low_ram"])
        # 기본 방법(FLUX2K9)과 똑같이: 기록기 먼저, 그다음 MemorySaver
        self.assertEqual([c for c in calls if c[0] in ("register", "memory_saver")],
                         [("register", "PeakBeforeLoop"), ("memory_saver", True, 1), ("register", "FakeMemorySaver")])
        self.generate(m, calls)
        self.assertTrue(m.last_notes["low_ram"])
        self.assertEqual((m.last_notes["lora_file"], m.last_notes["lora_strength"]), ("P-01x9B.safetensors", 1.25))

    def test_9b_reload_after_release_passes_the_lora_again(self):
        m = self.make("FLUX2K9L")
        calls = []
        self.prepare(m, calls)
        m.model.text_encoder = None   # MemorySaver 가 텍스트 인코더를 내린 것 흉내
        del calls[:]
        self.generate(m, calls)
        init = [c[1] for c in calls if c[0] == "model_init"]
        self.assertEqual(len(init), 1)
        self.assertEqual(init[0]["lora_scales"], [0.8])
        self.assertTrue(m.last_notes["reloaded"])

    # AC-2.7 ---------------------------------------------------------------
    def test_p01_lora_asked_for_p03_is_not_supported(self):
        for mid in ("FLUX2K4L", "FLUX2K9L"):
            with self.subTest(method=mid):
                m = self.make(mid)
                calls = []
                self.prepare(m, calls)
                del calls[:]
                with self.assertRaises(base.NotSupported) as cm:
                    self.generate(m, calls, vc_id="P-03")
                self.assertIn("not supported", str(cm.exception))
                self.assertEqual([c for c in calls if c[0] == "generate_image"], [])
                # run_generate (worker 가 쓰는 길) 은 reason "not_supported" 로 바꾼다
                m.region_mask = lambda face_input, vc: np.zeros((8, 8), dtype=bool)
                face = {"image": np.zeros((8, 8, 3), dtype=np.uint8), "landmarks": np.zeros((478, 2))}
                r = base.run_generate(m, face, "P-03", {}, "fictional test prompt", 1)
                self.assertEqual((r["ok"], r["reason"]), (False, "not_supported"))


# ---------------------------------------------------------------- AC-2.6
class PrepareRefusesTest(LoraFixture):
    def test_not_registered_folder(self):
        e = self.prepare_error(self.make("FLUX2K4L", folder="P-01x4B-unknown"))
        self.assertEqual((e.error_key, e.params, e.problem), ("error.E_LORA_NOT_REGISTERED", {}, "not_registered"))
        self.assertIn("not in the model register", str(e))

    def test_not_registered_file_in_a_registered_folder(self):
        e = self.prepare_error(self.make("FLUX2K4L", file="other.safetensors"))
        self.assertEqual(e.error_key, "error.E_LORA_NOT_REGISTERED")

    def test_registered_for_another_base_method(self):
        # 9B 용으로 등록된 LoRA 를 4B 방법에 쓰면 등록 안 됨
        e = self.prepare_error(self.make("FLUX2K4L", folder="P-01x9B"))
        self.assertEqual(e.error_key, "error.E_LORA_NOT_REGISTERED")
        self.assertIn("base method FLUX2K9, not FLUX2K4", str(e))

    def test_registered_for_another_visible_change(self):
        e = self.prepare_error(self.make("FLUX2K4L", vc="P-03"))
        self.assertEqual(e.error_key, "error.E_LORA_WRONG_CHANGE")
        self.assertEqual(e.params, {"expected": "P-01", "vc": "P-03"})

    def test_missing_file(self):
        self.move_away(self.models / "P-01x4B" / "P-01x4B.safetensors")
        e = self.prepare_error(self.make("FLUX2K4L"))
        self.assertEqual((e.error_key, e.params), ("error.E_LORA_MISSING", {"file": "P-01x4B.safetensors"}))
        self.assertIn("missing", str(e))

    def test_hash_differs(self):
        p = self.models / "P-01x9B" / "P-01x9B.safetensors"
        data = bytearray(p.read_bytes())
        data[0] ^= 1   # 크기는 같고 내용만 다르다 -> SHA-256 이 다르다
        p.write_bytes(bytes(data))
        e = self.prepare_error(self.make("FLUX2K9L"))
        self.assertEqual((e.error_key, e.params), ("error.E_LORA_HASH", {"file": "P-01x9B.safetensors"}))
        self.assertIn("SHA-256", str(e))

    def test_lora_check_runs_before_the_model_folder_check(self):
        m = self.make("FLUX2K4L", folder="P-01x4B-unknown")
        with mock.patch.object(measure, "require_model_folder", side_effect=AssertionError("called")):
            with self.assertRaises(LoraPrepareError):
                m.prepare()

    def test_no_lora_setting_is_refused(self):
        e = lora_entry("FLUX2K4L")
        m = base.make_method("FLUX2K4L", e, SETTINGS)
        m.register_path = self.register
        with self.assertRaises(LoraPrepareError) as cm:
            m.prepare()
        self.assertIn("needs a LoRA setting", str(cm.exception))
        for bad in (0, -1, True, "1.0"):
            with self.subTest(strength=bad):
                with self.assertRaises(LoraPrepareError):
                    self.make("FLUX2K4L", strength=bad).prepare()

    def test_error_params_fill_the_strings_file_text(self):
        # 화면 문장의 {file} 빈칸이 params 로 채워진다 (빈칸이 그대로 남지 않는다)
        strings = json.loads((SIM_DIR / "strings.json").read_text(encoding="utf-8"))
        self.move_away(self.models / "P-01x4B" / "P-01x4B.safetensors")
        e = self.prepare_error(self.make("FLUX2K4L"))
        for lang in ("ko", "en"):
            text = strings[lang][e.error_key].format(**e.params)
            self.assertIn("P-01x4B.safetensors", text)
            self.assertNotIn("{", text)


# ---------------------------------------------------------------- AC-2.10
class ImportTest(unittest.TestCase):
    def test_importing_both_runners_imports_no_model_package(self):
        code = ("import sys, json; sys.path.insert(0, %r)\n"
                "import simulator.methods.flux2_klein_lora, simulator.methods.flux2_klein_9b_lora\n"
                "from simulator.methods import base\n"
                "names = [base.method_class(r).__name__ for r in %r]\n"
                "print(json.dumps({'loaded': sorted(p for p in sys.modules if p.split('.')[0] in %r),"
                " 'classes': names}))"
                % (str(SIM_DIR), [r for r, _ in RUNNERS.values()], MODEL_PACKAGES))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                             cwd=str(SIM_DIR), env=dict(os.environ, **OFFLINE))
        self.assertEqual(out.returncode, 0, out.stderr)
        res = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(res["loaded"], [])
        self.assertEqual(res["classes"], ["Flux2Klein4BLora", "Flux2Klein9BLora"])

    def test_classes_extend_the_klein_runners(self):
        from simulator.methods.flux2_klein import Flux2Klein4B
        from simulator.methods.flux2_klein_9b import Flux2Klein9B
        self.assertTrue(issubclass(Flux2Klein4BLora, Flux2Klein4B))
        self.assertTrue(issubclass(Flux2Klein9BLora, Flux2Klein9B))
        self.assertFalse(Flux2Klein4BLora.low_ram)
        self.assertTrue(Flux2Klein9BLora.low_ram)


# ---------------------------------------------------------------- worker 의 LoRA 옵션
class WorkerLoraTest(unittest.TestCase):
    def setUp(self):
        self.root = make_temp_root("sim-t7-worker-")
        self.addCleanup(remove_temp_root, self.root)
        self.cfg = copy_config_dir(self.root / "config")
        path = self.cfg / "methods.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        for mid in RUNNERS:
            doc["methods"][mid] = lora_entry(mid)
        path.write_text(json.dumps(doc, indent=2), encoding="utf-8")

    def client(self, mid, lora):
        c = worker.WorkerClient(mid, SETTINGS, config_dir=self.cfg, swap_reader=lambda: 0.0, start_timeout_s=120,
                                stderr_path=self.root / "stderr.log", tmp_root=self.root, lora=lora)
        self.addCleanup(c.close)
        return c

    def test_command_line_carries_the_lora_setting(self):
        lora = {"folder": "P-01x9B", "file": "P-01x9B.safetensors", "strength": 0.75, "visible_change": "P-01"}
        cmd = self.client("FLUX2K9L", lora).command()
        i = cmd.index("--lora-folder")
        self.assertEqual(cmd[i:], ["--lora-folder", "P-01x9B", "--lora-file", "P-01x9B.safetensors",
                                   "--lora-strength", "0.75", "--lora-change", "P-01"])
        self.assertEqual(worker._parse_lora(cmd[cmd.index("simulator.worker") + 1:]),
                         dict(lora, strength=0.75))

    def test_without_the_option_the_command_is_unchanged(self):
        c = self.client("FLUX2K4", None)
        self.assertEqual(c.command()[1:], ["-m", "simulator.worker", "FLUX2K4", "--config-dir", str(self.cfg)])
        self.assertIsNone(worker._parse_lora(c.command()[3:]))

    def test_partial_lora_option_is_refused(self):
        with self.assertRaises(worker.WorkerError):
            self.client("FLUX2K4L", {"folder": "P-01x4B"})
        with self.assertRaises(ValueError):
            worker._parse_lora(["FLUX2K4L", "--lora-folder", "P-01x4B"])

    def test_worker_reports_prepare_failed_for_an_unregistered_lora(self):
        # 진짜 등록부(edit_loras 가 비어 있음)를 읽기만 한다: 등록되지 않은 LoRA 라서 모델을 읽기 전에 멈춘다
        reg = json.loads(REAL_REGISTER.read_text(encoding="utf-8"))
        folder = "P-01x4B-fictional-unregistered"
        self.assertNotIn(folder, reg["edit_loras"])
        c = self.client("FLUX2K4L", {"folder": folder, "file": folder + ".safetensors", "strength": 1.0,
                                     "visible_change": "P-01"})
        with self.assertRaises(worker.WorkerStartError) as cm:
            c.start()
        e = cm.exception
        self.assertEqual(e.reason, "prepare_failed")
        self.assertIn("LoraPrepareError", e.message)
        self.assertIn("not in the model register", e.message)
        self.assertEqual((e.error_key, e.params), ("error.E_LORA_NOT_REGISTERED", {}))

    def test_worker_reports_prepare_failed_without_a_lora_setting(self):
        c = self.client("FLUX2K9L", None)
        with self.assertRaises(worker.WorkerStartError) as cm:
            c.start()
        self.assertEqual(cm.exception.reason, "prepare_failed")
        self.assertIn("needs a LoRA setting", cm.exception.message)


class WorkerTempRegisterTest(LoraFixture):
    """missing / hash 도 진짜 worker 프로세스로 확인한다 (임시 등록부, 임시 models 폴더).

    WorkerClient 의 python 값으로 작은 시작 스크립트를 준다. 이 스크립트는 worker_main 을 부르기 전에
    LocalModelMethod.models_root / register_path 를 임시 경로로 바꾼다 (테스트 전용; 저장소 파일은 읽지도 바꾸지도 않는다).
    """

    def setUp(self):
        super().setUp()
        self.cfg = copy_config_dir(self.root / "config")
        path = self.cfg / "methods.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        for mid in RUNNERS:
            doc["methods"][mid] = lora_entry(mid)
        path.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        boot = self.root / "boot_worker.py"
        # 받는 인자: -m simulator.worker <방법 id> ... -> worker_main 에는 <방법 id> 부터 넘긴다
        boot.write_text("import sys\nfrom simulator import measure, worker\n"
                        "measure.LocalModelMethod.models_root = %r\n"
                        "measure.LocalModelMethod.register_path = %r\n"
                        "sys.exit(worker.worker_main(sys.argv[3:]))\n" % (str(self.models), str(self.register)),
                        encoding="utf-8")
        self.python = self.root / "python-temp-register"
        self.python.write_text('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, boot), encoding="utf-8")
        self.python.chmod(0o755)

    def start_error(self, mid, folder):
        c = worker.WorkerClient(mid, SETTINGS, config_dir=self.cfg, swap_reader=lambda: 0.0, start_timeout_s=120,
                                stderr_path=self.root / "stderr.log", tmp_root=self.root, python=str(self.python),
                                lora={"folder": folder, "file": folder + ".safetensors", "strength": 1.0,
                                      "visible_change": "P-01"})
        self.addCleanup(c.close)
        with self.assertRaises(worker.WorkerStartError) as cm:
            c.start()
        self.assertEqual(cm.exception.reason, "prepare_failed", cm.exception.message)
        return cm.exception

    def test_missing_file_reaches_the_client_with_key_and_params(self):
        self.move_away(self.models / "P-01x4B" / "P-01x4B.safetensors")
        e = self.start_error("FLUX2K4L", "P-01x4B")
        self.assertEqual((e.error_key, e.params), ("error.E_LORA_MISSING", {"file": "P-01x4B.safetensors"}))
        self.assertIn("missing", e.message)

    def test_hash_differs_reaches_the_client_with_key_and_params(self):
        p = self.models / "P-01x9B" / "P-01x9B.safetensors"
        p.write_bytes(p.read_bytes()[::-1])   # 같은 크기, 다른 내용
        e = self.start_error("FLUX2K9L", "P-01x9B")
        self.assertEqual((e.error_key, e.params), ("error.E_LORA_HASH", {"file": "P-01x9B.safetensors"}))

    def test_not_registered_with_the_temp_register(self):
        e = self.start_error("FLUX2K4L", "P-03x4B")
        self.assertEqual((e.error_key, e.params), ("error.E_LORA_NOT_REGISTERED", {}))


if __name__ == "__main__":
    unittest.main()

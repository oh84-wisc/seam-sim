"""T6 테스트: 방법 인터페이스와 찾기, 방법 A (AC-A8), worker 프로세스, swap 게이트, 오프라인 스위치, fake.

모든 이미지와 랜드마크는 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다. 모델을 읽지 않는다.
worker 테스트는 진짜 하위 프로세스를 띄우고, 임시 폴더에만 쓴다.
"""
import copy
import json
import subprocess
import sys
import time
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, SIM_DIR, copy_config_dir, make_temp_root, remove_temp_root, synthetic_image

import numpy as np

from simulator import compose, config, regions, worker
from simulator.methods import base, fake, method_a

MODEL_PACKAGES = ("torch", "mflux", "diffusers")
SETTINGS = config.load_settings()
VCS = config.load_visible_changes()
METHODS = config.load_methods(visible_changes=VCS)

# 테스트 대역 항목 (임시 설정 사본에만 넣는다; 진짜 methods.json 에는 절대 넣지 않는다)
FAKE_TEMPLATE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake", "process": "worker",
    "model_folder": "fake-none", "working_size": 256, "steps": None, "guidance": None, "quantization": None,
    "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": None, "settings_source": FICTIONAL,
}
FAKES = {
    "FAKE_WHOLE": {"runner": "simulator.methods.fake:FakeWholeChange"},
    "FAKE_RAISE_FIRST": {"runner": "simulator.methods.fake:FakeRaise", "fake_fail_calls": [1]},
    "FAKE_EXIT": {"runner": "simulator.methods.fake:FakeExit", "fake_exit_code": 7},
    "FAKE_ENV": {"runner": "simulator.methods.fake:FakeEnv"},
    "FAKE_HANG": {"runner": "simulator.methods.fake:FakeHang", "fake_sleep_s": 60},
    "FAKE_PREPARE_RAISE": {"runner": "simulator.methods.fake:FakePrepareRaise"},
    "FAKE_COUNT": {"runner": "simulator.methods.fake:FakeCounting"},
}


def fake_entry(extra):
    e = dict(FAKE_TEMPLATE)
    e.update(extra)
    return e


def face_stub_landmarks():
    """가상 랜드마크: s3 stub(얼굴 윤곽, 234, 454) 위에 입술과 콧대 점을 그럴듯한 자리에 놓는다 (FICTIONAL)."""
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


def stub_face(size=1024):
    return {"image": synthetic_image(size, size, seed=3), "landmarks": face_stub_landmarks()}


def geometry_for(vc_id, face):
    region = regions.region_mask(VCS[vc_id]["region"], face["landmarks"], size=face["image"].shape[:2])
    return compose.build_geometry(region, regions.face_width(face["landmarks"]), SETTINGS["D_frac_of_W"])


# ---------------- 찾기 (lookup) ----------------
class LookupTest(unittest.TestCase):
    def test_runner_name_finds_method_a(self):
        self.assertIs(base.method_class("simulator.methods.method_a"), method_a.MethodA)
        m = base.find_method(METHODS, "A", SETTINGS)
        self.assertIsInstance(m, method_a.MethodA)
        self.assertEqual(m.method_id, "A")

    def test_method_registered_only_in_a_config_dict_is_found(self):
        # 코드 변경 없이 설정 dict 에만 등록한 방법을 찾는다 (fake 모듈 = methods/ 안의 모듈)
        doc = {"methods": {"A": copy.deepcopy(METHODS["A"]),
                           "NEWONE": fake_entry({"runner": "simulator.methods.fake:FakeCounting"})}}
        ms = config.validate_methods(doc)
        m = base.find_method(ms, "NEWONE", SETTINGS, allow_fake=True)
        self.assertIsInstance(m, fake.FakeCounting)
        self.assertEqual(m.method_id, "NEWONE")
        self.assertEqual(m.entry["working_size"], 256)

    def test_fake_runner_refused_without_allow_fake(self):
        with self.assertRaises(base.UnknownRunner):
            base.method_class("simulator.methods.fake:FakeRaise")

    def test_bad_runner_names_refused(self):
        for runner in ("os.path", "simulator.methods.no_such_module", "simulator.methods.method_a:Nope",
                       "simulator.methods.base:MethodError", None):
            with self.subTest(runner=runner):
                with self.assertRaises(base.UnknownRunner):
                    base.method_class(runner, allow_fake=True)

    def test_real_methods_json_has_no_fake(self):
        for mid, e in METHODS.items():
            self.assertFalse(base.is_fake_runner(e["runner"]), mid)

    def test_unsupported_change_is_not_supported_result(self):
        m = base.find_method(METHODS, "A", SETTINGS)
        r = base.run_generate(m, stub_face(), "P-01", VCS["P-01"], None, None)
        self.assertFalse(r["ok"])
        self.assertEqual(r["reason"], "not_supported")


# ---------------- 방법 A (AC-A8) ----------------
class MethodATest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.face = stub_face()
        cls.m = base.find_method(METHODS, "A", SETTINGS)
        cls.info = cls.m.prepare()
        cls.out = {vc: cls.m.generate(cls.face, vc, VCS[vc], None, None) for vc in METHODS["A"]["warp"]}

    def test_ac_a8_same_size_and_outside_unchanged(self):
        img = self.face["image"]
        for vc, out in self.out.items():
            with self.subTest(vc=vc):
                self.assertEqual(out.shape, img.shape)
                self.assertEqual(out.dtype, np.uint8)
                geo = geometry_for(vc, self.face)
                # 넓힌 부위 바깥의 모든 픽셀이 정확히 같다
                self.assertTrue(np.array_equal(out[geo.outside], img[geo.outside]))
                self.assertTrue(np.array_equal(out[geo.dist >= geo.D], img[geo.dist >= geo.D]))
                # 부위 안은 실제로 바뀌었다
                self.assertGreater(np.abs(out[geo.region].astype(int) - img[geo.region]).sum(), 0)

    def test_deterministic_and_ignores_seed(self):
        again = self.m.generate(self.face, "P-03", VCS["P-03"], "ignored", 12345)
        self.assertTrue(np.array_equal(again, self.out["P-03"]))

    def test_other_input_size(self):
        # 방법 A 는 받은 크기 그대로 처리한다 (랜드마크를 절반 크기로 맞춘다)
        face = {"image": synthetic_image(512, 512, seed=5), "landmarks": face_stub_landmarks() / 2.0}
        out = self.m.generate(face, "P-07", VCS["P-07"], None, None)
        self.assertEqual(out.shape, (512, 512, 3))
        geo = geometry_for("P-07", face)
        self.assertTrue(np.array_equal(out[geo.outside], face["image"][geo.outside]))

    def test_warp_directions(self):
        region = np.zeros((200, 200), bool)
        region[50:150, 50:150] = True
        pts = np.array([[60.0, 60.0], [140.0, 140.0]])   # 왼쪽 위, 오른쪽 아래
        d = method_a.control_displacements("scale_y", region, {"amplitude_frac_of_region_height": 0.2}, pts, 100)
        self.assertLess(d[0, 1], 0)     # 위쪽은 위로
        self.assertGreater(d[1, 1], 0)  # 아래쪽은 아래로
        for kind in ("bridge_raise", "jaw_inward"):
            d = method_a.control_displacements(kind, region, {"amplitude_frac_of_region_width": 0.05}, pts, 100)
            self.assertGreater(d[0, 0], 0, kind)   # 왼쪽 점은 오른쪽(중심)으로
            self.assertLess(d[1, 0], 0, kind)      # 오른쪽 점은 왼쪽(중심)으로

    def test_falloff_exactly_zero_at_D(self):
        dist = np.array([0.0, 5.0, 10.0, 11.0])
        f = method_a.falloff(dist, 10.0)
        self.assertEqual(f[0], 1.0)
        self.assertEqual(f[2], 0.0)
        self.assertEqual(f[3], 0.0)


# ---------------- fake 와 합성 뒤 드리프트 주입 ----------------
class FakeInProcessTest(unittest.TestCase):
    def test_outside_drift_raw_is_removed_by_composite(self):
        face = stub_face()
        m = base.make_method("F", fake_entry({"runner": "simulator.methods.fake:FakeOutsideDrift"}), SETTINGS,
                             allow_fake=True)
        m.prepare()
        raw = m.generate(face, "P-03", VCS["P-03"], "x", 1)
        geo = geometry_for("P-03", face)
        self.assertFalse(np.array_equal(raw[geo.outside], face["image"][geo.outside]))
        result = compose.composite(face["image"], raw, geo, 0.03)
        self.assertEqual(compose.drift_check(face["image"], result, geo)["status"], compose.OK)

    def test_post_composite_drift_hook(self):
        face = stub_face()
        geo = geometry_for("P-03", face)
        entry = fake_entry({"runner": "simulator.methods.fake:FakeWholeChange", "test_post_composite_drift": 40})
        self.assertEqual(fake.post_composite_drift(entry), 40)
        # 진짜 방법 항목은 같은 키가 있어도 언제나 0
        real = dict(METHODS["B2"], test_post_composite_drift=40)
        self.assertEqual(fake.post_composite_drift(real), 0)
        self.assertEqual(fake.post_composite_drift(METHODS["A"]), 0)
        result = compose.composite(face["image"], 255 - face["image"], geo, 0.03)
        drifted = fake.apply_post_composite_drift(result, geo.outside, 40)
        self.assertEqual(compose.drift_check(face["image"], drifted, geo)["status"], compose.DRIFT)

    def test_counting_and_exit_outside_worker_does_not_exit(self):
        m = base.make_method("C", fake_entry(FAKES["FAKE_COUNT"]), SETTINGS, allow_fake=True)
        m.prepare()
        face = {"image": synthetic_image(64, 64), "landmarks": face_stub_landmarks()}
        base.run_generate(m, face, "P-03", VCS["P-03"], "p", 1)
        r = base.run_generate(m, face, "P-03", VCS["P-03"], "p", 2)
        self.assertEqual((m.calls, r["notes"]["calls"]), (2, 2))
        e = base.make_method("E", fake_entry(FAKES["FAKE_EXIT"]), SETTINGS, allow_fake=True)
        r = base.run_generate(e, face, "P-03", VCS["P-03"], "p", 1)
        self.assertEqual((r["ok"], r["reason"]), (False, "error"))


# ---------------- swap 게이트 ----------------
class SwapGateTest(unittest.TestCase):
    def test_gate_rule(self):
        self.assertEqual(SETTINGS["swap_start_limit_mb"], 1024)
        self.assertTrue(worker.swap_allows_start(500, 1024))
        self.assertTrue(worker.swap_allows_start(1023.9, 1024))
        self.assertFalse(worker.swap_allows_start(1024, 1024))
        self.assertFalse(worker.swap_allows_start(3000, 1024))

    def test_default_reader_is_a_number(self):
        self.assertGreaterEqual(worker.read_swap_used_mb(), 0.0)


# ---------------- 진짜 worker 하위 프로세스 ----------------
class WorkerProcessTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = make_temp_root("sim-t6-")
        cls.cfg = copy_config_dir(cls.root / "config")
        doc = json.loads((cls.cfg / "methods.json").read_text(encoding="utf-8"))
        for mid, extra in FAKES.items():
            doc["methods"][mid] = fake_entry(extra)
        (cls.cfg / "methods.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
        cls.face = {"image": synthetic_image(256, 256, seed=7), "landmarks": face_stub_landmarks() / 4.0}

    @classmethod
    def tearDownClass(cls):
        remove_temp_root(cls.root)

    def client(self, method_id, swap_mb=500.0, **kw):
        kw.setdefault("job_timeout_s", 60)
        kw.setdefault("start_timeout_s", 60)
        c = worker.WorkerClient(method_id, SETTINGS, config_dir=self.cfg, swap_reader=lambda: swap_mb,
                                allow_fake=True, stderr_path=self.root / "worker-stderr.log",
                                tmp_root=self.root, **kw)
        self.addCleanup(c.close)
        return c

    def gen(self, c, prompt="p", seed=1, **kw):
        return c.generate(self.face, "P-03", VCS["P-03"], prompt, seed, **kw)

    def test_swap_gate_refuses_at_1024_and_allows_at_500(self):
        c = self.client("FAKE_WHOLE", swap_mb=1024.0)
        with self.assertRaises(worker.SwapTooHigh) as cm:
            c.start()
        self.assertEqual((cm.exception.used_mb, cm.exception.limit_mb), (1024.0, 1024.0))
        self.assertIsNone(c.proc)   # 프로세스를 아예 만들지 않았다
        ok = self.client("FAKE_WHOLE", swap_mb=500.0)
        ready = ok.start()
        self.assertEqual(ready["type"], "ready")
        self.assertTrue(ok.alive())

    def test_fake_returns_image_through_worker(self):
        c = self.client("FAKE_WHOLE")
        ready = c.start()
        self.assertEqual(ready["method_id"], "FAKE_WHOLE")
        self.assertEqual(ready["info"]["model_id"], "fake:FakeWholeChange")
        for seed in (1, 2):   # prepare 한 번, generate 여러 번
            r = self.gen(c, seed=seed)
            self.assertTrue(r["ok"], r)
            self.assertTrue(np.array_equal(r["image"], 255 - self.face["image"]))
            self.assertIsInstance(r["gen_seconds"], float)
            self.assertGreater(r["peak_rss_mb"], 0)
            self.assertEqual(r["notes"]["prepare_calls"], 1)
            self.assertEqual(r["notes"]["calls"], seed)
            self.assertEqual(r["notes"]["pid"], ready["pid"])
        self.assertEqual(c.close(), 0)

    def test_raise_gives_error_and_same_worker_serves_next(self):
        c = self.client("FAKE_RAISE_FIRST")
        ready = c.start()
        r1 = self.gen(c)
        self.assertFalse(r1["ok"])
        self.assertEqual((r1["reason"], r1["error_type"]), ("error", "RuntimeError"))
        self.assertTrue(c.alive())
        r2 = self.gen(c)
        self.assertTrue(r2["ok"], r2)
        self.assertEqual(r2["notes"]["pid"], ready["pid"])
        self.assertEqual(r2["notes"]["calls"], 2)

    def test_exit_gives_error_and_a_new_worker_can_start(self):
        c = self.client("FAKE_EXIT")
        first = c.start()
        r = self.gen(c)
        self.assertFalse(r["ok"])
        self.assertEqual(r["reason"], worker.WORKER_EXIT)
        self.assertEqual(r["exit_code"], 7)
        self.assertFalse(c.alive())
        again = self.gen(c)
        self.assertEqual((again["ok"], again["reason"], again["detail"]), (False, worker.WORKER_EXIT, "not_running"))
        second = c.start()
        self.assertNotEqual(second["pid"], first["pid"])
        self.assertTrue(c.alive())

    def test_worker_environment_is_offline_and_has_no_model_packages(self):
        c = self.client("FAKE_ENV")
        c.start()
        r = self.gen(c)
        self.assertTrue(r["ok"], r)
        env = r["notes"]["env"]
        for k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
            self.assertEqual(env[k], "1", k)
        self.assertEqual(r["notes"]["model_modules"], [])

    def test_stuck_worker_times_out_and_is_killed(self):
        c = self.client("FAKE_HANG")
        c.start()
        t0 = time.monotonic()
        r = self.gen(c, timeout_s=1.0)
        self.assertLess(time.monotonic() - t0, 15)
        self.assertEqual((r["ok"], r["reason"], r["detail"]), (False, worker.WORKER_EXIT, "timeout"))
        self.assertFalse(c.alive())

    def test_start_failures(self):
        with self.assertRaises(worker.WorkerStartError) as cm:
            self.client("FAKE_PREPARE_RAISE").start()
        self.assertEqual(cm.exception.reason, "prepare_failed")
        # fake 허용 없이 시작하면 찾기 단계에서 거절된다
        c = worker.WorkerClient("FAKE_WHOLE", SETTINGS, config_dir=self.cfg, swap_reader=lambda: 0.0,
                                stderr_path=self.root / "worker-stderr.log", tmp_root=self.root,
                                start_timeout_s=60)
        self.addCleanup(c.close)
        with self.assertRaises(worker.WorkerStartError) as cm:
            c.start()
        self.assertEqual(cm.exception.reason, "prepare_failed")
        self.assertIn("UnknownRunner", cm.exception.message)
        # ready 가 너무 늦으면 시간 초과
        with self.assertRaises(worker.WorkerStartError) as cm:
            self.client("FAKE_WHOLE", start_timeout_s=0.001).start()
        self.assertEqual(cm.exception.reason, "timeout")

    def test_worker_leaves_no_temp_files(self):
        c = self.client("FAKE_WHOLE")
        c.start()
        self.assertTrue(self.gen(c)["ok"])
        self.assertTrue(self.gen(c, prompt="second")["ok"])
        c.close()
        self.assertEqual(sorted(p.name for p in self.root.glob("sim-worker-*")), [])


# ---------------- 모델 패키지를 import 하지 않음 ----------------
class NoModelPackagesTest(unittest.TestCase):
    def test_not_in_this_process(self):
        loaded = [m for m in MODEL_PACKAGES if m in sys.modules]
        self.assertEqual(loaded, [])

    def test_not_in_a_fresh_process_using_these_modules(self):
        code = ("import sys; sys.path.insert(0, %r)\n"
                "import numpy as np\n"
                "from simulator.methods import base, fake, method_a\n"
                "import simulator.worker\n"
                "print(' '.join(m for m in %r if m in sys.modules))\n") % (str(SIM_DIR), MODEL_PACKAGES)
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()

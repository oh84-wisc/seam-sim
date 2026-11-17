"""T11 테스트: 주인용 명령 `python -m simulator <명령>` (register, intake, measure, practice, freeze, batch, serve).

모든 얼굴 그림, 랜드마크, 등록부, 설정은 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
모델을 읽지 않는다 (가짜 검출기, 가짜 방법, 가짜 worker 클라이언트). 임시 폴더에만 쓴다.
진짜 sim/data, sim/face_registry.json, sim/cells.json, sim/methods.json 은 건드리지 않는다.
"""
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
import urllib.request
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, SIM_DIR, REPO_ROOT, copy_config_dir, make_temp_root, remove_temp_root

import numpy as np
from PIL import Image

from simulator import cells, commands, config, fixture, manifest, paths, registry

VCS = config.load_visible_changes()
LM = fixture.fixture_landmarks(VCS)   # 가상 랜드마크: 정면, P-01/P-03/P-06/P-07 부위가 범위 안
FORBIDDEN_WORDS = ("need", "필요", "추천", "recommend")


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


def setUpModule():
    SNAPSHOT.update(repo_snapshot())


def tearDownModule():
    after = repo_snapshot()
    if after != SNAPSHOT:
        changed = sorted(set(after.items()) ^ set(SNAPSHOT.items()))
        raise AssertionError("test_commands wrote inside sim/: %s" % changed[:5])


# ---------------- 가상 데이터 루트 ----------------
def detector_one(_img):
    """가짜 검출기: 언제나 가상 얼굴 하나."""
    return [LM.copy()]


def face(fid, n, traits, role="rated", status="approved"):
    """가상 등록부 항목. traits: {특징: 값 또는 None(확인 전)}."""
    e = fixture.fictional_face(fid, n, {}, role=role, status=status)
    base = {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"}
    e["traits"] = {t: {"value": traits.get(t) or v, "confirmed": traits.get(t) is not None} for t, v in base.items()}
    return e


# face-a: 콧대 high, 턱 narrow 가 막는 특징. skin 은 확인 전.
# face-b: 쌍꺼풀 double, 입술 full 이 막는 특징.
FACES = [
    face("face-a", 1, {"eyelid": "monolid", "nose_bridge": "high", "jaw": "narrow", "lips": "thin"}),
    face("face-b", 2, {"eyelid": "double", "nose_bridge": "low", "jaw": "wide", "lips": "full", "skin": "lines"}),
    face("face-p", 3, {"lips": "thin"}, role="practice"),
    face("face-x", 4, {}, status=None),       # 승인 전 (--check 만 본다)
]


class Root:
    """임시 데이터 루트: faces/ (가상 그림), face_registry.json, config/ (설정 사본)."""

    def __init__(self, approved=True, methods=None, cell_plan=None):
        self.root = make_temp_root("sim-t11-")
        self.faces = self.root / "faces"
        self.faces.mkdir()
        self.cfg = copy_config_dir(self.root / "config")
        if methods is not None:
            (self.cfg / "methods.json").write_text(json.dumps({"methods": methods}, indent=1), encoding="utf-8")
        if cell_plan is not None:
            cs = [{"cell": "%s.%s" % (v, m), "visible_change": v, "method": m, "version": 1,
                   "edit_prompt": "FICTIONAL test edit prompt", "prompt_source": "FICTIONAL",
                   "frozen": False, "frozen_at": None} for v, m in cell_plan]
            (self.cfg / "cells.json").write_text(json.dumps({"_note": FICTIONAL, "cells": cs}, indent=1),
                                                 encoding="utf-8")
        faces = json.loads(json.dumps(FACES))
        for i, f in enumerate(faces):
            p = self.faces / f["file"]
            Image.fromarray(fixture.fixture_face_image(i + 1)).save(p, format="PNG", compress_level=1)
            if approved:
                f["image_sha256"] = registry.sha256_of_file(p)
            else:
                f["status"] = None
                f["owner_checks"] = {"adult_looking": None, "not_real_person": None}
        self.reg_path = self.root / "face_registry.json"
        self.reg_path.write_text(json.dumps({"_note": FICTIONAL, "faces_folder": str(self.faces), "faces": faces},
                                            indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def cleanup(self):
        remove_temp_root(self.root)

    def run(self, *argv, stdin=None, detector=detector_one, **kw):
        out, err = io.StringIO(), io.StringIO()
        rc = commands.main(list(argv) + ["--data-root", str(self.root)], out=out, err=err,
                           stdin=stdin, detector=detector, **kw)
        return rc, out.getvalue(), err.getvalue()

    def registry_doc(self):
        return json.loads(self.reg_path.read_text(encoding="utf-8"))


def files_under(folder):
    return sorted(str(p) for p in Path(folder).rglob("*") if p.is_file())


# ---------------- 도움말 ----------------
class HelpTest(unittest.TestCase):
    def test_help_lists_seven_subcommands_and_each_help_exits_0(self):
        py = sys.executable
        r = subprocess.run([py, "-m", "simulator", "--help"], cwd=str(SIM_DIR), capture_output=True, text=True,
                           timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        for name in commands.COMMANDS:
            self.assertIn(name, r.stdout)
        self.assertEqual(len(commands.COMMANDS), 7)
        for name in commands.COMMANDS:
            with self.subTest(name=name):
                r = subprocess.run([py, "-m", "simulator", name, "--help"], cwd=str(SIM_DIR),
                                   capture_output=True, text=True, timeout=120)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("--data-root", r.stdout)

    def test_commands_md_documents_every_subcommand(self):
        text = (SIM_DIR / "COMMANDS.md").read_text(encoding="utf-8")
        for name in commands.COMMANDS:
            self.assertIn("python -m simulator %s" % name, text)
            self.assertRegex(text, r"(?m)^## .*\b%s\b" % name)


# ---------------- register ----------------
class RegisterTest(unittest.TestCase):
    def setUp(self):
        self.r = Root(approved=False)
        self.addCleanup(self.r.cleanup)

    def test_records_hashes_only(self):
        before = self.r.registry_doc()
        (self.r.faces / "extra.png").write_bytes(b"FICTIONAL not in registry")
        rc, out, err = self.r.run("register")
        self.assertEqual(rc, 0, out + err)
        after = self.r.registry_doc()
        for b, a in zip(before["faces"], after["faces"]):
            self.assertEqual(a["image_sha256"], registry.sha256_of_file(self.r.faces / a["file"]))
            # 해시 말고는 아무것도 바뀌지 않는다 (상태, 특징, 주인 확인은 주인이 손으로)
            a2 = dict(a, image_sha256=None)
            self.assertEqual(a2, b)
        self.assertIn("extra.png is in the faces folder but not in the registry", out)

    def test_refuses_file_outside_faces_folder(self):
        other = self.r.root / "elsewhere"
        other.mkdir()
        shutil.copy(self.r.faces / "face-a.png", other / "face-a.png")
        raw = self.r.reg_path.read_bytes()
        rc, out, err = self.r.run("register", str(other / "face-a.png"))
        self.assertEqual(rc, 1)
        self.assertIn("outside the faces folder", out)
        self.assertEqual(self.r.reg_path.read_bytes(), raw)

    def test_refuses_symlink_pointing_outside(self):
        other = self.r.root / "elsewhere"
        other.mkdir()
        target = other / "real.png"
        shutil.copy(self.r.faces / "face-a.png", target)
        (self.r.faces / "face-a.png").unlink()
        os.symlink(target, self.r.faces / "face-a.png")
        rc, out, err = self.r.run("register")
        self.assertEqual(rc, 1)
        self.assertIsNone(self.r.registry_doc()["faces"][0]["image_sha256"])

    def test_refuses_changed_image_of_approved_face(self):
        r2 = Root(approved=True)
        self.addCleanup(r2.cleanup)
        Image.fromarray(fixture.fixture_face_image(9)).save(r2.faces / "face-a.png", format="PNG")
        raw = r2.reg_path.read_bytes()
        rc, out, err = r2.run("register")
        self.assertEqual(rc, 1)
        self.assertIn("changed after approval", out)
        self.assertEqual(r2.reg_path.read_bytes(), raw)


# ---------------- intake ----------------
class IntakeTest(unittest.TestCase):
    def setUp(self):
        self.r = Root()
        self.addCleanup(self.r.cleanup)

    def test_intake_writes_inputs_overlays_sheet_and_fit_report(self):
        rc, out, err = self.r.run("intake")
        self.assertEqual(rc, 0, out + err)
        root = self.r.root
        # 얼굴 입력: 승인된 세 얼굴만
        for fid in ("face-a", "face-b", "face-p"):
            self.assertTrue((paths.face_input_dir(fid, root) / "image.png").is_file())
            for vc_id in VCS:
                p = paths.overlays_dir(root) / commands.INTAKE_OVERLAY_FOLDER / fid / ("%s.png" % vc_id)
                self.assertTrue(p.is_file(), p)
                self.assertEqual(Image.open(p).size, (1024, 1024 + 80))   # label.overlay 띠
        self.assertFalse(paths.face_input_dir("face-x", root).exists())
        self.assertTrue(paths.trait_sheet_path(root).is_file())
        # 맞음 표: 막는 특징마다 이름이 나온다
        for text in ("blocking trait nose_bridge=high", "blocking trait jaw=narrow",
                     "blocking trait eyelid=double", "blocking trait lips=full", "skin not confirmed"):
            self.assertIn(text, out)
        self.assertRegex(out, r"face-a\s+lip_filler\s+P-03\s+fits\s+lips=thin\s+ok")
        self.assertRegex(out, r"face-b\s+rhinoplasty\s+P-06\s+fits")
        self.assertRegex(out, r"face-a\s+ultherapy_thermage\s+P-08\s+unconfirmed")
        low = out.lower()
        for w in FORBIDDEN_WORDS:
            self.assertNotIn(w, low)
        # 쓴 파일은 모두 임시 루트 아래
        for f in files_under(root):
            self.assertTrue(f.startswith(str(root)))

    def test_rejected_face_writes_nothing_for_it(self):
        calls = {"n": 0}

        def detector(img):
            calls["n"] += 1
            return [LM.copy(), LM.copy()] if calls["n"] == 3 else [LM.copy()]   # 세 번째 = face-p
        rc, out, err = self.r.run("intake", detector=detector)
        self.assertEqual(rc, 1)
        self.assertRegex(out, r"face-p\s+REJECTED multiple_faces")
        self.assertFalse(paths.face_input_dir("face-p", self.r.root).exists())
        self.assertFalse((paths.overlays_dir(self.r.root) / "intake" / "face-p").exists())

    def test_check_reads_every_file_and_writes_nothing(self):
        before = files_under(self.r.root)
        seen = []

        def detector(img):
            seen.append(img.shape)
            return [] if len(seen) == 4 else [LM.copy()]      # 네 번째 = face-x: 얼굴 없음
        rc, out, err = self.r.run("intake", "--check", detector=detector, swap_reader=lambda: 123.0)
        self.assertEqual(files_under(self.r.root), before)
        self.assertEqual(len(seen), 4)                     # 승인 전 face-x 도 검사한다
        self.assertEqual(set(seen), {(1024, 1024, 3)})
        self.assertRegex(out, r"face-x\s+status=None, hash matches, [0-9.]+ s: no_face")
        self.assertRegex(out, r"face-a\s+status=approved, hash matches, [0-9.]+ s: one face, frontal")
        self.assertIn("swap used at start: 123 MB", out)
        self.assertIn("blocking trait nose_bridge=high", out)
        self.assertEqual(rc, 1)
        for w in FORBIDDEN_WORDS:
            self.assertNotIn(w, out.lower())

    def test_no_approved_face_is_an_error(self):
        r2 = Root(approved=False)
        self.addCleanup(r2.cleanup)
        rc, out, err = r2.run("intake")
        self.assertEqual(rc, 2)
        self.assertIn("no approved face", err)


# ---------------- practice, freeze, batch ----------------
FAKE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake:FakeWholeChange", "process": "in_process",
    "model_folder": None, "working_size": 256, "steps": None, "guidance": None, "quantization": None,
    "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": None, "settings_source": FICTIONAL,
}
FAKE_WORKER = dict(FAKE, process="worker", model_folder="fake-none")
PLAN = [("P-03", "FW"), ("P-06", "FW")]


class RunTest(unittest.TestCase):
    def setUp(self):
        self.r = Root(methods={"FW": FAKE, "FWK": FAKE_WORKER}, cell_plan=PLAN + [("P-03", "FWK")])
        self.addCleanup(self.r.cleanup)
        self.cells_file = self.r.cfg / "cells.json"
        rc, out, err = self.r.run("intake")
        self.assertEqual(rc, 0, out + err)

    def current(self, cell_id):
        return cells.current(cells.load_cells(self.cells_file), cell_id)

    def test_freeze_needs_typed_cell_id(self):
        raw = self.cells_file.read_bytes()
        for typed in ("", "\n", "yes\n", "P-03.FWK\n", "p-03.fw\n"):
            rc, out, err = self.r.run("freeze", "P-03.FW", stdin=io.StringIO(typed))
            self.assertEqual(rc, 1, typed)
            self.assertIn("not frozen", out)
            self.assertEqual(self.cells_file.read_bytes(), raw)
        self.assertIn("FICTIONAL test edit prompt", out)
        rc, out, err = self.r.run("freeze", "P-03.FW", stdin=io.StringIO("P-03.FW\n"))
        self.assertEqual(rc, 0, out + err)
        e = self.current("P-03.FW")
        self.assertTrue(e["frozen"])
        self.assertEqual(e["frozen_at"], datetime.date.today().isoformat())
        self.assertFalse(self.current("P-06.FW")["frozen"])
        # 이미 고정된 셀: 묻지 않고 그대로 둔다
        rc, out, err = self.r.run("freeze", "P-03.FW", stdin=io.StringIO(""))
        self.assertEqual(rc, 0)
        self.assertIn("already frozen", out)

    def test_freeze_unknown_cell(self):
        rc, out, err = self.r.run("freeze", "P-99.FW", stdin=io.StringIO("P-99.FW\n"))
        self.assertEqual(rc, 2)
        self.assertIn("unknown cell", err)

    def test_batch_with_unfrozen_named_cell_exits_nonzero(self):
        rc, out, err = self.r.run("batch", "P-03.FW", run_options={"allow_fake": True})
        self.assertEqual(rc, 2)
        self.assertIn("unfrozen", err)
        self.assertIn("error.E_UNFROZEN_CELL", err)
        self.assertIn("freeze", err)
        self.assertFalse(paths.manifest_path(self.r.root).exists())

    def test_practice_then_freeze_then_batch(self):
        rc, out, err = self.r.run("practice", "P-03.FW", run_options={"allow_fake": True})
        self.assertEqual(rc, 0, out + err)
        self.assertIn("practice: planned 1, ran 1, ok 1, failed 0", out)
        rc, out, err = self.r.run("freeze", "P-03.FW", stdin=io.StringIO("P-03.FW\n"))
        self.assertIn("practice:", out)
        self.assertRegex(out, r"practice:\s+[0-9a-f]{16} ok")
        rc, out, err = self.r.run("batch", run_options={"allow_fake": True})
        self.assertEqual(rc, 0, out + err)
        # face-a 만 P-03 에 맞음 (face-b 는 입술 full). 고정 전 셀은 unfrozen 으로 건너뛴다
        self.assertIn("rated: planned 1, ran 1, ok 1, failed 0", out)
        self.assertRegex(out, r"skipped\s+face-b\s+P-03.FW v1 \(does_not_fit\)")
        self.assertRegex(out, r"skipped\s+-\s+P-06.FW v1 \(unfrozen\)")
        doc = manifest.load(self.r.root)
        self.assertEqual(len(manifest.query(doc, kind="rated", status="ok")), 1)
        for f in files_under(self.r.root):
            self.assertTrue(f.startswith(str(self.r.root)))

    def test_practice_unknown_cell(self):
        rc, out, err = self.r.run("practice", "P-99.FW", run_options={"allow_fake": True})
        self.assertEqual(rc, 2)
        self.assertIn("error.E_UNKNOWN_CELL", err)


# ---------------- measure ----------------
class FakeClient:
    """가짜 worker 클라이언트 (모델 없음): 받은 그림을 그대로 돌려준다."""

    def __init__(self, *a, **kw):
        pass

    def start(self):
        return {"prepare_seconds": 0.01}

    def generate(self, work, vc_id, vc, prompt, seed, timeout_s=None):
        return {"ok": True, "image": np.array(work["image"], copy=True), "gen_seconds": 0.5,
                "peak_rss_mb": 10.0, "gpu_mem_peak_mb": None, "notes": {"fake": FICTIONAL}}

    def close(self):
        pass


class MeasureCommandTest(unittest.TestCase):
    def setUp(self):
        self.r = Root(methods={"FW": FAKE, "FWK": FAKE_WORKER}, cell_plan=PLAN + [("P-03", "FWK")])
        self.addCleanup(self.r.cleanup)
        rc, out, err = self.r.run("intake")
        self.assertEqual(rc, 0, out + err)

    def test_measure_uses_practice_face_and_writes_measurement(self):
        mpath = self.r.root / "measurements.json"
        methods_raw = (self.r.cfg / "methods.json").read_bytes()
        rc, out, err = self.r.run("measure", "FWK", "--visible-change", "P-03", "--no-write-methods",
                                  "--measurements", str(mpath),
                                  run_options={"client_factory": FakeClient, "swap_reader": lambda: 100.0,
                                               "sample_interval_s": 0.01, "allow_fake": True})
        self.assertEqual(rc, 0, out + err)
        self.assertIn('"verdict": "runs_locally"', out)
        recs = json.loads(mpath.read_text(encoding="utf-8"))["measurements"]
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["face_id"], "face-p")
        self.assertEqual((self.r.cfg / "methods.json").read_bytes(), methods_raw)

    def test_measure_in_process_method_is_refused(self):
        rc, out, err = self.r.run("measure", "FW", "--no-write-methods",
                                  "--measurements", str(self.r.root / "m.json"))
        self.assertEqual(rc, 2)
        self.assertIn("in process", err)


# ---------------- serve ----------------
class ServeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = make_temp_root("sim-t11-serve-")
        self.addCleanup(remove_temp_root, self.tmp)
        self.fx = fixture.build(self.tmp / "fx", "full")

    def test_serve_binds_loopback_only(self):
        holder = {}
        out = io.StringIO()

        def hook(server):
            holder["server"] = server

        def target():
            holder["rc"] = commands.main(["serve", "--review", "--port", "0", "--data-root", self.fx["root"]],
                                         out=out, err=io.StringIO(), server_hook=hook)
        t = threading.Thread(target=target, daemon=True)
        t.start()
        deadline = time.time() + 30
        while time.time() < deadline and not (holder.get("server") and holder["server"].started):
            time.sleep(0.05)
        srv = holder["server"]
        try:
            self.assertTrue(srv.started)
            addrs = [s.getsockname() for sv in srv.servers for s in sv.sockets]
            self.assertTrue(addrs)
            for a in addrs:
                self.assertEqual(a[0], "127.0.0.1")
            port = addrs[0][1]
            with urllib.request.urlopen("http://127.0.0.1:%d/api/mode" % port, timeout=10) as resp:
                self.assertEqual(json.loads(resp.read()), {"review_mode": True})
        finally:
            srv.should_exit = True
            t.join(timeout=30)
        self.assertFalse(t.is_alive())
        self.assertEqual(holder["rc"], 0)
        self.assertIn("http://127.0.0.1:0", out.getvalue())


if __name__ == "__main__":
    unittest.main()

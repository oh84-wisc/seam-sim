"""T9 테스트 (simulator v2): 주인용 명령과 sim/COMMANDS.md 의 새 순서.

- measure: 가짜(fake) 방법을 조율 얼굴(face-05)의 두 장면에서 재고, 장면별 숫자를 찍고 기록한다 (US30, US31).
- --help 는 명령 7개만 보여 주고, practice 는 모르는 명령이다.
- 명령줄로 끝까지 한 번: register -> 얼굴 확인(손으로) -> intake --check / intake -> measure -> tune ->
  조율 라운드 평가 -> freeze -> batch -> 최종 라운드 평가 -> 요약 (serve --review, 진짜 uvicorn) (US26).
- COMMANDS.md: 순서, step 0, 조율 평가는 세지 않음, 고정은 주인만 (US41).
- commands.py 출력에 한국어 글자를 새로 넣지 않는다.

모든 그림, 랜드마크, 등록부, 설정은 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
모델을 읽지 않는다 (가짜 검출기, 테스트 대역 방법). 임시 폴더와 127.0.0.1 에만 쓴다/연결한다.
"""
import ast
import io
import json
import os
import re
import subprocess
import sys
import threading
import time
import unittest
import urllib.request
from contextlib import redirect_stderr
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, SIM_DIR, copy_config_dir, make_temp_root, remove_temp_root

from PIL import Image

from simulator import commands, config, fixture, manifest, measure, paths, ratings, registry

VCS = config.load_visible_changes()
DETECTOR = fixture.fixture_detector(VCS)   # 가상 정면 그림 -> 가상 정면 랜드마크, 가상 측면 그림 -> 가상 측면 랜드마크
TUNING_FACE = config.load_settings()["tuning_face"]   # 설정 템플릿의 조율 얼굴 (face-05)
FACES = ("face-02", "face-05", "face-06")
VIEWS = ("front", "profile")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # 프록시를 절대 쓰지 않는다

# 테스트 대역 방법: FW 는 프로세스 안, FWK 는 worker 로 돈다 (모델 없음)
FAKE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake:FakeWholeChange", "process": "in_process",
    "model_folder": None, "working_size": 256, "steps": None, "guidance": None, "quantization": None,
    "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": None, "settings_source": FICTIONAL,
}
FAKE_WORKER = dict(FAKE, process="worker", model_folder="fake-none")
CELLS = [("P-03", "FW"), ("P-06", "FW"), ("P-03", "FWK")]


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
    # sim/ 안 (진짜 설정, 등록부, measurements.json, sim/data) 에는 아무것도 쓰지 않았다
    after = repo_snapshot()
    if after != SNAPSHOT:
        changed = sorted(set(after.items()) ^ set(SNAPSHOT.items()))
        raise AssertionError("test_commands_v2 wrote inside sim/: %s" % changed[:5])


class Root:
    """임시 데이터 루트: faces/ (가상 그림 두 장면), face_registry.json (해시 없음, 승인 전), config/ (설정 사본)."""

    def __init__(self):
        self.root = make_temp_root("sim-t9-")
        self.faces = self.root / "faces"
        self.faces.mkdir()
        self.cfg = copy_config_dir(self.root / "config")
        mdoc = json.loads((self.cfg / "methods.json").read_text(encoding="utf-8"))
        mdoc["methods"].update({"FW": FAKE, "FWK": FAKE_WORKER})
        (self.cfg / "methods.json").write_text(json.dumps(mdoc, indent=1), encoding="utf-8")
        cs = [{"cell": "%s.%s" % (v, m), "visible_change": v, "method": m, "version": 1,
               "edit_prompt": "FICTIONAL front edit prompt", "prompt_source": "FICTIONAL",
               "profile_edit_prompt": "FICTIONAL profile edit prompt", "profile_prompt_source": "FICTIONAL",
               "dropped": False, "frozen": False, "frozen_at": None} for v, m in CELLS]
        (self.cfg / "cells.json").write_text(json.dumps({"_note": FICTIONAL, "cells": cs}, indent=1),
                                             encoding="utf-8")
        faces = []
        for i, fid in enumerate(FACES):
            e = fixture.fictional_face(fid, i + 1, fixture.TRAITS[fid], status=None)
            for view, img in (("front", fixture.fixture_face_image(i + 1)),
                              ("profile", fixture.fixture_profile_image(i + 1))):
                Image.fromarray(img).save(self.faces / e["views"][view]["file"], format="PNG", compress_level=1)
            faces.append(e)
        self.reg_path = self.root / "face_registry.json"
        self.write_registry({"_note": FICTIONAL, "faces_folder": str(self.faces), "faces": faces})

    def registry_doc(self):
        return json.loads(self.reg_path.read_text(encoding="utf-8"))

    def write_registry(self, doc):
        self.reg_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def run(self, *argv, stdin=None, **kw):
        out, err = io.StringIO(), io.StringIO()
        rc = commands.main(list(argv) + ["--data-root", str(self.root)], out=out, err=err, stdin=stdin,
                           detector=DETECTOR, **kw)
        return rc, out.getvalue(), err.getvalue()

    def worker_options(self):
        return {"swap_reader": lambda: 100.0, "start_timeout_s": 60, "job_timeout_s": 60,
                "stderr_path": self.root / "worker-stderr.log", "tmp_root": self.root}

    def approve_all(self):
        """주인이 손으로 하는 얼굴 확인 (테스트에서는 가상 등록부를 직접 고친다)."""
        doc = self.registry_doc()
        for f in doc["faces"]:
            f["status"] = "approved"
            f["owner_checks"] = {"adult_looking": True, "not_real_person": True}
        self.write_registry(doc)

    def cleanup(self):
        remove_temp_root(self.root)


def files_under(folder):
    return sorted(str(p) for p in Path(folder).rglob("*") if p.is_file())


class Serve:
    """`serve --review --port 0` 을 명령줄 함수(commands.main)로 스레드에서 띄운다 (진짜 uvicorn, 127.0.0.1)."""

    def __init__(self, root):
        self.holder, self.out = {}, io.StringIO()

        def hook(server):
            self.holder["server"] = server

        def target():
            self.holder["rc"] = commands.main(["serve", "--review", "--port", "0", "--data-root", str(root)],
                                              out=self.out, err=io.StringIO(), server_hook=hook)
        self.thread = threading.Thread(target=target, daemon=True)
        self.thread.start()
        deadline = time.time() + 30
        while time.time() < deadline and not (self.holder.get("server") and self.holder["server"].started):
            time.sleep(0.05)
        self.srv = self.holder["server"]
        if not self.srv.started:
            raise RuntimeError("server did not start")
        self.port = [s.getsockname() for sv in self.srv.servers for s in sv.sockets][0][1]

    def req(self, path, body=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), data=data,
                                   method="POST" if data is not None else "GET")
        if data is not None:
            r.add_header("Content-Type", "application/json")
        with OPENER.open(r, timeout=30) as resp:
            return json.loads(resp.read())

    def rate_all(self, rnd, answer, note=""):
        items = self.req("/api/review/items?round=%s" % rnd)["items"]
        for it in items:
            self.req("/api/review/ratings", {"id": it["id"], "round": rnd, "answer": answer, "note": note})
        return items

    def stop(self):
        self.srv.should_exit = True
        self.thread.join(timeout=30)
        return self.holder.get("rc")


# ---------------- 도움말, practice 없음 ----------------
class HelpV2Test(unittest.TestCase):
    def test_help_lists_exactly_the_seven_commands(self):
        r = subprocess.run([sys.executable, "-m", "simulator", "--help"], cwd=str(SIM_DIR), capture_output=True,
                           text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        # 명령 목록: "positional arguments" 아래 네 칸 들여 쓴 줄의 첫 낱말
        listed = re.findall(r"(?m)^    ([a-z]+)\s", r.stdout.split("positional arguments:", 1)[1])
        self.assertEqual(listed, ["register", "intake", "measure", "tune", "freeze", "batch", "serve"])
        self.assertEqual(commands.COMMANDS, ("register", "intake", "measure", "tune", "freeze", "batch", "serve"))
        self.assertNotIn("practice", r.stdout.lower())

    def test_practice_is_an_unknown_command(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            commands.main(["practice"], out=io.StringIO(), err=io.StringIO())
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("invalid choice: 'practice'", err.getvalue())

    def test_no_practice_in_any_command_help(self):
        for name in commands.COMMANDS:
            with self.subTest(name=name):
                out = io.StringIO()
                with self.assertRaises(SystemExit) as cm:
                    sys_stdout = sys.stdout
                    sys.stdout = out
                    try:
                        commands.main([name, "--help"])
                    finally:
                        sys.stdout = sys_stdout
                self.assertEqual(cm.exception.code, 0)
                self.assertNotIn("practice", out.getvalue().lower())

    def test_measure_help_says_tuning_face_and_both_views(self):
        out = io.StringIO()
        with self.assertRaises(SystemExit):
            sys_stdout = sys.stdout
            sys.stdout = out
            try:
                commands.main(["--help"])
            finally:
                sys.stdout = sys_stdout
        text = " ".join(out.getvalue().split())
        self.assertIn("measure one AI method on the tuning face", text)


# ---------------- measure: 조율 얼굴, 두 장면 ----------------
class MeasureV2Test(unittest.TestCase):
    def setUp(self):
        self.r = Root()
        self.addCleanup(self.r.cleanup)
        self.assertEqual(self.r.run("register")[0], 0)
        self.r.approve_all()
        rc, out, err = self.r.run("intake")
        self.assertEqual(rc, 0, out + err)

    def test_measure_prints_and_records_both_views_on_tuning_face(self):
        mpath = self.r.root / "measurements.json"
        rc, out, err = self.r.run("measure", "FWK", "--measurements", str(mpath),
                                  run_options={"allow_fake": True, "worker_options": self.r.worker_options(),
                                               "swap_reader": lambda: 1500.0, "sample_interval_s": 0.05})
        self.assertEqual(rc, 0, out + err)
        rec = measure.load_measurements(mpath)["measurements"][-1]
        # 기록: 조율 얼굴, 두 장면 모두 ok, 판정 값은 더 느린 장면의 초와 세션 전체 swap
        self.assertEqual(rec["face_id"], TUNING_FACE)
        self.assertEqual(rec["status"], "ok")
        for v in VIEWS:
            self.assertEqual(rec["views"][v]["status"], "ok", v)
            self.assertIsNotNone(rec["views"][v]["gen_seconds"], v)
            self.assertIsNotNone(rec["views"][v]["peak_memory_mb"], v)
        secs = {v: rec["views"][v]["gen_seconds"] for v in VIEWS}
        self.assertEqual(rec["gen_seconds"], max(secs.values()))
        self.assertAlmostEqual(rec["totals"]["gen_seconds"], sum(secs.values()))
        self.assertEqual(rec["swap_growth_mb"], rec["totals"]["swap_growth_mb"])
        self.assertIs(rec["run_locally"], True)
        # 판정이 설정 사본의 methods.json 에 적혔다 (진짜 sim/methods.json 은 그대로: tearDownModule)
        mdoc = json.loads((self.r.cfg / "methods.json").read_text(encoding="utf-8"))
        self.assertIs(mdoc["methods"]["FWK"]["run_locally"], True)
        # 출력: 장면마다 한 줄 (초, 메모리, swap), 판정 값, 합계, 기록 위치
        self.assertIn("measure FWK on tuning face %s, visible change P-03, cell P-03.FWK v1" % TUNING_FACE, out)
        self.assertIn("per view:", out)
        for v in VIEWS:
            vr = rec["views"][v]
            self.assertRegex(out, r"(?m)^\s+%s\s+ok\s+%.2f\s+%.2f\s+%.1f\s+%.1f$" % (
                v, vr["gen_seconds"], vr["wall_seconds"], vr["peak_memory_mb"], vr["swap_growth_mb"]))
        self.assertIn("judged:    slower view %s: %.2f s (limit 600 s); session swap growth %.1f MB (limit 2048 MB)"
                      % (rec["totals"]["slowest_view"], rec["gen_seconds"], rec["swap_growth_mb"]), out)
        self.assertIn("total:     both views %.2f s" % rec["totals"]["gen_seconds"], out)
        self.assertIn("verdict:   runs_locally (run_locally true, exceeded: none; written to methods.json)", out)
        self.assertIn("record:    %s in %s" % (rec["id"], mpath), out)

    def test_measure_without_tuning_face_inputs_does_not_start(self):
        # 조율 얼굴의 측면 얼굴 입력이 없으면 시작하지 않고, 무엇이 없는지 말한다
        import shutil
        shutil.rmtree(paths.face_input_dir(TUNING_FACE, "profile", self.r.root))
        mpath = self.r.root / "measurements.json"
        rc, out, err = self.r.run("measure", "FWK", "--measurements", str(mpath), run_options={"allow_fake": True})
        self.assertEqual(rc, 2)
        self.assertIn("tuning face %s has no profile face input" % TUNING_FACE, err)
        self.assertFalse(mpath.exists())


# ---------------- 명령줄로 끝까지 한 번 (US26) ----------------
class FullRunTest(unittest.TestCase):
    def test_register_to_summary_through_the_cli(self):
        r = Root()
        self.addCleanup(r.cleanup)
        root = r.root
        # 1. register: 두 장면의 해시
        rc, out, err = r.run("register")
        self.assertEqual(rc, 0, out + err)
        for f in r.registry_doc()["faces"]:
            for v in VIEWS:
                self.assertEqual(f["views"][v]["image_sha256"],
                                 registry.sha256_of_file(r.faces / f["views"][v]["file"]))
        # 2. 얼굴 확인 (주인이 손으로)
        r.approve_all()
        # 3. intake --check (아무것도 쓰지 않음), intake (두 장면의 얼굴 입력과 윤곽 그림)
        before = files_under(root)
        rc, out, err = r.run("intake", "--check", swap_reader=lambda: 100.0)
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(files_under(root), before)
        rc, out, err = r.run("intake")
        self.assertEqual(rc, 0, out + err)
        for fid in FACES:
            for v in VIEWS:
                self.assertTrue((paths.face_input_dir(fid, v, root) / "image.png").is_file())
                self.assertTrue((commands.intake_overlay_path(fid, v, "P-03", root)).is_file())
        # 4. measure (worker 로 도는 가짜 방법, 조율 얼굴)
        rc, out, err = r.run("measure", "FWK", "--measurements", str(root / "measurements.json"),
                             run_options={"allow_fake": True, "worker_options": r.worker_options(),
                                          "swap_reader": lambda: 100.0, "sample_interval_s": 0.05})
        self.assertEqual(rc, 0, out + err)
        self.assertIn("on tuning face %s" % TUNING_FACE, out)
        # 5. tune: 조율 얼굴에서만, 두 장면
        rc, out, err = r.run("tune", "P-03.FW", "P-06.FW", run_options={"allow_fake": True})
        self.assertEqual(rc, 0, out + err)
        self.assertIn("tuning face: %s" % TUNING_FACE, out)
        tdoc = manifest.load(root)
        tuning = manifest.query(tdoc, kind=manifest.TUNING)
        self.assertEqual(sorted(x["cell"] for x in tuning), ["P-03.FW", "P-06.FW"])
        self.assertEqual({x["face_id"] for x in tuning}, {TUNING_FACE})
        for rec in tuning:
            self.assertEqual(rec["status"], "ok")
            for v in VIEWS:
                self.assertTrue(manifest.file_path(rec, "illustration", root, view=v).is_file())
        # 조율 라운드 평가 (serve --review), 이유는 메모 칸에
        srv = Serve(root)
        try:
            self.assertIn("review pages: http://127.0.0.1:0/review/", srv.out.getvalue())
            items = srv.rate_all("tuning", "yes", "FICTIONAL note: change visible in profile")
            self.assertEqual(len(items), 2)
            tpage = srv.req("/api/review/tuning")
            self.assertEqual({c["answer"] for c in tpage["cells"] if c["id"]}, {"yes"})
            # 조율 평가는 요약에 세지 않는다: 아직 고정된 셀도 최종 기록도 없다
            s = srv.req("/api/review/summary")
            self.assertEqual([c for c in s["cells"] if c["proven"]], [])
        finally:
            self.assertEqual(srv.stop(), 0)
        # 6. freeze: 주인이 셀 id 를 쳐야만
        rc, out, err = r.run("freeze", "P-03.FW", stdin=io.StringIO("P-03.FW\n"))
        self.assertEqual(rc, 0, out + err)
        self.assertIn("frozen P-03.FW version 1", out)
        # 7. batch: 고정된 셀만, 세 얼굴, 두 장면
        rc, out, err = r.run("batch", run_options={"allow_fake": True})
        self.assertEqual(rc, 0, out + err)
        final = manifest.query(manifest.load(root), kind=manifest.FINAL)
        self.assertEqual(sorted((x["face_id"], x["cell"]) for x in final),
                         [(fid, "P-03.FW") for fid in FACES])
        self.assertEqual({x["status"] for x in final}, {"ok"})
        # 8. 최종 라운드 평가, 9. 요약 (최종 라운드만, 모든 얼굴 yes -> 증명됨)
        srv = Serve(root)
        try:
            items = srv.rate_all("final", "yes")
            self.assertEqual(len(items), 3)
            s = srv.req("/api/review/summary")
        finally:
            self.assertEqual(srv.stop(), 0)
        self.assertEqual(s["round"], "final")
        self.assertEqual(s["tuning_face"], TUNING_FACE)
        rows = {(c["cell"], c["version"]): c for c in s["cells"]}
        row = rows[("P-03.FW", 1)]
        self.assertEqual((row["yes"], row["tried"], row["proven"]), (3, 3, True))
        # 고정한 적 없는 셀은 요약에서 빠진다
        self.assertNotIn(("P-06.FW", 1), rows)
        # 평가 파일: 두 라운드, 조율 2개 + 최종 3개
        rdoc = ratings.load(path=paths.ratings_path(root))
        self.assertEqual(len(ratings.round_entries(rdoc, "tuning")), 2)
        self.assertEqual(len(ratings.round_entries(rdoc, "final")), 3)


# ---------------- COMMANDS.md ----------------
class CommandsMdTest(unittest.TestCase):
    TEXT = (SIM_DIR / "COMMANDS.md").read_text(encoding="utf-8")

    def headings(self):
        return [line[3:] for line in self.TEXT.splitlines() if line.startswith("## ")]

    def test_sections_follow_the_spec_order(self):
        hs = [h.lower() for h in self.headings()]
        order = ["step 0", "register", "confirm faces", "intake", "measure", "tune and rate", "freeze", "batch",
                 "final rating", "summary"]
        pos = []
        for word in order:
            found = [i for i, h in enumerate(hs) if word in h and not h.startswith("owner steps")]
            self.assertTrue(found, word)
            pos.append(found[0])
        self.assertEqual(pos, sorted(pos), list(zip(order, pos)))
        # 개요 목록도 같은 순서 (0 ~ 9)
        steps = re.findall(r"(?m)^(\d)\. ", self.TEXT.split("## Owner steps, in order", 1)[1].split("\n## ", 1)[0])
        self.assertEqual(steps, [str(i) for i in range(10)])

    def test_step_0_moves_old_working_copies_aside(self):
        step0 = self.TEXT.split("## Step 0", 1)[1].split("\n## ", 1)[0]
        for text in ("data/config/", "data/face_registry.json", "manifest-v1.json", "ratings-v1.json",
                     "sim/results/ratings.json", "error.E_OLD_REGISTRY", "refused"):
            self.assertIn(text, step0)
        # 코드의 오류 문구가 가리키는 곳과 맞다
        self.assertIn("COMMANDS.md step 0", registry.RECOPY_HINT)
        for mod_file, name in (("manifest.py", "manifest-v1.json"), ("ratings.py", "ratings-v1.json")):
            src = (SIM_DIR / "simulator" / mod_file).read_text(encoding="utf-8")
            self.assertIn(name, src)
            self.assertIn("COMMANDS.md step 0", src)

    def test_tuning_never_counts_and_owner_alone_freezes(self):
        flat = " ".join(self.TEXT.split())
        self.assertIn("Tuning ratings never count toward the pass line", flat)
        self.assertIn("The owner alone freezes", flat)
        self.assertIn("the agent never does", flat)
        self.assertIn("proposes new front or profile wording", flat)
        self.assertIn("You decide whether to use it", flat)

    def test_no_practice_command_and_notes_from_spec(self):
        self.assertNotIn("python -m simulator practice", self.TEXT)
        self.assertNotRegex(self.TEXT, r"(?m)^## .*practice")
        flat = " ".join(self.TEXT.split())
        for text in ("1 h 55 min", "two to three times", "face-06: front", "face-05: profile",
                     "docs/face-prompt-template.md", "profile_limit_frac", "T12", "overlays/intake/<face>/<view>/"):
            self.assertIn(text, flat)
        for name in commands.COMMANDS:
            self.assertIn("python -m simulator %s" % name, self.TEXT)


# ---------------- commands.py: 한국어 글자는 주석과 설명(docstring)에만 ----------------
class NoKoreanOutputTest(unittest.TestCase):
    def test_no_korean_string_literal_outside_docstrings(self):
        tree = ast.parse((SIM_DIR / "simulator" / "commands.py").read_text(encoding="utf-8"))
        docstrings = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                body = node.body
                if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                    docstrings.add(id(body[0].value))
        hangul = re.compile(r"[ㄱ-ㆎ가-힣]")
        bad = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
               and id(n) not in docstrings and hangul.search(n.value)]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()

"""T4 테스트 (real faces, AC-3, AC-4, AC-5): manifest 의 kind real 과 real-batch 명령 (시간 재기 포함).

- real-batch 는 승인된 role real 얼굴 하나에, 맞는 보이는 변화마다 선택된 방법의 현재 셀(또는 --cells)을
  얼굴에 있는 장면만 돌리고, kind real 기록을 남기고, 그림마다와 얼굴마다 초를 보여 준다.
- 고정 전 셀, run_locally 가 true 가 아닌 방법의 셀, role real 이 아닌 얼굴은 거절한다 (기록 없음).
- batch 와 tune 은 real 얼굴을 고르지 않는다.
- real 기록의 원본 라벨 띠는 label.real_original, 예시 그림은 label.result.
- real-batch 는 Anthropic / OpenAI 클라이언트, 이미지 생성(imagegen), Colab, 빌더 코드를 불러오지 않는다.

모든 이미지, 랜드마크, 등록부, 설정은 가상(FICTIONAL)이다: 실제 얼굴도, 실제 사진도 아니다.
모델을 읽지 않는다 (테스트 대역 fake 방법만). 데이터는 임시 폴더에만 쓰고, 유료 API 는 부르지 않는다.
"""
import io
import json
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
FRONT_LM = fixture.fixture_landmarks(VCS)            # 가상 정면 랜드마크
PROFILE_LM = fixture.fixture_profile_landmarks(VCS)  # 가상 측면 랜드마크

# ---------------- 가상 설정 ----------------
FAKE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake:FakeWholeChange", "process": "in_process",
    "model_folder": None, "working_size": 256, "steps": None, "guidance": None, "quantization": None,
    "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": True, "settings_source": FICTIONAL,
}
METHODS = {
    "FW": FAKE,                                 # 이 컴퓨터에서 돈다 (run_locally true)
    "FNULL": dict(FAKE, run_locally=None),      # 아직 안 잼: real-batch 는 거절
    "FOFF": dict(FAKE, run_locally=False),      # 돌리지 않기로 함: real-batch 는 거절
}
# (보이는 변화, 방법, 고정 여부)
CELL_PLAN = [("P-01", "FW", True), ("P-03", "FW", True), ("P-07", "FW", True), ("P-06", "FW", False),
             ("P-03", "FNULL", True), ("P-03", "FOFF", True)]


def write_config(dst):
    copy_config_dir(dst)
    (dst / "methods.json").write_text(json.dumps({"methods": METHODS}, indent=1), encoding="utf-8")
    cs = []
    for v, m, frozen in CELL_PLAN:
        cs.append({"cell": "%s.%s" % (v, m), "visible_change": v, "method": m, "version": 1,
                   "edit_prompt": "FICTIONAL front edit prompt", "prompt_source": "FICTIONAL",
                   "profile_edit_prompt": "FICTIONAL profile edit prompt", "profile_prompt_source": "FICTIONAL",
                   "dropped": False, "frozen": frozen, "frozen_at": "2026-11-26" if frozen else None})
    (dst / "cells.json").write_text(json.dumps({"_note": FICTIONAL, "cells": cs}, indent=1), encoding="utf-8")
    s = json.loads((dst / "simulator_config.json").read_text(encoding="utf-8"))
    s["base_seed"] = 987654321
    s["tuning_face"] = "face-05"
    (dst / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
    return dst


# ---------------- 가상 얼굴 ----------------
def traits(**over):
    base = {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"}
    base.update(over)
    return {t: {"value": v, "confirmed": True} for t, v in base.items()}


def rated_face(fid, n):
    views = {"front": {"file": fid + ".png", "generated_on": None, "face_prompt": FICTIONAL, "follow_ups": [],
                       "image_sha256": "%064x" % n},
             "profile": {"file": fid + "-90.png", "generated_on": None, "face_prompt": FICTIONAL, "follow_ups": [],
                         "image_sha256": "%064x" % (n + 1000), "made_from": fid + ".png"}}
    return {"id": fid, "role": "rated", "source": "FICTIONAL test", "views": views,
            "owner_checks": {"adult_looking": True, "not_real_person": True}, "status": "approved", "note": "",
            "traits": traits()}


def real_face(fid, n, profile=False, status="approved"):
    """가상 real 얼굴 (실제 사진 아님). 기본은 정면만. 턱 갸름, 코 높음, 피부 매끈: P-01, P-03 만 맞는다."""
    views = {"front": {"file": fid + ".png", "generated_on": None, "face_prompt": "", "follow_ups": [],
                       "image_sha256": "%064x" % n}}
    if profile:
        views["profile"] = {"file": fid + "-90.png", "generated_on": None, "face_prompt": "", "follow_ups": [],
                            "image_sha256": "%064x" % (n + 1000), "made_from": fid + ".png"}
    return {"id": fid, "role": "real", "source": "FICTIONAL test", "views": views,
            "owner_checks": {"adult_looking": True if status == "approved" else None}, "status": status,
            "note": "", "traits": traits(jaw="narrow", nose_bridge="high", skin="smooth")}


FACES = [rated_face("face-05", 5), rated_face("face-02", 2), real_face("real-01", 31),
         real_face("real-02", 32, profile=True), real_face("real-03", 33, status=None)]


def write_face_input(root, face, view, lm, seed):
    """얼굴 입력 (장면 하나): 가상 이미지 + 가상 랜드마크 + 등록부 해시가 적힌 meta."""
    d = paths.face_input_dir(face["id"], view, root)
    d.mkdir(parents=True, exist_ok=True)
    Image.fromarray(synthetic_image(1024, 1024, seed=seed)).save(d / face_input.IMAGE_FILE, compress_level=1)
    (d / face_input.LANDMARKS_FILE).write_text(json.dumps({"count": 478, "size": 1024,
                                                           "landmarks": np.asarray(lm).tolist()}))
    (d / face_input.META_FILE).write_text(json.dumps({"face_id": face["id"], "view": view,
                                                      "image_sha256": face["views"][view]["image_sha256"],
                                                      "note": FICTIONAL}))


class Env:
    """임시 폴더: <tmp>/config, <tmp>/data (데이터 루트), <tmp>/face_registry.json (작업용 등록부)."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t4-real-"))
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.config_dir = write_config(self.tmp / "config")
        self.root = self.tmp / "data"
        for i, f in enumerate(FACES):
            for view in registry.face_views(f):
                write_face_input(self.root, f, view, FRONT_LM if view == "front" else PROFILE_LM, 60 + 2 * i +
                                 (view == "profile"))
        (self.tmp / "faces").mkdir()
        self.reg_doc = {"_note": FICTIONAL, "faces_folder": str(self.tmp / "faces"),
                        "faces": json.loads(json.dumps(FACES))}
        self.reg_path = self.tmp / "face_registry.json"
        self.reg_path.write_text(json.dumps(self.reg_doc, indent=1), encoding="utf-8")
        self.reg = registry.validate_registry(json.loads(json.dumps(self.reg_doc)))

    def kwargs(self, **extra):
        kw = dict(root=self.root, config_dir=self.config_dir, registry_doc=self.reg, allow_fake=True)
        kw.update(extra)
        return kw

    def records(self, **where):
        return manifest.query(manifest.load(self.root), **where)

    def argv(self, *argv):
        return list(argv) + ["--data-root", str(self.root), "--config-dir", str(self.config_dir),
                             "--registry", str(self.reg_path)]

    def cmd(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        rc = commands.main(self.argv(*argv), out=out, err=err, run_options={"allow_fake": True})
        return rc, out.getvalue(), err.getvalue()

    def batch_and_rate_yes(self):
        """샘플 얼굴 batch -> final 평가 모두 yes (요약이 선택된 방법을 고르게)."""
        s = runner.run_batch(["P-01.FW", "P-03.FW", "P-07.FW"], **self.kwargs())
        answers = {rid: ("final", "yes", "") for rid in s["records"]}
        fixture.write_ratings(self.root, answers, shuffle_seed=7)
        return s

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def read_png(path):
    return np.asarray(Image.open(path).convert("RGB"))


class EnvCase(unittest.TestCase):
    def setUp(self):
        self.env = Env()
        self.addCleanup(self.env.close)

    def real_records(self, face_id="real-01"):
        return self.env.records(kind=manifest.REAL, face_id=face_id)


# ---------------- AC-3: 선택된 방법, 정면만 ----------------
class DefaultChosenMethodTest(EnvCase):
    def test_ac3_one_real_record_per_fitting_change_front_only_with_timing(self):
        self.env.batch_and_rate_yes()
        before_final = self.env.records(kind=manifest.FINAL)
        rc, out, err = self.env.cmd("real-batch", "real-01")
        self.assertEqual(rc, commands.OK, out + err)
        recs = self.real_records()
        # 맞는 변화(P-01, P-03)마다 선택된 방법의 현재 셀 하나. P-07(턱)은 맞지 않아 기록 없음
        self.assertEqual(sorted(r["cell"] for r in recs), ["P-01.FW", "P-03.FW"])
        for r in recs:
            self.assertEqual(r["kind"], "real")
            self.assertEqual(r["status"], "ok")
            self.assertEqual(r["cell_version"], 1)
            self.assertEqual(set(r["views"]), {"front"})
            manifest.check_views(r, ("front",))
            with self.assertRaises(ValueError):
                manifest.check_views(r, ("front", "profile"))
            files = r["views"]["front"]["files"]
            for k in manifest.FILE_KINDS:
                self.assertTrue((self.env.root / files[k]).is_file(), k)
                self.assertIn("/front/", files[k])
            self.assertIsNotNone(r["views"]["front"]["seed"])
            # 그림 하나의 벽시계 시간이 기록에 있다
            wall = r["views"]["front"]["notes"]["wall_seconds"]
            self.assertIsInstance(wall, float)
            self.assertGreaterEqual(wall, 0.0)
        self.assertFalse(any(r["visible_change"] == "P-07" for r in self.env.records(face_id="real-01")))
        # 측면 파일은 하나도 없다
        for folder in (paths.illustrations_dir(self.env.root), paths.originals_dir(self.env.root),
                       paths.overlays_dir(self.env.root)):
            self.assertFalse(any(p.stem in {r["id"] for r in recs} for p in (folder / "profile").glob("*.png")))
        # 출력: 그림마다 초, 얼굴 전체 초와 분
        per = [l for l in out.splitlines() if re.match(r"^time +real-01 P-0[13]\.FW v1 front +ok +\d+\.\d s$", l)]
        self.assertEqual(len(per), 2, out)
        self.assertRegex(out, r"time +real-01 total \d+\.\d s = \d+\.\d min for 2 illustration\(s\), views front")
        self.assertIn("does_not_fit", out)   # P-07 은 건너뛴 줄로만 보인다
        # final 기록은 그대로 (real 은 final 과 섞이지 않는다)
        self.assertEqual(self.env.records(kind=manifest.FINAL), before_final)

    def test_runner_summary_has_seconds_per_illustration_and_face(self):
        ticks = iter(range(0, 1000, 5))
        s = runner.run_real("real-01", **self.env.kwargs(chosen={"P-01": "P-01.FW", "P-03": "P-03.FW"},
                                                         clock=lambda: float(next(ticks))))
        self.assertEqual((s["kind"], s["ok"], s["failed"], s["views"]), ("real", 2, 0, ["front"]))
        self.assertEqual([(i["cell"], i["view"], i["seconds"]) for i in s["illustrations"]],
                         [("P-01.FW", "front", 5.0), ("P-03.FW", "front", 5.0)])
        self.assertEqual(s["face_seconds"], 25.0)   # 시작 0 -> 끝 25 (그림 두 장 사이의 시간 포함)
        self.assertEqual(s["face_minutes"], round(25.0 / 60, 2))

    def test_no_chosen_method_is_listed_and_makes_nothing(self):
        # 평가가 없으면 선택된 방법이 없다: 기록 없음, 맞는 변화는 no_chosen_method 로 알린다
        rc, out, err = self.env.cmd("real-batch", "real-01")
        self.assertEqual(rc, commands.OK, out + err)
        self.assertEqual(self.real_records(), [])
        self.assertIn("no_chosen_method", out)

    def test_rerun_skips_done_and_makes_no_duplicate(self):
        chosen = {"P-03": "P-03.FW"}
        runner.run_real("real-01", **self.env.kwargs(chosen=chosen))
        s = runner.run_real("real-01", **self.env.kwargs(chosen=chosen))
        self.assertEqual(s["ran"], 0)
        self.assertEqual([(k["cell"], k["reason"]) for k in s["skipped"] if k["reason"] != "no_chosen_method"],
                         [("P-03.FW", "done")])
        self.assertEqual(len(self.real_records()), 1)

    def test_two_view_real_face_gets_both_views(self):
        s = runner.run_real("real-02", **self.env.kwargs(chosen={"P-03": "P-03.FW"}))
        self.assertEqual(s["views"], ["front", "profile"])
        (r,) = self.real_records("real-02")
        self.assertEqual(set(r["views"]), {"front", "profile"})
        self.assertEqual(r["status"], "ok")
        self.assertEqual(len(s["illustrations"]), 2)

    def test_chosen_cell_that_does_not_run_locally_is_skipped_not_run(self):
        s = runner.run_real("real-01", **self.env.kwargs(chosen={"P-03": "P-03.FNULL", "P-01": "P-01.FW"}))
        self.assertEqual(sorted(r["cell"] for r in self.real_records()), ["P-01.FW"])
        self.assertIn(("P-03.FNULL", "not_run_locally"), [(k["cell"], k["reason"]) for k in s["skipped"]])


# ---------------- AC-4: --cells, 거절 ----------------
class NamedCellsTest(EnvCase):
    def test_ac4_named_frozen_cells_only(self):
        rc, out, err = self.env.cmd("real-batch", "real-01", "--cells", "P-03.FW")
        self.assertEqual(rc, commands.OK, out + err)
        self.assertEqual([r["cell"] for r in self.real_records()], ["P-03.FW"])

    def test_ac4_named_cell_that_does_not_fit_makes_nothing(self):
        rc, out, err = self.env.cmd("real-batch", "real-01", "--cells", "P-07.FW")
        self.assertEqual(rc, commands.OK, out + err)
        self.assertEqual(self.real_records(), [])

    def assert_refused(self, argv, words):
        rc, out, err = self.env.cmd(*argv)
        self.assertEqual(rc, commands.NOT_STARTED, out + err)
        for w in words:
            self.assertIn(w, err)
        self.assertEqual(self.env.records(kind=manifest.REAL), [])
        self.assertFalse(paths.manifest_path(self.env.root).exists() and self.env.records(kind="real"))

    def test_ac4_unfrozen_cell_refused(self):
        self.assert_refused(("real-batch", "real-01", "--cells", "P-03.FW", "P-06.FW"),
                            ["unfrozen", "P-06.FW", "error.E_UNFROZEN_CELL"])

    def test_ac4_cell_not_run_locally_refused(self):
        self.assert_refused(("real-batch", "real-01", "--cells", "P-03.FW", "P-03.FNULL"),
                            ["run_locally", "P-03.FNULL"])
        self.assert_refused(("real-batch", "real-01", "--cells", "P-03.FOFF"), ["run_locally", "P-03.FOFF"])

    def test_ac4_ac5_sample_face_refused(self):
        self.assert_refused(("real-batch", "face-05"), ["face-05", "role is rated"])
        self.assert_refused(("real-batch", "face-05", "--cells", "P-03.FW"), ["role is rated"])

    def test_unknown_and_unapproved_faces_refused(self):
        self.assert_refused(("real-batch", "real-99"), ["no such face"])
        self.assert_refused(("real-batch", "real-03", "--cells", "P-03.FW"), ["not approved"])

    def test_unknown_cell_refused(self):
        self.assert_refused(("real-batch", "real-01", "--cells", "P-03.NOPE"), ["unknown cell"])


# ---------------- AC-5: batch, tune 은 real 얼굴을 고르지 않는다 ----------------
class BatchTuneNeverRealTest(EnvCase):
    def test_ac5_batch_and_tune_never_select_real_faces(self):
        s = runner.run_batch(["P-03.FW", "P-01.FW"], **self.env.kwargs())
        self.assertEqual(sorted(s["faces"]), ["face-02", "face-05"])
        t = runner.run_tune(["P-06.FW"], **self.env.kwargs())
        self.assertEqual(t["faces"], ["face-05"])
        faces = {r["face_id"] for r in manifest.load(self.env.root)["records"]}
        self.assertFalse(any(f.startswith("real-") for f in faces), faces)
        self.assertEqual({r["kind"] for r in manifest.load(self.env.root)["records"]}, {"final", "tuning"})

    def test_tuning_face_set_to_real_face_is_refused(self):
        s = json.loads((self.env.config_dir / "simulator_config.json").read_text(encoding="utf-8"))
        s["tuning_face"] = "real-01"
        (self.env.config_dir / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
        with self.assertRaises(runner.NoTuningFaceError):
            runner.run_tune(["P-06.FW"], **self.env.kwargs())


# ---------------- 라벨 띠 ----------------
class RealLabelTest(EnvCase):
    def test_original_carries_real_photo_label_and_illustration_keeps_result_label(self):
        runner.run_real("real-01", **self.env.kwargs(chosen={"P-03": "P-03.FW"}))
        (r,) = self.real_records()
        files = r["views"]["front"]["files"]
        original = read_png(self.env.root / files["original"])
        src = face_input.load_face_input("real-01", self.env.root, view="front")["image"]
        font = labels.load_font()
        as_sample = labels.add_label(src, "original", STRINGS, font=font)[0]
        as_real = labels.add_label(src, labels.REAL_ORIGINAL, STRINGS, font=font)[0]
        self.assertEqual(original.shape, as_sample.shape)
        self.assertFalse(np.array_equal(original, as_sample))   # label.original 판과 다르다
        self.assertTrue(np.array_equal(original, as_real))       # 실제 사진 라벨 판과 같다
        ill = read_png(self.env.root / files["illustration"])
        strip = labels.make_strip(ill.shape[1], labels.label_lines("result", STRINGS), font=font)
        self.assertTrue(np.array_equal(ill[-labels.STRIP_H:], strip))

    def test_label_lines_real_original_reads_plain_ko_and_en_strings(self):
        self.assertEqual(labels.label_lines(labels.REAL_ORIGINAL, STRINGS),
                         (STRINGS["ko"]["label.real_original"], STRINGS["en"]["label.real_original"]))
        self.assertEqual(labels.label_key(labels.REAL_ORIGINAL), "label.real_original")
        with self.assertRaises(ValueError):
            labels.label_lines(labels.REAL_ORIGINAL, {"ko": {"label.real_original": "x"}, "en": {}})


# ---------------- manifest: kind real, 정면만 있는 기록 ----------------
class ManifestRealTest(unittest.TestCase):
    def test_kind_real_and_front_only_views(self):
        self.assertIn("real", manifest.KINDS)
        doc = manifest.empty_doc()
        r = manifest.make_record(doc, face_id="real-01", visible_change="P-03", method="FW", cell="P-03.FW",
                                 cell_version=1, kind="real", status="ok", face_views=("front",),
                                 views={"front": {"seed": 1, "attempts": 1}})
        self.assertEqual(set(r["views"]), {"front"})
        self.assertEqual(manifest.record_views(r), ("front",))
        self.assertEqual(manifest.view_status(r, "profile"), manifest.VIEW_NOT_RUN)
        self.assertIsNone(manifest.file_path(r, "original", None, "profile"))
        self.assertEqual(manifest.all_file_paths(r), [])
        with self.assertRaises(KeyError):
            manifest.view_record(r, "profile")
        # 얼굴에 없는 장면을 주거나, 정면이 없는 얼굴이면 거절
        with self.assertRaises(ValueError):
            manifest.make_record(doc, face_id="real-01", visible_change="P-03", method="FW", cell="P-03.FW",
                                 cell_version=1, kind="real", status="ok", face_views=("front",),
                                 views={"profile": {"seed": 1}})
        with self.assertRaises(ValueError):
            manifest.make_record(doc, face_id="real-01", visible_change="P-03", method="FW", cell="P-03.FW",
                                 cell_version=1, kind="real", status="ok", face_views=("profile",))
        # 두 장면 얼굴의 기록이 정면만이면 틀린 모양
        with self.assertRaises(ValueError):
            manifest.check_views(r, ("front", "profile"))
        # 예전 호출 (face_views 없음) 은 두 장면 그대로
        old = manifest.make_record(doc, face_id="face-05", visible_change="P-03", method="FW", cell="P-03.FW",
                                   cell_version=1, kind="final", status="ok")
        self.assertEqual(set(old["views"]), {"front", "profile"})
        manifest.check_views(old, ("front", "profile"))

    def test_real_records_never_mix_with_final_or_tuning(self):
        doc = manifest.empty_doc()
        common = dict(face_id="real-01", visible_change="P-03", method="FW", cell="P-03.FW", cell_version=1,
                      status="ok")
        fin = manifest.make_record(doc, kind="final", **common)
        manifest.put(doc, fin)
        real = manifest.make_record(doc, kind="real", face_views=("front",), **common)
        self.assertIsNone(manifest.put(doc, real))     # final 기록을 밀어내지 않는다
        self.assertEqual(len(doc["records"]), 2)
        self.assertEqual(manifest.query(doc, kind="real"), [real])
        self.assertEqual(manifest.query(doc, kind="final"), [fin])
        self.assertIs(manifest.find_pair(doc, "real-01", "P-03", "FW", 1, "real"), real)
        again = manifest.make_record(doc, kind="real", face_views=("front",), **common)
        self.assertIs(manifest.put(doc, again), real)  # real 짝 하나에 현재 기록 하나
        self.assertEqual(manifest.query(doc, kind="real"), [again])


# ---------------- 외부 API, Colab, 빌더 코드를 부르지 않는다 ----------------
BLOCKED = ("anthropic", "openai", "imagegen", "builder", "colab", "simulator.builder_routes",
           "simulator.lora_pack", "simulator.training_faces", "simulator.placeholders", "simulator.agent_routes",
           "httpx", "requests")

GUARD = r'''
import json, sys
sys.path.insert(0, %(sim)r)
BLOCKED = %(blocked)r
HITS = []

class Guard:
    """막은 모듈을 불러오려 하면 적어 두고 ImportError 를 낸다."""
    def find_spec(self, name, path=None, target=None):
        if any(name == b or name.startswith(b + ".") for b in BLOCKED):
            HITS.append(name)
            raise ImportError("blocked in real-batch test: " + name)
        return None

sys.meta_path.insert(0, Guard())
for b in BLOCKED:
    for m in [m for m in sys.modules if m == b or m.startswith(b + ".")]:
        del sys.modules[m]
from simulator import commands
rc = commands.main(json.loads(sys.argv[1]), run_options={"allow_fake": True})
loaded = sorted(m for m in sys.modules if any(m == b or m.startswith(b + ".") for b in BLOCKED))
print("GUARD-RESULT " + json.dumps({"rc": rc, "hits": HITS, "loaded": loaded}))
'''


class NoApiTest(EnvCase):
    def run_guarded(self, *argv):
        script = self.env.tmp / "guard_run.py"
        script.write_text(GUARD % {"sim": str(SIM_DIR), "blocked": BLOCKED}, encoding="utf-8")
        p = subprocess.run([sys.executable, "-W", "ignore", str(script), json.dumps(self.env.argv(*argv))],
                           cwd=str(self.env.tmp), capture_output=True, text=True, timeout=300)
        line = [l for l in p.stdout.splitlines() if l.startswith("GUARD-RESULT ")]
        self.assertEqual(len(line), 1, p.stdout + p.stderr)
        return json.loads(line[0][len("GUARD-RESULT "):]), p.stdout

    def test_real_batch_never_imports_api_clients_colab_or_builder(self):
        self.env.batch_and_rate_yes()
        # 선택된 방법 (요약을 읽는 길) 과 --cells 두 길 모두
        res, out = self.run_guarded("real-batch", "real-01")
        self.assertEqual(res, {"rc": 0, "hits": [], "loaded": []}, out)
        res, out = self.run_guarded("real-batch", "real-02", "--cells", "P-03.FW")
        self.assertEqual(res, {"rc": 0, "hits": [], "loaded": []}, out)
        self.assertEqual(sorted(r["cell"] for r in self.real_records()), ["P-01.FW", "P-03.FW"])
        self.assertEqual(len(self.real_records("real-02")), 1)


if __name__ == "__main__":
    unittest.main()

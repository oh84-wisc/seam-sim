"""T9 테스트: `tune` 이 LoRA 셀 하나를 여러 체크포인트 x 강도로 훑는다 (edit-LoRA 스펙 AC-2.8, 이야기 35, 36, 37).

T8 의 test_lora_live 와 같은 임시 설정(가상 FICTIONAL 방법 WBASE / WLORA, 가상 LoRA 셀, 가상 체크포인트 이름)과
같은 프로세스 가짜 worker 클라이언트(FakeClient)를 쓴다. 모델도 가중치도 읽지 않는다.
얼굴, 이미지, 등록부는 모두 가상이다 (실제 얼굴 아님). 데이터는 임시 폴더에만 쓴다.
진짜 sim/cells.json, sim/methods.json 은 읽지도 쓰지도 않는다 (모듈 끝에서 바뀌지 않았는지 본다).
"""
import io
import json
import unittest
from unittest import mock

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import SIM_DIR

from simulator import commands, manifest, runner, worker
from test_lora_live import CK_A, CK_B, FACES, FAKE_BASE, Env, FakeClient, lora_cell

VIEWS = ("front", "profile")
REAL = {}


def setUpModule():
    for name in ("cells.json", "methods.json"):
        REAL[name] = (SIM_DIR / name).read_bytes()


def tearDownModule():
    for name, data in REAL.items():
        if (SIM_DIR / name).read_bytes() != data:
            raise AssertionError("test_lora_tune changed the real sim/%s" % name)


def plain_cell(vc):
    """LoRA 가 아닌 보통 셀 (방법 WBASE)."""
    c = lora_cell(vc, method="WBASE")
    del c["lora_checkpoint"], c["lora_strength"]
    return c


def setting(rec, view):
    n = rec["views"][view]["notes"]
    return ({"folder": n["lora_folder"], "file": n["lora_file"]}, n["lora_strength"])


SWEEP4 = [(CK_A, 0.6), (CK_A, 1.0), (CK_B, 0.6), (CK_B, 1.0)]


class Case(unittest.TestCase):
    CELLS = None

    def setUp(self):
        self.env = Env(self.CELLS or [lora_cell("P-03", checkpoint=CK_A, strength=0.8)])
        self.cells_before = (self.env.cfg / "cells.json").read_bytes()

    def tearDown(self):
        self.env.close()

    def tune(self, cell_ids, sweep=None):
        with mock.patch.object(worker, "WorkerClient", FakeClient):
            return runner.run_tune(cell_ids, lora_sweep=sweep, **self.env.kwargs())

    def cmd(self, *argv):
        """명령줄 tune (가짜 worker). -> (종료 코드, 출력, 오류 출력)"""
        reg_path = self.env.tmp / "face_registry.json"
        reg_path.write_text(json.dumps({"faces_folder": "sim/data/faces", "faces": FACES}), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(worker, "WorkerClient", FakeClient):
            rc = commands.main(["tune", *argv, "--data-root", str(self.env.root), "--config-dir", str(self.env.cfg),
                                "--registry", str(reg_path)], out=out, err=err,
                               run_options={"allow_fake": True, "swap_reader": lambda: 0.0})
        return rc, out.getvalue(), err.getvalue()

    def assert_nothing_written(self):
        self.assertFalse(manifest.paths.manifest_path(self.env.root).exists() and self.env.records())
        self.assertEqual(FakeClient.INSTANCES, [])
        self.assertEqual((self.env.cfg / "cells.json").read_bytes(), self.cells_before)


# ---------------- AC-2.8, 이야기 35, 36 ----------------
class SweepTest(Case):
    def test_ac_2_8_two_strengths_two_checkpoints_make_four_items_with_both_views(self):
        s = self.tune(["P-03.WLORA"], SWEEP4)
        self.assertEqual((s["planned"], s["ran"], s["ok"], s["failed"]), (4, 4, 4, 0))
        recs = self.env.records()
        self.assertEqual(len(recs), 4)
        got = []
        for r in recs:
            self.assertEqual((r["kind"], r["status"], r["face_id"], r["cell"], r["cell_version"]),
                             ("tuning", "ok", "face-a", "P-03.WLORA", 1))
            for v in VIEWS:
                self.assertEqual(manifest.view_status(r, v), "ok")
                for k in manifest.FILE_KINDS:
                    self.assertTrue(manifest.file_path(r, k, self.env.root, v).is_file())
            # 두 장면 모두 같은 설정이 적혔다 (이야기 36)
            self.assertEqual(setting(r, "front"), setting(r, "profile"))
            got.append(setting(r, "front"))
        self.assertEqual(sorted(got, key=repr), sorted(SWEEP4, key=repr))
        # summary 에 확정된 설정 순서, cells 에는 셀 한 번
        self.assertEqual(s["lora_sweep"], [{"lora_folder": ck["folder"], "lora_file": ck["file"],
                                            "lora_strength": st} for ck, st in SWEEP4])
        self.assertEqual(s["cells"], [{"cell": "P-03.WLORA", "version": 1}])
        # 설정마다 worker 하나, 앞 worker 를 닫은 뒤 다음을 연다
        kinds = [(e[0], e[1]) for e in FakeClient.EVENTS]
        self.assertEqual(kinds, [(a, i) for i in range(4) for a in ("start", "close")])
        self.assertEqual([(c.lora["folder"], c.lora["file"], c.lora["strength"]) for c in FakeClient.INSTANCES],
                         [(ck["folder"], ck["file"], st) for ck, st in SWEEP4])
        # 훑기는 셀을 바꾸지 않는다
        self.assertEqual((self.env.cfg / "cells.json").read_bytes(), self.cells_before)

    def test_story_35_items_share_per_view_seeds(self):
        self.tune(["P-03.WLORA"], SWEEP4)
        recs = self.env.records()
        settings = json.loads((self.env.cfg / "simulator_config.json").read_text(encoding="utf-8"))
        entry = dict(FAKE_BASE)
        for v in VIEWS:
            seeds = {r["views"][v]["seed"] for r in recs}
            self.assertEqual(seeds, {runner.view_seeds(entry, settings, v)[0]}, v)
        self.assertNotEqual(recs[0]["views"]["front"]["seed"], recs[0]["views"]["profile"]["seed"])

    def test_only_strengths_uses_current_checkpoint(self):
        s = self.tune(["P-03.WLORA"], [(None, 0.5), (None, 1.2)])
        self.assertEqual(s["ok"], 2)
        self.assertEqual([setting(r, "front") for r in self.env.records()], [(CK_A, 0.5), (CK_A, 1.2)])

    def test_only_checkpoints_uses_current_strength(self):
        s = self.tune(["P-03.WLORA"], [(CK_A, None), (CK_B, None)])
        self.assertEqual(s["ok"], 2)
        self.assertEqual([setting(r, "profile") for r in self.env.records()], [(CK_A, 0.8), (CK_B, 0.8)])

    def test_without_sweep_uses_cells_current_setting(self):
        s = self.tune(["P-03.WLORA"])
        self.assertEqual((s["ran"], s["ok"]), (1, 1))
        self.assertNotIn("lora_sweep", s)
        r = self.env.records()[0]
        for v in VIEWS:
            self.assertEqual(setting(r, v), (CK_A, 0.8))
        self.assertEqual(FakeClient.INSTANCES[0].lora,
                         {"folder": CK_A["folder"], "file": CK_A["file"], "strength": 0.8, "visible_change": "P-03"})

    def test_rerun_same_sweep_skips_done_and_new_strength_runs(self):
        self.tune(["P-03.WLORA"], SWEEP4)
        again = self.tune(["P-03.WLORA"], SWEEP4)
        self.assertEqual((again["ran"], again["records"]), (0, []))
        done = [x for x in again["skipped"] if x["reason"] == "done"]
        self.assertEqual(len(done), 4)
        self.assertEqual(len(self.env.records()), 4)
        # 강도 하나만 다르면 건너뛰지 않는다 (같은 것은 건너뛴다)
        third = self.tune(["P-03.WLORA"], [(CK_A, 0.6), (CK_A, 0.7)])
        self.assertEqual(third["ran"], 1)
        self.assertEqual([x["lora"]["lora_strength"] for x in third["skipped"] if x["reason"] == "done"], [0.6])
        self.assertEqual(setting(self.env.records()[-1], "front"), (CK_A, 0.7))
        self.assertEqual(len(self.env.records()), 5)

    def test_bad_checkpoint_fails_that_item_only(self):
        # 등록부 검사는 방법 준비(prepare)에서: 그 설정의 항목만 failed / error, 다른 설정은 그대로 돈다
        original_start = FakeClient.start

        def start(client):
            if client.lora["folder"] == CK_B["folder"]:
                FakeClient.EVENTS.append(("start", FakeClient.INSTANCES.index(client), client.lora))
                raise worker.WorkerStartError("prepare_failed", "LoraNotRegistered: no",
                                              error_key="error.E_LORA_NOT_REGISTERED", params={})
            return original_start(client)

        with mock.patch.object(FakeClient, "start", start):
            s = self.tune(["P-03.WLORA"], [(CK_A, 1.0), (CK_B, 1.0)])
        self.assertEqual((s["ok"], s["failed"]), (1, 1))
        bad = [r for r in self.env.records() if r["status"] == "failed"][0]
        self.assertEqual(bad["views"]["front"]["notes"]["error_key"], "error.E_LORA_NOT_REGISTERED")
        self.assertEqual(setting(bad, "front"), (CK_B, 1.0))


# ---------------- 거절: 아무것도 만들지 않는다 ----------------
class RefuseTest(Case):
    CELLS = [lora_cell("P-03", checkpoint=CK_A, strength=None), lora_cell("P-06", checkpoint=CK_B, strength=1.0),
             plain_cell("P-03")]

    def test_runner_refuses_no_cell_two_cells_non_lora_cell(self):
        for ids in (None, [], ["P-03.WLORA", "P-06.WLORA"]):
            with self.assertRaises(runner.LoraSweepError, msg=ids) as cm:
                self.tune(ids, [(CK_A, 1.0)])
            self.assertIn("exactly one", str(cm.exception))
        with self.assertRaises(runner.LoraSweepError) as cm:
            self.tune(["P-03.WBASE"], [(CK_A, 1.0)])
        self.assertIn("not an edit LoRA cell", str(cm.exception))
        self.assert_nothing_written()

    def test_runner_refuses_missing_current_value(self):
        with self.assertRaises(runner.LoraSweepError) as cm:
            self.tune(["P-03.WLORA"], [(CK_B, None)])
        self.assertEqual(cm.exception.error_key, "error.E_LORA_NOT_SET")
        self.assertEqual(cm.exception.missing, ["lora_strength"])
        self.assert_nothing_written()

    def test_runner_refuses_bad_values(self):
        for bad in [({"folder": "a/b", "file": "x.safetensors"}, 1.0), (CK_A, 0), (CK_A, -1.0), (CK_A, True)]:
            with self.assertRaises(runner.LoraSweepError, msg=bad):
                self.tune(["P-06.WLORA"], [bad])
        self.assert_nothing_written()

    def test_cli_refuses_no_cell_two_cells_non_lora_cell(self):
        for argv in (("--lora-strength", "0.8"),
                     ("P-03.WLORA", "P-06.WLORA", "--lora-strength", "0.8"),
                     ("P-03.WBASE", "--lora-checkpoint", "%s/%s" % (CK_A["folder"], CK_A["file"]))):
            rc, out, err = self.cmd(*argv)
            self.assertEqual(rc, commands.NOT_STARTED, (argv, out, err))
            self.assertTrue("exactly one named LoRA cell" in err or "not an edit LoRA cell" in err, err)
            self.assertEqual(out, "")
        self.assert_nothing_written()

    def test_cli_refuses_bad_values_and_missing_current_value(self):
        cases = [(("P-06.WLORA", "--lora-strength", "abc"), "must be a number"),
                 (("P-06.WLORA", "--lora-strength", "0"), "positive number"),
                 (("P-06.WLORA", "--lora-checkpoint", "only-folder"), "FOLDER/FILE"),
                 (("P-06.WLORA", "--lora-checkpoint", "f/x.bin"), ".safetensors"),
                 (("P-03.WLORA", "--lora-checkpoint", "%s/%s" % (CK_B["folder"], CK_B["file"])), "lora_strength")]
        for argv, text in cases:
            rc, out, err = self.cmd(*argv)
            self.assertEqual(rc, commands.NOT_STARTED, argv)
            self.assertIn(text, err, argv)
        self.assert_nothing_written()


class CliTest(Case):
    CELLS = [lora_cell("P-03", checkpoint=None, strength=None)]

    def test_cli_sweep_makes_four_items_and_prints_settings(self):
        rc, out, err = self.cmd("P-03.WLORA", "--lora-strength", "0.6", "--lora-strength", "1.0",
                                "--lora-checkpoint", "%s/%s" % (CK_A["folder"], CK_A["file"]),
                                "--lora-checkpoint", "%s/%s" % (CK_B["folder"], CK_B["file"]))
        self.assertEqual(rc, commands.OK, err)
        recs = self.env.records()
        self.assertEqual(sorted((setting(r, "front") for r in recs), key=repr), sorted(SWEEP4, key=repr))
        self.assertIn("ran 4, ok 4", out)
        self.assertEqual(out.count("sweep    LoRA"), 4)
        self.assertIn("[LoRA %s/%s, strength 0.6]" % (CK_B["folder"], CK_B["file"]), out)
        self.assertEqual((self.env.cfg / "cells.json").read_bytes(), self.cells_before)
        # 다시: 모두 done
        rc, out, err = self.cmd("P-03.WLORA", "--lora-strength", "0.6", "--lora-strength", "1.0",
                                "--lora-checkpoint", "%s/%s" % (CK_A["folder"], CK_A["file"]),
                                "--lora-checkpoint", "%s/%s" % (CK_B["folder"], CK_B["file"]))
        self.assertIn("ran 0", out)
        self.assertEqual(out.count("(done)"), 4)

    def test_cli_null_cell_without_sweep_prints_missing_fields(self):
        rc, out, err = self.cmd("P-03.WLORA")
        self.assertEqual(rc, commands.OK, err)
        self.assertIn("(lora_not_set: missing lora_checkpoint, lora_strength)", out)
        self.assertEqual(self.env.records(), [])


# ---------------- 이야기 37: 설정은 기록 notes 에만 ----------------
class BlindFieldsTest(Case):
    def test_setting_only_in_view_notes(self):
        self.tune(["P-03.WLORA"], [(CK_A, 0.6), (CK_B, 1.0)])
        a, b = self.env.records()
        # 설정이 다른 두 기록은 notes 와 id / 시간 말고는 모양이 같다: 설정이 다른 필드로 새지 않는다
        for k in a:
            if k in ("id", "views", "created_at"):
                continue
            self.assertEqual(a[k], b[k], k)
        for v in VIEWS:
            for k in a["views"][v]:
                if k in ("notes", "files", "gen_seconds", "peak_rss_mb", "gpu_mem_peak_mb", "change_inside_mean",
                         "drift_outside_mean"):
                    continue
                self.assertEqual(a["views"][v][k], b["views"][v][k], (v, k))
            text = json.dumps({k: x for k, x in a["views"][v].items() if k != "notes"})
            self.assertNotIn(CK_A["file"], text)
            self.assertNotIn(CK_A["folder"], text)


if __name__ == "__main__":
    unittest.main()

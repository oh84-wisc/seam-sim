"""얼굴 만들기 T8 테스트: 주인 명령 smoke / eval / report (AC-23 명령 절반, AC-24 평가 절반, 이야기 54, 55, 58).

- 진짜 실행 표시(live flag)는 어떤 테스트도 쓰지 않는다. 표시 없이 부르면 거절하고 클라이언트를 하나도 만들지 않는지 본다.
- --dry-run 은 가짜만 쓴다: 가짜 Haiku 대본(agent.fake_client.FakeTransport), FakeImageTransport 하위 전송,
  가짜 검출기, 가짜 방법(methods/fake.py), 가짜 판정(DryRunJudge). 진짜 전송을 만드는 함수는 테스트 동안
  부르면 실패하도록 바꿔 둔다. 진짜 .env 는 읽지 않는다. 데이터 루트는 임시 폴더다.
- 보고서 숫자는 builder.eval 의 dry-run 대본(PATTERNS, DRY_JUDGE_RULES)과 sim/builder_eval.json 의 조합으로 손으로 센 값과 비교한다.
모든 얼굴, 고른 값, 판정은 가상(FICTIONAL)이다.
"""
import contextlib
import io
import json
import re
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from sim_support import SIM_DIR, make_temp_root, remove_temp_root

from agent import settings as agent_settings
from agent import usage as agent_usage
from builder import __main__ as M
from builder import eval as E
from builder import picks as P
from imagegen import client as image_client
from imagegen import fake as image_fake
from imagegen import usage as image_usage

TABLE = P.load_table()
LIVE_FLAG = "--" + "live"   # 이 파일에도 그 글자를 그대로 쓰지 않는다 (grep 확인용)

# 진짜 클라이언트/전송을 만드는 곳: 테스트 동안 부르면 실패한다
REAL_MAKERS = ("agent.model_client.real_transport", "agent.model_client.read_api_key",
               "imagegen.client.real_transport", "imagegen.client.real_transport_from_config",
               "imagegen.client.read_api_key")
# 거절 때는 가짜를 포함해 어떤 클라이언트도 만들면 안 된다
ALL_MAKERS = REAL_MAKERS + ("agent.model_client.ModelClient", "imagegen.client.ImageClient",
                            "agent.fake_client.FakeTransport", "builder.eval.dry_run_setup",
                            "builder.eval.live_setup")


def run_main(*argv):
    out, err = io.StringIO(), io.StringIO()
    rc = M.main(list(argv), out=out, err=err)
    return rc, out.getvalue(), err.getvalue()


class Patched:
    """이름들을 '부르면 실패하는' 가짜로 바꾼다. .mocks 로 불린 횟수를 본다."""

    def __init__(self, test, names):
        self.mocks = {}
        for name in names:
            p = mock.patch(name, side_effect=AssertionError("%s must not be called" % name))
            self.mocks[name] = p.start()
            test.addCleanup(p.stop)

    def called(self):
        return [n for n, m in self.mocks.items() if m.called]


class RefusesWithoutLiveFlag(unittest.TestCase):
    """AC-23 (명령 절반): 표시 없이 부르면 시작하지 않고(종료 2) 클라이언트도 전송도 만들지 않는다."""

    def setUp(self):
        self.root = make_temp_root("builder-t8-refuse-")
        self.addCleanup(remove_temp_root, self.root)
        self.p = Patched(self, ALL_MAKERS)

    def assert_refused(self, argv, words):
        rc, out, err = run_main(*argv)
        self.assertEqual(rc, M.NOT_STARTED, (out, err))
        for w in words:
            self.assertIn(w, err)
        self.assertEqual(self.p.called(), [])
        self.assertFalse((self.root / "builder").exists())   # 아무것도 쓰지 않았다

    def test_smoke_refuses(self):
        self.assert_refused(["smoke", "--data-root", str(self.root)], ["refusing", "smoke", "--dry-run"])

    def test_eval_refuses(self):
        self.assert_refused(["eval", "--data-root", str(self.root)], ["refusing", "eval", "--dry-run"])

    def test_eval_refuses_even_with_other_options(self):
        self.assert_refused(["eval", "--data-root", str(self.root), "--only", "mix-01"], ["refusing"])

    def test_dry_run_with_env_refuses(self):
        """가짜는 진짜 키와 섞지 않는다: --dry-run --env 는 거절 (키 파일도 읽지 않는다)."""
        self.assert_refused(["eval", "--dry-run", "--env", str(self.root / "no.env"), "--data-root",
                             str(self.root)], ["--env"])
        self.assert_refused(["smoke", "--dry-run", "--env", str(self.root / "no.env"), "--data-root",
                             str(self.root)], ["--env"])


class RejectsAbbreviationsAndUnknownMixes(unittest.TestCase):
    """줄인 표시(예: 진짜 실행 표시의 앞부분)는 받아들이지 않고, 모르는 조합 id 는 폴더를 쓰기 전에 거절한다."""

    def setUp(self):
        self.root = make_temp_root("builder-t8-abbrev-")
        self.addCleanup(remove_temp_root, self.root)
        self.p = Patched(self, ALL_MAKERS)

    def test_abbreviated_live_flag_rejected(self):
        for argv in (["eval", LIVE_FLAG[:-1], "--data-root", str(self.root)],     # 끝 한 글자를 뺀 표시
                     ["smoke", LIVE_FLAG[:3], "--data-root", str(self.root)]):    # 앞 세 글자만
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    run_main(*argv)
            self.assertEqual(cm.exception.code, 2, argv)
        self.assertEqual(self.p.called(), [])
        self.assertFalse((self.root / "builder").exists())

    def test_unknown_mix_ids_leave_no_folder(self):
        """eval --only / smoke --mix 의 모르는 id: 종료 2, 클라이언트 없음, fixture 폴더도 없음."""
        for argv in (["eval", "--dry-run", "--only", "nope", "--data-root", str(self.root)],
                     ["eval", "--dry-run", "--only", "mix-01", "nope", "--data-root", str(self.root)],
                     ["smoke", "--dry-run", "--mix", "nope", "--data-root", str(self.root)]):
            rc, out, err = run_main(*argv)
            self.assertEqual(rc, M.NOT_STARTED, argv)
            self.assertIn("unknown mix id", err)
        self.assertEqual(self.p.called(), [])
        self.assertFalse((self.root / "builder").exists())


class LiveGate(unittest.TestCase):
    """진짜 실행 전 확인 (함수만 부른다. 명령에 live 표시는 넘기지 않는다)."""

    def test_draft_table_and_image_config_block(self):
        """지금 저장소의 표와 이미지 설정은 DRAFT -> 둘 다 빠진 것으로 알려 준다."""
        b = E.live_blockers(TABLE, image_client.load_image_config())
        if TABLE.get("status") != E.APPROVED:
            self.assertTrue(any("builder_config.json" in x and "APPROVED" in x for x in b), b)
        if image_client.load_image_config().get("status") != E.APPROVED:
            self.assertTrue(any("image_config.json" in x for x in b), b)

    def test_approved_passes_and_too_many_images_blocks(self):
        t = dict(TABLE, status="APPROVED")
        ic = dict(image_client.load_image_config(), status="APPROVED")
        self.assertEqual(E.live_blockers(t, ic), [])
        t2 = dict(t, agent=dict(t["agent"], max_images=13))
        self.assertTrue(any("max_images" in x for x in E.live_blockers(t2, ic)))
        self.assertEqual(len(E.live_blockers({"status": "DRAFT", "agent": t["agent"]}, {"status": "DRAFT"})), 2)


class MixesFile(unittest.TestCase):
    """sim/builder_eval.json: 8-12 조합, 가상 표시, 모든 특징의 모든 값이 한 번 이상."""

    def setUp(self):
        self.doc = json.loads((SIM_DIR / "builder_eval.json").read_text(encoding="utf-8"))

    def test_count_and_fictional(self):
        self.assertIs(self.doc["fictional"], True)
        self.assertIn("FICTIONAL", self.doc["status"] + self.doc["_note"])
        self.assertTrue(8 <= len(self.doc["mixes"]) <= 12, len(self.doc["mixes"]))

    def test_every_value_of_every_trait_appears(self):
        used = {}
        for m in self.doc["mixes"]:
            for tid, vid in m["picks"].items():
                used.setdefault(tid, set()).add(vid)
        for tid, t in TABLE["traits"].items():
            for v in t["values"]:
                self.assertIn(v["id"], used.get(tid, set()), "%s=%s is in no mix" % (tid, v["id"]))

    def test_mixes_are_valid_picks(self):
        _, mixes = E.load_mixes(table=TABLE)
        self.assertEqual(len({m["id"] for m in mixes}), len(mixes))
        self.assertEqual(E.missing_values(mixes, TABLE), {})
        for m in self.doc["mixes"]:
            self.assertEqual(P.normalise(m["picks"], TABLE), m["picks"])   # 모든 특징을 적었다


class DryRunEval(unittest.TestCase):
    """AC-24 (평가 절반): eval --dry-run 이 가짜로 돌고 보고서 숫자가 손으로 센 값과 같다."""

    @classmethod
    def setUpClass(cls):
        cls.root = make_temp_root("builder-t8-eval-")
        cls.patchers = [mock.patch(n, side_effect=AssertionError("%s must not be called" % n)) for n in REAL_MAKERS]
        cls.mocks = [p.start() for p in cls.patchers]
        try:
            cls.rc, cls.out, cls.err = run_main("eval", "--dry-run", "--data-root", str(cls.root))
        finally:
            for p in cls.patchers:
                p.stop()
        runs = sorted((cls.root / "builder" / "eval").iterdir())
        cls.run_dir = runs[0]
        cls.report = json.loads((cls.run_dir / "report.json").read_text(encoding="utf-8"))
        cls.builds = [json.loads((d / "build.json").read_text(encoding="utf-8"))
                      for d in sorted((cls.run_dir / "builds").iterdir())]

    @classmethod
    def tearDownClass(cls):
        remove_temp_root(cls.root)

    # --- 손으로 센 값 ---
    # 조합 10개, 대본은 차례로 pass, retry, none (1..10 = P R N P R N P R N P).
    #   pass : 후보 1, 이미지 2 (generate 1, edit 1), 모델 호출 6, 자리 2 (처음 통과 2, 다시 해서 통과 2)
    #   retry: 후보 2, 이미지 6 (generate 3, edit 3), 모델 호출 15, 자리 4 (처음 2, 다시 해서 4)
    #   none : 후보 0, 이미지 3 (generate 3), 모델 호출 8, 자리 1 (0, 0)
    # -> 빌드 10, 후보 있는 빌드 7, 후보 4*1+3*2 = 10, 이미지 4*2+3*6+3*3 = 35,
    #    generate 4+9+9 = 22, edit 4+9 = 13, 빌드 모델 호출 4*6+3*15+3*8 = 93,
    #    자리 4*2+3*4+3*1 = 23, 처음 통과 4*2+3*2 = 14, 다시 해서 통과 4*2+3*4 = 20.
    # 예시 그림 (가상 fixture 의 선택된 방법: P-01, P-03, P-06, P-07. P-08 은 선택된 방법 없음):
    #   맞음: eyelid monolid -> P-01, lips thin -> P-03, nose low_flat -> P-06, jaw broad_square -> P-07.
    #   가짜 판정: P-03 처음 no 다시 yes, P-07 두 번 no, 나머지 처음 yes.
    #   mix-01 P: P-01 P-03 P-06 P-07 -> 작업 4, 처음 2, ready 3
    #   mix-02 R: 모두 맞지 않음 -> 작업 0
    #   mix-04 P: P-06 -> 1, 1, 1
    #   mix-05 R: P-01 P-07 -> 2, 1, 1
    #   mix-07 P: P-03 P-07 -> 2, 0, 1
    #   mix-08 R: P-01 P-06 P-07 -> 3, 2, 2
    #   mix-10 P: P-01 P-03 P-07 -> 3, 1, 2
    #   -> 고른 얼굴 7, 작업 15, 처음 통과 7, ready 10, failed_check 5,
    #      판정 호출 P-01 4 + P-06 3 + P-03 3*2 + P-07 5*2 = 23.
    def per_call_usd(self):
        img = image_client.load_image_config()["rates_usd_per_million"]
        g = image_usage.estimate_usd(image_fake.FAKE_USAGE["generate"]["text"], 0,
                                     image_fake.FAKE_USAGE["generate"]["output"], img)
        e = image_usage.estimate_usd(image_fake.FAKE_USAGE["edit"]["text"], image_fake.FAKE_USAGE["edit"]["image"],
                                     image_fake.FAKE_USAGE["edit"]["output"], img)
        h = agent_usage.estimate_usd(100, 0, 0, 20, agent_settings.load_agent_config()["rates_usd_per_million"])
        return g, e, h

    def test_command_finished_on_fakes(self):
        self.assertEqual(self.rc, M.OK, (self.out, self.err))
        self.assertIn("DRY RUN", self.out)
        for m in self.mocks:
            self.assertFalse(m.called)   # 진짜 전송도 키 읽기도 없었다
        run = json.loads((self.run_dir / "run.json").read_text(encoding="utf-8"))
        self.assertEqual((run["mode"], run["fictional"]), ("dry_run", True))
        self.assertEqual(self.report["mode"], "dry_run")

    def test_face_check_and_build_numbers(self):
        r = self.report
        self.assertEqual(r["builds"], 10)
        self.assertEqual(r["face_check"]["slots"], 23)
        self.assertEqual(r["face_check"]["first_try_passed"], 14)
        self.assertEqual(r["face_check"]["after_retry_passed"], 20)
        self.assertAlmostEqual(r["face_check"]["first_try_pass_rate"], 14 / 23, places=4)
        self.assertAlmostEqual(r["face_check"]["after_retry_pass_rate"], 20 / 23, places=4)
        self.assertEqual(r["builds_with_candidate"], {"count": 7, "rate": 0.7})
        self.assertEqual(r["candidates"], {"total": 10, "per_build": 1.0})
        self.assertEqual(r["images"], {"total": 35, "per_build": 3.5})
        self.assertEqual([b["pattern"] for b in self.builds], list(E.PATTERNS) * 3 + ["pass"])
        self.assertEqual([b["build"]["turns"] for b in self.builds], [6, 15, 8] * 3 + [6])

    def test_usd_and_minutes(self):
        g, e, h = self.per_call_usd()
        r = self.report
        self.assertAlmostEqual(r["usd"]["total"], 22 * g + 13 * e + 93 * h, places=5)
        self.assertAlmostEqual(r["usd"]["per_build"], (22 * g + 13 * e + 93 * h) / 10, places=5)
        self.assertAlmostEqual(r["usd"]["image_per_build"], (22 * g + 13 * e) / 10, places=5)
        self.assertAlmostEqual(r["usd"]["haiku_per_build"], 93 * h / 10, places=6)
        # 시간은 손으로 셀 수 없다: 빌드 결과의 초를 더한 값과 같은지 본다
        secs = sum(b["build"]["seconds"] for b in self.builds)
        self.assertAlmostEqual(r["minutes"]["per_build"], secs / 60.0 / 10, places=5)
        self.assertGreater(r["minutes"]["total"], 0.0)

    def test_illustration_numbers(self):
        _, _, h = self.per_call_usd()
        ill = self.report["illustrations"]
        self.assertEqual((ill["builds"], ill["jobs"], ill["first_try_passed"], ill["after_retry_passed"],
                          ill["failed_check"], ill["unfinished"]), (7, 15, 7, 10, 5, 0))
        self.assertAlmostEqual(ill["first_try_pass_rate"], 7 / 15, places=4)
        self.assertAlmostEqual(ill["after_retry_pass_rate"], 10 / 15, places=4)
        self.assertAlmostEqual(ill["usd_total"], 23 * h, places=6)
        self.assertGreater(ill["minutes_total"], 0.0)
        rows = {p["mix_id"]: p["illustrations"] for p in self.report["per_build"]}
        want = {"mix-01": (4, 2, 3), "mix-02": (0, 0, 0), "mix-04": (1, 1, 1), "mix-05": (2, 1, 1),
                "mix-07": (2, 0, 1), "mix-08": (3, 2, 2), "mix-10": (3, 1, 2)}
        for mix, (jobs, first, ready) in want.items():
            self.assertEqual((rows[mix]["jobs"], rows[mix]["first_try_passed"], rows[mix]["ready"]),
                             (jobs, first, ready), mix)
        for mix in ("mix-03", "mix-06", "mix-09"):
            self.assertIsNone(rows[mix])   # 후보가 없으면 예시 그림도 없다

    def test_judge_owner_agreement_slot_is_empty(self):
        slot = self.report["judge_owner_agreement"]
        self.assertIsNone(slot["traits"])
        self.assertIsNone(slot["illustrations"])

    def test_folder_layout_for_marking(self):
        """표시 페이지(T11)가 쓸 것: 후보마다 이미지, 고른 값, 특징별 판정 / 예시 그림마다 이미지와 확인 결과."""
        self.assertTrue((self.run_dir / "report.md").is_file())
        for b, d in zip(self.builds, sorted((self.run_dir / "builds").iterdir())):
            self.assertEqual(d.name, "%02d-%s" % (b["index"], b["mix_id"]))
            self.assertTrue((d / b["build"]["log_file"]).is_file())
            for c in b["candidates"]:
                cj = json.loads((d / c["json"]).read_text(encoding="utf-8"))
                self.assertEqual(cj["picks"], b["picks"])
                for view in ("front", "profile"):
                    self.assertTrue((d / c["views"][view]).is_file())
                    self.assertEqual(set(cj["views"][view]["trait_verdicts"]), set(b["picks"]))
            if b["illustrations"] is None:
                self.assertIsNone(b["picked"])
                continue
            self.assertEqual(b["picked"]["candidate"], 1)   # 언제나 첫 후보
            self.assertTrue((d / b["illustrations"]["check_log"]).is_file() or
                            not any(t["attempts"] for t in b["illustrations"]["treatments"]))
            for t in b["illustrations"]["treatments"]:
                if t["state"] == "ready":
                    for view in ("front", "profile"):
                        for kind in ("illustration", "original"):
                            self.assertTrue((d / t["files"][view][kind]).is_file())
                else:
                    self.assertIsNone(t["files"])
                if t["state"] == "failed_check":
                    self.assertEqual([a["passed"] for a in t["attempts"]], [False, False])

    def test_outputs_are_git_ignored(self):
        """기본 데이터 루트의 평가/스모크 폴더는 git 이 무시한다."""
        self.assertEqual(E.eval_root(), SIM_DIR / "data" / "builder" / "eval")
        for p in (E.eval_root() / "x" / "report.json", E.smoke_root() / "x" / "smoke.json",
                  E.eval_root() / "x" / "builds" / "01-mix-01" / "candidates" / "1-front.png"):
            res = subprocess.run(["git", "check-ignore", "-q", str(p)], cwd=str(SIM_DIR), capture_output=True)
            self.assertEqual(res.returncode, 0, p)

    def test_report_command_recomputes_and_keeps_marking(self):
        """report 명령: 파일만 읽어 같은 숫자를 다시 쓰고, T11 이 채운 칸은 그대로 둔다."""
        rp = self.run_dir / "report.json"
        doc = json.loads(rp.read_text(encoding="utf-8"))
        doc["judge_owner_agreement"] = {"traits": 0.9, "illustrations": 0.8, "filled_by": "FICTIONAL test"}
        rp.write_text(json.dumps(doc), encoding="utf-8")
        rc, out, err = run_main("report", str(self.run_dir))
        self.assertEqual(rc, M.OK, err)
        new = json.loads(rp.read_text(encoding="utf-8"))
        for k in ("face_check", "builds_with_candidate", "candidates", "images", "usd", "minutes", "illustrations"):
            self.assertEqual(new[k], self.report[k], k)
        self.assertEqual(new["judge_owner_agreement"]["traits"], 0.9)
        rc, _, err = run_main("report", str(self.root))
        self.assertEqual(rc, M.NOT_STARTED)


class DryRunSmoke(unittest.TestCase):
    """smoke --dry-run: 빌드 하나 (첫 조합, 대본 pass), 짧은 요약을 출력한다. 예시 그림은 돌리지 않는다."""

    def test_one_build_summary(self):
        root = make_temp_root("builder-t8-smoke-")
        self.addCleanup(remove_temp_root, root)
        p = Patched(self, REAL_MAKERS)
        rc, out, err = run_main("smoke", "--dry-run", "--data-root", str(root))
        self.assertEqual(rc, M.OK, (out, err))
        self.assertEqual(p.called(), [])
        self.assertRegex(out, r"status done \(finish\), images 2, usd [0-9.]+, seconds [0-9.]+, candidates 1")
        m = re.search(r"log: (.+)", out)
        self.assertTrue(Path(m.group(1).strip()).is_file())
        run_dir = next((root / "builder" / "smoke").iterdir())
        s = json.loads((run_dir / "smoke.json").read_text(encoding="utf-8"))
        self.assertEqual((s["mix_id"], s["images"], s["mode"]), ("mix-01", 2, "dry_run"))
        self.assertLessEqual(s["images"], E.SMOKE_MAX_IMAGES)
        self.assertFalse((run_dir / "store").exists())   # 스모크는 얼굴을 고르지 않는다


class NoTestPassesLiveFlag(unittest.TestCase):
    def test_grep(self):
        """sim/tests 의 어떤 파일도 진짜 실행 표시를 쓰지 않는다."""
        for f in sorted((SIM_DIR / "tests").glob("*.py")):
            self.assertNotIn(LIVE_FLAG, f.read_text(encoding="utf-8"), f.name)


if __name__ == "__main__":
    unittest.main()

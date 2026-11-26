"""얼굴 만들기 T4 테스트: 백그라운드 빌드 관리 (계정마다 하나, 하루 한도, 취소, 고르기, 정리).

- Haiku 는 가짜 전송(agent.fake_client.FakeTransport)을 기존 ModelClient 에 넣어 쓴다.
- 이미지는 가짜 전송(imagegen.fake.FakeImageTransport)을 ImageClient 에 넣어 쓴다.
- 얼굴 검출기는 색을 보고 가짜 랜드마크를 돌려주는 함수 (test_builder_store 와 같은 것).
- 시계와 스레드 시작 함수는 바꿔 넣는다. 네트워크도 진짜 API 키도 쓰지 않는다. 모두 가상(FICTIONAL).
"""
import copy
import json
import shutil
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import sim_support as S  # noqa: F401 (sys.path)

from agent import accounts
from agent import fake_client as F
from agent import model_client, settings
from builder import build_log as BL, face_check as FC, picks as P, runner_bg as R, store
from imagegen.client import ImageClient, load_image_config
from imagegen.fake import FakeImageTransport
from simulator import config
from test_builder_store import (ACCOUNT, FRONT_OK, OTHER, PASSWORD, PROFILE_OK, fake_detector)

AGENT_CFG = settings.load_agent_config()
IMAGE_CFG = load_image_config()
TABLE = P.load_table()
SETTINGS = config.load_settings()
PICKS = {tid: t["values"][1]["id"] for tid, t in TABLE["traits"].items()}
FULL = P.normalise(PICKS, TABLE)
KST = timezone(timedelta(hours=9))
DAY1 = datetime(2026, 11, 26, 10, 0, tzinfo=KST)


def T(name, **inp):
    return F.tool_use_response(name, inp)


def V(view):
    out = [{"item": i, "result": "yes", "reason": "FICTIONAL ok"} for i in FC.items_for(view)]
    return out + [{"item": t, "result": "yes", "reason": "FICTIONAL ok"} for t in FULL]


def happy(c):
    return [T("generate_front", candidate=c), T("report_check", candidate=c, view="front", verdicts=V("front")),
            T("make_profile", candidate=c), T("report_check", candidate=c, view="profile", verdicts=V("profile")),
            T("accept_candidate", candidate=c)]


def stop_now(n=1):
    """모델이 도구 없이 바로 멈추는 응답 n 개 (이미지 0장, none_passed)."""
    return [F.text_response("FICTIONAL stop") for _ in range(n)]


def sync_spawn(target):
    """스레드 없이 바로 돌린다 (한도 테스트용)."""
    target()
    return None


class Clock:
    def __init__(self, now):
        self.now = now

    def __call__(self):
        return self.now


class Harness(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="builder-t4-run-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.db = accounts.open(self.root / "agent" / "accounts.sqlite3")
        for a in (ACCOUNT, OTHER):
            self.db.create_account(a, PASSWORD, "1990-01-01")
        self.clock = Clock(DAY1)

    def make(self, model_script, image_script=None, spawn=sync_spawn, image_cfg=None, **kw):
        self.mt = F.FakeTransport(model_script)
        self.mc = model_client.ModelClient(self.mt, data_root=self.root, config=AGENT_CFG)
        # 기본: 정면, 측면이 번갈아 나오는 가상 이미지 (빌드 두 번 분량)
        self.it = FakeImageTransport(image_script if image_script is not None else [FRONT_OK, PROFILE_OK] * 6)
        self.ic = ImageClient(self.it, data_root=self.root, config=image_cfg or IMAGE_CFG)
        self.m = R.BuildManager(model_client=self.mc, image_client=self.ic, detector=fake_detector,
                                accounts=self.db, data_root=self.root, config=TABLE, face_settings=SETTINGS,
                                clock=self.clock, spawn=spawn, seed_fn=lambda: 7, **kw)
        return self.m

    def cand_root(self):
        base = store.candidates_root(self.root)
        return sorted(p.name for p in base.iterdir()) if base.is_dir() else []

    def logs(self):
        return [BL.read_log(p) for p in sorted((self.root / "builder" / "build_logs").glob("build-*.json"))]


class DailyLimit(Harness):
    def test_sixth_start_refused_other_account_ok_next_day_ok(self):
        """AC-11 (unit): 같은 날 6번째 시작은 한도 키로 거절, 다른 계정은 시작, 다음 날은 다시 시작."""
        m = self.make(stop_now(20))
        for i in range(5):
            st = m.start(ACCOUNT, PICKS)
            self.assertEqual(st["state"], "none_passed")
            self.assertEqual(st["builds_today"], i + 1)
        self.assertEqual(m.status(ACCOUNT)["builds_left"], 0)
        self.assertEqual(m.status(ACCOUNT)["next_start"], "2026-11-27T00:00:00+09:00")
        with self.assertRaises(R.BuildError) as cm:
            m.start(ACCOUNT, PICKS)
        self.assertEqual((cm.exception.error_key, cm.exception.http_status), ("error.E_BUILD_LIMIT", 429))
        self.assertEqual(cm.exception.extra["next_start"], "2026-11-27T00:00:00+09:00")
        self.assertEqual(len(self.logs()), 5)   # 거절된 시작은 기록을 남기지 않는다
        # 다른 계정은 시작할 수 있다
        self.assertEqual(m.start(OTHER, PICKS)["builds_today"], 1)
        # 다음 지역 날짜 (자정 직후)
        self.clock.now = datetime(2026, 11, 27, 0, 0, 1, tzinfo=KST)
        st = m.start(ACCOUNT, PICKS)
        self.assertEqual((st["builds_today"], st["builds_left"]), (1, 4))

    def test_limit_counts_logs_left_by_an_earlier_server(self):
        """한도는 빌드 기록에서 센다: 새 관리자(서버 다시 시작)도 같은 수를 본다."""
        m = self.make(stop_now(10))
        for _ in range(3):
            m.start(ACCOUNT, PICKS)
        m2 = R.BuildManager(model_client=self.mc, image_client=self.ic, detector=fake_detector, accounts=self.db,
                            data_root=self.root, config=TABLE, face_settings=SETTINGS, clock=self.clock,
                            spawn=sync_spawn)
        self.assertEqual(m2.limit_info(ACCOUNT)["builds_today"], 3)
        self.assertEqual(m2.limit_info(OTHER)["builds_today"], 0)

    def test_failed_and_cancelled_builds_count(self):
        """시작한 빌드는 결과와 상관없이 센다 (실패도)."""
        m = self.make(stop_now(5))
        with mock.patch.object(R.build, "run_build", side_effect=RuntimeError("FICTIONAL boom")):
            m.start(ACCOUNT, PICKS)
        self.assertEqual(m.status(ACCOUNT)["builds_today"], 1)

    def test_malformed_logs_are_skipped(self):
        """JSON 이지만 객체가 아닌 기록, meta 가 객체가 아닌 기록은 건너뛴다 (상태와 시작이 깨지지 않는다)."""
        m = self.make(stop_now(3))
        m.start(ACCOUNT, PICKS)
        logs = self.root / "builder" / "build_logs"
        for i, doc in enumerate(([], None, "str", 3, {"meta": "x", "started_at": DAY1.isoformat()},
                                 {"meta": None}, {"meta": [1]})):
            (logs / ("build-bad%d.json" % i)).write_text(json.dumps(doc), encoding="utf-8")
        (logs / "build-broken.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(m.status(ACCOUNT)["builds_today"], 1)
        self.assertEqual(m.status(OTHER)["builds_today"], 0)
        self.assertEqual(m.start(ACCOUNT, PICKS)["builds_today"], 2)

    def test_bad_picks_start_nothing(self):
        m = self.make(stop_now(1))
        with self.assertRaises(P.PickError):
            m.start(ACCOUNT, {"nose": "no_such_value"})
        self.assertEqual(self.logs(), [])
        self.assertEqual(m.status(ACCOUNT)["state"], "idle")

    def test_image_budget_refuses_start(self):
        """이미지 상한에 이미 닿았으면 시작하지 않는다 (모델도 이미지도 부르지 않는다)."""
        cfg = copy.deepcopy(IMAGE_CFG)
        cfg["cap_usd"] = 0.01
        m = self.make(stop_now(1), image_cfg=cfg)
        self.ic.generate("FICTIONAL warm-up")       # 가짜 호출 한 번 (~USD 0.04) 으로 상한을 넘긴다
        with self.assertRaises(R.BuildError) as cm:
            m.start(ACCOUNT, PICKS)
        self.assertEqual((cm.exception.error_key, cm.exception.http_status), ("error.E_IMAGE_BUDGET", 503))
        self.assertEqual(self.mt.requests, [])
        self.assertEqual(len(self.it.calls), 1)
        self.assertEqual(self.logs(), [])


class Blocking(Harness):
    """진짜 스레드: 가짜 이미지 전송이 문(gate)이 열릴 때까지 기다린다."""

    def gated(self, n_free):
        """앞의 n_free 장은 바로, 그다음 한 장은 gate 가 열릴 때까지 기다린다."""
        self.gate, self.waiting = threading.Event(), threading.Event()
        count = {"n": 0}

        def item(kind, req):
            count["n"] += 1
            if count["n"] > n_free:
                self.waiting.set()
                self.assertTrue(self.gate.wait(10))
            return FRONT_OK if kind == "generate" else PROFILE_OK
        return [item] * 12

    def test_second_start_refused_cancel_deletes_accepted(self):
        """한 계정에 빌드 하나: 돌고 있으면 두 번째 시작은 거절. 취소하면 cancelled, 받아들인 후보도 지운다."""
        script = happy(1) + [T("generate_front", candidate=2)] + stop_now(3)
        m = self.make(script, self.gated(2), spawn=R._spawn_thread)
        st = m.start(ACCOUNT, PICKS)
        self.assertEqual(st["state"], "running")
        self.assertTrue(self.waiting.wait(10))
        st = m.status(ACCOUNT)
        self.assertEqual((st["state"], st["images_used"]), ("running", 2))
        # 진행 표시: 후보 1 을 받아들였으니 돌고 있는 동안에도 1 (이미지 파일은 아직 없다)
        self.assertEqual((st["candidates_ready"], st["candidates"]), (1, []))
        self.assertEqual(self.cand_root(), [])
        with self.assertRaises(R.BuildError) as cm:
            m.start(ACCOUNT, PICKS)
        self.assertEqual((cm.exception.error_key, cm.exception.http_status), ("error.E_BUILD_RUNNING", 409))
        # 다른 계정의 상태에는 이 빌드가 보이지 않는다
        self.assertEqual(m.status(OTHER)["state"], "idle")
        self.assertEqual(m.cancel(ACCOUNT)["state"], "cancelling")
        # 아직 멈추는 중이면 새 시작도 거절
        with self.assertRaises(R.BuildError):
            m.start(ACCOUNT, PICKS)
        self.gate.set()
        self.assertTrue(m.wait(ACCOUNT, 10))
        st = m.status(ACCOUNT)
        self.assertEqual((st["state"], st["candidates_ready"], st["candidates"]), ("cancelled", 0, []))
        self.assertEqual(self.cand_root(), [])
        log = self.logs()[-1]
        self.assertEqual((log["status"], log["stop_reason"]), ("cancelled", "cancelled"))
        self.assertEqual(len(log["candidates"]), 1)   # 받아들인 후보가 있었지만 파일은 남지 않는다
        # 취소한 빌드도 시작한 빌드로 센다
        self.assertEqual(st["builds_today"], 1)


class LiveProgress(Harness):
    def test_run_build_on_accept_gets_summaries_without_bytes(self):
        """run_build(on_accept=...) 는 받아들인 후보마다 요약 하나를 바로 알린다 (PNG 바이트 없음)."""
        self.make(happy(1) + happy(2) + happy(3))
        seen = []
        r = R.build.run_build(PICKS, model_client=self.mc, image_client=self.ic, detector=fake_detector,
                              config=TABLE, face_settings=SETTINGS, seed=7, log_dir=self.root / "logs",
                              on_accept=seen.append)
        self.assertEqual([s["candidate"] for s in seen], [1, 2, 3])
        self.assertEqual(seen, r.summary()["candidates"])
        for s in seen:
            self.assertEqual(set(s), {"candidate", "scene_id", "front_sha256", "profile_sha256"})

    def test_done_status_counts_files(self):
        m = self.make(happy(1) + happy(2) + happy(3))
        st = m.start(ACCOUNT, PICKS)
        self.assertEqual((st["candidates_ready"], len(st["candidates"])), (3, 3))

    def test_manager_start_sweeps_stale_built_folders(self):
        acc = store.account_dir(ACCOUNT, self.root)
        (acc / "built.tmp-zzz").mkdir(parents=True)
        (acc / "built.old-yyy").mkdir(parents=True)
        self.make(stop_now(1))
        self.assertEqual(list(acc.iterdir()), [])


class PickAndCleanup(Harness):
    def run_done(self, m=None, account=ACCOUNT):
        m = m or self.make(happy(1) + happy(2) + happy(3) + happy(1) + happy(2) + happy(3))
        st = m.start(account, PICKS)
        self.assertEqual(st["state"], "done")
        return m, st

    def test_done_then_pick_saves_and_deletes_unpicked(self):
        """Pick: 만든 얼굴 저장 + DB 가리키기, 고르지 않은 후보 파일은 사라진다."""
        m, st = self.run_done()
        self.assertEqual((st["candidates_ready"], st["images_used"], st["stop_reason"]), (3, 6, "three_accepted"))
        bid = st["build_id"]
        self.assertEqual(self.cand_root(), [bid])
        p = m.candidate_image_path(ACCOUNT, bid, 2, "front")
        self.assertEqual(p.read_bytes(), FRONT_OK)
        # 다른 계정은 후보를 받을 수 없다
        with self.assertRaises(R.BuildError) as cm:
            m.candidate_image_path(OTHER, bid, 2, "front")
        self.assertEqual((cm.exception.error_key, cm.exception.http_status), ("error.E_NOT_FOUND", 404))
        with self.assertRaises(R.BuildError):
            m.pick(OTHER, 2)
        with self.assertRaises(R.BuildError):
            m.pick(ACCOUNT, 9)
        bf = m.pick(ACCOUNT, 2)
        self.assertEqual((bf["build_id"], bf["candidate"]), (bid, 2))
        self.assertEqual(self.db.get_built_face(ACCOUNT)["built_face_id"], bf["built_face_id"])
        self.assertEqual(self.cand_root(), [])
        self.assertEqual(m.status(ACCOUNT)["state"], "idle")
        self.assertEqual(bf["traits"], P.traits_for(PICKS, TABLE))

    def test_second_pick_needs_confirm_then_replaces(self):
        m, _ = self.run_done()
        first = m.pick(ACCOUNT, 1)
        _, st = self.run_done(m)
        with self.assertRaises(store.ReplaceNeedsConfirm):
            m.pick(ACCOUNT, 3)
        # 확인을 기다리는 동안 후보는 남아 있다
        self.assertEqual(self.cand_root(), [st["build_id"]])
        second = m.pick(ACCOUNT, 3, replace=True)
        self.assertNotEqual(first["built_face_id"], second["built_face_id"])
        self.assertEqual(self.db.get_built_face(ACCOUNT)["built_face_id"], second["built_face_id"])
        self.assertEqual(self.cand_root(), [])

    def test_cancel_or_leave_after_done_deletes_candidates(self):
        m, st = self.run_done()
        self.assertEqual(m.leave(ACCOUNT)["state"], "cancelled")
        self.assertEqual(self.cand_root(), [])
        with self.assertRaises(R.BuildError):
            m.pick(ACCOUNT, 1)

    def test_next_start_cleans_previous_unpicked(self):
        """다음 빌드 시작: 고르지 않은 지난 후보를 지운다. 다른 계정이 보고 있는 후보는 남긴다."""
        m = self.make(happy(1) + happy(2) + happy(3) + happy(1) + happy(2) + happy(3) + stop_now(1))
        a1 = m.start(ACCOUNT, PICKS)["build_id"]
        b1 = m.start(OTHER, PICKS)["build_id"]
        self.assertEqual(self.cand_root(), sorted([a1, b1]))
        m.start(ACCOUNT, PICKS)
        self.assertEqual(self.cand_root(), [b1])

    def test_server_start_cleans_abandoned(self):
        """서버 시작 (새 관리자): 고르지 않고 남은 후보 폴더를 모두 지운다."""
        m, st = self.run_done()
        self.assertEqual(self.cand_root(), [st["build_id"]])
        R.BuildManager(model_client=self.mc, image_client=self.ic, detector=fake_detector, accounts=self.db,
                       data_root=self.root, config=TABLE, face_settings=SETTINGS, clock=self.clock)
        self.assertEqual(self.cand_root(), [])

    def test_no_account_id_in_prompts_or_logs(self):
        """계정 id 는 프롬프트에도 기록에도 없다 (기록에는 계정 키만)."""
        m, st = self.run_done()
        blob = json.dumps([r for r in self.mt.requests], default=str) + json.dumps(
            [req for _, req in self.it.calls], default=str)
        self.assertNotIn(ACCOUNT, blob)
        self.assertNotIn(store.account_key(ACCOUNT), blob)
        log_text = (self.root / "builder" / "build_logs" / ("build-%s.json" % st["build_id"])).read_text("utf-8")
        self.assertNotIn(ACCOUNT, log_text)
        self.assertEqual(json.loads(log_text)["meta"]["account_key"], store.account_key(ACCOUNT))


class Failures(Harness):
    def test_unexpected_exception_becomes_failed_without_text(self):
        """run_build 의 뜻밖의 예외 (검출기 버그): 스레드가 잡아서 failed, 예외 글은 상태에 없다."""
        def bad_detector(img):
            raise RuntimeError("FICTIONAL secret detail")
        m = self.make([T("generate_front", candidate=1)] + stop_now(2))
        m.detector = bad_detector
        st = m.start(ACCOUNT, PICKS)    # 같은 스레드에서 돌아도 예외가 밖으로 나오지 않는다
        self.assertEqual((st["state"], st["error_key"], st["stop_reason"]),
                         ("failed", "error.E_BUILD_FAILED", "unexpected_error"))
        self.assertNotIn("secret", json.dumps(st))
        log = self.logs()[-1]
        self.assertEqual((log["status"], log["error"]), ("failed", "RuntimeError"))
        self.assertEqual(self.cand_root(), [])

    def test_failure_before_log_marks_start_log_failed(self):
        m = self.make(stop_now(1))
        with mock.patch.object(R.build, "run_build", side_effect=ValueError("FICTIONAL")):
            st = m.start(ACCOUNT, PICKS)
        self.assertEqual(st["state"], "failed")
        log = self.logs()[-1]
        self.assertEqual((log["status"], log["error"]), ("failed", "ValueError"))
        # 실패한 뒤 다시 시작할 수 있다
        self.assertEqual(m.start(ACCOUNT, PICKS)["state"], "none_passed")

    def test_thread_exception_does_not_escape(self):
        """진짜 스레드에서도 예외가 새지 않는다 (threading.excepthook 이 불리지 않는다)."""
        seen = []
        old = threading.excepthook
        threading.excepthook = lambda args: seen.append(args)
        self.addCleanup(setattr, threading, "excepthook", old)
        m = self.make(stop_now(1), spawn=R._spawn_thread)
        with mock.patch.object(R.build, "run_build", side_effect=RuntimeError("FICTIONAL")):
            m.start(ACCOUNT, PICKS)
            self.assertTrue(m.wait(ACCOUNT, 10))
        self.assertEqual(seen, [])
        self.assertEqual(m.status(ACCOUNT)["state"], "failed")


if __name__ == "__main__":
    unittest.main()

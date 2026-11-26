"""얼굴 만들기 T7 테스트: /api/sim 의 만든 얼굴 (상태, 예시 그림, 자동 확인 배지, 주인만, 안전 경로, 다시 시작)
그리고 serve 의 빌더 연결과 --fake-builder (AC-12 ~ AC-19, ADR 0015, ADR 0014).

진짜 uvicorn 을 127.0.0.1 빈 포트에 띄운다 (agent_support.Server). 데이터 루트는 simulator.fixture 의
가상(FICTIONAL) 루트다. 그 루트의 샘플 얼굴 입력(도형 그림, 실제 얼굴 아님)을 가짜 후보 이미지로 쓴다.
- 빌드의 Haiku: commands.FakeBuilderHaiku (가짜 전송). 판정 Haiku: agent.fake_client.FakeTransport 대본.
- 이미지: commands.sample_face_image_transport (FakeImageTransport 하위, 네트워크 없음).
- 검출기: commands.nearest_face_detector (저장된 가상 랜드마크). 방법: methods/fake.py (allow_fake).
진짜 OpenAI / Anthropic 은 부르지 않는다. 진짜 .env 는 읽지 않는다 (serve 테스트는 임시 가상 .env 만).
"""
import io
import json
import re
import threading
import time
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import agent_support as A
from sim_support import make_temp_root, remove_temp_root

from agent import fake_client as F
from agent import model_client
from agent import paths as agent_paths
from builder import illustration_check as IC
from builder import runner_bg as R, store
from imagegen import usage as image_usage
from imagegen.client import ImageClient, RealTransport
from imagegen.fake import FakeImageTransport
from simulator import commands, config, runner
from test_builder_runner_bg import AGENT_CFG, DAY1, IMAGE_CFG, SETTINGS, TABLE, Clock, sync_spawn

STRINGS = config.load_strings()
ME = "fict-t7-owner"            # 가상 계정
OTHER = "fict-t7-other"
PASSWORD = "fictional-pass-1"
VIEWS = ("front", "profile")
ORDER = ["double_eyelid", "lip_filler", "rhinoplasty", "contouring"]   # fixture full 의 선택된 방법 (P-01/03/06/07)
NEW_KEYS = ("state.making", "state.ready", "state.failed_check", "state.no_chosen_method",
            "fit.reason.failed_check", "fit.reason.no_chosen_method", "label.auto_checked",
            "error.E_WORKER_UNAVAILABLE", "builder.wait.making", "builder.wait.rough_time")
BANNED = re.compile(r"need|flaw|problem|ideal|suitable|recommend|필요|추천|적합|결점|문제", re.IGNORECASE)
SAFETY = (403, {"error": "error.E_SAFETY_PATH"})
UNKNOWN_FACE = (404, {"error": "error.E_UNKNOWN_FACE"})


def verdict(*no_ids):
    """가짜 판정 응답: no_ids 는 no, 나머지는 yes."""
    return F.json_response({"conditions": [{"id": i, "answer": "no" if i in no_ids else "yes",
                                            "reason": "FICTIONAL reason"} for i in IC.CONDITION_IDS]})


def PASS():
    return verdict()


def FAIL():
    return verdict("visible_in_one_view")


class Deferred:
    """스레드 시작을 미룬다. run() 으로 나중에 (이 스레드에서) 돌린다.
    돌려주는 손잡이는 아직 돌지 않았으면 is_alive() 가 True (진짜 스레드처럼 두 번째 시작을 막는지 본다)."""

    class Handle:
        def __init__(self):
            self.done = False

        def is_alive(self):
            return not self.done

    def __init__(self):
        self.targets = []

    def __call__(self, target):
        h = self.Handle()
        self.targets.append((target, h))
        return h

    def run(self):
        while self.targets:
            target, h = self.targets.pop(0)
            target()
            h.done = True


class Recorder:
    """가짜 방법 실행기를 감싸서 (보이는 변화, 장면, 시드) 를 적는다."""

    def __init__(self):
        self.calls = []

    def factory(self, ctx, cell):
        inner = runner.open_cell_runner(ctx, cell, allow_fake=True)
        rec = self

        class Wrapped:
            def ensure(self):
                inner.ensure()

            def generate(self, face_in, vc_id, vc, edit_prompt, seed):
                rec.calls.append((vc_id, face_in["view"], seed))
                return inner.generate(face_in, vc_id, vc, edit_prompt, seed)

            def close(self):
                inner.close()
        return Wrapped()

    def order(self):
        return list(dict.fromkeys(vc for vc, _, _ in self.calls))


class RecordingHaiku(commands.FakeBuilderHaiku):
    """요청을 적어 두는 가짜 빌드 Haiku (계정 id 가 지시문에 없는지 본다)."""

    def __init__(self):
        super().__init__()
        self.requests = []

    def create(self, **request):
        self.requests.append(json.dumps(request, default=str))
        return super().create(**request)


def png_array(body):
    return np.asarray(Image.open(io.BytesIO(body)).convert("RGB"))


class Base(unittest.TestCase):
    scenario = "full"

    def setUp(self):
        self.base = make_temp_root("builder-t7-")
        self.addCleanup(remove_temp_root, self.base)
        self.info = A.fixture_root(self.base, self.scenario)
        self.root = self.info["root"]
        self.faces = commands.fake_sample_faces(self.root, self.info["registry_path"])
        self.detector = commands.nearest_face_detector(self.faces)
        vcs = config.load_visible_changes(config.config_path("visible_changes", self.info["config_dir"]))
        real = config.load_methods(config.config_path("methods", self.info["config_dir"]), vcs)
        self.fake_methods = {m: dict(commands.FAKE_METHOD_ENTRY, name_key=e.get("name_key"))
                             for m, e in real.items()}
        self.vcs = vcs

    def options(self, judge_script, recorder=None):
        self.jt = F.FakeTransport(list(judge_script))
        self.jmc = model_client.ModelClient(self.jt, data_root=self.root, config=AGENT_CFG)
        self.rec = recorder or Recorder()
        return {"model_client": self.jmc, "detector": self.detector, "allow_fake": True,
                "methods": self.fake_methods, "runner_factory": self.rec.factory}

    def serve(self, judge_script=(), spawn=None, illustrations=True, **kw):
        """가짜 클라이언트의 BuildManager + 예시 그림 줄로 서버를 띄운다."""
        self.haiku = RecordingHaiku()
        self.bmc = model_client.ModelClient(self.haiku, data_root=self.root, config=AGENT_CFG)
        self.it = commands.sample_face_image_transport(self.faces)
        self.ic = ImageClient(self.it, data_root=self.root, config=IMAGE_CFG)
        self.m = R.BuildManager(model_client=self.bmc, image_client=self.ic, detector=self.detector,
                                accounts=A.accounts_store(self.root), data_root=self.root, config=TABLE,
                                face_settings=SETTINGS, clock=Clock(DAY1), spawn=sync_spawn, seed_fn=lambda: 7)
        self.spawn = spawn if spawn is not None else Deferred()
        if illustrations:
            kw["illustrations"] = self.options(judge_script)
        self.srv = A.Server(self.root, build_manager=self.m, illustration_spawn=self.spawn, **kw)
        self.addCleanup(self.srv.close)
        self.addCleanup(self.srv.ctx.illustrations.stop_all, 30)
        self.me = self.srv.signed_in_client(ME, PASSWORD)
        self.other = self.srv.signed_in_client(OTHER, PASSWORD)
        return self.srv

    def build_and_pick(self, picks=None, client=None, candidate=1, replace=False):
        c = client or self.me
        st, d = c.json("/api/builder/build", method="POST", body={"picks": picks or {}})
        self.assertEqual((st, d["state"], d["candidates_ready"]), (200, "done", 3), d)
        st, d = c.json("/api/builder/pick", method="POST", body={"candidate": candidate, "replace": replace})
        self.assertEqual(st, 200, d)
        return d["built_face"]

    def detail(self, client=None, bid=None):
        st, d = (client or self.me).json("/api/sim/faces/%s" % (bid or self.bid))
        self.assertEqual(st, 200, d)
        return {t["treatment"]: t for t in d["treatments"]}, d

    def treatment(self, t, client=None):
        return (client or self.me).json("/api/sim/faces/%s/treatments/%s" % (self.bid, t))

    def image(self, t, view, kind, client=None):
        return (client or self.me).req("/api/sim/faces/%s/treatments/%s/%s/%s" % (self.bid, t, view, kind))

    def assert_keys_exist(self, obj):
        """응답 안의 *_key 값이 strings.json ko/en 에 모두 있는지."""
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k.endswith("_key") and isinstance(v, str):
                    self.assertIn(v, STRINGS["ko"], k)
                    self.assertIn(v, STRINGS["en"], k)
                self.assert_keys_exist(v)
        elif isinstance(obj, list):
            for v in obj:
                self.assert_keys_exist(v)


class FaceListAndStates(Base):
    def test_ac13_list_entry_and_fit_states_from_picks(self):
        """AC-13: 고르면 그 계정의 목록에 built 하나. 매부리코 -> P-06 does_not_fit (보통 이유 키)."""
        self.serve()
        st, before = self.me.json("/api/sim/faces")
        bf = self.build_and_pick({"nose": "aquiline"})
        self.bid = bf["built_face_id"]
        st, d = self.me.json("/api/sim/faces")
        self.assertEqual(st, 200)
        self.assertEqual(d["faces"][:-1], before["faces"])      # 샘플 얼굴 항목은 그대로
        built = [f for f in d["faces"] if f.get("kind") == "built"]
        self.assertEqual(built, [{"face_id": self.bid, "kind": "built", "name_key": "builder.built_face.name",
                                  "label_key": "label.original", "thumb": "/api/sim/faces/%s/thumb" % self.bid}])
        self.assertEqual(d["count"], len(before["faces"]) + 1)
        # 다른 계정의 목록에는 없다
        self.assertEqual(self.other.json("/api/sim/faces")[1], before)
        by, full = self.detail()
        self.assertEqual((full["kind"], full["badge_key"], full["available"], full["safety_path"]),
                         ("built", "label.auto_checked", 0, False))
        p06 = self.vcs["P-06"]
        self.assertEqual((by["rhinoplasty"]["state"], by["rhinoplasty"]["reason_key"]),
                         ("does_not_fit", p06["reason_key"]))
        self.assertEqual((by["ultherapy_thermage"]["state"], by["ultherapy_thermage"]["reason_key"]),
                         ("no_chosen_method", "fit.reason.no_chosen_method"))
        for t in ("double_eyelid", "lip_filler", "contouring"):
            it = by[t]
            self.assertEqual((it["state"], it["job"], it["wait_key"], it["rough_time_key"], it["badge_key"]),
                             ("making", "pending", "builder.wait.making", "builder.wait.rough_time", None))
            self.assertIsNone(it["paused_key"])
            vc = next(v for v in self.vcs.values() if v["treatment"] == t)
            self.assertEqual(it["region_key"], vc["region_key"])   # "사람들이 흔히 문의하는 부위" 문구용
        for it in by.values():
            self.assertIs(it["placeholder"], False)
            self.assertEqual(set(it["views"]), set(VIEWS))
        self.assert_keys_exist(full)
        # 만드는 중 상세: 200, 그림 링크 없음, 기다림 키
        st, t = self.treatment("contouring")
        self.assertEqual((st, t["state"], t["views"], t["wait_key"]), (200, "making", None, "builder.wait.making"))
        self.assertEqual(t["region_note_key"], "region.note")
        for view in VIEWS:
            for kind in ("original", "illustration"):
                self.assertEqual(self.image("contouring", view, kind)[0], 404)
        self.assertEqual(self.treatment("no_such")[0], 404)

    def test_ac12_only_the_owner_sees_the_built_face(self):
        self.serve()
        self.bid = self.build_and_pick()["built_face_id"]
        st, h, body = self.me.req("/api/sim/faces/%s/thumb" % self.bid)
        self.assertEqual((st, h.get("Content-Type")), (200, "image/png"))
        self.assertGreater(png_array(body).shape[0], 1024)    # 아래에 AI 생성 라벨 띠
        for path in ("", "/thumb", "/treatments/double_eyelid", "/treatments/double_eyelid/front/original",
                     "/treatments/double_eyelid/front/illustration"):
            self.assertEqual(self.other.json("/api/sim/faces/%s%s" % (self.bid, path)), UNKNOWN_FACE, path)
        # 다른 계정이 빌드하고 골라도 내 얼굴은 여전히 안 보인다
        other = self.build_and_pick(client=self.other)
        self.assertNotEqual(other["built_face_id"], self.bid)
        self.assertEqual(self.other.json("/api/sim/faces/%s" % self.bid), UNKNOWN_FACE)
        self.assertEqual(self.me.json("/api/sim/faces/%s" % other["built_face_id"]), UNKNOWN_FACE)

    def test_strings_exist_without_banned_words(self):
        for k in NEW_KEYS:
            for lang in ("ko", "en"):
                self.assertIn(k, STRINGS[lang])
                self.assertIsNone(BANNED.search(STRINGS[lang][k]), (lang, k))
        self.assertEqual(STRINGS["ko"]["label.auto_checked"], "자동 확인만 거친 예시 그림 (사람이 검토하지 않음)")


class QueueThroughApi(Base):
    def test_ac14_ac16_queue_bump_ready_links_and_badge(self):
        """AC-14: 맞는 시술마다 작업, 연 시술이 맨 앞, making -> ready. AC-16: ready 는 original/illustration 만."""
        self.serve([PASS() for _ in range(4)])
        self.bid = self.build_and_pick()["built_face_id"]
        q = self.srv.ctx.illustrations.queue_for(ME, start=False)
        self.assertEqual(q.pending(), ORDER)
        self.assertEqual(len(self.spawn.targets), 1)          # 고르면 스레드 하나
        st, t = self.treatment("contouring")                  # 열면 맨 앞으로
        self.assertEqual((st, t["position"]), (200, 0))
        self.assertEqual(q.pending()[0], "contouring")
        self.assertEqual(len(self.spawn.targets), 1)          # 두 번째 스레드는 없다
        self.spawn.run()
        self.assertEqual(self.rec.order(), ["P-07", "P-01", "P-03", "P-06"])
        by, d = self.detail()
        self.assertEqual(d["available"], 4)
        for name in ORDER:
            st, t = self.treatment(name)
            self.assertEqual((st, t["state"], t["badge_key"]), (200, "ready", "label.auto_checked"))
            self.assertIsNone(t["wait_key"])
            base = "/api/sim/faces/%s/treatments/%s" % (self.bid, name)
            self.assertEqual(t["views"], {v: {"original": "%s/%s/original" % (base, v),
                                              "illustration": "%s/%s/illustration" % (base, v)} for v in VIEWS})
            self.assertEqual(t["label_keys"], {"original": "label.original", "illustration": "label.result"})
            self.assert_keys_exist(t)
            for v in VIEWS:
                for kind in ("original", "illustration"):
                    st, h, _ = self.image(name, v, kind)
                    self.assertEqual((st, h.get("Content-Type")), (200, "image/png"))
                self.assertEqual(self.image(name, v, "outline")[0], 404)
        self.assertEqual(by["ultherapy_thermage"]["state"], "no_chosen_method")
        # 판정 호출 4번, 계정 id 는 어떤 지시문에도 없다
        self.assertEqual(len(self.jt.requests), 4)
        sent = json.dumps(self.jt.requests, default=str) + "".join(self.haiku.requests) + json.dumps(
            self.it.calls, default=str)
        for acc in (ME, OTHER):
            self.assertNotIn(acc, sent)

    def test_ac15_retry_with_new_seed_then_failed_check_is_never_shown(self):
        # double_eyelid: 실패 -> 통과 (다시 한 번), lip_filler: 실패 두 번 -> failed_check, 나머지 통과
        self.serve([FAIL(), PASS(), FAIL(), FAIL(), PASS(), PASS()])
        self.bid = self.build_and_pick()["built_face_id"]
        self.spawn.run()
        by, _ = self.detail()
        self.assertEqual(by["double_eyelid"]["state"], "ready")
        seeds = [s for vc, view, s in self.rec.calls if vc == "P-01" and view == "front"]
        self.assertEqual(len(seeds), 2)
        self.assertNotEqual(seeds[0], seeds[1])
        lf = by["lip_filler"]
        self.assertEqual((lf["state"], lf["reason_key"], lf["badge_key"]),
                         ("failed_check", "fit.reason.failed_check", None))
        st, t = self.treatment("lip_filler")
        self.assertEqual((st, t["views"]), (200, None))
        for v in VIEWS:
            for kind in ("original", "illustration"):
                self.assertEqual(self.image("lip_filler", v, kind)[0], 404)
        bf = store.load_built_face(ME, self.root)
        self.assertFalse((Path(bf["illustrations_dir"]) / "lip_filler").exists())

    def test_ac17_delete_and_replace_stop_the_queue(self):
        self.serve([PASS() for _ in range(8)])
        self.bid = self.build_and_pick()["built_face_id"]
        self.spawn.run()
        q = self.srv.ctx.illustrations.queue_for(ME, start=False)
        self.assertEqual(self.image("double_eyelid", "front", "illustration")[0], 200)
        # 바꾸기: 옛 줄은 멈추고 새 얼굴의 줄이 시작한다
        new = self.build_and_pick(candidate=2, replace=True)
        self.assertTrue(q.stopped)
        self.assertEqual(self.me.json("/api/sim/faces/%s" % self.bid), UNKNOWN_FACE)
        old_bid, self.bid = self.bid, new["built_face_id"]
        q2 = self.srv.ctx.illustrations.queue_for(ME, start=False)
        self.assertFalse(q2.stopped)
        self.assertEqual(q2.pending(), ORDER)
        # 지우기
        st, d = self.me.json("/api/builder/built-face", method="DELETE")
        self.assertEqual((st, d), (200, {"deleted": True}))
        self.assertTrue(q2.stopped)
        self.spawn.run()                                       # 멈춘 줄은 아무것도 하지 않는다
        self.assertFalse(store.account_dir(ME, self.root).exists())
        st, faces = self.me.json("/api/sim/faces")
        self.assertNotIn("built", [f.get("kind") for f in faces["faces"]])
        for bid in (old_bid, self.bid):
            self.assertEqual(self.me.json("/api/sim/faces/%s" % bid), UNKNOWN_FACE)
            self.assertEqual(self.me.req("/api/sim/faces/%s/treatments/double_eyelid/front/illustration" % bid)[0],
                             404)
        self.assertIsNone(self.srv.ctx.illustrations.queue_for(ME, start=False))

    def test_ac18_restart_resumes_unfinished_jobs_and_keeps_ready(self):
        self.serve([PASS()])
        self.bid = self.build_and_pick()["built_face_id"]
        q = self.srv.ctx.illustrations.queue_for(ME, start=False)
        self.assertEqual([r["outcome"] for r in q.run(max_jobs=1)], ["ready"])   # 줄 가운데에서 서버가 꺼진다
        bf = store.load_built_face(ME, self.root)
        ready_file = Path(bf["illustrations_dir"]) / "double_eyelid" / "front" / "illustration.png"
        first = ready_file.read_bytes()
        self.srv.close()
        self.srv.ctx.illustrations.stop_all(30)
        # 새 서버: 빌더 없이도 줄 설정이 있으면 시작할 때 이어서 돈다 (스레드 바로 실행)
        rec = Recorder()
        opts = self.options([PASS(), PASS(), PASS()], recorder=rec)
        srv2 = A.Server(self.root, illustrations=opts, illustration_spawn=sync_spawn)
        self.addCleanup(srv2.close)
        self.assertEqual(rec.order(), ["P-03", "P-06", "P-07"])   # 남은 작업만
        self.assertEqual(len(self.jt.requests), 3)
        c = srv2.signed_in_client(ME, PASSWORD)
        st, d = c.json("/api/sim/faces/%s" % self.bid)
        states = {t["treatment"]: t["state"] for t in d["treatments"]}
        self.assertEqual([states[t] for t in ORDER], ["ready"] * 4)
        self.assertEqual(ready_file.read_bytes(), first)       # 이미 ready 였던 그림은 그대로
        q2 = srv2.ctx.illustrations.queue_for(ME, start=False)
        self.assertEqual(q2.states()["double_eyelid"]["attempts"], 1)

    def test_without_illustration_clients_states_show_but_nothing_runs(self):
        self.serve(illustrations=False)
        self.bid = self.build_and_pick()["built_face_id"]
        self.assertEqual(self.spawn.targets, [])
        by, _ = self.detail()
        self.assertEqual((by["double_eyelid"]["state"], by["double_eyelid"]["paused_key"]),
                         ("making", "error.E_WORKER_UNAVAILABLE"))


class SafetyPath(Base):
    def test_built_face_hidden_and_refused_on_the_safety_path(self):
        self.serve([PASS() for _ in range(4)])
        self.bid = self.build_and_pick()["built_face_id"]
        self.spawn.run()
        s = self.srv.ctx.sessions.get(self.me.cookies[A.agent_routes.COOKIE_NAME])
        s.safety = True
        st, d = self.me.json("/api/sim/faces")
        self.assertEqual(st, 200)
        self.assertEqual([f["face_id"] for f in d["faces"]], ["face-02", "face-05", "face-06"])
        for path in ("", "/thumb", "/treatments/double_eyelid", "/treatments/double_eyelid/front/original",
                     "/treatments/double_eyelid/profile/illustration"):
            self.assertEqual(self.me.json("/api/sim/faces/%s%s" % (self.bid, path)), SAFETY, path)
        # 안전 경로로 바뀌는 순간 줄이 멈춘다 (채팅 응답을 붙잡지 않는다)
        q = self.srv.ctx.illustrations.queue_for(ME, start=False)
        self.srv.ctx.illustrations.on_safety_path(ME)
        self.assertTrue(q.stopped)
        # 같은 계정의 보통 세션은 그대로 본다 (멈춘 줄은 새로 만들어진다, ready 그림은 남아 있다)
        normal = self.srv.signed_in_client(ME, PASSWORD)
        deadline = time.time() + 20
        while time.time() < deadline and self.srv.ctx.illustrations.queue_for(ME, start=False) is \
                A.backend.builder_routes.BUSY:
            time.sleep(0.05)
        by, _ = self.detail(client=normal)
        self.assertEqual(by["double_eyelid"]["state"], "ready")
        self.assertEqual(normal.req("/api/sim/faces/%s/treatments/double_eyelid/front/illustration" % self.bid)[0],
                         200)


class GatedRecorder(Recorder):
    """첫 generate 에서 테스트가 풀어 줄 때까지 멈춰 서는 기록기 (작업이 도는 중인 상황을 만든다)."""

    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def factory(self, ctx, cell):
        w = super().factory(ctx, cell)
        gen = w.generate
        rec = self

        def generate(*a, **k):
            rec.started.set()
            assert rec.release.wait(60), "test gate never released"
            return gen(*a, **k)
        w.generate = generate
        return w


class SafetySwitchThenDelete(Base):
    def test_delete_from_another_session_waits_for_the_job_stopped_by_the_safety_switch(self):
        """안전 경로로 줄이 멈추는 중(작업은 아직 도는 중)에 다른 세션이 지우면, 그 작업이 끝날 때까지 기다린 뒤 지운다.
        지운 뒤에는 아무것도 다시 생기지 않는다."""
        gate = GatedRecorder()
        self.addCleanup(gate.release.set)
        self.haiku = RecordingHaiku()
        self.serve([PASS() for _ in range(4)], spawn=A.backend.builder_routes._spawn_thread)
        # 판정 줄 설정을 문 달린 기록기로 바꾼다 (첫 작업이 generate 에서 멈춘다)
        self.srv.ctx.illustrations.options["runner_factory"] = gate.factory
        self.bid = self.build_and_pick()["built_face_id"]
        self.assertTrue(gate.started.wait(30))                 # 첫 작업이 도는 중
        acc_dir = store.account_dir(ME, self.root)
        # 채팅에서 안전 경로로 바뀌었다 (이 세션)
        self.srv.ctx.sessions.get(self.me.cookies[A.agent_routes.COOKIE_NAME]).safety = True
        self.srv.ctx.illustrations.on_safety_path(ME)
        # 다시 로그인한 보통 세션이 지운다: 도는 작업이 끝날 때까지 기다려야 한다
        second = self.srv.signed_in_client(ME, PASSWORD)
        out = {}
        t = threading.Thread(target=lambda: out.update(r=second.json("/api/builder/built-face", method="DELETE")),
                             daemon=True)
        t.start()
        t.join(1.0)
        self.assertTrue(t.is_alive())                          # 아직 기다리는 중
        self.assertTrue(acc_dir.exists())                      # 아직 지우지 않았다
        gate.release.set()
        t.join(60)
        self.assertFalse(t.is_alive())
        self.assertEqual(out["r"], (200, {"deleted": True}))
        time.sleep(0.5)
        self.assertFalse(acc_dir.exists())                     # 멈춘 작업이 폴더를 다시 만들지 않았다
        self.assertIsNone(self.srv.ctx.illustrations.queue_for(ME, start=False))
        st, faces = second.json("/api/sim/faces")
        self.assertNotIn("built", [f.get("kind") for f in faces["faces"]])
        self.assertEqual(second.json("/api/sim/faces/%s" % self.bid), UNKNOWN_FACE)


class NoPlaceholderOnBuiltFace(Base):
    scenario = "empty"   # 선택된 방법이 하나도 없다 -> 임시 예시가 샘플 얼굴에는 쓰인다

    def test_placeholder_never_appears_on_a_built_face(self):
        rid = self.info["records"]["P-03.A.v1.face-06"]
        lst = Path(self.base) / "placeholders.json"
        lst.write_text(json.dumps({"_note": "FICTIONAL test list", "placeholders": {"P-03": rid}}), encoding="utf-8")
        self.serve(placeholders_path=lst)
        st, d = self.me.json("/api/sim/faces/face-06")
        sample = {t["treatment"]: t for t in d["treatments"]}
        self.assertEqual((sample["lip_filler"]["state"], sample["lip_filler"]["placeholder"]), ("available", True))
        self.bid = self.build_and_pick()["built_face_id"]
        by, _ = self.detail()
        self.assertEqual((by["lip_filler"]["state"], by["lip_filler"]["placeholder"], by["lip_filler"]["badge_key"]),
                         ("no_chosen_method", False, None))
        self.assertEqual({t["state"] for t in by.values()}, {"no_chosen_method"})
        self.assertEqual(self.spawn.targets, [])               # 할 일이 없으면 스레드도 없다
        for v in VIEWS:
            self.assertEqual(self.image("lip_filler", v, "illustration")[0], 404)


# ---------------- serve: 진짜 연결, --fake-builder ----------------
class ServeBuilder(unittest.TestCase):
    def setUp(self):
        self.tmp = make_temp_root("builder-t7-serve-")
        self.addCleanup(remove_temp_root, self.tmp)
        self.root = A.fixture_root(self.tmp, "full")["root"]

    def serve(self, extra, detector=None):
        holder, out, err = {}, io.StringIO(), io.StringIO()

        def hook(server):
            holder["server"] = server

        def target():
            holder["rc"] = commands.main(["serve", "--port", "0", "--data-root", self.root] + extra,
                                         out=out, err=err, server_hook=hook, detector=detector)
        t = threading.Thread(target=target, daemon=True)
        t.start()
        deadline = time.time() + 60
        while time.time() < deadline and t.is_alive() and not (holder.get("server") and holder["server"].started):
            time.sleep(0.05)
        srv = holder.get("server")
        if srv is not None:
            def stop():
                srv.config.app.state.ctx.illustrations.stop_all(30)
                srv.should_exit = True
                t.join(timeout=30)
            self.addCleanup(stop)
        else:
            t.join(timeout=30)
        return srv, holder, out, err

    def test_flag_is_off_by_default(self):
        args = commands.build_parser().parse_args(["serve"])
        self.assertFalse(args.fake_builder)
        srv, _, out, _ = self.serve([])
        ctx = srv.config.app.state.ctx
        self.assertIsNone(ctx.builder)
        self.assertFalse(ctx.illustrations.can_run)
        self.assertIn("builder: off", out.getvalue())
        self.assertNotIn("FAKES", out.getvalue())

    def test_fakes_refuse_a_live_key_flag(self):
        env = Path(self.tmp) / "fict.env"
        env.write_text("# FICTIONAL\nANTHROPIC_API_KEY=fict-not-a-key\n", encoding="utf-8")
        srv, holder, out, err = self.serve(["--fake-builder", "--env", str(env)])
        self.assertIsNone(srv)
        self.assertEqual(holder["rc"], commands.NOT_STARTED)
        self.assertIn("--fake-builder cannot be combined with --env", err.getvalue())

    def test_real_clients_are_wired_from_the_env_without_calling(self):
        akey, okey = "fict-anthropic-not-a-key-123", "fict-openai-not-a-key-456"
        env = Path(self.tmp) / "fict.env"
        env.write_text("# FICTIONAL\nANTHROPIC_API_KEY=%s\nOPENAI_API_KEY=%s\n" % (akey, okey), encoding="utf-8")
        det = commands.nearest_face_detector(commands.fake_sample_faces(self.root, Path(self.root) /
                                                                        "face_registry.json"))
        srv, _, out, _ = self.serve(["--env", str(env)], detector=det)
        ctx = srv.config.app.state.ctx
        self.assertIsInstance(ctx.builder, R.BuildManager)
        self.assertIsInstance(ctx.builder.image_client.transport, RealTransport)
        self.assertIs(ctx.builder.model_client, ctx.model_client)
        self.assertTrue(ctx.illustrations.can_run)
        self.assertIs(ctx.illustrations.options["model_client"], ctx.model_client)
        self.assertFalse(ctx.illustrations.options.get("allow_fake", False))
        self.assertEqual(ctx.trace_secrets, (akey, okey))
        self.assertIn("builder: on", out.getvalue())
        self.assertNotIn(akey, out.getvalue())
        self.assertNotIn(okey, out.getvalue())
        self.assertFalse(image_usage.usage_path(self.root).exists())   # 호출은 없었다

    def test_fake_builder_runs_the_full_flow_with_no_paid_call(self):
        srv, _, out, _ = self.serve(["--fake-builder", "--fake-delay", "0"])
        self.assertIsNotNone(srv)
        ctx = srv.config.app.state.ctx
        self.assertIn("FAKES ON", out.getvalue())
        self.assertIsNone(ctx.model_client)                          # 채팅은 꺼짐
        self.assertIsInstance(ctx.builder.image_client.transport, FakeImageTransport)
        self.assertTrue(getattr(ctx.builder.model_client.transport, "IS_TEST_DOUBLE", False))
        self.assertTrue(ctx.illustrations.options["allow_fake"])
        port = [s.getsockname() for sv in srv.servers for s in sv.sockets][0][1]
        A.seed_account(self.root, ME, PASSWORD)
        c = A.Client(port)
        self.assertEqual(c.login(ME, PASSWORD)[0], 200)
        st, d = c.json("/api/builder/build", method="POST", body={"picks": {}})
        self.assertEqual(st, 200, d)
        deadline = time.time() + 60
        while time.time() < deadline and d["state"] == "running":
            time.sleep(0.1)
            d = c.json("/api/builder/build")[1]
        self.assertEqual((d["state"], len(d["candidates"])), ("done", 3), d)
        # 후보는 그 루트의 샘플 얼굴 입력 사본 (가상 도형 그림)
        raw = store.candidate_image_path(d["build_id"], 1, "front", self.root)
        faces = commands.fake_sample_faces(self.root, Path(self.root) / "face_registry.json")
        self.assertEqual(Path(raw).read_bytes(), faces[0]["front"]["png"])
        st, p = c.json("/api/builder/pick", method="POST", body={"candidate": 1})
        self.assertEqual(st, 200, p)
        bid = p["built_face"]["built_face_id"]
        deadline = time.time() + 120
        states = {}
        while time.time() < deadline:
            states = {t["treatment"]: t["state"] for t in c.json("/api/sim/faces/%s" % bid)[1]["treatments"]}
            if "making" not in states.values():
                break
            time.sleep(0.2)
        self.assertEqual([states[t] for t in ORDER], ["ready"] * 4, states)
        st, h, _ = c.req("/api/sim/faces/%s/treatments/lip_filler/profile/illustration" % bid)
        self.assertEqual((st, h.get("Content-Type")), (200, "image/png"))
        # 가짜 사용량은 따로, 진짜 기록은 생기지 않는다
        fake_root = Path(self.root) / "builder" / "fake_clients"
        self.assertTrue(image_usage.usage_path(fake_root).exists())
        self.assertFalse(image_usage.usage_path(self.root).exists())
        self.assertFalse(agent_paths.usage_log_path(self.root).exists())


if __name__ == "__main__":
    unittest.main()

"""얼굴 만들기 T6 테스트: 빌더 HTTP 경로 (고르기 표, 빌드, 상태, 후보 그림, 취소, 고르기, 지우기).

진짜 uvicorn 을 127.0.0.1 빈 포트에 띄우고 부른다 (agent_support.Server). 데이터 루트는 simulator.fixture 의
가상(FICTIONAL) 루트이고, 계정도 모두 가상이다.
- Haiku 는 가짜 전송(agent.fake_client.FakeTransport)을 기존 ModelClient 에 넣어 쓴다.
- 이미지는 가짜 전송(imagegen.fake.FakeImageTransport)을 ImageClient 에 넣어 쓴다.
- 얼굴 검출기는 가운데 픽셀 색을 보고 가짜 랜드마크를 돌려주는 함수 (test_builder_store.fake_detector).
진짜 OpenAI / Anthropic 은 부르지 않는다. .env 는 읽지 않는다.
"""
import copy
import io
import json
import threading
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import agent_support as A
from sim_support import SIM_DIR, make_temp_root, remove_temp_root

from agent import fake_client as F
from agent import model_client
from builder import picks as P, runner_bg as R, store
from imagegen.client import ImageClient
from imagegen.fake import FakeImageTransport, fake_png
from simulator import agent_routes, builder_routes, config, labels
from test_builder_runner_bg import AGENT_CFG, DAY1, IMAGE_CFG, PICKS, SETTINGS, TABLE, Clock, happy, stop_now, sync_spawn
from test_builder_store import fake_detector
from test_agent_chat import ChatBase, klass

STRINGS = config.load_strings()
ME = "fict-builder-a"          # 가상 계정
OTHER = "fict-builder-b"
PASSWORD = "fictional-pass-1"
# 라벨 띠가 들어갈 만큼 큰 가상 이미지 (색은 fake_detector 가 아는 정면/측면 색)
FRONT = fake_png(512, (10, 200, 10))
PROFILE = fake_png(512, (10, 10, 200))
SAFETY = {"error": "error.E_SAFETY_PATH"}
ROUTES = [("GET", "/api/builder/table", None),
          ("POST", "/api/builder/fit-preview", {"picks": {}}),
          ("POST", "/api/builder/build", {"picks": {}}),
          ("GET", "/api/builder/build", None),
          ("GET", "/api/builder/build/candidates/1/front", None),
          ("POST", "/api/builder/build/cancel", {}),
          ("POST", "/api/builder/pick", {"candidate": 1}),
          ("DELETE", "/api/builder/built-face", None)]


class Deferred:
    """스레드 시작을 미룬다: 빌드가 '돌고 있는' 상태로 남는다. run() 으로 나중에 돌린다."""

    def __init__(self):
        self.targets = []

    def __call__(self, target):
        self.targets.append(target)
        return None

    def run(self):
        while self.targets:
            self.targets.pop(0)()


def png_array(body):
    return np.asarray(Image.open(io.BytesIO(body)).convert("RGB"))


class Base(unittest.TestCase):
    def setUp(self):
        base = make_temp_root("builder-t6-")
        self.addCleanup(remove_temp_root, base)
        self.root = A.fixture_root(base, "full")["root"]
        self.clock = Clock(DAY1)

    def serve(self, model_script=(), image_script=None, image_cfg=None, spawn=sync_spawn, manager=True, **kw):
        """가짜 클라이언트를 넣은 BuildManager 로 서버를 띄운다. manager=False 면 관리자 없이 (빌더 쓸 수 없음)."""
        self.mt = F.FakeTransport(list(model_script))
        self.mc = model_client.ModelClient(self.mt, data_root=self.root, config=AGENT_CFG)
        self.it = FakeImageTransport(image_script if image_script is not None else [FRONT, PROFILE] * 12)
        self.ic = ImageClient(self.it, data_root=self.root, config=image_cfg or IMAGE_CFG)
        self.m = None
        if manager:
            self.m = R.BuildManager(model_client=self.mc, image_client=self.ic, detector=fake_detector,
                                    accounts=A.accounts_store(self.root), data_root=self.root, config=TABLE,
                                    face_settings=SETTINGS, clock=self.clock, spawn=spawn, seed_fn=lambda: 7)
            kw["build_manager"] = self.m
        self.srv = A.Server(self.root, **kw)
        self.addCleanup(self.srv.close)
        self.me = self.srv.signed_in_client(ME, PASSWORD)
        self.other = self.srv.signed_in_client(OTHER, PASSWORD)
        return self.srv

    def session(self, client):
        return self.srv.ctx.sessions.get(client.cookies[agent_routes.COOKIE_NAME])

    def start(self, client=None, picks=None):
        return (client or self.me).json("/api/builder/build", method="POST", body={"picks": picks or PICKS})

    def cand_dirs(self):
        base = store.candidates_root(self.root)
        return sorted(p.name for p in base.iterdir()) if base.is_dir() else []

    def done_build(self, client=None):
        st, d = self.start(client)
        self.assertEqual((st, d["state"]), (200, "done"), d)
        return d


class LoginAndSafetyPath(Base):
    def test_ac10_every_route_needs_login_and_refuses_on_the_safety_path(self):
        """AC-10: 세션 없으면 401, 안전 경로 세션이면 모든 빌더 경로가 403 error.E_SAFETY_PATH."""
        self.serve(stop_now(5))
        anon = self.srv.client()
        for method, path, body in ROUTES:
            st, _, b = anon.req(path, method=method, body=body)
            self.assertEqual((st, json.loads(b)), (401, {"error": "error.E_LOGIN_REQUIRED"}), path)
        self.session(self.me).safety = True
        for method, path, body in ROUTES:
            st, _, b = self.me.req(path, method=method, body=body)
            self.assertEqual((st, json.loads(b)), (403, SAFETY), path)
        # 다른 계정(보통 세션)은 그대로 쓴다
        self.assertEqual(self.other.json("/api/builder/table")[0], 200)
        self.assertEqual(self.mt.requests, [])   # 거절된 시작은 모델을 부르지 않았다

    def test_ac10_running_build_shows_nothing_after_the_switch_and_is_cancelled(self):
        spawn = Deferred()
        self.serve(happy(1) + happy(2) + happy(3), spawn=spawn)
        st, d = self.start()
        self.assertEqual((st, d["state"], d["state_key"]), (200, "running", "builder.state.running"))
        self.assertEqual(self.me.json("/api/builder/build")[1]["state"], "running")
        self.session(self.me).safety = True     # 빌드가 도는 동안 안전 경로가 켜졌다
        self.assertEqual(self.me.json("/api/builder/build"), (403, SAFETY))
        for view in ("front", "profile"):
            self.assertEqual(self.me.json("/api/builder/build/candidates/1/%s" % view), (403, SAFETY))
        # 빌드는 취소 표시를 받았다 (지금 호출이 끝난 뒤 멈춘다)
        self.assertEqual(self.m.status(ME)["state"], "cancelling")
        spawn.run()
        self.assertEqual(self.m.status(ME)["state"], "cancelled")
        self.assertEqual(self.m.status(ME)["candidates"], [])
        self.assertEqual(self.cand_dirs(), [])
        self.assertEqual(self.me.json("/api/builder/build"), (403, SAFETY))

    def test_finished_candidates_are_removed_when_the_session_switches(self):
        self.serve(happy(1) + happy(2) + happy(3))
        d = self.done_build()
        self.assertEqual(len(d["candidates"]), 3)
        self.assertEqual(len(self.cand_dirs()), 1)
        self.session(self.me).safety = True
        st, _, b = self.me.req(d["candidates"][0]["views"]["front"])
        self.assertEqual((st, json.loads(b)), (403, SAFETY))
        self.assertEqual(self.cand_dirs(), [])
        self.assertEqual(self.m.status(ME)["state"], "cancelled")


class DailyLimitRoutes(Base):
    def test_ac11_sixth_build_refused_with_limit_key_other_account_can_build(self):
        self.serve(stop_now(10))
        self.assertEqual(self.me.json("/api/builder/table")[1]["builds_left_today"], 5)
        for i in range(5):
            st, d = self.start()
            self.assertEqual((st, d["state"], d["builds_left"]), (200, "none_passed", 4 - i))
            self.assertEqual(d["message_key"], "builder.result.none_passed")
            st, t = self.me.json("/api/builder/table")
            self.assertEqual(t["builds_left_today"], 4 - i)   # 표의 남은 수도 줄어든다
        self.assertEqual(t["limit_key"], "builder.limit.reached")
        self.assertEqual(t["next_start"], "2026-11-27T00:00:00+09:00")
        st, d = self.start()
        self.assertEqual((st, d), (429, {"error": "error.E_BUILD_LIMIT", "next_start": "2026-11-27T00:00:00+09:00"}))
        st, d = self.start(self.other)
        self.assertEqual((st, d["builds_today"], d["builds_left"]), (200, 1, 4))

    def test_second_start_while_running_is_refused(self):
        self.serve(stop_now(2), spawn=Deferred())
        self.assertEqual(self.start()[0], 200)
        self.assertEqual(self.start(), (409, {"error": "error.E_BUILD_RUNNING"}))
        st, d = self.me.json("/api/builder/build/cancel", method="POST", body={})
        self.assertEqual((st, d["state"], d["state_key"]), (200, "cancelling", "builder.state.cancelling"))

    def test_bad_picks_are_400_and_start_nothing(self):
        self.serve(stop_now(1))
        for body in ({"picks": {"nose": "no_such_value"}}, {"picks": {"no_trait": "x"}}, {"picks": ["nose"]}):
            self.assertEqual(self.me.json("/api/builder/build", method="POST", body=body),
                             (400, {"error": "error.E_BAD_REQUEST"}))
        self.assertEqual(self.me.json("/api/builder/build")[1]["state"], "idle")
        self.assertEqual(self.mt.requests, [])


class CandidateImages(Base):
    def test_ac12_candidate_images_carry_the_label_and_only_the_owner_sees_them(self):
        self.serve(happy(1) + happy(2) + happy(3))
        d = self.done_build()
        self.assertEqual(d["candidates_ready"], 3)
        self.assertEqual(d["label_key"], "label.original")
        strip = labels.add_label(png_array(FRONT), "original", STRINGS)[0]
        for c in d["candidates"]:
            self.assertEqual(set(c), {"candidate", "scene_id", "views"})
            for view, raw in (("front", FRONT), ("profile", PROFILE)):
                url = c["views"][view]
                self.assertEqual(url, "/api/builder/build/candidates/%d/%s" % (c["candidate"], view))
                st, h, body = self.me.req(url)
                self.assertEqual((st, h.get("Content-Type")), (200, "image/png"))
                img = png_array(body)
                src = png_array(raw)
                # 위쪽은 원본 그대로, 아래에 label.original 띠 (labels.add_label 과 같은 픽셀)
                self.assertEqual(img.shape, (src.shape[0] + labels.STRIP_H, src.shape[1], 3))
                self.assertTrue(np.array_equal(img[:src.shape[0]], src))
                expected = labels.add_label(src, "original", STRINGS)[0]
                self.assertTrue(np.array_equal(img, expected))
                self.assertTrue(np.array_equal(img[src.shape[0]:], strip[src.shape[0]:]))
                # 다른 계정은 같은 주소에서 404 (자기 빌드가 없다)
                st, _, b = self.other.req(url)
                self.assertEqual((st, json.loads(b)), (404, {"error": "error.E_NOT_FOUND"}))
        # 디스크의 후보 파일은 띠가 없는 원본 그대로다
        build_id = d["build_id"]
        raw_path = store.candidate_image_path(build_id, 1, "front", self.root)
        self.assertEqual(Path(raw_path).read_bytes(), FRONT)
        for bad in ("/api/builder/build/candidates/9/front", "/api/builder/build/candidates/1/side",
                    "/api/builder/build/candidates/x/front",
                    "/api/builder/build/candidates/%C2%B2/front",          # 위 첨자 "²" (isdigit 은 참)
                    "/api/builder/build/candidates/%s/front" % ("9" * 5000),  # 아주 긴 숫자
                    "/api/builder/build/candidates/%D9%A1/front"):         # 아랍 숫자 "١"
            self.assertEqual(self.me.json(bad), (404, {"error": "error.E_NOT_FOUND"}), bad)

    def test_other_account_with_its_own_build_still_gets_404_for_mine(self):
        self.serve(happy(1) + happy(2) + happy(3) + stop_now(1))
        mine = self.done_build()
        st, theirs = self.start(self.other)
        self.assertEqual(theirs["state"], "none_passed")
        st, _, _ = self.other.req(mine["candidates"][0]["views"]["front"])
        self.assertEqual(st, 404)
        self.assertEqual(self.other.json("/api/builder/pick", method="POST", body={"candidate": 1}),
                         (404, {"error": "error.E_NOT_FOUND"}))
        self.assertEqual(len(self.cand_dirs()), 1)   # 내 후보는 그대로

    def test_no_account_id_goes_to_the_model_or_the_image_client(self):
        self.serve(happy(1) + happy(2) + happy(3))
        self.done_build()
        sent = json.dumps(self.mt.requests, default=str) + json.dumps(self.it.requests, default=str)
        self.assertTrue(self.mt.requests and self.it.requests)
        for account in (ME, OTHER):
            self.assertNotIn(account, sent)


class PickAndDelete(Base):
    def test_ac13_pick_saves_built_face_and_deletes_unpicked(self):
        self.serve(happy(1) + happy(2) + happy(3))
        d = self.done_build()
        st, out = self.me.json("/api/builder/pick", method="POST", body={"candidate": 2})
        self.assertEqual(st, 200, out)
        bf = out["built_face"]
        self.assertEqual(bf["kind"], "built")
        self.assertEqual(bf["name_key"], "builder.built_face.name")
        self.assertEqual(bf["traits"], P.traits_for(PICKS, TABLE))
        self.assertEqual(bf["picks"], P.normalise(PICKS, TABLE))
        saved = store.load_built_face(ME, self.root, A.accounts_store(self.root))
        self.assertEqual(saved["built_face_id"], bf["built_face_id"])
        self.assertEqual(saved["candidate"], 2)
        # 고르지 않은 후보 파일은 모두 사라졌다
        self.assertEqual(self.cand_dirs(), [])
        self.assertEqual(self.me.json(d["candidates"][0]["views"]["front"])[0], 404)
        self.assertEqual(self.me.json("/api/builder/build")[1]["state"], "idle")
        self.assertTrue(self.me.json("/api/builder/table")[1]["has_built_face"])
        self.assertFalse(self.other.json("/api/builder/table")[1]["has_built_face"])

    def test_ac17_replace_needs_confirm_then_replaces_and_delete_removes_everything(self):
        self.serve(happy(1) + happy(2) + happy(3) + happy(1) + happy(2) + happy(3))
        calls = []
        self.srv.ctx.builder_hooks.before_change.append(lambda a: calls.append(("before", a)))
        self.srv.ctx.builder_hooks.after_pick.append(lambda a, bf: calls.append(("after", a)))
        self.done_build()
        first = self.me.json("/api/builder/pick", method="POST", body={"candidate": 1})[1]["built_face"]
        self.assertEqual(calls, [("after", ME)])
        self.done_build()
        folder = store.built_dir(ME, self.root)
        before = sorted(str(p) for p in folder.rglob("*"))
        st, d = self.me.json("/api/builder/pick", method="POST", body={"candidate": 1})
        self.assertEqual((st, d), (409, {"error": "error.E_CONFIRM_REPLACE", "confirm_key": "builder.confirm.replace"}))
        # 아무것도 바뀌지 않았다: 옛 얼굴, 후보 그대로
        self.assertEqual(sorted(str(p) for p in folder.rglob("*")), before)
        self.assertEqual(store.load_built_face(ME, self.root)["built_face_id"], first["built_face_id"])
        self.assertEqual(len(self.cand_dirs()), 1)
        self.assertEqual(self.me.json("/api/builder/pick", method="POST", body={"candidate": 1, "replace": "yes"}),
                         (400, {"error": "error.E_BAD_REQUEST"}))
        st, d = self.me.json("/api/builder/pick", method="POST", body={"candidate": 3, "replace": True})
        self.assertEqual(st, 200, d)
        self.assertNotEqual(d["built_face"]["built_face_id"], first["built_face_id"])
        self.assertEqual(store.load_built_face(ME, self.root)["candidate"], 3)
        self.assertEqual(calls, [("after", ME), ("before", ME), ("after", ME)])
        self.assertEqual(self.cand_dirs(), [])
        # 지우기: 만든 얼굴, 그 파일, 예시 그림 폴더, DB 가리키기 모두
        st, d = self.me.json("/api/builder/built-face", method="DELETE")
        self.assertEqual((st, d), (200, {"deleted": True}))
        self.assertEqual(calls[-1], ("before", ME))
        self.assertFalse(store.account_dir(ME, self.root).exists())
        self.assertIsNone(A.accounts_store(self.root).get_built_face(ME))
        self.assertFalse(self.me.json("/api/builder/table")[1]["has_built_face"])
        self.assertEqual(self.me.json("/api/builder/built-face", method="DELETE"), (200, {"deleted": False}))

    def test_other_account_delete_does_not_touch_mine(self):
        self.serve(happy(1) + happy(2) + happy(3))
        self.done_build()
        self.assertEqual(self.me.json("/api/builder/pick", method="POST", body={"candidate": 1})[0], 200)
        self.assertEqual(self.other.json("/api/builder/built-face", method="DELETE"), (200, {"deleted": False}))
        self.assertIsNotNone(store.load_built_face(ME, self.root))

    def test_pick_without_a_finished_build_is_404(self):
        self.serve(stop_now(1))
        self.assertEqual(self.me.json("/api/builder/pick", method="POST", body={"candidate": 1}),
                         (404, {"error": "error.E_NOT_FOUND"}))
        for body in ({"candidate": "1"}, {"candidate": True}, {}):
            self.assertEqual(self.me.json("/api/builder/pick", method="POST", body=body),
                             (400, {"error": "error.E_BAD_REQUEST"}))


class TableAndAvailability(Base):
    def test_table_lists_every_value_with_keys_defaults_and_the_fit_it_gives(self):
        self.serve(stop_now(1))
        st, t = self.me.json("/api/builder/table")
        self.assertEqual(st, 200)
        self.assertEqual((t["available"], t["unavailable_key"]), (True, None))
        self.assertEqual((t["daily_limit"], t["builds_today"], t["builds_left_today"], t["limit_key"]),
                         (5, 0, 5, None))
        self.assertEqual(t["defaults"], P.defaults(TABLE))
        self.assertEqual([x["id"] for x in t["traits"]], list(P.TRAIT_ORDER))
        vcs = self.srv.ctx.vcs()
        for trait in t["traits"]:
            self.assertIn(trait["name_key"], STRINGS["ko"])
            for v in trait["values"]:
                entry = P.value_entry(TABLE, trait["id"], v["id"])
                for k in ("name_key", "warning_key", "icon_key"):
                    if v[k] is not None:
                        self.assertIn(v[k], STRINGS["ko"])
                        self.assertIn(v[k], STRINGS["en"])
                self.assertEqual(v["warning_key"], entry.get("warning_key"))
                self.assertEqual(v["default"], entry["default"])
                self.assertEqual(v["fit_effect"], entry["fit"])
                # 값이 주는 맞음: 그 값만 바꾸고 나머지는 기본값일 때 fit.fit 이 does_not_fit 인 시술
                picks = dict(P.defaults(TABLE), **{trait["id"]: v["id"]})
                res = P.fit_preview(picks, vcs, TABLE)
                self.assertEqual(sorted(v["does_not_fit"]),
                                 sorted(k for k, r in res.items() if r["state"] == "does_not_fit"))
        # 매부리코는 코 높이 high -> 코 시술(nose_bridge low 에서 시작) 은 맞지 않는다
        nose = next(x for x in t["traits"] if x["id"] == "nose")
        aquiline = next(v for v in nose["values"] if v["id"] == "aquiline")
        nose_treatments = [vc["treatment"] for vc in vcs.values() if vc["starts_from"]["trait"] == "nose_bridge"]
        self.assertTrue(nose_treatments)
        self.assertEqual(aquiline["fit_effect"], {"trait": "nose_bridge", "value": "high"})
        for tr in nose_treatments:
            self.assertIn(tr, aquiline["does_not_fit"])
        for item in t["fit_preview"]:
            self.assertIn(item["state_key"], STRINGS["ko"])
            if item["reason_key"]:
                self.assertIn(item["reason_key"], STRINGS["en"])

    def test_fit_preview_route(self):
        self.serve(stop_now(1))
        st, d = self.me.json("/api/builder/fit-preview", method="POST",
                             body={"picks": {"nose": "aquiline", "hairstyle": "bangs"}})
        self.assertEqual(st, 200)
        self.assertEqual(d["picks"]["nose"], "aquiline")
        self.assertEqual(d["picks"]["gender"], P.defaults(TABLE)["gender"])
        by = {i["treatment"]: i for i in d["fit_preview"]}
        vcs = self.srv.ctx.vcs()
        for vc in vcs.values():
            if vc["starts_from"]["trait"] == "nose_bridge":
                self.assertEqual(by[vc["treatment"]]["state"], "does_not_fit")
                self.assertEqual(by[vc["treatment"]]["reason_key"], vc["reason_key"])
        self.assertEqual(d["warnings"], [{"trait": "hairstyle", "value": "bangs", "warning_key": "builder.warn.bangs"}])
        self.assertEqual(self.me.json("/api/builder/fit-preview", method="POST", body={"picks": {"nose": "x"}}),
                         (400, {"error": "error.E_BAD_REQUEST"}))

    def test_image_cap_makes_the_builder_unavailable_and_refuses_build(self):
        cfg = copy.deepcopy(IMAGE_CFG)
        cfg["cap_usd"] = 0.01
        self.serve(stop_now(1), image_cfg=cfg)
        self.ic.generate("FICTIONAL warm-up")     # 가짜 호출 하나로 상한을 넘긴다
        st, t = self.me.json("/api/builder/table")
        self.assertEqual((st, t["available"], t["unavailable_key"]), (200, False, "error.E_IMAGE_BUDGET"))
        self.assertEqual(self.start(), (503, {"error": "error.E_IMAGE_BUDGET"}))
        self.assertEqual(self.mt.requests, [])
        self.assertEqual(len(self.it.calls), 1)

    def test_without_clients_the_builder_is_unavailable_not_broken(self):
        self.serve(manager=False)
        self.assertIsNone(self.srv.ctx.builder)
        st, t = self.me.json("/api/builder/table")
        self.assertEqual((st, t["available"], t["unavailable_key"]), (200, False, "error.E_BUILDER_UNAVAILABLE"))
        self.assertIsNone(t["builds_left_today"])
        self.assertTrue(t["traits"])
        unavailable = (503, {"error": "error.E_BUILDER_UNAVAILABLE"})
        self.assertEqual(self.start(), unavailable)
        self.assertEqual(self.me.json("/api/builder/build"), unavailable)
        self.assertEqual(self.me.json("/api/builder/build/cancel", method="POST", body={}), unavailable)
        self.assertEqual(self.me.json("/api/builder/pick", method="POST", body={"candidate": 1}), unavailable)
        self.assertEqual(self.me.json("/api/builder/built-face", method="DELETE"), (200, {"deleted": False}))
        # 시뮬레이터 경로는 그대로
        self.assertEqual(self.me.req("/api/sim/faces")[0], 200)

    def test_create_app_builds_the_manager_from_injected_clients(self):
        """image_client + detector + model_client 를 주면 create_app 이 BuildManager 를 만든다 (계정 DB 는 아직 안 연다)."""
        mc = model_client.ModelClient(F.FakeTransport(stop_now(2)), data_root=self.root, config=AGENT_CFG)
        ic = ImageClient(FakeImageTransport([]), data_root=self.root, config=IMAGE_CFG)
        db_path = A.agent_paths.accounts_db_path(self.root)
        self.assertFalse(db_path.exists())
        app = A.backend.create_app(self.root, model_client=mc, image_client=ic, detector=fake_detector)
        self.assertIsInstance(app.state.ctx.builder, R.BuildManager)
        self.assertFalse(db_path.exists())
        # 하나라도 없으면 관리자도 없다
        self.assertIsNone(A.backend.create_app(self.root, model_client=mc, image_client=ic).state.ctx.builder)
        self.assertIsNone(A.backend.create_app(self.root, image_client=ic, detector=fake_detector).state.ctx.builder)
        srv = A.Server(self.root, model_client=mc, image_client=ic, detector=fake_detector)
        self.addCleanup(srv.close)
        c = srv.signed_in_client(ME, PASSWORD)
        st, t = c.json("/api/builder/table")
        self.assertEqual((st, t["available"], t["builds_left_today"]), (200, True, 5))
        self.assertEqual(c.json("/api/builder/build")[1]["state"], "idle")


class HookOrderAndFailures(Base):
    def test_before_change_does_not_run_for_an_unknown_candidate(self):
        """후보를 먼저 확인한다: 없는 후보 + replace 는 404 이고 before_change 훅은 부르지 않는다."""
        self.serve(happy(1) + happy(2) + happy(3) + happy(1) + happy(2) + happy(3))
        calls = []
        self.srv.ctx.builder_hooks.before_change.append(lambda a: calls.append(a))
        self.done_build()
        self.assertEqual(self.me.json("/api/builder/pick", method="POST", body={"candidate": 1})[0], 200)
        self.done_build()
        self.assertEqual(self.me.json("/api/builder/pick", method="POST", body={"candidate": 77, "replace": True}),
                         (404, {"error": "error.E_NOT_FOUND"}))
        self.assertEqual(calls, [])
        # 빌드가 없는 다른 계정도 마찬가지
        self.assertEqual(self.other.json("/api/builder/pick", method="POST", body={"candidate": 1, "replace": True}),
                         (404, {"error": "error.E_NOT_FOUND"}))
        self.assertEqual(calls, [])

    def test_failing_before_change_hook_changes_nothing_and_hides_the_text(self):
        self.serve(happy(1) + happy(2) + happy(3) + happy(1) + happy(2) + happy(3))

        def boom(account_id):
            raise RuntimeError("FICTIONAL secret detail")
        self.done_build()
        first = self.me.json("/api/builder/pick", method="POST", body={"candidate": 1})[1]["built_face"]
        self.srv.ctx.builder_hooks.before_change.append(boom)
        self.done_build()
        st, _, raw = self.me.req("/api/builder/pick", method="POST", body={"candidate": 2, "replace": True})
        self.assertEqual((st, json.loads(raw)), (500, {"error": "error.E_BUILT_FACE_BUSY"}))
        self.assertNotIn(b"FICTIONAL", raw)
        self.assertEqual(store.load_built_face(ME, self.root)["built_face_id"], first["built_face_id"])
        self.assertEqual(len(self.cand_dirs()), 1)   # 후보도 그대로
        st, _, raw = self.me.req("/api/builder/built-face", method="DELETE")
        self.assertEqual((st, json.loads(raw)), (500, {"error": "error.E_BUILT_FACE_BUSY"}))
        self.assertNotIn(b"FICTIONAL", raw)
        self.assertIsNotNone(store.load_built_face(ME, self.root))

    def test_failing_after_pick_hook_still_saves_and_answers_200(self):
        self.serve(happy(1) + happy(2) + happy(3))

        def boom(account_id, bf):
            raise RuntimeError("FICTIONAL secret detail")
        self.srv.ctx.builder_hooks.after_pick.append(boom)
        self.done_build()
        st, _, raw = self.me.req("/api/builder/pick", method="POST", body={"candidate": 1})
        self.assertEqual(st, 200)
        self.assertNotIn(b"FICTIONAL", raw)
        self.assertIsNotNone(store.load_built_face(ME, self.root))
        self.assertEqual(self.cand_dirs(), [])


class SafetySwitchCancelsAtOnce(ChatBase):
    """채팅에서 안전 경로로 바뀌는 순간 빌드가 멈춘다 (다음 빌더 요청 없이). 진짜 스레드."""

    def setUp(self):
        self.entered, self.go = threading.Event(), threading.Event()

        def slow_front(kind, req):
            # 첫 이미지 호출: 테스트가 안전 경로를 켤 때까지 기다린다
            self.entered.set()
            self.go.wait(30)
            return FRONT
        self.bt = F.FakeTransport(happy(1) + happy(2) + happy(3))
        self.it = FakeImageTransport([slow_front] + [PROFILE, FRONT] * 6)

        super().setUp()
        bmc = model_client.ModelClient(self.bt, data_root=self.root, config=AGENT_CFG)
        ic = ImageClient(self.it, data_root=self.root, config=IMAGE_CFG)
        self.m = R.BuildManager(model_client=bmc, image_client=ic, detector=fake_detector, accounts=None,
                                data_root=self.root, config=TABLE, face_settings=SETTINGS, seed_fn=lambda: 7)
        self.srv.ctx.builder = self.m      # 이 서버의 빌더 (경로는 ctx.builder 를 요청마다 읽는다)
        self.addCleanup(self.go.set)

    def test_switch_mid_build_cancels_without_another_builder_request(self):
        acc = A.FICTIONAL_ACCOUNT_ID
        st, d = self.c.json("/api/builder/build", method="POST", body={"picks": PICKS})
        self.assertEqual((st, d["state"]), (200, "running"), d)
        self.assertTrue(self.entered.wait(30))
        # 채팅 메시지 하나로 안전 경로가 켜진다
        self.transport.add(klass("appearance_distress"), F.text_response(F.text_block("FICTIONAL 가상 안전 답이에요.")))
        st, out = self.c.json("/api/chat/message", method="POST", body={"text": "FICTIONAL 외모 고민 메시지"})
        self.assertEqual((st, out["safety_path"]), (200, True))
        # 빌더 요청 없이 이미 취소 표시가 켜졌다
        self.assertEqual(self.m.status(acc)["state"], "cancelling")
        self.go.set()
        self.assertTrue(self.m.wait(acc, 30))
        self.assertEqual(self.m.status(acc)["state"], "cancelled")
        self.assertEqual(len(self.it.calls), 1)      # 이미지 호출은 거기서 멈췄다
        base = store.candidates_root(self.root)
        self.assertEqual(sorted(base.iterdir()) if base.is_dir() else [], [])

    def test_switch_without_builder_is_a_no_op(self):
        self.srv.ctx.builder = None
        self.transport.add(klass("appearance_distress"), F.text_response(F.text_block("FICTIONAL 가상 안전 답이에요.")))
        st, out = self.c.json("/api/chat/message", method="POST", body={"text": "FICTIONAL 외모 고민 메시지"})
        self.assertEqual((st, out["safety_path"]), (200, True))


class StringsAndSafety(unittest.TestCase):
    def test_every_response_key_exists_in_ko_and_en(self):
        keys = {builder_routes.SAFETY_PATH_KEY, builder_routes.NOT_FOUND_KEY, builder_routes.BAD_REQUEST_KEY,
                builder_routes.UNAVAILABLE_KEY, builder_routes.IMAGE_BUDGET_KEY, builder_routes.FACE_INPUT_KEY,
                builder_routes.CONFIRM_REPLACE_KEY, builder_routes.REPLACE_CONFIRM_TEXT_KEY, builder_routes.LIMIT_KEY,
                builder_routes.CANDIDATE_LABEL_KEY, builder_routes.BUILT_FACE_NAME_KEY,
                builder_routes.HOOK_FAILED_KEY,
                R.E_BUILD_RUNNING, R.E_BUILD_LIMIT, R.E_IMAGE_BUDGET, R.E_BUILD_FAILED, R.E_NOT_FOUND,
                store.ReplaceNeedsConfirm.error_key, store.FaceInputRejected.error_key,
                store.UnknownCandidate.error_key, "error.E_LOGIN_REQUIRED", "error.E_CONFIG",
                "builder.progress", "builder.progress.images", "builder.builds_left", "builder.unavailable",
                "builder.confirm.delete", "builder.popup.title", "builder.popup.use_samples", "builder.popup.build"}
        keys |= set(builder_routes.MESSAGE_KEYS.values())
        keys |= {builder_routes.state_key(s) for s in builder_routes.STATES}
        for lang in ("ko", "en"):
            for k in sorted(keys):
                self.assertIn(k, STRINGS[lang], (lang, k))
                v = STRINGS[lang][k]
                self.assertTrue(v if isinstance(v, str) else all(v), (lang, k))

    def test_new_texts_have_no_judging_words(self):
        words_en = ("need", "flaw", "problem", "ideal", "recommend", "suitable")
        words_ko = ("필요", "추천", "적합", "결점", "문제")
        for k in STRINGS["ko"]:
            if not (k.startswith("builder.") or k in ("error.E_BUILD_RUNNING", "error.E_BUILD_LIMIT",
                                                      "error.E_IMAGE_BUDGET", "error.E_BUILD_FAILED",
                                                      "error.E_CONFIRM_REPLACE", "error.E_FACE_INPUT",
                                                      "error.E_BUILDER_UNAVAILABLE",
                                                      "error.E_BUILT_FACE_BUSY")):
                continue
            for w in words_ko:
                self.assertNotIn(w, STRINGS["ko"][k], k)
            for w in words_en:
                self.assertNotIn(w, STRINGS["en"][k].lower(), k)

    def test_these_tests_use_only_fake_transports(self):
        """진짜 전송, 키 읽기, SDK import 가 이 테스트와 빌더 경로 파일에 없다 (낱말은 이어 붙여 만든다)."""
        bad = ["real" + "_transport", "read" + "_api_key", "import " + "openai", "import " + "anthropic"]
        src = Path(__file__).read_text(encoding="utf-8")
        routes_src = (SIM_DIR / "simulator" / "builder_routes.py").read_text(encoding="utf-8")
        for w in bad:
            self.assertNotIn(w, src)
            self.assertNotIn(w, routes_src)
        self.assertNotIn("." + "env", routes_src)

if __name__ == "__main__":
    unittest.main()

"""T8 (simulator v2): 로컬 백엔드 seam B 테스트 - 라운드별 항목, 조정 결과, 두 장면 시뮬레이터 경로.

AC-B1, AC-B2 (HTTP), AC-B6, AC-B7, AC-B8, AC-B9, AC-B10, 밖으로 나가는 호출 없음, 요약은 최종 라운드만.
모든 데이터는 simulator.fixture 가 임시 폴더에 만든 가상(FICTIONAL) 데이터다. 실제 얼굴, 샘플 얼굴, 모델,
네트워크(127.0.0.1 밖)는 쓰지 않는다. 서버는 진짜 uvicorn 을 127.0.0.1 빈 포트에 띄우고 urllib 로 부른다.
"""
import ast
import hashlib
import io
import json
import random
import shutil
import subprocess
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

import sim_support
from sim_support import SIM_DIR, make_temp_root, remove_temp_root

from simulator import backend, cells, config, face_input, fixture, manifest, paths, ratings, regions

REPO = SIM_DIR.parent
TEMPS = []
ROOTS = {}
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # 프록시를 절대 쓰지 않는다
VIEWS = ("front", "profile")


def new_temp():
    t = make_temp_root("sim-t8-")
    TEMPS.append(t)
    return t


def copy_root(name):
    """가상 데이터 루트 사본 (쓰기 테스트용)."""
    dst = new_temp() / "copy"
    shutil.copytree(ROOTS[name]["root"], dst)
    return dst


def setUpModule():
    for scen in fixture.SCENARIOS:
        ROOTS[scen] = fixture.build(new_temp() / scen, scen)


def tearDownModule():
    for t in TEMPS:
        remove_temp_root(t)


class Server:
    """create_app + make_server(포트 0, 127.0.0.1) 를 스레드에서 띄운다 (진짜 uvicorn)."""

    def __init__(self, root, review=False, **kw):
        self.app = backend.create_app(root, review, **kw)
        self.srv = backend.make_server(self.app, 0)
        self.thread = threading.Thread(target=self.srv.run, daemon=True)
        self.thread.start()
        t0 = time.time()
        while not self.srv.started:
            if time.time() - t0 > 20 or not self.thread.is_alive():
                raise RuntimeError("server did not start")
            time.sleep(0.02)
        self.addrs = [s.getsockname() for srv in self.srv.servers for s in srv.sockets]
        self.port = self.addrs[0][1]
        import agent_support   # T6: 가상 계정으로 로그인해서 세션 쿠키를 들고 있는다 (스펙 허락 1)
        self.cookie = agent_support.sign_in(root, self.port)

    def req(self, path, method="GET", body=None, host=None):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), data=data, method=method)
        if data is not None:
            r.add_header("Content-Type", "application/json")
        if host is not None:
            r.add_header("Host", host)
        r.add_header("Cookie", self.cookie)
        try:
            with OPENER.open(r, timeout=30) as f:
                return f.status, f.headers.get("content-type", ""), f.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("content-type", ""), e.read()

    def json(self, path, **kw):
        status, _, b = self.req(path, **kw)
        return status, json.loads(b.decode("utf-8"))

    def close(self):
        self.srv.should_exit = True
        self.thread.join(timeout=20)


def all_strings(obj):
    """JSON 안의 모든 글자 (키와 값)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from all_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from all_strings(v)
    elif isinstance(obj, str):
        yield obj


def load_cells_of(info):
    vcs = config.load_visible_changes(config.config_path("visible_changes", info["config_dir"]))
    ms = config.load_methods(config.config_path("methods", info["config_dir"]), vcs)
    return vcs, ms, cells.load_cells(config.config_path("cells", info["config_dir"]), vcs, ms)


def expected_ids(info, round):
    """테스트가 따로 계산한 그 라운드의 항목 (manifest 순서): 그 종류 + ok + 현재 셀 버전."""
    _, _, all_cells = load_cells_of(info)
    cur = {(c["cell"], c["version"]) for c in cells.current_cells(all_cells).values()}
    return [r["id"] for r in manifest.load(info["root"])["records"]
            if r["kind"] == round and r["status"] == "ok" and (r["cell"], r["cell_version"]) in cur]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def forbidden_words(info):
    """가려진 항목과 시뮬레이터 응답에 나오면 안 되는 글자: 방법 id, 방법 이름(ko/en), 프롬프트, 시드."""
    vcs, methods, all_cells = load_cells_of(info)
    real = config.load_methods()
    strings = config.load_strings()
    words = set()
    for mid in set(methods) | set(real):
        key = (methods.get(mid) or real.get(mid))["name_key"]
        words |= {strings["ko"][key], strings["en"][key], key}
        if len(mid) > 1:
            words.add(mid)
    for c in all_cells:
        for v in VIEWS:
            p = cells.prompt_for(c, v)
            if p:
                words.add(p)
                words.add(p + fixture.EARLIER)
    words |= {"2101", "2102", "3101", "3102"}   # 시드 (설정 base_seed, profile_seed_offset)
    return words, set(methods) | set(real)


# ---------------- AC-B1: 라운드별 가려진 항목 ----------------
class RoundItemsTest(unittest.TestCase):
    FORBIDDEN_FIELDS = {"method", "seed", "cell", "cell_version", "version", "edit_prompt", "prompts", "files",
                        "notes", "detail", "message", "method_name_key", "face_id", "shuffle_seed", "kind"}

    @classmethod
    def setUpClass(cls):
        cls.info = ROOTS["full"]
        cls.s = Server(cls.info["root"], review=True)

    @classmethod
    def tearDownClass(cls):
        cls.s.close()

    def test_round_must_be_tuning_or_final(self):
        for q in ("", "?round=", "?round=practice", "?round=FINAL", "?round=rated"):
            st, d = self.s.json("/api/review/items" + q)
            self.assertEqual((st, d["error"]), (400, "error.E_BAD_REQUEST"), q)

    def test_ac_b1_items_have_both_views_and_hide_method(self):
        words, mids = forbidden_words(self.info)
        m = manifest.load(self.info["root"])
        for rnd in ("tuning", "final"):
            st, d = self.s.json("/api/review/items?round=%s" % rnd)
            self.assertEqual(st, 200)
            self.assertEqual((d["round"], d["round_key"], d["hint_key"], d["question_key"]),
                             (rnd, "round." + rnd, "rating.hint_views", "rating.question"))
            self.assertEqual(d["view_keys"], {"front": "view.front", "profile": "view.profile"})
            self.assertGreater(d["total"], 0)
            for i in d["items"]:
                self.assertEqual(set(i), {"id", "change_key", "desc_key", "views", "answer", "note", "changes"})
                self.assertFalse(self.FORBIDDEN_FIELDS & set(i))
                self.assertTrue(i["change_key"].startswith("change.P-") and i["desc_key"].startswith("change.P-"))
                rec = manifest.get(m, i["id"])
                for view in VIEWS:
                    links = i["views"][view]
                    self.assertEqual(set(links), {"original", "illustration"})
                    for kind, url in links.items():
                        self.assertEqual(url, "/api/review/images/%s/%s/%s" % (i["id"], view, kind))
                        st, ctype, b = self.s.req(url)
                        self.assertEqual((st, ctype), (200, "image/png"))
                        # 그 장면의 기록 파일 그대로
                        self.assertEqual(b, manifest.file_path(rec, kind, self.info["root"], view).read_bytes())
            body = json.dumps(d, ensure_ascii=False)
            for k in self.FORBIDDEN_FIELDS:
                self.assertNotIn('"%s"' % k, body)
            for w in words:
                self.assertNotIn(w, body, (rnd, w))
            for x in all_strings(d):
                for mid in mids:
                    self.assertFalse(x == mid or x.endswith("." + mid), (rnd, x))
            for w in (".png", "illustrations/", "originals/", "overlays/", "face-0"):
                self.assertNotIn(w, body)

    def test_ac_b1_rounds_never_mix_and_failed_or_old_records_are_left_out(self):
        names = self.info["records"]
        got = {rnd: [i["id"] for i in self.s.json("/api/review/items?round=%s" % rnd)[1]["items"]]
               for rnd in ("tuning", "final")}
        for rnd in ("tuning", "final"):
            self.assertEqual(sorted(got[rnd]), sorted(expected_ids(self.info, rnd)), rnd)
        self.assertFalse(set(got["tuning"]) & set(got["final"]))
        # 조정 라운드: 2 (P-03.FLUX3K 두 번), P-07.QWEN21 v2, P-06.FLUX2K4 성공 기록, P-01.FLUX2K4
        self.assertEqual(sorted(got["tuning"]), sorted(names[n] for n in (
            "tuning.1.P-03.FLUX3K.v1", "tuning.2.P-03.FLUX3K.v1", "tuning.4.P-07.QWEN21.v2",
            "tuning.6.P-06.FLUX2K4.v1", "tuning.7.P-01.FLUX2K4.v1")))
        self.assertNotIn(names["tuning.3.P-07.QWEN21.v1"], got["tuning"])    # 옛 셀 버전
        self.assertNotIn(names["tuning.5.P-06.FLUX2K4.v1"], got["tuning"])   # 실패 기록
        self.assertNotIn(names["P-03.A.v1.face-05"], got["final"])           # 실패 기록
        self.assertNotIn(names["P-07.QWEN21.v1.face-05"], got["final"])      # 옛 셀 버전
        # 다른 라운드 id 의 그림은 그 라운드 주소로도 보이지만 (id 로만 찾는다) 평가는 그 라운드에만 저장된다
        st, d = self.s.json("/api/review/items?round=final")
        self.assertEqual(d["done"], sum(1 for i in d["items"] if i["answer"] is not None))

    def test_ac_b1_order_follows_round_seed_and_survives_restart(self):
        rdoc = ratings.load(path=self.info["ratings_path"])
        for rnd in ("tuning", "final"):
            ids = [i["id"] for i in self.s.json("/api/review/items?round=%s" % rnd)[1]["items"]]
            want = expected_ids(self.info, rnd)
            self.assertNotEqual(ids, want, rnd)                       # manifest 순서와 다르다
            random.Random(rdoc["rounds"][rnd]["shuffle_seed"]).shuffle(want)
            self.assertEqual(ids, want, rnd)                          # 그 라운드 시드로 섞은 순서
            self.assertEqual([i["id"] for i in self.s.json("/api/review/items?round=%s" % rnd)[1]["items"]], ids)
            s2 = Server(self.info["root"], review=True)
            try:
                self.assertEqual([i["id"] for i in s2.json("/api/review/items?round=%s" % rnd)[1]["items"]], ids)
            finally:
                s2.close()

    def test_ac_b1_round_seed_comes_from_the_file(self):
        root = copy_root("full")
        rp = paths.ratings_path(root)
        doc = json.loads(rp.read_text(encoding="utf-8"))
        doc["rounds"]["tuning"]["shuffle_seed"] = doc["rounds"]["tuning"]["shuffle_seed"] + 7
        rp.write_text(json.dumps(doc), encoding="utf-8")
        info = dict(self.info, root=str(root), config_dir=str(root / "config"))
        s = Server(root, review=True)
        try:
            tuning = [i["id"] for i in s.json("/api/review/items?round=tuning")[1]["items"]]
            final = [i["id"] for i in s.json("/api/review/items?round=final")[1]["items"]]
        finally:
            s.close()
        want = expected_ids(info, "tuning")
        random.Random(doc["rounds"]["tuning"]["shuffle_seed"]).shuffle(want)
        self.assertEqual(tuning, want)
        # 최종 라운드 시드는 바꾸지 않았다 -> 최종 순서는 그대로
        self.assertEqual(final, [i["id"] for i in self.s.json("/api/review/items?round=final")[1]["items"]])


# ---------------- AC-B2: HTTP 로 라운드마다 저장 ----------------
class SaveRatingRoundTest(unittest.TestCase):
    def setUp(self):
        self.root = copy_root("empty")   # 평가 파일이 아직 없다
        self.rp = paths.ratings_path(self.root)
        self.s = Server(self.root, review=True)
        self.addCleanup(self.s.close)
        self.ids = {rnd: [i["id"] for i in self.s.json("/api/review/items?round=%s" % rnd)[1]["items"]]
                    for rnd in ("tuning", "final")}

    def post(self, body):
        return self.s.json("/api/review/ratings", method="POST", body=body)

    def file_bytes(self):
        return self.rp.read_bytes() if self.rp.exists() else None

    def test_ac_b2_three_answers_with_notes_go_under_their_round(self):
        notes = {"yes": "FICTIONAL 선명함", "no": "FICTIONAL 측면 밖이 바뀜", "not_sure": "FICTIONAL 잘 모르겠다"}
        for rnd in ("tuning", "final"):
            for rid, (answer, note) in zip(self.ids[rnd], notes.items()):
                st, d = self.post({"id": rid, "round": rnd, "answer": answer, "note": note})
                self.assertEqual(st, 200, d)
                self.assertEqual((d["id"], d["round"]), (rid, rnd))
                self.assertEqual((d["entry"]["round"], d["entry"]["answer"], d["entry"]["note"],
                                  d["entry"]["changes"]), (rnd, answer, note, 1))
        doc = json.loads(self.rp.read_text(encoding="utf-8"))
        self.assertEqual(doc["format_version"], 2)
        for rnd in ("tuning", "final"):
            # 그 라운드를 처음 평가할 때 설정의 섞기 시드를 적는다
            self.assertEqual(doc["rounds"][rnd]["shuffle_seed"], ratings.default_shuffle_seed(self.root / "config"))
            for rid, (answer, note) in zip(self.ids[rnd], notes.items()):
                e = doc["entries"][rid]
                self.assertEqual((e["round"], e["answer"], e["note"], e["changes"]), (rnd, answer, note, 1))
            # 다시 불러오면 저장된 답이 그 라운드 항목에 보인다
            items = {i["id"]: i for i in self.s.json("/api/review/items?round=%s" % rnd)[1]["items"]}
            self.assertEqual((items[self.ids[rnd][1]]["answer"], items[self.ids[rnd][1]]["note"]),
                             ("no", notes["no"]))

    def test_ac_b2_other_answers_wrong_round_and_bad_ids_change_nothing(self):
        self.assertEqual(self.post({"id": self.ids["final"][0], "round": "final", "answer": "yes"})[0], 200)
        before = self.file_bytes()
        t0, f0 = self.ids["tuning"][0], self.ids["final"][0]
        cases = [
            ({"id": f0, "round": "final", "answer": "maybe"}, "error.E_BAD_ANSWER"),
            ({"id": f0, "round": "final", "answer": "Yes"}, "error.E_BAD_ANSWER"),
            ({"id": f0, "round": "final"}, "error.E_BAD_ANSWER"),
            ({"id": f0, "answer": "no"}, "error.E_BAD_REQUEST"),                       # 라운드 없음
            ({"id": f0, "round": "practice", "answer": "no"}, "error.E_BAD_REQUEST"),
            ({"id": f0, "round": "tuning", "answer": "no"}, "error.E_UNKNOWN_ILLUSTRATION"),   # 다른 라운드
            ({"id": t0, "round": "final", "answer": "no"}, "error.E_UNKNOWN_ILLUSTRATION"),
            ({"id": ROOTS["empty"]["records"]["tuning.3.P-07.QWEN21.v1"], "round": "tuning", "answer": "no"},
             "error.E_UNKNOWN_ILLUSTRATION"),                                           # 옛 셀 버전
            ({"id": ROOTS["empty"]["records"]["tuning.5.P-06.FLUX2K4.v1"], "round": "tuning", "answer": "no"},
             "error.E_UNKNOWN_ILLUSTRATION"),                                           # 실패 기록
            ({"id": f0, "round": "final", "answer": "no", "note": ["x"]}, "error.E_BAD_REQUEST"),
        ]
        for body, key in cases:
            st, d = self.post(body)
            self.assertEqual((st, d.get("error")), (400, key), body)
            self.assertEqual(self.file_bytes(), before, body)

    def test_ac_b2_second_save_replaces_and_counts(self):
        rid = self.ids["tuning"][0]
        self.post({"id": rid, "round": "tuning", "answer": "no", "note": "first"})
        st, d = self.post({"id": rid, "round": "tuning", "answer": "yes", "note": "second"})
        self.assertEqual((st, d["entry"]["changes"]), (200, 2))
        doc = json.loads(self.rp.read_text(encoding="utf-8"))
        e = doc["entries"][rid]
        self.assertEqual((e["round"], e["answer"], e["note"], e["changes"]), ("tuning", "yes", "second", 2))
        self.assertEqual(len(doc["entries"]), 1)
        self.assertIsNone(doc["rounds"]["final"]["shuffle_seed"])   # 최종 라운드는 아직 평가 전


# ---------------- AC-B6: 조정 결과 ----------------
class TuningResultsTest(unittest.TestCase):
    def test_ac_b6_lists_each_tuned_cell_with_method_prompts_answer_and_note(self):
        info = ROOTS["full"]
        names = info["records"]
        _, _, all_cells = load_cells_of(info)
        s = Server(info["root"], review=True)
        try:
            self.assertEqual(s.req("/api/review/practice")[0], 404)   # 연습 경로는 없어졌다
            st, d = s.json("/api/review/tuning")
            self.assertEqual(st, 200)
            self.assertEqual((d["title_key"], d["round_key"], d["tuning_face"]),
                             ("tuning.title", "round.tuning", "face-05"))
            by = {c["cell"]: c for c in d["cells"]}
            self.assertEqual(set(by), {"P-03.FLUX3K", "P-07.QWEN21", "P-06.FLUX2K4", "P-01.FLUX2K4"})
            self.assertEqual(d["total"], 4)
            notes = {n: note for (cell, v, stt, a, note, e), n in zip(
                fixture.TUNING_PLAN, ["tuning.%d.%s.v%d" % (i + 1, t[0], t[1])
                                      for i, t in enumerate(fixture.TUNING_PLAN)])}
            want = {  # 셀 -> (가장 최근 조정 기록 이름, 답)
                "P-03.FLUX3K": ("tuning.2.P-03.FLUX3K.v1", "yes"),
                "P-07.QWEN21": ("tuning.4.P-07.QWEN21.v2", "yes"),
                "P-06.FLUX2K4": ("tuning.6.P-06.FLUX2K4.v1", "not_sure"),
                "P-01.FLUX2K4": ("tuning.7.P-01.FLUX2K4.v1", None),
            }
            for cell_id, (name, answer) in want.items():
                c = by[cell_id]
                cell = cells.find_version(all_cells, cell_id, c["version"])
                self.assertEqual(c["id"], names[name], cell_id)
                self.assertEqual((c["method"], c["method_name_key"]),
                                 (cell_id.split(".")[1], "method.%s.name" % cell_id.split(".")[1]))
                # 그 기록에 쓴 정면, 측면 프롬프트 그대로 (옛 시도의 프롬프트가 아니다)
                self.assertEqual(c["prompts"], {v: cells.prompt_for(cell, v) for v in VIEWS}, cell_id)
                self.assertTrue(c["prompts"]["front"] and c["prompts"]["profile"])
                self.assertEqual(c["answer"], answer, cell_id)
                self.assertEqual(c["note"], notes[name] or "", cell_id)
                self.assertEqual(c["answer_key"], "rating.answer.%s" % answer if answer else "tuning.no_answer")
                self.assertEqual(c["face_id"], "face-05")
                # 그 기록의 두 장면 그림을 볼 수 있다
                for view in VIEWS:
                    for kind in ("original", "illustration", "outline"):
                        st, ctype, _ = s.req(c["views"][view][kind])
                        self.assertEqual((st, ctype), (200, "image/png"))
            self.assertEqual(by["P-07.QWEN21"]["version"], 2)
            self.assertIn("(FICTIONAL v2)", by["P-07.QWEN21"]["prompts"]["profile"])
            self.assertEqual(by["P-03.FLUX3K"]["runs"], 2)
            self.assertTrue(by["P-03.FLUX3K"]["frozen"])
            self.assertFalse(by["P-06.FLUX2K4"]["frozen"])
        finally:
            s.close()

    def test_ac_b6_not_available_outside_review_mode(self):
        s = Server(ROOTS["full"]["root"], review=False)
        try:
            st, d = s.json("/api/review/tuning")
            self.assertEqual((st, d["error"]), (404, "error.E_REVIEW_MODE_OFF"))
        finally:
            s.close()

    def test_empty_ratings_show_no_answer(self):
        s = Server(ROOTS["empty"]["root"], review=True)
        try:
            d = s.json("/api/review/tuning")[1]
        finally:
            s.close()
        self.assertEqual({c["answer"] for c in d["cells"]}, {None})
        self.assertEqual({c["answer_key"] for c in d["cells"]}, {"tuning.no_answer"})


# ---------------- AC-B7 / AC-B8: 시뮬레이터 경로 ----------------
def simulator_responses(s, face_ids):
    """시뮬레이터 경로의 모든 JSON 응답 (경로, 상태, 본문 글자). 없는 얼굴, 없는 시술도 부른다."""
    out = []
    st, _, b = s.req("/api/sim/faces")
    out.append(("/api/sim/faces", st, b.decode("utf-8")))
    treatments = {v["treatment"] for v in config.load_visible_changes().values()} | {"nothing"}
    for fid in face_ids:
        st, _, b = s.req("/api/sim/faces/%s" % fid)
        out.append(("/api/sim/faces/%s" % fid, st, b.decode("utf-8")))
        for t in sorted(treatments):
            path = "/api/sim/faces/%s/treatments/%s" % (fid, t)
            st, _, b = s.req(path)
            out.append((path, st, b.decode("utf-8")))
            st, _, b = s.req(path + "/profile/illustration")
            if st != 200:
                out.append((path + "/profile/illustration", st, b.decode("utf-8")))
    return out


class SimulatorViewsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.info = ROOTS["full"]
        cls.s = Server(cls.info["root"], review=False)

    @classmethod
    def tearDownClass(cls):
        cls.s.close()

    def test_ac_b7_face_list_is_exactly_the_three_rated_faces(self):
        st, d = self.s.json("/api/sim/faces")
        self.assertEqual(st, 200)
        self.assertEqual([f["face_id"] for f in d["faces"]], ["face-02", "face-05", "face-06"])
        self.assertEqual(d["count"], 3)
        self.assertEqual(d["views"], ["front", "profile"])
        for f in d["faces"]:
            # 썸네일은 정면 얼굴 입력에 라벨을 붙인 PNG
            st, ctype, b = self.s.req(f["thumb"])
            self.assertEqual((st, ctype), (200, "image/png"))
            img = np.asarray(Image.open(io.BytesIO(b)).convert("RGB"))
            front = face_input.load_face_input(f["face_id"], root=self.info["root"], view="front")["image"]
            self.assertEqual(img.shape[1], front.shape[1])
            self.assertTrue(np.array_equal(img[:front.shape[0] // 2], front[:front.shape[0] // 2]))

    def test_ac_b7_one_face_treatment_has_both_views(self):
        m = manifest.load(self.info["root"])
        rec = manifest.get(m, self.info["records"]["P-03.FLUX3K.v1.face-02"])
        st, d = self.s.json("/api/sim/faces/face-02/treatments/lip_filler")
        self.assertEqual(st, 200)
        self.assertEqual(d["label_keys"], {"original": "label.original",   # ADR 0014: 윤곽선 라벨 없음
                                           "illustration": "label.result"})
        self.assertEqual(d["view_keys"], {"front": "view.front", "profile": "view.profile"})
        got = {}
        for view in VIEWS:
            self.assertEqual(set(d["views"][view]), {"original", "illustration"})   # ADR 0014
            for kind, url in d["views"][view].items():
                self.assertEqual(url, "/api/sim/faces/face-02/treatments/lip_filler/%s/%s" % (view, kind))
                st, ctype, b = self.s.req(url)
                self.assertEqual((st, ctype), (200, "image/png"))
                file_kind = "overlay" if kind == "outline" else kind
                self.assertEqual(b, manifest.file_path(rec, file_kind, self.info["root"], view).read_bytes())
                got[(view, kind)] = b
        for kind in ("original", "illustration"):
            self.assertNotEqual(got[("front", kind)], got[("profile", kind)])

    def test_profile_outline_uses_the_plain_profile_region(self):
        # 주인 결정 (2026-11-24): 화면의 측면 윤곽선은 넓히지 않은 부위를 그린다.
        # 넓힌 부위는 방법 A 와 검사에만 쓴다 (이 테스트는 예전에 넓힌 부위를 요구했다).
        # ADR 0014: 시뮬레이터 탭은 윤곽선을 주지 않으므로, 같은 기록(face-02 코 성형에 보이던 P-06.FLUX3K)의
        # 윤곽선을 검토 모드 서버의 그림 주소에서 받는다.
        rid = self.info["records"]["P-06.FLUX3K.v1.face-02"]
        rs = Server(self.info["root"], review=True)
        try:
            st, _, b = rs.req("/api/review/images/%s/profile/outline" % rid)
        finally:
            rs.close()
        self.assertEqual(st, 200)
        img = np.asarray(Image.open(io.BytesIO(b)).convert("RGB")).astype(int)
        fi = face_input.load_face_input("face-02", root=self.info["root"], view="profile")
        vc = config.load_visible_changes()["P-06"]
        widen = config.load_settings()["profile_widen_frac_of_W"]
        plain = regions.region_mask(vc["profile_region"], fi["landmarks"], fi["image"].shape[:2], "profile")
        wide = regions.view_mask(vc, fi["landmarks"], fi["image"].shape[:2], "profile", widen)
        h = fi["image"].shape[0]
        top = img[:h]
        yellow = (top[..., 0] > 200) & (top[..., 1] > 200) & (top[..., 2] < 90)
        xs = np.nonzero(yellow)[1]
        plain_right = np.nonzero(plain)[1].max()
        wide_right = np.nonzero(wide)[1].max()
        self.assertGreater(wide_right, plain_right + 5)
        # 윤곽선의 오른쪽 끝은 넓히지 않은 부위의 오른쪽 끝이다 (넓힌 부위까지 가지 않는다)
        self.assertLessEqual(abs(int(xs.max()) - int(plain_right)), 4)
        self.assertLess(xs.max(), wide_right - 5)

    def test_ac_b7_no_method_prompt_round_seed_or_practice_in_simulator_responses(self):
        words, mids = forbidden_words(self.info)
        responses = simulator_responses(self.s, fixture.RATED + ["face-practice", "face-01"])
        s2 = Server(ROOTS["empty"]["root"])
        try:
            responses += simulator_responses(s2, fixture.RATED)
        finally:
            s2.close()
        self.assertGreater(len(responses), 60)
        for path, st, text in responses:
            doc = json.loads(text)
            for x in all_strings(doc):
                for mid in mids:
                    self.assertFalse(x == mid or x.endswith("." + mid), (path, x))
                self.assertFalse(x.startswith("method.") or x.startswith("round."), (path, x))
            for w in words:
                self.assertNotIn(w, text, (path, w))
            for k in ('"method"', '"method_name_key"', '"edit_prompt"', '"prompts"', '"seed"', '"cell"', '"round"',
                      '"version"', "tuning", "final", "practice"):
                self.assertNotIn(k, text, (path, k))

    def test_ac_b8_final_no_or_not_sure_is_no_example_and_never_served(self):
        names = self.info["records"]
        rdoc = ratings.load(path=self.info["ratings_path"])
        rid = names["P-03.FLUX3K.v1.face-06"]
        self.assertEqual(ratings.answers(rdoc, "final")[rid], "no")   # face-06 의 최종 답은 no
        self.check_no_example(self.s, "face-06", "lip_filler")
        # 같은 그림의 최종 답을 not sure 로 바꿔도 no_example
        root = copy_root("full")
        rp = paths.ratings_path(root)
        doc = json.loads(rp.read_text(encoding="utf-8"))
        doc["entries"][rid]["answer"] = "not_sure"
        rp.write_text(json.dumps(doc), encoding="utf-8")
        s = Server(root)
        try:
            self.check_no_example(s, "face-06", "lip_filler")
        finally:
            s.close()

    def check_no_example(self, s, face_id, treatment):
        by = {t["treatment"]: t for t in s.json("/api/sim/faces/%s" % face_id)[1]["treatments"]}
        t = by[treatment]
        self.assertEqual((t["state"], t["reason_key"]), ("no_example", "fit.reason.no_example"))
        for view in VIEWS:
            self.assertEqual((t["views"][view]["state"], t["views"][view]["reason_key"]),
                             ("no_example", "fit.reason.no_example"))
        st, d = s.json("/api/sim/faces/%s/treatments/%s" % (face_id, treatment))
        self.assertEqual((st, d["error"], d["state"], d["reason_key"]),
                         (404, "error.E_UNKNOWN_TREATMENT", "no_example", "fit.reason.no_example"))
        for view in VIEWS:
            for kind in ("original", "illustration"):   # ADR 0014: outline 은 어디서나 404 라 뺐다
                st, _, _ = s.req("/api/sim/faces/%s/treatments/%s/%s/%s" % (face_id, treatment, view, kind))
                self.assertEqual(st, 404)

    def test_ac_b8_does_not_fit_has_its_reason_in_both_views(self):
        by = {t["treatment"]: t for t in self.s.json("/api/sim/faces/face-02")[1]["treatments"]}
        t = by["contouring"]
        self.assertEqual((t["state"], t["state_key"], t["reason_key"]),
                         ("does_not_fit", "state.does_not_fit", "fit.reason.jaw.narrow"))
        for view in VIEWS:
            self.assertEqual(t["views"][view], {"state": "does_not_fit", "state_key": "state.does_not_fit",
                                                "reason_key": "fit.reason.jaw.narrow"})
        st, d = self.s.json("/api/sim/faces/face-02/treatments/contouring")
        self.assertEqual((st, d["state"], d["reason_key"]), (404, "does_not_fit", "fit.reason.jaw.narrow"))
        for view in VIEWS:
            self.assertEqual(self.s.req("/api/sim/faces/face-02/treatments/contouring/%s/illustration" % view)[0],
                             404)
        # 다른 얼굴에는 같은 시술이 보인다
        by5 = {t["treatment"]: t["state"] for t in self.s.json("/api/sim/faces/face-05")[1]["treatments"]}
        self.assertEqual(by5["contouring"], "available")


# ---------------- 요약: 최종 라운드만 ----------------
class SummaryFinalOnlyTest(unittest.TestCase):
    def test_summary_counts_final_only_with_yes_tried_and_tuning_face(self):
        info = ROOTS["full"]
        s = Server(info["root"], review=True)
        try:
            st, d = s.json("/api/review/summary")
        finally:
            s.close()
        self.assertEqual(st, 200)
        self.assertEqual((d["round"], d["round_key"]), ("final", "round.final"))
        self.assertEqual((d["tuning_face"], d["tuning_face_key"], d["tuning_face_note_key"], d["faces_format_key"]),
                         ("face-05", "summary.tuning_face", "summary.tuning_face_note", "summary.faces_format"))
        self.assertEqual(d["pass_line"], {"rule": "per_face_yes", "key": "summary.pass_line_per_face"})
        rows = {(r["cell"], r["version"]): r for r in d["cells"]}
        # 고정된 적 없는 셀은 빠진다 (조정 기록만 있는 P-06.FLUX2K4, P-01.FLUX2K4)
        self.assertNotIn("P-06.FLUX2K4", {c for c, _ in rows})
        self.assertNotIn("P-01.FLUX2K4", {c for c, _ in rows})
        want = {("P-03.FLUX3K", 1): ("2/2", "pass"), ("P-03.A", 1): ("1/2", "fail"),
                ("P-01.QWEN21", 1): ("3/3", "pass"), ("P-01.FLUX3K", 1): ("2/3", "fail"),
                ("P-06.FLUX3K", 1): ("3/3", "pass"), ("P-06.QWEN21", 1): ("3/3", "pass"),
                ("P-07.QWEN21", 2): ("2/2", "pass")}
        for key, (display, state) in want.items():
            self.assertEqual((rows[key]["display"], rows[key]["state"]), (display, state), key)
            self.assertTrue(rows[key]["method_name_key"].startswith("method."))
        chosen = {vc: (v["chosen"] or {}).get("method") for vc, v in d["visible_changes"].items()}
        self.assertEqual(chosen, {"P-01": "QWEN21", "P-03": "FLUX3K", "P-06": "FLUX3K", "P-07": "QWEN21",
                                  "P-08": None})

    def test_tuning_answers_never_change_the_summary(self):
        root = copy_root("full")
        rp = paths.ratings_path(root)
        doc = json.loads(rp.read_text(encoding="utf-8"))
        # 1) 조정 답만 모두 no 로 바꾼다 -> 요약은 그대로. 2) 최종 답을 모두 지우고 조정 답만 yes -> 통과 없음
        for rid, e in list(doc["entries"].items()):
            if e["round"] == "tuning":
                e["answer"] = "no"
        s = Server(root, review=True)
        try:
            same = s.json("/api/review/summary")[1]
        finally:
            s.close()
        rp.write_text(json.dumps(doc), encoding="utf-8")
        s = Server(root, review=True)
        try:
            after_tuning_change = s.json("/api/review/summary")[1]
        finally:
            s.close()
        self.assertEqual(after_tuning_change, same)
        doc["entries"] = {rid: e for rid, e in doc["entries"].items() if e["round"] == "tuning"}
        for e in doc["entries"].values():
            e["answer"] = "yes"
        rp.write_text(json.dumps(doc), encoding="utf-8")
        s = Server(root, review=True)
        try:
            only_tuning = s.json("/api/review/summary")[1]
        finally:
            s.close()
        self.assertEqual({r["state"] for r in only_tuning["cells"]}, {"incomplete"})
        self.assertEqual({r["yes"] for r in only_tuning["cells"]}, {0})
        self.assertTrue(all(v["chosen"] is None for v in only_tuning["visible_changes"].values()))


# ---------------- AC-B9: 문자열 키 ----------------
class StringKeysV2Test(unittest.TestCase):
    KEY_SUFFIX = "_key"

    def collect(self, obj, out):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and (k.endswith(self.KEY_SUFFIX) or k in ("error", "key")):
                    out.add(v)
                elif k in ("label_keys", "view_keys"):
                    out.update(v.values())
                else:
                    self.collect(v, out)
        elif isinstance(obj, list):
            for v in obj:
                self.collect(v, out)

    def test_ac_b9_every_returned_key_exists_in_ko_and_en(self):
        keys = set()
        strings = None
        for scen in ("full", "empty"):
            for review in (True, False):
                s = Server(ROOTS[scen]["root"], review=review)
                try:
                    st, strings = s.json("/api/strings")
                    for _, _, text in simulator_responses(s, fixture.RATED + ["nobody"]):
                        self.collect(json.loads(text), keys)
                    for path in ("/api/review/items?round=final", "/api/review/items?round=tuning",
                                 "/api/review/items?round=x", "/api/review/tuning", "/api/review/summary",
                                 "/api/review/images/ffffffffffffffff/profile/illustration"):
                        self.collect(s.json(path)[1], keys)
                    self.collect(s.json("/api/review/ratings", method="POST",
                                        body={"id": "x", "round": "tuning", "answer": "yes"})[1], keys)
                    self.collect(s.json("/api/sim/faces", host="evil.example")[1], keys)
                finally:
                    s.close()
        for must in ("rating.hint_views", "round.tuning", "round.final", "view.front", "view.profile",
                     "tuning.title", "tuning.empty", "tuning.no_answer", "rating.answer.yes",
                     "rating.answer.not_sure", "summary.pass_line_per_face", "summary.faces_format",
                     # ADR 0014: label.overlay 는 /api/sim 에서만 나왔으므로 필수 목록에서 뺐다 (문자열은 남아 있다)
                     "summary.tuning_face", "summary.tuning_face_note", "label.result",
                     "fit.reason.no_example", "fit.reason.jaw.narrow", "state.does_not_fit", "status.ok",
                     "error.E_BAD_REQUEST", "error.E_UNKNOWN_ILLUSTRATION", "error.E_FORBIDDEN_HOST"):
            self.assertIn(must, keys)
        for k in sorted(keys):
            for lang in ("ko", "en"):
                v = strings[lang].get(k)
                self.assertTrue(isinstance(v, (str, list)) and len(v) > 0, "%s.%s" % (lang, k))


# ---------------- AC-B10, 밖으로 나가는 호출 없음 ----------------
class LocalOnlyTest(unittest.TestCase):
    def test_ac_b10_ratings_and_view_folders_are_git_ignored(self):
        data = paths.DEFAULT_DATA_ROOT.relative_to(REPO)
        targets = [paths.DEFAULT_RATINGS_PATH.relative_to(REPO), data / "ratings.json",
                   data / "manifest.json", data / "faces" / "face-02-90.png", data / "faces" / "face-02.png"]
        for view in VIEWS:
            targets += [data / "face_inputs" / "face-02" / view / "image.png",
                        data / "face_inputs" / "face-02" / view / "landmarks.json",
                        data / "illustrations" / view / "0123456789abcdef.png",
                        data / "originals" / view / "0123456789abcdef.png",
                        data / "overlays" / view / "0123456789abcdef.png"]
        for t in targets:
            r = subprocess.run(["git", "check-ignore", "-q", str(t)], cwd=str(REPO), capture_output=True)
            self.assertEqual(r.returncode, 0, "not ignored by git: %s" % t)

    def test_backend_imports_no_http_client_and_binds_loopback(self):
        src = (SIM_DIR / "simulator" / "backend.py").read_text(encoding="utf-8")
        mods = set()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Import):
                mods |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods.add(node.module)
        for bad in ("requests", "httpx", "urllib", "urllib3", "aiohttp", "http.client", "socket"):
            self.assertFalse(any(m == bad or m.startswith(bad + ".") for m in mods), bad)
        s = Server(ROOTS["full"]["root"], review=True)
        try:
            for addr in s.addrs:
                self.assertEqual(addr[0], "127.0.0.1")
            # Host 검사는 새 경로에도 그대로
            rid = ROOTS["full"]["records"]["P-03.FLUX3K.v1.face-02"]
            for path in ("/api/review/items?round=tuning", "/api/review/tuning",
                         "/api/review/images/%s/profile/illustration" % rid,
                         "/api/sim/faces/face-02/treatments/lip_filler/profile/illustration"):   # ADR 0014
                st, _, b = s.req(path, host="evil.example")
                self.assertEqual((st, json.loads(b)), (403, {"error": "error.E_FORBIDDEN_HOST"}), path)
                self.assertEqual(s.req(path, host="localhost:%d" % s.port)[0], 200, path)
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()

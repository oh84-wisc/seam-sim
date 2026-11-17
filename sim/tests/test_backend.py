"""T10: 로컬 백엔드 (seam B, AC-B1..B9) 테스트.

모든 데이터는 simulator.fixture 가 임시 폴더에 만든 가상(FICTIONAL) 데이터다. 실제 얼굴, 샘플 얼굴, 모델,
네트워크(127.0.0.1 밖)는 쓰지 않는다. 서버는 uvicorn 을 백그라운드 스레드에서 127.0.0.1 빈 포트로 띄우고,
urllib.request 로 부른다 (이 테스트 파일에서만; 백엔드는 HTTP 클라이언트를 import 하지 않는다).
"""
import ast
import contextlib
import hashlib
import io
import json
import random
import shutil
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

import sim_support
from sim_support import FICTIONAL, SIM_DIR, make_temp_root, remove_temp_root

from simulator import backend, cells, config, fixture, manifest, paths, ratings, registry

TEMPS = []
ROOTS = {}
SNAPSHOT = {}
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # 프록시를 절대 쓰지 않는다


def repo_snapshot():
    """sim/ 의 진짜 설정 파일과 기본 평가 파일이 바뀌지 않았는지 볼 지문."""
    out = {}
    for p in sorted(SIM_DIR.glob("*.json")) + [paths.DEFAULT_RATINGS_PATH]:
        out[str(p)] = p.stat().st_mtime_ns if p.exists() else None
    return out


def new_temp():
    t = make_temp_root("sim-t10-")
    TEMPS.append(t)
    return t


def copy_root(name):
    """가상 데이터 루트 사본 (쓰기 테스트용)."""
    dst = new_temp() / "copy"
    shutil.copytree(ROOTS[name]["root"], dst)
    return dst


# ---------------- AC-B3/B4 용 가상 데이터 루트 ----------------
B3_CELLS = [("P-03.A", 1), ("P-03.B2", 1), ("P-03.QWEN21", 1), ("P-03.FLUX3K", 1), ("P-06.A", 1),
            ("P-06.FLUX3K", 1), ("P-06.B2", 1), ("P-07.A", 1), ("P-01.B2", 1), ("P-01.QWEN21", 1)]
B3_FACES = ["face-%02d" % i for i in range(1, 10)]
Y, N, NS, F, U = "yes", "no", "not_sure", "FAILED", None
# 셀 -> (얼굴마다 답, 생성 초). 시도한 얼굴: P-01 = 9, P-03 = 5, P-06 = 4, P-07 = 1
B3_PLAN = {
    "P-03.A": ([Y, Y, Y, Y, N], 10.0),            # 5 | 4 yes            -> pass
    "P-03.B2": ([Y, Y, Y, Y, NS], 5.0),           # 5 | 4 yes + 1 ns     -> pass
    "P-03.QWEN21": ([Y, Y, Y, NS, F], 5.0),       # 5 | 3 + 1 ns + 1 f   -> fail
    "P-03.FLUX3K": ([Y, Y, Y, Y, Y], 50.0),       # 5/5 (느리지만 비율이 가장 높다) -> chosen
    "P-06.A": ([Y, Y, Y, Y], 20.0),               # 4 | 4 yes            -> pass
    "P-06.FLUX3K": ([Y, Y, Y, Y], 10.0),          # 4/4, 더 빠르다         -> chosen
    "P-06.B2": ([Y, Y, Y, N], 5.0),               # 4 | 3 yes            -> fail
    "P-07.A": ([Y], 1.0),                         # 1 | 1 yes            -> pass, chosen
    "P-01.B2": ([Y, Y, Y, Y, Y, Y, Y, N, N], 5.0),  # 9 | 7 yes          -> fail
    "P-01.QWEN21": ([Y, Y, Y, Y, Y, Y, Y, Y, U], 5.0),  # 평가 전 하나 -> incomplete
}
B3_EXPECT = {  # 셀 -> (시도한 얼굴, yes, 판정)
    "P-03.A": (5, 4, "pass"), "P-03.B2": (5, 4, "pass"), "P-03.QWEN21": (5, 3, "fail"),
    "P-03.FLUX3K": (5, 5, "pass"), "P-06.A": (4, 4, "pass"), "P-06.FLUX3K": (4, 4, "pass"),
    "P-06.B2": (4, 3, "fail"), "P-07.A": (1, 1, "pass"), "P-01.B2": (9, 7, "fail"),
    "P-01.QWEN21": (9, 8, "incomplete"),
}


def build_b3_root():
    root = new_temp() / "b3"
    root.mkdir()
    (root / "FICTIONAL.txt").write_text(FICTIONAL)
    config_dir = fixture.write_config(root / "config", B3_CELLS)
    vcs = config.load_visible_changes(config.config_path("visible_changes", config_dir))
    settings = config.load_settings(config.config_path("settings", config_dir))
    faces = []
    for i, fid in enumerate(B3_FACES):
        n = i + 1
        traits = {"eyelid": "monolid", "skin": "smooth",
                  "lips": "thin" if n <= 5 else "full",
                  "nose_bridge": "low" if n <= 4 else "high",
                  "jaw": "wide" if n == 1 else "narrow"}
        faces.append(fixture.fictional_face(fid, n, traits))
    fixture.write_faces(root, faces, settings, vcs, root / "face_registry.json")
    all_cells = cells.load_cells(config.config_path("cells", config_dir))
    maker = fixture.RecordMaker(root, vcs)
    answers = {}
    for cell_id, (plan, secs) in B3_PLAN.items():
        cell = cells.current(all_cells, cell_id)
        for fid, a in zip(B3_FACES, plan):
            if a == F:
                maker.add(fid, cell, status=manifest.FAILED, reason="drift", gen_seconds=secs, with_files=False)
                continue
            rec = maker.add(fid, cell, gen_seconds=secs, with_files=False)
            if a is not None:
                answers[rec["id"]] = (a, "")
    maker.save()
    fixture.write_ratings(root, answers, settings["shuffle_seed"])
    return {"root": str(root), "config_dir": str(config_dir)}


def setUpModule():
    SNAPSHOT.update(repo_snapshot())
    for scen in fixture.SCENARIOS:
        ROOTS[scen] = fixture.build(new_temp() / scen, scen)
    ROOTS["b3"] = build_b3_root()


def tearDownModule():
    for t in TEMPS:
        remove_temp_root(t)
    after = repo_snapshot()
    if after != SNAPSHOT:
        raise AssertionError("test_backend changed files in sim/: %s" % sorted(set(after.items()) ^ set(SNAPSHOT.items())))


# ---------------- 서버 도우미 ----------------
class Server:
    """create_app + make_server(포트 0) 를 스레드에서 띄운다."""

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

    def req(self, path, method="GET", body=None, host=None, raw=None):
        data = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), data=data, method=method)
        if data is not None:
            r.add_header("Content-Type", "application/json")
        if host is not None:
            r.add_header("Host", host)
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


def load_cells_of(root_info):
    vcs = config.load_visible_changes(config.config_path("visible_changes", root_info["config_dir"]))
    ms = config.load_methods(config.config_path("methods", root_info["config_dir"]), vcs)
    return vcs, ms, cells.load_cells(config.config_path("cells", root_info["config_dir"]), vcs, ms)


def expected_blind_ids(root_info):
    """테스트가 따로 계산한 가려진 평가 대상 (manifest 순서): 평가용 + ok + 현재 버전."""
    _, _, all_cells = load_cells_of(root_info)
    cur = {(c["cell"], c["version"]) for c in cells.current_cells(all_cells).values()}
    m = manifest.load(root_info["root"])
    return [r["id"] for r in m["records"] if r["kind"] == "rated" and r["status"] == "ok"
            and (r["cell"], r["cell_version"]) in cur]


def sha(b):
    return hashlib.sha256(b).hexdigest()


# ---------------- AC-B1 ----------------
class BlindItemsTest(unittest.TestCase):
    FORBIDDEN_FIELDS = {"method", "seed", "cell", "cell_version", "version", "edit_prompt", "files", "notes",
                        "detail", "message", "method_name_key", "face_id", "shuffle_seed"}

    def test_ac_b1_blind_items_hide_method_and_follow_saved_seed(self):
        info = ROOTS["full"]
        s = Server(info["root"], review=True)
        try:
            st, d = s.json("/api/review/items")
            self.assertEqual(st, 200)
            items = d["items"]
            ids = [i["id"] for i in items]
            # 대상: 평가용 + 성공 + 현재 버전만. 실패, 연습, 옛 버전 기록은 빠진다
            expected = expected_blind_ids(info)
            self.assertEqual(sorted(ids), sorted(expected))
            names = info["records"]
            self.assertNotIn(names["P-03.A.v1.face-03"], ids)             # 실패(drift) 기록
            for k in ("practice.P-03.B2", "practice.P-01.QWEN21", "practice.P-06.B2"):
                self.assertNotIn(names[k], ids)                            # 연습 기록
            for f in fixture.RATED:
                self.assertNotIn(names["P-07.B2.v1.%s" % f], ids)        # 옛 셀 버전
            # 방법, 시드, 버전, 파일 이름이 없다
            _, methods, _ = load_cells_of(info)
            strings = config.load_strings()
            body = json.dumps(d, ensure_ascii=False)
            for i in items:
                self.assertEqual(set(i), {"id", "change_key", "images", "answer", "note", "changes"})
                self.assertFalse(self.FORBIDDEN_FIELDS & set(i))
                self.assertTrue(i["change_key"].startswith("change.P-"))
                for url in i["images"].values():
                    self.assertNotIn(".png", url)
            for k in self.FORBIDDEN_FIELDS:
                self.assertNotIn('"%s"' % k, body)
            for mid, m in methods.items():
                self.assertFalse(any(x == mid or x.endswith("." + mid) for x in all_strings(d)), mid)
                if len(mid) > 1:
                    self.assertNotIn(mid, body)
                for lang in ("ko", "en"):
                    self.assertNotIn(strings[lang][m["name_key"]], body)
            for word in (".png", "illustrations/", "originals/", "overlays/", "2101"):
                self.assertNotIn(word, body)
            # 순서: manifest 순서와 다르고, 저장된 시드로 섞은 순서와 같다
            self.assertNotEqual(ids, expected)
            seed = ratings.load(path=info["ratings_path"])["shuffle_seed"]
            want = list(expected)
            random.Random(seed).shuffle(want)
            self.assertEqual(ids, want)
            # 두 번째 요청도 같은 순서
            self.assertEqual([i["id"] for i in s.json("/api/review/items")[1]["items"]], ids)
        finally:
            s.close()
        # 다시 시작해도 같은 순서
        s2 = Server(info["root"], review=True)
        try:
            self.assertEqual([i["id"] for i in s2.json("/api/review/items")[1]["items"]], ids)
        finally:
            s2.close()

    def test_ac_b1_order_survives_restart_after_first_save_and_follows_file_seed(self):
        root = copy_root("empty")   # 평가 파일이 아직 없다
        info = dict(ROOTS["empty"], root=str(root), config_dir=str(root / "config"))
        rp = paths.ratings_path(root)
        self.assertFalse(rp.exists())
        s = Server(root, review=True)
        try:
            first = [i["id"] for i in s.json("/api/review/items")[1]["items"]]
            st, _ = s.json("/api/review/ratings", method="POST", body={"id": first[0], "answer": "yes"})
            self.assertEqual(st, 200)
        finally:
            s.close()
        self.assertTrue(rp.is_file())
        saved_seed = json.loads(rp.read_text(encoding="utf-8"))["shuffle_seed"]
        self.assertEqual(saved_seed, ratings.default_shuffle_seed(root / "config"))
        s = Server(root, review=True)
        try:
            self.assertEqual([i["id"] for i in s.json("/api/review/items")[1]["items"]], first)
        finally:
            s.close()
        # 평가 파일의 시드를 바꾸면 순서도 바뀐다 (시드는 파일에서 읽는다)
        doc = json.loads(rp.read_text(encoding="utf-8"))
        doc["shuffle_seed"] = saved_seed + 1
        rp.write_text(json.dumps(doc), encoding="utf-8")
        s = Server(root, review=True)
        try:
            other = [i["id"] for i in s.json("/api/review/items")[1]["items"]]
        finally:
            s.close()
        want = expected_blind_ids(info)
        random.Random(saved_seed + 1).shuffle(want)
        self.assertEqual(other, want)
        self.assertNotEqual(other, first)


# ---------------- AC-B2 ----------------
class SaveRatingTest(unittest.TestCase):
    def setUp(self):
        self.root = copy_root("empty")
        self.rp = paths.ratings_path(self.root)
        self.s = Server(self.root, review=True)
        self.ids = [i["id"] for i in self.s.json("/api/review/items")[1]["items"]]

    def tearDown(self):
        self.s.close()

    def post(self, body=None, raw=None):
        return self.s.json("/api/review/ratings", method="POST", body=body, raw=raw)

    def file_bytes(self):
        return self.rp.read_bytes() if self.rp.exists() else None

    def test_ac_b2_three_answers_with_notes_update_the_file(self):
        notes = {"yes": "선명함 (FICTIONAL)", "no": "밖이 바뀜", "not_sure": "잘 모르겠다"}
        for rid, (answer, note) in zip(self.ids, notes.items()):
            st, d = self.post({"id": rid, "answer": answer, "note": note})
            self.assertEqual(st, 200, d)
            self.assertEqual(d["id"], rid)
            self.assertEqual((d["entry"]["answer"], d["entry"]["note"], d["entry"]["changes"]), (answer, note, 1))
        doc = json.loads(self.rp.read_text(encoding="utf-8"))
        for rid, (answer, note) in zip(self.ids, notes.items()):
            self.assertEqual(doc["entries"][rid]["answer"], answer)
            self.assertEqual(doc["entries"][rid]["note"], note)
            self.assertEqual(doc["entries"][rid]["changes"], 1)
        # 다시 불러오면 저장된 답이 보인다
        items = {i["id"]: i for i in self.s.json("/api/review/items")[1]["items"]}
        self.assertEqual(items[self.ids[0]]["answer"], "yes")
        self.assertEqual(items[self.ids[1]]["note"], "밖이 바뀜")

    def test_ac_b2_other_answers_and_bad_requests_change_nothing(self):
        self.assertEqual(self.post({"id": self.ids[0], "answer": "yes"})[0], 200)
        before = self.file_bytes()
        names = ROOTS["empty"]["records"]
        cases = [
            ({"id": self.ids[0], "answer": "maybe"}, "error.E_BAD_ANSWER"),
            ({"id": self.ids[0], "answer": "YES"}, "error.E_BAD_ANSWER"),
            ({"id": self.ids[0], "answer": None}, "error.E_BAD_ANSWER"),
            ({"id": self.ids[0]}, "error.E_BAD_ANSWER"),
            ({"id": "ffffffffffffffff", "answer": "yes"}, "error.E_UNKNOWN_ILLUSTRATION"),
            ({"id": names["P-03.A.v1.face-03"], "answer": "yes"}, "error.E_UNKNOWN_ILLUSTRATION"),  # 실패 기록
            ({"id": names["practice.P-03.B2"], "answer": "yes"}, "error.E_UNKNOWN_ILLUSTRATION"),   # 연습 기록
            ({"id": "../manifest.json", "answer": "yes"}, "error.E_UNKNOWN_ILLUSTRATION"),
            ({"id": self.ids[0], "answer": "no", "note": 5}, "error.E_BAD_REQUEST"),
            ({"id": self.ids[0], "answer": "no", "note": "x" * 2001}, "error.E_BAD_REQUEST"),
            (["not", "an", "object"], "error.E_BAD_REQUEST"),
        ]
        for body, key in cases:
            st, d = self.post(body)
            self.assertEqual((st, d.get("error")), (400, key), body)
            self.assertEqual(self.file_bytes(), before, body)
        for raw in (b"{not json", b'{"id": "%s", "answer": "no", "note": "\\ud800"}' % self.ids[0].encode(),
                    b"\xff\xfe"):
            st, d = self.post(raw=raw)
            self.assertEqual((st, d.get("error")), (400, "error.E_BAD_REQUEST"), raw)
            self.assertEqual(self.file_bytes(), before, raw)

    def test_ac_b2_second_save_replaces_and_counts(self):
        rid = self.ids[0]
        self.post({"id": rid, "answer": "yes", "note": "first"})
        st, d = self.post({"id": rid, "answer": "no", "note": "second"})
        self.assertEqual(st, 200)
        self.assertEqual(d["entry"]["changes"], 2)
        e = json.loads(self.rp.read_text(encoding="utf-8"))["entries"][rid]
        self.assertEqual((e["answer"], e["note"], e["changes"]), ("no", "second", 2))
        self.assertEqual(len(json.loads(self.rp.read_text(encoding="utf-8"))["entries"]), 1)


# ---------------- AC-B3 / AC-B4 ----------------
class SummaryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Server(ROOTS["b3"]["root"], review=True)
        st, cls.summary = cls.s.json("/api/review/summary")
        assert st == 200, cls.summary
        st, cls.strings = cls.s.json("/api/strings")

    @classmethod
    def tearDownClass(cls):
        cls.s.close()

    def test_ac_b3_rows_match_pass_line_table(self):
        rows = {r["cell"]: r for r in self.summary["cells"]}
        self.assertEqual(self.summary["pass_line"], {"num": 4, "den": 5})
        self.assertEqual(set(rows), set(B3_EXPECT))
        for cell_id, (tried, yes, state) in B3_EXPECT.items():
            r = rows[cell_id]
            self.assertEqual((r["faces_tried"], r["yes"], r["state"]), (tried, yes, state), cell_id)
            self.assertEqual(r["proven"], state == "pass", cell_id)
            self.assertEqual(r["yes_rate"], [yes, tried])          # 얼굴 수가 비율 옆에 있다
            # 방법 id 와 이름 키 (ko, en 이름이 있다)
            self.assertEqual(r["method"], cell_id.split(".", 1)[1])
            for lang in ("ko", "en"):
                self.assertTrue(self.strings[lang][r["method_name_key"]])
        # 잘 모르겠음과 실패는 예 아님으로 센다
        q = rows["P-03.QWEN21"]
        self.assertEqual((q["not_sure"], q["failed"], q["not_yes"]), (1, 1, 2))
        self.assertEqual(rows["P-03.B2"]["not_sure"], 1)
        self.assertEqual(rows["P-01.QWEN21"]["unrated"], 1)

    def test_ac_b4_chosen_method_per_visible_change(self):
        chosen = {vc: (v["chosen"] or {}).get("method") for vc, v in self.summary["visible_changes"].items()}
        self.assertEqual(chosen, {"P-03": "FLUX3K",   # 5/5 이 4/5 보다 높다
                                  "P-06": "FLUX3K",   # 4/4 동률 -> 더 빠른 쪽
                                  "P-07": "A",        # 1/1
                                  "P-01": None,       # 통과한 셀 없음
                                  "P-08": None})      # 셀 없음
        c = self.summary["visible_changes"]["P-03"]["chosen"]
        self.assertEqual((c["yes"], c["faces_tried"], c["method_name_key"]), (5, 5, "method.FLUX3K.name"))
        self.assertEqual(sorted(self.summary["not_proven"]), ["double_eyelid", "ultherapy_thermage"])


# ---------------- AC-B5 / AC-B6 ----------------
def simulator_responses(s, face_ids):
    """시뮬레이터 경로의 모든 JSON 응답 (경로, 상태, 본문 글자)."""
    out = []
    for path in ["/api/sim/faces"]:
        st, _, b = s.req(path)
        out.append((path, st, b.decode("utf-8")))
    treatments = set()
    for fid in face_ids:
        st, _, b = s.req("/api/sim/faces/%s" % fid)
        out.append(("/api/sim/faces/%s" % fid, st, b.decode("utf-8")))
        if st == 200:
            treatments |= {t["treatment"] for t in json.loads(b)["treatments"]}
    vcs = config.load_visible_changes()
    treatments |= {v["treatment"] for v in vcs.values()}
    for fid in face_ids:
        for t in sorted(treatments):
            for path in ("/api/sim/faces/%s/treatments/%s" % (fid, t),):
                st, _, b = s.req(path)
                out.append((path, st, b.decode("utf-8")))
    return out


class SimulatorRoutesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = Server(ROOTS["full"]["root"], review=False)

    @classmethod
    def tearDownClass(cls):
        cls.s.close()

    def test_ac_b5_states_for_fixture_face(self):
        st, d = self.s.json("/api/sim/faces/face-01")
        self.assertEqual(st, 200)
        by = {t["treatment"]: t for t in d["treatments"]}
        # 선택된 방법이 있는 시술만: contouring(실패)과 ultherapy_thermage(셀 없음)는 없다
        self.assertEqual(set(by), {"double_eyelid", "lip_filler", "rhinoplasty"})
        self.assertEqual((by["lip_filler"]["state"], by["lip_filler"]["reason_key"]), ("available", None))
        self.assertEqual((by["rhinoplasty"]["state"], by["rhinoplasty"]["reason_key"]),
                         ("does_not_fit", "fit.reason.nose_bridge.high"))
        self.assertEqual((by["double_eyelid"]["state"], by["double_eyelid"]["reason_key"]),
                         ("no_example", "fit.reason.no_example"))
        for t in by.values():
            self.assertEqual(t["state_key"], "state." + t["state"])
        self.assertEqual(d["available"], 1)
        # 다른 얼굴: face-02 는 셋 다 볼 수 있다, face-05 는 입술 그림이 no 라 no_example
        by2 = {t["treatment"]: t["state"] for t in self.s.json("/api/sim/faces/face-02")[1]["treatments"]}
        self.assertEqual(by2, {"double_eyelid": "available", "lip_filler": "available", "rhinoplasty": "available"})
        by5 = {t["treatment"]: t["state"] for t in self.s.json("/api/sim/faces/face-05")[1]["treatments"]}
        self.assertEqual(by5["lip_filler"], "no_example")

    def test_ac_b5_only_yes_rated_illustrations_are_returned(self):
        info = ROOTS["full"]
        m = manifest.load(info["root"])
        answers = ratings.answers(ratings.load(path=info["ratings_path"]))
        not_yes = set()
        yes = {}
        for r in m["records"]:
            if r["status"] != "ok":
                continue
            h = sha(manifest.file_path(r, "illustration", info["root"]).read_bytes())
            if answers.get(r["id"]) == "yes" and r["kind"] == "rated":
                yes[(r["face_id"], r["cell"], r["cell_version"])] = h
            else:
                not_yes.add(h)
        served = 0
        for fid in fixture.RATED:
            for t in self.s.json("/api/sim/faces/%s" % fid)[1]["treatments"]:
                st, d = self.s.json("/api/sim/faces/%s/treatments/%s" % (fid, t["treatment"]))
                if t["state"] != "available":
                    self.assertEqual((st, d["error"]), (404, "error.E_UNKNOWN_TREATMENT"))
                    st2, _, _ = self.s.req("/api/sim/faces/%s/treatments/%s/illustration" % (fid, t["treatment"]))
                    self.assertEqual(st2, 404)
                    continue
                self.assertEqual(st, 200)
                self.assertEqual(set(d["images"]), {"original", "overlay", "illustration"})
                for kind, url in d["images"].items():
                    st3, ctype, b = self.s.req(url)
                    self.assertEqual((st3, ctype), (200, "image/png"))
                    self.assertEqual(b[:8], b"\x89PNG\r\n\x1a\n")
                    if kind == "illustration":
                        self.assertNotIn(sha(b), not_yes)
                        self.assertIn(sha(b), yes.values())
                        served += 1
        self.assertEqual(served, 1 + 3 + 3 + 3 + 2)   # face-01: 1, face-02..04: 3, face-05: 2

    def test_ac_b5_unconfirmed_trait_is_no_example(self):
        root = copy_root("full")
        reg_p = root / "face_registry.json"
        doc = json.loads(reg_p.read_text(encoding="utf-8"))
        for f in doc["faces"]:
            if f["id"] == "face-02":   # 콧대를 확인 전으로: P-06 은 3/3 으로 여전히 통과
                f["traits"]["nose_bridge"]["confirmed"] = False
        registry.save_registry(doc, reg_p)
        s = Server(root)
        try:
            by = {t["treatment"]: t for t in s.json("/api/sim/faces/face-02")[1]["treatments"]}
        finally:
            s.close()
        self.assertEqual((by["rhinoplasty"]["state"], by["rhinoplasty"]["reason_key"]),
                         ("no_example", "fit.reason.unconfirmed"))
        self.assertEqual(by["lip_filler"]["state"], "available")

    def test_ac_b5_no_proven_cell_gives_empty_list(self):
        s = Server(ROOTS["empty"]["root"])
        try:
            st, d = s.json("/api/sim/faces")
            self.assertEqual((st, d["count"]), (200, 5))
            for f in d["faces"]:
                st, fd = s.json("/api/sim/faces/%s" % f["face_id"])
                self.assertEqual((st, fd["treatments"], fd["available"]), (200, [], 0))
        finally:
            s.close()

    def test_ac_b6_no_practice_face_and_no_method_in_simulator_responses(self):
        st, d = self.s.json("/api/sim/faces")
        self.assertEqual(st, 200)
        ids = [f["face_id"] for f in d["faces"]]
        self.assertEqual(ids, fixture.RATED)
        self.assertNotIn(fixture.PRACTICE, ids)
        for path in ("/api/sim/faces/face-practice", "/api/sim/faces/face-practice/thumb",
                     "/api/sim/faces/face-practice/treatments/lip_filler",
                     "/api/sim/faces/face-practice/treatments/lip_filler/illustration"):
            st, _, b = self.s.req(path)
            self.assertEqual(st, 404, path)
            self.assertEqual(json.loads(b)["error"], "error.E_UNKNOWN_FACE")
        # 썸네일은 라벨 붙은 PNG
        st, ctype, b = self.s.req(d["faces"][0]["thumb"])
        self.assertEqual((st, ctype, b[:4]), (200, "image/png", b"\x89PNG"))
        # 모든 시뮬레이터 JSON 응답을 훑는다 (full, empty, 연습 얼굴 포함)
        _, methods, _ = load_cells_of(ROOTS["full"])
        methods_real = config.load_methods()
        strings = config.load_strings()
        names = set()
        for mid in set(methods) | set(methods_real):
            key = (methods.get(mid) or methods_real.get(mid))["name_key"]
            names |= {strings["ko"][key], strings["en"][key], key}
        responses = simulator_responses(self.s, fixture.RATED + [fixture.PRACTICE])
        s2 = Server(ROOTS["empty"]["root"])
        try:
            responses += simulator_responses(s2, fixture.RATED)
        finally:
            s2.close()
        self.assertGreater(len(responses), 30)
        for path, st, text in responses:
            doc = json.loads(text)
            for x in all_strings(doc):
                for mid in set(methods) | set(methods_real):
                    self.assertFalse(x == mid or x.endswith("." + mid), (path, x))
                self.assertFalse(x.startswith("method."), (path, x))
            for mid in set(methods) | set(methods_real):
                if len(mid) > 1:
                    self.assertNotIn(mid, text, path)
            for n in names:
                self.assertNotIn(n, text, path)
            for k in ('"method"', '"method_name_key"', '"edit_prompt"', '"seed"', '"cell"'):
                self.assertNotIn(k, text, path)


# ---------------- AC-B7 ----------------
class ReviewModeTest(unittest.TestCase):
    def test_ac_b7_review_routes_are_404_without_review_mode(self):
        root = copy_root("full")
        rp = paths.ratings_path(root)
        before = rp.read_bytes()
        rid = ROOTS["full"]["records"]["P-03.B2.v1.face-01"]
        s = Server(root, review=False)
        try:
            self.assertEqual(s.json("/api/mode")[1], {"review_mode": False})
            for path in ("/api/review/items", "/api/review/practice", "/api/review/summary",
                         "/api/review/images/%s/illustration" % rid):
                st, _, b = s.req(path)
                self.assertEqual((st, json.loads(b)["error"]), (404, "error.E_REVIEW_MODE_OFF"), path)
            st, d = s.json("/api/review/ratings", method="POST", body={"id": rid, "answer": "no"})
            self.assertEqual((st, d["error"]), (404, "error.E_REVIEW_MODE_OFF"))
            # 시뮬레이터와 문자열 경로는 켜져 있다
            self.assertEqual(s.req("/api/sim/faces")[0], 200)
            self.assertEqual(s.req("/api/strings")[0], 200)
        finally:
            s.close()
        self.assertEqual(rp.read_bytes(), before)

    def test_ac_b7_practice_items_include_method_and_edit_prompt(self):
        info = ROOTS["full"]
        s = Server(info["root"], review=True)
        try:
            st, d = s.json("/api/review/practice")
            self.assertEqual(st, 200)
            items = {i["id"]: i for i in d["items"]}
            names = info["records"]
            self.assertEqual(set(items), {names["practice.P-03.B2"], names["practice.P-01.QWEN21"],
                                          names["practice.P-06.B2"]})
            ok = items[names["practice.P-01.QWEN21"]]
            self.assertEqual((ok["method"], ok["method_name_key"], ok["face_id"]),
                             ("QWEN21", "method.QWEN21.name", fixture.PRACTICE))
            self.assertTrue(ok["edit_prompt"])
            self.assertEqual((ok["status"], ok["cell"], ok["version"]), ("ok", "P-01.QWEN21", 1))
            st, ctype, b = s.req(ok["images"]["illustration"])
            self.assertEqual((st, ctype), (200, "image/png"))
            bad = items[names["practice.P-06.B2"]]
            self.assertEqual((bad["status"], bad["reason"], bad["reason_key"], bad["images"]),
                             ("failed", "drift", "reason.drift", None))
            self.assertEqual(bad["method"], "B2")
            self.assertTrue(bad["edit_prompt"])
            # 요약에는 방법 이름 키와 선택된 방법이 있다
            st, summ = s.json("/api/review/summary")
            self.assertEqual(st, 200)
            self.assertEqual(summ["visible_changes"]["P-03"]["chosen"]["method"], "B2")
            self.assertEqual(summ["visible_changes"]["P-06"]["chosen"]["method"], "FLUX3K")
            self.assertIn("contouring", summ["not_proven"])
        finally:
            s.close()


# ---------------- AC-B8 ----------------
class HostTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.view = new_temp() / "viewer"
        cls.view.mkdir()
        (cls.view / "index.html").write_text("<!doctype html><title>FICTIONAL viewer</title>", encoding="utf-8")
        cls.s = Server(ROOTS["full"]["root"], review=True, viewer_dir=cls.view, app_dir=cls.view / "missing")

    @classmethod
    def tearDownClass(cls):
        cls.s.close()

    def test_ac_b8_non_localhost_host_is_rejected(self):
        for host in ("evil.example", "evil.example:%d" % self.s.port, "localhost.evil.example",
                     "127.0.0.1.evil.example", "0.0.0.0", "localhost:abc", "[::1]"):
            for path in ("/api/mode", "/api/sim/faces", "/api/strings", "/review/"):
                st, _, b = self.s.req(path, host=host)
                self.assertEqual((st, json.loads(b)), (403, {"error": "error.E_FORBIDDEN_HOST"}), (host, path))
        for host in ("localhost", "localhost:%d" % self.s.port, "127.0.0.1", "127.0.0.1:%d" % self.s.port,
                     "LOCALHOST"):
            self.assertEqual(self.s.req("/api/mode", host=host)[0], 200, host)

    def test_ac_b8_listens_on_127_0_0_1_only(self):
        self.assertTrue(self.s.addrs)
        for addr in self.s.addrs:
            self.assertEqual(addr[0], "127.0.0.1")
        self.assertEqual(backend.make_server(self.s.app, 0).config.host, "127.0.0.1")
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):   # --host 옵션이 없다
            backend.main(["--host", "0.0.0.0", "--port", "1"])

    def test_static_mounts_only_when_folder_exists(self):
        st, _, b = self.s.req("/review/")
        self.assertEqual(st, 200)
        self.assertIn(b"FICTIONAL viewer", b)
        self.assertEqual(self.s.req("/app/")[0], 404)


# ---------------- AC-B9 ----------------
class StringKeysTest(unittest.TestCase):
    KEY_FIELDS = ("state_key", "reason_key", "treatment_key", "change_key", "desc_key", "region_key",
                  "region_caption_key", "region_note_key", "question_key", "hint_key", "status_key",
                  "method_name_key", "name_key", "error")

    def collect(self, obj, out):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in self.KEY_FIELDS and isinstance(v, str):
                    out.add(v)
                elif k == "label_keys":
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
                    self.assertEqual(set(strings), {"ko", "en"})
                    for path, st, text in simulator_responses(s, fixture.RATED + [fixture.PRACTICE, "nobody"]):
                        self.collect(json.loads(text), keys)
                    for path in ("/api/review/items", "/api/review/practice", "/api/review/summary",
                                 "/api/review/images/ffffffffffffffff/illustration"):
                        st, _, b = s.req(path)
                        self.collect(json.loads(b), keys)
                    self.collect(s.json("/api/mode", host="evil.example")[1], keys)
                    self.collect(s.json("/api/review/ratings", method="POST", body={"id": "x", "answer": "x"})[1],
                                 keys)
                finally:
                    s.close()
        for must in ("state.available", "state.does_not_fit", "state.no_example", "fit.reason.no_example",
                     "fit.reason.nose_bridge.high", "error.E_FORBIDDEN_HOST", "error.E_REVIEW_MODE_OFF",
                     "error.E_UNKNOWN_FACE", "error.E_UNKNOWN_TREATMENT", "error.E_BAD_ANSWER",
                     "error.E_UNKNOWN_ILLUSTRATION", "rating.question", "reason.drift", "label.result"):
            self.assertIn(must, keys)
        for k in sorted(keys):
            for lang in ("ko", "en"):
                v = strings[lang].get(k)
                self.assertTrue(isinstance(v, (str, list)) and len(v) > 0, "%s.%s" % (lang, k))


# ---------------- 이미지 id, 경로, import ----------------
class ImageIdAndImportTest(unittest.TestCase):
    def test_unknown_image_ids_and_paths_are_404(self):
        info = ROOTS["full"]
        names = info["records"]
        s = Server(info["root"], review=True)
        try:
            ok_id = names["P-03.B2.v1.face-01"]
            st, ctype, b = s.req("/api/review/images/%s/illustration" % ok_id)
            self.assertEqual((st, ctype), (200, "image/png"))
            rec = manifest.get(manifest.load(info["root"]), ok_id)
            self.assertEqual(b, manifest.file_path(rec, "illustration", info["root"]).read_bytes())
            for rid in ("ffffffffffffffff", names["P-03.A.v1.face-03"], names["P-07.B2.v1.face-01"],
                        names["practice.P-06.B2"], "..", "...."):
                st, _, b = s.req("/api/review/images/%s/illustration" % rid)
                self.assertEqual((st, json.loads(b)["error"]), (404, "error.E_UNKNOWN_ILLUSTRATION"), rid)
            bad_paths = [
                "/api/review/images/%s/manifest" % ok_id,
                "/api/review/images/%s/..%%2F..%%2Fmanifest.json" % ok_id,
                "/api/review/images/..%2Fmanifest.json/illustration",
                "/api/review/images/../../manifest.json",
                "/api/review/images/%2E%2E/illustration",
                "/api/sim/faces/..%2Fface_registry.json/thumb",
                "/api/sim/faces/../face_registry.json",
                "/api/sim/faces/face-01/treatments/..%2F..%2Fmanifest.json/illustration",
                "/api/sim/faces/face-01/treatments/lip_filler/..%2F..%2F..%2Fmanifest.json",
                "/api/sim/faces/face-01/treatments/lip_filler/manifest",
                "/review/../manifest.json",
            ]
            for p in bad_paths:
                st, _, b = s.req(p)
                self.assertEqual(st, 404, p)
                self.assertNotIn(b'"records"', b, p)
                self.assertNotIn(b'"faces_folder"', b, p)
        finally:
            s.close()

    def test_backend_imports_no_http_client(self):
        src = (SIM_DIR / "simulator" / "backend.py").read_text(encoding="utf-8")
        mods = set()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Import):
                mods |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                mods.add(node.module)
        for bad in ("requests", "httpx", "urllib", "urllib3", "aiohttp", "http.client", "socket"):
            self.assertFalse(any(m == bad or m.startswith(bad + ".") for m in mods), bad)


class FixtureTest(unittest.TestCase):
    def test_fixture_is_fictional_and_layout_matches(self):
        info = ROOTS["full"]
        root = Path(info["root"])
        self.assertIn("FICTIONAL", (root / "FICTIONAL.txt").read_text(encoding="utf-8"))
        reg = registry.load_registry(root / "face_registry.json")
        for f in reg["faces"].values():
            self.assertEqual(f["status"], "approved")
            self.assertTrue(f["owner_checks"]["adult_looking"] and f["owner_checks"]["not_real_person"])
            self.assertIn("FICTIONAL", f["source"])
            self.assertEqual(f["image_sha256"], registry.sha256_of_file(root / "faces" / f["file"]))
        self.assertIsNotNone(registry.practice_face(reg))
        _, _, all_cells = load_cells_of(info)
        self.assertTrue(all(c["frozen"] for c in all_cells))
        with self.assertRaises(ValueError):   # 빈 폴더가 아니면 거절
            fixture.build(root, "full")


if __name__ == "__main__":
    unittest.main()

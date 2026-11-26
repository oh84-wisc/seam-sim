"""T5 테스트 (real faces, AC-6, AC-14): 평가의 real 라운드와 검토 화면, 요약은 final 만 센다.

- real 라운드: 같은 질문 (예 / 아니오 / 잘 모르겠음), 가려진 순서, 저장된 섞기 시드.
- real 이 없는 옛 평가 파일도 그대로 읽고, real 을 처음 평가할 때 rounds.real 이 더해진다.
- /api/review/items?round=real 은 현재 ok real 기록만, 정면만 있는 기록은 정면 한 쌍만 보낸다.
- 요약의 통과 기준과 선택된 방법은 final 만 센다: real 기록과 real 평가를 더해도 요약이 똑같다 (ADR 0017 §3).
- 검토 페이지 소스: 라운드 목록에 real 이 있고, 기록에 없는 장면 패널은 숨긴다 (빈 측면 자리 없음).

모든 데이터는 simulator.fixture 가 임시 폴더에 만든 가상(FICTIONAL) 데이터다. real 기록도 가상 얼굴 그림을
복사해 만든 가상 기록이다 (실제 사진 없음). 모델, 네트워크, 유료 API 를 쓰지 않는다.
"""
import json
import random
import shutil
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, SIM_DIR, make_temp_root, remove_temp_root

from simulator import backend, cells, config, fixture, manifest, paths, ratings, summary

VIEWER_DIR = SIM_DIR / "viewer"
TEMPS = []
BASE = {}
REAL_FACE = "real-01"   # 가상 real 얼굴 id (등록부에는 없다: 검토 경로는 기록만 본다)


def setUpModule():
    t = make_temp_root("sim-t5-")
    TEMPS.append(t)
    BASE["info"] = fixture.build(t / "full", "full")


def tearDownModule():
    for t in TEMPS:
        remove_temp_root(t)


def copy_info():
    """가상 데이터 루트 사본 (쓰기 테스트마다 새로). -> fixture.build 와 같은 모양의 dict."""
    t = make_temp_root("sim-t5-copy-")
    TEMPS.append(t)
    src = BASE["info"]
    dst = t / "full"
    shutil.copytree(src["root"], dst)
    info = dict(src)
    info.update(root=str(dst), config_dir=str(dst / "config"), registry_path=str(dst / "face_registry.json"),
                ratings_path=str(paths.ratings_path(dst)))
    return info


def all_cells_of(info):
    vcs = config.load_visible_changes(config.config_path("visible_changes", info["config_dir"]))
    ms = config.load_methods(config.config_path("methods", info["config_dir"]), vcs)
    return cells.load_cells(config.config_path("cells", info["config_dir"]), vcs, ms)


def add_real_record(info, doc, cell, *, n, status=manifest.OK, archived=False, face_id=REAL_FACE):
    """정면만 있는 가상 real 기록 하나를 doc 에 넣는다 (파일은 같은 셀의 가상 final 기록 정면 그림을 복사).

    -> 기록 dict. 실패 기록에는 파일이 없다. archived=True 면 보관된 얼굴의 기록 (현재 기록이 아니다).
    """
    root = Path(info["root"])
    rid = fixture.fixture_id("real", face_id, cell["cell"], cell["version"], n)
    files = None
    if status == manifest.OK:
        # 같은 셀의 가상 final 기록 (face-02) 의 정면 파일을 real 자리로 복사한다
        src = next(r for r in doc["records"] if r["kind"] == manifest.FINAL and r["cell"] == cell["cell"]
                   and r["cell_version"] == cell["version"] and r["status"] == manifest.OK)
        files = {}
        for kind in manifest.FILE_KINDS:
            dst = fixture._file_path(kind, manifest.FRONT, rid, root)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(manifest.file_path(src, kind, root, manifest.FRONT), dst)
            files[kind] = manifest.relative(dst, root)
    front = {"edit_prompt": cells.prompt_for(cell, manifest.FRONT), "seed": 1, "attempts": 1,
             "change_inside_mean": 12.0, "drift_outside_mean": 0.0, "gen_seconds": 5.0, "files": files,
             "notes": {"fixture": FICTIONAL}}
    ok = status == manifest.OK
    rec = manifest.make_record(
        doc, face_id=face_id, visible_change=cell["visible_change"], method=cell["method"], cell=cell["cell"],
        cell_version=cell["version"], kind=manifest.REAL, status=status,
        reason=None if ok else "drift", detail=None if ok else "front:fixture",
        message=None if ok else "front: FICTIONAL fixture failure", views={"front": front}, record_id=rid,
        face_views=("front",))
    if archived:
        rec[manifest.ARCHIVED_FACE] = "archive-fictional-1"
    doc["records"].append(rec)
    return rec


def add_real_records(info):
    """가상 real 기록 묶음을 더하고 저장한다. -> {이름: id}.

    ok1, ok2, ok3: 현재 셀 버전의 ok 기록 (평가 대상)
    failed: 실패 기록, old_version: 옛 셀 버전 (P-07.QWEN21 v1), archived: 보관된 얼굴의 기록 (모두 대상 아님)
    """
    all_cells = all_cells_of(info)
    doc = manifest.load(info["root"])
    find = lambda c, v: cells.find_version(all_cells, c, v)   # noqa: E731
    names = {
        "ok1": add_real_record(info, doc, find("P-03.FLUX3K", 1), n=1)["id"],
        "ok2": add_real_record(info, doc, find("P-01.QWEN21", 1), n=2)["id"],
        "ok3": add_real_record(info, doc, find("P-06.FLUX3K", 1), n=3)["id"],
        "failed": add_real_record(info, doc, find("P-06.QWEN21", 1), n=4, status=manifest.FAILED)["id"],
        "old_version": add_real_record(info, doc, find("P-07.QWEN21", 1), n=5)["id"],
        "archived": add_real_record(info, doc, find("P-01.FLUX3K", 1), n=6, archived=True)["id"],
    }
    manifest.save(doc, info["root"])
    return names


def client(info):
    from starlette.testclient import TestClient
    app = backend.create_app(info["root"], True, config_dir=info["config_dir"],
                             registry_path=info["registry_path"])
    # Host 검사 때문에 127.0.0.1 주소로 부른다 (진짜 네트워크는 쓰지 않는다)
    return TestClient(app, base_url="http://127.0.0.1")


# ---------------- 평가 파일: real 라운드 ----------------
class RatingsRealRoundTest(unittest.TestCase):
    def setUp(self):
        self.info = copy_info()
        self.names = add_real_records(self.info)
        self.mdoc = manifest.load(self.info["root"])
        self.path = Path(self.info["ratings_path"])
        self.settings = config.load_settings(config.config_path("settings", self.info["config_dir"]))

    def test_rounds_has_real_and_same_answers(self):
        self.assertEqual(ratings.ROUNDS, ("tuning", "final", "real"))
        self.assertEqual(ratings.REAL, manifest.REAL)
        self.assertEqual(ratings.ANSWERS, ("yes", "no", "not_sure"))

    def test_rateable_ids_real_are_current_ok_real_records(self):
        got = ratings.rateable_ids(self.mdoc, ratings.REAL)
        # 옛 셀 버전 기록도 rateable_ids 에는 든다 (현재 셀 버전 거르기는 백엔드가 한다, final 과 같다)
        self.assertEqual(got, {self.names[n] for n in ("ok1", "ok2", "ok3", "old_version")})
        self.assertNotIn(self.names["failed"], got)
        self.assertNotIn(self.names["archived"], got)
        # final, tuning 라운드에는 real 기록이 절대 없다
        for rnd in (ratings.FINAL, ratings.TUNING):
            self.assertFalse(set(self.names.values()) & ratings.rateable_ids(self.mdoc, rnd))

    def test_old_file_without_real_loads_and_real_is_added_on_first_use(self):
        before = self.path.read_bytes()
        old = json.loads(before.decode("utf-8"))
        self.assertEqual(set(old["rounds"]), {"tuning", "final"})   # 지금 주인의 파일과 같은 모양
        doc = ratings.load(path=self.path)
        self.assertNotIn("real", doc["rounds"])
        self.assertEqual(self.path.read_bytes(), before)              # 읽기만 해서는 바뀌지 않는다
        # real 시드: 아직 파일에 없으면 설정 값 (파일에는 적지 않는다)
        self.assertEqual(ratings.round_seed(doc, "real", self.settings), self.settings["shuffle_seed"])
        self.assertEqual(ratings.answers(doc, "real"), {})
        # 처음 real 평가: rounds.real 이 더해지고 그 시드가 적힌다. 다른 라운드와 답은 그대로
        e = ratings.save_rating(self.names["ok1"], "real", "yes", "FICTIONAL note", manifest_doc=self.mdoc,
                                path=self.path, settings=dict(self.settings, shuffle_seed=4242))
        self.assertEqual((e["round"], e["answer"], e["changes"]), ("real", "yes", 1))
        after = ratings.load(path=self.path)
        self.assertEqual(after["rounds"]["real"], {"shuffle_seed": 4242})
        self.assertEqual(after["rounds"]["tuning"], old["rounds"]["tuning"])
        self.assertEqual(after["rounds"]["final"], old["rounds"]["final"])
        for rid, entry in old["entries"].items():
            self.assertEqual(after["entries"][rid], entry)
        # 두 번째 real 평가는 시드를 바꾸지 않는다
        ratings.save_rating(self.names["ok2"], "real", "no", manifest_doc=self.mdoc, path=self.path,
                            settings=dict(self.settings, shuffle_seed=9999))
        self.assertEqual(ratings.load(path=self.path)["rounds"]["real"], {"shuffle_seed": 4242})

    def test_empty_doc_unchanged(self):
        # 빈 평가와 처음 만든 파일의 모양은 예전과 같다 (real 은 처음 쓸 때만 생긴다)
        self.assertEqual(ratings.empty_doc()["rounds"],
                         {"tuning": {"shuffle_seed": None}, "final": {"shuffle_seed": None}})

    def test_real_rejects_other_round_ids_and_bad_answers_without_writing(self):
        before = self.path.read_bytes()
        final_id = self.info["records"]["P-03.FLUX3K.v1.face-02"]
        bad = [(final_id, "real", "yes"), (self.names["ok1"], "final", "yes"),
               (self.names["failed"], "real", "yes"), (self.names["archived"], "real", "yes"),
               (self.names["ok1"], "real", "maybe")]
        for rid, rnd, ans in bad:
            with self.assertRaises(ratings.RatingError, msg=(rid, rnd, ans)):
                ratings.save_rating(rid, rnd, ans, manifest_doc=self.mdoc, path=self.path, settings=self.settings)
        self.assertEqual(self.path.read_bytes(), before)

    def test_validate_rejects_unknown_round_and_missing_base_round(self):
        doc = ratings.load(path=self.path)
        doc["rounds"]["practice"] = {"shuffle_seed": None}
        with self.assertRaises(ratings.RatingsFileError):
            ratings.validate_doc(doc)
        doc = ratings.load(path=self.path)
        del doc["rounds"]["final"]
        with self.assertRaises(ratings.RatingsFileError):
            ratings.validate_doc(doc)
        doc = ratings.load(path=self.path)
        doc["rounds"]["real"] = {"shuffle_seed": -1}
        with self.assertRaises(ratings.RatingsFileError):
            ratings.validate_doc(doc)


# ---------------- AC-6: 요약은 final 만 센다 ----------------
class SummaryIgnoresRealTest(unittest.TestCase):
    def test_ac6_summary_equal_with_and_without_real_entries(self):
        info = copy_info()
        settings = config.load_settings(config.config_path("settings", info["config_dir"]))

        def summ():
            return summary.summarize_from_root(info["root"], config_dir=info["config_dir"],
                                               registry_path=info["registry_path"],
                                               ratings_path=info["ratings_path"])
        before = summ()
        # real 기록과 real 평가를 더한다: 같은 평가용 얼굴 id 로 만든 real 기록도 섞는다
        names = add_real_records(info)
        doc = manifest.load(info["root"])
        cell = cells.find_version(all_cells_of(info), "P-03.A", 1)
        names["on_rated_face"] = add_real_record(info, doc, cell, n=7, face_id="face-05")["id"]
        manifest.save(doc, info["root"])
        mdoc = manifest.load(info["root"])
        for key, ans in (("ok1", "yes"), ("ok2", "yes"), ("ok3", "no"), ("on_rated_face", "yes")):
            ratings.save_rating(names[key], "real", ans, manifest_doc=mdoc, path=info["ratings_path"],
                                settings=settings)
        rdoc = ratings.load(path=info["ratings_path"])
        self.assertEqual(len(ratings.round_entries(rdoc, "real")), 4)
        after = summ()
        # 요약 전체가 똑같다: 통과 기준 숫자, 셀 줄, 선택된 방법 모두
        self.assertEqual(after, before)
        self.assertEqual(summary.chosen_methods(after), summary.chosen_methods(before))
        for row in after["cells"]:
            for f in row["faces"]:
                self.assertNotIn(f["illustration_id"], set(names.values()))

    def test_ac6_answer_map_skips_real(self):
        doc = ratings.empty_doc()
        doc["entries"] = {"a": {"round": "real", "answer": "yes"}, "b": {"round": "final", "answer": "no"}}
        self.assertEqual(summary._answer_map(doc), {"b": "no"})


# ---------------- AC-14: 검토 경로의 real 라운드 ----------------
class ReviewRealRoundTest(unittest.TestCase):
    def setUp(self):
        self.info = copy_info()
        self.names = add_real_records(self.info)
        self.c = client(self.info)

    def tearDown(self):
        self.c.close()

    def items(self):
        r = self.c.get("/api/review/items?round=real")
        self.assertEqual(r.status_code, 200)
        return r.json()

    def test_ac14_items_list_current_ok_real_in_seed_order(self):
        d = self.items()
        self.assertEqual((d["round"], d["round_key"], d["question_key"]), ("real", "round.real", "rating.question"))
        ids = [i["id"] for i in d["items"]]
        # 현재 ok real 기록 + 현재 셀 버전만 (실패, 옛 버전, 보관된 얼굴은 빠진다)
        want = [r["id"] for r in manifest.load(self.info["root"])["records"]
                if r["id"] in {self.names[n] for n in ("ok1", "ok2", "ok3")}]
        self.assertEqual(sorted(ids), sorted(want))
        # 섞기 시드: 파일에 real 이 아직 없으면 설정의 시드, manifest 순서를 그 시드로 섞은 순서
        settings = config.load_settings(config.config_path("settings", self.info["config_dir"]))
        expect = list(want)
        random.Random(settings["shuffle_seed"]).shuffle(expect)
        self.assertEqual(ids, expect)
        # final, tuning 항목에는 real 기록이 없다
        for rnd in ("final", "tuning"):
            other = {i["id"] for i in self.c.get("/api/review/items?round=" + rnd).json()["items"]}
            self.assertFalse(other & set(self.names.values()), rnd)

    def test_ac14_order_uses_saved_seed(self):
        ids = [i["id"] for i in self.items()["items"]]
        # 첫 평가로 시드가 파일에 적힌 뒤 설정이 바뀌어도 순서는 그대로
        r = self.c.post("/api/review/ratings", json={"id": ids[0], "round": "real", "answer": "not_sure"})
        self.assertEqual(r.status_code, 200)
        saved = ratings.load(path=self.info["ratings_path"])["rounds"]["real"]["shuffle_seed"]
        self.assertIsNotNone(saved)
        cfg = Path(config.config_path("settings", self.info["config_dir"]))
        s = json.loads(cfg.read_text(encoding="utf-8"))
        s["shuffle_seed"] = saved + 13
        cfg.write_text(json.dumps(s), encoding="utf-8")
        c2 = client(self.info)
        try:
            self.assertEqual([i["id"] for i in c2.get("/api/review/items?round=real").json()["items"]], ids)
        finally:
            c2.close()

    def test_ac14_front_only_item_has_only_front(self):
        d = self.items()
        m = manifest.load(self.info["root"])
        self.assertGreater(len(d["items"]), 0)
        for i in d["items"]:
            self.assertEqual(set(i["views"]), {"front"})
            self.assertEqual(set(i["views"]["front"]), {"original", "illustration"})
            rec = manifest.get(m, i["id"])
            for kind, url in i["views"]["front"].items():
                self.assertEqual(url, "/api/review/images/%s/front/%s" % (i["id"], kind))
                r = self.c.get(url)
                self.assertEqual((r.status_code, r.headers["content-type"]), (200, "image/png"))
                self.assertEqual(r.content, manifest.file_path(rec, kind, self.info["root"], "front").read_bytes())
            # 기록에 없는 측면 그림은 없다 (404)
            self.assertEqual(self.c.get("/api/review/images/%s/profile/original" % i["id"]).status_code, 404)
            # 가려진 평가: 방법, 셀, 얼굴, 종류는 보내지 않는다
            for k in ("method", "cell", "face_id", "kind", "seed"):
                self.assertNotIn(k, i)
        body = json.dumps(d)
        self.assertNotIn(REAL_FACE, body)
        # 대상이 아닌 real 기록의 그림은 볼 수 없다
        for n in ("old_version", "archived"):
            self.assertEqual(self.c.get("/api/review/images/%s/front/original" % self.names[n]).status_code, 404)

    def test_two_view_rounds_still_send_both_views(self):
        for rnd in ("final", "tuning"):
            for i in self.c.get("/api/review/items?round=" + rnd).json()["items"]:
                self.assertEqual(set(i["views"]), {"front", "profile"}, rnd)

    def test_ac14_post_real_rating_saves(self):
        ids = [i["id"] for i in self.items()["items"]]
        for k, ans in enumerate(("yes", "no", "not_sure")):
            r = self.c.post("/api/review/ratings", json={"id": ids[k], "round": "real", "answer": ans,
                                                         "note": "FICTIONAL note %d" % k})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["entry"]["round"], "real")
        doc = ratings.load(path=self.info["ratings_path"])
        self.assertEqual(ratings.answers(doc, "real"), dict(zip(ids, ("yes", "no", "not_sure"))))
        d = self.items()
        self.assertEqual(d["done"], 3)
        # 다른 라운드로, 또는 대상이 아닌 real 기록으로 저장하면 거절 (파일 그대로)
        before = Path(self.info["ratings_path"]).read_bytes()
        for body in ({"id": ids[0], "round": "final", "answer": "yes"},
                     {"id": self.names["old_version"], "round": "real", "answer": "yes"},
                     {"id": self.names["failed"], "round": "real", "answer": "yes"},
                     {"id": self.info["records"]["P-03.FLUX3K.v1.face-02"], "round": "real", "answer": "yes"}):
            r = self.c.post("/api/review/ratings", json=body)
            self.assertEqual(r.status_code, 400, body)
        self.assertEqual(Path(self.info["ratings_path"]).read_bytes(), before)

    def test_summary_route_counts_final_only(self):
        before = self.c.get("/api/review/summary").json()
        ids = [i["id"] for i in self.items()["items"]]
        for rid in ids:
            self.assertEqual(self.c.post("/api/review/ratings",
                                         json={"id": rid, "round": "real", "answer": "yes"}).status_code, 200)
        after = self.c.get("/api/review/summary").json()
        self.assertEqual(after, before)
        self.assertEqual(after["round"], "final")
        self.assertNotIn("real", json.dumps(after["visible_changes"]))


# ---------------- 검토 페이지 소스 (정적) ----------------
class ViewerRealRoundStaticTest(unittest.TestCase):
    def test_viewer_knows_real_round(self):
        js = (VIEWER_DIR / "viewer.js").read_text(encoding="utf-8")
        self.assertIn('var ROUNDS = ["tuning", "final", "real"];', js)
        # 라운드 고르기에 real 버튼이 있고, 그 이름 키가 두 언어에 있다
        review = (VIEWER_DIR / "review.html").read_text(encoding="utf-8")
        self.assertIn('id="round-real" data-round="real"', review)
        self.assertIn('data-key="round.real"', review)
        self.assertLess(review.index('id="round-final"'), review.index('id="round-real"'))
        strings = config.load_strings()
        for lang in ("ko", "en"):
            self.assertTrue(strings[lang].get("round.real"), lang)

    def test_real_round_original_never_says_ai_generated(self):
        # ADR 0017 §6: real 라운드의 원본 설명은 "AI 생성 얼굴" 이 아니라 label.real_original
        js = (VIEWER_DIR / "viewer.js").read_text(encoding="utf-8")
        review = (VIEWER_DIR / "review.html").read_text(encoding="utf-8")
        self.assertIn('return review.round === "real" ? "label.real_original" : "view.original";', js)
        self.assertIn('"label.real_original"', js[js.index("var KEYS"):js.index("];", js.index("var KEYS"))])
        # 원본 그림 alt 두 곳은 모두 originalKey() 를 쓴다 (view.original 을 바로 쓰지 않는다)
        start = js.index("function setImages(")
        body = js[start:js.index("\n}\n", start)]
        self.assertEqual(body.count("t(originalKey())"), 2)
        self.assertNotIn('t("view.original")', js)
        # 나란히 보기의 원본 설명 두 곳: id 가 있고, startReview 가 라운드에 맞는 글로 채운다
        for v in ("front", "profile"):
            self.assertIn('<figcaption id="%s-original-caption" data-key="view.original">' % v, review)
        start = js.index("function startReview(")
        body = js[start:js.index("\n}\n", start)]
        self.assertIn('el(VIEWS[c] + "-original-caption").textContent = t(originalKey());', body)
        # 제목(머리글, 탭 제목): real 라운드는 view.review_title_real, 다른 라운드는 그대로 view.review_title
        self.assertIn('<h1 id="page-title" data-key="view.review_title">', review)
        self.assertIn('if (review.round === "real") {\n    el("page-title").textContent = t("view.review_title_real");\n'
                      '    document.title = t("view.review_title_real");', body)
        self.assertIn('"view.review_title_real"', js[js.index("var KEYS"):js.index("];", js.index("var KEYS"))])
        strings = config.load_strings()
        for lang in ("ko", "en"):
            for key in ("label.real_original", "view.review_title_real"):
                self.assertIsInstance(strings[lang][key], str)
                self.assertNotIn("AI", strings[lang][key])
        self.assertEqual(strings["ko"]["view.review_title_real"], "예시 그림 평가(실제 사진)")
        self.assertEqual(strings["en"]["view.review_title_real"], "Rate illustrations (real photo)")

    def test_front_only_item_hides_missing_view_panel(self):
        js = (VIEWER_DIR / "viewer.js").read_text(encoding="utf-8")
        start = js.index("function showReviewItem(")
        body = js[start:js.index("\n}\n", start)]
        # 기록에 없는 장면은 패널을 숨긴다 (빈 측면 자리 없음)
        self.assertIn('show(el("panel-" + VIEWS[v]), !!pair);', body)
        self.assertNotIn("views[VIEWS[v]] || {}", body)


if __name__ == "__main__":
    unittest.main()

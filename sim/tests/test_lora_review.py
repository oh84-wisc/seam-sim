"""T10 (편집 LoRA): LoRA 셀의 가려진 평가와 요약.

- AC-2.9 / 이야기 37: LoRA 셀의 가려진 평가 항목(조정 라운드, 최종 라운드)에는 체크포인트, 강도, LoRA 파일 이름,
  방법 id 와 방법 이름이 JSON 어디에도 없다 (응답 전체를 글자로 바꿔 찾는다). 조정 결과 목록에도 LoRA 설정이 없다.
- 이야기 42: 요약에 P-01 / P-03 비교 블록 (FLUX2K4, FLUX2K9, FLUX2K4L, FLUX2K9L) 이 있고, 셀마다 통과한 얼굴 yes/tried.
- 이야기 43: 선택된 방법 규칙은 그대로 (같으면 빠른 셀, LoRA 셀은 더 많이 통과할 때만 이긴다).
- 이야기 44: 선택된 방법이 없으면 선택이 없다 (임시 예시 그림 규칙은 기존 테스트가 지킨다).
- 이야기 45: 고정을 놓친 LoRA 셀은 조정 결과와 함께 "고정 전" 으로 요약에 나온다.

모든 데이터는 임시 폴더에 만든 가상(FICTIONAL) 데이터다 (simulator.fixture 의 도형 얼굴, 실제 얼굴 아님).
모델, 가중치, 네트워크(127.0.0.1 밖)는 쓰지 않는다. 진짜 sim/*.json 파일에는 쓰지 않는다.
"""
import json
import unittest
from pathlib import Path

import sim_support
from sim_support import make_temp_root, remove_temp_root

from simulator import backend, cells as cells_mod, config, fixture, manifest, paths, ratings, summary

# ---------------- 가상 LoRA 데이터 루트 ----------------

# 가상 LoRA 설정 (진짜 체크포인트가 아니다; 파일도 없다)
CK_9B = {"folder": "P-01x9B", "file": "P-01x9B_000000500.safetensors"}
CK_4B = {"folder": "P-01x4B", "file": "P-01x4B_000000750.safetensors"}
CK_P03 = {"folder": "P-03x9B", "file": "P-03x9B.safetensors"}
STRENGTH_9B = 0.65
STRENGTH_P03 = 0.85
# 고정 전 P-01.FLUX2K4L 의 조정 훑기 (체크포인트, 강도, 답, 메모)
SWEEP_4B = [(CK_4B, 0.55, "no", "FICTIONAL tuning note: crease too faint."),
            (CK_4B, 1.15, "yes", "FICTIONAL tuning note: clear crease, eyes unchanged."),
            (CK_4B, 1.35, None, None)]
# 고정된 P-01.FLUX2K9L 의 조정 기록 (조정 라운드 가려진 항목 검사용)
SWEEP_9B = [(CK_9B, 0.45, "not_sure", "FICTIONAL tuning note: hard to see in profile."),
            (CK_9B, STRENGTH_9B, "yes", "FICTIONAL tuning note: good in both views.")]

# (셀, 고정 여부, LoRA 설정 또는 None)
CELLS = [
    ("P-01.FLUX2K4", True, None),
    ("P-01.FLUX2K9", True, None),
    ("P-01.FLUX2K4L", False, (CK_4B, 1.15)),     # 고정을 놓친 LoRA 셀 (조정 기록만)
    ("P-01.FLUX2K9L", True, (CK_9B, STRENGTH_9B)),
    ("P-03.FLUX2K4", False, None),               # 고정 전, 조정 기록 없음
    ("P-03.FLUX2K9", True, None),
    ("P-03.FLUX2K4L", False, (None, None)),      # LoRA 설정을 아직 정하지 않음
    ("P-03.FLUX2K9L", True, (CK_P03, STRENGTH_P03)),
]
# 최종 기록: 셀 -> {얼굴: 답}. P-01 시도한 얼굴 face-02/05/06, P-03 은 face-02/05 (face-06 은 측면 입술 범위 밖)
FINAL_PLAN = {
    "P-01.FLUX2K4": {"face-02": "yes", "face-05": "yes", "face-06": "yes"},
    "P-01.FLUX2K9": {"face-02": "yes", "face-05": "yes", "face-06": "yes"},
    "P-01.FLUX2K9L": {"face-02": "yes", "face-05": "yes", "face-06": "no"},
    "P-03.FLUX2K9": {"face-02": "yes", "face-05": "yes"},
    "P-03.FLUX2K9L": {"face-02": "yes", "face-05": "yes"},
}
# 생성 시간 (두 장면 합). P-01: LoRA 가 가장 빠르지만 3 중 2 만 통과 -> 4B 그대로가 선택된다.
# P-03: 9B 그대로와 9B + LoRA 모두 2/2 -> 빠른 LoRA 가 선택된다.
GEN = {"P-01.FLUX2K4": 30.0, "P-01.FLUX2K9": 50.0, "P-01.FLUX2K9L": 10.0, "P-01.FLUX2K4L": 25.0,
       "P-03.FLUX2K9": 60.0, "P-03.FLUX2K9L": 30.0}


def _lora_notes(ck, strength):
    return {"lora_folder": ck["folder"], "lora_file": ck["file"], "lora_strength": strength}


def _set_notes(rec, notes):
    # 러너처럼 두 장면 메모에 LoRA 설정을 적는다 (조정 훑기 결과)
    for view in manifest.VIEWS:
        rec["views"][view]["notes"] = dict(rec["views"][view].get("notes") or {}, **notes)


def build_lora_root(root, with_final_ratings=True):
    """가상 LoRA 데이터 루트를 만든다 (스크린샷용으로도 쓴다). -> {"root", "config_dir", "records"}."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    (root / "FICTIONAL.txt").write_text(fixture.FICTIONAL + "\n", encoding="utf-8")
    paths.ensure_data_dirs(root)
    lora = {c: setting for c, _, setting in CELLS}
    # write_config 는 LoRA 필드를 쓰지 않으므로 보통 셀만 맡기고, LoRA 셀은 여기서 더한다
    config_dir = fixture.write_config(root / "config", [(c, 1, frozen) for c, frozen, s in CELLS if s is None])
    cpath = config.config_path("cells", config_dir)
    doc = json.loads(Path(cpath).read_text(encoding="utf-8"))
    real = {c["cell"]: c for c in reversed(cells_mod.load_cells())}   # 진짜 cells.json 에서 읽기만 한다
    by_id = {}
    for entry in doc["cells"]:
        by_id[entry["cell"]] = entry
    for cell_id, frozen, setting in CELLS:
        if setting is None:
            continue
        base = real[cell_id]
        by_id[cell_id] = {"cell": cell_id, "visible_change": base["visible_change"], "method": base["method"],
                          "version": 1, "edit_prompt": base["edit_prompt"], "prompt_source": "FICTIONAL fixture",
                          "profile_edit_prompt": base.get("profile_edit_prompt"),
                          "profile_prompt_source": "FICTIONAL fixture", "dropped": False,
                          "frozen": frozen, "frozen_at": fixture.FROZEN_AT if frozen else None,
                          "lora_checkpoint": dict(setting[0]) if setting[0] else None,
                          "lora_strength": setting[1]}
    doc["cells"] = [by_id[c] for c, _, _ in CELLS]   # CELLS 순서 (선택 규칙의 마지막 비교에 쓰인다)
    cells_mod.save_doc(doc, cpath)

    vcs = config.load_visible_changes(config.config_path("visible_changes", config_dir))
    settings = config.load_settings(config.config_path("settings", config_dir))
    faces = [fixture.fictional_face(fid, i + 1, fixture.TRAITS[fid]) for i, fid in enumerate(fixture.RATED)]
    fixture.write_faces(root, faces, settings, vcs, root / "face_registry.json",
                        profile_lips_scale=fixture.PROFILE_LIPS_SCALE)
    all_cells = cells_mod.load_cells(cpath)
    maker = fixture.RecordMaker(root, vcs, settings=settings)
    answers, names = {}, {}
    # 최종 기록 (LoRA 셀이면 고정된 설정을 메모에 적는다)
    for cell_id, plan in FINAL_PLAN.items():
        cell = cells_mod.find_version(all_cells, cell_id, 1)
        for i, (fid, answer) in enumerate(plan.items()):
            rec = maker.add(fid, cell, gen_seconds=GEN[cell_id], n=i)
            if lora.get(cell_id):
                _set_notes(rec, _lora_notes(*lora[cell_id]))
            if with_final_ratings:
                answers[rec["id"]] = (ratings.FINAL, answer, "FICTIONAL note" if answer != "yes" else "")
            names["final.%s.%s" % (cell_id, fid)] = rec["id"]
    # 조정 기록 (조정 얼굴에서만): 고정 전 4B LoRA 훑기 + 고정된 9B LoRA 훑기
    tuning_face = settings["tuning_face"]
    for cell_id, sweep in (("P-01.FLUX2K4L", SWEEP_4B), ("P-01.FLUX2K9L", SWEEP_9B)):
        cell = cells_mod.find_version(all_cells, cell_id, 1)
        for i, (ck, strength, answer, note) in enumerate(sweep):
            rec = maker.add(tuning_face, cell, kind=manifest.TUNING, gen_seconds=GEN[cell_id], n=i)
            _set_notes(rec, _lora_notes(ck, strength))
            if answer is not None:
                answers[rec["id"]] = (ratings.TUNING, answer, note)
            names["tuning.%s.%s" % (cell_id, strength)] = rec["id"]
    maker.save()
    fixture.write_ratings(root, answers, settings["shuffle_seed"], paths.ratings_path(root))
    return {"root": str(root), "config_dir": str(config_dir), "records": names}


# ---------------- 도우미 ----------------

TEMPS = []
INFO = {}


def setUpModule():
    t = make_temp_root("sim-t10-lora-")
    TEMPS.append(t)
    INFO["full"] = build_lora_root(t / "full")
    INFO["unrated"] = build_lora_root(t / "unrated", with_final_ratings=False)


def tearDownModule():
    for t in TEMPS:
        remove_temp_root(t)


def client(info, review=True):
    from starlette.testclient import TestClient
    app = backend.create_app(info["root"], review, config_dir=info["config_dir"],
                             registry_path=str(Path(info["root"]) / "face_registry.json"))
    # Host 검사 때문에 127.0.0.1 주소로 부른다 (진짜 네트워크는 쓰지 않는다)
    return TestClient(app, base_url="http://127.0.0.1")


def forbidden_words():
    """가려진 응답에 나오면 안 되는 글자: LoRA 폴더, 파일, 강도, 방법 id, 방법 이름(ko/en, 키)."""
    words = set()
    for ck in (CK_9B, CK_4B, CK_P03):
        words |= {ck["folder"], ck["file"], ck["file"].rsplit(".", 1)[0]}
    for s in [STRENGTH_9B, STRENGTH_P03] + [x[1] for x in SWEEP_4B + SWEEP_9B]:
        words.add(repr(float(s)))
    strings = config.load_strings()
    for mid, m in config.load_methods().items():
        words |= {m["name_key"], strings["ko"][m["name_key"]], strings["en"][m["name_key"]]}
        if len(mid) > 1:   # 한 글자 id (방법 "A") 는 글자 검사에서 뺀다 (test_backend_v2 와 같다)
            words.add(mid)
    return words


# 이 글자들은 어떤 모양으로도 가려진 응답에 나오면 안 된다 (작은 글자로 바꿔 찾는다)
FORBIDDEN_LOWER = ("lora", "safetensors", "strength", "checkpoint", "flux", "klein", "method", "notes",
                   "seed", "cell", "version", "prompt")


class BlindLoraItemsTest(unittest.TestCase):
    """AC-2.9: LoRA 셀의 가려진 항목에는 설정 이름이 하나도 없다."""

    @classmethod
    def setUpClass(cls):
        cls.c = client(INFO["full"])
        cls.mdoc = manifest.load(INFO["full"]["root"])

    def _items(self, rnd):
        r = self.c.get("/api/review/items?round=" + rnd)
        self.assertEqual(r.status_code, 200)
        return r.json(), r.text

    def test_lora_items_are_present(self):
        # 검사가 의미 있으려면 LoRA 셀의 기록이 실제로 항목에 들어 있어야 한다
        for rnd, cell_ids in (("tuning", {"P-01.FLUX2K4L", "P-01.FLUX2K9L"}),
                              ("final", {"P-01.FLUX2K9L", "P-03.FLUX2K9L"})):
            d, _ = self._items(rnd)
            got = {manifest.get(self.mdoc, i["id"])["cell"] for i in d["items"]}
            self.assertTrue(cell_ids <= got, (rnd, got))
            # 그 기록에는 LoRA 설정 메모가 정말 있다 (빠지는 것은 응답에서다)
            for i in d["items"]:
                rec = manifest.get(self.mdoc, i["id"])
                if rec["method"].endswith("L"):
                    self.assertIn("lora_file", rec["views"]["front"]["notes"])

    def test_ac_2_9_no_setting_anywhere_in_items(self):
        words = forbidden_words()
        for rnd in ("tuning", "final"):
            d, text = self._items(rnd)
            body = json.dumps(d, ensure_ascii=False)
            for w in words:
                self.assertNotIn(w, body, (rnd, w))
                self.assertNotIn(w, text, (rnd, w))
            low = body.lower()
            for w in FORBIDDEN_LOWER:
                self.assertNotIn(w, low, (rnd, w))
            for i in d["items"]:
                self.assertEqual(set(i), {"id", "change_key", "desc_key", "views", "answer", "note", "changes"})

    def test_image_links_hide_settings(self):
        # 이미지 주소에도 설정이 없고, 주소는 그대로 그림을 준다 (라벨 붙은 기록 파일)
        d, _ = self._items("tuning")
        for i in d["items"]:
            for view in ("front", "profile"):
                for url in i["views"][view].values():
                    for w in FORBIDDEN_LOWER:
                        self.assertNotIn(w, url.lower())
                    r = self.c.get(url)
                    self.assertEqual((r.status_code, r.headers["content-type"]), (200, "image/png"))

    def test_tuning_list_has_no_lora_setting(self):
        # 조정 결과 목록 (검토 모드): 기록 메모의 LoRA 설정은 빠진다
        r = self.c.get("/api/review/tuning")
        self.assertEqual(r.status_code, 200)
        body = r.text
        for w in ("lora_folder", "lora_file", "lora_strength", "notes", "safetensors"):
            self.assertNotIn(w, body)
        for ck in (CK_9B, CK_4B):
            self.assertNotIn(ck["folder"], body)
            self.assertNotIn(ck["file"], body)

    def test_rating_a_lora_item_keeps_it_blind(self):
        # LoRA 항목에 답해도 응답에는 설정이 없다
        info = {"root": str(Path(TEMPS[0]) / "rate-copy")}
        import shutil
        shutil.copytree(INFO["full"]["root"], info["root"])
        info["config_dir"] = str(Path(info["root"]) / "config")
        c = client(info)
        d = c.get("/api/review/items?round=tuning").json()
        item = d["items"][0]
        r = c.post("/api/review/ratings", json={"id": item["id"], "round": "tuning", "answer": "yes",
                                                "note": "FICTIONAL"})
        self.assertEqual(r.status_code, 200)
        low = r.text.lower()
        for w in ("lora", "safetensors", "strength", "flux"):
            self.assertNotIn(w, low)


class LoraComparisonTest(unittest.TestCase):
    """이야기 42, 43, 45: 요약의 P-01 / P-03 비교 블록."""

    @classmethod
    def setUpClass(cls):
        cls.summ = summary.summarize_from_root(INFO["full"]["root"], config_dir=INFO["full"]["config_dir"],
                                               registry_path=str(Path(INFO["full"]["root"]) / "face_registry.json"),
                                               skip_never_frozen=True)
        cls.block = cls.summ["lora_comparison"]
        cls.rows = {(r["visible_change"], r["method"]): r for r in cls.block["rows"]}

    def test_story_42_four_methods_for_p01_and_p03(self):
        self.assertEqual(self.block["title_key"], "summary.lora_comparison")
        self.assertEqual(self.block["not_frozen_key"], "summary.not_frozen")
        self.assertEqual(self.block["visible_changes"], ["P-01", "P-03"])
        self.assertEqual(self.block["methods"], ["FLUX2K4", "FLUX2K9", "FLUX2K4L", "FLUX2K9L"])
        self.assertEqual([(r["visible_change"], r["method"]) for r in self.block["rows"]],
                         [(vc, m) for vc in ("P-01", "P-03") for m in ("FLUX2K4", "FLUX2K9", "FLUX2K4L", "FLUX2K9L")])
        # 방법 이름은 strings 키로 (화면 글자는 strings.json 에만)
        strings = config.load_strings()
        for r in self.block["rows"]:
            self.assertEqual(r["method_name_key"], "method.%s.name" % r["method"])
            self.assertIn(r["method_name_key"], strings["ko"])
            self.assertIn(r["method_name_key"], strings["en"])
            self.assertEqual(r["edit_lora"], r["method"].endswith("L"))
        # 통과한 얼굴 yes/tried (최종 라운드만)
        expect = {("P-01", "FLUX2K4"): (3, 3, "pass"), ("P-01", "FLUX2K9"): (3, 3, "pass"),
                  ("P-01", "FLUX2K9L"): (2, 3, "fail"), ("P-03", "FLUX2K9"): (2, 2, "pass"),
                  ("P-03", "FLUX2K9L"): (2, 2, "pass")}
        for key, (yes, tried, state) in expect.items():
            r = self.rows[key]
            self.assertEqual((r["yes"], r["tried"], r["display"], r["state"], r["frozen_state"]),
                             (yes, tried, "%d/%d" % (yes, tried), state, "frozen"), key)

    def test_frozen_setting_only_for_frozen_lora_cells(self):
        self.assertEqual(self.rows[("P-01", "FLUX2K9L")]["lora_setting"],
                         {"folder": CK_9B["folder"], "file": CK_9B["file"], "strength": STRENGTH_9B})
        self.assertEqual(self.rows[("P-03", "FLUX2K9L")]["lora_setting"],
                         {"folder": CK_P03["folder"], "file": CK_P03["file"], "strength": STRENGTH_P03})
        for key in (("P-01", "FLUX2K4"), ("P-01", "FLUX2K9"), ("P-01", "FLUX2K4L"), ("P-03", "FLUX2K4L"),
                    ("P-03", "FLUX2K4"), ("P-03", "FLUX2K9")):
            self.assertIsNone(self.rows[key]["lora_setting"], key)

    def test_story_43_chosen_rule_unchanged(self):
        chosen = summary.chosen_methods(self.summ)
        # P-01: LoRA 가 가장 빠르지만 3 중 2 -> 통과 못 함. 같은 3/3 중 빠른 4B 그대로가 선택
        self.assertEqual(chosen["P-01"], "FLUX2K4")
        # P-03: 9B 그대로와 9B + LoRA 모두 2/2 -> 빠른 LoRA 가 선택
        self.assertEqual(chosen["P-03"], "FLUX2K9L")
        self.assertTrue(self.rows[("P-01", "FLUX2K4")]["chosen"])
        self.assertTrue(self.rows[("P-03", "FLUX2K9L")]["chosen"])
        self.assertEqual(sum(1 for r in self.block["rows"] if r["chosen"]), 2)

    def test_story_43_pick_chosen_rows(self):
        # 같으면 빠른 쪽, LoRA 는 통과한 얼굴이 더 많을 때만 이긴다 (통과 기준: 모든 얼굴 예)
        as_is = {"cell": "P-01.FLUX2K9", "yes": 3, "faces_tried": 3, "mean_gen_seconds": 40.0}
        lora_fast = {"cell": "P-01.FLUX2K9L", "yes": 3, "faces_tried": 3, "mean_gen_seconds": 20.0}
        lora_slow = {"cell": "P-01.FLUX2K9L", "yes": 3, "faces_tried": 3, "mean_gen_seconds": 60.0}
        lora_less = {"cell": "P-01.FLUX2K9L", "yes": 2, "faces_tried": 3, "mean_gen_seconds": 5.0}
        self.assertIs(summary.pick_chosen([as_is, lora_fast]), lora_fast)
        self.assertIs(summary.pick_chosen([as_is, lora_slow]), as_is)
        self.assertIs(summary.pick_chosen([as_is, lora_less]), as_is)
        # 시간까지 같으면 먼저 나온 셀
        same = dict(lora_fast, mean_gen_seconds=40.0)
        self.assertIs(summary.pick_chosen([as_is, same]), as_is)

    def test_story_45_unfrozen_lora_cell_shows_tuning_results(self):
        r = self.rows[("P-01", "FLUX2K4L")]
        self.assertEqual((r["frozen"], r["frozen_state"], r["not_frozen_key"]),
                         (False, "not_frozen", "summary.not_frozen"))
        self.assertEqual(r["cell"], "P-01.FLUX2K4L")
        got = [(x["lora_folder"], x["lora_file"], x["lora_strength"], x["answer"], x["answer_key"], x["note"])
               for x in r["tuning"]]
        want = [(ck["folder"], ck["file"], s, a, ("rating.answer." + a) if a else "tuning.no_answer", n or "")
                for ck, s, a, n in SWEEP_4B]
        self.assertEqual(got, want)
        for x in r["tuning"]:
            self.assertEqual((x["status"], x["face_id"], x["version"]), ("ok", "face-05", 1))
        # 요약 표(고정된 셀만)에는 여전히 나오지 않는다
        self.assertNotIn("P-01.FLUX2K4L", {c["cell"] for c in self.summ["cells"]})

    def test_story_37_summary_does_not_link_items_to_settings(self):
        # 평가 중에 요약을 열어도 가려진 항목 id 와 LoRA 설정을 이을 수 없다: 비교 블록에는 조정 기록 id 도,
        # 조정 라운드 항목 id 도, 이미지 주소도 없다
        block_text = json.dumps(self.block, ensure_ascii=False)
        tuning_ids = [v for k, v in INFO["full"]["records"].items() if k.startswith("tuning.")]
        self.assertEqual(len(tuning_ids), len(SWEEP_4B) + len(SWEEP_9B))
        items = client(INFO["full"]).get("/api/review/items?round=tuning").json()["items"]
        self.assertTrue(items)
        for rid in tuning_ids + [i["id"] for i in items]:
            self.assertNotIn(rid, block_text)
        self.assertNotIn("/api/review/images", block_text)
        for r in self.block["rows"]:
            for x in r["tuning"]:
                self.assertNotIn("id", x)
                self.assertNotIn("item_id", x)
                self.assertNotIn("illustration_id", x)

    def test_newest_frozen_version_by_number_and_dropped_skipped(self):
        # 목록 순서와 상관없이 버전 번호가 가장 큰 고정 버전을 고르고, 버린 버전은 뺀다
        vcs = config.load_visible_changes(config.config_path("visible_changes", INFO["full"]["config_dir"]))
        methods = config.load_methods(config.config_path("methods", INFO["full"]["config_dir"]), vcs)

        def entry(v, frozen, dropped=False):
            return {"cell": "P-01.FLUX2K9", "visible_change": "P-01", "method": "FLUX2K9", "version": v,
                    "frozen": frozen, "dropped": dropped}

        rows = [{"cell": "P-01.FLUX2K9", "version": v, "yes": v, "tried": 3, "faces_tried": 3,
                 "display": "%d/3" % v, "state": "fail", "proven": False} for v in (1, 2, 3)]
        # 버전 2 가 목록 끝에 있어도 버전 3 (고정됨) 을 고른다
        cells_list = [entry(1, True), entry(3, True), entry(2, True)]
        block = summary.lora_comparison(rows, cells_list, methods, vcs, [], None, {})
        r = [x for x in block["rows"] if x["method"] == "FLUX2K9" and x["visible_change"] == "P-01"][0]
        self.assertEqual((r["version"], r["frozen_state"], r["display"]), (3, "frozen", "3/3"))
        # 고정된 버전 3 을 버렸으면 (가상의 경우) 버전 2 를 고른다
        cells_list = [entry(1, True), entry(2, True), entry(3, True, dropped=True)]
        block = summary.lora_comparison(rows, cells_list, methods, vcs, [], None, {})
        r = [x for x in block["rows"] if x["method"] == "FLUX2K9" and x["visible_change"] == "P-01"][0]
        self.assertEqual(r["version"], 2)
        # 버린 버전 하나뿐이면 셀이 없는 것과 같다
        block = summary.lora_comparison(rows, [entry(1, False, dropped=True)], methods, vcs, [], None, {})
        r = [x for x in block["rows"] if x["method"] == "FLUX2K9" and x["visible_change"] == "P-01"][0]
        self.assertEqual((r["cell"], r["frozen_state"]), (None, "no_cell"))

    def test_unfrozen_rows_without_records(self):
        for key in (("P-03", "FLUX2K4"), ("P-03", "FLUX2K4L")):
            r = self.rows[key]
            self.assertEqual((r["frozen_state"], r["tuning"], r["chosen"]), ("not_frozen", [], False), key)
        # 고정된 셀에는 조정 목록이 없다 (최종 결과와 설정을 보여 준다)
        self.assertEqual(self.rows[("P-01", "FLUX2K9L")]["tuning"], [])

    def test_missing_cell_row(self):
        # 셀이 없는 방법도 줄은 나온다 (no_cell)
        vcs = config.load_visible_changes(config.config_path("visible_changes", INFO["full"]["config_dir"]))
        methods = config.load_methods(config.config_path("methods", INFO["full"]["config_dir"]), vcs)
        block = summary.lora_comparison([], [], methods, vcs, [], None, {})
        self.assertEqual(len(block["rows"]), 8)
        for r in block["rows"]:
            self.assertEqual((r["cell"], r["frozen_state"], r["display"]), (None, "no_cell", None))

    def test_story_44_no_chosen_without_final_ratings(self):
        # 최종 평가가 없으면 P-01 / P-03 모두 선택된 방법이 없다 -> 임시 예시 그림이 남는다 (ADR 0011)
        info = INFO["unrated"]
        s = summary.summarize_from_root(info["root"], config_dir=info["config_dir"],
                                        registry_path=str(Path(info["root"]) / "face_registry.json"))
        chosen = summary.chosen_methods(s)
        self.assertIsNone(chosen["P-01"])
        self.assertIsNone(chosen["P-03"])
        self.assertFalse(any(r["chosen"] for r in s["lora_comparison"]["rows"]))

    def test_backend_summary_route_has_block(self):
        r = client(INFO["full"]).get("/api/review/summary")
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertEqual(len(d["lora_comparison"]["rows"]), 8)
        self.assertEqual(d["round"], "final")


class ViewerSourceTest(unittest.TestCase):
    """요약 화면이 비교 블록을 그리고, 글자는 strings 키로만 쓴다."""

    def test_summary_page_renders_block(self):
        vdir = sim_support.SIM_DIR / "viewer"
        html = (vdir / "summary.html").read_text(encoding="utf-8")
        js = (vdir / "viewer.js").read_text(encoding="utf-8")
        self.assertIn('id="lora-comparison"', html)
        self.assertIn('id="lora-body"', html)
        self.assertIn('data-key="summary.lora_comparison"', html)
        for part in ('"summary.not_frozen"', "lora_comparison", "lora_setting", "frozen_state"):
            self.assertIn(part, js)
        # 리뷰 페이지 코드에는 LoRA 설정이 없다
        start = js.index("// ---------- review page")
        end = js.index("// ---------- tuning results page")
        for w in ("lora", "strength", "checkpoint"):
            self.assertNotIn(w, js[start:end].lower())

    def test_error_params_are_applied(self):
        js = (sim_support.SIM_DIR / "viewer" / "viewer.js").read_text(encoding="utf-8")
        self.assertIn("body.params", js)


if __name__ == "__main__":
    unittest.main()

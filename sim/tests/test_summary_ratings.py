"""T9 테스트: 평가 파일(ratings), 요약(summary), 통과 기준(pass line), 선택된 방법(chosen method).

모든 등록부, 기록, 평가, 이미지, 랜드마크는 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
모델을 읽지 않고 네트워크도 쓰지 않는다. 파일은 임시 폴더에만 쓴다 (진짜 sim/results/ 는 건드리지 않는다).
"""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, REPO_ROOT, SIM_DIR, copy_config_dir, stub_landmarks, synthetic_image

from PIL import Image

from simulator import config, face_input, fit, paths, ratings, regions, registry, summary

VCS = config.load_visible_changes()
METHODS = config.load_methods(visible_changes=VCS)
SETTINGS = config.load_settings()
SEED = 12345


# ---------------- 가상 데이터 만들기 ----------------

def fictional_face(fid, n, role="rated", status="approved", confirmed=True, **values):
    """가상 얼굴 항목. 기본 특징은 다섯 시술 모두 맞는 값 (확인됨)."""
    base = {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"}
    base.update(values)
    approved = status == "approved"
    return {"id": fid, "file": fid + ".png", "role": role, "source": "FICTIONAL test", "generated_on": None,
            "face_prompt": FICTIONAL, "follow_ups": [], "image_sha256": "%064x" % n,
            "owner_checks": {"adult_looking": approved or None, "not_real_person": approved or None},
            "status": status, "note": "",
            "traits": {t: {"value": v, "confirmed": confirmed} for t, v in base.items()}}


def make_registry(faces):
    return registry.validate_registry({"faces_folder": "sim/data/faces", "faces": faces})


def cell(cell_id, version=1, frozen=True):
    """가상 셀 항목 (요약은 cell, version, visible_change, method, frozen 만 본다)."""
    vc, method = cell_id.split(".")
    return {"cell": cell_id, "visible_change": vc, "method": method, "version": version,
            "edit_prompt": None if method == "A" else FICTIONAL, "prompt_source": FICTIONAL,
            "frozen": frozen, "frozen_at": "2026-11-17" if frozen else None}


class Scene:
    """한 장면: 가상 얼굴 n 개 (모두 맞음, 얼굴 입력 있음, 부위 범위 안) + 기록 + 평가."""

    def __init__(self, n, cells, extra_faces=()):
        self.faces = [fictional_face("face-%02d" % (i + 1), i + 1) for i in range(n)] + list(extra_faces)
        self.reg = make_registry(self.faces)
        self.cells = cells
        self.records = []
        self.answers = {}
        self.face_inputs = {f["id"]: True for f in self.faces}
        self.region_status = {f["id"]: {vc: regions.OK for vc in VCS} for f in self.faces}

    def record(self, face_id, cell_id, version=1, status="ok", kind="rated", gen_seconds=10.0, answer=None):
        """기록 하나 (+ 답). answer None 이면 평가 전."""
        vc, method = cell_id.split(".")
        rid = "%016x" % (len(self.records) + 1)
        self.records.append({"id": rid, "face_id": face_id, "visible_change": vc, "method": method,
                             "cell": cell_id, "cell_version": version, "kind": kind, "status": status,
                             "reason": None if status == "ok" else "drift", "gen_seconds": gen_seconds,
                             "notes": {"fictional": FICTIONAL}})
        if answer is not None:
            self.answers[rid] = answer
        return rid

    def outcomes(self, cell_id, outcomes, version=1, gen_seconds=10.0):
        """얼굴 순서대로 결과 목록: "yes" | "no" | "not_sure" | "unrated" | "failed" | "missing"."""
        for i, o in enumerate(outcomes):
            fid = self.faces[i]["id"]
            if o == "missing":
                continue
            if o == "failed":
                self.record(fid, cell_id, version, status="failed", gen_seconds=gen_seconds)
            else:
                self.record(fid, cell_id, version, gen_seconds=gen_seconds,
                            answer=None if o == "unrated" else o)

    def summarize(self):
        return summary.summarize(registry_doc=self.reg, visible_changes=VCS, methods=METHODS, cells=self.cells,
                                 records={"format_version": 1, "records": self.records},
                                 ratings_doc=self.answers, face_inputs=self.face_inputs,
                                 region_status=self.region_status)


def row_of(s, cell_id, version=1):
    for r in s["cells"]:
        if r["cell"] == cell_id and r["version"] == version:
            return r
    raise KeyError(cell_id)


# ================= AC-B3: 통과 기준 표 (모듈 수준) =================
# (시도한 얼굴, 결과 목록, 통과?)  not sure 와 failed 는 "예 아님"이다.
AC_B3 = [
    (5, ["yes"] * 4 + ["no"], True),
    (4, ["yes"] * 4, True),
    (1, ["yes"], True),
    (9, ["yes"] * 7 + ["no"] * 2, False),
    (5, ["yes"] * 4 + ["not_sure"], True),
    (5, ["yes"] * 3 + ["not_sure", "failed"], False),
    (4, ["yes"] * 3 + ["no"], False),
]


class TestPassLine(unittest.TestCase):
    def test_ac_b3_table(self):
        for tried, outcomes, proven in AC_B3:
            with self.subTest(tried=tried, outcomes=outcomes):
                sc = Scene(tried, [cell("P-01.B2")])
                sc.outcomes("P-01.B2", outcomes)
                r = row_of(sc.summarize(), "P-01.B2")
                yes = outcomes.count("yes")
                self.assertEqual(r["faces_tried"], tried)
                self.assertEqual(r["yes"], yes)
                self.assertEqual(r["yes_rate"], [yes, tried])          # 얼굴 수가 언제나 비율 옆에 있다
                self.assertEqual(r["proven"], proven)
                self.assertEqual(r["state"], summary.PASS if proven else summary.FAIL)
                self.assertEqual(r["method"], "B2")
                self.assertEqual(r["method_name_key"], "method.B2.name")
                self.assertEqual(summary.meets_pass_line(yes, tried), proven)

    def test_pass_line_is_exact_integer(self):
        # 정확히 80% 는 통과, 바로 아래는 통과 못 함. 0 얼굴은 통과 아님.
        self.assertTrue(summary.meets_pass_line(4, 5))
        self.assertTrue(summary.meets_pass_line(8, 10))
        self.assertFalse(summary.meets_pass_line(79, 99))
        self.assertTrue(summary.meets_pass_line(80, 100))
        self.assertFalse(summary.meets_pass_line(0, 0))
        self.assertEqual(summary.rate_pct(4, 5), 80)
        self.assertEqual(summary.rate_pct(7, 9), 78)
        self.assertIsNone(summary.rate_pct(0, 0))

    def test_unrated_gives_incomplete(self):
        # 이미 80% 를 넘었어도, 평가 전 그림이 있으면 incomplete (실패도 통과도 아님)
        sc = Scene(5, [cell("P-01.B2")])
        sc.outcomes("P-01.B2", ["yes"] * 4 + ["unrated"])
        r = row_of(sc.summarize(), "P-01.B2")
        self.assertEqual((r["state"], r["proven"], r["unrated"], r["yes_rate"]),
                         (summary.INCOMPLETE, False, 1, [4, 5]))
        # 다 "예"가 돼도 80% 가 안 되는 경우도 incomplete (단순한 규칙: 평가 전이 있으면 incomplete)
        sc = Scene(5, [cell("P-01.B2")])
        sc.outcomes("P-01.B2", ["no", "no", "yes", "yes", "unrated"])
        self.assertEqual(row_of(sc.summarize(), "P-01.B2")["state"], summary.INCOMPLETE)

    def test_missing_record_and_no_faces_give_incomplete(self):
        sc = Scene(3, [cell("P-01.B2")])
        sc.outcomes("P-01.B2", ["yes", "yes", "missing"])
        r = row_of(sc.summarize(), "P-01.B2")
        self.assertEqual((r["missing"], r["state"], r["proven"]), (1, summary.INCOMPLETE, False))
        sc = Scene(0, [cell("P-01.B2")], extra_faces=[fictional_face("face-x", 99, status="rejected")])
        r = row_of(sc.summarize(), "P-01.B2")
        self.assertEqual((r["faces_tried"], r["state"], r["pct"]), (0, summary.INCOMPLETE, None))

    def test_not_sure_is_own_count_and_not_yes(self):
        sc = Scene(5, [cell("P-01.B2")])
        sc.outcomes("P-01.B2", ["yes", "yes", "not_sure", "not_sure", "failed"])
        r = row_of(sc.summarize(), "P-01.B2")
        self.assertEqual((r["yes"], r["no"], r["not_sure"], r["failed"], r["unrated"], r["missing"]),
                         (2, 0, 2, 1, 0, 0))
        self.assertEqual(r["not_yes"], 3)
        self.assertEqual(r["rated"], 4)
        self.assertEqual(r["state"], summary.FAIL)
        statuses = [f["status"] for f in r["faces"]]
        self.assertEqual(statuses, ["yes", "yes", "not_sure", "not_sure", "failed"])

    def test_old_version_ratings_do_not_count(self):
        sc = Scene(4, [cell("P-01.B2", 1), cell("P-01.B2", 2)])
        sc.outcomes("P-01.B2", ["yes"] * 4, version=1)
        s = sc.summarize()
        old, new = row_of(s, "P-01.B2", 1), row_of(s, "P-01.B2", 2)
        self.assertEqual((old["current"], old["state"], old["yes"]), (False, summary.PASS, 4))
        self.assertEqual((new["current"], new["yes"], new["missing"], new["state"]),
                         (True, 0, 4, summary.INCOMPLETE))
        # 옛 버전이 통과해도 선택된 방법이 되지 않는다
        self.assertIsNone(s["visible_changes"]["P-01"]["chosen"])
        self.assertIn("double_eyelid", s["not_proven"])
        # 새 버전을 평가하면 새 버전 평가만 센다
        sc.outcomes("P-01.B2", ["no", "yes", "yes", "yes"], version=2)
        new = row_of(sc.summarize(), "P-01.B2", 2)
        self.assertEqual((new["yes"], new["no"], new["state"]), (3, 1, summary.FAIL))

    def test_practice_records_never_count(self):
        practice = fictional_face("face-p", 50, role="practice")
        sc = Scene(2, [cell("P-01.B2")], extra_faces=[practice])
        sc.outcomes("P-01.B2", ["yes", "no"])
        # 연습 기록 (평가용 얼굴의 같은 셀 버전이라도) 과 연습 얼굴은 세지 않는다
        sc.record("face-02", "P-01.B2", kind="practice", answer="yes")
        sc.record("face-p", "P-01.B2", kind="practice", answer="yes")
        r = row_of(sc.summarize(), "P-01.B2")
        self.assertEqual((r["faces_tried"], r["yes"], r["no"]), (2, 1, 1))
        self.assertNotIn("face-p", [f["face_id"] for f in r["faces"]])


class TestFacesTried(unittest.TestCase):
    def test_faces_tried_definition(self):
        extra = [
            fictional_face("f-rejected", 10, status="rejected"),        # 승인 안 됨
            fictional_face("f-unset", 11, status=None),                  # 아직 승인 전
            fictional_face("f-practice", 12, role="practice"),           # 연습 얼굴
            fictional_face("f-unconfirmed", 13, confirmed=False),         # 특징 확인 전
            fictional_face("f-double", 14, eyelid="double"),             # 쌍꺼풀에 맞지 않음
            fictional_face("f-noinput", 15),                             # 얼굴 입력 없음
            fictional_face("f-outside", 16),                             # 부위 범위 밖
        ]
        sc = Scene(1, [cell("P-01.B2")], extra_faces=extra)
        sc.face_inputs["f-noinput"] = False
        sc.region_status["f-outside"]["P-01"] = {"status": regions.REGION_OUT_OF_BOUNDS}
        for f in sc.faces:
            sc.record(f["id"], "P-01.B2", answer="yes")   # 시도 안 한 얼굴의 기록과 평가는 세지 않는다
        s = sc.summarize()
        r = row_of(s, "P-01.B2")
        self.assertEqual([f["face_id"] for f in r["faces"]], ["face-01"])
        self.assertEqual((r["faces_tried"], r["yes"], r["state"]), (1, 1, summary.PASS))
        self.assertEqual(s["visible_changes"]["P-01"]["face_ids"], ["face-01"])
        # 다른 보이는 변화에는 f-double 이 맞는다 (P-03 은 입술 특징만 본다)
        self.assertIn("f-double", s["visible_changes"]["P-03"]["face_ids"])

    def test_face_inputs_accepts_a_set_and_fits_can_be_given(self):
        sc = Scene(2, [cell("P-03.A")])
        fits = fit.fit_registry(sc.reg, VCS)
        fits["face-02"]["lip_filler"] = dict(fits["face-02"]["lip_filler"], state=fit.DOES_NOT_FIT)
        s = summary.summarize(registry_doc=sc.reg, visible_changes=VCS, methods=METHODS, cells=sc.cells,
                              records=[], ratings_doc=None, face_inputs={"face-01", "face-02"},
                              region_status=sc.region_status, fits=fits)
        self.assertEqual(s["visible_changes"]["P-03"]["face_ids"], ["face-01"])


# ================= AC-B4: 선택된 방법 =================
def prow(yes, tried, seconds, name):
    return {"cell": name, "yes": yes, "faces_tried": tried, "mean_gen_seconds": seconds, "proven": True}


class TestChosenMethod(unittest.TestCase):
    def test_ac_b4_rules(self):
        # 4/4 가 4/5 를 이긴다 (순서를 바꿔도)
        a, b = prow(4, 4, 50.0, "4/4"), prow(4, 5, 1.0, "4/5")
        self.assertIs(summary.pick_chosen([b, a]), a)
        self.assertIs(summary.pick_chosen([a, b]), a)
        # 같은 비율이면 시도한 얼굴이 많은 쪽: 5/5 가 4/4 를 이긴다
        c, d = prow(4, 4, 1.0, "4/4"), prow(5, 5, 50.0, "5/5")
        self.assertIs(summary.pick_chosen([c, d]), d)
        self.assertIs(summary.pick_chosen([d, c]), d)
        # 그래도 같으면 빠른 쪽
        e, f = prow(5, 5, 30.0, "slow"), prow(5, 5, 12.5, "fast")
        self.assertIs(summary.pick_chosen([e, f]), f)
        self.assertIs(summary.pick_chosen([f, e]), f)
        # 시간을 모르면 가장 느린 것으로 본다
        g = prow(5, 5, None, "unknown")
        self.assertIs(summary.pick_chosen([g, f]), f)
        # 통과한 줄이 없으면 None
        self.assertIsNone(summary.pick_chosen([dict(prow(3, 4, 1.0, "x"), proven=False)]))
        self.assertIsNone(summary.pick_chosen([]))

    def test_end_to_end_chosen_and_not_proven(self):
        cells = [cell("P-01.B2"), cell("P-01.QWEN21"), cell("P-01.FLUX3K"),
                 cell("P-03.A"), cell("P-03.B2"), cell("P-08.B2")]
        sc = Scene(5, cells)
        sc.outcomes("P-01.B2", ["yes"] * 5, gen_seconds=40.0)          # 5/5, 느림
        sc.outcomes("P-01.QWEN21", ["yes"] * 5, gen_seconds=20.0)      # 5/5, 빠름 -> 선택
        sc.outcomes("P-01.FLUX3K", ["yes"] * 4 + ["no"], gen_seconds=1.0)   # 4/5: 통과지만 비율이 낮다
        sc.outcomes("P-03.A", ["yes"] * 4 + ["not_sure"], gen_seconds=1.0)  # 4/5 통과 -> 선택
        sc.outcomes("P-03.B2", ["yes"] * 3 + ["no", "failed"])            # 실패
        sc.outcomes("P-08.B2", ["yes"] * 5 + [])                           # P-08: 평가 전 없음, 통과
        s = sc.summarize()
        ch = s["visible_changes"]["P-01"]["chosen"]
        self.assertEqual((ch["method"], ch["cell"], ch["version"], ch["yes"], ch["faces_tried"]),
                         ("QWEN21", "P-01.QWEN21", 1, 5, 5))
        self.assertEqual(ch["method_name_key"], "method.QWEN21.name")
        self.assertEqual(ch["mean_gen_seconds"], 20.0)
        self.assertEqual(s["visible_changes"]["P-01"]["proven_cells"], ["P-01.B2", "P-01.QWEN21", "P-01.FLUX3K"])
        self.assertEqual(s["visible_changes"]["P-03"]["chosen"]["method"], "A")
        self.assertEqual(s["visible_changes"]["P-08"]["chosen"]["method"], "B2")
        # P-06, P-07 은 셀이 없다 -> 선택된 방법 없음, 시술은 통과 못 함
        self.assertIsNone(s["visible_changes"]["P-06"]["chosen"])
        self.assertIsNone(s["visible_changes"]["P-07"]["chosen"])
        self.assertEqual(sorted(s["not_proven"]), ["contouring", "rhinoplasty"])
        self.assertEqual(summary.chosen_methods(s),
                         {"P-01": "QWEN21", "P-03": "A", "P-06": None, "P-07": None, "P-08": "B2"})
        self.assertEqual(s["pass_line"], {"num": 4, "den": 5})

    def test_no_proven_cell_means_no_chosen_method(self):
        sc = Scene(4, [cell("P-08.B2"), cell("P-08.QWEN21")])
        sc.outcomes("P-08.B2", ["yes"] * 3 + ["no"])
        sc.outcomes("P-08.QWEN21", ["yes"] * 3 + ["unrated"])
        s = sc.summarize()
        self.assertIsNone(s["visible_changes"]["P-08"]["chosen"])
        self.assertEqual(s["visible_changes"]["P-08"]["proven_cells"], [])
        self.assertIn("ultherapy_thermage", s["not_proven"])

    def test_output_has_no_sentences(self):
        # 출력은 id, 키, 숫자, 방법 id 만: 화면 문장이 들어 있지 않다
        sc = Scene(2, [cell("P-01.B2")])
        sc.outcomes("P-01.B2", ["yes", "no"])
        text = json.dumps(sc.summarize(), ensure_ascii=False)
        strings = config.load_strings()
        for lang in ("ko", "en"):
            for key in ("rating.question", "summary.state.pass", "summary.not_proven", "method.B2.name"):
                self.assertNotIn(strings[lang][key], text)


# ================= AC-B2: 평가 파일 (모듈 수준) =================
class TestRatingsFile(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t9-"))
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.root = self.tmp / "data"          # 폴더가 아직 없다: 저장할 때 만든다
        self.path = paths.ratings_path(self.root)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_ac_b2_save_answers_with_note(self):
        for i, ans in enumerate(ratings.ANSWERS):
            e = ratings.save_rating("id-%d" % i, ans, "가상 메모 %d" % i, root=self.root, shuffle_seed=SEED)
            self.assertEqual((e["answer"], e["note"], e["changes"]), (ans, "가상 메모 %d" % i, 1))
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(doc["format_version"], 1)
        self.assertEqual(doc["shuffle_seed"], SEED)
        self.assertEqual(doc["question_key"], "rating.question")
        self.assertEqual({k: v["answer"] for k, v in doc["entries"].items()},
                         {"id-0": "yes", "id-1": "no", "id-2": "not_sure"})
        for e in doc["entries"].values():
            self.assertEqual(set(e), {"answer", "note", "changed_at", "changes"})
        self.assertEqual(ratings.answers(ratings.load(self.root)), {"id-0": "yes", "id-1": "no", "id-2": "not_sure"})

    def test_ac_b2_bad_answer_rejected_bytes_unchanged(self):
        ratings.save_rating("id-1", "yes", None, root=self.root, shuffle_seed=SEED)
        before = self.path.read_bytes()
        for bad in ("maybe", "", "YES", None, 1, True, "skip", "not sure"):
            with self.subTest(answer=bad):
                with self.assertRaises(ratings.BadAnswerError) as cm:
                    ratings.save_rating("id-1", bad, "x", root=self.root, shuffle_seed=SEED)
                self.assertEqual(cm.exception.error_key, "error.E_BAD_ANSWER")
                self.assertEqual(self.path.read_bytes(), before)
        # 새 id 에 잘못된 답도 파일을 바꾸지 않는다
        with self.assertRaises(ratings.BadAnswerError):
            ratings.save_rating("id-new", "good", None, root=self.root, shuffle_seed=SEED)
        self.assertEqual(self.path.read_bytes(), before)
        # 임시 파일이 남지 않는다
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), ["ratings.json"])

    def test_bad_answer_on_missing_file_creates_nothing(self):
        with self.assertRaises(ratings.BadAnswerError):
            ratings.save_rating("id-1", "maybe", None, root=self.root, shuffle_seed=SEED)
        self.assertFalse(self.root.exists())

    def test_ac_b2_second_save_replaces_and_counts(self):
        ratings.save_rating("id-1", "yes", "first", root=self.root, shuffle_seed=SEED, now="2026-11-17T00:00:00+00:00")
        e = ratings.save_rating("id-1", "no", "second", root=self.root, shuffle_seed=999,
                                now="2026-11-17T01:00:00+00:00")
        self.assertEqual(e, {"answer": "no", "note": "second", "changed_at": "2026-11-17T01:00:00+00:00",
                             "changes": 2})
        doc = ratings.load(self.root)
        self.assertEqual(doc["entries"], {"id-1": e})
        self.assertEqual(doc["shuffle_seed"], SEED)      # 시드는 처음 만들 때 한 번만 정한다
        ratings.save_rating("id-1", "not_sure", None, root=self.root)
        self.assertEqual(ratings.load(self.root)["entries"]["id-1"]["changes"], 3)
        self.assertEqual(ratings.load(self.root)["entries"]["id-1"]["note"], "")

    def test_shuffle_seed_from_config_when_created(self):
        cfg = copy_config_dir(self.tmp / "config")
        ratings.save_rating("id-1", "yes", None, root=self.root, config_dir=cfg)
        self.assertEqual(ratings.load(self.root)["shuffle_seed"], SETTINGS["shuffle_seed"])
        # 파일이 없을 때 load 는 파일을 만들지 않는다
        other = self.tmp / "other"
        self.assertEqual(ratings.load(other, config_dir=cfg)["entries"], {})
        self.assertFalse(other.exists())

    def test_illustration_id_validation_is_injectable(self):
        ratings.save_rating("id-ok", "yes", None, root=self.root, shuffle_seed=SEED, valid_ids={"id-ok"})
        before = self.path.read_bytes()
        mdoc = {"records": [
            {"id": "aa", "kind": "rated", "status": "ok"},
            {"id": "bb", "kind": "rated", "status": "failed"},
            {"id": "cc", "kind": "practice", "status": "ok"}]}
        self.assertEqual(ratings.rateable_ids(mdoc), {"aa"})
        for bad_id, valid in (("bb", ratings.rateable_ids(mdoc)), ("cc", ratings.rateable_ids(mdoc)),
                              ("zz", lambda i: i == "aa"), ("", None), ("   ", None), (None, None)):
            with self.subTest(id=bad_id):
                with self.assertRaises(ratings.UnknownIllustrationError) as cm:
                    ratings.save_rating(bad_id, "yes", None, root=self.root, valid_ids=valid)
                self.assertEqual(cm.exception.error_key, "error.E_UNKNOWN_ILLUSTRATION")
                self.assertEqual(self.path.read_bytes(), before)
        with self.assertRaises(ratings.BadNoteError):
            ratings.save_rating("id-ok", "no", 5, root=self.root)
        with self.assertRaises(ratings.BadNoteError):
            ratings.save_rating("id-ok", "no", "x" * (ratings.MAX_NOTE_LEN + 1), root=self.root)
        self.assertEqual(self.path.read_bytes(), before)
        ratings.save_rating("aa", "yes", None, root=self.root, valid_ids=lambda i: i == "aa")
        self.assertIn("aa", ratings.load(self.root)["entries"])

    def test_bad_file_is_reported_not_overwritten(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text('{"format_version": 1, "entries": []}')
        before = self.path.read_bytes()
        with self.assertRaises(ratings.RatingsFileError):
            ratings.save_rating("id-1", "yes", None, root=self.root, shuffle_seed=SEED)
        self.assertEqual(self.path.read_bytes(), before)

    def test_ratings_doc_feeds_summary(self):
        # 평가 파일 dict 를 그대로 요약에 넣을 수 있다
        sc = Scene(2, [cell("P-01.B2")])
        sc.outcomes("P-01.B2", ["unrated", "unrated"])
        for r, ans in zip(sc.records, ("yes", "not_sure")):
            ratings.save_rating(r["id"], ans, None, root=self.root, shuffle_seed=SEED,
                                valid_ids=ratings.rateable_ids({"records": sc.records}))
        sc.answers = ratings.load(self.root)
        r = row_of(sc.summarize(), "P-01.B2")
        self.assertEqual((r["yes"], r["not_sure"], r["state"]), (1, 1, summary.FAIL))


# ================= 편의 함수: 데이터 루트에서 읽기 =================
class TestSummarizeFromRoot(unittest.TestCase):
    def test_from_root_reads_only(self):
        import shutil
        tmp = Path(tempfile.mkdtemp(prefix="sim-t9-root-"))
        try:
            (tmp / "FICTIONAL.txt").write_text(FICTIONAL)
            cfg = copy_config_dir(tmp / "config")
            root = tmp / "data"
            reg = make_registry([fictional_face("face-01", 1), fictional_face("face-02", 2)])
            # face-01 만 얼굴 입력이 있다 (가상 이미지 + stub 랜드마크)
            d = paths.face_input_dir("face-01", root)
            d.mkdir(parents=True)
            Image.fromarray(synthetic_image(256, 256, seed=3)).save(d / face_input.IMAGE_FILE)
            lm = stub_landmarks()
            (d / face_input.LANDMARKS_FILE).write_text(json.dumps({"count": 478, "size": 1024,
                                                                   "landmarks": lm.tolist()}))
            before = sorted(str(p) for p in tmp.rglob("*"))
            s = summary.summarize_from_root(root, config_dir=cfg, registry_doc=reg)
            self.assertEqual(sorted(str(p) for p in tmp.rglob("*")), before)   # 아무것도 쓰지 않는다
            has, reg_status = summary.face_status(reg, VCS, root)
            self.assertEqual(has, {"face-01": True, "face-02": False})
            for vc_id, vc in VCS.items():
                expect = regions.check_region(vc, lm, (256, 256))["status"] == regions.OK
                self.assertEqual(s["visible_changes"][vc_id]["face_ids"], ["face-01"] if expect else [])
            # 이 가상 랜드마크로는 P-06 (코) 부위만 범위 안, P-01 은 범위 밖
            self.assertEqual(s["visible_changes"]["P-06"]["face_ids"], ["face-01"])
            self.assertEqual(s["visible_changes"]["P-01"]["face_ids"], [])
            # 셀은 모두 고정 전이고 기록이 없다 -> 통과한 셀 없음
            self.assertEqual(len(s["cells"]), 23)
            self.assertTrue(all(r["state"] == summary.INCOMPLETE for r in s["cells"]))
            self.assertEqual(sorted(s["not_proven"]), sorted({v["treatment"] for v in VCS.values()}))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


# ================= AC-B10: git 이 평가 파일을 무시한다 =================
class TestGitIgnore(unittest.TestCase):
    def test_ratings_path_is_ignored(self):
        self.assertEqual(paths.ratings_path(), SIM_DIR / "results" / "ratings.json")
        res = subprocess.run(["git", "check-ignore", "-q", "sim/results/ratings.json"], cwd=str(REPO_ROOT),
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        # 반대 확인: 무시되지 않는 경로는 실패 코드 1
        res = subprocess.run(["git", "check-ignore", "-q", "sim/simulator/ratings.py"], cwd=str(REPO_ROOT),
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 1)


if __name__ == "__main__":
    unittest.main()

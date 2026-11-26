"""simulator v2 (T7) 테스트: 라운드가 있는 평가 파일, 모든 얼굴 "예" 통과 기준, 선택된 방법.

모든 등록부, 기록, 평가, 이미지, 랜드마크는 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
모델을 읽지 않고 네트워크도 쓰지 않는다. 파일은 임시 폴더에만 쓴다 (진짜 sim/results/ 는 건드리지 않는다).
기록은 manifest.make_record / make_view 로 만든 형식 2 (두 장면) 기록이다.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, synthetic_image

from PIL import Image

from simulator import config, face_input, fit, fixture, manifest, paths, ratings, regions, registry, summary

VCS = config.load_visible_changes()
METHODS = config.load_methods(visible_changes=VCS)
SETTINGS = config.load_settings()
FACES3 = ["face-02", "face-05", "face-06"]


# ---------------- 가상 데이터 ----------------

def fictional_face(fid, n, **values):
    """가상 승인 얼굴 (두 장면). 기본 특징은 다섯 시술 모두 맞는 값 (확인됨)."""
    traits = {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"}
    traits.update(values)
    views = {"front": {"file": fid + ".png", "generated_on": None, "face_prompt": FICTIONAL, "follow_ups": [],
                       "image_sha256": "%064x" % n},
             "profile": {"file": fid + "-90.png", "generated_on": None, "face_prompt": FICTIONAL, "follow_ups": [],
                         "image_sha256": "%064x" % (n + 1000), "made_from": fid + ".png"}}
    return {"id": fid, "role": "rated", "source": "FICTIONAL test", "views": views,
            "owner_checks": {"adult_looking": True, "not_real_person": True}, "status": "approved", "note": "",
            "traits": {t: {"value": v, "confirmed": True} for t, v in traits.items()}}


def cell(cell_id, version=1, frozen=True, dropped=False):
    vc, method = cell_id.split(".")
    return {"cell": cell_id, "visible_change": vc, "method": method, "version": version,
            "edit_prompt": None if method == "A" else FICTIONAL, "prompt_source": FICTIONAL,
            "profile_edit_prompt": None if method == "A" else FICTIONAL, "profile_prompt_source": FICTIONAL,
            "frozen": frozen, "frozen_at": "2026-11-18" if frozen else None, "dropped": dropped}


class World:
    """가상 등록부 + 형식 2 기록 + 평가 (모두 가상)."""

    def __init__(self, cells, faces=None):
        faces = faces if faces is not None else [fictional_face(fid, i + 1) for i, fid in enumerate(FACES3)]
        self.reg = registry.validate_registry({"faces_folder": "sim/data/faces", "faces": faces})
        self.face_ids = [f["id"] for f in faces]
        self.cells = cells
        self.doc = manifest.empty_doc()
        self.answers = {}             # 평가 파일 항목 모양 {id: {"round", "answer"}}
        self.face_inputs = {fid: {"front": True, "profile": True} for fid in self.face_ids}
        self.region_status = {fid: {vc: regions.OK for vc in VCS} for fid in self.face_ids}

    def record(self, face_id, cell_id, kind="final", status="ok", front_s=5.0, profile_s=5.0, answer=None,
               version=1):
        vc, method = cell_id.split(".")
        views = {"front": manifest.make_view(seed=2101, attempts=1, gen_seconds=front_s, notes={"f": FICTIONAL}),
                 "profile": manifest.make_view(seed=3101, attempts=1, gen_seconds=profile_s,
                                               notes={"f": FICTIONAL})}
        rec = manifest.make_record(
            self.doc, face_id=face_id, visible_change=vc, method=method, cell=cell_id, cell_version=version,
            kind=kind, status=status, reason=None if status == "ok" else "drift",
            detail=None if status == "ok" else "profile:drift",
            message=None if status == "ok" else "profile: FICTIONAL failure", views=views)
        manifest.put(self.doc, rec)
        if answer is not None:
            self.answers[rec["id"]] = {"round": kind, "answer": answer}
        return rec["id"]

    def outcomes(self, cell_id, outcomes, kind="final", front_s=5.0, profile_s=5.0):
        """얼굴 순서대로 결과: yes | no | not_sure | unrated | failed | missing."""
        for fid, o in zip(self.face_ids, outcomes):
            if o == "missing":
                continue
            if o == "failed":
                self.record(fid, cell_id, kind, status="failed", front_s=front_s, profile_s=profile_s)
            else:
                self.record(fid, cell_id, kind, front_s=front_s, profile_s=profile_s,
                            answer=None if o == "unrated" else o)

    def summarize(self, **kw):
        return summary.summarize(registry_doc=self.reg, visible_changes=VCS, methods=METHODS, cells=self.cells,
                                 records=self.doc, ratings_doc={"entries": self.answers},
                                 face_inputs=self.face_inputs, region_status=self.region_status,
                                 settings=SETTINGS, **kw)


def row_of(s, cell_id, version=1):
    for r in s["cells"]:
        if r["cell"] == cell_id and r["version"] == version:
            return r
    raise KeyError(cell_id)


# ================= AC-B3: 스펙의 통과 기준 표 =================
# (시도한 얼굴, 결과, 판정, 표시)
AC_B3 = [
    (3, ["yes"] * 3, summary.PASS, "3/3"),
    (2, ["yes"] * 2, summary.PASS, "2/2"),
    (1, ["yes"], summary.PASS, "1/1"),
    (3, ["yes", "yes", "no"], summary.FAIL, "2/3"),
    (3, ["yes", "yes", "not_sure"], summary.FAIL, "2/3"),
    (3, ["yes", "yes", "failed"], summary.FAIL, "2/3"),
    (3, ["yes", "yes", "unrated"], summary.INCOMPLETE, "2/3"),
]


class TestAcB3Table(unittest.TestCase):
    def test_every_row(self):
        for tried, outcomes, state, display in AC_B3:
            with self.subTest(outcomes=outcomes):
                faces = [fictional_face(fid, i + 1) for i, fid in enumerate(FACES3[:tried])]
                w = World([cell("P-01.QWEN21")], faces)
                w.outcomes("P-01.QWEN21", outcomes)
                r = row_of(w.summarize(), "P-01.QWEN21")
                self.assertEqual((r["tried"], r["faces_tried"], r["yes"]), (tried, tried, outcomes.count("yes")))
                self.assertEqual((r["state"], r["proven"], r["display"]), (state, state == summary.PASS, display))
                self.assertEqual([f["status"] for f in r["faces"]], outcomes)          # 얼굴마다 상태
                self.assertEqual([f["face_id"] for f in r["faces"]], FACES3[:tried])
                self.assertEqual(r["not_sure"], outcomes.count("not_sure"))

    def test_tuning_yes_without_final_is_incomplete(self):
        # 3 tuning yes, 최종 기록 없음 -> incomplete (조정 기록과 조정 답은 절대 세지 않는다)
        w = World([cell("P-01.QWEN21")])
        w.outcomes("P-01.QWEN21", ["yes"] * 3, kind="tuning")
        r = row_of(w.summarize(), "P-01.QWEN21")
        self.assertEqual((r["tried"], r["yes"], r["missing"], r["state"], r["proven"], r["display"]),
                         (3, 0, 3, summary.INCOMPLETE, False, "0/3"))
        self.assertEqual([f["status"] for f in r["faces"]], ["missing"] * 3)

    def test_tuning_answer_on_a_final_id_never_counts(self):
        # 최종 기록 id 에 (잘못) 조정 라운드 답이 붙어도 세지 않는다 -> unrated
        w = World([cell("P-01.QWEN21")])
        ids = [w.record(fid, "P-01.QWEN21") for fid in FACES3]
        for rid in ids:
            w.answers[rid] = {"round": "tuning", "answer": "yes"}
        r = row_of(w.summarize(), "P-01.QWEN21")
        self.assertEqual((r["unrated"], r["yes"], r["state"]), (3, 0, summary.INCOMPLETE))

    def test_trial_flag_and_keys(self):
        w = World([cell("P-08.QWEN21"), cell("P-01.QWEN21")])
        s = w.summarize()
        self.assertTrue(row_of(s, "P-08.QWEN21")["trial"])
        self.assertFalse(row_of(s, "P-01.QWEN21")["trial"])
        self.assertTrue(s["visible_changes"]["P-08"]["trial"])
        self.assertEqual(s["pass_line"], {"rule": "per_face_yes", "key": "summary.pass_line_per_face"})
        self.assertEqual(s["faces_format_key"], "summary.faces_format")
        strings = config.load_strings()
        for lang in ("ko", "en"):
            for key in (s["pass_line"]["key"], s["faces_format_key"], s["tuning_face_key"],
                        s["tuning_face_note_key"]):
                self.assertIn(key, strings[lang])


# ================= AC-B4: 조정 평가는 판정도 선택된 방법도 바꾸지 않는다 =================
class TestAcB4TuningNeverCounts(unittest.TestCase):
    def build(self):
        w = World([cell("P-01.QWEN21"), cell("P-01.FLUX3K"), cell("P-03.QWEN21")])
        w.outcomes("P-01.QWEN21", ["yes"] * 3, front_s=50, profile_s=50)    # 3/3 느림
        w.outcomes("P-01.FLUX3K", ["yes", "no", "yes"], front_s=1, profile_s=1)   # 2/3 빠름, 통과 못 함
        w.outcomes("P-03.QWEN21", ["yes", "yes", "unrated"])                  # incomplete
        return w

    def key(self, s):
        return ([(r["cell"], r["state"], r["yes"], r["tried"]) for r in s["cells"]],
                summary.chosen_methods(s))

    def test_adding_tuning_ratings_changes_nothing(self):
        w = self.build()
        before = self.key(w.summarize())
        self.assertEqual(before[1]["P-01"], "QWEN21")
        for answer in ("yes", "no"):
            with self.subTest(answer=answer):
                w2 = self.build()
                # 모든 셀에 조정 기록 + 조정 답 (yes 또는 no), 더 빠른 시간
                for c in ("P-01.QWEN21", "P-01.FLUX3K", "P-03.QWEN21"):
                    for fid in FACES3:
                        w2.record(fid, c, kind="tuning", front_s=0.1, profile_s=0.1, answer=answer)
                self.assertEqual(self.key(w2.summarize()), before)


# ================= AC-B5: 선택된 방법 =================
class TestAcB5Chosen(unittest.TestCase):
    def test_more_faces_tried_wins(self):
        a = {"cell": "2/2", "yes": 2, "faces_tried": 2, "mean_gen_seconds": 1.0, "proven": True}
        b = {"cell": "3/3", "yes": 3, "faces_tried": 3, "mean_gen_seconds": 99.0, "proven": True}
        self.assertIs(summary.pick_chosen([a, b]), b)
        self.assertIs(summary.pick_chosen([b, a]), b)

    def test_faster_front_plus_profile_wins(self):
        # X: 정면 10 + 측면 50 = 60초, Y: 정면 40 + 측면 10 = 50초 -> 정면만 보면 X 가 빠르지만 Y 가 선택된다
        w = World([cell("P-01.FLUX3K"), cell("P-01.QWEN21")])
        w.outcomes("P-01.FLUX3K", ["yes"] * 3, front_s=10, profile_s=50)
        w.outcomes("P-01.QWEN21", ["yes"] * 3, front_s=40, profile_s=10)
        s = w.summarize()
        self.assertEqual(row_of(s, "P-01.FLUX3K")["mean_gen_seconds"], 60.0)
        self.assertEqual(row_of(s, "P-01.QWEN21")["mean_gen_seconds"], 50.0)
        ch = s["visible_changes"]["P-01"]["chosen"]
        self.assertEqual((ch["cell"], ch["method"], ch["display"], ch["mean_gen_seconds"]),
                         ("P-01.QWEN21", "QWEN21", "3/3", 50.0))

    def test_tie_goes_to_cells_order(self):
        w = World([cell("P-01.FLUX3K"), cell("P-01.QWEN21")])
        w.outcomes("P-01.FLUX3K", ["yes"] * 3)
        w.outcomes("P-01.QWEN21", ["yes"] * 3)
        self.assertEqual(w.summarize()["visible_changes"]["P-01"]["chosen"]["cell"], "P-01.FLUX3K")

    def test_most_yes_faces_chosen_without_proven_cell(self):
        # 얼굴마다 통과 (ADR-0001 2026-11-20): 2/3 인 FLUX3K 가 선택된다. 평가 전이 있는 QWEN21 은 후보가 아니다.
        w = World([cell("P-01.FLUX3K"), cell("P-01.QWEN21")])
        w.outcomes("P-01.FLUX3K", ["yes", "yes", "not_sure"])
        w.outcomes("P-01.QWEN21", ["yes", "yes", "unrated"])
        s = w.summarize()
        ch = s["visible_changes"]["P-01"]["chosen"]
        self.assertEqual((ch["cell"], ch["display"]), ("P-01.FLUX3K", "2/3"))
        self.assertEqual(row_of(s, "P-01.FLUX3K")["state"], summary.FAIL)   # 모든 얼굴이 예는 아님
        self.assertNotIn("double_eyelid", s["not_proven"])

    def test_no_yes_face_no_chosen(self):
        w = World([cell("P-01.FLUX3K"), cell("P-01.QWEN21")])
        w.outcomes("P-01.FLUX3K", ["no", "not_sure", "no"])
        w.outcomes("P-01.QWEN21", ["yes", "yes", "unrated"])
        s = w.summarize()
        self.assertIsNone(s["visible_changes"]["P-01"]["chosen"])
        self.assertIn("double_eyelid", s["not_proven"])

    def test_old_version_never_chosen(self):
        w = World([cell("P-01.QWEN21", 1), cell("P-01.QWEN21", 2, frozen=False)])
        w.outcomes("P-01.QWEN21", ["yes"] * 3)          # 버전 1 만 평가
        s = w.summarize()
        self.assertEqual(row_of(s, "P-01.QWEN21", 1)["state"], summary.PASS)
        self.assertEqual(row_of(s, "P-01.QWEN21", 2)["state"], summary.INCOMPLETE)
        self.assertIsNone(s["visible_changes"]["P-01"]["chosen"])


# ================= 조정 얼굴, 고정 안 한 셀, 버린 셀, P-08 =================
class TestSummaryPage(unittest.TestCase):
    def test_tuning_face_shown(self):
        s = World([cell("P-01.QWEN21")]).summarize()
        self.assertEqual(s["tuning_face"], "face-05")
        self.assertEqual(s["tuning_face_key"], "summary.tuning_face")
        # 설정에서 읽는다 (코드에 박혀 있지 않다)
        w = World([cell("P-01.QWEN21")])
        s2 = summary.summarize(registry_doc=w.reg, visible_changes=VCS, methods=METHODS, cells=w.cells,
                               records=w.doc, ratings_doc=None, face_inputs=w.face_inputs,
                               region_status=w.region_status, settings=dict(SETTINGS, tuning_face="face-02"))
        self.assertEqual(s2["tuning_face"], "face-02")

    def test_never_frozen_and_dropped_left_out(self):
        cells = [cell("P-01.QWEN21"), cell("P-03.QWEN21", frozen=False),
                 cell("P-03.B2", frozen=False, dropped=True),
                 cell("P-06.B2", frozen=True, dropped=True)]      # 버린 셀은 고정 표시가 있어도 뺀다
        w = World(cells)
        w.outcomes("P-01.QWEN21", ["yes"] * 3)
        s = w.summarize(skip_never_frozen=True)
        self.assertEqual([r["cell"] for r in s["cells"]], ["P-01.QWEN21"])
        # 기본값은 모든 셀을 넣는다
        self.assertEqual([r["cell"] for r in w.summarize()["cells"]], [c["cell"] for c in cells])

    def test_p08_at_most_1_of_1_when_only_face05_fits(self):
        faces = [fictional_face("face-02", 1, skin="smooth"), fictional_face("face-05", 2, skin="lines"),
                 fictional_face("face-06", 3, skin="smooth")]
        fits = fit.fit_registry(registry.validate_registry({"faces_folder": "x", "faces": faces}), VCS)
        trt = VCS["P-08"]["treatment"]
        self.assertEqual([fits[f][trt]["state"] for f in ("face-02", "face-05", "face-06")],
                         [fit.DOES_NOT_FIT, fit.FITS, fit.DOES_NOT_FIT])
        w = World([cell("P-08.QWEN21")], faces)
        for fid in ("face-02", "face-05", "face-06"):        # 맞지 않는 얼굴의 기록과 답은 세지 않는다
            w.record(fid, "P-08.QWEN21", answer="yes")
        s = w.summarize()
        r = row_of(s, "P-08.QWEN21")
        self.assertEqual((r["display"], r["tried"], r["state"]), ("1/1", 1, summary.PASS))
        self.assertEqual(s["visible_changes"]["P-08"]["face_ids"], ["face-05"])


# ================= 측면에서만 범위를 벗어난 얼굴은 시도한 얼굴이 아니다 =================
class TestProfileOnlyOutOfBounds(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t7-views-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.root = self.tmp / "data"

    def write_input(self, fid, view, lm):
        d = paths.face_input_dir(fid, view, self.root)
        d.mkdir(parents=True)
        Image.fromarray(synthetic_image(1024, 1024, seed=7)).save(d / face_input.IMAGE_FILE)
        (d / face_input.LANDMARKS_FILE).write_text(json.dumps({"count": 478, "size": 1024,
                                                               "landmarks": lm.tolist()}))

    def test_profile_only_out_of_bounds(self):
        front = fixture.fixture_landmarks(VCS)            # 가상 정면: 모든 부위 범위 안
        prof = fixture.fixture_profile_landmarks(VCS)     # 가상 측면: 모든 부위 범위 안
        small = (prof - prof.mean(0)) * 0.4 + prof.mean(0)   # 줄인 가상 측면: P-03 부위가 너무 작다
        self.write_input("face-02", "front", front)
        self.write_input("face-02", "profile", prof)
        self.write_input("face-05", "front", front)
        self.write_input("face-05", "profile", small)
        self.write_input("face-06", "front", front)       # face-06 은 측면 입력이 없다
        w = World([cell("P-03.QWEN21"), cell("P-06.QWEN21")])
        has, reg_status = summary.face_status(w.reg, VCS, self.root, SETTINGS)
        self.assertEqual(has, {"face-02": True, "face-05": True, "face-06": False})
        # 정면만 보면 face-05 도 P-03 범위 안이다
        self.assertEqual(regions.check_region(VCS["P-03"], front, (1024, 1024))["status"], regions.OK)
        self.assertEqual(reg_status["face-05"]["P-03"], regions.REGION_OUT_OF_BOUNDS)
        w.face_inputs, w.region_status = has, reg_status
        for c in ("P-03.QWEN21", "P-06.QWEN21"):
            w.outcomes(c, ["yes"] * 3)
        s = w.summarize()
        self.assertEqual(s["visible_changes"]["P-03"]["face_ids"], ["face-02"])
        self.assertEqual(row_of(s, "P-03.QWEN21")["display"], "1/1")
        self.assertEqual(s["visible_changes"]["P-06"]["face_ids"], ["face-02", "face-05"])

    def test_face_inputs_per_view_map(self):
        w = World([cell("P-01.QWEN21")])
        w.face_inputs["face-06"] = {"front": True, "profile": False}
        self.assertEqual(w.summarize()["visible_changes"]["P-01"]["face_ids"], ["face-02", "face-05"])


# ================= AC-B2 (파일 수준) 과 라운드별 섞기 시드 =================
class TestRatingsFileV2(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t7-ratings-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.path = self.tmp / "data" / "ratings.json"
        w = World([cell("P-01.QWEN21")])
        self.final_ok = w.record("face-02", "P-01.QWEN21")
        self.final_failed = w.record("face-05", "P-01.QWEN21", status="failed")
        self.tune_ok = w.record("face-05", "P-01.QWEN21", kind="tuning")
        self.tune_ok2 = w.record("face-05", "P-01.QWEN21", kind="tuning")
        self.mdoc = w.doc
        self.settings = dict(SETTINGS, shuffle_seed=777)

    def save(self, rid, round, answer, note=None, **kw):
        kw.setdefault("settings", self.settings)
        return ratings.save_rating(rid, round, answer, note, manifest_doc=self.mdoc, path=self.path, **kw)

    def test_answers_saved_under_their_round(self):
        for ans in ratings.ANSWERS:
            e = self.save(self.final_ok, "final", ans, "가상 메모 " + ans)
            self.assertEqual((e["round"], e["answer"], e["note"]), ("final", ans, "가상 메모 " + ans))
            e = self.save(self.tune_ok, "tuning", ans, "FICTIONAL " + ans)
            self.assertEqual((e["round"], e["answer"]), ("tuning", ans))
        doc = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(doc["format_version"], 2)
        self.assertEqual(doc["entries"][self.final_ok]["round"], "final")
        self.assertEqual(doc["entries"][self.tune_ok]["round"], "tuning")
        self.assertEqual(doc["entries"][self.final_ok]["changes"], 3)
        self.assertEqual(ratings.answers(doc), {self.final_ok: "not_sure"})
        self.assertEqual(ratings.answers(doc, "tuning"), {self.tune_ok: "not_sure"})

    def test_bad_input_leaves_file_byte_for_byte(self):
        self.save(self.final_ok, "final", "yes", "first")
        self.save(self.tune_ok, "tuning", "no", "first")
        before = self.path.read_bytes()
        bad = [
            (self.final_ok, "final", "maybe", ratings.BadAnswerError),
            (self.final_ok, "final", None, ratings.BadAnswerError),
            ("ffffffffffffffff", "final", "yes", ratings.UnknownIllustrationError),   # 모르는 id
            (self.tune_ok, "final", "yes", ratings.UnknownIllustrationError),         # 다른 라운드 id
            (self.tune_ok2, "final", "yes", ratings.UnknownIllustrationError),
            (self.final_ok, "tuning", "yes", ratings.UnknownIllustrationError),       # 다른 라운드 id
            (self.final_failed, "final", "yes", ratings.UnknownIllustrationError),    # 실패 기록
            (self.final_ok, "practice", "yes", ratings.BadRoundError),
        ]
        for rid, rnd, ans, err in bad:
            with self.subTest(rid=rid, round=rnd, answer=ans):
                with self.assertRaises(err):
                    self.save(rid, rnd, ans, "x")
                self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), ["ratings.json"])

    def test_second_save_replaces_and_counts(self):
        self.save(self.final_ok, "final", "yes", "first", now="2026-11-19T00:00:00+00:00")
        e = self.save(self.final_ok, "final", "no", "second", now="2026-11-19T01:00:00+00:00")
        self.assertEqual(e, {"round": "final", "answer": "no", "note": "second",
                             "changed_at": "2026-11-19T01:00:00+00:00", "changes": 2})
        self.assertEqual(ratings.load(path=self.path)["entries"], {self.final_ok: e})

    def test_shuffle_seed_per_round_written_when_first_rated(self):
        self.assertEqual(ratings.load(path=self.path)["rounds"],
                         {"tuning": {"shuffle_seed": None}, "final": {"shuffle_seed": None}})
        self.save(self.tune_ok, "tuning", "yes")
        doc = ratings.load(path=self.path)
        self.assertEqual(doc["rounds"], {"tuning": {"shuffle_seed": 777}, "final": {"shuffle_seed": None}})
        # 설정이 바뀐 뒤 최종 라운드를 처음 평가: 최종 라운드 시드만 새 값, 조정 라운드 시드는 그대로
        self.save(self.final_ok, "final", "yes", settings=dict(SETTINGS, shuffle_seed=888))
        self.save(self.tune_ok2, "tuning", "no", settings=dict(SETTINGS, shuffle_seed=999))
        doc = ratings.load(path=self.path)
        self.assertEqual(doc["rounds"], {"tuning": {"shuffle_seed": 777}, "final": {"shuffle_seed": 888}})
        self.assertEqual(ratings.round_seed(doc, "final"), 888)
        # 아직 평가 안 한 라운드는 설정 값을 쓴다 (파일에는 적지 않는다)
        empty = ratings.empty_doc()
        self.assertEqual(ratings.round_seed(empty, "final", self.settings), 777)

    def test_format_1_file_reported_never_overwritten(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text(json.dumps({"format_version": 1, "shuffle_seed": 1, "question_key": "rating.question",
                                         "entries": {}}))
        before = self.path.read_bytes()
        with self.assertRaises(ratings.OldRatingsFormatError) as cm:
            self.save(self.final_ok, "final", "yes")
        self.assertIn("format_version 1", str(cm.exception))
        self.assertIn("COMMANDS.md step 0", str(cm.exception))
        self.assertEqual(self.path.read_bytes(), before)
        with self.assertRaises(ratings.RatingsFileError):
            ratings.load(path=self.path)

    def test_manifest_doc_is_required(self):
        with self.assertRaises(TypeError):
            ratings.save_rating(self.final_ok, "final", "yes", None, path=self.path)
        self.assertFalse(self.path.exists())

    def test_saved_file_feeds_summary_final_only(self):
        self.save(self.final_ok, "final", "yes")
        self.save(self.tune_ok, "tuning", "yes")
        w = World([cell("P-01.QWEN21")])
        s = summary.summarize(registry_doc=w.reg, visible_changes=VCS, methods=METHODS, cells=w.cells,
                              records=self.mdoc, ratings_doc=ratings.load(path=self.path),
                              face_inputs={"face-02", "face-05"}, region_status=w.region_status,
                              settings=SETTINGS)
        r = row_of(s, "P-01.QWEN21")
        self.assertEqual([(f["face_id"], f["status"]) for f in r["faces"]],
                         [("face-02", "yes"), ("face-05", "failed")])
        self.assertEqual(r["state"], summary.FAIL)


if __name__ == "__main__":
    unittest.main()

"""T6 테스트 (real faces, AC-8 ~ AC-12, US 40): /api/sim 의 실제 인물 얼굴과 로컬 스위치.

- 스위치(show_real_faces)가 꺼져 있으면 목록에 없고 실제 인물 얼굴의 모든 주소가 404.
- 켜져 있으면 샘플 얼굴 뒤, 만든 얼굴 앞에 kind "real", 이름 키, 배지 키, 원본 라벨 키, 얼굴의 장면 목록.
- 안전 경로에는 목록에 없고 모든 주소가 403.
- 그림은 현재 ok real 기록 + real 라운드 "예" 일 때만. 덮어쓰기 셀 설정은 선택된 방법 대신 쓰인다.
- 정면만 있는 얼굴의 측면 그림은 404, 시술 항목의 장면은 정면만.
- 원본은 실제 사진 라벨 띠, 예시 그림은 label.result 띠.
- 채팅 에이전트의 open_target 은 실제 인물 얼굴을 절대 고르지 않는다.

모든 데이터는 simulator.fixture 가 임시 폴더에 만든 가상(FICTIONAL) 데이터다. "실제 인물" 얼굴도 가상 도형 그림을
role real 로 등록한 것이다 (실제 사진 없음). 모델, 유료 API, 127.0.0.1 밖 네트워크를 쓰지 않는다.
"""
import io
import json
import shutil
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

import agent_support as A
from sim_support import FICTIONAL, SIM_DIR, make_temp_root, remove_temp_root, temp_data_root

from simulator import (backend, cells, config, face_input, fixture, labels, manifest, paths, placeholders,
                       ratings, registry)

TEMPS = []
BASE = {}
STRINGS = config.load_strings()
REAL1 = "real-01"   # 정면만 있는 가상 real 얼굴
REAL2 = "real-02"   # 두 장면 가상 real 얼굴
SAMPLE_IDS = ["face-02", "face-05", "face-06"]
BUILT_ID = "built-0123456789ab"
NOT_FOUND = 404
SAFETY = (403, "error.E_SAFETY_PATH")


def real_entry(face_id, n, profile):
    """가상 real 등록부 항목 (승인됨). 주인 확인은 adult_looking 하나, 프롬프트 없음."""
    e = fixture.fictional_face(face_id, n, fixture.TRAITS["face-02"], role=registry.ROLE_REAL)
    if not profile:
        e["views"].pop(registry.PROFILE)
    e["owner_checks"] = {"adult_looking": True}
    for v in e["views"].values():
        v["face_prompt"] = ""
    return e


def add_real_faces(root, settings, vcs):
    """가상 real 얼굴 둘을 등록부에 더하고, 있는 장면마다 그림, 해시, 얼굴 입력을 만든다."""
    rp = Path(root) / registry.REGISTRY_FILE
    doc = json.loads(rp.read_text(encoding="utf-8"))
    folder = paths.faces_dir(root)
    entries = [real_entry(REAL1, 4, profile=False), real_entry(REAL2, 5, profile=True)]
    for i, e in enumerate(entries):
        imgs = {registry.FRONT: fixture.fixture_face_image(4 + i), registry.PROFILE: fixture.fixture_profile_image(4 + i)}
        for view in registry.face_views(e):
            p = folder / e["views"][view]["file"]
            Image.fromarray(imgs[view]).save(p, format="PNG", compress_level=1)
            e["views"][view]["image_sha256"] = registry.sha256_of_file(p)
        doc["faces"].append(e)
    registry.save_registry(doc, rp)
    reg = registry.load_registry(rp)
    detector = fixture.fixture_detector(vcs)
    for e in entries:
        for view in registry.face_views(e):
            res = face_input.make_face_input(folder / e["views"][view]["file"], reg, detector, settings, root=root,
                                             visible_changes=vcs, view=view)
            assert res["status"] == face_input.OK, (e["id"], view, res["reason"])


def add_real_record(root, doc, face_id, cell, n, kind=manifest.REAL):
    """real (또는 다른 종류) ok 기록 하나 + 얼굴에 있는 장면마다 라벨 붙은 파일 세 개. -> 기록."""
    font = labels.load_font()
    reg = registry.load_registry(Path(root) / registry.REGISTRY_FILE)
    fviews = registry.face_views(reg["faces"][face_id])
    rid = fixture.fixture_id("t6", face_id, cell["cell"], cell["version"], kind, n)
    views = {}
    for view in fviews:
        img = face_input.load_face_input(face_id, root=root, view=view)["image"]
        ill = img.copy()
        ill[100:140, 100:140] = (10 * n % 256, 200, 30)   # 기록마다 다른 가상 변화
        # real 기록의 원본은 실제 사진 라벨 띠 (러너와 같다), 예시 그림은 label.result
        orig_kind = labels.REAL_ORIGINAL if kind == manifest.REAL else "original"
        imgs = {"illustration": labels.add_label(ill, "result", STRINGS, font=font)[0],
                "original": labels.add_label(img, orig_kind, STRINGS, font=font)[0],
                "overlay": labels.add_label(img, "overlay", STRINGS, font=font)[0]}
        files = {}
        for k, arr in imgs.items():
            p = fixture._file_path(k, view, rid, root)
            fixture._write_png(arr, p)
            files[k] = manifest.relative(p, root)
        views[view] = {"edit_prompt": cells.prompt_for(cell, view), "seed": 1, "attempts": 1,
                       "change_inside_mean": 12.0, "drift_outside_mean": 0.0, "gen_seconds": 5.0, "files": files,
                       "notes": {"fixture": FICTIONAL}}
    rec = manifest.make_record(doc, face_id=face_id, visible_change=cell["visible_change"], method=cell["method"],
                               cell=cell["cell"], cell_version=cell["version"], kind=kind, status=manifest.OK,
                               views=views, record_id=rid, face_views=fviews)
    doc["records"].append(rec)
    return rec


def set_real_answers(ratings_path, answers):
    """평가 파일에 답을 더한다. answers: {id: (라운드, 답)}."""
    p = Path(ratings_path)
    doc = json.loads(p.read_text(encoding="utf-8"))
    for rid, (rnd, ans) in answers.items():
        doc["entries"][rid] = {"round": rnd, "answer": ans, "note": "", "changed_at": "2026-11-26T00:00:00+00:00",
                               "changes": 1}
        doc["rounds"].setdefault(rnd, {"shuffle_seed": 7})
        if doc["rounds"][rnd]["shuffle_seed"] is None:
            doc["rounds"][rnd]["shuffle_seed"] = 7
    ratings.validate_doc(doc)
    p.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")


def setUpModule():
    t = make_temp_root("sim-t6-")
    TEMPS.append(t)
    info = fixture.build(t / "full", "full")
    root = Path(info["root"])
    cdir = Path(info["config_dir"])
    vcs = config.load_visible_changes(config.config_path("visible_changes", cdir))
    ms = config.load_methods(config.config_path("methods", cdir), vcs)
    settings = config.load_settings(config.config_path("settings", cdir))
    add_real_faces(root, settings, vcs)
    all_cells = cells.load_cells(config.config_path("cells", cdir), vcs, ms)
    cur = cells.current_cells(all_cells)
    # 선택된 방법 (요약, final 만 센다) 의 현재 셀
    app = backend.create_app(root, config_dir=cdir, registry_path=info["registry_path"])
    ctx = app.state.ctx
    summ = ctx.summary(ctx.registry())
    chosen = {vc: v["chosen"]["cell"] for vc, v in summ["visible_changes"].items() if v["chosen"]}
    other_p03 = next(c for c in cur if cur[c]["visible_change"] == "P-03" and c != chosen["P-03"])
    doc = manifest.load(root)
    names = {
        "p03": add_real_record(root, doc, REAL1, cur[chosen["P-03"]], 1)["id"],
        "p03_other": add_real_record(root, doc, REAL1, cur[other_p03], 2)["id"],
        "p01": add_real_record(root, doc, REAL1, cur[chosen["P-01"]], 3)["id"],
        "p06": add_real_record(root, doc, REAL1, cur[chosen["P-06"]], 4)["id"],
        "r2_p03": add_real_record(root, doc, REAL2, cur[chosen["P-03"]], 5)["id"],
    }
    manifest.save(doc, root)
    set_real_answers(info["ratings_path"], {names["p03"]: ("real", "yes"), names["p03_other"]: ("real", "yes"),
                                            names["p01"]: ("real", "no"), names["p06"]: ("real", "not_sure"),
                                            names["r2_p03"]: ("real", "yes")})
    BASE.update(info=info, names=names, chosen=chosen, other_p03=other_p03)


def tearDownModule():
    for t in TEMPS:
        remove_temp_root(t)


def treatment_of(vc_id):
    vcs = config.load_visible_changes()
    return vcs[vc_id]["treatment"]


class Base(unittest.TestCase):
    """테스트마다 가상 루트 사본 + 진짜 uvicorn 서버 + 로그인한 가상 계정."""
    switch = True

    def setUp(self):
        t = make_temp_root("sim-t6-copy-")
        TEMPS.append(t)
        self.root = t / "full"
        shutil.copytree(BASE["info"]["root"], self.root)
        self.cdir = self.root / "config"
        self.ratings_path = paths.ratings_path(self.root)
        self.names = BASE["names"]
        self.set_settings(show_real_faces=self.switch)
        self.srv = A.Server(str(self.root), config_dir=str(self.cdir),
                            registry_path=str(self.root / registry.REGISTRY_FILE))
        self.c = self.srv.signed_in_client()

    def tearDown(self):
        self.srv.close()

    def set_settings(self, **kw):
        p = self.cdir / "simulator_config.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc.update(kw)
        p.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")

    def safety_on(self):
        self.srv.ctx.sessions.get(self.c.cookies[A.agent_routes.COOKIE_NAME]).safety = True

    def get(self, path):
        return self.c.json(path)

    def faces(self):
        st, d = self.get("/api/sim/faces")
        self.assertEqual(st, 200)
        return d["faces"]

    def real_paths(self, face_id=REAL1, treatment=None):
        t = treatment or treatment_of("P-03")
        base = "/api/sim/faces/%s" % face_id
        return [base + "/thumb", base, base + "/treatments/" + t, base + "/treatments/%s/front/original" % t,
                base + "/treatments/%s/front/illustration" % t]

    def detail(self, face_id=REAL1):
        st, d = self.get("/api/sim/faces/%s" % face_id)
        self.assertEqual(st, 200, d)
        return d, {t["treatment"]: t for t in d["treatments"]}

    def png(self, path):
        st, _, body = self.c.req(path)
        self.assertEqual(st, 200, path)
        return np.asarray(Image.open(io.BytesIO(body)).convert("RGB"))


# ---------------- 설정 ----------------
class SettingsTest(unittest.TestCase):
    def test_committed_template_is_off(self):
        raw = json.loads((SIM_DIR / "simulator_config.json").read_text(encoding="utf-8"))
        self.assertIs(raw["show_real_faces"], False)
        self.assertIsNone(raw["real_run_minutes"])
        self.assertNotIn("real_override_cells", raw)   # 덮어쓰기는 작업 사본에만
        s = config.load_settings()
        self.assertFalse(config.show_real_faces(s))
        self.assertIsNone(config.real_run_minutes(s))

    def test_missing_keys_default_off(self):
        with temp_data_root("sim-t6-cfg-") as t:
            raw = json.loads((SIM_DIR / "simulator_config.json").read_text(encoding="utf-8"))
            for k in ("show_real_faces", "real_run_minutes"):
                raw.pop(k)
            p = Path(t) / "simulator_config.json"
            p.write_text(json.dumps(raw), encoding="utf-8")
            s = config.load_settings(p)
            self.assertIs(s["show_real_faces"], False)
            self.assertIsNone(s["real_run_minutes"])
            self.assertEqual(s["real_override_cells"], {})
            self.assertFalse(config.show_real_faces(s))
            self.assertEqual(config.real_override_cells(s, REAL1), {})

    def test_values_are_checked(self):
        base = config.load_settings()
        ok = dict(base, show_real_faces=True, real_run_minutes=12.5,
                  real_override_cells={"_note": "x", REAL1: {"_note": "y", "P-03": "P-03.A"}})
        s = config.validate_settings(ok)
        self.assertTrue(config.show_real_faces(s))
        self.assertEqual(config.real_run_minutes(s), 12.5)
        self.assertEqual(config.real_override_cells(s, REAL1), {"P-03": "P-03.A"})
        bad = [("show_real_faces", "yes"), ("show_real_faces", 1), ("real_run_minutes", 0),
               ("real_run_minutes", -3), ("real_run_minutes", "5"), ("real_run_minutes", True),
               ("real_override_cells", []), ("real_override_cells", {REAL1: "P-03.A"}),
               ("real_override_cells", {REAL1: {"P-03": ""}}), ("real_override_cells", {REAL1: {"P-03": 3}})]
        for k, v in bad:
            with self.assertRaises(config.ConfigError, msg=(k, v)) as cm:
                config.validate_settings(dict(base, **{k: v}))
            self.assertIn(k, str(cm.exception))


# ---------------- AC-8: 스위치 꺼짐 ----------------
class SwitchOff(Base):
    switch = False

    def test_not_listed_and_every_route_404(self):
        ids = [f["face_id"] for f in self.faces()]
        self.assertEqual(ids, SAMPLE_IDS)
        for fid in (REAL1, REAL2):
            for path in self.real_paths(fid):
                st, _, body = self.c.req(path)
                self.assertEqual((st, json.loads(body)["error"]), (NOT_FOUND, "error.E_UNKNOWN_FACE"), path)

    def test_key_absent_is_off(self):
        p = self.cdir / "simulator_config.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc.pop("show_real_faces")
        p.write_text(json.dumps(doc), encoding="utf-8")
        self.assertEqual([f["face_id"] for f in self.faces()], SAMPLE_IDS)
        st, d = self.get("/api/sim/faces/%s" % REAL1)
        self.assertEqual((st, d["error"]), (404, "error.E_UNKNOWN_FACE"))


# ---------------- AC-8: 스위치 켜짐 ----------------
class SwitchOn(Base):
    def test_listed_after_samples_with_keys_and_views(self):
        faces = self.faces()
        self.assertEqual([f["face_id"] for f in faces], SAMPLE_IDS + [REAL1, REAL2])
        r1, r2 = faces[3], faces[4]
        self.assertEqual(r1, {"face_id": REAL1, "kind": "real", "number": 1, "name_key": "real.name",
                              "badge_key": "real.badge", "label_key": "label.real_original", "views": ["front"],
                              "thumb": "/api/sim/faces/%s/thumb" % REAL1})
        self.assertEqual((r2["number"], r2["views"]), (2, ["front", "profile"]))
        # 이름 키는 {number} 를 받는다 (사람 이름이나 id 가 아니다)
        for lang in ("ko", "en"):
            self.assertIn("{number}", STRINGS[lang]["real.name"])
            self.assertNotIn("real-", STRINGS[lang]["real.name"])

    def test_real_before_built_face(self):
        bf = {"built_face_id": BUILT_ID}
        with mock.patch.object(backend.builder_store, "load_built_face", lambda *a, **k: bf):
            faces = self.faces()
        self.assertEqual([f["face_id"] for f in faces], SAMPLE_IDS + [REAL1, REAL2, BUILT_ID])
        self.assertEqual(faces[-1]["kind"], "built")

    def test_detail_shape(self):
        d, by = self.detail()
        for k, v in {"face_id": REAL1, "kind": "real", "number": 1, "name_key": "real.name",
                     "badge_key": "real.badge", "label_key": "label.real_original", "views": ["front"],
                     "safety_path": False}.items():
            self.assertEqual(d[k], v, k)
        self.assertEqual(d["available"], sum(1 for t in d["treatments"] if t["state"] == "available"))
        for t in d["treatments"]:
            self.assertEqual(list(t["views"]), ["front"])   # 정면만 있는 얼굴
            self.assertIs(t["placeholder"], False)
            self.assertIsNone(t["badge_key"])
        d2, _ = self.detail(REAL2)
        for t in d2["treatments"]:
            self.assertEqual(list(t["views"]), ["front", "profile"])

    def test_thumb_uses_real_photo_label(self):
        img = face_input.load_face_input(REAL1, root=self.root, view="front")["image"]
        got = self.png("/api/sim/faces/%s/thumb" % REAL1)
        want = labels.add_label(img, labels.REAL_ORIGINAL, STRINGS)[0]
        sample_label = labels.add_label(img, "original", STRINGS)[0]
        self.assertTrue(np.array_equal(got, want))
        self.assertFalse(np.array_equal(got, sample_label))
        # 샘플 얼굴 썸네일은 그대로 label.original
        simg = face_input.load_face_input("face-02", root=self.root, view="front")["image"]
        self.assertTrue(np.array_equal(self.png("/api/sim/faces/face-02/thumb"),
                                       labels.add_label(simg, "original", STRINGS)[0]))

    def test_unknown_or_unapproved_real_id_404(self):
        st, d = self.get("/api/sim/faces/real-09")
        self.assertEqual((st, d["error"]), (404, "error.E_UNKNOWN_FACE"))


# ---------------- AC-9: 안전 경로 ----------------
class SafetyPath(Base):
    def test_hidden_and_every_route_403(self):
        self.safety_on()
        self.assertEqual([f["face_id"] for f in self.faces()], SAMPLE_IDS)
        for fid in (REAL1, REAL2):
            for path in self.real_paths(fid):
                st, _, body = self.c.req(path)
                self.assertEqual((st, json.loads(body)["error"]), SAFETY, path)
        # 샘플 얼굴 상세는 예전 그대로 (안전 경로 모양)
        st, d = self.get("/api/sim/faces/face-02")
        self.assertEqual((st, d["safety_path"]), (200, True))


# ---------------- AC-10, AC-11, AC-12: 보여 줄 그림 ----------------
class Availability(Base):
    def test_yes_available_others_neutral(self):
        d, by = self.detail()
        p03, p01, p06 = treatment_of("P-03"), treatment_of("P-01"), treatment_of("P-06")
        self.assertEqual(by[p03]["state"], "available")
        self.assertIsNone(by[p03]["reason_key"])
        for t in (p01, p06):   # 답이 no, not_sure
            self.assertEqual((by[t]["state"], by[t]["reason_key"]), ("no_example", "fit.reason.no_example"), t)
        st, d = self.get("/api/sim/faces/%s/treatments/%s" % (REAL1, p01))
        self.assertEqual((st, d["error"], d["state"]), (404, "error.E_UNKNOWN_TREATMENT", "no_example"))

    def assert_p03_unavailable(self):
        _, by = self.detail()
        t = by[treatment_of("P-03")]
        self.assertEqual((t["state"], t["reason_key"]), ("no_example", "fit.reason.no_example"))
        st, _, _ = self.c.req("/api/sim/faces/%s/treatments/%s/front/illustration" % (REAL1, treatment_of("P-03")))
        self.assertEqual(st, 404)

    def test_missing_rating_unavailable(self):
        doc = json.loads(self.ratings_path.read_text(encoding="utf-8"))
        del doc["entries"][self.names["p03"]]
        self.ratings_path.write_text(json.dumps(doc), encoding="utf-8")
        self.assert_p03_unavailable()

    def test_rating_no_and_not_sure_unavailable(self):
        for ans in ("no", "not_sure"):
            set_real_answers(self.ratings_path, {self.names["p03"]: ("real", ans)})
            self.assert_p03_unavailable()

    def test_archived_record_unavailable(self):
        doc = manifest.load(self.root)
        manifest.get(doc, self.names["p03"])[manifest.ARCHIVED_FACE] = "archive-fictional-1"
        manifest.save(doc, self.root)
        self.assert_p03_unavailable()

    def test_final_kind_record_unavailable(self):
        # 같은 셀의 final 기록 (final "예") 이어도 real 얼굴에는 보이지 않는다
        doc = manifest.load(self.root)
        rec = manifest.get(doc, self.names["p03"])
        rec["kind"] = manifest.FINAL
        manifest.save(doc, self.root)
        r = json.loads(self.ratings_path.read_text(encoding="utf-8"))
        r["entries"][self.names["p03"]]["round"] = "final"
        self.ratings_path.write_text(json.dumps(r), encoding="utf-8")
        self.assert_p03_unavailable()

    def test_missing_file_unavailable(self):
        rec = manifest.get(manifest.load(self.root), self.names["p03"])
        manifest.file_path(rec, "overlay", self.root, "front").unlink()
        self.assert_p03_unavailable()

    def test_override_cell_used_instead_of_chosen(self):
        t = treatment_of("P-03")
        url = "/api/sim/faces/%s/treatments/%s/front/illustration" % (REAL1, t)
        chosen_rec = manifest.get(manifest.load(self.root), self.names["p03"])
        other_rec = manifest.get(manifest.load(self.root), self.names["p03_other"])
        read = lambda rec: np.asarray(Image.open(manifest.file_path(rec, "illustration", self.root, "front")).convert("RGB"))  # noqa: E731
        self.assertTrue(np.array_equal(self.png(url), read(chosen_rec)))
        # 덮어쓰기: 다른 P-03 셀 -> 그 셀의 real 기록
        self.set_settings(real_override_cells={REAL1: {"P-03": BASE["other_p03"]}})
        self.assertTrue(np.array_equal(self.png(url), read(other_rec)))
        # 덮어쓰기 셀의 기록이 "예"가 아니면 선택된 방법으로 돌아가지 않고 no_example
        set_real_answers(self.ratings_path, {self.names["p03_other"]: ("real", "no")})
        self.assert_p03_unavailable()
        # 다른 보이는 변화의 셀이나 없는 셀은 쓰지 않는다 (no_example)
        for bad in (BASE["chosen"]["P-01"], "P-03.NOPE"):
            set_real_answers(self.ratings_path, {self.names["p03_other"]: ("real", "yes")})
            self.set_settings(real_override_cells={REAL1: {"P-03": bad}})
            self.assert_p03_unavailable()
        # 다른 얼굴의 덮어쓰기는 이 얼굴에 영향이 없다
        self.set_settings(real_override_cells={REAL2: {"P-03": BASE["other_p03"]}})
        self.assertTrue(np.array_equal(self.png(url), read(chosen_rec)))

    def test_placeholders_never_consulted(self):
        def boom(*a, **k):
            raise AssertionError("placeholders must not be used for a real face")
        with mock.patch.object(self.srv.ctx.placeholders, "valid_records", boom):
            st, d = self.get("/api/sim/faces/%s" % REAL1)
            self.assertEqual(st, 200)
            st, d = self.get("/api/sim/faces/%s/treatments/%s" % (REAL1, treatment_of("P-03")))
            self.assertEqual(st, 200)

    def test_treatment_detail_front_only_and_profile_404(self):
        t = treatment_of("P-03")
        st, d = self.get("/api/sim/faces/%s/treatments/%s" % (REAL1, t))
        self.assertEqual(st, 200, d)
        base = "/api/sim/faces/%s/treatments/%s" % (REAL1, t)
        self.assertEqual(d["views"], {"front": {"original": base + "/front/original",
                                                "illustration": base + "/front/illustration"}})
        self.assertEqual(d["label_keys"], {"original": "label.real_original", "illustration": "label.result"})
        self.assertEqual((d["kind"], d["number"], d["name_key"], d["badge_key"]),
                         ("real", 1, "real.name", "real.badge"))
        self.assertEqual(list(d["views"]), list(next(x for x in self.detail()[0]["treatments"]
                                                     if x["treatment"] == t)["views"]))
        for kind in ("original", "illustration", "outline"):
            st, _, _ = self.c.req(base + "/profile/" + kind)
            self.assertEqual(st, 404, kind)
        st, _, _ = self.c.req(base + "/front/outline")
        self.assertEqual(st, 404)
        # 두 장면 얼굴은 두 장면 링크, 측면 그림도 나온다
        st, d2 = self.get("/api/sim/faces/%s/treatments/%s" % (REAL2, t))
        self.assertEqual(list(d2["views"]), ["front", "profile"])
        self.png("/api/sim/faces/%s/treatments/%s/profile/illustration" % (REAL2, t))

    def test_original_has_real_label_and_illustration_has_result_label(self):
        t = treatment_of("P-03")
        base = "/api/sim/faces/%s/treatments/%s/front/" % (REAL1, t)
        img = face_input.load_face_input(REAL1, root=self.root, view="front")["image"]
        orig = self.png(base + "original")
        self.assertTrue(np.array_equal(orig, labels.add_label(img, labels.REAL_ORIGINAL, STRINGS)[0]))
        self.assertFalse(np.array_equal(orig, labels.add_label(img, "original", STRINGS)[0]))
        ill = self.png(base + "illustration")
        h = ill.shape[0] - labels.STRIP_H
        want_strip = labels.add_label(ill[:h], "result", STRINGS)[0][h:]
        self.assertTrue(np.array_equal(ill[h:], want_strip))


# ---------------- US 40: 채팅 에이전트의 그림 제안 ----------------
class OpenTarget(Base):
    def test_open_target_never_returns_a_real_face(self):
        ph = self.srv.ctx.placeholders
        # 샘플 얼굴 목록 (face_states) 에는 실제 인물 얼굴이 없다
        ids = [fid for fid, _ in ph.face_states()]
        self.assertEqual(ids, SAMPLE_IDS)
        for vc in ("P-01", "P-03", "P-06", "P-07"):
            tgt = ph.open_target(treatment_of(vc))
            self.assertTrue(tgt is None or tgt[0] in SAMPLE_IDS, tgt)

    def test_only_real_face_available_gives_no_target(self):
        # 샘플 얼굴의 final "예" 를 모두 지운다 -> 선택된 방법 없음. 덮어쓰기로 real 얼굴만 available
        r = json.loads(self.ratings_path.read_text(encoding="utf-8"))
        r["entries"] = {k: v for k, v in r["entries"].items() if v["round"] != "final"}
        self.ratings_path.write_text(json.dumps(r), encoding="utf-8")
        self.set_settings(real_override_cells={REAL1: {"P-03": BASE["chosen"]["P-03"]}})
        t = treatment_of("P-03")
        _, by = self.detail()
        self.assertEqual(by[t]["state"], "available")
        self.assertIsNone(self.srv.ctx.placeholders.open_target(t))
        self.assertFalse(self.srv.ctx.placeholders.illustratable(t))

    def test_open_target_skips_real_ids_even_if_fed(self):
        item = {"treatment": "lip_filler", "state": "available"}
        p = placeholders.Placeholders(root=self.root, face_states=lambda: [(REAL1, [(item, {"id": "x"})])])
        self.assertIsNone(p.open_target("lip_filler"))

    def test_real_record_never_a_placeholder(self):
        f = self.root / "placeholders.json"
        f.write_text(json.dumps({"_note": FICTIONAL, "placeholders": {"P-03": self.names["r2_p03"]}}),
                     encoding="utf-8")
        p = placeholders.Placeholders(f, root=self.root)
        vcs = config.load_visible_changes(config.config_path("visible_changes", self.cdir))
        with self.assertLogs("simulator.placeholders", level="WARNING") as cm:
            self.assertEqual(p.valid_records(vcs, manifest.load(self.root)), {})
        self.assertIn("not a tuning or final record", "\n".join(cm.output))


if __name__ == "__main__":
    unittest.main()

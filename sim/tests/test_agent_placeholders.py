"""T7 (채팅 에이전트): 시뮬레이터 경로의 임시 예시 그림 (placeholder illustration, ADR 0011). AC-C17.

모든 데이터는 simulator.fixture 가 임시 폴더에 만든 가상(FICTIONAL) 데이터다. 임시 예시 목록도 임시 파일이다
(진짜 sim/placeholders.json 은 건드리지 않는다). 서버는 진짜 uvicorn 을 127.0.0.1 빈 포트에 띄우고 로그인해서 부른다.

- "empty" 시나리오: 평가 파일이 없어서 선택된 방법이 하나도 없다 -> 임시 예시가 보인다.
  P-03 (lip_filler) -> P-03.A 의 face-02 최종 기록, P-07 (contouring) -> face-05 의 조정 기록 (조정 라운드도 된다).
- "full" 시나리오: lip_filler 에 선택된 방법이 있다 -> 같은 임시 예시는 무시된다.
"""
import json
import logging
import shutil
import unittest
from pathlib import Path

import agent_support
from agent_support import Server, make_temp_root, remove_temp_root

from simulator import cells, config, fixture, manifest

VIEWS = ("front", "profile")
KINDS = ("original", "illustration")                              # ADR 0014: 시뮬레이터 탭에 윤곽선 없음
FILE_KIND = {"original": "original", "illustration": "illustration"}
TEMPS = []
ROOTS = {}


def new_temp():
    t = make_temp_root("sim-t7-ph-")
    TEMPS.append(t)
    return t


def setUpModule():
    base = new_temp()
    for scen in fixture.SCENARIOS:
        ROOTS[scen] = agent_support.fixture_root(base, scen)


def tearDownModule():
    for t in TEMPS:
        remove_temp_root(t)


def write_list(entries):
    """임시 예시 목록 파일 (임시 폴더) -> 경로."""
    p = new_temp() / "placeholders.json"
    p.write_text(json.dumps({"_note": "FICTIONAL test list", "placeholders": entries}), encoding="utf-8")
    return p


def by_treatment(client, face_id):
    st, d = client.json("/api/sim/faces/%s" % face_id)
    assert st == 200, (st, d)
    return {t["treatment"]: t for t in d["treatments"]}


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


def forbidden_words(info, extra=()):
    """시뮬레이터 응답에 나오면 안 되는 글자: 방법 id, 방법 이름(ko/en, 키), 프롬프트, 시드, 예시 그림 id."""
    vcs = config.load_visible_changes(config.config_path("visible_changes", info["config_dir"]))
    methods = config.load_methods(config.config_path("methods", info["config_dir"]), vcs)
    all_cells = cells.load_cells(config.config_path("cells", info["config_dir"]), vcs, methods)
    real = config.load_methods()
    strings = config.load_strings()
    words = set(extra)
    for mid in set(methods) | set(real):
        key = (methods.get(mid) or real.get(mid))["name_key"]
        words |= {strings["ko"][key], strings["en"][key], key}
        if len(mid) > 1:
            words.add(mid)
    for c in all_cells:
        for v in VIEWS:
            p = cells.prompt_for(c, v)
            if p:
                words |= {p, p + fixture.EARLIER}
    for r in manifest.load(info["root"])["records"]:
        words.add(r["id"])                      # 예시 그림 id (임시 예시 포함)
        for v in VIEWS:
            seed = manifest.view_record(r, v).get("seed")
            if seed is not None and len(str(seed)) >= 4:   # 짧은 숫자는 다른 값과 겹칠 수 있어 뺀다
                words.add(str(seed))
    words |= {"2101", "2102", "3101", "3102"}   # 설정의 시드 값
    return words, set(methods) | set(real)


def simulator_responses(client, face_ids):
    """시뮬레이터 경로의 모든 JSON 응답 (경로, 상태, 본문 글자). 없는 얼굴, 없는 시술, 404 그림도 부른다."""
    out = []
    st, _, b = client.req("/api/sim/faces")
    out.append(("/api/sim/faces", st, b.decode("utf-8")))
    treatments = {v["treatment"] for v in config.load_visible_changes().values()} | {"nothing"}
    for fid in face_ids:
        st, _, b = client.req("/api/sim/faces/%s" % fid)
        out.append(("/api/sim/faces/%s" % fid, st, b.decode("utf-8")))
        for t in sorted(treatments):
            path = "/api/sim/faces/%s/treatments/%s" % (fid, t)
            st, _, b = client.req(path)
            out.append((path, st, b.decode("utf-8")))
            for view in VIEWS:
                st, _, b = client.req(path + "/%s/illustration" % view)
                if st != 200:
                    out.append((path + "/%s/illustration" % view, st, b.decode("utf-8")))
    return out


class PlaceholderShownTest(unittest.TestCase):
    """AC-C17 1, 2: 선택된 방법이 없을 때 임시 예시가 그 얼굴에서만 available."""

    @classmethod
    def setUpClass(cls):
        cls.info = ROOTS["empty"]
        names = cls.info["records"]
        cls.lip_id = names["P-03.A.v1.face-02"]                 # 최종 라운드 기록
        cls.jaw_id = names["tuning.4.P-07.QWEN21.v2"]           # 조정 라운드 기록 (face-05)
        cls.list_path = write_list({"P-03": cls.lip_id, "P-07": cls.jaw_id})
        cls.srv = Server(cls.info["root"], placeholders_path=cls.list_path)
        cls.c = cls.srv.signed_in_client()

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def test_available_on_the_placeholders_face_with_badge(self):
        for face_id, treatment in (("face-02", "lip_filler"), ("face-05", "contouring")):
            t = by_treatment(self.c, face_id)[treatment]
            self.assertEqual((t["state"], t["state_key"], t["reason_key"]), ("available", "state.available", None))
            self.assertIs(t["placeholder"], True)
            self.assertEqual(t["badge_key"], "label.placeholder")
            for view in VIEWS:
                self.assertEqual(t["views"][view]["state"], "available")

    def test_no_example_on_other_fitting_faces(self):
        for face_id, treatment in (("face-05", "lip_filler"), ("face-06", "lip_filler"), ("face-06", "contouring")):
            t = by_treatment(self.c, face_id)[treatment]
            self.assertEqual((t["state"], t["reason_key"]), ("no_example", "fit.reason.no_example"), face_id)
            self.assertIs(t["placeholder"], False)
            self.assertIsNone(t["badge_key"])
            st, d = self.c.json("/api/sim/faces/%s/treatments/%s" % (face_id, treatment))
            self.assertEqual((st, d["error"], d["state"]), (404, "error.E_UNKNOWN_TREATMENT", "no_example"))
            for view in VIEWS:
                for kind in KINDS:
                    path = "/api/sim/faces/%s/treatments/%s/%s/%s" % (face_id, treatment, view, kind)
                    self.assertEqual(self.c.req(path)[0], 404, path)

    def test_fit_rules_still_apply(self):
        # face-02 는 턱이 narrow -> 임시 예시가 있어도 contouring 은 does_not_fit
        t = by_treatment(self.c, "face-02")["contouring"]
        self.assertEqual((t["state"], t["reason_key"]), ("does_not_fit", "fit.reason.jaw.narrow"))
        self.assertIs(t["placeholder"], False)

    def test_only_placeholder_treatments_are_listed_without_a_chosen_method(self):
        for face_id in fixture.RATED:
            self.assertEqual(set(by_treatment(self.c, face_id)), {"lip_filler", "contouring"}, face_id)

    def test_treatment_routes_serve_the_placeholder_images_with_normal_labels(self):
        mdoc = manifest.load(self.info["root"])
        for face_id, treatment, rid in (("face-02", "lip_filler", self.lip_id),
                                        ("face-05", "contouring", self.jaw_id)):
            rec = manifest.get(mdoc, rid)
            st, d = self.c.json("/api/sim/faces/%s/treatments/%s" % (face_id, treatment))
            self.assertEqual(st, 200)
            self.assertEqual(d["label_keys"], {"original": "label.original",   # ADR 0014
                                               "illustration": "label.result"})
            self.assertEqual((d["placeholder"], d["badge_key"]), (True, "label.placeholder"))
            for view in VIEWS:
                self.assertEqual(set(d["views"][view]), set(KINDS))
                for kind, url in d["views"][view].items():
                    # 주소는 얼굴과 시술뿐 (예시 그림 id 없음)
                    self.assertEqual(url, "/api/sim/faces/%s/treatments/%s/%s/%s" % (face_id, treatment, view, kind))
                    st, headers, b = self.c.req(url)
                    self.assertEqual((st, headers.get("content-type")), (200, "image/png"))
                    want = manifest.file_path(rec, FILE_KIND[kind], self.info["root"], view).read_bytes()
                    self.assertEqual(b, want, (treatment, view, kind))

    def test_region_wording_keys_unchanged(self):
        vcs = config.load_visible_changes()
        st, d = self.c.json("/api/sim/faces/face-02/treatments/lip_filler")
        self.assertEqual(st, 200)
        # ADR 0014: 응답에서 region_caption_key 는 빠졌다 (부위 설명은 region_note_key 만)
        self.assertNotIn("region_caption_key", d)
        self.assertEqual((d["region_key"], d["region_note_key"]),
                         (vcs["P-03"]["region_key"], "region.note"))
        strings = config.load_strings()
        self.assertIn("areas where people commonly ask about this procedure", strings["en"]["region.note"].lower())
        # ADR 0014: 표시된 곳 문구 키는 지웠다
        self.assertNotIn("region.caption", strings["en"])
        self.assertNotIn("region.caption", strings["ko"])

    def test_open_target_and_illustratable(self):
        ph = self.srv.ctx.placeholders
        self.assertEqual(ph.open_target("lip_filler"), ("face-02", "lip_filler"))
        self.assertEqual(ph.open_target("contouring"), ("face-05", "contouring"))
        self.assertTrue(ph.illustratable("lip_filler"))
        self.assertTrue(ph.illustratable("contouring"))
        for t in ("double_eyelid", "rhinoplasty", "ultherapy_thermage", "nothing"):
            self.assertIsNone(ph.open_target(t), t)
            self.assertFalse(ph.illustratable(t), t)

    def test_no_method_prompt_round_or_seed_in_any_simulator_response(self):
        words, mids = forbidden_words(self.info, extra=(self.lip_id, self.jaw_id))
        responses = simulator_responses(self.c, fixture.RATED + ["face-practice", "face-01"])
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
                      '"version"', '"kind"', '"id"', "tuning", "final", "practice"):
                self.assertNotIn(k, text, (path, k))


class ChosenMethodWinsTest(unittest.TestCase):
    """AC-C17 3: 선택된 방법이 있으면 임시 예시는 무시된다."""

    def test_placeholder_ignored_when_a_chosen_method_exists(self):
        info = ROOTS["full"]
        # face-06 의 P-03.A 기록 (ok, 평가 전). 선택된 방법(P-03.FLUX3K)에서 face-06 은 최종 답 no -> no_example
        rid = info["records"]["P-03.A.v1.face-06"]
        with Server(info["root"], placeholders_path=write_list({"P-03": rid})) as srv:
            c = srv.signed_in_client()
            t6 = by_treatment(c, "face-06")["lip_filler"]
            self.assertEqual((t6["state"], t6["reason_key"]), ("no_example", "fit.reason.no_example"))
            for face_id in fixture.RATED:
                for t in by_treatment(c, face_id).values():
                    self.assertIs(t["placeholder"], False, (face_id, t["treatment"]))
                    self.assertIsNone(t["badge_key"])
            for view in VIEWS:
                self.assertEqual(c.req("/api/sim/faces/face-06/treatments/lip_filler/%s/illustration" % view)[0], 404)
            # 선택된 방법의 "예" 그림은 그대로 (face-02)
            t2 = by_treatment(c, "face-02")["lip_filler"]
            self.assertEqual((t2["state"], t2["placeholder"]), ("available", False))
            self.assertEqual(srv.ctx.placeholders.open_target("lip_filler"), ("face-02", "lip_filler"))
            self.assertIsNone(srv.ctx.placeholders.open_target("ultherapy_thermage"))
            # 응답에 그 임시 예시 id 나 방법 정보가 없다
            words, _ = forbidden_words(info, extra=(rid,))
            for path, st, text in simulator_responses(c, fixture.RATED):
                for w in words:
                    self.assertNotIn(w, text, (path, w))


class InvalidEntriesTest(unittest.TestCase):
    """쓸 수 없는 항목은 경고 한 줄과 함께 무시된다. 멈추지 않는다."""

    def check_ignored(self, root, entries, expect_in_log):
        with Server(root, placeholders_path=write_list(entries)) as srv:
            c = srv.signed_in_client()
            with self.assertLogs("simulator.placeholders", level=logging.WARNING) as cm:
                lists = {fid: by_treatment(c, fid) for fid in fixture.RATED}
            text = "\n".join(cm.output)
            for want in expect_in_log:
                self.assertIn(want, text)
            for fid, items in lists.items():
                self.assertEqual(items, {}, fid)          # 선택된 방법도 쓸 만한 임시 예시도 없다
            self.assertIsNone(srv.ctx.placeholders.open_target("lip_filler"))
            self.assertEqual(c.req("/api/sim/faces/face-02/treatments/lip_filler/front/illustration")[0], 404)

    def test_unknown_illustration_failed_record_and_mismatch_are_ignored(self):
        info = ROOTS["empty"]
        names = info["records"]
        entries = {"P-03": "ffffffffffffffff",                             # 모르는 그림
                   "P-06": names["tuning.5.P-06.FLUX2K4.v1"],             # 실패한 기록
                   "P-01": names["P-03.A.v1.face-02"]}                    # 다른 보이는 변화의 그림
        self.check_ignored(info["root"], entries,
                           ("P-03: illustration ffffffffffffffff is not in the manifest",
                            "P-06: illustration %s did not succeed" % names["tuning.5.P-06.FLUX2K4.v1"],
                            "P-01: illustration %s shows a different visible change" % names["P-03.A.v1.face-02"]))

    def test_missing_profile_file_is_ignored(self):
        info = ROOTS["empty"]
        root = new_temp() / "copy"
        shutil.copytree(info["root"], root)
        rid = info["records"]["P-03.A.v1.face-02"]
        rec = manifest.get(manifest.load(root), rid)
        manifest.file_path(rec, "illustration", root, "profile").unlink()   # 측면 그림을 지운다
        self.check_ignored(root, {"P-03": rid}, ("P-03: illustration %s is missing a front or profile" % rid,))

    def test_unknown_visible_change_is_ignored_but_others_still_work(self):
        info = ROOTS["empty"]
        rid = info["records"]["P-03.A.v1.face-02"]
        with Server(info["root"], placeholders_path=write_list({"P-99": rid, "P-03": rid})) as srv:
            c = srv.signed_in_client()
            with self.assertLogs("simulator.placeholders", level=logging.WARNING) as cm:
                t = by_treatment(c, "face-02")["lip_filler"]
            self.assertIn("P-99: unknown visible change id", "\n".join(cm.output))
            self.assertEqual((t["state"], t["placeholder"]), ("available", True))

    def test_broken_or_missing_list_file_means_no_placeholders(self):
        info = ROOTS["empty"]
        bad = new_temp() / "placeholders.json"
        bad.write_text("{not json", encoding="utf-8")
        for path in (bad, new_temp() / "missing.json"):
            with Server(info["root"], placeholders_path=path) as srv:
                c = srv.signed_in_client()
                with self.assertLogs("simulator.placeholders", level=logging.WARNING):
                    st, d = c.json("/api/sim/faces/face-02")
                self.assertEqual((st, d["treatments"]), (200, []))

    def test_one_bad_illustration_id_drops_only_that_entry(self):
        # 형식이 틀린 예시 그림 id 하나 때문에 목록 전체가 버려지면 안 된다: 그 항목만 경고하고 버린다
        info = ROOTS["empty"]
        rid = info["records"]["P-03.A.v1.face-02"]
        bad_ids = {"P-01": None, "P-06": 7, "P-08": "", "P-07": "x" * 129}
        for vc_id, bad in list(bad_ids.items()) + [("P-07", "../x"), ("P-07", "a/b")]:
            with self.subTest(bad=bad):
                with Server(info["root"], placeholders_path=write_list({"P-03": rid, vc_id: bad})) as srv:
                    c = srv.signed_in_client()
                    with self.assertLogs("simulator.placeholders", level=logging.WARNING) as cm:
                        t = by_treatment(c, "face-02")
                    self.assertIn("%s: illustration id must be" % vc_id, "\n".join(cm.output))
                    self.assertEqual(set(t), {"lip_filler"})
                    self.assertEqual((t["lip_filler"]["state"], t["lip_filler"]["placeholder"]), ("available", True))

    def test_deeply_nested_file_is_a_warning_not_a_500(self):
        info = ROOTS["empty"]
        deep = new_temp() / "placeholders.json"
        deep.write_text('{"placeholders": ' + "[" * 100000 + "]" * 100000 + "}", encoding="utf-8")
        with Server(info["root"], placeholders_path=deep) as srv:
            c = srv.signed_in_client()
            with self.assertLogs("simulator.placeholders", level=logging.WARNING) as cm:
                st, d = c.json("/api/sim/faces/face-02")
            self.assertEqual((st, d["treatments"]), (200, []))
            self.assertIn("could not read the file", "\n".join(cm.output))
            self.assertIsNone(srv.ctx.placeholders.open_target("lip_filler"))

    def test_malformed_manifest_record_is_ignored_not_a_500(self):
        # 기록 모양이 깨진 그림 (측면 장면 없음, views 가 null, 파일 값이 숫자): 파일이 없는 것으로 보고 버린다
        info = ROOTS["empty"]
        root = new_temp() / "copy"
        shutil.copytree(info["root"], root)
        mdoc = manifest.load(root)
        good = manifest.get(mdoc, info["records"]["P-03.A.v1.face-02"])
        broken = {}
        for name, change in (("noprofile", lambda r: r["views"].pop("profile")),
                             ("nullviews", lambda r: r.update(views=None)),
                             ("numberfile", lambda r: r["views"]["front"]["files"].update(illustration=12345))):
            r = json.loads(json.dumps(good))
            r["id"] = "fict-broken-" + name
            r["face_id"] = "face-99"        # 다른 기록과 섞이지 않게 없는 얼굴
            change(r)
            mdoc["records"].append(r)
            broken[name] = r["id"]
        manifest.save(mdoc, root)
        for name, rid in broken.items():
            with self.subTest(record=name):
                with Server(root, placeholders_path=write_list({"P-03": rid})) as srv:
                    c = srv.signed_in_client()
                    with self.assertLogs("simulator.placeholders", level=logging.WARNING) as cm:
                        st, d = c.json("/api/sim/faces/face-02")
                    self.assertEqual((st, d["treatments"]), (200, []))
                    self.assertIn("P-03: illustration %s is missing a front or profile" % rid, "\n".join(cm.output))

    def test_default_list_is_the_committed_empty_file(self):
        # 기본 목록은 sim/placeholders.json (처음엔 비어 있다: 주인이 채운다)
        with Server(ROOTS["empty"]["root"]) as srv:
            ph = srv.ctx.placeholders
            self.assertEqual(Path(ph.path).name, "placeholders.json")
            self.assertEqual(Path(ph.path).parent.name, "sim")


if __name__ == "__main__":
    unittest.main()

"""비교 방식 기능 T1: /api/sim 시술 상세는 원본과 예시 그림만 준다 (ADR 0014). AC-1, AC-2, AC-3.

모든 데이터는 simulator.fixture 가 임시 폴더에 만든 가상(FICTIONAL) 데이터다. 임시 예시 목록도 임시 파일로 만든다
(진짜 sim/placeholders.json 은 읽지도 고치지도 않는다). 서버는 진짜 uvicorn 을 127.0.0.1 빈 포트에 띄우고
가상 계정으로 로그인해서 부른다.

- AC-1: 장면마다 링크는 정확히 original, illustration. 그림 바이트는 기록의 파일과 같다.
  라벨 키는 정확히 {"original": "label.original", "illustration": "label.result"}. 진짜 그림과 임시 예시 그림 모두.
- AC-2: /api/sim/.../<view>/outline 은 404 error.E_NOT_FOUND. 검토 그림 주소의 outline 은 그대로 200 PNG.
- AC-3: 상세 응답에 region_caption_key 가 없고, region_note_key == "region.note" 와 region_key 는 있다.
"""
import json
import unittest

import agent_support
from agent_support import Server, make_temp_root, remove_temp_root

from simulator import config, fixture, manifest

VIEWS = ("front", "profile")
SIM_KINDS = {"original", "illustration"}
SIM_LABELS = {"original": "label.original", "illustration": "label.result"}
# "full" 시나리오에서 시술마다 선택된 셀의 기록 이름 앞부분 (fixture.py 설명 참고). 뒤에 ".<얼굴>" 이 붙는다.
CHOSEN = {"lip_filler": "P-03.FLUX3K.v1", "double_eyelid": "P-01.QWEN21.v1",
          "rhinoplasty": "P-06.FLUX3K.v1", "contouring": "P-07.QWEN21.v2"}
TEMPS = []
ROOTS = {}


def new_temp():
    t = make_temp_root("sim-cmp-t1-")
    TEMPS.append(t)
    return t


def setUpModule():
    base = new_temp()
    for scen in fixture.SCENARIOS:
        ROOTS[scen] = agent_support.fixture_root(base, scen)


def tearDownModule():
    for t in TEMPS:
        remove_temp_root(t)


def write_placeholder_list(entries):
    """임시 예시 목록 파일을 임시 폴더에 만든다 -> 경로."""
    p = new_temp() / "placeholders.json"
    p.write_text(json.dumps({"_note": "FICTIONAL test list", "placeholders": entries}), encoding="utf-8")
    return p


def available_treatments(client, face_id):
    st, d = client.json("/api/sim/faces/%s" % face_id)
    assert st == 200, (st, d)
    return [t["treatment"] for t in d["treatments"] if t["state"] == "available"]


class DetailChecks:
    """상세 응답 하나를 AC-1, AC-3 기준으로 검사하는 공통 함수."""

    def check_detail(self, client, root, face_id, treatment, rec):
        st, d = client.json("/api/sim/faces/%s/treatments/%s" % (face_id, treatment))
        self.assertEqual(st, 200, (face_id, treatment))
        # AC-1: 라벨 키는 원본, 예시 그림 두 가지뿐
        self.assertEqual(d["label_keys"], SIM_LABELS)
        self.assertEqual(set(d["views"]), set(VIEWS))
        for view in VIEWS:
            # AC-1: 장면마다 링크는 정확히 original, illustration
            self.assertEqual(set(d["views"][view]), SIM_KINDS, (face_id, treatment, view))
            for kind, url in d["views"][view].items():
                st, headers, b = client.req(url)
                self.assertEqual((st, headers.get("content-type")), (200, "image/png"), url)
                # 바이트는 예전처럼 기록의 파일 그대로
                want = manifest.file_path(rec, kind, root, view).read_bytes()
                self.assertEqual(b, want, (face_id, treatment, view, kind))
        # AC-3: 윤곽선 설명 키는 없고, 부위 안내 키와 부위 키는 있다
        self.assertNotIn("region_caption_key", d)
        self.assertEqual(d["region_note_key"], "region.note")
        self.assertIn("region_key", d)
        self.assertTrue(d["region_key"])
        return d


class RealIllustrationTest(unittest.TestCase, DetailChecks):
    """진짜 그림 ("full" 시나리오): 평가한 얼굴마다 볼 수 있는 시술 전부."""

    @classmethod
    def setUpClass(cls):
        cls.info = ROOTS["full"]
        cls.srv = Server(cls.info["root"])
        cls.c = cls.srv.signed_in_client()
        cls.mdoc = manifest.load(cls.info["root"])

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def rec_for(self, face_id, treatment):
        return manifest.get(self.mdoc, self.info["records"]["%s.%s" % (CHOSEN[treatment], face_id)])

    def test_ac1_ac3_every_available_treatment_on_every_rated_face(self):
        checked = 0
        vcs = config.load_visible_changes()
        region_keys = {v["treatment"]: v.get("region_key") for v in vcs.values()}
        for face_id in fixture.RATED:
            for treatment in available_treatments(self.c, face_id):
                d = self.check_detail(self.c, self.info["root"], face_id, treatment,
                                      self.rec_for(face_id, treatment))
                self.assertEqual(d["region_key"], region_keys[treatment])
                checked += 1
        self.assertGreaterEqual(checked, 8)   # 가상 데이터에서 볼 수 있는 (얼굴, 시술) 수는 넉넉히 있다

    def test_ac2_outline_is_not_found_on_the_sim_route(self):
        tried = 0
        for face_id in fixture.RATED:
            for treatment in available_treatments(self.c, face_id):
                for view in VIEWS:
                    path = "/api/sim/faces/%s/treatments/%s/%s/outline" % (face_id, treatment, view)
                    st, d = self.c.json(path)
                    self.assertEqual((st, d["error"]), (404, "error.E_NOT_FOUND"), path)
                    tried += 1
        self.assertGreater(tried, 0)

    def test_ac2_review_route_still_serves_outline(self):
        # 검토 모드 서버의 그림 주소는 outline 을 그대로 준다 (기록의 overlay 파일)
        rid = self.info["records"]["P-03.FLUX3K.v1.face-02"]
        rec = manifest.get(self.mdoc, rid)
        with Server(self.info["root"], review=True) as rs:
            c = rs.signed_in_client()
            for view in VIEWS:
                st, headers, b = c.req("/api/review/images/%s/%s/outline" % (rid, view))
                self.assertEqual((st, headers.get("content-type")), (200, "image/png"))
                self.assertEqual(b, manifest.file_path(rec, "overlay", self.info["root"], view).read_bytes())


class PlaceholderIllustrationTest(unittest.TestCase, DetailChecks):
    """임시 예시 그림 ("empty" 시나리오 + 임시 목록 파일): 같은 규칙을 따른다 (ADR 0011)."""

    @classmethod
    def setUpClass(cls):
        cls.info = ROOTS["empty"]
        cls.lip_id = cls.info["records"]["P-03.A.v1.face-02"]
        cls.list_path = write_placeholder_list({"P-03": cls.lip_id})
        cls.srv = Server(cls.info["root"], placeholders_path=cls.list_path)
        cls.c = cls.srv.signed_in_client()

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def test_ac1_ac3_placeholder_detail(self):
        rec = manifest.get(manifest.load(self.info["root"]), self.lip_id)
        d = self.check_detail(self.c, self.info["root"], "face-02", "lip_filler", rec)
        self.assertEqual((d["placeholder"], d["badge_key"]), (True, "label.placeholder"))

    def test_ac2_placeholder_outline_is_not_found(self):
        for view in VIEWS:
            st, d = self.c.json("/api/sim/faces/face-02/treatments/lip_filler/%s/outline" % view)
            self.assertEqual((st, d["error"]), (404, "error.E_NOT_FOUND"), view)


if __name__ == "__main__":
    unittest.main()

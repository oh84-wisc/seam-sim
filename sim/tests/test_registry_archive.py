"""sample-faces-v2 T1 테스트: 등록부의 보관된 얼굴(archived_faces) 검사, v2 얼굴 프롬프트 읽기.

여기의 얼굴 항목은 모두 가상(FICTIONAL) dict 다. 그림 파일은 만들지도 열지도 않고,
sim/data/ 에는 아무것도 읽거나 쓰지 않는다.
"""
import copy
import hashlib
import re
import unittest

import sim_support as S

from simulator import config, face_prompts_v2, registry
from simulator.config import ConfigError

V2_DOC = S.REPO_ROOT / "docs" / "sample-face-prompts-v2.md"


def h(text):
    return hashlib.sha256(text.encode()).hexdigest()


def view(fid, view_name, sha=None):
    """가상 장면 하나 (FICTIONAL)."""
    v = {"file": registry.view_file_name(fid, view_name), "image_sha256": sha, "face_prompt": S.FICTIONAL,
         "follow_ups": [], "generated_on": None}
    if view_name == "profile":
        v["made_from"] = registry.view_file_name(fid, "front")
    return v


def face(fid, status=None, front_sha=None, profile_sha=None):
    """가상 얼굴 항목 (FICTIONAL). 승인이면 주인 확인 두 개가 true."""
    approved = status == "approved"
    return {"id": fid, "role": "rated", "source": "FICTIONAL test",
            "views": {"front": view(fid, "front", front_sha), "profile": view(fid, "profile", profile_sha)},
            "owner_checks": {"adult_looking": True if approved else None,
                             "not_real_person": True if approved else None},
            "status": status, "note": "",
            "traits": {t: {"value": v[0], "confirmed": False} for t, v in config.TRAIT_VALUES.items()}}


def archived(fid="face-a", date="2026-11-24", **entry_kw):
    """가상 보관 항목: 승인된 옛 얼굴의 사본 (FICTIONAL)."""
    e = face(fid, "approved", h(fid + "-old-front"), h(fid + "-old-profile"))
    e["views"]["front"]["generated_on"] = "2026-10-01"
    e["views"]["front"]["follow_ups"] = ["FICTIONAL follow-up"]
    for k, v in entry_kw.items():
        e[k] = v
    return {"archive_id": "%s@%s" % (fid, date), "face_id": fid, "archived_on": date,
            "folder": "archive/%s-%s" % (fid, date), "entry": e}


def doc(faces=None, archived_faces=None):
    d = {"faces_folder": "sim/data/faces", "faces": faces or [face("face-a"), face("face-b")]}
    if archived_faces is not None:
        d["archived_faces"] = archived_faces
    return d


class ArchivedFacesTest(unittest.TestCase):
    """보관 항목은 살아 있는 얼굴만큼 엄격하게 검사한다 (역할/상태 값만 기록된 그대로)."""

    def rejected(self, d, field):
        with self.assertRaises(ConfigError) as cm:
            registry.validate_registry(d)
        self.assertEqual(cm.exception.field, field)
        self.assertTrue(str(cm.exception).startswith("face_registry.json: " + field + ": "))
        return cm.exception

    def test_missing_key_reads_as_empty_list(self):
        r = registry.validate_registry(doc())
        self.assertEqual(r["archived_faces"], [])
        # 원래 칸은 그대로
        self.assertEqual(list(r["faces"]), ["face-a", "face-b"])
        self.assertEqual(r["faces_folder"], "sim/data/faces")

    def test_empty_list_and_valid_item(self):
        self.assertEqual(registry.validate_registry(doc(archived_faces=[]))["archived_faces"], [])
        items = [archived("face-a"), archived("face-a", "2026-12-01"), archived("face-b")]
        r = registry.validate_registry(doc(archived_faces=items))
        self.assertEqual([a["archive_id"] for a in r["archived_faces"]],
                         ["face-a@2026-11-24", "face-a@2026-12-01", "face-b@2026-11-24"])
        self.assertEqual(set(r["faces"]), {"face-a", "face-b"})

    def test_archive_shares_file_names_with_the_live_face(self):
        # 새 얼굴이 같은 파일 이름(face-a.png)을 다시 쓰고 새 해시를 가져도 된다
        live = face("face-a", "approved", h("new-front"), h("new-profile"))
        registry.validate_registry(doc([live], [archived("face-a")]))

    def test_archived_hash_never_in_a_live_view(self):
        a = archived("face-a")
        live = face("face-a", None, a["entry"]["views"]["front"]["image_sha256"], None)
        e = self.rejected(doc([live], [a]), "archived_faces[0].entry.views.front.image_sha256")
        self.assertIn("face-a front", e.problem)

    def test_not_a_list(self):
        self.rejected(doc(archived_faces={}), "archived_faces")

    def test_exact_fields(self):
        a = archived()
        del a["folder"]
        self.rejected(doc(archived_faces=[a]), "archived_faces[0].folder")
        a = archived()
        a["extra"] = 1
        e = self.rejected(doc(archived_faces=[a]), "archived_faces[0]")
        self.assertIn("extra", e.problem)

    def test_duplicate_archive_id(self):
        e = self.rejected(doc(archived_faces=[archived(), archived()]), "archived_faces[1].archive_id")
        self.assertIn("duplicate", e.problem)

    def test_archive_id_must_be_face_at_date(self):
        a = archived()
        a["archive_id"] = "face-a-2026-11-24"
        self.rejected(doc(archived_faces=[a]), "archived_faces[0].archive_id")
        a = archived()
        a["archive_id"] = "face-b@2026-11-24"
        self.rejected(doc(archived_faces=[a]), "archived_faces[0].archive_id")

    def test_bad_date(self):
        for bad in ("2026/11/24", "24-11-2026", "", None, 20261124):
            a = archived()
            a["archived_on"] = bad
            self.rejected(doc(archived_faces=[a]), "archived_faces[0].archived_on")

    def test_folder_must_be_relative_without_dotdot(self):
        for bad in ("/abs/archive/face-a", "../archive/face-a", "archive/../../x", "archive\\..\\x", "\\x", "C:\\x"):
            a = archived()
            a["folder"] = bad
            self.rejected(doc(archived_faces=[a]), "archived_faces[0].folder")

    def test_entry_id_must_match_face_id(self):
        a = archived()
        a["entry"]["id"] = "face-z"
        self.rejected(doc(archived_faces=[a]), "archived_faces[0].entry.id")

    def test_entry_missing_a_view(self):
        a = archived()
        del a["entry"]["views"]["profile"]
        e = self.rejected(doc(archived_faces=[a]), "archived_faces[0].entry.views.profile")
        self.assertIn("missing view", e.problem)
        # 옛 한 장면 모양이어도 '옛 등록부' 오류가 아니라 views 칸 없음으로 거절
        a = archived()
        del a["entry"]["views"]
        a["entry"]["file"] = "face-a.png"
        e = self.rejected(doc(archived_faces=[a]), "archived_faces[0].entry.views")
        self.assertNotIsInstance(e, registry.OldRegistryError)

    def test_entry_bad_hash(self):
        for bad in ("z" * 64, "a" * 63, "A" * 64):
            a = archived()
            a["entry"]["views"]["front"]["image_sha256"] = bad
            self.rejected(doc(archived_faces=[a]), "archived_faces[0].entry.views.front.image_sha256")

    def test_entry_bad_generated_on(self):
        a = archived()
        a["entry"]["views"]["profile"]["generated_on"] = "Nov 24"
        self.rejected(doc(archived_faces=[a]), "archived_faces[0].entry.views.profile.generated_on")

    def test_entry_with_image_data(self):
        a = archived()
        a["entry"]["views"]["front"]["face_prompt"] = "data:image/png;base64,iVBORw0KGgo"
        e = self.rejected(doc(archived_faces=[a]), "archived_faces[0].entry.views.front.face_prompt")
        self.assertIn("image data", e.problem)
        a = archived()
        a["entry"]["views"]["profile"]["follow_ups"] = ["A" * 300]
        self.rejected(doc(archived_faces=[a]), "archived_faces[0].entry.views.profile.follow_ups[0]")
        a = archived()
        a["entry"]["note"] = b"\x89PNG"
        self.rejected(doc(archived_faces=[a]), "archived_faces[0].entry.note")

    def test_entry_unknown_trait_value(self):
        a = archived()
        a["entry"]["traits"]["jaw"]["value"] = "pointy"
        e = self.rejected(doc(archived_faces=[a]), "archived_faces[0].entry.traits.jaw.value")
        self.assertIn("unknown trait value", e.problem)

    def test_entry_made_from_rule(self):
        a = archived()
        a["entry"]["views"]["profile"]["made_from"] = "other.png"
        self.rejected(doc(archived_faces=[a]), "archived_faces[0].entry.views.profile.made_from")

    def test_entry_approved_rule_still_applies(self):
        a = archived()
        a["entry"]["views"]["profile"]["image_sha256"] = None
        self.rejected(doc(archived_faces=[a]), "archived_faces[0].entry.views.profile.image_sha256")

    def test_role_and_status_kept_as_recorded(self):
        # 옛 역할(practice)과 옛/모르는 상태 값도 보관 항목에서는 받아들인다
        a = archived(role="practice", status="candidate")
        b = archived("face-b", role="old-role", status=None)
        r = registry.validate_registry(doc(archived_faces=[a, b]))
        self.assertEqual(r["archived_faces"][0]["entry"]["role"], "practice")
        self.assertEqual(r["archived_faces"][0]["entry"]["status"], "candidate")
        # 살아 있는 얼굴은 여전히 거절
        live = face("face-a")
        live["role"] = "practice"
        self.rejected(doc([live]), "faces[0].role")
        live = face("face-a")
        live["status"] = "candidate"
        self.rejected(doc([live]), "faces[0].status")

    def test_committed_registry_still_valid(self):
        # 저장소의 등록부 템플릿은 그대로 읽힌다 (archived_faces 칸이 없으면 빈 목록)
        r = registry.load_registry(S.SIM_DIR / "face_registry.json")
        self.assertIsInstance(r["archived_faces"], list)

    def test_save_registry_keeps_archived_list(self):
        d = doc(archived_faces=[archived()])
        root = S.make_temp_root()
        try:
            p = registry.save_registry(copy.deepcopy(d), root / "face_registry.json")
            self.assertEqual(registry.load_registry(p)["archived_faces"], d["archived_faces"])
        finally:
            S.remove_temp_root(root)


class FacePromptsV2Test(unittest.TestCase):
    """v2 얼굴 프롬프트 문서를 읽고 채운다 (문서와 코드가 어긋나지 않게)."""

    @classmethod
    def setUpClass(cls):
        cls.doc = face_prompts_v2.read()
        md = V2_DOC.read_text(encoding="utf-8")
        blocks = re.findall(r"```text\n(.*?)\n```", md, re.S)
        # 문서 끝의 '채운 예시' 두 개 (face-05 정면, 측면)
        cls.example_front, cls.example_profile = blocks[2], blocks[3]

    def test_read_shape(self):
        d = self.doc
        self.assertEqual(set(d), {"path", "front_template", "profile_template", "trait_phrases", "faces"})
        self.assertIn("sample-face-prompts-v2.md", d["path"])
        self.assertIn("{TRAITS}", d["front_template"])
        self.assertIn("{P_TRAITS}", d["profile_template"])
        self.assertEqual(list(d["trait_phrases"]), list(config.TRAIT_VALUES))
        for t, p in d["trait_phrases"].items():
            self.assertEqual(set(p), {"fits", "has"})
            for side in p.values():
                self.assertEqual(set(side), {"front", "profile"})
        self.assertEqual(set(d["faces"]), {"face-05", "face-06"})
        self.assertEqual(d["faces"]["face-05"]["already_has"], [])
        self.assertEqual(d["faces"]["face-06"]["already_has"], ["skin"])
        self.assertEqual(d["faces"]["face-06"]["fits"], ["eyelid", "nose_bridge", "jaw", "lips"])

    def test_fill_face05_matches_the_doc_example(self):
        r = face_prompts_v2.fill("face-05", self.doc)
        self.assertEqual(r["front_prompt"], self.example_front)
        self.assertEqual(r["profile_prompt"], self.example_profile)
        self.assertEqual(r["planned_traits"], {t: v[0] for t, v in config.TRAIT_VALUES.items()})

    def test_fill_both_faces(self):
        for fid in ("face-05", "face-06"):
            r = face_prompts_v2.fill(fid, self.doc)
            row = self.doc["faces"][fid]
            for k in ("front_prompt", "profile_prompt"):
                self.assertNotIn("{", r[k])
                self.assertTrue(r[k].startswith("Create image:"))
            self.assertIn(row["person"], r["front_prompt"])
            self.assertIn(row["scene"], r["front_prompt"])
            # 측면: 특징 문구마다 앞에 'same ', 'and' 로 잇지 않는다
            for t, p in self.doc["trait_phrases"].items():
                side = "has" if t in row["already_has"] else "fits"
                self.assertIn("same " + p[side]["profile"], r["profile_prompt"])
                self.assertIn(p[side]["front"].lower(), r["front_prompt"].lower())
            self.assertNotIn(", and same", r["profile_prompt"])
            self.assertNotIn(" and same ", r["profile_prompt"])
            # 계획 값은 등록부의 값 이름
            for t, v in r["planned_traits"].items():
                self.assertIn(v, config.TRAIT_VALUES[t])

    def test_face06_planned_traits(self):
        r = face_prompts_v2.fill("face-06", self.doc)
        self.assertEqual(r["planned_traits"], {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide",
                                               "skin": "smooth", "lips": "thin"})
        self.assertIn("smooth skin, and thin lips", r["front_prompt"])
        self.assertIn("man in his early-to-mid 20s, clean-shaven", r["front_prompt"])

    def test_face02_has_no_v2_row(self):
        with self.assertRaises(face_prompts_v2.NoV2RowError) as cm:
            face_prompts_v2.fill("face-02", self.doc)
        self.assertIn("face-02", str(cm.exception))
        self.assertIn("sample-face-prompts-v2.md", str(cm.exception))
        self.assertIsInstance(cm.exception, ConfigError)
        # doc 없이 불러도 기본 문서를 읽는다
        with self.assertRaises(face_prompts_v2.NoV2RowError):
            face_prompts_v2.fill("face-02")


if __name__ == "__main__":
    unittest.main()

"""T2 (real faces and rename) 테스트: 등록부의 real 역할과 '없어도 되는' 측면 장면 (ADR 0017).

모든 얼굴은 가상 dict (FICTIONAL) 이다. 실제 사진이나 sim/data/ 의 등록부는 열지 않는다.
"""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sim_support as S

from simulator import config, registry
from simulator.config import ConfigError

TEMPLATE_PATH = S.SIM_DIR / "face_registry.json"


def h(text):
    return hashlib.sha256(text.encode()).hexdigest()


def view(fid, view_name, sha=None, prompt=S.FICTIONAL):
    """가상 장면 하나 (FICTIONAL)."""
    v = {"file": registry.view_file_name(fid, view_name), "image_sha256": sha, "face_prompt": prompt,
         "follow_ups": [], "generated_on": None}
    if view_name == "profile":
        v["made_from"] = registry.view_file_name(fid, "front")
    return v


def face(fid, role="rated", status=None, front_sha=None, profile_sha=None, profile=True):
    """가상 얼굴 항목 (FICTIONAL). profile=False 면 정면만 있다. 승인이면 주인 확인이 모두 true."""
    approved = status == "approved"
    real = role == "real"
    views = {"front": view(fid, "front", front_sha, prompt="" if real else S.FICTIONAL)}
    if profile:
        views["profile"] = view(fid, "profile", profile_sha, prompt="" if real else S.FICTIONAL)
    checks = {"adult_looking": True if approved else None}
    if not real:
        checks["not_real_person"] = True if approved else None
    return {"id": fid, "role": role, "source": "FICTIONAL test",
            "views": views, "owner_checks": checks, "status": status, "note": "",
            "traits": {t: {"value": v[0], "confirmed": False} for t, v in config.TRAIT_VALUES.items()}}


def doc(*faces):
    return {"faces_folder": "sim/data/faces", "faces": list(faces)}


class OptionalProfileTest(unittest.TestCase):
    """정면은 꼭 있어야 하고, 측면은 없어도 된다. 승인 = 있는 장면 모두 해시."""

    def rejected(self, d, field):
        with self.assertRaises(ConfigError) as cm:
            registry.validate_registry(d)
        self.assertEqual(cm.exception.field, field)
        return cm.exception

    def test_front_only_faces_validate(self):
        reg = registry.validate_registry(doc(face("face-a", profile=False),
                                             face("real-01", role="real", profile=False)))
        self.assertEqual(list(reg["faces"]), ["face-a", "real-01"])

    def test_face_without_front_is_refused(self):
        for role, fid in (("rated", "face-a"), ("real", "real-01")):
            f = face(fid, role=role)
            del f["views"]["front"]
            e = self.rejected(doc(f), "faces[0].views.front")
            self.assertIn("missing view", e.problem)

    def test_front_only_face_approves_with_one_hash(self):
        reg = registry.validate_registry(doc(face("face-a", status="approved", front_sha=h("af"), profile=False),
                                             face("real-01", role="real", status="approved",
                                                  front_sha=h("rf"), profile=False)))
        self.assertEqual(reg["faces"]["face-a"]["status"], "approved")
        self.assertEqual(reg["faces"]["real-01"]["status"], "approved")
        # 정면 해시가 없으면 여전히 승인할 수 없다
        e = self.rejected(doc(face("face-a", status="approved", profile=False)), "faces[0].views.front.image_sha256")
        self.assertIn("every present view", e.problem)

    def test_two_view_face_missing_profile_hash_cannot_be_approved(self):
        for role, fid in (("rated", "face-a"), ("real", "real-01")):
            e = self.rejected(doc(face(fid, role=role, status="approved", front_sha=h(fid))),
                              "faces[0].views.profile.image_sha256")
            self.assertIn("every present view", e.problem)

    def test_profile_rules_stay_when_present(self):
        f = face("real-01", role="real")
        f["views"]["profile"]["made_from"] = "other.png"
        self.rejected(doc(f), "faces[0].views.profile.made_from")
        f = face("real-01", role="real")
        del f["views"]["profile"]["made_from"]
        self.rejected(doc(f), "faces[0].views.profile.made_from")
        f = face("real-01", role="real")
        f["views"]["profile"]["generated_on"] = "yesterday"
        self.rejected(doc(f), "faces[0].views.profile.generated_on")

    def test_duplicate_file_and_hash_check_walks_present_views(self):
        # 정면만 있는 얼굴 둘이 같은 파일 이름 / 같은 해시를 쓰면 거절
        a, b = face("face-a", profile=False), face("face-b", profile=False)
        b["views"]["front"]["file"] = "face-a.png"
        self.rejected(doc(a, b), "faces[1].views.front.file")
        a = face("face-a", front_sha=h("same"), profile=False)
        b = face("real-01", role="real", front_sha=h("same"), profile=False)
        e = self.rejected(doc(a, b), "faces[1].views.front.image_sha256")
        self.assertIn("face-a front", e.problem)

    def test_face_views_order(self):
        self.assertEqual(registry.face_views(face("face-a", profile=False)), ("front",))
        self.assertEqual(registry.face_views(face("face-a")), ("front", "profile"))
        # dict 에 profile 이 먼저 적혀 있어도 순서는 (front, profile)
        f = face("face-a")
        f["views"] = {"profile": f["views"]["profile"], "front": f["views"]["front"]}
        self.assertEqual(registry.face_views(f), ("front", "profile"))

    def test_find_view_by_sha256_on_front_only_face(self):
        reg = registry.validate_registry(doc(face("real-01", role="real", front_sha=h("rf"), profile=False)))
        hit = registry.find_view_by_sha256(reg, h("rf"))
        self.assertEqual((hit[0]["id"], hit[1]), ("real-01", "front"))
        self.assertIsNone(registry.find_view_by_sha256(reg, h("nothing")))


class RealRoleTest(unittest.TestCase):
    """real 역할: id real-NN, 주인 확인은 adult_looking 하나, 프롬프트는 비어도 된다."""

    def rejected(self, d, field):
        with self.assertRaises(ConfigError) as cm:
            registry.validate_registry(d)
        self.assertEqual(cm.exception.field, field)
        return cm.exception

    def test_roles(self):
        self.assertIn("real", registry.ROLES)
        self.assertIn("rated", registry.ROLES)

    def test_real_id_must_be_real_nn(self):
        for bad in ("face-07", "real-1", "real-001", "Real-01", "real-0a"):
            e = self.rejected(doc(face(bad, role="real")), "faces[0].id")
            self.assertIn("real-NN", e.problem)

    def test_rated_id_must_not_be_real_nn(self):
        e = self.rejected(doc(face("real-01", role="rated")), "faces[0].id")
        self.assertIn("reserved for real faces", e.problem)

    def test_real_owner_checks_are_adult_looking_only(self):
        f = face("real-01", role="real")
        f["owner_checks"]["not_real_person"] = None
        e = self.rejected(doc(f), "faces[0].owner_checks")
        self.assertIn("not_real_person", e.problem)
        f = face("real-01", role="real")
        del f["owner_checks"]["adult_looking"]
        self.rejected(doc(f), "faces[0].owner_checks.adult_looking")
        # 승인하려면 adult_looking 이 true 여야 한다
        f = face("real-01", role="real", status="approved", front_sha=h("rf"), profile=False)
        f["owner_checks"]["adult_looking"] = None
        self.rejected(doc(f), "faces[0].owner_checks.adult_looking")

    def test_rated_still_needs_both_owner_checks(self):
        f = face("face-a")
        del f["owner_checks"]["not_real_person"]
        self.rejected(doc(f), "faces[0].owner_checks.not_real_person")

    def test_real_prompt_may_be_empty_but_rated_may_not(self):
        registry.validate_registry(doc(face("real-01", role="real")))   # 빈 face_prompt, 빈 follow_ups
        f = face("face-a")
        f["views"]["front"]["face_prompt"] = ""
        self.rejected(doc(f), "faces[0].views.front.face_prompt")
        # real 이라도 이미지 데이터 같은 글자는 거절한다
        f = face("real-01", role="real")
        f["views"]["front"]["face_prompt"] = "data:image/png;base64," + "QUJD" * 100
        self.rejected(doc(f), "faces[0].views.front.face_prompt")

    def test_approved_lists_are_separate(self):
        reg = registry.validate_registry(doc(
            face("face-a", status="approved", front_sha=h("af"), profile_sha=h("ap")),
            face("real-01", role="real", status="approved", front_sha=h("r1"), profile=False),
            face("real-02", role="real", status="approved", front_sha=h("r2f"), profile_sha=h("r2p")),
            face("real-03", role="real")))
        self.assertEqual([e["id"] for e in registry.approved_rated_faces(reg)], ["face-a"])
        self.assertEqual([e["id"] for e in registry.approved_real_faces(reg)], ["real-01", "real-02"])
        for e in registry.approved_rated_faces(reg):
            self.assertNotEqual(e["role"], "real")


class TemplateRefusesRealTest(unittest.TestCase):
    """AC-2: 커밋되는 템플릿은 real 얼굴을 거절하고, 작업용 등록부는 받는다."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.tmp = Path(self._td.name)
        self.addCleanup(self._td.cleanup)
        self.doc = doc(face("face-a"), face("real-01", role="real", profile=False))

    def write(self, name, d):
        p = self.tmp / name
        p.write_text(json.dumps(d), encoding="utf-8")
        return p

    def test_load_refuses_real_on_template_path(self):
        tpl = self.write("template_face_registry.json", self.doc)
        with mock.patch.object(registry, "DEFAULT_REGISTRY_PATH", tpl):
            with self.assertRaises(ConfigError) as cm:
                registry.load_registry(tpl)
            self.assertEqual(cm.exception.field, "faces[1].role")
            self.assertIn("committed template", cm.exception.problem)
            # 경로를 주지 않아도 (기본 경로 = 템플릿) 거절
            with self.assertRaises(ConfigError):
                registry.load_registry()

    def test_same_doc_loads_from_working_path(self):
        tpl = self.write("template_face_registry.json", self.doc)
        work_dir = self.tmp / "data"
        work_dir.mkdir()
        work = work_dir / "face_registry.json"
        work.write_text(json.dumps(self.doc), encoding="utf-8")
        with mock.patch.object(registry, "DEFAULT_REGISTRY_PATH", tpl):
            reg = registry.load_registry(work)
        self.assertEqual(list(reg["faces"]), ["face-a", "real-01"])

    def test_save_never_writes_real_into_template(self):
        before = {"faces_folder": "sim/data/faces", "faces": [face("face-a")]}
        tpl = self.write("template_face_registry.json", before)
        original = tpl.read_text(encoding="utf-8")
        with mock.patch.object(registry, "DEFAULT_REGISTRY_PATH", tpl):
            with self.assertRaises(ConfigError):
                registry.save_registry(copy.deepcopy(self.doc), tpl)
            with self.assertRaises(ConfigError):
                registry.save_registry(copy.deepcopy(self.doc))
            # 파일은 그대로이고 임시 파일도 남지 않는다
            self.assertEqual(tpl.read_text(encoding="utf-8"), original)
            self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["template_face_registry.json"])
            # 작업용 경로에는 저장된다
            work = self.tmp / "work_face_registry.json"
            registry.save_registry(copy.deepcopy(self.doc), work)
            self.assertEqual(list(registry.load_registry(work)["faces"]), ["face-a", "real-01"])

    def test_template_refusal_also_checks_archived_entries(self):
        d = doc(face("face-a"))
        d["archived_faces"] = [{"archive_id": "real-01@2026-11-26", "face_id": "real-01",
                                "archived_on": "2026-11-26", "folder": "archive/real-01@2026-11-26",
                                "entry": face("real-01", role="real")}]
        tpl = self.write("template_face_registry.json", d)
        with mock.patch.object(registry, "DEFAULT_REGISTRY_PATH", tpl):
            with self.assertRaises(ConfigError) as cm:
                registry.load_registry(tpl)
        self.assertEqual(cm.exception.field, "archived_faces[0].entry.role")

    def test_committed_template_loads_with_no_real_face(self):
        reg = registry.load_registry(TEMPLATE_PATH)
        self.assertEqual(Path(registry.DEFAULT_REGISTRY_PATH).resolve(), TEMPLATE_PATH.resolve())
        self.assertTrue(reg["faces"])
        self.assertFalse([e for e in reg["faces"].values() if e["role"] == "real"])
        self.assertFalse([a for a in reg["archived_faces"] if a["entry"].get("role") == "real"])
        raw = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
        self.assertFalse([e for e in raw["faces"] if e.get("role") == "real"])


if __name__ == "__main__":
    unittest.main()

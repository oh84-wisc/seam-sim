"""simulator v2 T2 테스트: 얼굴 등록부의 두 장면 (정면 + 측면), 연습 역할 없음.

여기의 얼굴 항목과 그림은 모두 가상(FICTIONAL) 데이터다. 샘플 얼굴 그림은 열지 않고, 모델도 읽지 않는다.
sim/data/ 에는 아무것도 쓰지 않는다 (임시 폴더만 쓴다).
"""
import copy
import hashlib
import io
import json
import os
import re
import unittest

import sim_support as S
from PIL import Image

from simulator import commands, config, registry
from simulator.config import ConfigError

REGISTRY_PATH = S.SIM_DIR / "face_registry.json"
TEMPLATE_PATH = S.REPO_ROOT / "docs" / "face-prompt-template.md"
FACES_DIR = S.SIM_DIR / "data" / "faces"
NEW_FACES = ["face-02", "face-05", "face-06"]
# 특징 이름 <-> 정면/측면 템플릿 슬롯 이름, "Already has" 칸의 단어
SLOT = {"eyelid": "EYELID", "nose_bridge": "NOSE", "jaw": "JAW", "skin": "SKIN", "lips": "LIPS"}
HAS_WORD = {"eyelid": "eyelid", "nose_bridge": "nose", "jaw": "jaw", "skin": "skin", "lips": "lips"}


def faces_mtimes():
    """sim/data/faces 안 파일들의 (이름 -> 바뀐 시각). 폴더가 없으면 빈 dict. 그림은 열지 않는다."""
    if not FACES_DIR.is_dir():
        return {}
    return {p.name: os.stat(p).st_mtime_ns for p in FACES_DIR.iterdir()}


FACES_BEFORE = faces_mtimes()


# ---------------- 템플릿 문서 읽기 ----------------
def parse_template():
    """템플릿 문서를 직접 읽는다: 정면/측면 프롬프트, 특징 줄, 측면 슬롯, 새 얼굴 표."""
    md = TEMPLATE_PATH.read_text(encoding="utf-8")
    blocks = re.findall(r"```text\n(.*?)\n```", md, re.S)

    def table(header):
        rows = []
        for line in md.split(header, 1)[1].splitlines()[1:]:
            if not line.startswith("|"):
                if rows:
                    break
                continue
            if line.startswith("|---"):
                continue
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
        return rows[1:]   # 머리줄 제외

    return {
        "front": blocks[0], "profile": blocks[1],
        "lines": {r[0].strip("`"): (r[1], r[2]) for r in table("## Trait lines")},
        "plines": {r[0].strip("`"): (r[1], r[2]) for r in table("### Profile trait lines")},
        "pslots": {r[0]: (r[1], r[2]) for r in table("### Profile slots")},
        "faces": {r[0]: {"person": r[1], "has": r[3].lower()} for r in table("## New face set")},
    }


def expected_prompts(t, fid):
    """새 얼굴 표의 줄로 템플릿 슬롯을 채운다 -> (정면, 측면, 특징 값)."""
    row = t["faces"][fid]
    values = {k: (v[1] if HAS_WORD[k] in row["has"] else v[0]) for k, v in config.TRAIT_VALUES.items()}
    front = t["front"].replace("{PERSON}", row["person"])
    profile = t["profile"]
    for k, s in SLOT.items():
        i = config.TRAIT_VALUES[k].index(values[k])
        front = front.replace("{%s}" % s, t["lines"]["{%s}" % s][i])
        profile = profile.replace("{P_%s}" % s, t["plines"]["{P_%s}" % s][i])
    col = 1 if row["person"].startswith("man") else 0
    subject = t["pslots"]["`{SUBJECT}`"][col].strip("`")
    their, they = [x.strip().strip("`") for x in t["pslots"]["`{THEIR}` / `{THEY}`"][col].split("/")]
    profile = profile.replace("{SUBJECT}", subject).replace("{THEIR}", their)
    # 템플릿 규칙: 문장 처음의 {THEY} 는 대문자
    profile = re.sub(r"(^|\. )\{THEY\}", lambda m: m.group(1) + they.capitalize(), profile, flags=re.M)
    profile = profile.replace("{THEY}", they)
    return front, profile, values


# ---------------- 가상 등록부 ----------------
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


def doc(*faces):
    return {"faces_folder": "sim/data/faces", "faces": list(faces)}


def h(text):
    return hashlib.sha256(text.encode()).hexdigest()


class RejectTest(unittest.TestCase):
    """AC-A1: 연습 역할, 옛 한 장면 모양, 한 장면만 있는 승인 얼굴은 분명한 메시지로 거절한다."""

    def rejected(self, d, field):
        with self.assertRaises(ConfigError) as cm:
            registry.validate_registry(d)
        self.assertEqual(cm.exception.field, field)
        self.assertTrue(str(cm.exception).startswith("face_registry.json: " + field + ": "))
        return cm.exception

    def test_ac_a1_practice_role_is_rejected(self):
        f = face("face-p", "approved", h("f"), h("p"))
        f["role"] = "practice"
        e = self.rejected(doc(face("face-a"), f), "faces[1].role")
        self.assertIn("practice", e.problem)
        self.assertIn("re-copy the template", e.problem)
        self.assertIsInstance(e, registry.OldRegistryError)
        # 화면용 문장 키가 두 언어에 있다
        strings = config.load_strings()
        for lang in ("ko", "en"):
            self.assertTrue(strings[lang].get(e.error_key))

    def test_ac_a1_approved_with_only_front_view(self):
        e = self.rejected(doc(face("face-a", "approved", h("front"), None)), "faces[0].views.profile.image_sha256")
        self.assertIn("both views", e.problem)
        # 측면만 있어도 마찬가지
        e = self.rejected(doc(face("face-a", "approved", None, h("profile"))), "faces[0].views.front.image_sha256")
        self.assertIn("both views", e.problem)

    def test_old_one_view_shape_is_rejected(self):
        old = {"id": "face-a", "file": "face-a.png", "role": "rated", "source": "FICTIONAL test",
               "generated_on": None, "face_prompt": S.FICTIONAL, "follow_ups": [], "image_sha256": None,
               "owner_checks": {"adult_looking": None, "not_real_person": None}, "status": None, "note": "",
               "traits": face("x")["traits"]}
        e = self.rejected(doc(old), "faces[0].views")
        self.assertIn("re-copy the template", e.problem)
        self.assertIsInstance(e, registry.OldRegistryError)

    def test_missing_or_unknown_view(self):
        f = face("face-a")
        del f["views"]["profile"]
        self.assertIn("missing view", self.rejected(doc(f), "faces[0].views.profile").problem)
        f = face("face-a")
        f["views"]["side"] = view("face-a", "front")
        self.assertIn("unknown view", self.rejected(doc(f), "faces[0].views").problem)
        f = face("face-a")
        del f["views"]["profile"]["made_from"]
        self.rejected(doc(f), "faces[0].views.profile.made_from")

    def test_made_from_must_be_the_front_file(self):
        f = face("face-a")
        f["views"]["profile"]["made_from"] = "face-b.png"
        self.rejected(doc(f), "faces[0].views.profile.made_from")

    def test_files_and_hashes_unique_across_views(self):
        a, b = face("face-a", front_sha=h("same")), face("face-b", profile_sha=h("same"))
        e = self.rejected(doc(a, b), "faces[1].views.profile.image_sha256")
        self.assertIn("face-a front", e.problem)
        f = face("face-a", front_sha=h("same"), profile_sha=h("same"))
        self.rejected(doc(f), "faces[0].views.profile.image_sha256")
        a, b = face("face-a"), face("face-b")
        b["views"]["front"]["file"] = "face-a-90.png"
        b["views"]["profile"]["made_from"] = "face-a-90.png"
        self.rejected(doc(a, b), "faces[1].views.front.file")

    def test_view_fields_checked(self):
        f = face("face-a", front_sha="XYZ")
        self.rejected(doc(f), "faces[0].views.front.image_sha256")
        f = face("face-a")
        f["views"]["profile"]["generated_on"] = "yesterday"
        self.rejected(doc(f), "faces[0].views.profile.generated_on")
        f = face("face-a")
        f["views"]["profile"]["file"] = "../face-a-90.png"
        self.rejected(doc(f), "faces[0].views.profile.file")
        f = face("face-a")
        f["views"]["profile"]["follow_ups"] = ["data:image/png;base64," + "QUJD" * 100]
        self.rejected(doc(f), "faces[0].views.profile.follow_ups[0]")

    def test_valid_two_view_registry(self):
        reg = registry.validate_registry(doc(face("face-a", "approved", h("af"), h("ap")),
                                             face("face-b", "rejected", h("bf"), None),
                                             face("face-c")))
        self.assertEqual([e["id"] for e in registry.approved_rated_faces(reg)], ["face-a"])
        self.assertEqual(registry.ROLES, ("rated",))
        self.assertFalse(hasattr(registry, "practice_face"))


class LookupTest(unittest.TestCase):
    """registered_view(reg, sha) 는 얼굴과 맞는 장면을 찾는다."""

    def setUp(self):
        self.reg = registry.validate_registry(doc(
            face("face-a", "approved", h("af"), h("ap")),
            face("face-b", "approved", h("bf"), h("bp")),
            face("face-c", "rejected", h("cf"), h("cp"))))

    def test_registered_view(self):
        for fid in ("face-a", "face-b"):
            for v, tag in (("front", "f"), ("profile", "p")):
                f, got = registry.registered_view(self.reg, h(fid[-1] + tag))
                self.assertEqual((f["id"], got), (fid, v))
        # 승인 안 된 얼굴, 모르는 해시 -> None
        self.assertIsNone(registry.registered_view(self.reg, h("cf")))
        self.assertIsNone(registry.registered_view(self.reg, h("cp")))
        self.assertIsNone(registry.registered_view(self.reg, h("nobody")))
        # 상태와 상관없이 찾기
        f, v = registry.find_view_by_sha256(self.reg, h("cp"))
        self.assertEqual((f["id"], v), ("face-c", "profile"))
        # 얼굴만 돌려주는 옛 도우미도 두 장면 모두 본다
        self.assertEqual(registry.registered_face(self.reg, h("ap"))["id"], "face-a")
        self.assertIsNone(registry.registered_face(self.reg, h("cf")))

    def test_view_helpers(self):
        a = registry.get_face(self.reg, "face-a")
        self.assertEqual(registry.view_file(a, "front"), "face-a.png")
        self.assertEqual(registry.view_file(a, "profile"), "face-a-90.png")
        self.assertEqual(registry.view_file(a), "face-a.png")     # 기본은 정면
        self.assertEqual(registry.view_entry(a, "profile")["made_from"], "face-a.png")
        self.assertEqual(registry.view_file_name("face-06", "profile"), "face-06-90.png")
        with self.assertRaises(ValueError):
            registry.view_entry(a, "side")


class CommittedTemplateTest(unittest.TestCase):
    """커밋되는 등록부 템플릿: 세 얼굴, 두 장면, 프롬프트는 템플릿 문서 그대로."""

    @classmethod
    def setUpClass(cls):
        cls.doc = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        cls.reg = registry.load_registry(REGISTRY_PATH)
        cls.t = parse_template()

    def test_exactly_three_faces_two_views_unset(self):
        self.assertEqual([f["id"] for f in self.doc["faces"]], NEW_FACES)
        self.assertEqual(list(self.t["faces"]), NEW_FACES)
        for fid, e in self.reg["faces"].items():
            self.assertEqual(e["role"], "rated")
            self.assertEqual(e["views"]["front"]["file"], fid + ".png")
            self.assertEqual(e["views"]["profile"]["file"], fid + "-90.png")
            self.assertEqual(e["views"]["profile"]["made_from"], fid + ".png")
            for v in ("front", "profile"):
                self.assertIsNone(e["views"][v]["image_sha256"])
                self.assertIsNone(e["views"][v]["generated_on"])
                self.assertEqual(e["views"][v]["follow_ups"], [])
            self.assertIsNone(e["status"])
            self.assertEqual(e["owner_checks"], {"adult_looking": None, "not_real_person": None})
            for t, tv in e["traits"].items():
                self.assertIs(tv["confirmed"], False, "%s.%s" % (fid, t))
        self.assertEqual(registry.approved_rated_faces(self.reg), [])
        self.assertNotIn("practice", json.dumps(self.doc["faces"]))

    def test_prompts_are_the_template_text_verbatim(self):
        for fid in NEW_FACES:
            e = self.reg["faces"][fid]
            front, profile, values = expected_prompts(self.t, fid)
            self.assertEqual(e["views"]["front"]["face_prompt"], front, fid)
            self.assertEqual(e["views"]["profile"]["face_prompt"], profile, fid)
            self.assertEqual({k: v["value"] for k, v in e["traits"].items()}, values, fid)
            # 슬롯 사이의 템플릿 글은 한 글자도 바뀌지 않았다 (슬롯이 남아 있지도 않다)
            for v in ("front", "profile"):
                for part in re.split(r"\{[A-Z_]+\}", self.t[v]):
                    self.assertIn(part, e["views"][v]["face_prompt"], "%s %s" % (fid, v))
            self.assertNotIn("{", e["views"]["profile"]["face_prompt"])
            self.assertNotIn("{", e["views"]["front"]["face_prompt"])

    def test_old_faces_left_the_registry(self):
        for gone in ("face-01", "face-03", "face-04", "face-practice"):
            self.assertIsNone(registry.get_face(self.reg, gone))


class RegisterTest(unittest.TestCase):
    """register 는 두 장면의 해시를 적고, 승인된 얼굴의 장면 그림이 바뀌면 거절한다 (가상 그림만)."""

    def setUp(self):
        self.root = S.make_temp_root("sim-t2-reg-")
        self.addCleanup(S.remove_temp_root, self.root)
        self.faces = self.root / "faces"
        self.faces.mkdir()
        self.reg_path = self.root / "face_registry.json"

    def write_images(self, fids, seed=0):
        for i, fid in enumerate(fids):
            for j, v in enumerate(("front", "profile")):
                img = S.synthetic_image(64, 64, seed=seed + 10 * i + j)
                Image.fromarray(img).save(self.faces / registry.view_file_name(fid, v), format="PNG")

    def write_registry(self, faces):
        self.reg_path.write_text(json.dumps({"_note": S.FICTIONAL, "faces_folder": str(self.faces),
                                             "faces": faces}, indent=2) + "\n", encoding="utf-8")

    def run_register(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        rc = commands.main(["register", *extra, "--data-root", str(self.root)], out=out, err=err)
        return rc, out.getvalue(), err.getvalue()

    def sha(self, fid, v):
        return registry.sha256_of_file(self.faces / registry.view_file_name(fid, v))

    def test_records_both_views(self):
        self.write_images(["face-a", "face-b"])
        before = [face("face-a"), face("face-b")]
        self.write_registry(before)
        rc, out, err = self.run_register()
        self.assertEqual(rc, 0, out + err)
        after = json.loads(self.reg_path.read_text(encoding="utf-8"))["faces"]
        for b, a in zip(before, after):
            for v in ("front", "profile"):
                self.assertEqual(a["views"][v]["image_sha256"], self.sha(a["id"], v))
                self.assertIn("recorded %s %s" % (a["id"], v), out)
            # 해시 말고는 아무것도 바뀌지 않는다
            a2 = copy.deepcopy(a)
            for v in ("front", "profile"):
                a2["views"][v]["image_sha256"] = None
            self.assertEqual(a2, b)
        # 다시 돌리면 그대로
        raw = self.reg_path.read_bytes()
        rc, out, err = self.run_register()
        self.assertEqual(rc, 0)
        self.assertEqual(self.reg_path.read_bytes(), raw)
        self.assertIn("registry unchanged", out)

    def test_missing_profile_is_reported_and_front_recorded(self):
        self.write_images(["face-a"])
        (self.faces / "face-a-90.png").unlink()
        self.write_registry([face("face-a")])
        rc, out, err = self.run_register()
        self.assertEqual(rc, 0, out + err)
        self.assertRegex(out, r"missing\s+face-a profile\s+face-a-90.png")
        got = json.loads(self.reg_path.read_text(encoding="utf-8"))["faces"][0]["views"]
        self.assertEqual(got["front"]["image_sha256"], self.sha("face-a", "front"))
        self.assertIsNone(got["profile"]["image_sha256"])

    def test_changed_view_of_approved_face_is_refused(self):
        self.write_images(["face-a"])
        approved = face("face-a", "approved", self.sha("face-a", "front"), self.sha("face-a", "profile"))
        for changed_view in ("profile", "front"):
            self.write_registry([approved])
            raw = self.reg_path.read_bytes()
            # 가상 그림을 바꾼다 (주인이 그림을 바꾼 경우)
            img = S.synthetic_image(64, 64, seed=99)
            Image.fromarray(img).save(self.faces / registry.view_file_name("face-a", changed_view), format="PNG")
            rc, out, err = self.run_register()
            self.assertEqual(rc, 1, out + err)
            self.assertRegex(out, r"REFUSED\s+face-a %s\s+.*changed after approval" % changed_view)
            self.assertEqual(self.reg_path.read_bytes(), raw)
            self.write_images(["face-a"])      # 원래 그림으로 되돌린다

    def test_register_one_named_profile_file(self):
        self.write_images(["face-a"])
        self.write_registry([face("face-a")])
        rc, out, err = self.run_register(str(self.faces / "face-a-90.png"))
        self.assertEqual(rc, 0, out + err)
        got = json.loads(self.reg_path.read_text(encoding="utf-8"))["faces"][0]["views"]
        self.assertIsNone(got["front"]["image_sha256"])
        self.assertEqual(got["profile"]["image_sha256"], self.sha("face-a", "profile"))

    def test_sample_face_images_untouched(self):
        # 이 테스트 모듈은 sim/data/faces 의 그림을 바꾸지 않는다 (이름과 바뀐 시각만 본다)
        self.assertEqual(faces_mtimes(), FACES_BEFORE)


if __name__ == "__main__":
    unittest.main()

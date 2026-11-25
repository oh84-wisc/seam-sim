"""T3 테스트: 얼굴 등록부(face_registry.json) 검사와 맞음(fit) 규칙.

여기의 얼굴 항목은 모두 가상(FICTIONAL) 데이터다. 이미지를 열지 않고, 모델도 읽지 않는다.
"""
import copy
import hashlib
import json
import re
import unittest

import sim_support as S

from simulator import config, fit, registry
from simulator.config import ConfigError

REGISTRY_PATH = S.SIM_DIR / "face_registry.json"
TEMPLATE_PATH = S.REPO_ROOT / "docs" / "face-prompt-template.md"
# 템플릿 슬롯 <-> 특징 이름
SLOTS = {"eyelid": "{EYELID}", "nose_bridge": "{NOSE}", "jaw": "{JAW}", "skin": "{SKIN}", "lips": "{LIPS}"}
# 템플릿 표의 단어 <-> 특징 이름 ("Already has" 칸과 "Fits" 칸)
HAS_WORDS = {"eyelid": "eyelid", "nose_bridge": "nose", "jaw": "jaw", "skin": "skin", "lips": "lips"}
FITS_WORDS = {"eyelid": "eyelid", "nose_bridge": "nose", "jaw": "contouring", "skin": "skin", "lips": "lips"}
BANNED = ("need", "필요", "추천")
# face-05, face-06 은 v2 얼굴 프롬프트 문서를 따른다 (ADR 0013). face-02 는 옛 템플릿 그대로.
V2_PATH = S.REPO_ROOT / "docs" / "sample-face-prompts-v2.md"
V2_FACES = ("face-05", "face-06")
# v2 표의 특징 이름 -> 등록부 특징 이름 (문서의 순서 그대로). v2 'Fits' 칸은 jaw 를 'jaw' 라고 쓴다.
V2_TRAIT = {"eyelid": "eyelid", "nose": "nose_bridge", "jaw": "jaw", "skin": "skin", "lips": "lips"}


def read_registry_doc():
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


def parse_template():
    """템플릿 문서를 직접 읽는다: 프롬프트, 특징 줄, 새 얼굴 표의 줄 (simulator v2)."""
    md = TEMPLATE_PATH.read_text(encoding="utf-8")
    prompt = re.search(r"```text\n(.*?)\n```", md, re.S).group(1)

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
        return rows[1:]  # 머리줄 제외

    lines = {r[0].strip("`"): (r[1], r[2]) for r in table("## Trait lines")}
    faces = {}
    for f, person, _hair, has, fits, _status in table("## New face set"):
        fid = f if f.startswith("face-") else "face-" + f
        faces[fid] = {"person": person, "has": has.lower(), "fits": fits.lower()}
    return prompt, lines, faces


def md_table(md, header):
    """마크다운 문서에서 header 아래 첫 표의 줄들 (머리줄 제외)."""
    rows = []
    for line in md.split(header, 1)[1].splitlines()[1:]:
        if not line.startswith("|"):
            if rows:
                break
            continue
        if line.startswith("|---"):
            continue
        rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows[1:]


def parse_v2():
    """v2 문서를 테스트가 직접 읽는다 (face_prompts_v2.py 와 따로): 틀, 특징 문구, 얼굴 줄."""
    md = V2_PATH.read_text(encoding="utf-8")
    blocks = re.findall(r"```text\n(.*?)\n```", md, re.S)
    phrases = {}
    for name, fit_front, fit_profile, has_front, has_profile in md_table(md, "## Trait phrases"):
        phrases[V2_TRAIT[name.lower()]] = {"fits": (fit_front, fit_profile), "has": (has_front, has_profile)}
    faces = {}
    for fid, person, scene, has, fits in md_table(md, "## The two faces"):
        faces[fid] = {"person": person.strip("`"), "scene": scene.strip("`"), "has": has.lower(),
                      "fits": fits.lower()}
    return {"front": blocks[0], "profile": blocks[1], "phrases": phrases, "faces": faces}


def v2_planned_values(v2, fid):
    """v2 얼굴 줄 -> 특징 값. 'Already has' 칸에 문구가 있으면 막는 값, 아니면 시작 값."""
    row = v2["faces"][fid]
    out = {}
    for k in V2_TRAIT.values():
        has = v2["phrases"][k]["has"][0] in row["has"]
        out[k] = config.TRAIT_VALUES[k][1 if has else 0]
    return out


def fictional_face(fid="face-x", role="rated", status=None, traits=None, confirmed=False, sha=None):
    """가상 등록부 항목 하나 (FICTIONAL). 두 장면: sha 는 정면 해시, 측면 해시는 승인일 때만 따로 만든다."""
    traits = traits or {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"}
    approved = status == "approved"
    return {
        "id": fid, "role": role, "source": "ChatGPT, AI-generated",
        "views": {
            "front": {"file": fid + ".png", "generated_on": None, "face_prompt": S.FICTIONAL, "follow_ups": [],
                      "image_sha256": sha if sha is not None else (
                          hashlib.sha256(fid.encode()).hexdigest() if approved else None)},
            "profile": {"file": fid + "-90.png", "generated_on": None, "face_prompt": S.FICTIONAL,
                        "follow_ups": [], "made_from": fid + ".png",
                        "image_sha256": hashlib.sha256((fid + " profile").encode()).hexdigest() if approved else None},
        },
        "owner_checks": {"adult_looking": True if approved else None, "not_real_person": True if approved else None},
        "status": status, "note": "",
        "traits": {t: {"value": v, "confirmed": confirmed} for t, v in traits.items()},
    }


def fictional_doc(*faces):
    return {"faces_folder": "sim/data/faces", "faces": list(faces)}


def all_strings(obj):
    """결과 안의 모든 글자 값을 모은다 (키 이름 포함)."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from all_strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from all_strings(v)
    elif obj is not None:
        yield str(obj)


class CommittedRegistryTest(unittest.TestCase):
    """커밋되는 등록부 파일 자체를 검사한다 (규칙 5, 6)."""

    @classmethod
    def setUpClass(cls):
        cls.doc = read_registry_doc()
        cls.reg = registry.load_registry(REGISTRY_PATH)
        cls.prompt, cls.lines, planned = parse_template()
        # 옛 템플릿 표에서는 face-02 만 쓴다. face-05, face-06 은 v2 문서에서 읽는다.
        cls.planned = {fid: row for fid, row in planned.items() if fid not in V2_FACES}
        cls.v2 = parse_v2()

    def test_six_entries_match_template_files(self):
        # simulator v2: 평가용 얼굴 세 개, 얼굴마다 정면 <얼굴>.png 와 측면 <얼굴>-90.png
        self.assertEqual(len(self.doc["faces"]), 3)
        self.assertEqual(list(self.reg["faces"]), ["face-02", "face-05", "face-06"])
        for fid, e in self.reg["faces"].items():
            self.assertEqual(e["role"], "rated")
            self.assertEqual(set(e["views"]), {"front", "profile"})
            self.assertEqual(e["views"]["front"]["file"], fid + ".png")
            self.assertEqual(e["views"]["profile"]["file"], fid + "-90.png")
            self.assertEqual(e["views"]["profile"]["made_from"], fid + ".png")
            self.assertEqual(e["source"], "ChatGPT, AI-generated")

    def test_planned_traits_match_template_rows(self):
        for fid, row in self.planned.items():
            e = self.reg["faces"][fid]
            for t, (fits_value, has_value) in config.TRAIT_VALUES.items():
                # 'Already has' 칸에 있으면 막는 값, 아니면 시작 값
                expected = has_value if HAS_WORDS[t] in row["has"] else fits_value
                self.assertEqual(e["traits"][t]["value"], expected, "%s.%s" % (fid, t))
                # 'Fits' 칸과도 서로 맞는지 확인
                fits_col = "all five" in row["fits"] or FITS_WORDS[t] in row["fits"]
                self.assertEqual(fits_col, expected == fits_value, "%s.%s fits column" % (fid, t))

    def test_planned_traits_match_v2_rows(self):
        self.assertEqual(sorted(self.v2["faces"]), list(V2_FACES))
        for fid in V2_FACES:
            row = self.v2["faces"][fid]
            e = self.reg["faces"][fid]
            expected = v2_planned_values(self.v2, fid)
            for name, t in V2_TRAIT.items():
                self.assertEqual(e["traits"][t]["value"], expected[t], "%s.%s" % (fid, t))
                # 'Fits' 칸과도 서로 맞는지 확인
                fits_col = "all five" in row["fits"] or name in row["fits"]
                self.assertEqual(fits_col, expected[t] == config.TRAIT_VALUES[t][0], "%s.%s fits column" % (fid, t))

    def test_spot_checks_from_brief(self):
        # face-02: docs/face-prompt-template.md 의 "New face set" 표
        # face-05, face-06: docs/sample-face-prompts-v2.md 의 "The two faces" 표
        f = self.reg["faces"]
        self.assertEqual(f["face-02"]["traits"]["jaw"]["value"], "narrow")
        self.assertEqual(f["face-02"]["traits"]["skin"]["value"], "smooth")
        self.assertEqual(f["face-02"]["traits"]["eyelid"]["value"], "monolid")
        self.assertEqual({t: v["value"] for t, v in f["face-05"]["traits"].items()},
                         {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"})
        self.assertEqual(f["face-06"]["traits"]["skin"]["value"], "smooth")
        self.assertEqual(f["face-06"]["traits"]["jaw"]["value"], "wide")
        self.assertEqual(f["face-06"]["traits"]["nose_bridge"]["value"], "low")
        # 위 face-05, face-06 값은 v2 문서의 줄과도 같다
        self.assertEqual(v2_planned_values(self.v2, "face-05"),
                         {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"})
        f6 = v2_planned_values(self.v2, "face-06")
        self.assertEqual((f6["skin"], f6["jaw"], f6["nose_bridge"]), ("smooth", "wide", "low"))

    def test_face_prompt_is_template_filled_with_row_lines(self):
        for fid, row in self.planned.items():
            e = self.reg["faces"][fid]
            expected = self.prompt.replace("{PERSON}", row["person"])
            for t, slot in SLOTS.items():
                i = config.TRAIT_VALUES[t].index(e["traits"][t]["value"])
                expected = expected.replace(slot, self.lines[slot][i])
            self.assertEqual(e["views"]["front"]["face_prompt"], expected, fid)
            self.assertEqual(e["views"]["front"]["follow_ups"], [])

    def test_v2_face_prompt_is_v2_template_filled_with_row_phrases(self):
        for fid in V2_FACES:
            row = self.v2["faces"][fid]
            e = self.reg["faces"][fid]
            side = {t: "fits" if e["traits"][t]["value"] == config.TRAIT_VALUES[t][0] else "has"
                    for t in V2_TRAIT.values()}
            front_parts = [self.v2["phrases"][t][side[t]][0] for t in V2_TRAIT.values()]
            # 문서 규칙: 쉼표로 잇고 마지막 앞에 'and', 첫 글자는 대문자
            traits = ", ".join(front_parts[:-1]) + ", and " + front_parts[-1]
            traits = traits[0].upper() + traits[1:]
            front = (self.v2["front"].replace("{PERSON}", row["person"]).replace("{SCENE}", row["scene"])
                     .replace("{TRAITS}", traits))
            p_traits = ", ".join("same " + self.v2["phrases"][t][side[t]][1] for t in V2_TRAIT.values())
            profile = self.v2["profile"].replace("{P_TRAITS}", p_traits)
            self.assertEqual(e["views"]["front"]["face_prompt"], front, fid)
            self.assertEqual(e["views"]["profile"]["face_prompt"], profile, fid)
            for v in ("front", "profile"):
                self.assertEqual(e["views"][v]["follow_ups"], [])

    def test_everything_unconfirmed_and_unset(self):
        for fid, e in self.reg["faces"].items():
            self.assertIsNone(e["status"], fid)
            for view in ("front", "profile"):
                self.assertIsNone(e["views"][view]["image_sha256"], "%s %s" % (fid, view))
                self.assertIsNone(e["views"][view]["generated_on"], "%s %s" % (fid, view))
            self.assertEqual(e["owner_checks"], {"adult_looking": None, "not_real_person": None})
            for t, v in e["traits"].items():
                self.assertIs(v["confirmed"], False, "%s.%s" % (fid, t))
        # 승인된 얼굴이 없으므로 쓸 수 있는 얼굴도 없다 (연습 얼굴은 v2 에서 없어졌다)
        self.assertEqual(registry.approved_rated_faces(self.reg), [])

    def test_faces_folder_is_git_ignored_default(self):
        self.assertEqual(self.reg["faces_folder"], "sim/data/faces")
        from simulator import paths
        self.assertEqual(registry.faces_folder(self.reg), paths.faces_dir())

    def test_text_only(self):
        raw = REGISTRY_PATH.read_bytes()
        text = raw.decode("utf-8")  # 글자로 읽혀야 한다
        self.assertLess(len(raw), 64 * 1024)
        self.assertNotIn("data:image", text)
        self.assertNotIn("base64", text.lower())
        self.assertIsNone(re.search(r"[A-Za-z0-9+/=]{200,}", text))
        self.assertFalse(raw.startswith(b"\x89PNG"))
        self.assertNotIn(b"\x00", raw)


class ValidationTest(unittest.TestCase):
    """잘못된 등록부는 분명한 오류로 거절한다 (규칙 4). 모두 가상 항목."""

    def assert_rejected(self, doc, field_part, problem_part):
        with self.assertRaises(ConfigError) as cm:
            registry.validate_registry(doc)
        self.assertIn(field_part, cm.exception.field)
        self.assertIn(problem_part, cm.exception.problem)
        self.assertTrue(str(cm.exception).startswith("face_registry.json: "))
        return cm.exception

    def test_valid_fictional_registry(self):
        # 두 장면 모양. 연습 얼굴은 없다 (연습 역할 거절은 test_registry_v2 의 AC-A1)
        doc = fictional_doc(fictional_face("face-a", status="approved"),
                            fictional_face("face-b", status="rejected"),
                            fictional_face("face-c"))
        reg = registry.validate_registry(doc)
        self.assertEqual([e["id"] for e in registry.approved_rated_faces(reg)], ["face-a"])

    def test_unknown_trait_value(self):
        f = fictional_face("face-a")
        f["traits"]["nose_bridge"]["value"] = "medium"
        e = self.assert_rejected(fictional_doc(f), "faces[0].traits.nose_bridge.value", "unknown trait value")
        self.assertIn("medium", str(e))

    def test_missing_or_extra_trait(self):
        f = fictional_face("face-a")
        del f["traits"]["skin"]
        self.assert_rejected(fictional_doc(f), "faces[0].traits", "exactly the traits")
        f = fictional_face("face-a")
        f["traits"]["chin"] = {"value": "x", "confirmed": False}
        self.assert_rejected(fictional_doc(f), "faces[0].traits", "exactly the traits")

    def test_duplicate_id(self):
        a, b = fictional_face("face-a"), fictional_face("face-a")
        b["file"] = "other.png"
        e = self.assert_rejected(fictional_doc(a, b), "faces[1].id", "duplicate face id")
        self.assertIn("face-a", str(e))

    def test_bad_role_status_and_confirmed(self):
        f = fictional_face("face-a")
        f["role"] = "shown"
        self.assert_rejected(fictional_doc(f), "faces[0].role", "must be one of")
        f = fictional_face("face-a")
        f["status"] = "maybe"
        self.assert_rejected(fictional_doc(f), "faces[0].status", "approved, rejected or null")
        f = fictional_face("face-a")
        f["traits"]["lips"]["confirmed"] = "yes"
        self.assert_rejected(fictional_doc(f), "faces[0].traits.lips.confirmed", "true or false")

    def test_approved_needs_hash_and_owner_checks(self):
        f = fictional_face("face-a", status="approved")
        f["views"]["front"]["image_sha256"] = None
        self.assert_rejected(fictional_doc(f), "faces[0].views.front.image_sha256", "approved face")
        f = fictional_face("face-a", status="approved")
        f["owner_checks"]["not_real_person"] = None
        self.assert_rejected(fictional_doc(f), "faces[0].owner_checks.not_real_person", "approved face")

    def test_duplicate_file_and_hash(self):
        a, b = fictional_face("face-a"), fictional_face("face-b")
        b["views"]["front"]["file"] = a["views"]["front"]["file"]
        b["views"]["profile"]["made_from"] = a["views"]["front"]["file"]   # 측면은 그 정면 파일에서 만든 것
        self.assert_rejected(fictional_doc(a, b), "faces[1].views.front.file", "already used")
        a, b = fictional_face("face-a", sha="a" * 64), fictional_face("face-b", sha="a" * 64)
        self.assert_rejected(fictional_doc(a, b), "faces[1].views.front.image_sha256", "same image hash")

    def test_bad_hash_date_and_file_path(self):
        f = fictional_face("face-a", sha="XYZ")
        self.assert_rejected(fictional_doc(f), "faces[0].views.front.image_sha256", "64 lowercase hex")
        f = fictional_face("face-a")
        f["views"]["front"]["generated_on"] = "yesterday"
        self.assert_rejected(fictional_doc(f), "faces[0].views.front.generated_on", "YYYY-MM-DD")
        f = fictional_face("face-a")
        f["views"]["front"]["file"] = "../face-a.png"
        self.assert_rejected(fictional_doc(f), "faces[0].views.front.file", "plain file name")

    def test_image_data_rejected(self):
        f = fictional_face("face-a")
        f["note"] = "data:image/png;base64," + "QUJD" * 100
        self.assert_rejected(fictional_doc(f), "faces[0].note", "text only")
        f = fictional_face("face-a")
        f["views"]["front"]["face_prompt"] = "A" * 300
        self.assert_rejected(fictional_doc(f), "faces[0].views.front.face_prompt", "text only")

    def test_missing_field_and_empty_faces(self):
        f = fictional_face("face-a")
        del f["owner_checks"]
        self.assert_rejected(fictional_doc(f), "faces[0].owner_checks", "missing field")
        self.assert_rejected(fictional_doc(), "faces", "non-empty list")
        self.assert_rejected({"faces": [fictional_face()]}, "faces_folder", "missing field")

    def test_load_and_save_round_trip(self):
        doc = fictional_doc(fictional_face("face-a", status="approved"))
        with S.temp_data_root() as root:
            p = root / "face_registry.json"
            registry.save_registry(doc, p)
            reg = registry.load_registry(p)
            self.assertEqual(list(reg["faces"]), ["face-a"])
            # 잘못된 내용은 저장하지 않고, 원래 파일도 그대로 둔다
            bad = copy.deepcopy(doc)
            bad["faces"].append(copy.deepcopy(doc["faces"][0]))
            with self.assertRaises(ConfigError):
                registry.save_registry(bad, p)
            self.assertEqual(json.loads(p.read_text(encoding="utf-8")), doc)
            self.assertEqual([x.name for x in root.iterdir() if x.name.endswith(".tmp")], [])
            p.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ConfigError):
                registry.load_registry(p)


class LookupTest(unittest.TestCase):
    """이미지 해시로 찾기: 등록부에 없거나 승인되지 않으면 '등록되지 않음'."""

    def setUp(self):
        self.reg = registry.validate_registry(fictional_doc(
            fictional_face("face-a", status="approved", sha="a" * 64),
            fictional_face("face-b", status="rejected", sha="b" * 64),
            fictional_face("face-c", sha="c" * 64)))

    def test_lookup(self):
        self.assertEqual(registry.registered_face(self.reg, "a" * 64)["id"], "face-a")
        self.assertTrue(registry.is_registered(self.reg, "a" * 64))
        for sha in ("b" * 64, "c" * 64, "d" * 64):
            self.assertIsNone(registry.registered_face(self.reg, sha))
            self.assertFalse(registry.is_registered(self.reg, sha))
        self.assertEqual(registry.find_by_sha256(self.reg, "b" * 64)["id"], "face-b")
        self.assertIsNone(registry.find_by_sha256(self.reg, "d" * 64))
        self.assertEqual(registry.get_face(self.reg, "face-c")["id"], "face-c")
        self.assertIsNone(registry.get_face(self.reg, "face-z"))

    def test_sha256_of_file(self):
        # 가상 바이트 (이미지 아님)
        with S.temp_data_root() as root:
            p = root / "fictional.bin"
            p.write_bytes(b"abc")
            self.assertEqual(registry.sha256_of_file(p),
                             "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")


class FitTest(unittest.TestCase):
    """맞음 규칙 (규칙 2 = AC-A4, 규칙 3)."""

    @classmethod
    def setUpClass(cls):
        cls.vcs = config.load_visible_changes()

    def ac_a4_face(self):
        return fictional_face("face-a4", confirmed=True, traits={
            "eyelid": "monolid", "nose_bridge": "high", "jaw": "narrow", "skin": "smooth", "lips": "thin"})

    def test_ac_a4(self):
        r = fit.fit(self.ac_a4_face(), self.vcs)
        self.assertEqual(set(r), {"double_eyelid", "lip_filler", "rhinoplasty", "contouring", "ultherapy_thermage"})
        self.assertEqual(r["double_eyelid"], {"state": "fits", "visible_change": "P-01", "trait": "eyelid",
                                              "value": "monolid", "reason_key": None})
        self.assertEqual(r["lip_filler"]["state"], "fits")
        self.assertEqual(r["lip_filler"]["visible_change"], "P-03")
        expected = {"rhinoplasty": ("P-06", "nose_bridge", "high"),
                    "contouring": ("P-07", "jaw", "narrow"),
                    "ultherapy_thermage": ("P-08", "skin", "smooth")}
        for treatment, (vid, trait, value) in expected.items():
            self.assertEqual(r[treatment], {"state": "does_not_fit", "visible_change": vid, "trait": trait,
                                            "value": value, "reason_key": "fit.reason.%s.%s" % (trait, value)})
        # 결과의 어떤 값에도 need / 필요 / 추천 이 없다
        for s in all_strings(r):
            for word in BANNED:
                self.assertNotIn(word, s.lower())

    def test_reason_keys_exist_in_strings_and_are_neutral(self):
        strings = config.load_strings()
        r = fit.fit(self.ac_a4_face(), self.vcs)
        keys = [v["reason_key"] for v in r.values() if v["reason_key"]] + [fit.UNCONFIRMED_REASON_KEY]
        for k in keys:
            for lang in ("ko", "en"):
                self.assertIn(k, strings[lang])
                for word in BANNED:
                    self.assertNotIn(word, strings[lang][k].lower())

    def test_unconfirmed_trait_never_fits(self):
        # 모든 특징이 시작 값이지만 확인 전 -> 하나도 fits 가 아니다
        r = fit.fit(fictional_face("face-u", confirmed=False), self.vcs)
        for treatment, v in r.items():
            self.assertEqual(v["state"], "unconfirmed", treatment)
            self.assertEqual(v["reason_key"], "fit.reason.unconfirmed")
            self.assertIsNone(v["value"])
        # 한 특징만 확인 전: 그 시술만 unconfirmed, 나머지는 확인된 값대로
        f = fictional_face("face-v", confirmed=True)
        f["traits"]["lips"]["confirmed"] = False
        r = fit.fit(f, self.vcs)
        self.assertEqual(r["lip_filler"]["state"], "unconfirmed")
        for treatment in ("double_eyelid", "rhinoplasty", "contouring", "ultherapy_thermage"):
            self.assertEqual(r[treatment]["state"], "fits")
        # 특징이 아예 없어도 fits 가 아니다
        del f["traits"]["eyelid"]
        self.assertEqual(fit.fit(f, self.vcs)["double_eyelid"]["state"], "unconfirmed")

    def test_committed_registry_has_no_fits_yet(self):
        reg = registry.load_registry(REGISTRY_PATH)
        allr = fit.fit_registry(reg, self.vcs)
        self.assertEqual(set(allr), set(reg["faces"]))
        for fid, r in allr.items():
            for treatment, v in r.items():
                self.assertEqual(v["state"], "unconfirmed", "%s %s" % (fid, treatment))

    def test_rule_is_data_driven_from_starts_from(self):
        # starts_from 값을 바꾸면 결과도 바뀐다 (코드에 특징 값이 박혀 있지 않다)
        vcs = copy.deepcopy(self.vcs)
        vcs["P-01"]["starts_from"]["value"] = "double"
        vcs["P-01"]["reason_key"] = "fit.reason.eyelid.monolid"
        r = fit.fit(self.ac_a4_face(), vcs)
        self.assertEqual(r["double_eyelid"]["state"], "does_not_fit")
        self.assertEqual(r["double_eyelid"]["reason_key"], "fit.reason.eyelid.monolid")

    def test_states_and_only_keys(self):
        r = fit.fit(self.ac_a4_face(), self.vcs)
        for v in r.values():
            self.assertIn(v["state"], fit.STATES)
            self.assertEqual(set(v), {"state", "visible_change", "trait", "value", "reason_key"})
            if v["reason_key"] is not None:
                self.assertRegex(v["reason_key"], r"^fit\.reason\.[a-z_]+(\.[a-z_]+)?$")


if __name__ == "__main__":
    unittest.main()

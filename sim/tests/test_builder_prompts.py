"""얼굴 만들기 T1 테스트: 코드가 채우는 얼굴 프롬프트 (LLM 없음, ADR 0016).

기대 문장은 시험 대상 모듈이 아니라 표 파일(sim/builder_config.json)과 승인 문서에서 직접 만든다.
모델, 이미지, 네트워크 없음. 유료 API(OpenAI, Anthropic)를 부르지 않는다.
"""
import json
import re
import unittest

import sim_support as S

from builder import picks as P
from builder import prompts as PR

TRAINING_DOC = S.REPO_ROOT / "docs" / "training-face-prompts.md"
V2_DOC = S.REPO_ROOT / "docs" / "sample-face-prompts-v2.md"
# 훈련 얼굴 틀에 원래 있던 특징 부분 (v2 문서가 이 부분을 {TRAITS} / {P_TRAITS} 로 바꿨다)
TRAINING_TRAITS = "Smooth single eyelids (monolids) with no crease, and thin lips"
TRAINING_P_TRAITS = "same smooth single eyelid (monolid) with no crease, same thin lips"


def read_table():
    return json.loads((S.SIM_DIR / "builder_config.json").read_text(encoding="utf-8"))


def doc_block(path, heading):
    """문서에서 heading 아래 첫 ```text 블록의 내용."""
    text = path.read_text(encoding="utf-8")
    start = text.index(heading)
    m = re.search(r"```text\n(.*?)\n```", text[start:], re.S)
    return m.group(1)


def value(doc, trait, vid):
    return next(v for v in doc["traits"][trait]["values"] if v["id"] == vid)


def expected_front(doc, picks, scene_id):
    """표와 v2 문서의 틀로 기대 정면 프롬프트를 만든다 (모듈을 쓰지 않는다)."""
    template = doc_block(V2_DOC, "## Front prompt")
    g = value(doc, "gender", picks["gender"])
    person = "%s %s %s" % (g["front"], value(doc, "age_band", picks["age_band"])["front"].replace("{POSS}", g["possessive"]),
                           value(doc, "body_build", picks["body_build"])["front"])
    order = ["eyelid", "nose", "jaw", "skin", "lips", "face_shape", "hairstyle"]
    parts = [value(doc, t, picks[t])["front"] for t in order]
    traits = ", ".join(parts[:-1]) + ", and " + parts[-1]
    traits = traits[0].upper() + traits[1:]
    scene = next(s["text"] for s in doc["scenes"] if s["id"] == scene_id)
    out = template.replace("{PERSON}", person).replace("{SCENE}", scene).replace("{TRAITS}", traits)
    return out.replace("Square image.", doc["framing_phrase"] + " Square image.")


def expected_profile(doc, picks):
    template = doc_block(V2_DOC, "## Profile prompt")
    order = ["eyelid", "nose", "jaw", "skin", "lips", "face_shape", "hairstyle"]
    return template.replace("{P_TRAITS}", ", ".join(value(doc, t, picks[t])["profile"] for t in order))


PICKS = {"gender": "man", "age_band": "50s", "hairstyle": "bangs", "body_build": "muscular", "eyelid": "double",
         "nose": "aquiline", "jaw": "slim_v", "skin": "smooth", "lips": "full", "face_shape": "slight_asymmetry"}


class Templates(unittest.TestCase):
    def test_front_template_matches_docs(self):
        """틀 확인: prompts.py 의 틀이 승인 문서에 글자 그대로 있다."""
        self.assertIn(PR.FRONT_TEMPLATE, V2_DOC.read_text(encoding="utf-8"))
        self.assertIn(PR.FRONT_TEMPLATE.replace("{TRAITS}", TRAINING_TRAITS), TRAINING_DOC.read_text(encoding="utf-8"))
        self.assertEqual(PR.FRONT_TEMPLATE, doc_block(V2_DOC, "## Front prompt"))

    def test_profile_template_matches_docs(self):
        self.assertIn(PR.PROFILE_TEMPLATE, V2_DOC.read_text(encoding="utf-8"))
        self.assertIn(PR.PROFILE_TEMPLATE.replace("{P_TRAITS}", TRAINING_P_TRAITS),
                      TRAINING_DOC.read_text(encoding="utf-8"))
        self.assertEqual(PR.PROFILE_TEMPLATE, doc_block(V2_DOC, "## Profile prompt"))

    def test_v2_phrases_reused_word_for_word(self):
        # 다섯 맞음 특징의 문구는 v2 문서의 승인 문구 그대로
        v2 = V2_DOC.read_text(encoding="utf-8")
        doc = read_table()
        for trait in ("eyelid", "jaw", "skin", "lips"):
            for v in doc["traits"][trait]["values"]:
                self.assertIn("| %s | %s |" % (v["front"], v["profile"][len("same "):]), v2, (trait, v["id"]))
        for vid in ("low_flat", "high_straight"):
            v = value(doc, "nose", vid)
            self.assertIn("| %s | %s |" % (v["front"], v["profile"][len("same "):]), v2, vid)


class FrontAndProfile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = read_table()

    def test_front_prompt_equals_filled_template(self):
        """AC-1: 정해진 고른 값 + 장면 -> 표 문구를 정한 순서로 채운 틀과 똑같다."""
        scene = PR.pick_scenes(1, seed=11)[0]
        self.assertEqual(PR.front_prompt(PICKS, scene), expected_front(self.doc, PICKS, scene))
        for s in self.doc["scenes"]:
            self.assertEqual(PR.front_prompt(PICKS, s["id"]), expected_front(self.doc, PICKS, s["id"]))

    def test_profile_prompt_equals_filled_template(self):
        self.assertEqual(PR.profile_prompt(PICKS), expected_profile(self.doc, PICKS))

    def test_default_front_prompt_literal(self):
        # 사람이 읽을 수 있게 기본값 정면 프롬프트를 글자 그대로 적어 둔다 (표 문구가 바뀌면 여기도 바뀐다)
        want = ("Create image: A realistic everyday photo of a fictional Korean-appearing woman in her 30s with an "
                "average build, facing the camera, in a bookshop. Smooth single eyelids (monolids) with no crease, "
                "a low, flat nose bridge, a broad, square jaw, forehead lines and visible pores, thin lips, even "
                "facial features, and short hair. Eyes open, mouth closed, nothing covering the eyes or lips, "
                "no glasses, no lipstick. Upper-body photo. Square image. Fictional person, not based on any real "
                "individual.")
        self.assertEqual(PR.front_prompt({}, "bookshop"), want)

    def test_default_profile_prompt_literal(self):
        want = ("Create image: The same person as in the uploaded photo, in the same place, now photographed from "
                "the side: a true 90-degree side profile, like a standard clinical lateral (profile) photograph, "
                "facing the right edge of the image. Only the right eye is visible, and the nose, lips and chin are "
                "outlined against the background. Same face, same smooth single eyelid (monolid) with no crease, "
                "same low, flat nose bridge, same broad, square jaw, same forehead lines and visible pores, same "
                "thin lips, same even facial features, same short hair, mouth closed, eye open, nothing covering "
                "the eye or lips. Square image. Fictional person, not based on any real individual.")
        self.assertEqual(PR.profile_prompt({}), want)

    def test_partial_picks_use_defaults(self):
        full = P.normalise({"nose": "aquiline"})
        self.assertEqual(PR.front_prompt({"nose": "aquiline"}, "bookshop"), expected_front(self.doc, full, "bookshop"))
        self.assertIn("aquiline nose", PR.front_prompt({"nose": "aquiline"}, "bookshop"))

    def test_seventies_and_possessive(self):
        p = PR.person_phrase({"gender": "man", "age_band": "70s_plus", "body_build": "slim"})
        self.assertEqual(p, "man in his 70s or older with a slim build")

    def test_same_input_same_prompt(self):
        """AC-1/49: 같은 고른 값 + 같은 장면 -> 같은 문장."""
        self.assertEqual(PR.front_prompt(PICKS, "cafe_window"), PR.front_prompt(dict(PICKS), "cafe_window"))
        self.assertEqual(PR.profile_prompt(PICKS), PR.profile_prompt(dict(PICKS)))

    def test_framing_phrase_once(self):
        text = PR.front_prompt(PICKS, "balcony")
        self.assertEqual(text.count(self.doc["framing_phrase"]), 1)
        self.assertNotIn(self.doc["framing_phrase"], PR.profile_prompt(PICKS))

    def test_no_placeholder_left(self):
        for text in (PR.front_prompt(PICKS, "balcony"), PR.profile_prompt(PICKS)):
            self.assertNotIn("{", text)
            self.assertNotIn("}", text)

    def test_unknown_scene_or_pick(self):
        with self.assertRaises(PR.PromptError):
            PR.front_prompt({}, "moon")
        with self.assertRaises(P.PickError):
            PR.front_prompt({"nose": "button"}, "bookshop")
        with self.assertRaises(P.PickError):
            PR.profile_prompt({"ears": "big"})


class FixLines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = read_table()

    def test_appends_exactly_one_line(self):
        """AC-1: 고침 문장은 승인된 것 하나만, 그 밖에는 아무것도 붙지 않는다."""
        base = PR.front_prompt(PICKS, "bookshop")
        for fid, line in self.doc["fix_lines"].items():
            out = PR.with_fix_line(base, fid)
            self.assertEqual(out, base + " " + line)
            added = out[len(base):].strip()
            self.assertEqual([k for k, l in self.doc["fix_lines"].items() if l == added], [fid])
        prof = PR.profile_prompt(PICKS)
        self.assertEqual(PR.with_fix_line(prof, "not_90_degrees"), prof + " " + self.doc["fix_lines"]["not_90_degrees"])

    def test_unknown_fix_line(self):
        with self.assertRaises(PR.PromptError):
            PR.with_fix_line("x", "make_it_better")


class Scenes(unittest.TestCase):
    def test_repeatable_and_different(self):
        """AC-1/49: pick_scenes(3, seed) 는 같은 seed 면 같고, 서로 다른 장면 3개."""
        ids = {s["id"] for s in read_table()["scenes"]}
        a = PR.pick_scenes(3, seed=42)
        self.assertEqual(a, PR.pick_scenes(3, seed=42))
        self.assertEqual(len(a), 3)
        self.assertEqual(len(set(a)), 3)
        self.assertTrue(set(a) <= ids)
        # 여러 seed 에서도 늘 서로 다르다
        for seed in range(30):
            b = PR.pick_scenes(3, seed)
            self.assertEqual(len(set(b)), 3, seed)
        # 다른 seed 는 (대부분) 다른 장면을 고른다
        self.assertGreater(len({tuple(PR.pick_scenes(3, s)) for s in range(30)}), 5)

    def test_bad_n(self):
        n = len(read_table()["scenes"])
        self.assertEqual(len(PR.pick_scenes(n, 0)), n)
        for bad in (0, n + 1, "3"):
            with self.assertRaises(PR.PromptError):
                PR.pick_scenes(bad, 0)


class NoPaidApi(unittest.TestCase):
    def test_builder_modules_import_no_api_client(self):
        # 이 단위의 코드는 OpenAI, Anthropic 을 전혀 쓰지 않는다
        for name in ("picks.py", "prompts.py", "__init__.py"):
            src = (S.SIM_DIR / "builder" / name).read_text(encoding="utf-8").lower()
            for w in ("openai", "anthropic", "requests", "urllib", "http"):
                self.assertNotIn(w, src, (name, w))


if __name__ == "__main__":
    unittest.main()

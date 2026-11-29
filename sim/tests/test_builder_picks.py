"""얼굴 만들기 T1 테스트: 특징 고르기 표(sim/builder_config.json), 고른 값 -> 얼굴 특징, 맞음 미리보기.

모델, 이미지, 네트워크 없음. 유료 API(OpenAI, Anthropic)를 부르지 않는다. 표만 읽는다.
"""
import copy
import json
import unittest

import sim_support as S

from builder import picks as P
from simulator import config, fit

# 판단하는 말 (스펙의 금지어). 영어는 소문자로 바꿔서 찾는다.
BANNED_EN = ("need", "flaw", "problem", "ideal")
BANNED_KO = ("필요", "추천", "적합", "결점", "문제")
# 수술/시술을 가리키는 일반 낱말 (표 문구에 있으면 안 된다)
GENERIC_PROCEDURE_WORDS = ("surgery", "surgical", "procedure", "treatment", "filler", "botox", "implant",
                           "rhinoplasty", "blepharoplasty", "augmentation", "thermage", "ultherapy",
                           "수술", "시술", "성형", "필러", "보톡스")


def read_json(name):
    return json.loads((S.SIM_DIR / name).read_text(encoding="utf-8"))


def procedure_names():
    """시술 이름과 키: visible_changes.json 의 treatment id, treatment_key 와 그 ko/en 이름,
    procedures.json 의 procedure id. (procedures.json 의 name 문자열은 '코', 'Lips' 같은 부위 이름이라 넣지 않는다.)"""
    strings = read_json("strings.json")
    vcs = read_json("visible_changes.json")["visible_changes"]
    names = set(GENERIC_PROCEDURE_WORDS)
    for vid, e in vcs.items():
        names.update([vid.lower(), e["treatment"].lower(), e["treatment_key"].lower()])
        for lang in ("ko", "en"):
            names.add(strings[lang][e["treatment_key"]].lower())
    names.update(pid.lower() for pid in read_json("procedures.json")["procedures"])
    return sorted(names)


def table_texts(doc):
    """표에서 프롬프트로 들어갈 수 있는 모든 글 (값 문구, 장면, 틀 잡는 문장, 고침 문장) 과 id.
    '_' 로 시작하는 설명(note)은 주인이 읽는 설명이라 넣지 않는다."""
    out = []
    for tid, t in doc["traits"].items():
        out.append(("traits.%s" % tid, tid))
        for v in t["values"]:
            for k in ("id", "front", "profile", "possessive"):
                if k in v:
                    out.append(("traits.%s.%s.%s" % (tid, v["id"], k), v[k]))
    for s in doc["scenes"]:
        out.append(("scenes.%s" % s["id"], s["id"] + " " + s["text"]))
    out.append(("framing_phrase", doc["framing_phrase"]))
    for k, line in doc["fix_lines"].items():
        out.append(("fix_lines.%s" % k, k + " " + line))
    return out


class TableFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = read_json("builder_config.json")
        cls.table = P.load_table()
        cls.strings = read_json("strings.json")

    def test_status_is_approved(self):
        # 주인이 2026-11-27 에 승인했다 (커밋 1304c6b)
        self.assertEqual(self.doc["status"], "APPROVED")
        self.assertIn("approves", self.doc["_note"])

    def test_traits_in_order(self):
        self.assertEqual(list(self.table["traits"]), ["gender", "age_band", "hairstyle", "body_build", "eyelid",
                                                      "nose", "jaw", "skin", "lips", "face_shape"])

    def test_spec_draft_values_present(self):
        ids = {tid: [v["id"] for v in t["values"]] for tid, t in self.table["traits"].items()}
        self.assertEqual(ids["gender"], ["woman", "man"])
        self.assertEqual(ids["age_band"], ["20s", "30s", "40s", "50s", "60s", "70s_plus"])
        self.assertEqual(len(ids["hairstyle"]), 6)
        self.assertEqual(ids["body_build"], ["slim", "average", "full", "muscular"])
        self.assertEqual(len(ids["nose"]), 3)
        self.assertIn("aquiline", ids["nose"])
        self.assertEqual(ids["face_shape"], ["even", "slight_asymmetry"])
        # 앞머리와 턱을 덮는 머리는 주의 문구가 있다
        warned = [v["id"] for v in self.table["traits"]["hairstyle"]["values"] if "warning_key" in v]
        self.assertEqual(warned, ["bangs", "long_over_jaw"])

    def test_every_value_complete(self):
        """AC-2: 값마다 두 문구, ko/en 이름, 올바른 맞음 효과. 특징마다 기본값 하나."""
        for tid, t in self.table["traits"].items():
            for lang in ("ko", "en"):
                self.assertTrue(self.strings[lang].get(t["name_key"], "").strip(), (lang, t["name_key"]))
            self.assertEqual(sum(1 for v in t["values"] if v["default"]), 1, tid)
            for v in t["values"]:
                where = (tid, v["id"])
                self.assertTrue(v["front"].strip(), where)
                self.assertTrue(v["profile"].startswith("same "), where)
                for lang in ("ko", "en"):
                    self.assertTrue(self.strings[lang].get(v["name_key"], "").strip(), (lang, v["name_key"]))
                if "warning_key" in v:
                    for lang in ("ko", "en"):
                        self.assertTrue(self.strings[lang].get(v["warning_key"], "").strip(),
                                        (lang, v["warning_key"]))
                eff = v["fit"]
                if eff is not None:
                    self.assertEqual(set(eff), {"trait", "value"}, where)
                    self.assertIn(eff["trait"], ("eyelid", "nose_bridge", "jaw", "skin", "lips"), where)
                    self.assertIn(eff["value"], config.TRAIT_VALUES[eff["trait"]], where)

    def test_aquiline_sets_high_bridge(self):
        aq = P.value_entry(self.table, "nose", "aquiline")
        self.assertEqual(aq["fit"], {"trait": "nose_bridge", "value": "high"})

    def test_every_fit_trait_reachable(self):
        # 다섯 맞음 특징의 값 두 개가 모두 표에서 고를 수 있다
        reach = {(v["fit"]["trait"], v["fit"]["value"]) for t in self.table["traits"].values()
                 for v in t["values"] if v["fit"]}
        for trait, values in config.TRAIT_VALUES.items():
            for value in values:
                self.assertIn((trait, value), reach)

    def test_no_banned_words_in_table(self):
        """AC-2: 표, 장면, 틀 잡는 문장, 고침 문장에 판단하는 말과 시술 이름이 없다."""
        names = procedure_names()
        self.assertIn("rhinoplasty", names)
        self.assertIn("쌍꺼풀 수술", names)
        self.assertIn("double_eyelid", names)
        for where, text in table_texts(self.doc):
            low = text.lower()
            for w in BANNED_EN + BANNED_KO:
                self.assertNotIn(w, low, where)
            for n in names:
                self.assertNotIn(n, low, (where, n))

    def test_fix_lines_ids(self):
        self.assertEqual(set(self.table["fix_lines"]), {"not_90_degrees", "wrong_direction", "trait_wrong",
                                                        "different_person", "more_than_one_face",
                                                        "face_too_small"})

    def test_framing_phrase(self):
        self.assertIn("upper-body photo", self.table["framing_phrase"].lower())


class BuilderStrings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = read_json("strings.json")
        cls.keys = sorted(k for k in cls.strings["ko"] if k.startswith("builder."))

    def test_keys_in_both_languages(self):
        self.assertEqual(self.keys, sorted(k for k in self.strings["en"] if k.startswith("builder.")))
        self.assertGreaterEqual(len(self.keys), 40)
        for k in self.keys:
            for lang in ("ko", "en"):
                v = self.strings[lang][k]
                self.assertTrue(isinstance(v, str) and v.strip(), (lang, k))

    def test_every_table_key_exists(self):
        table = P.load_table()
        keys = set()
        for t in table["traits"].values():
            keys.add(t["name_key"])
            for v in t["values"]:
                keys.update(v[k] for k in ("name_key", "warning_key") if k in v)
        for k in keys:
            self.assertIn(k, self.keys)

    def test_no_banned_words_in_builder_strings(self):
        names = [n for n in procedure_names() if n not in GENERIC_PROCEDURE_WORDS] + ["수술", "시술", "성형"]
        for k in self.keys:
            ko, en = self.strings["ko"][k], self.strings["en"][k].lower()
            for w in BANNED_KO:
                self.assertNotIn(w, ko, k)
            for w in BANNED_EN + ("recommend", "fix"):
                self.assertNotIn(w, en, k)
            for n in names:
                self.assertNotIn(n, ko.lower(), (k, n))
                self.assertNotIn(n, en, (k, n))


class TableRejects(unittest.TestCase):
    def setUp(self):
        self.doc = read_json("builder_config.json")

    def assert_rejected(self, field):
        with self.assertRaises(P.BuilderConfigError) as cm:
            P.validate_table(self.doc)
        self.assertEqual(cm.exception.field, field)
        self.assertIn(field, str(cm.exception))
        self.assertIn("builder_config.json", str(cm.exception))

    def test_missing_front_phrase(self):
        del self.doc["traits"]["nose"]["values"][2]["front"]
        self.assert_rejected("traits.nose.values[2].front")

    def test_profile_not_same_form(self):
        self.doc["traits"]["lips"]["values"][0]["profile"] = "thin lips"
        self.assert_rejected("traits.lips.values[0].profile")

    def test_two_defaults(self):
        self.doc["traits"]["jaw"]["values"][1]["default"] = True
        self.assert_rejected("traits.jaw.values")

    def test_bad_fit_value(self):
        self.doc["traits"]["nose"]["values"][2]["fit"]["value"] = "very_high"
        self.assert_rejected("traits.nose.values[2].fit.value")

    def test_bad_fit_trait(self):
        self.doc["traits"]["face_shape"]["values"][1]["fit"] = {"trait": "symmetry", "value": "low"}
        self.assert_rejected("traits.face_shape.values[1].fit.trait")

    def test_missing_fit_field(self):
        del self.doc["traits"]["skin"]["values"][0]["fit"]
        self.assert_rejected("traits.skin.values[0].fit")

    def test_missing_fix_line(self):
        del self.doc["fix_lines"]["face_too_small"]
        self.assert_rejected("fix_lines")

    def test_trait_order(self):
        traits = self.doc["traits"]
        self.doc["traits"] = {k: traits[k] for k in reversed(list(traits))}
        self.assert_rejected("traits")

    def test_bad_status(self):
        self.doc["status"] = "maybe"
        self.assert_rejected("status")


class Picks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = P.load_table()
        cls.vcs = config.load_visible_changes()

    def test_defaults(self):
        d = P.defaults(self.table)
        self.assertEqual(list(d), list(self.table["traits"]))
        self.assertEqual(d["gender"], "woman")
        self.assertEqual(d["face_shape"], "even")

    def test_normalise_fills_defaults(self):
        n = P.normalise({"nose": "aquiline"}, self.table)
        self.assertEqual(n["nose"], "aquiline")
        self.assertEqual(n["eyelid"], P.defaults(self.table)["eyelid"])
        self.assertEqual(list(n), list(self.table["traits"]))
        self.assertEqual(P.normalise(None, self.table), P.defaults(self.table))

    def test_normalise_does_not_change_input(self):
        picks = {"nose": "aquiline"}
        before = copy.deepcopy(picks)
        P.normalise(picks, self.table)
        self.assertEqual(picks, before)

    def test_unknown_trait_or_value(self):
        with self.assertRaises(P.PickError):
            P.normalise({"ears": "big"}, self.table)
        with self.assertRaises(P.PickError):
            P.normalise({"nose": "button"}, self.table)
        with self.assertRaises(P.PickError):
            P.traits_for({"lips": "huge"}, self.table)

    def test_traits_for_shape(self):
        traits = P.traits_for({"nose": "aquiline", "eyelid": "double"}, self.table)
        # 등록부 얼굴과 같은 모양: 다섯 맞음 특징, 각각 {value, confirmed: True}
        self.assertEqual(set(traits), set(config.TRAIT_VALUES))
        self.assertEqual(traits["nose_bridge"], {"value": "high", "confirmed": True})
        self.assertEqual(traits["eyelid"], {"value": "double", "confirmed": True})
        for t in traits.values():
            self.assertIs(t["confirmed"], True)
        # 맞음 효과가 없는 특징(성별, 머리, 얼굴 좌우 등)은 들어가지 않는다
        for tid in ("gender", "age_band", "hairstyle", "body_build", "face_shape", "nose"):
            self.assertNotIn(tid, traits)

    def test_confirmed_only_for_traits_a_pick_sets(self):
        # 맞음 효과가 없는 값만 있는 표(가상)라면 확인된 특징이 하나도 없다
        doc = copy.deepcopy(self.table)
        for v in doc["traits"]["lips"]["values"]:
            v["fit"] = None
        traits = P.traits_for({}, doc)
        self.assertNotIn("lips", traits)
        self.assertEqual(set(traits), set(config.TRAIT_VALUES) - {"lips"})
        out = fit.fit({"traits": traits}, self.vcs)
        self.assertEqual(out["lip_filler"]["state"], fit.UNCONFIRMED)

    def test_aquiline_rhinoplasty_does_not_fit(self):
        """fit: 매부리코 -> P-06 does_not_fit, 보통의 중립 이유 키 (fit.py 그대로)."""
        traits = P.traits_for({"nose": "aquiline"}, self.table)
        out = fit.fit({"traits": traits}, self.vcs)
        p06 = self.vcs["P-06"]
        r = out[p06["treatment"]]
        self.assertEqual(r["visible_change"], "P-06")
        self.assertEqual(r["state"], fit.DOES_NOT_FIT)
        self.assertEqual(r["reason_key"], "fit.reason.nose_bridge.high")
        self.assertEqual(r["reason_key"], p06["reason_key"])
        self.assertEqual(r["value"], "high")

    def test_monolid_double_eyelid_fits(self):
        out = P.fit_preview({"eyelid": "monolid"}, self.vcs, self.table)
        r = out[self.vcs["P-01"]["treatment"]]
        self.assertEqual(r["state"], fit.FITS)
        self.assertIsNone(r["reason_key"])

    def test_fit_preview_equals_fit_module(self):
        picks = {"nose": "aquiline", "eyelid": "double", "jaw": "slim_v", "skin": "smooth", "lips": "full"}
        traits = P.traits_for(picks, self.table)
        self.assertEqual(P.fit_preview(picks, self.vcs, self.table), fit.fit({"traits": traits}, self.vcs))
        # 이미 모두 그런 모습이라 다섯 가지 모두 보여 줄 차이가 없다
        for r in P.fit_preview(picks, self.vcs, self.table).values():
            self.assertEqual(r["state"], fit.DOES_NOT_FIT)

    def test_default_picks_fit_everything(self):
        # 기본값은 다섯 변화의 시작 값과 같아서 모두 fits
        for r in P.fit_preview({}, self.vcs, self.table).values():
            self.assertEqual(r["state"], fit.FITS)

    def test_warnings_for(self):
        self.assertEqual(P.warnings_for({}, self.table), [])
        self.assertEqual(P.warnings_for({"hairstyle": "bangs"}, self.table),
                         [{"trait": "hairstyle", "value": "bangs", "warning_key": "builder.warn.bangs"}])


if __name__ == "__main__":
    unittest.main()

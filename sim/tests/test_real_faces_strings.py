"""T1 (real faces and rename) 테스트: strings.json 의 새 문구 (실제 얼굴, 사진 올리기 자리, 부제목).

승인된 한국어 문구는 ADR 0017 과 스펙에서 그대로 읽어 와 비교한다.
그래서 이 파일에는 한글을 직접 쓰지 않는다 (금지어도 \\u 이스케이프로 적는다).
"""
import json
import re
import unittest

import sim_support as S

ADR_0017 = S.REPO_ROOT / "docs" / "adr" / "0017-consented-real-faces-and-optional-profile-view.md"
SPEC = S.REPO_ROOT / "docs" / "real-faces-and-rename-spec.md"

# face_input 의 거절 코드 하나에 다시 찍기 안내 키 하나 (백엔드가 reason_key 로 돌려준다)
REASON_CODES = ["no_face", "multiple_faces", "not_frontal", "not_profile", "wrong_direction"]
RETAKE_KEYS = ["upload.retake." + c for c in REASON_CODES]

NEW_KEYS = [
    "real.name", "real.badge", "label.real_original", "view.profile_missing",
    "upload.card", "upload.badge", "upload.intro", "upload.slot.front", "upload.slot.profile",
    "upload.button.file", "upload.button.camera", "upload.button.capture", "upload.button.close",
    "upload.checking", "upload.pass", "app.subtitle",
] + RETAKE_KEYS

# 금지어: 필요 / 추천 / 적합 / 개선 (한국어), need / suitable / recommend / improve (영어)
BANNED_KO = ["\ud544\uc694", "\ucd94\ucc9c", "\uc801\ud569", "\uac1c\uc120"]
BANNED_EN = ["need", "suitable", "recommend", "improve"]
STITCH_KO = "\ubd09\ud569"  # 봉합


def load_strings():
    return json.loads((S.SIM_DIR / "strings.json").read_text(encoding="utf-8"))


def approved_wording():
    """ADR 0017 의 'Approved wording' 문단에서 따옴표 안 문구를 순서대로 꺼낸다.
    순서: 카드, 안내, 통과 문구, 다시 찍기 안내 5개 (no_face, multiple_faces, not_frontal, not_profile, wrong_direction)."""
    text = ADR_0017.read_text(encoding="utf-8")
    line = next(l for l in text.splitlines() if l.startswith("The planned own-photo upload"))
    part = line.split("Approved wording", 1)[1]
    quoted = re.findall(r'"([^"]+)"', part)
    if len(quoted) != 8:
        raise AssertionError("ADR 0017 approved wording: expected 8 quoted texts, got %d" % len(quoted))
    return {"card": quoted[0], "intro": quoted[1], "pass": quoted[2], "retake": quoted[3:]}


def quoted_after(text, prefix):
    """text 안에서 prefix 바로 뒤 따옴표 문구 하나."""
    m = re.search(re.escape(prefix) + r'\s*"([^"]+)"', text)
    if m is None:
        raise AssertionError("not found: " + prefix)
    return m.group(1)


class NewKeysExist(unittest.TestCase):
    """AC-15: 새 키가 ko, en 둘 다 있고 비어 있지 않은 문자열이다."""

    @classmethod
    def setUpClass(cls):
        cls.s = load_strings()

    def test_every_new_key_in_ko_and_en(self):
        for k in NEW_KEYS:
            for lang in ("ko", "en"):
                v = self.s[lang].get(k)
                self.assertIsInstance(v, str, (lang, k))
                self.assertTrue(v.strip(), (lang, k))

    def test_placeholders_match_between_languages(self):
        for k in NEW_KEYS:
            ko = set(re.findall(r"\{\w+\}", self.s["ko"][k]))
            en = set(re.findall(r"\{\w+\}", self.s["en"][k]))
            self.assertEqual(ko, en, k)

    def test_real_name_has_number(self):
        for lang in ("ko", "en"):
            self.assertIn("{number}", self.s[lang]["real.name"], lang)

    def test_pass_line_has_minutes(self):
        for lang in ("ko", "en"):
            self.assertIn("{minutes}", self.s[lang]["upload.pass"], lang)

    def test_retake_key_per_reason_code(self):
        # face_input 의 실제 코드 이름과 같아야 키를 바로 만들 수 있다
        import simulator.face_input as fi
        codes = [fi.NO_FACE, fi.MULTIPLE_FACES, fi.NOT_FRONTAL, fi.NOT_PROFILE, fi.WRONG_DIRECTION]
        self.assertEqual(codes, REASON_CODES)
        for c in codes:
            self.assertIn("upload.retake." + c, self.s["ko"])


class ApprovedWording(unittest.TestCase):
    """ADR 0017 과 스펙의 승인 문구와 글자 하나까지 같다."""

    @classmethod
    def setUpClass(cls):
        cls.s = load_strings()
        cls.adr = approved_wording()
        cls.adr_text = ADR_0017.read_text(encoding="utf-8")
        cls.spec = SPEC.read_text(encoding="utf-8")

    def test_retake_hints_exact(self):
        got = [self.s["ko"][k] for k in RETAKE_KEYS]
        self.assertEqual(got, self.adr["retake"])

    def test_pass_line_exact(self):
        self.assertEqual(self.s["ko"]["upload.pass"], self.adr["pass"])

    def test_intro_exact(self):
        self.assertEqual(self.s["ko"]["upload.intro"], self.adr["intro"])

    def test_card_and_badge(self):
        # ADR 의 카드 문구는 "카드 [배지]" 모양
        card, badge = re.fullmatch(r"(.+?) \[(.+)\]", self.adr["card"]).groups()
        self.assertEqual(self.s["ko"]["upload.card"], card)
        self.assertEqual(self.s["ko"]["upload.badge"], badge)

    def test_real_badge_exact(self):
        self.assertEqual(self.s["ko"]["real.badge"], quoted_after(self.adr_text, "with the badge"))

    def test_real_name_matches_adr(self):
        first = quoted_after(self.adr_text, "a real face is")
        self.assertEqual(self.s["ko"]["real.name"].format(number=1), first)

    def test_profile_missing_note_exact(self):
        self.assertEqual(self.s["ko"]["view.profile_missing"], quoted_after(self.spec, "disabled with the note"))

    def test_app_subtitle(self):
        self.assertEqual(self.s["ko"]["app.subtitle"], quoted_after(self.spec, "A new `app.subtitle` holds"))
        self.assertEqual(self.s["en"]["app.subtitle"], "Cosmetic treatment information")


class NoBannedWords(unittest.TestCase):
    """AC-18: 새 문구에 금지어 없음, 어떤 UI 문구에도 봉합 / stitch 없음."""

    @classmethod
    def setUpClass(cls):
        cls.s = load_strings()

    def test_new_strings_have_no_banned_words(self):
        for k in NEW_KEYS + ["tab.no_upload"]:
            for lang in ("ko", "en"):
                v = self.s[lang][k].lower()
                for w in BANNED_KO + BANNED_EN:
                    self.assertNotIn(w, v, (lang, k, w))

    def test_no_stitch_in_any_ui_string(self):
        for lang in ("ko", "en"):
            for k, v in self.s[lang].items():
                text = " ".join(v) if isinstance(v, list) else str(v)
                self.assertNotIn(STITCH_KO, text, (lang, k))
                self.assertNotIn("stitch", text.lower(), (lang, k))


class NoUploadReworded(unittest.TestCase):
    """tab.no_upload 가 더는 '사진을 올릴 수 없다' 고 말하지 않는다 (카드가 확인용 사진을 받으므로)."""

    def test_no_longer_says_cannot_upload(self):
        s = load_strings()
        # 예전 문구: "이 화면에서는 사진을 올릴 수 없습니다" / "Photos cannot be uploaded on this screen"
        self.assertNotIn("\uc62c\ub9b4 \uc218 \uc5c6", s["ko"]["tab.no_upload"])
        self.assertNotIn("cannot be uploaded", s["en"]["tab.no_upload"].lower())


if __name__ == "__main__":
    unittest.main()

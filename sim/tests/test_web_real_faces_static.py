"""실제 인물 얼굴 T8: web/ 소스를 브라우저 없이 읽어서 검사한다 (ADR 0017 §6, §7).

- AC-16 (배지와 실제 사진 라벨): 얼굴 고르기의 실제 인물 배지와 원본의 실제 사진 라벨에
         data-safety-text 표시가 있고, 움직임/흐림 클래스가 없다. 배지를 품은 카드에도 움직임이 없다.
- 이름: 실제 인물 카드는 name_key 에 {number} 를 넣어 보이고, face_id 나 "AI로 생성한 얼굴" 글을 쓰지 않는다.
- 순서: 얼굴 고르기는 백엔드 순서를 그대로 쓴다 (정렬하지 않고, 만든 얼굴 항목을 따로 넣지 않는다).
- 보기 전환: 측면이 없는 얼굴은 측면 버튼이 disabled + aria-disabled 이고, view.profile_missing 설명이
         aria-describedby 로 이어진다. 시뮬레이터 탭은 얼굴의 보기 목록을 넘기고, 없는 보기면 정면을 보인다.
- 비교 상자: 실제 인물 얼굴이면 tab.original ("AI 생성 얼굴") 대신 원본 라벨 키를 쓴다.
- AC-17 (일부): 바꾼 웹 파일에 effect 훅(useEffect, useLayoutEffect 등)이 없다.
- 바꾼 웹 파일에는 (주석을 빼면) 한글이 없다: 보이는 글은 모두 문구 파일에서 온다.
"""

import json
import re
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from source_comments import strip_comments

SRC_DIR = sim_support.REPO_ROOT / "web" / "src"
STRINGS_PATH = sim_support.SIM_DIR / "strings.json"

CHANGED = ("FacePicker.jsx", "ViewSwitcher.jsx", "SimulatorTab.jsx", "TreatmentView.jsx", "ComparisonBox.jsx",
           "api.js")
MARKER = "data-safety-text"
EFFECT = re.compile(r"\buse\w*Effect\b")
HANGUL = re.compile("[ᄀ-ᇿ㄰-㆏ꥠ-꥿가-힯ힰ-퟿]")
# 안전 문구(와 그것을 품은 카드)에 있으면 안 되는 움직임/흐림 클래스
MOTION_OR_OPACITY = re.compile(
    r"(?<![\w-])(?:[\w-]+:)*!?-?(?:animate-|transition|opacity-|duration-|delay-|ease-|scale-|translate-|"
    r"rotate-|blur-|fade|invisible|motion-safe)")


def src(name):
    return strip_comments((SRC_DIR / name).read_text(encoding="utf-8"), ".jsx")


def function_body(source, name):
    """'function <name>(' 다음의 { ... } 본문을 중괄호 짝을 세어 잘라낸다."""
    match = re.search(r"function\s+%s\s*\(" % re.escape(name), source)
    if match is None:
        raise AssertionError("function %s not found" % name)
    # 인자 목록의 ({ ... }) 를 건너뛰고 본문의 { 를 찾는다
    depth = 0
    i = match.end() - 1
    while True:
        if source[i] == "(":
            depth += 1
        elif source[i] == ")":
            depth -= 1
            if depth == 0:
                break
        i += 1
    start = source.index("{", i)
    depth = 0
    for j in range(start, len(source)):
        if source[j] == "{":
            depth += 1
        elif source[j] == "}":
            depth -= 1
            if depth == 0:
                return source[start:j + 1]
    raise AssertionError("function %s has no closing brace" % name)


def opening_tag_around(source, anchor, tag):
    """anchor 바로 앞에서 열린 <tag ...> 의 여는 태그 글."""
    pos = source.index(anchor)
    start = source.rindex("<" + tag, 0, pos)
    end = source.index(">", start)
    # 속성 안의 => 나 {..} 의 > 를 건너뛰기 위해 중괄호 깊이를 센다
    depth = 0
    for k in range(start, len(source)):
        c = source[k]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == ">" and depth == 0 and source[k - 1] != "=":
            end = k
            break
    return source[start:end + 1]


def const_string(source, name):
    """`const NAME = "..." + "..."` 의 글을 이어 붙여 돌려준다."""
    m = re.search(r"const\s+%s\s*=\s*((?:\"[^\"]*\"\s*\+?\s*)+);" % re.escape(name), source)
    if m is None:
        raise AssertionError("const %s not found" % name)
    return "".join(re.findall(r"\"([^\"]*)\"", m.group(1)))


class RealFacePickerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.picker = src("FacePicker.jsx")
        cls.card = function_body(cls.picker, "RealFaceCard")

    def test_real_items_render_by_kind(self):
        # kind 가 real 인 항목만 실제 인물 카드로 그린다. 다른 항목(샘플)은 예전 모양 그대로
        self.assertRegex(self.picker, r'face\.kind\s*===\s*"real"')
        self.assertIn('t("tab.face_thumb_label")', self.picker)

    def test_real_name_uses_name_key_and_number(self):
        # 번호 이름: name_key 에 {number} 를 넣는다. face_id 는 글자로 보이지 않는다
        self.assertRegex(self.card, r"t\(\s*face\.name_key\s*,\s*\{\s*number:\s*face\.number\s*\}\s*\)")
        self.assertNotRegex(self.card, r">\s*\{\s*face\.face_id\s*\}")
        self.assertNotRegex(self.card, r"\{\s*badgeId\s*\}\s*<")
        # 실제 사진에 "AI로 생성한 얼굴" 글을 쓰지 않는다
        self.assertNotIn("tab.face_thumb_label", self.card)
        self.assertNotIn("tab.face_alt", self.card)

    def test_badge_is_marked_safety_text_without_motion(self):
        # AC-16: 배지에 표시가 있고, 배지와 카드(감싸는 div, 버튼)에 움직임/흐림 클래스가 없다
        badge = opening_tag_around(self.card, "t(face.badge_key)", "span")
        self.assertIn(MARKER, badge)
        badge_class = const_string(self.picker, "REAL_BADGE_CLASS")
        self.assertIn("REAL_BADGE_CLASS", badge)
        self.assertIsNone(MOTION_OR_OPACITY.search(badge), badge)
        self.assertIsNone(MOTION_OR_OPACITY.search(badge_class), badge_class)
        self.assertNotIn("style=", badge)
        # 카드 쪽: 움직임 클래스 묶음(CARD_MOTION)을 쓰지 않고, 직접 쓴 클래스에도 움직임이 없다
        self.assertNotIn("CARD_MOTION", self.card)
        self.assertNotIn("--stagger-i", self.card)
        for literal in re.findall(r"\"([^\"]*)\"", self.card):
            self.assertNotRegex(literal, r"(?<![\w-])(?:[\w-]+:)*-?(?:animate-|transition|translate-|rotate-)",
                                literal)
        # 배지는 버튼 밖에 있다: 버튼이 잠겨 흐려져도(disabled:opacity-40) 배지는 그대로
        self.assertLess(self.card.index("</button>"), self.card.index("t(face.badge_key)"))

    def test_list_order_kept_and_no_built_entry(self):
        # 백엔드 순서 그대로 (정렬, 뒤집기, 거르기 없음). 만든 얼굴 항목을 따로 넣지 않는다
        for word in (".sort(", ".reverse(", ".filter(", "built", "builder"):
            self.assertNotIn(word, self.picker, word)
        self.assertIn("faces.map(", self.picker)


class RealFaceStringsTest(unittest.TestCase):
    def test_keys_exist_in_both_languages(self):
        strings = json.loads(STRINGS_PATH.read_text(encoding="utf-8"))
        for key in ("real.name", "real.badge", "label.real_original", "view.profile_missing"):
            for lang in ("ko", "en"):
                with self.subTest(key=key, lang=lang):
                    self.assertIn(key, strings[lang])
                    self.assertIsInstance(strings[lang][key], str)
        self.assertIn("{number}", strings["ko"]["real.name"])


class FrontOnlyViewSwitcherTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.switcher = src("ViewSwitcher.jsx")

    def test_switcher_takes_views_with_both_as_default(self):
        self.assertRegex(self.switcher, r"function\s+ViewSwitcher\s*\(\s*\{[^}]*\bviews\b")
        self.assertRegex(self.switcher, r'VIEWS\s*=\s*\[\s*"front"\s*,\s*"profile"\s*\]')

    def test_missing_view_is_disabled_with_note(self):
        # 없는 보기: disabled + aria-disabled, 설명 줄(view.profile_missing)을 aria-describedby 로 잇는다
        button = opening_tag_around(self.switcher, "t(VIEW_KEYS[name])", "button")
        self.assertRegex(button, r"disabled=\{[^}]*\bmissing\b")
        self.assertRegex(button, r"aria-disabled=\{\s*missing\s*\?")
        self.assertRegex(button, r"aria-describedby=\{\s*missing\s*\?\s*MISSING_NOTE_ID")
        self.assertIn('t("view.profile_missing")', self.switcher)
        note = opening_tag_around(self.switcher, 't("view.profile_missing")', "p")
        self.assertIn("id={MISSING_NOTE_ID}", note)
        # 버튼은 두 보기 모두 같은 클래스(같은 크기, 같은 자리): 없는 보기라고 숨기지 않는다
        self.assertIn("VIEWS.map(", self.switcher)
        self.assertNotRegex(button, r"hidden|invisible")

    def test_simulator_tab_passes_views_and_falls_back_to_front(self):
        tab = src("SimulatorTab.jsx")
        self.assertRegex(tab, r"<ViewSwitcher[^>]*views=\{faceViews\}")
        self.assertRegex(tab, r"<TreatmentView[^>]*views=\{faceViews\}")
        self.assertRegex(tab, r'faceViews\.includes\(\s*view\s*\)\s*\?\s*view\s*:\s*"front"')
        # 샘플 얼굴 항목(views 없음)은 두 보기 모두
        self.assertRegex(tab, r":\s*VIEWS;")
        view = src("TreatmentView.jsx")
        self.assertRegex(view, r"<ViewSwitcher[^>]*views=\{views\}")


class RealOriginalLabelTest(unittest.TestCase):
    def test_treatment_view_marks_the_real_photo_label(self):
        # AC-16: 원본의 실제 사진 라벨은 표시가 붙은 별도 줄 (움직임/흐림 없음), 예시 그림 라벨은 그대로
        view = src("TreatmentView.jsx")
        self.assertIn("detail.label_keys.original", view)
        tag = opening_tag_around(view, "t(originalKey)", "p")
        self.assertIn(MARKER, tag)
        self.assertIsNone(MOTION_OR_OPACITY.search(tag), tag)
        self.assertIn("lines(strings, detail.label_keys.illustration)", view)
        self.assertIn("originalLabelKey={originalKey}", view)

    def test_box_uses_original_label_instead_of_ai_face_text(self):
        # 실제 인물 얼굴이면 상자 안 글(슬라이더 끝 이름, 그림 대체 글)의 tab.original 을 바꾼다
        box = src("ComparisonBox.jsx")
        self.assertIn("originalLabelKey", box)
        self.assertRegex(box, r'key\s*===\s*"tab\.original"\s*\?\s*originalLabelKey')


class ChangedFilesRulesTest(unittest.TestCase):
    def test_no_effect_hooks(self):
        # AC-17 (일부): effect 훅 없음
        for name in CHANGED:
            with self.subTest(name):
                self.assertIsNone(EFFECT.search((SRC_DIR / name).read_text(encoding="utf-8")))

    def test_no_hangul_outside_comments(self):
        # 보이는 글은 문구 파일에서만: 주석을 뺀 코드에 한글이 없다
        for name in CHANGED:
            with self.subTest(name):
                for n, line in enumerate(src(name).splitlines(), 1):
                    self.assertIsNone(HANGUL.search(line), "%s:%d has Hangul" % (name, n))


if __name__ == "__main__":
    unittest.main()

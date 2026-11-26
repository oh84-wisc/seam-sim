"""T10: 리뷰 뷰어 v2 정적 검사 (브라우저 없이 소스 파일만 읽는다).

- 조정 결과 페이지(tuning.html)가 있고 연습 페이지(practice.html)는 없다. 메뉴에도 연습이 없다.
- 소스에 적힌 모든 키(round., tuning. 포함)가 ko 와 en 에 있다.
- AC-S4: 소스에 한글이 없다 (주석 포함).
- 리뷰 페이지에 방법, 시드, 버전, 편집 지시문 칸이 없다 (블라인드).
- 리뷰 페이지에 정면, 측면 두 패널이 있고, 패널마다 겹쳐 보기(투명도 50, 깜빡이기, 확대)와 나란히 보기가 있다.
- 평가 요청에 round 가 들어가고, 항목 요청에 ?round= 가 붙는다. 새 힌트 키를 쓴다.
"""

import json
import re
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from source_comments import strip_comments

VIEWER_DIR = sim_support.SIM_DIR / "viewer"
STRINGS_PATH = sim_support.SIM_DIR / "strings.json"
PAGES = ("review.html", "tuning.html", "summary.html")
SOURCES = PAGES + ("viewer.js", "viewer.css")
VIEWS = ("front", "profile")

HANGUL = re.compile("[ᄀ-ᇿ㄰-㆏ꥠ-꥿가-힯ힰ-퟿]")
# v2 에서 쓰는 키 앞부분 전부 (round., tuning., treatment. 포함)
KEY_PREFIXES = ("view", "rating", "round", "tuning", "summary", "label", "error", "status",
                "reason", "treatment")
KEY_LITERAL = re.compile(r"""["']((?:%s)\.[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*)["']""" % "|".join(KEY_PREFIXES))
DATA_KEY = re.compile(r'data-key="([^"]+)"')


def read(name):
    return (VIEWER_DIR / name).read_text(encoding="utf-8")


def source_keys():
    keys = set()
    for name in SOURCES:
        text = read(name)
        keys.update(DATA_KEY.findall(text))
        keys.update(KEY_LITERAL.findall(text))
    # 링크의 파일 이름은 키가 아니다
    return {k for k in keys if not k.endswith((".html", ".css", ".js"))}


class ViewerV2StaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = json.loads(STRINGS_PATH.read_text(encoding="utf-8"))

    def test_tuning_page_replaces_practice(self):
        self.assertTrue((VIEWER_DIR / "tuning.html").is_file())
        self.assertFalse((VIEWER_DIR / "practice.html").exists())
        for name in SOURCES:
            text = read(name)
            self.assertNotIn("practice.html", text, name)
            self.assertNotIn("view.nav_practice", text, name)
        # 세 페이지 모두 조정 결과 메뉴를 가진다
        for page in PAGES:
            self.assertIn('href="tuning.html"', read(page), page)
            self.assertIn('data-key="view.nav_tuning"', read(page), page)

    def test_every_source_key_in_ko_and_en(self):
        keys = source_keys()
        for must in ("round.label", "round.tuning", "round.final", "rating.hint_views",
                     "view.front", "view.profile", "tuning.title", "tuning.answer", "tuning.note",
                     "summary.faces_format", "summary.pass_line_all", "summary.tuning_face",
                     "summary.tuning_face_note"):
            self.assertIn(must, keys)
        ko, en = self.strings["ko"], self.strings["en"]
        missing = sorted(k for k in keys if k not in ko or k not in en)
        self.assertEqual(missing, [])

    def test_no_hangul_in_sources(self):
        # AC-S4: 보이는 글은 모두 /api/strings 에서 온다. 코드와 문자열에는 한글을 쓰지 않는다.
        # 주석은 한국어로 써도 된다 (주석 규칙, 2026-11-26 주인 승인).
        for name in SOURCES:
            found = HANGUL.findall(strip_comments(read(name), Path(name).suffix))
            self.assertEqual(found, [], "%s has Hangul: %r" % (name, found[:5]))

    def test_review_page_is_blind(self):
        review = read("review.html").lower()
        for word in ("method", "seed", "version", "prompt", "cell"):
            self.assertNotIn(word, review, word)
        # 리뷰 페이지 코드도 방법, 셀, 지시문을 화면에 쓰지 않는다
        js = read("viewer.js")
        start = js.index("// ---------- review page")
        end = js.index("// ---------- tuning results page")
        review_js = js[start:end]
        for field in ("item.method", "item.cell", "item.version", "item.seed", ".prompts",
                      "edit_prompt", "method_name_key"):
            self.assertFalse(field in review_js, field)

    def test_two_view_panels_with_compare_and_side(self):
        review = read("review.html")
        for view in VIEWS:
            self.assertRegex(review, r'id="panel-%s"[^>]*data-view="%s"' % (view, view))
            self.assertIn('data-key="view.%s"' % view, review)
            for part in ("mode-compare", "mode-side", "blink", "zoom-1", "zoom-2", "zoom-3",
                         "stage", "cmp-original", "cmp-illustration", "side-original",
                         "side-illustration", "label-caption"):
                self.assertIn('id="%s-%s"' % (view, part), review, (view, part))
            self.assertRegex(review, r'<input[^>]*id="%s-opacity"[^>]*value="50"' % view)
        # 질문, 힌트, 세 버튼, 메모는 한 번만 있다 (두 뷰가 함께 쓴다)
        for part in ('id="question"', 'id="hint"', 'id="note"', 'data-answer="yes"',
                     'data-answer="no"', 'data-answer="not_sure"'):
            self.assertEqual(review.count(part), 1, part)
        # 질문 블록은 두 패널 뒤에 온다
        self.assertLess(review.index('id="panel-profile"'), review.index('id="question"'))

    def test_round_bar_and_round_requests(self):
        review = read("review.html")
        for round_name in ("tuning", "final"):
            self.assertIn('id="round-%s"' % round_name, review)
            self.assertIn('data-key="round.%s"' % round_name, review)
        self.assertIn('id="round-name"', review)
        js = read("viewer.js")
        self.assertIn('"/api/review/items?round=" + review.round', js)
        self.assertRegex(js, r"\{\s*id:\s*item\.id,\s*round:\s*review\.round,\s*answer:\s*answer,\s*note:\s*note\s*\}")
        self.assertIn('"/api/review/tuning"', js)
        self.assertNotIn('"/api/review/practice"', js)
        # 새 힌트 키: 옛 rating.hint 는 쓰지 않는다
        self.assertIn('"rating.hint_views"', js)
        self.assertNotRegex(js, r'"rating\.hint"')

    def test_summary_uses_v2_keys(self):
        js = read("viewer.js")
        for key in ("faces_format_key", "pass_line", "tuning_face_key", "tuning_face_note_key",
                    "not_sure"):
            self.assertIn(key, js)
        # 옛 80% 기준 문구와 퍼센트 형식은 쓰지 않는다
        self.assertNotIn('"summary.pass_line"', js)
        self.assertNotIn('"summary.rate_format"', js)
        summary = read("summary.html")
        for part in ('id="pass-line"', 'id="tuning-face-line"', 'id="tuning-face-note"',
                     'data-key="summary.col.not_sure"', 'data-key="summary.col.state"'):
            self.assertIn(part, summary)


if __name__ == "__main__":
    unittest.main()

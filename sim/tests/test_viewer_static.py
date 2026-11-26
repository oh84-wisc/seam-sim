"""T12: 리뷰 뷰어 정적 검사 (브라우저 없이 소스 파일만 읽는다).

- AC-S4: sim/viewer/ 안 어떤 파일에도 한글이 없다 (보이는 글은 모두 /api/strings 에서 온다).
- AC-B9: 페이지가 쓰는 문자열 키가 ko 와 en 에 모두 있다.
- 다른 호스트로 가는 http(s) 주소가 없다 (CDN, 웹 폰트 금지).
- 투명도 기본값 50, 깜빡임 간격 250 ms 가 소스에 있다.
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

# 한글 음절, 자모, 호환 자모 범위
HANGUL = re.compile("[ᄀ-ᇿ㄰-㆏ꥠ-꥿가-힯ힰ-퟿]")
# 페이지가 쓰는 키의 앞부분 (리터럴 문자열에서만 찾는다)
KEY_PREFIXES = ("view", "rating", "practice", "summary", "label", "error", "status", "reason")
KEY_LITERAL = re.compile(r"""["']((?:%s)\.[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*)["']""" % "|".join(KEY_PREFIXES))
DATA_KEY = re.compile(r'data-key="([^"]+)"')
URL = re.compile(r"https?://([^/\s\"'<>)]+)", re.IGNORECASE)
LOCAL_HOSTS = ("127.0.0.1", "localhost")


def read(name):
    return (VIEWER_DIR / name).read_text(encoding="utf-8")


def all_viewer_files():
    return sorted(p for p in VIEWER_DIR.rglob("*") if p.is_file())


def referenced_keys():
    """소스에 적힌 키 전부: data-key 속성 + JS 의 리터럴 키 (KEYS 목록 포함)."""
    keys = set()
    for name in SOURCES:
        text = read(name)
        keys.update(DATA_KEY.findall(text))
        keys.update(KEY_LITERAL.findall(text))
    # 링크의 파일 이름(tuning.html 등)은 키가 아니다
    return {k for k in keys if not k.endswith((".html", ".css", ".js"))}


class ViewerStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = json.loads(STRINGS_PATH.read_text(encoding="utf-8"))

    def test_files_exist(self):
        for name in SOURCES:
            self.assertTrue((VIEWER_DIR / name).is_file(), name)

    def test_no_hangul_anywhere(self):
        # AC-S4: 뷰어 폴더의 코드와 문자열에는 한글 글자가 없어야 한다.
        # 주석은 한국어로 써도 된다 (주석 규칙, 2026-11-26 주인 승인).
        for path in all_viewer_files():
            text = strip_comments(path.read_text(encoding="utf-8"), path.suffix)
            found = HANGUL.findall(text)
            self.assertEqual(found, [], "%s has Hangul: %r" % (path.name, found[:5]))

    def test_keys_found(self):
        keys = referenced_keys()
        # 검사가 실제로 키를 찾는지 (빈 집합이면 아래 검사가 의미 없다)
        # v2: 연습 보기 -> 조정 결과 메뉴, 두 방향, 새 힌트(rating.hint_views), 얼굴 수(summary.faces_format)
        # (tuning.* 키는 test_viewer_v2_static.py 가 확인한다)
        for must in ("rating.question", "rating.hint_views", "rating.answer.yes", "rating.answer.no",
                     "rating.answer.not_sure", "label.result", "view.progress", "view.compare",
                     "view.side_by_side", "view.nav_tuning", "view.front", "view.profile",
                     "summary.faces_format", "summary.chosen_method", "summary.not_proven_treatments",
                     "summary.state.pass", "summary.state.fail", "summary.state.incomplete"):
            self.assertIn(must, keys)

    def test_every_key_in_ko_and_en(self):
        # AC-B9: 페이지가 쓰는 키는 ko, en 둘 다에 있어야 한다
        ko, en = self.strings["ko"], self.strings["en"]
        missing = sorted(k for k in referenced_keys() if k not in ko or k not in en)
        self.assertEqual(missing, [])

    def test_dynamic_keys_in_ko_and_en(self):
        # 백엔드가 넘겨 주는 키(방법 이름, 변화 이름, 시술 이름, 상태)도 두 언어에 있어야 한다
        ko, en = self.strings["ko"], self.strings["en"]
        methods = json.loads((sim_support.SIM_DIR / "methods.json").read_text(encoding="utf-8"))["methods"]
        vcs = json.loads((sim_support.SIM_DIR / "visible_changes.json").read_text(encoding="utf-8"))["visible_changes"]
        keys = set()
        for entry in methods.values():
            keys.add(entry["name_key"])
        for vc in vcs.values():
            keys.add(vc["name_key"])
            keys.add(vc["treatment_key"])
        for status in ("ok", "failed"):
            keys.add("status." + status)
        for reason in ("drift", "not_supported", "worker_exit", "error"):
            keys.add("reason." + reason)
        missing = sorted(k for k in keys if k not in ko or k not in en)
        self.assertEqual(missing, [])

    def test_no_url_to_other_host(self):
        # CDN 이나 외부 폰트 같은 바깥 주소가 없어야 한다
        for path in all_viewer_files():
            text = path.read_text(encoding="utf-8")
            for host in URL.findall(text):
                self.assertIn(host.split(":")[0].lower(), LOCAL_HOSTS, "%s -> %s" % (path.name, host))

    def test_opacity_default_50(self):
        js = read("viewer.js")
        self.assertRegex(js, r"OPACITY_DEFAULT\s*=\s*50\s*;")
        # v2: 리뷰 페이지의 정면, 측면 패널마다 투명도 슬라이더가 있고 둘 다 50 에서 시작한다
        review = read("review.html")
        for view in ("front", "profile"):
            self.assertRegex(review, r'<input[^>]*id="%s-opacity"[^>]*value="50"' % view)

    def test_blink_interval_250(self):
        js = read("viewer.js")
        self.assertRegex(js, r"BLINK_INTERVAL_MS\s*=\s*250\s*;")
        self.assertRegex(js, r"setInterval\([\s\S]*?BLINK_INTERVAL_MS\)")

    def test_review_page_has_no_method_fields(self):
        # 평가는 블라인드: 리뷰 페이지에는 방법/편집 지시문 칸이 없고, 조정 결과 페이지에는 평가 버튼이 없다
        review = read("review.html")
        for key in ("practice.method", "practice.edit_prompt", "tuning.method",
                    "tuning.front_prompt", "tuning.profile_prompt"):
            self.assertNotIn(key, review)
        tuning = read("tuning.html")
        self.assertNotIn("data-answer", tuning)
        self.assertNotIn("rating.answer", tuning)


if __name__ == "__main__":
    unittest.main()

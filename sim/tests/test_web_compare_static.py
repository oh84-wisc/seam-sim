"""비교 방식(comparison modes) T3: web/ 소스와 문구 파일을 브라우저 없이 읽어서 검사한다.

- AC-4: 소스에 쓰인 'compare.' 키가 ko 와 en 에 모두 있다. 'region.caption' 과 'region.outline_alt' 는
        웹 소스, 백엔드, 문구 파일 어디에도 없다.
- AC-5: 시술 화면(TreatmentView)은 윤곽선 링크를 쓰지 않고, 이미지 미리 불러오기는
        original 과 illustration 만 부른다.
- AC-6: 라벨 설명(caption)과 대체 그림 배지에 안전 문구 표시(data-safety-text)가 그대로 있다
        (자세한 검사는 test_web_polish_static.py 의 AC-2/AC-3 이 한다. 여기서는 다시 확인만 한다).
- AC-7: effect 훅이 없고, 번갈아 보기 모듈이 멈춤 함수(stopBlink)를 내보낸다. 그 함수를
        얼굴, 시술, 보기를 바꾸는 처리 함수와 안전 경로 전환(SimulatorTab.jsx), 시뮬레이터 탭을 떠날 때와
        채팅에서 예시 그림을 열 때(App.jsx), 비교 방식 탭을 누를 때(ComparisonBox.jsx) 맨 먼저 부른다.
- AC-8: compare.* 문구(ko, en)에는 금지어(need / suitable / recommend / 필요 / 추천 / 적합)가 없다.
"""

import json
import re
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

SRC_DIR = sim_support.REPO_ROOT / "web" / "src"
STRINGS_PATH = sim_support.SIM_DIR / "strings.json"
BACKEND_PATH = sim_support.SIM_DIR / "simulator" / "backend.py"

COMPARE_KEY = re.compile(r"""["'](compare\.[A-Za-z0-9_\-]+)["']""")
EFFECT = re.compile(r"\buse\w*Effect\b")
GONE_KEYS = ("region.caption", "region.outline_alt")
BANNED = re.compile(r"need|suitable|recommend|필요|추천|적합", re.IGNORECASE)
MARKER = "data-safety-text"
# 안전 문구 요소에 붙으면 안 되는 움직임/흐림 클래스 (자세한 목록은 polish 테스트에 있다)
MOTION_OR_OPACITY = re.compile(r"(?<![\w-])(?:[\w-]+:)*!?(?:animate-|transition|opacity-|fade|invisible)")


def read(path):
    return path.read_text(encoding="utf-8")


def src(name):
    return read(SRC_DIR / name)


def code_files():
    """web/src 안의 .js / .jsx 파일."""
    return sorted(p for p in SRC_DIR.rglob("*") if p.is_file() and p.suffix in (".js", ".jsx"))


def strip_comments(source):
    """// 줄 주석과 /* */ 주석을 지운다 (문자열 안은 건드리지 않는다)."""
    out = []
    i = 0
    n = len(source)
    quote = None
    while i < n:
        c = source[i]
        if quote:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(source[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
            i += 1
            continue
        if c in "\"'`":
            quote = c
            out.append(c)
            i += 1
            continue
        if source.startswith("//", i):
            j = source.find("\n", i)
            i = n if j == -1 else j
            continue
        if source.startswith("/*", i):
            j = source.find("*/", i + 2)
            i = n if j == -1 else j + 2
            out.append(" ")
            continue
        out.append(c)
        i += 1
    return "".join(out)


def function_body(source, name):
    """'function <name>(' 다음의 { ... } 본문을 중괄호 짝을 세어 잘라낸다 (주석을 지운 소스에서)."""
    match = re.search(r"function\s+%s\s*\(" % re.escape(name), source)
    if match is None:
        raise AssertionError("function %s not found" % name)
    start = source.index("{", source.index(")", match.end()))
    depth = 0
    for i in range(start, len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                return source[start:i + 1]
    raise AssertionError("function %s has no closing brace" % name)


def first_statement(body):
    """본문 { ... } 안의 첫 문장 (공백을 지운 뒤 첫 ';' 까지)."""
    inner = body[1:].strip()
    return inner.split(";", 1)[0].strip()


def opening_tag_before(source, anchor, tag):
    """anchor 바로 앞에서 가장 가까운 '<tag' 여는 태그 전체(> 까지)를 돌려준다."""
    pos = source.find(anchor)
    if pos == -1:
        raise AssertionError("%s not found" % anchor)
    start = source.rfind("<" + tag, 0, pos)
    if start == -1:
        raise AssertionError("<%s before %s not found" % (tag, anchor))
    end = source.find(">", start)
    return source[start:end + 1]


class WebCompareStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = json.loads(read(STRINGS_PATH))
        cls.files = code_files()

    # --- AC-4 -------------------------------------------------------------------------------

    def test_compare_keys_exist_in_both_languages(self):
        # AC-4: 소스에 쓰인 compare.* 키는 ko 와 en 에 모두 있다
        keys = set()
        for path in self.files:
            keys.update(COMPARE_KEY.findall(read(path)))
        # 탭 묶음, 세 방식, 겹쳐 보기, 번갈아 보기 문구가 실제로 쓰인다
        for key in ("compare.group", "compare.split", "compare.overlay", "compare.blink",
                    "compare.overlay_slider", "compare.overlay_from", "compare.overlay_to",
                    "compare.overlay_note", "compare.pause", "compare.resume", "compare.swap"):
            self.assertIn(key, keys)
        for key in sorted(keys):
            self.assertIn(key, self.strings["ko"], "missing ko key " + key)
            self.assertIn(key, self.strings["en"], "missing en key " + key)

    def test_region_caption_and_outline_alt_are_gone(self):
        # AC-4: 윤곽선 설명과 윤곽선 그림 대체 글은 웹 소스, 백엔드, 문구 파일 어디에도 없다
        for lang in ("ko", "en"):
            for key in GONE_KEYS:
                self.assertNotIn(key, self.strings[lang], "%s still in %s" % (key, lang))
        sources = [(p.name, read(p)) for p in self.files]
        sources.append((BACKEND_PATH.name, read(BACKEND_PATH)))
        sources.append((STRINGS_PATH.name, read(STRINGS_PATH)))
        for name, text in sources:
            for key in GONE_KEYS:
                self.assertNotIn(key, text, "%s mentions %s" % (name, key))
        for path in self.files:
            self.assertNotIn("region_caption_key", read(path), path.name)
        # 남아야 하는 키 (부위 한 줄, 다른 곳에서 쓰는 라벨)
        for key in ("region.note", "region.common", "label.overlay"):
            self.assertIn(key, self.strings["ko"], key)
            self.assertIn(key, self.strings["en"], key)

    # --- AC-5 -------------------------------------------------------------------------------

    def test_treatment_view_has_no_outline(self):
        # AC-5: 시술 화면에는 윤곽선 링크도, 윤곽선 그림도 없고, 비교 상자를 보기마다 새로 만든다
        view = strip_comments(src("TreatmentView.jsx"))
        self.assertNotIn("outline", view)
        self.assertIn("<ComparisonBox", view)
        self.assertRegex(view, r"<ComparisonBox\s+key=\{view\}")
        self.assertIn("links.original", view)
        self.assertIn("links.illustration", view)
        self.assertIn("detail.views[view]", view)
        # 부위 한 줄: region.note 키 + 부위 키
        self.assertRegex(view, r"\{t\(detail\.region_note_key\)\}:\s*\{t\(detail\.region_key\)\}")
        # 비교 상자는 페이지 너비의 약 2/3 까지 (max-w-2xl 같은 상한)
        self.assertRegex(view, r'className="[^"]*\bmax-w-(?:xl|2xl|3xl)\b')

    def test_preload_asks_only_original_and_illustration(self):
        # AC-5: 미리 불러오기는 original 과 illustration 두 종류만 부른다
        api = strip_comments(src("api.js"))
        links = function_body(api, "treatmentImageLinks")
        kinds = re.findall(r'"(\w+)"', links)
        self.assertEqual(kinds, ["original", "illustration"])
        self.assertNotIn("outline", links)

    # --- AC-6 -------------------------------------------------------------------------------

    def test_caption_and_badge_keep_the_safety_marker(self):
        # AC-6: 라벨 설명과 배지에 표시가 있고, 움직임/흐림 클래스가 없다
        view = strip_comments(src("TreatmentView.jsx"))
        caption = opening_tag_before(view, "resultLines.map", "figcaption")
        badge = opening_tag_before(view, "t(badgeKey)", "span")
        for name, tag in (("caption", caption), ("badge", badge)):
            with self.subTest(name):
                self.assertIn(MARKER, tag)
                self.assertIsNone(MOTION_OR_OPACITY.search(tag), tag)
        # 라벨 설명과 배지는 비교 상자 밖(상자 다음)에 있다: 상자 안에서 섞이거나 바뀌지 않는다
        self.assertLess(view.index("<ComparisonBox"), view.index("resultLines.map"))
        self.assertNotIn(MARKER, strip_comments(src("ComparisonBox.jsx")))

    # --- AC-7 -------------------------------------------------------------------------------

    def test_no_effect_hooks(self):
        # AC-7: effect 훅 없음 (useEffect, useLayoutEffect 등)
        for path in self.files:
            self.assertIsNone(EFFECT.search(read(path)), path.name)

    def test_blink_module_exports_stop(self):
        # AC-7: 번갈아 보기 모듈이 멈춤 함수를 내보낸다
        timer = strip_comments(src("blinkTimer.js"))
        self.assertRegex(timer, r"export\s+function\s+stopBlink\s*\(")
        self.assertRegex(timer, r"export\s+function\s+startBlink\s*\(")
        self.assertIn("clearInterval", function_body(timer, "stopBlink"))

    def test_simulator_handlers_stop_blink_first(self):
        # AC-7: 얼굴, 시술, 보기를 바꾸는 처리 함수와 안전 경로 전환은 맨 먼저 타이머를 멈춘다
        tab = strip_comments(src("SimulatorTab.jsx"))
        self.assertRegex(tab, r'import\s*\{\s*stopBlink\s*\}\s*from\s*"\./blinkTimer\.js"')
        for name in ("pickFace", "pickTreatment", "pickView", "enterSafetyPath"):
            with self.subTest(name):
                self.assertEqual(first_statement(function_body(tab, name)), "stopBlink()")

    def test_app_stops_blink_when_leaving_the_simulator(self):
        # AC-7: 시뮬레이터 탭을 떠날 때와 채팅에서 예시 그림을 열 때 타이머를 멈춘다
        app = strip_comments(src("App.jsx"))
        self.assertRegex(app, r'import\s*\{\s*stopBlink\s*\}\s*from\s*"\./blinkTimer\.js"')
        open_tab = function_body(app, "openTab")
        self.assertRegex(open_tab, r'if\s*\(\s*tab\s*===\s*"simulator"\s*\)\s*\{\s*stopBlink\(\);')
        self.assertEqual(first_statement(function_body(app, "onOpenIllustration")), "stopBlink()")

    def test_mode_tab_handler_stops_blink(self):
        # AC-7: 비교 방식 탭을 누르면 (이미 고른 방식이 아니면) 맨 먼저 타이머를 멈춘다
        box = strip_comments(src("ComparisonBox.jsx"))
        self.assertRegex(box, r"onClick=\{\(\)\s*=>\s*pick\(name\)\}")
        body = function_body(box, "pick")
        # 같은 방식을 다시 누르면 바로 돌아간다 (번갈아 보기가 멈춘 채 남지 않게)
        self.assertRegex(first_statement(body), r"^if\s*\(\s*name\s*===\s*mode\s*\)\s*return$")
        statements = [x.strip() for x in body[1:-1].split(";")]
        self.assertEqual(statements[1], "stopBlink()")

    # --- AC-8 -------------------------------------------------------------------------------

    def test_compare_strings_have_no_banned_words(self):
        # AC-8: compare.* 문구에는 금지어가 없다
        for lang in ("ko", "en"):
            items = [(k, v) for k, v in self.strings[lang].items() if k.startswith("compare.")]
            self.assertTrue(items, lang)
            for key, value in items:
                values = value if isinstance(value, list) else [value]
                for one in values:
                    self.assertIsNone(BANNED.search(one), "%s %s: %s" % (lang, key, one))


if __name__ == "__main__":
    unittest.main()

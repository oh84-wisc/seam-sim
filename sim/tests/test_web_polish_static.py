"""UI polish (Seam 1): web/ 소스를 브라우저 없이 읽어서 검사한다.

- AC-1: 소스에 쓰인 'theme.' 키가 ko 와 en 에 모두 있다.
- AC-2: 일곱 가지 안전 문구(Safety text)를 그리는 요소에 data-safety-text 표시가 있다.
- AC-3: data-safety-text 가 붙은 요소의 여는 태그에는 움직임/흐림/숨김 클래스가 없다
        (animate-*, transition*, opacity-*, fade, duration-*, delay-*, ease-*, scale-*, translate-*, blur-*,
        invisible, 색 투명도 text-x/60 · bg-x/50 · border-x/40, [animation:...] 같은 임의 속성).
        motion-safe: 같은 변형이나 ! (important) 가 붙어도 안 된다.
- AC-4: web/src 의 모든 animate-* / transition* 클래스(! 가 붙은 것, [animation:...] / [transition:...] 포함)는
        motion-safe: 뒤에만 쓰이고, index.css 에 prefers-reduced-motion: reduce 규칙이 있다.
- data-safety-text={false} 나 ="false" 는 표시한 것으로 치지 않는다.
- AC-5: ThemeToggle.jsx / theme.js 가 있고 effect 훅과 URL 을 쓰지 않는다.
        (한글, URL, 패키지 검사는 test_web_static.py 가 이미 web/ 전체를 본다. 여기서 다시 하지 않는다.)
- AC-6: index.css 가 밝은 테마와 어두운 테마에 같은 색 토큰 이름을 정의하고,
        dark: 변형이 "명시한 data-theme 먼저, 없으면 시스템 설정" 규칙을 따른다.

클래스 이름이나 색 값은 규칙이 걸린 경우(안전 문구에 움직임 없음 등)에만 검사한다.
"""

import json
import re
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

WEB_DIR = sim_support.REPO_ROOT / "web"
SRC_DIR = WEB_DIR / "src"
CSS_PATH = SRC_DIR / "index.css"
STRINGS_PATH = sim_support.SIM_DIR / "strings.json"

MARKER = "data-safety-text"
THEME_KEYS = ("theme.group", "theme.system", "theme.light", "theme.dark")
THEME_KEY_LITERAL = re.compile(r"""["'](theme\.[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*)["']""")
EFFECT = re.compile(r"\buse\w*Effect\b")
URL = re.compile(r"https?://", re.IGNORECASE)
# 따옴표 안의 글(문자열 리터럴). 클래스 이름은 이 안에만 있다.
STRING_LITERAL = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'|`(?:[^`\\]|\\.)*`', re.DOTALL)
# 움직임 클래스 본체 (! 와 앞의 - 를 뗀 뒤). [animation:...] / [transition...:...] 임의 속성도 포함.
# animate-none / transition-none 은 움직임을 끄는 것이라 허용
MOTION_BODY = re.compile(r"^(animate-\S+|transition(?:-\S+)?|\[(?:animation|transition)[\w-]*:.*\])$")
MOTION_OFF = {"animate-none", "transition-none"}
# 안전 문구 요소에 있으면 안 되는 클래스 본체 (변형과 ! 에 상관없이)
FORBIDDEN_ON_SAFETY = re.compile(
    r"^(animate-.*|transition.*|opacity-.*|duration-.*|delay-.*|ease-.*|scale-.*|translate-.*|blur-.*|"
    r"backdrop-.*|invisible|.*fade.*|"
    r"(?:text|bg|border(?:-[xytrbles])?)-\S+/\S+|"            # 색 투명도: text-x/60, bg-x/50, border-x/40
    r"\[(?:animation|transition|opacity|transform|translate|scale|filter|visibility)[\w-]*:.*\])$")
# 표시 속성의 값이 거짓이면 표시한 것이 아니다
MARKER_ATTR = re.compile(r"""(?<![\w-])data-safety-text(?![\w-])(?:\s*=\s*(\{[^}]*\}|"[^"]*"|'[^']*'))?""")
FALSY_VALUES = {"{false}", '"false"', "'false'", '{"false"}', "{'false'}", "{0}", "{null}", "{undefined}"}


def read(path):
    return path.read_text(encoding="utf-8")


def code_files():
    """web/src 안의 .js / .jsx 파일."""
    return sorted(p for p in SRC_DIR.rglob("*") if p.is_file() and p.suffix in (".js", ".jsx"))


def strip_comments(source):
    """// 와 /* */ 주석을 지운다 (문자열 안의 // 는 남긴다). 위치가 바뀌지 않게 공백으로 바꾼다."""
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
            end = source.find("\n", i)
            end = n if end == -1 else end
            out.append(" " * (end - i))
            i = end
            continue
        if source.startswith("/*", i):
            end = source.find("*/", i + 2)
            end = n if end == -1 else end + 2
            out.append("".join(ch if ch == "\n" else " " for ch in source[i:end]))
            i = end
            continue
        out.append(c)
        i += 1
    return "".join(out)


def tag_end(source, start):
    """start 의 '<' 부터 여는 태그가 끝나는 '>' 의 위치. 중괄호와 따옴표 안의 '>' 는 건너뛴다."""
    depth = 0
    quote = None
    i = start + 1
    while i < len(source):
        c = source[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in "\"'`":
            quote = c
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == ">" and depth == 0:
            return i
        i += 1
    return -1


OPEN_TAG = re.compile(r"<([A-Za-z][\w.]*)\b")


def opening_tags(source):
    """(시작 위치, 끝 위치, 태그 글) 목록. 주석을 지운 소스에서 찾는다."""
    tags = []
    for m in OPEN_TAG.finditer(source):
        end = tag_end(source, m.start())
        if end != -1:
            tags.append((m.start(), end, source[m.start():end + 1]))
    return tags


def enclosing_tag(source, pos):
    """pos 바로 앞에 열린 태그 (pos 보다 먼저 끝나는 마지막 여는 태그)."""
    best = None
    for start, end, text in opening_tags(source):
        if end < pos:
            best = text
        else:
            break
    return best


def has_marker(tag_text):
    """AC-2 용: 표시가 있고 값이 거짓이 아니다 (값이 없거나 "true" 등)."""
    for m in MARKER_ATTR.finditer(tag_text):
        value = (m.group(1) or "").replace(" ", "")
        if value not in FALSY_VALUES:
            return True
    return False


def mentions_marker(tag_text):
    """AC-3 용: 값에 상관없이 표시 속성이 있으면 검사한다 (보수적으로)."""
    return MARKER_ATTR.search(tag_text) is not None


def split_class(word):
    """Tailwind 클래스 하나 -> (변형 목록, 본체). 대괄호 안의 ':' 는 나누지 않는다.
    본체 앞뒤의 ! (important) 와 앞의 - (음수 값) 는 떼어 낸다."""
    parts = []
    depth = 0
    start = 0
    for i, c in enumerate(word):
        if c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
        elif c == ":" and depth == 0:
            parts.append(word[start:i])
            start = i + 1
    body = word[start:]
    body = body.strip("!")
    if body.startswith("-"):
        body = body[1:]
    return [p.lstrip("!") for p in parts], body


def class_tokens(text):
    """글 안의 모든 문자열 리터럴에서 Tailwind 클래스 (변형 글, 본체) 쌍을 꺼낸다."""
    tokens = []
    for lit in STRING_LITERAL.findall(text):
        for word in lit[1:-1].split():
            variants, body = split_class(word)
            if body:
                tokens.append(("".join(v + ":" for v in variants), body))
    return tokens


def string_constants():
    """모든 파일의 `const NAME = "..." + "..."` 문자열 상수 (클래스 묶음). 이름 -> 글."""
    found = {}
    pattern = re.compile(r"\bconst\s+([A-Za-z_]\w*)\s*=\s*((?:%s)(?:\s*\+\s*(?:%s))*)" % (
        STRING_LITERAL.pattern, STRING_LITERAL.pattern), re.DOTALL)
    for path in code_files():
        for m in pattern.finditer(strip_comments(read(path))):
            found[m.group(1)] = m.group(2)
    return found


# 일곱 가지 안전 문구: (이름, 파일, 앞 문맥 정규식 또는 None, 문구를 그리는 식)
# 문구를 그리는 식이 들어 있는 가장 가까운 여는 태그에 표시가 있어야 한다.
SAFETY_TEXTS = (
    ("reference disclaimer (chat)", "ChatTab.jsx", None, "t(REFERENCE_KEY)"),
    ("reference disclaimer (citation panel)", "CitationPanel.jsx", None, "t(REFERENCE_KEY)"),
    ("crisis message", "ChatTab.jsx", r'tone\s*===\s*"crisis"', "t(item.key)"),
    ("handoff start/end notice", "ChatTab.jsx", r'tone\s*===\s*"system"', "t(item.key)"),
    ("illustration label caption", "TreatmentView.jsx", None, "resultLines.map"),
    ("placeholder badge", "TreatmentView.jsx", None, "t(badgeKey)"),
    ("safety-path notice", "SafetyPathNotice.jsx", None, '"notice.safety_path_sim"'),
    ("placeholder clinician label (panel)", "HandoffPanel.jsx", None, 't("handoff.clinician_label")'),
    ("placeholder clinician label (chat)", "ChatTab.jsx", None, 't("handoff.clinician_label")'),
)


class WebPolishStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = json.loads(read(STRINGS_PATH))
        cls.css = read(CSS_PATH)

    # --- AC-1 -------------------------------------------------------------------------------

    def test_theme_keys_exist_in_both_languages(self):
        # AC-1: 소스에 적힌 theme.* 키는 ko 와 en 에 모두 있어야 하고, 네 키가 모두 쓰인다
        used = set()
        for path in code_files():
            used.update(THEME_KEY_LITERAL.findall(read(path)))
        for key in THEME_KEYS:
            self.assertIn(key, used, "web/src does not use " + key)
        for key in sorted(used):
            self.assertIn(key, self.strings["ko"], "missing ko key " + key)
            self.assertIn(key, self.strings["en"], "missing en key " + key)
            self.assertTrue(str(self.strings["ko"][key]).strip(), key)
            self.assertTrue(str(self.strings["en"][key]).strip(), key)

    # --- AC-2 -------------------------------------------------------------------------------

    def test_every_safety_text_is_marked(self):
        # AC-2: 안전 문구를 그리는 모든 곳에 data-safety-text 가 있다
        for name, filename, context, anchor in SAFETY_TEXTS:
            with self.subTest(name):
                source = strip_comments(read(SRC_DIR / filename))
                offset = 0
                if context:
                    m = re.search(context, source)
                    self.assertIsNotNone(m, "%s: context %s not found" % (filename, context))
                    offset = m.end()
                    positions = [source.find(anchor, offset)]
                else:
                    positions = [m.start() for m in re.finditer(re.escape(anchor), source)]
                positions = [p for p in positions if p != -1]
                self.assertTrue(positions, "%s: %s not found" % (filename, anchor))
                for pos in positions:
                    tag = enclosing_tag(source, pos)
                    self.assertIsNotNone(tag, "%s: no element around %s" % (filename, anchor))
                    self.assertTrue(has_marker(tag), "%s: %s is not marked:\n%s" % (filename, name, tag))

    def test_handoff_notices_use_the_marked_tone(self):
        # AC-2 보조: handoff 시작/끝 문구는 "system" 톤(표시가 붙은 모양)으로 그려진다
        api = read(SRC_DIR / "chatApi.js")
        self.assertRegex(api, r'"handoff\.start"[^\n]*"handoff\.end"[^\n]*return\s+"system"')
        self.assertRegex(api, r'CRISIS_KEY\)\s*return\s+"crisis"')

    # --- AC-3 -------------------------------------------------------------------------------

    def test_marked_elements_have_no_motion_or_opacity(self):
        # AC-3: 표시가 붙은 여는 태그의 클래스(직접 쓴 글 + 그 태그가 쓰는 문자열 상수)에 움직임/흐림 없음
        constants = string_constants()
        marked = 0
        for path in code_files():
            source = strip_comments(read(path))
            for _start, _end, tag in opening_tags(source):
                if not mentions_marker(tag):
                    continue
                marked += 1
                texts = [tag]
                for ident in re.findall(r"\b([A-Za-z_]\w*)\b", tag):
                    if ident in constants:
                        texts.append(constants[ident])
                for text in texts:
                    for variants, body in class_tokens(text):
                        self.assertIsNone(
                            FORBIDDEN_ON_SAFETY.match(body),
                            "%s: safety text has %s%s:\n%s" % (path.name, variants, body, tag),
                        )
                # 인라인 style 로 움직임이나 흐림을 주는 것도 안 된다
                self.assertNotRegex(tag, r"style=\{\{[^}]*\b(animation|transition|opacity)\b", path.name)
        self.assertGreaterEqual(marked, len(SAFETY_TEXTS), "fewer marked elements than safety texts")

    # --- AC-4 -------------------------------------------------------------------------------

    def test_motion_classes_only_behind_motion_safe(self):
        # AC-4: animate-* / transition* 클래스는 motion-safe: 뒤에서만 쓴다
        for path in code_files():
            source = strip_comments(read(path))
            for variants, body in class_tokens(source):
                if MOTION_BODY.match(body) and body not in MOTION_OFF:
                    # 변형 이름 중 하나가 정확히 motion-safe 여야 한다
                    self.assertIn("motion-safe", variants.split(":"),
                                  "%s: %s%s without motion-safe:" % (path.name, variants, body))

    def test_stylesheet_has_reduced_motion_rule(self):
        # AC-4: 시스템이 움직임 줄이기를 원하면 애니메이션과 전환을 끄는 규칙이 있다
        m = re.search(r"@media\s*\(\s*prefers-reduced-motion\s*:\s*reduce\s*\)\s*\{", self.css)
        self.assertIsNotNone(m, "no prefers-reduced-motion: reduce rule")
        block = self.css[m.end():]
        self.assertRegex(block, r"animation-duration\s*:")
        self.assertRegex(block, r"transition-duration\s*:")

    # --- AC-5 -------------------------------------------------------------------------------

    def test_theme_files_are_plain(self):
        # AC-5: 테마 파일이 있고 effect 훅과 URL 을 쓰지 않는다
        for name in ("ThemeToggle.jsx", "theme.js"):
            path = SRC_DIR / name
            self.assertTrue(path.is_file(), name)
            text = read(path)
            self.assertIsNone(EFFECT.search(text), name)
            self.assertIsNone(URL.search(text), name)
        toggle = read(SRC_DIR / "ThemeToggle.jsx")
        self.assertIn("aria-pressed", toggle)
        self.assertIn("aria-label", toggle)
        self.assertIn("localStorage", read(SRC_DIR / "theme.js"))
        self.assertIn("ThemeToggle", read(SRC_DIR / "App.jsx"))

    def test_theme_applied_before_first_render(self):
        # AC-5: 저장된 테마를 문자열을 읽거나 첫 화면을 그리기 전에 적용한다 (깜빡임 없음)
        main = strip_comments(read(SRC_DIR / "main.jsx"))
        apply_at = main.find("applyTheme(")
        self.assertNotEqual(apply_at, -1, "main.jsx does not apply the theme")
        for later in ("createRoot(", "loadStrings(", "start();"):
            at = main.find(later)
            self.assertNotEqual(at, -1, later)
            self.assertLess(apply_at, at, "applyTheme must come before " + later)
        html = read(WEB_DIR / "index.html")
        body = re.search(r"<body[^>]*>", html).group(0)
        self.assertNotRegex(body, r"\bbg-", "body must use the theme token, not a fixed color")

    # --- AC-6 -------------------------------------------------------------------------------

    def _block(self, selector_regex):
        """selector 로 시작하는 CSS 블록 안의 글."""
        m = re.search(selector_regex + r"\s*\{", self.css)
        self.assertIsNotNone(m, "no CSS block for " + selector_regex)
        depth = 1
        i = m.end()
        while depth and i < len(self.css):
            if self.css[i] == "{":
                depth += 1
            elif self.css[i] == "}":
                depth -= 1
            i += 1
        return self.css[m.end():i - 1]

    @staticmethod
    def _tokens(block):
        return set(re.findall(r"(--[\w-]+)\s*:", block))

    def test_light_and_dark_define_the_same_tokens(self):
        # AC-6: 밝은 테마, 어두운 테마(직접 고름), 시스템 어두운 테마가 같은 토큰 이름을 모두 정의한다
        light = self._tokens(self._block(r'\[data-theme="light"\]'))
        dark = self._tokens(self._block(r':root\[data-theme="dark"\]'))
        media = self._block(r"@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)")
        self.assertIn('not([data-theme="light"])', media)
        system_dark = self._tokens(media)
        self.assertGreaterEqual(len(light), 8, "too few color tokens")
        self.assertEqual(light, dark)
        self.assertEqual(light, system_dark)
        self.assertRegex(self.css, r"color-scheme\s*:\s*light")
        self.assertRegex(self.css, r"color-scheme\s*:\s*dark")
        # 토큰은 Tailwind 에 이름으로 노출된다 (@theme)
        self.assertRegex(self.css, r"@theme\b")

    def test_dark_variant_follows_choice_then_system(self):
        # AC-6: dark: 변형은 data-theme="dark" 이거나, 속성이 없고 시스템이 어두울 때 켜진다
        variant = self._block(r"@custom-variant\s+dark")
        self.assertIn('data-theme="dark"', variant)
        self.assertRegex(variant, r"prefers-color-scheme\s*:\s*dark")
        self.assertIn('not([data-theme="light"])', variant)


if __name__ == "__main__":
    unittest.main()

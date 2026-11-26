"""T10: 이름 바꾸기 정적 검사 (ADR 0018, 심심 (Seam-Sim) · 성형 정보 도우미).

- AC-15 (제목 부분): app.title 과 app.subtitle 의 한국어 글.
- AC-19: index.html 이 SVG 파비콘을 걸고, main.jsx 가 제목을 app.title + app.subtitle 로 만든다.
  채팅 에이전트(sim/agent/, sim/agent_config.json)에는 이름이 없다.
- AC-18: 화면 글(strings.json 의 ko/en 값)에 봉합이나 stitch 가 없다 (바느질 뜻은 README 에만).
- README.md 는 새 제목으로 시작하고 두 뜻(seam, sim)을 말한다.
- 바꾼 파일에 effect 훅이 없고, 코드 문자열에 한글이 없다 (주석은 한국어 가능).
"""

import json
import re
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from source_comments import strip_comments

REPO = sim_support.REPO_ROOT
SIM = sim_support.SIM_DIR
WEB = REPO / "web"
SRC = WEB / "src"
TITLE_KO = "심심 (Seam-Sim)"
SUBTITLE_KO = "성형 정보 도우미"
HANGUL = re.compile("[ᄀ-ᇿ㄰-㆏ꥠ-꥿가-힯ힰ-퟿]")
EFFECT = re.compile(r"\buse(Layout)?Effect\b")
CHANGED = [SRC / "Logo.jsx", SRC / "App.jsx", SRC / "LoginPage.jsx", SRC / "SignupPage.jsx",
           SRC / "main.jsx", WEB / "index.html"]


def read(path):
    return path.read_text(encoding="utf-8")


def ui_values(node):
    """strings 값 안의 모든 글 (목록도 펼친다)."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for item in node:
            yield from ui_values(item)
    elif isinstance(node, dict):
        for item in node.values():
            yield from ui_values(item)


class RenameStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = json.loads(read(SIM / "strings.json"))

    def test_title_and_subtitle(self):
        self.assertEqual(self.strings["ko"]["app.title"], TITLE_KO)
        self.assertEqual(self.strings["ko"]["app.subtitle"], SUBTITLE_KO)
        self.assertEqual(self.strings["en"]["app.title"], "Seam-Sim")

    def test_svg_favicon_linked(self):
        html = strip_comments(read(WEB / "index.html"), ".html")
        link = re.search(r"<link[^>]*rel=\"icon\"[^>]*>", html)
        self.assertIsNotNone(link, "no favicon link")
        self.assertIn('type="image/svg+xml"', link.group(0))
        href = re.search(r'href="/?([^"]+)"', link.group(0)).group(1)
        fav = WEB / "public" / href
        self.assertTrue(fav.is_file(), href)
        self.assertTrue(read(fav).lstrip().startswith("<svg"))

    def test_document_title_from_strings(self):
        main = strip_comments(read(SRC / "main.jsx"), ".jsx")
        self.assertRegex(main, r'document\.title\s*=\s*text\(strings,\s*"app\.title"\)\s*\+\s*" · "\s*\+\s*'
                               r'text\(strings,\s*"app\.subtitle"\)')

    def test_header_shows_logo_title_subtitle(self):
        app = strip_comments(read(SRC / "App.jsx"), ".jsx")
        header = app[app.find("<header"):app.find("</header>")]
        for part in ("<Logo", 't("app.title")', 't("app.subtitle")'):
            self.assertIn(part, header)
        logo = strip_comments(read(SRC / "Logo.jsx"), ".jsx")
        self.assertIn('aria-hidden="true"', logo)
        self.assertIn('stroke="currentColor"', logo)
        self.assertIn("strokeDasharray", logo)

    def test_agent_never_uses_the_name(self):
        files = [p for p in (SIM / "agent").rglob("*") if p.is_file() and p.suffix in (".py", ".json", ".txt", ".md")]
        files.append(SIM / "agent_config.json")
        for path in files:
            body = read(path)
            for name in ("심심", "Seam-Sim"):
                self.assertNotIn(name, body, "%s contains %s" % (path, name))

    def test_no_stitch_in_ui_strings(self):
        for lang in ("ko", "en"):
            for value in ui_values(self.strings[lang]):
                self.assertNotIn("봉합", value)
                self.assertNotIn("stitch", value.lower())

    def test_readme(self):
        readme = read(REPO / "README.md")
        self.assertTrue(readme.startswith("# " + TITLE_KO + " · " + SUBTITLE_KO + "\n"))
        low = readme.lower()
        self.assertIn("stitch", low)      # seam = 시술의 바느질 선
        self.assertIn("이음선", readme)    # seam = 나눠 보기에서 끄는 이음선
        self.assertIn("나눠 보기", readme)
        self.assertIn("simulator", low)   # sim = 시뮬레이터
        self.assertIn("not medical advice", low)

    def test_no_effect_hooks_and_no_hangul_in_code(self):
        for path in CHANGED:
            code = strip_comments(read(path), path.suffix)
            self.assertIsNone(EFFECT.search(code), path.name)
            for n, line in enumerate(code.splitlines(), 1):
                self.assertIsNone(HANGUL.search(line), "%s:%d has Hangul" % (path.name, n))


if __name__ == "__main__":
    unittest.main()

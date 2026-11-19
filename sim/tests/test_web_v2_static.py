"""T11: 시뮬레이터 탭의 보는 방향 전환(정면 / 측면) 정적 검사 (브라우저 없이 소스만 읽는다).

- ViewSwitcher 컴포넌트가 있고, 두 버튼 글은 view.front / view.profile 키에서 온다.
- SimulatorTab 은 얼굴을 고를 때 보기를 front 로 되돌리고, 시술을 고를 때는 바꾸지 않는다.
- TreatmentView 는 고른 보기의 링크(views[view])를 쓰고, 옛 images.overlay 를 쓰지 않는다.
- 이미지 미리 불러오기는 클릭 처리 함수 안에서 한다 (effect 훅 없음).
- 방법 이름, 프롬프트, 라운드 글은 탭에 나오지 않는다.
"""

import json
import re
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

SRC_DIR = sim_support.REPO_ROOT / "web" / "src"
STRINGS_PATH = sim_support.SIM_DIR / "strings.json"


def read(name):
    return (SRC_DIR / name).read_text(encoding="utf-8")


def function_body(source, name):
    """'function <name>(' 다음의 { ... } 본문을 중괄호 짝을 세어 잘라낸다."""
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


class WebViewSwitcherTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = json.loads(STRINGS_PATH.read_text(encoding="utf-8"))

    def test_view_switcher_exists_with_keys(self):
        # 두 버튼의 글은 문자열 키에서 오고, 눌린 상태를 aria-pressed 로 알린다
        self.assertTrue((SRC_DIR / "ViewSwitcher.jsx").is_file())
        text = read("ViewSwitcher.jsx")
        for key in ("view.front", "view.profile", "view.switcher"):
            self.assertIn('"%s"' % key, text)
            self.assertIn(key, self.strings["ko"], key)
            self.assertIn(key, self.strings["en"], key)
        self.assertIn("aria-pressed", text)
        self.assertIn('"front"', text)
        self.assertIn('"profile"', text)

    def test_face_handler_resets_view_to_front(self):
        # 얼굴을 바꾸면 정면부터 보인다
        tab = read("SimulatorTab.jsx")
        self.assertRegex(tab, r'useState\(\s*"front"\s*\)')
        self.assertRegex(function_body(tab, "pickFace"), r'setView\(\s*"front"\s*\)')

    def test_treatment_handler_keeps_view(self):
        # 시술을 바꿔도 고른 보기는 그대로다
        tab = read("SimulatorTab.jsx")
        self.assertNotIn("setView", function_body(tab, "pickTreatment"))

    def test_treatment_handler_preloads_both_views(self):
        # 두 보기의 이미지를 클릭 처리 함수 안에서 미리 불러온다
        tab = read("SimulatorTab.jsx")
        body = function_body(tab, "pickTreatment")
        self.assertIn("preloadTreatmentImages", body)
        api = read("api.js")
        self.assertIn("treatmentImageLinks", function_body(api, "preloadTreatmentImages"))
        links = function_body(api, "treatmentImageLinks")
        for kind in ("original", "outline", "illustration"):
            self.assertIn('"%s"' % kind, links)

    def test_treatment_view_uses_chosen_view_links(self):
        # 원본, 부위 표시, 예시 그림이 모두 같은 보기에서 온다; 보기를 바꾸면 슬라이더가 새로 시작한다
        view = read("TreatmentView.jsx")
        self.assertIn("ViewSwitcher", view)
        self.assertIn("detail.views[view]", view)
        self.assertNotIn("detail.images", view)
        for field in ("links.outline", "links.original", "links.illustration"):
            self.assertIn(field, view)
        self.assertIn("key={view}", view)
        # 예시 그림 라벨은 보기와 상관없이 늘 붙는다
        self.assertIn("detail.label_keys.illustration", view)

    def test_no_method_prompt_or_round_text(self):
        # 탭에는 방법 이름, 프롬프트, 라운드 글이 나오지 않는다
        pattern = re.compile(r"""["'](?:round|tuning|rating)\.|method_name_key|edit_prompt|\.prompts\b""")
        for path in sorted(SRC_DIR.rglob("*")):
            if path.is_file():
                self.assertIsNone(pattern.search(path.read_text(encoding="utf-8")), path.name)


if __name__ == "__main__":
    unittest.main()

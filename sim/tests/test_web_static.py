"""T13: 시뮬레이터 탭(web/) 정적 검사 (브라우저 없이 소스 파일만 읽는다).

- AC-S4: web/src 와 web/index.html 에 한글이 없다 (보이는 글은 모두 /api/strings 에서 온다).
- AC-B9: 탭이 쓰는 문자열 키가 ko 와 en 에 모두 있다.
- useEffect / useLayoutEffect 같은 effect 훅을 쓰지 않는다.
- 사진 올리기 입력(type="file")이 없다.
- 다른 호스트로 가는 http(s) 주소가 없다.
- package.json 은 정확한 버전만, 허락된 여섯 패키지만 쓴다.
"""

import json
import re
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from source_comments import strip_comments

WEB_DIR = sim_support.REPO_ROOT / "web"
SRC_DIR = WEB_DIR / "src"
STRINGS_PATH = sim_support.SIM_DIR / "strings.json"

ALLOWED_PACKAGES = {"react", "react-dom", "vite", "@vitejs/plugin-react", "tailwindcss", "@tailwindcss/vite"}
# 한글 음절, 자모, 호환 자모 범위
HANGUL = re.compile("[ᄀ-ᇿ㄰-㆏ꥠ-꥿가-힯ힰ-퟿]")
# 탭 소스가 쓰는 키의 앞부분 (따옴표 안 리터럴에서만 찾는다)
KEY_PREFIXES = ("tab", "app", "state", "fit", "treatment", "change", "region", "label", "error")
KEY_LITERAL = re.compile(r"""["']((?:%s)\.[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*)["']""" % "|".join(KEY_PREFIXES))
EFFECT = re.compile(r"\buse\w*Effect\b")
FILE_INPUT = re.compile(r"""type\s*=\s*\{?\s*["']file["']""", re.IGNORECASE)
URL = re.compile(r"https?://([^/\s\"'<>)]+)", re.IGNORECASE)
LOCAL_HOSTS = ("127.0.0.1", "localhost")
EXACT_VERSION = re.compile(r"^\d+\.\d+\.\d+$")


def source_files():
    """web/src 안의 모든 파일 + web/index.html."""
    files = sorted(p for p in SRC_DIR.rglob("*") if p.is_file())
    return files + [WEB_DIR / "index.html"]


def read(path):
    return path.read_text(encoding="utf-8")


class WebStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = json.loads(STRINGS_PATH.read_text(encoding="utf-8"))
        cls.files = source_files()

    def test_sources_exist(self):
        for name in ("package.json", "package-lock.json", "vite.config.js", "index.html"):
            self.assertTrue((WEB_DIR / name).is_file(), name)
        self.assertTrue(any(p.suffix == ".jsx" for p in self.files))

    def test_no_hangul(self):
        # AC-S4: 코드와 문자열에는 한글 글자가 없어야 한다. 주석은 한국어로 써도 된다
        # (주석 규칙, 2026-11-26 주인 승인). 줄 번호는 그대로라서 실패 메시지의 줄이 맞다.
        for path in self.files:
            for n, line in enumerate(strip_comments(read(path), path.suffix).splitlines(), 1):
                self.assertIsNone(HANGUL.search(line), "%s:%d has Hangul" % (path.name, n))

    def test_string_keys_exist(self):
        # AC-B9: 소스에 적힌 키는 ko 와 en 에 모두 있어야 한다
        keys = set()
        for path in self.files:
            keys.update(KEY_LITERAL.findall(read(path)))
        self.assertTrue(any('"signup.adult_check"' in read(p) for p in self.files), "signup.adult_check")
        self.assertIn("tab.note", keys)
        self.assertIn("tab.empty", keys)
        for key in sorted(keys):
            self.assertIn(key, self.strings["ko"], "missing ko key " + key)
            self.assertIn(key, self.strings["en"], "missing en key " + key)

    def test_backend_keys_exist(self):
        # 백엔드가 돌려주는 고정 키(영역 문구, 라벨)도 두 언어에 있어야 한다
        for key in ("region.note", "label.result",
                    "label.original", "label.overlay", "fit.reason.no_example",
                    "state.available", "state.does_not_fit", "state.no_example"):
            self.assertIn(key, self.strings["ko"], key)
            self.assertIn(key, self.strings["en"], key)

    def test_no_effect_hooks(self):
        # 규칙: useEffect / useLayoutEffect 등 effect 훅 금지
        for path in self.files:
            self.assertIsNone(EFFECT.search(read(path)), path.name)

    def test_no_file_input(self):
        # 사진 올리기 입력이 없어야 한다. 예외는 업로드 자리 패널 하나뿐 (ADR 0017, 소유자 승인)
        for path in self.files:
            if path == SRC_DIR / "UploadPanel.jsx":
                continue
            self.assertIsNone(FILE_INPUT.search(read(path)), path.name)

    def test_no_external_urls(self):
        # 외부 주소(CDN, 웹 폰트 등) 금지. 로컬 주소만 허용
        for path in self.files + [WEB_DIR / "vite.config.js"]:
            for host in URL.findall(read(path)):
                self.assertTrue(host.split(":")[0] in LOCAL_HOSTS, "%s: %s" % (path.name, host))

    def test_package_versions(self):
        # 정확한 버전(^, ~ 없음)과 허락된 여섯 패키지만
        pkg = json.loads(read(WEB_DIR / "package.json"))
        deps = {}
        deps.update(pkg.get("dependencies", {}))
        deps.update(pkg.get("devDependencies", {}))
        self.assertEqual(set(deps), ALLOWED_PACKAGES)
        for name, version in deps.items():
            self.assertRegex(version, EXACT_VERSION, name)
        for field in ("peerDependencies", "optionalDependencies", "bundledDependencies"):
            self.assertFalse(pkg.get(field), field)

    def test_lock_matches_package(self):
        # 잠금 파일의 최상위 의존성이 package.json 과 같아야 한다 (npm ci 가 그대로 설치)
        pkg = json.loads(read(WEB_DIR / "package.json"))
        lock = json.loads(read(WEB_DIR / "package-lock.json"))
        root = lock["packages"][""]
        self.assertEqual(root.get("dependencies", {}), pkg.get("dependencies", {}))
        self.assertEqual(root.get("devDependencies", {}), pkg.get("devDependencies", {}))
        for name, version in list(pkg["dependencies"].items()) + list(pkg["devDependencies"].items()):
            self.assertEqual(lock["packages"]["node_modules/" + name]["version"], version, name)

    def test_vite_base_and_proxy(self):
        # 빌드는 /app/ 아래에서 열리고, 개발 서버는 /api 를 127.0.0.1 로 넘긴다
        text = read(WEB_DIR / "vite.config.js")
        self.assertIn('base: "/app/"', text)
        self.assertIn('"/api"', text)
        self.assertIn("127.0.0.1", text)


if __name__ == "__main__":
    unittest.main()

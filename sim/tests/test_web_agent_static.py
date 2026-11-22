"""T15: 웹 앱 껍데기(로그인, 가입, 건강 프로필 단계, 탭 바) 정적 검사. 브라우저 없이 소스 파일만 읽는다.

- 새 접두어(chat, account, signup, login, profile, handoff, notes, offer, crisis, notice, error)로 시작하는
  문자열 키 리터럴은 모두 strings.json 의 ko 와 en 에 있다.
- effect 훅(useEffect, useLayoutEffect ...)을 쓰지 않는다.
- 로그인 / 가입 / 프로필 / 탭 파일이 있고, 꼭 필요한 키와 연결(onOpenIllustration, initialSelection, onLogout)이 있다.
- App 은 더 이상 AdultGate 를 그리지 않는다. 프로필 칸은 백엔드 PROFILE_FIELDS 와 같은 순서다.
"""

import json
import re
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from agent import settings

SRC_DIR = sim_support.REPO_ROOT / "web" / "src"
STRINGS_PATH = sim_support.SIM_DIR / "strings.json"

KEY_PREFIXES = ("chat", "account", "signup", "login", "profile", "handoff", "notes", "offer", "crisis", "notice", "error")
# 따옴표 안의 키 리터럴만 찾는다 (예: "signup.title")
KEY_LITERAL = re.compile(r"""["']((?:%s)\.[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*)["']""" % "|".join(KEY_PREFIXES))
EFFECT = re.compile(r"\buse\w*Effect\b")


def read(name):
    return (SRC_DIR / name).read_text(encoding="utf-8")


def all_sources():
    return sorted(p for p in SRC_DIR.rglob("*") if p.is_file())


class WebAgentStaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = json.loads(STRINGS_PATH.read_text(encoding="utf-8"))

    def test_shell_files_exist(self):
        for name in ("App.jsx", "TabBar.jsx", "LoginPage.jsx", "SignupPage.jsx", "ProfileForm.jsx",
                     "ChatTab.jsx", "AccountPage.jsx", "api.js", "main.jsx"):
            self.assertTrue((SRC_DIR / name).is_file(), name)

    def test_new_prefix_keys_exist_in_both_languages(self):
        # 소스에 적힌 새 접두어 키는 ko 와 en 둘 다에 있어야 한다
        keys = set()
        for path in all_sources():
            keys.update(KEY_LITERAL.findall(path.read_text(encoding="utf-8")))
        # 꼭 쓰여야 하는 키 (가입의 데모 안내, 성인 확인, 만 19세 미만 안내, 로그인 오류, 프로필 검사 결과)
        for key in ("notice.demo", "signup.adult_check", "error.E_UNDER_19", "error.E_LOGIN_FAILED",
                    "signup.profile_skip", "profile.findings_title", "profile.none", "account.logout"):
            self.assertIn(key, keys, "web/src does not use " + key)
        for key in sorted(keys):
            self.assertIn(key, self.strings["ko"], "missing ko key " + key)
            self.assertIn(key, self.strings["en"], "missing en key " + key)

    def test_no_effect_hooks(self):
        for path in all_sources():
            self.assertIsNone(EFFECT.search(path.read_text(encoding="utf-8")), path.name)

    def test_tab_bar_has_three_tabs_chat_first(self):
        tabs = read("TabBar.jsx")
        found = re.findall(r'id:\s*"(\w+)"', tabs)
        self.assertEqual(found, ["chat", "simulator", "account"])
        for key in ("tab.chat", "tab.simulator", "tab.account"):
            self.assertIn('"%s"' % key, tabs)
        # 로그인 뒤 기본 탭은 채팅
        self.assertRegex(read("App.jsx"), r'useState\(\s*"chat"\s*\)')

    def test_app_cross_tab_contract(self):
        app = read("App.jsx")
        self.assertIn("onOpenIllustration={", app)
        self.assertIn("initialSelection={", app)
        self.assertIn("onLogout={", app)
        self.assertIn("setUnauthorizedHandler", app)
        # 성인 확인 체크 상자는 App 흐름에서 빠졌다 (가입의 생년월일이 대신한다)
        self.assertNotIn("AdultGate", app)

    def test_startup_checks_session_without_effects(self):
        main = read("main.jsx")
        self.assertIn("currentAccount", main)
        api = read("api.js")
        self.assertIn('"/api/auth/me"', api)
        self.assertIn('credentials: "same-origin"', api)
        # 401 은 로그인 화면으로 돌아가게 한다 (로그인 자체의 401 은 조용히)
        self.assertIn("status === 401", api)

    def test_profile_fields_match_backend(self):
        form = read("ProfileForm.jsx")
        names = re.findall(r'name:\s*"(\w+)",\s*key:\s*"profile\.field\.(\w+)"', form)
        self.assertEqual([n for n, _ in names], list(settings.PROFILE_FIELDS))
        self.assertEqual([k for _, k in names], list(settings.PROFILE_FIELDS))

    def test_signup_and_login_use_their_keys(self):
        signup = read("SignupPage.jsx")
        for key in ("notice.demo", "signup.adult_check", "error.E_UNDER_19", "signup.profile_skip",
                    "signup.profile_save", "signup.birth_date"):
            self.assertIn('"%s"' % key, signup)
        self.assertIn("ProfileForm", signup)
        login = read("LoginPage.jsx")
        self.assertIn('"error.E_LOGIN_FAILED"', login)


if __name__ == "__main__":
    unittest.main()

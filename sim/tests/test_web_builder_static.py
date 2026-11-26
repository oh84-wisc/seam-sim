"""얼굴 만들기 T9: web/ 소스를 브라우저 없이 읽어서 검사한다 (스펙 AC-20 일부, ADR 0016).

- web/src 에 쓰인 builder.* 키 (와 빌더 파일이 쓰는 label.* / error.* 키) 가 ko 와 en 에 모두 있다.
- builder.* 문구에는 판단하는 낱말(need, flaw, problem, ideal, 필요, 추천, 적합, 결점, 문제 ...) 이 없다.
- web/src 전체에 effect 훅(useEffect, useLayoutEffect 등) 이 없다.
- buildPoll.js 가 startBuildPoll / stopBuildPoll 을 내보내고, stopBuildPoll 은 빌더 닫기(closeBuilder, FaceBuilder 의
  close), 탭 떠나기(leaveTab, App 의 openTab), 안전 경로 전환(enterSafetyPath, FaceBuilder 의 safetyPath) 에서 불린다.
- 후보의 AI 생성 라벨 글에는 data-safety-text 표시가 있고 움직임/흐림 클래스가 없다.
- 새 파일에는 (주석을 빼면) 한글이 없다. 빌더 요청은 /api/builder/ 로만 간다.
- 팝업, 버튼, 빌더 화면은 showBuilder (안전 경로 아님이 확인됨) 일 때만. 업로드 카드는 여전히 맨 끝 카드다.
- 팝업의 "봤음" 표시는 sessionStorage 를 try/catch 로 감싸서 쓰고, 로그아웃과 세션 끊김에서 지운다.
진짜 API 는 부르지 않는다 (파일만 읽는다).
"""

import json
import re
import shutil
import subprocess
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from source_comments import strip_comments

SRC_DIR = sim_support.REPO_ROOT / "web" / "src"
STRINGS_PATH = sim_support.SIM_DIR / "strings.json"

NEW_FILES = ("BuilderPopup.jsx", "FaceBuilder.jsx", "builderApi.js", "buildPoll.js")
BUILDER_FILES = NEW_FILES + ("SimulatorTab.jsx", "App.jsx")
MARKER = "data-safety-text"
EFFECT = re.compile(r"\buse\w*Effect\b")
HANGUL = re.compile("[ᄀ-ᇿ㄰-㆏ꥠ-꥿가-힯ힰ-퟿]")
BANNED_EN = ("need", "flaw", "problem", "ideal", "suitable", "recommend")
BANNED_KO = ("필요", "추천", "적합", "결점", "문제")
KEY_LITERAL = re.compile(r"""["']((?:builder|label|error|tab)\.[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*)["']""")
MOTION_OR_OPACITY = re.compile(
    r"(?<![\w-])(?:[\w-]+:)*!?-?(?:animate-|transition|opacity-|duration-|delay-|ease-|scale-|translate-|"
    r"rotate-|blur-|fade|invisible|motion-safe)")
STORAGE = re.compile(r"localStorage|sessionStorage|indexedDB|IndexedDB")


def raw(name):
    return (SRC_DIR / name).read_text(encoding="utf-8")


def src(name):
    return strip_comments(raw(name), ".jsx")


def function_body(source, name):
    """'function <name>(' 다음의 { ... } 본문을 중괄호 짝을 세어 잘라낸다."""
    match = re.search(r"function\s+%s\s*\(" % re.escape(name), source)
    if match is None:
        raise AssertionError("function %s not found" % name)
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


def const_string(source, name):
    """`const NAME = "..." + "..."` 의 글을 이어 붙여 돌려준다."""
    m = re.search(r"const\s+%s\s*=\s*((?:\"[^\"]*\"\s*\+?\s*)+);" % re.escape(name), source)
    if m is None:
        raise AssertionError("const %s not found" % name)
    return "".join(re.findall(r"\"([^\"]*)\"", m.group(1)))


def calls(body, fn):
    return re.search(r"\b%s\(\s*\)" % re.escape(fn), body) is not None


class BuilderStringsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = json.loads(STRINGS_PATH.read_text(encoding="utf-8"))

    def test_used_keys_exist_in_both_languages(self):
        used = set()
        for path in sorted(SRC_DIR.rglob("*")):
            if path.is_file() and path.suffix in (".js", ".jsx"):
                used |= {k for k in KEY_LITERAL.findall(path.read_text(encoding="utf-8")) if k.startswith("builder.")}
        for name in BUILDER_FILES:
            used |= set(KEY_LITERAL.findall(src(name)))
        # 빌더 화면이 꼭 쓰는 키
        for key in ("builder.popup.title", "builder.popup.use_samples", "builder.popup.build", "builder.open",
                    "builder.title", "builder.build", "builder.cancel", "builder.progress", "builder.builds_left",
                    "builder.limit.reached", "builder.unavailable", "builder.confirm.replace",
                    "builder.candidate.pick", "builder.fit_preview.title"):
            self.assertIn(key, used, "web/src does not use " + key)
        for key in sorted(used):
            for lang in ("ko", "en"):
                with self.subTest(key=key, lang=lang):
                    self.assertIn(key, self.strings[lang])
                    value = self.strings[lang][key]
                    self.assertTrue(value if isinstance(value, str) else all(value))

    def test_builder_strings_have_no_judging_words(self):
        for key in sorted(k for k in self.strings["ko"] if k.startswith("builder.")):
            with self.subTest(key=key):
                ko, en = self.strings["ko"][key], self.strings["en"][key].lower()
                for w in BANNED_KO:
                    self.assertNotIn(w, ko)
                for w in BANNED_EN:
                    self.assertNotIn(w, en)

    def test_progress_and_limit_placeholders(self):
        for lang in ("ko", "en"):
            self.assertIn("{ready}", self.strings[lang]["builder.progress"])
            self.assertIn("{time}", self.strings[lang]["builder.limit.reached"])
            self.assertIn("{n}", self.strings[lang]["builder.builds_left"])


class NoEffectHooksTest(unittest.TestCase):
    def test_no_effect_hooks_anywhere_in_web_src(self):
        for path in sorted(SRC_DIR.rglob("*")):
            if path.is_file() and path.suffix in (".js", ".jsx"):
                with self.subTest(path.name):
                    self.assertIsNone(EFFECT.search(path.read_text(encoding="utf-8")))

    def test_no_hangul_outside_comments_in_new_files(self):
        for name in NEW_FILES:
            for n, line in enumerate(src(name).splitlines(), 1):
                with self.subTest(name=name, line=n):
                    self.assertIsNone(HANGUL.search(line), "%s:%d has Hangul" % (name, n))


class BuildPollTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.poll = src("buildPoll.js")
        cls.tab = src("SimulatorTab.jsx")
        cls.builder = src("FaceBuilder.jsx")
        cls.app = src("App.jsx")

    def test_module_exports_start_and_stop(self):
        self.assertRegex(self.poll, r"export\s+function\s+stopBuildPoll\s*\(")
        self.assertRegex(self.poll, r"export\s+function\s+startBuildPoll\s*\(")
        self.assertIn("clearTimeout", function_body(self.poll, "stopBuildPoll"))
        # 화면 요소가 사라지면 스스로 멈춘다
        self.assertIn("isConnected", self.poll)

    def test_stop_on_builder_close(self):
        self.assertTrue(calls(function_body(self.tab, "closeBuilder"), "stopBuildPoll"))
        self.assertTrue(calls(function_body(self.builder, "close"), "stopBuildPoll"))

    def test_stop_on_tab_leave(self):
        leave = function_body(self.tab, "leaveTab")
        self.assertTrue(calls(leave, "stopBuildPoll"))
        self.assertRegex(leave, r"node\s*===\s*null")
        self.assertRegex(self.tab, r"return\s*\(\s*<div ref=\{leaveTab\}>")
        open_tab = function_body(self.app, "openTab")
        self.assertRegex(open_tab, r'if\s*\(\s*tab\s*===\s*"simulator"\s*\)\s*\{[^}]*stopBuildPoll\(\);')

    def test_stop_on_safety_path(self):
        safety = function_body(self.tab, "enterSafetyPath")
        self.assertTrue(calls(safety, "stopBuildPoll"))
        self.assertIn("setBuilderOpen(false)", safety)
        self.assertIn("setPopupOpen(false)", safety)
        self.assertTrue(calls(function_body(self.builder, "safetyPath"), "stopBuildPoll"))
        # 403 안전 경로가 오면 상태 묻기가 false 를 돌려 타이머가 다시 켜지지 않는다
        poll_once = function_body(self.builder, "pollOnce")
        self.assertIn('SAFETY_ERROR', poll_once)
        self.assertRegex(poll_once, r"safetyPath\(\);\s*return false;")

    def test_later_ticks_use_the_normal_interval(self):
        # 요청 폭주 방지: 두 번째 물음부터는 언제나 ms (최소 MIN_MS) 간격. 0 은 첫 번째(firstMs)에만 쓴다
        self.assertRegex(self.poll, r"function\s+startBuildPoll\s*\(\s*element,\s*onPoll,\s*ms\s*=\s*POLL_MS,\s*firstMs\s*=\s*ms\s*\)")
        self.assertIn("setTimeout(tick, Math.max(ms, MIN_MS))", self.poll)
        self.assertIn("setTimeout(tick, Math.max(0, firstMs))", self.poll)
        # 빌더는 세 번째 인자(ms)로 0 을 넘기지 않는다 (바로 묻기는 네 번째 인자로만)
        for m in re.finditer(r"startBuildPoll\(([^)]*)\)", self.builder):
            args = [a.strip() for a in m.group(1).split(",")]
            if len(args) >= 3:
                self.assertEqual(args[2], "POLL_MS", m.group(0))

    @unittest.skipIf(shutil.which("node") is None, "node not installed")
    def test_node_run_first_tick_immediate_then_poll_ms(self):
        # buildPoll.js 를 node 에서 가짜 window 로 돌려 실제로 잡힌 대기 시간을 본다 (네트워크 없음)
        script = (
            "const delays=[]; let queue=[];"
            "globalThis.window={setTimeout:(fn,ms)=>{delays.push(ms);queue.push(fn);return queue.length;},"
            "clearTimeout:()=>{}};"
            "const m=await import(process.argv[1]);"
            "let n=0; m.startBuildPoll({isConnected:true}, async()=>{n++; return n<4;}, m.POLL_MS, 0);"
            "for(let i=0;i<6 && queue.length;i++){const f=queue.shift(); await f();}"
            "console.log(JSON.stringify({delays, polls:n, POLL_MS:m.POLL_MS}));"
        )
        out = subprocess.run(["node", "--input-type=module", "-e", script, (SRC_DIR / "buildPoll.js").as_uri()],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        d = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(d["polls"], 4)
        self.assertEqual(d["delays"][0], 0)
        self.assertEqual(d["delays"][1:], [d["POLL_MS"]] * 3)

    def test_poll_ends_clear_stale_error_and_limit_rereads_status(self):
        poll_once = function_body(self.builder, "pollOnce")
        self.assertIn("setActionError(null)", poll_once)
        build = function_body(self.builder, "build")
        start = build.index("LIMIT_ERROR")
        limit_branch = build[start:build.index("return;", start)]
        self.assertIn("loadBuildStatus()", limit_branch)
        self.assertIn("applyLimitFrom(", limit_branch)
        self.assertNotIn("setActionError(", limit_branch)

    def test_poll_started_only_from_handlers_and_load(self):
        # 타이머는 만들기, 취소, 처음 불러오기(빌드가 이미 돌 때) 에서만 켠다
        starts = re.findall(r"startBuildPoll\(", self.builder)
        self.assertGreaterEqual(len(starts), 2)
        for name in ("build", "loadAll"):
            self.assertIn("startBuildPoll(", function_body(self.builder, name))
        self.assertNotIn("startBuildPoll(", self.tab)


class CandidateLabelTest(unittest.TestCase):
    def test_candidate_label_is_marked_safety_text_without_motion(self):
        builder = src("FaceBuilder.jsx")
        m = re.search(r"<p\s+data-safety-text[^>]*>\s*\{labelLines\.map", builder)
        self.assertIsNotNone(m, "candidate label element not found")
        tag = m.group(0)
        self.assertIn("LABEL_CLASS", tag)
        self.assertNotIn("style=", tag)
        self.assertIsNone(MOTION_OR_OPACITY.search(const_string(builder, "LABEL_CLASS")))
        # 라벨 키는 빌드 상태의 label_key (기본 label.original)
        self.assertIn('"label.original"', builder)
        # 새 파일 어디에도 움직임 클래스를 쓰지 않는다 (안전 문구를 품은 후보 카드가 움직이지 않게)
        for name in ("FaceBuilder.jsx", "BuilderPopup.jsx"):
            for literal in re.findall(r'"([^"]*)"', src(name)):
                self.assertNotRegex(literal, r"(?<![\w-])(?:[\w-]+:)*-?(?:animate-|transition)", literal)


class BuilderApiTest(unittest.TestCase):
    def test_requests_go_only_to_builder_routes(self):
        api = src("builderApi.js")
        self.assertIn('const BASE = "/api/builder"', api)
        self.assertNotRegex(api, r"\bfetch\s*\(")
        for route in ('"/table"', '"/fit-preview"', '"/build"', '"/build/cancel"', '"/pick"', '"/built-face"'):
            self.assertIn(route, api)
        for name in NEW_FILES:
            self.assertNotRegex(src(name), r"https?://", name)
            if name != "builderApi.js":
                self.assertNotRegex(src(name), r"\bfetch\s*\(", name)


class SafetyPathAndPickerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tab = src("SimulatorTab.jsx")
        cls.picker = src("FacePicker.jsx")

    def test_everything_only_with_show_builder(self):
        self.assertRegex(self.tab, r"showBuilder\s*=\s*uploadAllowed\s*&&\s*!safetyNotice")
        self.assertRegex(self.tab, r"\{\s*showBuilder\s*&&\s*popupOpen\s*&&\s*<BuilderPopup")
        self.assertRegex(self.tab, r"\{\s*showBuilder\s*&&\s*builderOpen\s*&&\s*\(\s*<FaceBuilder")
        self.assertRegex(self.tab, r"builderButton\s*=\s*showBuilder\s*\?")
        self.assertIn('t("builder.open")', self.tab)

    def test_popup_once_per_session_and_not_from_chat_offer(self):
        body = function_body(self.tab, "checkUploadAllowed")
        self.assertRegex(body, r"!start\s*&&\s*!popupSeen\(\)")
        popup = src("BuilderPopup.jsx")
        for name in ("popupSeen", "markPopupSeen", "clearPopupSeen"):
            self.assertRegex(popup, r"export\s+function\s+%s\s*\(" % name)
            self.assertRegex(function_body(popup, name), r"try\s*\{[^}]*sessionStorage", name)
        # 어떤 답이든 (두 버튼, 닫기, Escape) 먼저 "봤음" 을 적는다
        self.assertTrue(calls(function_body(popup, "answer"), "markPopupSeen"))
        self.assertIn('answer("close")', function_body(popup, "onCancel"))
        app = src("App.jsx")
        self.assertTrue(calls(function_body(app, "onLogout"), "clearPopupSeen"))
        self.assertTrue(calls(function_body(app, "onUnauthorized"), "clearPopupSeen"))

    def test_browser_storage_only_in_the_popup_module(self):
        for path in sorted(SRC_DIR.rglob("*")):
            if path.is_file() and path.suffix in (".js", ".jsx") and path.name not in ("BuilderPopup.jsx",
                                                                                         "theme.js"):
                with self.subTest(path.name):
                    self.assertIsNone(STORAGE.search(src(path.name)))

    def test_open_button_is_not_a_card_and_upload_stays_last(self):
        # 버튼은 제목 옆 자리(extra) 로 들어가고, 카드 목록(faces.map ... UploadCard) 보다 앞에 있다
        self.assertIn("extra={builderButton}", self.tab)
        self.assertLess(self.picker.index("{extra || null}"), self.picker.index("faces.map("))
        self.assertLess(self.picker.index("faces.map("), self.picker.index("<UploadCard"))
        cards = self.picker[self.picker.index("faces.map("):]
        self.assertNotIn("extra", cards)


if __name__ == "__main__":
    unittest.main()

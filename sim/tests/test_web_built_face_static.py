"""얼굴 만들기 T10: 만든 얼굴을 시뮬레이터에서 보이는 web/ 소스를 브라우저 없이 읽어서 검사한다 (스펙 AC-20 나머지, ADR 0015).

- 자동 확인 배지(label.auto_checked): ko 와 en 에 있고, TreatmentView 에서 data-safety-text 표시를 달고, 움직임/흐림
  클래스가 없고, 비교 상자 밖(상자 다음)에 있어서 세 비교 방식 모두에서 그대로다.
- T10 이 쓰는 builder.* 키 (지우기 확인, 지우는 중, 기다림) 가 ko 와 en 에 있고 판단하는 낱말이 없다.
- 만드는 중 새로 묻기 타이머 (api.js startMakingPoll / stopMakingPoll): 내보내고, 탭 요소가 사라지면 스스로 멈추고,
  얼굴 바꾸기, 빌더 열기, 지우기, 안전 경로, 탭 떠나기, 로그아웃에서 멈춘다. node 로 돌려 간격과 멈춤을 본다.
- 시술 상태: ready 는 그림, making 은 기다림 화면 (wait_key, rough_time_key), 나머지는 중립 이유.
- 얼굴 고르기: 이름 있는 카드(name_key) 는 데이터로만 고르고 번호를 쓰지 않는다. 업로드 카드는 여전히 맨 끝.
- 안전 경로: 만든 얼굴(과 실제 인물) 카드를 목록과 앱의 기억한 목록에서 바로 뺀다.
- 채팅 그림 제안: 지금 쓰는 얼굴(실제 인물 제외)로 연다.
- effect 훅 없음, 바꾼 파일에 (주석 밖) 한글 없음.
진짜 API 는 부르지 않는다 (파일만 읽고, node 에서는 가짜 window 로 타이머만 돌린다).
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

CHANGED = ("FacePicker.jsx", "TreatmentPicker.jsx", "TreatmentView.jsx", "SimulatorTab.jsx", "App.jsx", "api.js")
MARKER = "data-safety-text"
EFFECT = re.compile(r"\buse\w*Effect\b")
HANGUL = re.compile("[ᄀ-ᇿ㄰-㆏ꥠ-꥿가-힯ힰ-퟿]")
BANNED_EN = ("need", "flaw", "problem", "ideal", "suitable", "recommend")
BANNED_KO = ("필요", "추천", "적합", "결점", "문제")
MOTION_OR_OPACITY = re.compile(
    r"(?<![\w-])(?:[\w-]+:)*!?-?(?:animate-|transition|opacity-|duration-|delay-|ease-|scale-|translate-|"
    r"rotate-|blur-|fade|invisible|motion-safe)")
T10_KEYS = ("label.auto_checked", "builder.delete", "builder.deleted", "builder.deleting", "builder.confirm.delete",
            "builder.confirm.delete_yes", "builder.confirm.keep", "builder.wait.making", "builder.wait.rough_time",
            "builder.built_face.name", "state.making", "state.ready", "state.failed_check",
            "state.no_chosen_method", "fit.reason.failed_check", "fit.reason.no_chosen_method", "region.note")


def src(name):
    return strip_comments((SRC_DIR / name).read_text(encoding="utf-8"), ".jsx")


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


def opening_tag_before(source, anchor, tag):
    """anchor 바로 앞에서 열린 <tag ...> 의 여는 태그 글 (속성 안의 { } 를 건너뛴다)."""
    pos = source.index(anchor)
    start = source.rindex("<" + tag, 0, pos)
    depth = 0
    for k in range(start, len(source)):
        c = source[k]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == ">" and depth == 0 and source[k - 1] != "=":
            return source[start:k + 1]
    raise AssertionError("no end of <%s" % tag)


def const_string(source, name):
    m = re.search(r"const\s+%s\s*=\s*((?:\"[^\"]*\"\s*\+?\s*)+);" % re.escape(name), source)
    if m is None:
        raise AssertionError("const %s not found" % name)
    return "".join(re.findall(r"\"([^\"]*)\"", m.group(1)))


def calls(body, fn):
    return re.search(r"\b%s\(\s*\)" % re.escape(fn), body) is not None


class BuiltFaceStringsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.strings = json.loads(STRINGS_PATH.read_text(encoding="utf-8"))

    def test_keys_exist_in_both_languages(self):
        for key in T10_KEYS:
            for lang in ("ko", "en"):
                with self.subTest(key=key, lang=lang):
                    self.assertIn(key, self.strings[lang])
                    self.assertTrue(str(self.strings[lang][key]).strip())

    def test_keys_are_used_in_web_src(self):
        used = "\n".join(src(n) for n in CHANGED)
        for key in ("label.auto_checked", "builder.delete", "builder.deleted", "builder.deleting",
                    "builder.confirm.delete", "builder.confirm.delete_yes", "builder.confirm.keep",
                    "builder.wait.making", "builder.wait.rough_time"):
            with self.subTest(key):
                self.assertIn('"%s"' % key, used)

    def test_new_texts_have_no_judging_words(self):
        for key in ("label.auto_checked", "builder.deleting", "builder.confirm.delete_yes", "builder.wait.making",
                    "builder.wait.rough_time", "builder.delete", "builder.deleted", "builder.confirm.delete"):
            with self.subTest(key):
                ko, en = self.strings["ko"][key], self.strings["en"][key].lower()
                for w in BANNED_KO:
                    self.assertNotIn(w, ko)
                for w in BANNED_EN:
                    self.assertNotIn(w, en)

    def test_region_wording_is_the_common_ask_wording(self):
        # 부위는 "사람들이 흔히 문의하는 부위" 말로만 (만든 얼굴도 같은 region.note 키)
        self.assertIn("areas where people commonly ask about this procedure", self.strings["en"]["region.note"].lower())
        self.assertIn("흔히 문의하는", self.strings["ko"]["region.note"])


class AutoCheckedBadgeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.view = src("TreatmentView.jsx")

    def test_badge_is_marked_safety_text_without_motion(self):
        # AC-20: 배지에 data-safety-text, 클래스(상수 포함)에 움직임/흐림 없음, 인라인 style 없음
        tag = opening_tag_before(self.view, "t(autoBadgeKey)", "span")
        self.assertIn(MARKER, tag)
        self.assertIn('data-badge="auto-checked"', tag)
        self.assertIn("BADGE_CLASS", tag)
        self.assertNotIn("style=", tag)
        self.assertIsNone(MOTION_OR_OPACITY.search(tag), tag)
        self.assertIsNone(MOTION_OR_OPACITY.search(const_string(self.view, "BADGE_CLASS")))

    def test_badge_key_and_condition(self):
        # 키는 label.auto_checked (백엔드 badge_key 와 같다). 준비된(ready) 그림에만, 임시 예시 그림에는 아니다
        self.assertIn('const AUTO_CHECKED_KEY = "label.auto_checked"', self.view)
        body = function_body(self.view, "autoCheckedKey")
        self.assertRegex(body, r'detail\.state\s*!==\s*"ready"')
        self.assertIn("detail.placeholder", body)

    def test_badge_sits_with_the_caption_outside_the_box(self):
        # 배지는 라벨 설명(figcaption) 안, 비교 상자 다음: 세 비교 방식 모두에서 섞이거나 바뀌지 않는다
        self.assertLess(self.view.index("<ComparisonBox"), self.view.index("t(autoBadgeKey)"))
        caption = self.view.index("resultLines.map")
        self.assertLess(caption, self.view.index("t(autoBadgeKey)"))
        self.assertLess(self.view.index("t(autoBadgeKey)"), self.view.index("</figcaption>"))
        self.assertNotIn(MARKER, src("ComparisonBox.jsx"))


class TreatmentStatesTest(unittest.TestCase):
    def test_ready_and_making_open_others_show_reason(self):
        picker = src("TreatmentPicker.jsx")
        self.assertRegex(function_body(picker, "canShow"), r'"available"\s*\|\|\s*state\s*===\s*"ready"')
        self.assertRegex(function_body(picker, "canOpen"), r'canShow\(state\)\s*\|\|\s*state\s*===\s*"making"')
        self.assertIn("canOpen(item.state)", function_body(picker, "ReasonLine"))

    def test_waiting_view_shows_rough_time_and_region_wording(self):
        view = src("TreatmentView.jsx")
        body = function_body(view, "WaitingView")
        self.assertIn("detail.wait_key", body)
        self.assertIn("detail.rough_time_key", body)
        self.assertIn('"builder.wait.rough_time"', body)
        self.assertRegex(body, r"\{t\(detail\.region_note_key\)\}:\s*\{t\(detail\.region_key\)\}")
        # 움직이는 점은 motion-safe 뒤에만
        for literal in re.findall(r'"([^"]*)"', body):
            for token in literal.split():
                if "animate-" in token:
                    self.assertTrue(token.startswith("motion-safe:"), token)

    def test_tab_opens_making_as_waiting_and_ready_as_box(self):
        tab = src("SimulatorTab.jsx")
        for name in ("pickTreatment", "openSelection", "reopenFinished"):
            with self.subTest(name):
                body = function_body(tab, name)
                self.assertIn("canShow(data.state)", body)
                self.assertIn("showNotReady(", body)
        not_ready = function_body(tab, "showNotReady")
        self.assertRegex(not_ready, r'data\.state\s*===\s*"making"')
        self.assertIn("setWaitDetail(data)", not_ready)
        self.assertIn("setReasonFor(data.treatment)", not_ready)
        self.assertRegex(tab, r"<WaitingView t=\{t\} detail=\{waitDetail\} />")


class MakingPollTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = src("api.js")
        cls.tab = src("SimulatorTab.jsx")
        cls.app = src("App.jsx")

    def test_module_exports_start_and_stop(self):
        self.assertRegex(self.api, r"export\s+function\s+startMakingPoll\s*\(")
        self.assertRegex(self.api, r"export\s+function\s+stopMakingPoll\s*\(")
        self.assertIn("clearTimeout", function_body(self.api, "stopMakingPoll"))
        self.assertIn("isConnected", function_body(self.api, "startMakingPoll"))

    def test_started_only_from_watch_making(self):
        # 시뮬레이터 탭은 빌드 상태 타이머를 켜지 않고 (T9 규칙), 만드는 중 타이머는 watchMaking 에서만 켠다
        self.assertNotIn("startBuildPoll(", self.tab)
        self.assertEqual(len(re.findall(r"startMakingPoll\(", self.tab)), 1)
        self.assertIn("startMakingPoll(", function_body(self.tab, "watchMaking"))

    def test_stopped_on_every_exit(self):
        for name in ("leaveTab", "enterSafetyPath", "pickFace", "openBuilder", "confirmDelete", "clearFace"):
            with self.subTest(name):
                self.assertTrue(calls(function_body(self.tab, name), "stopMakingPoll"))
        open_tab = function_body(self.app, "openTab")
        self.assertRegex(open_tab, r'if\s*\(\s*tab\s*===\s*"simulator"\s*\)\s*\{[^}]*stopMakingPoll\(\);')
        for name in ("onLogout", "onUnauthorized", "onOpenIllustration"):
            with self.subTest(name):
                self.assertTrue(calls(function_body(self.app, name), "stopMakingPoll"))

    def test_refresh_stops_on_safety_path_and_when_nothing_is_making(self):
        body = function_body(self.tab, "refreshMaking")
        self.assertRegex(body, r"SAFETY_ERROR\)\s*\{\s*enterSafetyPath\(null\);\s*return false;")
        self.assertIn('list.some((x) => x.state === "making")', body)

    @unittest.skipIf(shutil.which("node") is None, "node not installed")
    def test_node_run_interval_and_stops(self):
        # api.js 를 node 에서 가짜 window 로 돌린다 (fetch 없음): 간격은 MAKING_POLL_MS, false 면 멈춤,
        # 요소가 사라지면 묻지 않고 멈춤, stopMakingPoll 뒤에는 다시 켜지지 않음.
        script = (
            "const delays=[]; let queue=[];"
            "globalThis.window={setTimeout:(fn,ms)=>{delays.push(ms);queue.push(fn);return queue.length;},"
            "clearTimeout:()=>{}};"
            "const m=await import(process.argv[1]);"
            "async function drain(){for(let i=0;i<10 && queue.length;i++){const f=queue.shift(); await f();}}"
            "let n=0; m.startMakingPoll({isConnected:true}, async()=>{n++; return n<3;}); await drain();"
            "const el={isConnected:true}; let k=0; m.startMakingPoll(el, async()=>{k++; return true;});"
            "el.isConnected=false; await drain();"
            "let j=0; m.startMakingPoll({isConnected:true}, async()=>{j++; return true;}); m.stopMakingPoll();"
            "await drain();"
            "console.log(JSON.stringify({delays, n, k, j, ms:m.MAKING_POLL_MS, polling:m.isMakingPolling()}));"
        )
        out = subprocess.run(["node", "--input-type=module", "-e", script, (SRC_DIR / "api.js").as_uri()],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        d = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(d["n"], 3)
        self.assertEqual(d["k"], 0)
        self.assertEqual(d["j"], 0)
        self.assertFalse(d["polling"])
        self.assertTrue(all(x == d["ms"] for x in d["delays"]), d["delays"])
        self.assertGreaterEqual(d["ms"], 1000)


class PickerAndDeleteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.picker = src("FacePicker.jsx")
        cls.tab = src("SimulatorTab.jsx")

    def test_named_card_from_data_without_number(self):
        card = function_body(self.picker, "NamedFaceCard")
        self.assertRegex(self.picker, r"if\s*\(\s*face\.name_key\s*\)")
        self.assertIn("t(face.name_key)", card)
        self.assertNotIn("face.number", card)
        self.assertNotIn("tab.face_alt", card)
        # 이름 있는 카드도 업로드 카드보다 앞 (업로드 카드는 맨 끝)
        self.assertLess(self.picker.index("<NamedFaceCard"), self.picker.index("<UploadCard"))

    def test_delete_asks_first_and_reloads_the_list(self):
        self.assertIn("onClick={askDelete}", self.tab)
        self.assertIn("onClick={confirmDelete}", self.tab)
        self.assertIn('t("builder.confirm.delete")', self.tab)
        self.assertIn('role="alertdialog"', self.tab)
        confirm = function_body(self.tab, "confirmDelete")
        self.assertIn("deleteBuiltFace()", confirm)
        self.assertIn("loadFaces()", confirm)
        self.assertIn("clearFace()", confirm)
        self.assertTrue(calls(function_body(self.tab, "askDelete"), "deleteBuiltFace") is False)
        # 지우기 버튼은 얼굴 만들기 버튼과 같은 자리 (showBuilder 일 때만, 만든 얼굴이 있을 때만)
        self.assertRegex(self.tab, r"hasBuiltFace\s*&&\s*!builderOpen\s*\?")


class SafetyPathAndOfferTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tab = src("SimulatorTab.jsx")
        cls.app = src("App.jsx")

    def test_safety_path_drops_built_and_real_cards_at_once(self):
        self.assertIn("filter((x) => !x.kind)", function_body(self.tab, "sampleFacesOnly"))
        self.assertTrue(calls(function_body(self.tab, "enterSafetyPath"), "hideNonSampleFaces"))
        hide = function_body(self.tab, "hideNonSampleFaces")
        self.assertIn("putFaces(kept)", hide)
        # 앱이 기억한 목록도 바꾼다 (다음에 탭을 열 때 카드가 보이지 않게)
        self.assertIn("onFacesLoaded(list)", function_body(self.tab, "putFaces"))
        check = function_body(self.tab, "checkUploadAllowed")
        self.assertRegex(check, r"safety_path\s*===\s*true\)\s*\{[^}]*hideNonSampleFaces\(\);")

    def test_unknown_means_hidden_for_kind_items(self):
        # 시작 확인이 안전 경로 아님을 확인하기 전 (그리고 안전 경로에서는) kind 가 있는 항목을 그리지 않는다.
        # 앱이 기억한 목록의 만든 얼굴 카드가 채팅 안전 경로 뒤 첫 탭 열기에서 한순간도 보이지 않게.
        self.assertRegex(self.tab, r"kindsShown\s*=\s*uploadAllowed\s*&&\s*!safetyNotice")
        self.assertRegex(self.tab, r"faceList\s*=\s*kindsShown\s*\?\s*allFaces\s*:\s*allFaces\.filter\(\(x\)\s*=>\s*!x\.kind\)")
        # 업로드 허용(uploadAllowed) 은 처음에 false 이고, safety_path === false 가 확인될 때만 true 가 된다
        self.assertRegex(self.tab, r"\[uploadAllowed,\s*setUploadAllowed\]\s*=\s*useState\(false\)")
        self.assertEqual(len(re.findall(r"setUploadAllowed\(true\)", self.tab)), 1)
        check = function_body(self.tab, "checkUploadAllowed")
        self.assertRegex(check, r"safety_path\s*===\s*false\)\s*\{\s*setUploadAllowed\(true\)")
        # 카드 목록과 지우기 버튼은 거른 목록(faceList) 만 쓴다
        self.assertIn("faces={faceList}", self.tab)
        self.assertRegex(self.tab, r"hasBuiltFace\s*=\s*faceList\.some\(")

    def test_late_answers_and_errors_do_not_keep_polling(self):
        # 빌더를 열면 진행 중인 답을 버리고, 빌더가 열려 있으면 타이머를 켜지 않는다
        self.assertIn("latest.current++", function_body(self.tab, "openBuilder"))
        self.assertIn("builderOpenRef.current = true", function_body(self.tab, "openBuilder"))
        self.assertIn("builderOpenRef.current", function_body(self.tab, "watchMaking"))
        # 연달아 실패하면 멈춘다
        self.assertIn("pollErrors.current < MAX_POLL_ERRORS", function_body(self.tab, "refreshMaking"))

    def test_offer_opens_on_the_face_in_use(self):
        self.assertIn("onFaceChosen={setFaceInUse}", self.app)
        self.assertIn("faceForOffer(faceId)", function_body(self.app, "onOpenIllustration"))
        choose = function_body(self.app, "faceForOffer")
        self.assertIn("faceInUse", choose)
        self.assertRegex(choose, r'item\.kind\s*!==\s*"real"')
        self.assertIn("reportFace(id)", function_body(self.tab, "pickFace"))
        for name in ("onLogout", "onUnauthorized", "enterApp"):
            with self.subTest(name):
                self.assertIn("setFaceInUse(null)", function_body(self.app, name))


class StaleNoteAndPopupFlagTest(unittest.TestCase):
    def test_delete_note_cleared_when_builder_opens_and_face_is_picked(self):
        # 지운 뒤 다시 만들어 고르면 "지웠어요" 와 "저장했어요" 가 같이 보이지 않는다
        tab = src("SimulatorTab.jsx")
        for name in ("openBuilder", "builderPickedFace", "pickFace"):
            with self.subTest(name):
                self.assertIn("setDeleteNote(null)", function_body(tab, name))

    def test_popup_seen_flag_cleared_on_login_and_signup(self):
        # 팝업 "봤음" 표시는 로그인 / 가입이 끝날 때도 지운다 (다른 계정으로 넘어가지 않게)
        app = src("App.jsx")
        for name in ("enterApp", "onSignedUp", "onLogout", "onUnauthorized"):
            with self.subTest(name):
                self.assertTrue(calls(function_body(app, name), "clearPopupSeen"))
        self.assertIn("onLoggedIn={enterApp}", app)
        self.assertRegex(app, r"onDone=\{\(\)\s*=>\s*enterApp\(")


class CodeRulesTest(unittest.TestCase):
    def test_no_effect_hooks(self):
        for name in CHANGED:
            with self.subTest(name):
                self.assertIsNone(EFFECT.search((SRC_DIR / name).read_text(encoding="utf-8")))

    def test_no_hangul_outside_comments(self):
        for name in CHANGED:
            for n, line in enumerate(src(name).splitlines(), 1):
                with self.subTest(name=name, line=n):
                    self.assertIsNone(HANGUL.search(line), "%s:%d has Hangul" % (name, n))


if __name__ == "__main__":
    unittest.main()

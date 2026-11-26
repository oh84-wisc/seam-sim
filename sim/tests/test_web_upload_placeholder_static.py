"""업로드 자리 T9: web/ 소스를 브라우저 없이 읽어서 검사한다 (ADR 0017 "Upload placeholder").

- AC-16: 얼굴 고르기 맨 끝 카드의 "준비 중" 배지(upload.badge)에 data-safety-text 표시가 있고,
         움직임/흐림 클래스가 없으며, 배지는 버튼 밖에 있다. 카드는 faces.map 다음(맨 끝)에 온다.
- AC-17: 바꾼 웹 파일에 effect 훅(useEffect, useLayoutEffect 등)이 없다. 카메라 끄기(camera.stop)는
         찍기(capture), 닫기(close / closeUpload), 탭 떠나기(leaveTab, 탭 맨 바깥 요소의 ref) 처리에서 불린다.
- 바꾼 웹 파일에는 (주석을 빼면) 한글이 없다: 보이는 글은 모두 문구 파일에서 온다.
- 사진은 저장하지 않는다: localStorage / sessionStorage / IndexedDB 가 없다. 사진을 보내는 곳은
  POST /api/sim/photo-check 하나뿐이다 (패널과 카메라 모듈은 fetch/XHR 을 직접 쓰지 않는다).
- 안전 경로: 카드는 showUpload (확인됨 && 안전 경로 아님) 일 때만 보인다.
"""

import json
import re
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from source_comments import strip_comments

SRC_DIR = sim_support.REPO_ROOT / "web" / "src"
STRINGS_PATH = sim_support.SIM_DIR / "strings.json"

CHANGED = ("UploadPanel.jsx", "camera.js", "FacePicker.jsx", "SimulatorTab.jsx", "api.js")
MARKER = "data-safety-text"
EFFECT = re.compile(r"\buse\w*Effect\b")
HANGUL = re.compile("[ᄀ-ᇿ㄰-㆏ꥠ-꥿가-힯ힰ-퟿]")
MOTION_OR_OPACITY = re.compile(
    r"(?<![\w-])(?:[\w-]+:)*!?-?(?:animate-|transition|opacity-|duration-|delay-|ease-|scale-|translate-|"
    r"rotate-|blur-|fade|invisible|motion-safe)")
STORAGE = re.compile(r"localStorage|sessionStorage|indexedDB|IndexedDB|caches\.open|document\.cookie")
NETWORK = re.compile(r"\bfetch\s*\(|XMLHttpRequest|sendBeacon|WebSocket|EventSource")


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
    raise AssertionError("unbalanced body for %s" % name)


def calls_stop(body):
    return re.search(r"\bcamera\.stop\(\s*\)", body) is not None


class UploadCardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.picker = src("FacePicker.jsx")
        cls.card = function_body(cls.picker, "UploadCard")

    def test_badge_is_marked_safety_text_without_motion(self):
        # AC-16: "준비 중" 배지는 안전 문구 표시가 있고 움직임/흐림이 없다
        m = re.search(r"<span[^>]*>\s*\{t\(\"upload\.badge\"\)\}", self.card)
        self.assertIsNotNone(m, "upload.badge span not found")
        badge = m.group(0)
        self.assertIn(MARKER, badge)
        self.assertIsNone(MOTION_OR_OPACITY.search(badge), badge)
        self.assertNotIn("style=", badge)
        # 배지를 품은 카드에도 움직임 클래스가 없다
        self.assertNotIn("CARD_MOTION", self.card)
        self.assertNotIn("--stagger-i", self.card)
        for literal in re.findall(r'"([^"]*)"', self.card):
            self.assertNotRegex(literal, r"(?<![\w-])(?:[\w-]+:)*-?(?:animate-|transition|translate-|rotate-)",
                                literal)
        # 배지는 버튼 밖 (버튼이 잠겨 흐려져도 배지는 그대로)
        self.assertLess(self.card.index("</button>"), self.card.index('t("upload.badge")'))
        self.assertIn('t("upload.card")', self.card)

    def test_card_is_last_and_only_with_show_upload(self):
        # 백엔드 순서의 얼굴들 다음에, showUpload 일 때만 카드가 온다
        self.assertLess(self.picker.index("faces.map("), self.picker.index("<UploadCard"))
        self.assertRegex(self.picker, r"\{\s*showUpload\s*&&\s*<UploadCard")
        tab = src("SimulatorTab.jsx")
        self.assertRegex(tab, r"showUpload\s*=\s*uploadAllowed\s*&&\s*!safetyNotice")
        self.assertRegex(tab, r"\{\s*showUpload\s*&&\s*uploadOpen\s*&&\s*<UploadPanel")
        # 안전 경로로 바뀌면 패널도 닫힌다
        self.assertIn("setUploadOpen(false)", function_body(tab, "enterSafetyPath"))


class CameraLifecycleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = src("UploadPanel.jsx")
        cls.tab = src("SimulatorTab.jsx")
        cls.camera = src("camera.js")

    def test_camera_module_shape(self):
        for name in ("start", "captureFrame", "stop"):
            self.assertRegex(self.camera, r"export\s+(?:async\s+)?function\s+%s\s*\(" % name)
        self.assertIn("getUserMedia", function_body(self.camera, "start"))
        self.assertIn("track.stop()", function_body(self.camera, "stop"))
        # 카메라 스트림은 camera.js 밖에서 직접 열지 않는다
        for name in CHANGED:
            if name != "camera.js":
                self.assertNotIn("getUserMedia", src(name), name)

    def test_stop_on_capture_close_and_tab_leave(self):
        # AC-17
        self.assertTrue(calls_stop(function_body(self.panel, "capture")), "capture")
        self.assertTrue(calls_stop(function_body(self.panel, "close")), "close")
        self.assertTrue(calls_stop(function_body(self.tab, "closeUpload")), "closeUpload")
        leave = function_body(self.tab, "leaveTab")
        self.assertTrue(calls_stop(leave), "leaveTab")
        self.assertRegex(leave, r"node\s*===\s*null")
        # leaveTab 은 탭 맨 바깥 요소의 ref 라서 탭이 사라질 때 불린다
        self.assertRegex(self.tab, r"return\s*\(\s*<div ref=\{leaveTab\}>")

    def test_escape_goes_through_close(self):
        self.assertIn("showModal()", self.panel)
        self.assertIn("onCancel={onCancel}", self.panel)
        self.assertIn("close()", function_body(self.panel, "onCancel"))

    def test_start_only_from_the_camera_button_handler(self):
        starts = [m.start() for m in re.finditer(r"camera\.start\(", self.panel)]
        self.assertEqual(len(starts), 1)
        self.assertIn("camera.start(", function_body(self.panel, "openCamera"))
        self.assertNotIn("camera.start(", self.tab)

    def test_camera_unavailable_note_is_linked(self):
        # 카메라를 켤 수 없으면 잠긴 카메라 버튼 옆에 upload.camera_unavailable 을 보이고 aria-describedby 로 잇는다
        slot = function_body(self.panel, "Slot")
        self.assertIn('t("upload.camera_unavailable")', slot)
        self.assertRegex(slot, r"aria-describedby=\{\s*cameraBroken\s*\?\s*noteId")
        self.assertRegex(slot, r"id=\{noteId\}")
        self.assertIn("setCameraBroken(true)", function_body(self.panel, "openCamera"))

    def test_no_effect_hooks(self):
        for name in CHANGED:
            with self.subTest(name=name):
                self.assertIsNone(EFFECT.search((SRC_DIR / name).read_text(encoding="utf-8")))


class PhotoStaysLocalTest(unittest.TestCase):
    def test_no_browser_storage(self):
        for name in CHANGED:
            with self.subTest(name=name):
                self.assertIsNone(STORAGE.search(src(name)), name)

    def test_photo_goes_only_to_photo_check(self):
        # 패널과 카메라 모듈은 직접 보내지 않는다
        for name in ("UploadPanel.jsx", "camera.js"):
            self.assertIsNone(NETWORK.search(src(name)), name)
        self.assertIn('from "./api.js"', src("UploadPanel.jsx"))
        api = src("api.js")
        body = function_body(api, "photoCheck")
        self.assertIn('"/api/sim/photo-check?view="', body)
        self.assertEqual(len(re.findall(r"\bfetch\s*\(", body)), 1)
        self.assertRegex(body, r"body:\s*blob")
        self.assertIn("PHOTO_MAX_BYTES", body)
        # 다른 곳에서는 blob 을 본문으로 보내지 않는다
        rest = api.replace(body, "")
        self.assertNotRegex(rest, r"body:\s*blob")

    def test_photo_is_dropped_on_close(self):
        panel = src("UploadPanel.jsx")
        self.assertIn("setPhotos({})", function_body(panel, "close"))


class TextTest(unittest.TestCase):
    def test_no_hangul_outside_comments(self):
        for name in CHANGED:
            for n, line in enumerate(src(name).splitlines(), 1):
                with self.subTest(name=name, line=n):
                    self.assertIsNone(HANGUL.search(line), "%s:%d has Hangul" % (name, n))

    def test_used_keys_exist(self):
        strings = json.loads(STRINGS_PATH.read_text(encoding="utf-8"))
        used = set()
        for name in ("UploadPanel.jsx", "FacePicker.jsx"):
            used |= set(re.findall(r'"((?:upload|error)\.[\w.]*\w)"', src(name)))
        self.assertIn("upload.badge", used)
        for key in sorted(used):
            for lang in ("ko", "en"):
                with self.subTest(key=key, lang=lang):
                    self.assertIn(key, strings[lang])


if __name__ == "__main__":
    unittest.main()

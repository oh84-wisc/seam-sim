"""T7 테스트 (AC-13, 이야기 47-50): POST /api/sim/photo-check (업로드 자리, ADR 0017).

- 얼굴 하나, 정면 -> ok true + 설정의 minutes. 측면 장면도 같다.
- 얼굴 없음, 여러 얼굴, 정면 아님, 측면 아님, 방향 틀림 -> 각자의 upload.retake.<코드> 키.
- PNG/JPEG 가 아닌 본문, 깨진 그림, 압축 폭탄 -> 400. 10 MB 를 넘는 본문 -> 413 (적힌 길이만 보고 바로 거절).
- 로그인 없음 -> 401, 안전 경로 -> 403.
- 부를 때마다 데이터 루트의 파일 목록(경로, 크기)이 그대로이고 계정 DB 는 바이트까지 같다.
- 모델 API 클라이언트(Anthropic, OpenAI)는 만들어지지도 불리지도 않는다 (부르면 오류가 나게 바꿔 둔다).
- 로그에 그림 바이트나 base64 가 남지 않는다.

모든 그림은 가상(FICTIONAL) 합성 그림이고, 검출기는 가짜다 (모델을 읽지 않는다). 실제 사진은 쓰지 않는다.
"""
import base64
import inspect
import io
import json
import logging
import shutil
import socket
import struct
import unittest
import zlib
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

import agent_support as A
from sim_support import FICTIONAL, make_temp_root, remove_temp_root, synthetic_image

from agent import paths as agent_paths
from simulator import backend, commands, config, face_input, fixture, registry

TEMPS = []
BASE = {}
STRINGS = config.load_strings()
MINUTES = 12
PATH = "/api/sim/photo-check"
FIVE_REASONS = ("no_face", "multiple_faces", "not_frontal", "not_profile", "wrong_direction")


def setUpModule():
    t = make_temp_root("sim-t7-")
    TEMPS.append(t)
    info = fixture.build(t / "full", "full")
    cdir = Path(info["config_dir"])
    vcs = config.load_visible_changes(config.config_path("visible_changes", cdir))
    front = fixture.fixture_landmarks(vcs)
    profile = fixture.fixture_profile_landmarks(vcs)
    mirrored = profile.copy()
    mirrored[:, 0] = fixture.SIZE - mirrored[:, 0]     # 좌우를 뒤집은 측면 (코가 왼쪽을 향함)
    BASE.update(info=info, front=front, profile=profile, mirrored=mirrored,
                settings=config.load_settings(config.config_path("settings", cdir)))


def tearDownModule():
    for t in TEMPS:
        remove_temp_root(t)


def png_bytes(img=None, **save):
    buf = io.BytesIO()
    Image.fromarray(img if img is not None else synthetic_image(640, 480, seed=7)).save(buf, format="PNG", **save)
    return buf.getvalue()


def jpeg_bytes(img=None):
    buf = io.BytesIO()
    Image.fromarray(img if img is not None else synthetic_image(640, 480, seed=8)).save(buf, format="JPEG",
                                                                                       quality=85)
    return buf.getvalue()


def other_format_bytes(fmt):
    buf = io.BytesIO()
    Image.fromarray(synthetic_image(64, 64, seed=9)).save(buf, format=fmt)
    return buf.getvalue()


def bomb_png(width, height):
    """머리말에만 거대한 크기를 적은 아주 작은 PNG (압축 폭탄 흉내, 가상)."""
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    # 첫 몇 줄분의 0 만 압축해 넣는다 (나머지는 풀면 엄청난 크기가 된다)
    idat = zlib.compress(b"\x00" * (1 + 3 * min(width, 4096)) * 4, 9)
    return face_input.PNG_MAGIC + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


class FakeDetector:
    """가짜 검출기: 테스트가 정한 랜드마크 목록을 돌려주고, 불린 횟수를 센다."""

    def __init__(self):
        self.faces = []
        self.calls = 0
        self.error = None

    def __call__(self, img):
        self.calls += 1
        assert img.shape == (BASE["settings"]["face_input_size"],) * 2 + (3,)
        if self.error is not None:
            raise self.error
        return [f.copy() for f in self.faces]


def _boom(*a, **k):
    raise AssertionError("a model API client was built or called")


def snapshot(root):
    """데이터 루트의 모든 파일 (상대 경로 -> 크기)."""
    root = Path(root)
    return {str(p.relative_to(root)): p.stat().st_size for p in sorted(root.rglob("*")) if p.is_file()}


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines = []

    def emit(self, record):
        try:
            self.lines.append(record.getMessage())
        except Exception:  # noqa: BLE001
            self.lines.append(str(record.msg))


# ---------------- face_input.check_photo_bytes (메모리 안 검사) ----------------
class CheckPhotoBytesTest(unittest.TestCase):
    def setUp(self):
        self.det = FakeDetector()
        self.s = BASE["settings"]

    def check(self, faces, view, data=None):
        self.det.faces = faces
        return face_input.check_photo_bytes(data if data is not None else png_bytes(), view, self.det, self.s)

    def test_codes(self):
        b = BASE
        self.assertEqual(self.check([b["front"]], "front"), face_input.OK)
        self.assertEqual(self.check([b["profile"]], "profile"), face_input.OK)
        self.assertEqual(self.check([], "front"), face_input.NO_FACE)
        self.assertEqual(self.check([b["front"], b["front"]], "profile"), face_input.MULTIPLE_FACES)
        self.assertEqual(self.check([b["profile"]], "front"), face_input.NOT_FRONTAL)
        self.assertEqual(self.check([b["front"]], "profile"), face_input.NOT_PROFILE)
        self.assertEqual(self.check([b["mirrored"]], "profile"), face_input.WRONG_DIRECTION)

    def test_skips_registry_and_writes_nothing(self):
        # 등록부를 보지 않는다 (해시를 재면 실패하게 한다), 파일을 쓰지 않는다
        with mock.patch.object(registry, "sha256_of_file", side_effect=AssertionError("registry used")), \
                mock.patch.object(face_input, "_atomic_write_bytes", side_effect=AssertionError("wrote")), \
                mock.patch.object(face_input.paths, "face_input_dir", side_effect=AssertionError("dir")):
            self.assertEqual(self.check([BASE["front"]], "front", jpeg_bytes()), face_input.OK)

    def test_never_not_registered(self):
        self.assertNotIn(face_input.NOT_REGISTERED, face_input.PHOTO_REASONS)
        self.assertEqual(set(face_input.PHOTO_REASONS), set(FIVE_REASONS))

    def test_format_errors(self):
        for data in (b"", b"hello", other_format_bytes("GIF"), other_format_bytes("BMP"),
                     face_input.PNG_MAGIC + b"garbage" * 10, png_bytes()[:60]):
            with self.assertRaises(face_input.PhotoFormatError):
                self.check([BASE["front"]], "front", data)
        self.assertEqual(self.det.calls, 0)

    def test_bomb_refused_before_decoding(self):
        for w, h in ((100_000, 100_000), (8000, 8000), (20_000, 3000)):
            with self.assertRaises(face_input.PhotoFormatError):
                self.check([BASE["front"]], "front", bomb_png(w, h))
        self.assertEqual(self.det.calls, 0)

    def test_unknown_view(self):
        with self.assertRaises(ValueError):
            self.check([BASE["front"]], "side")


# ---------------- 경로 (진짜 uvicorn 서버) ----------------
class RouteTest(unittest.TestCase):
    minutes = MINUTES

    def setUp(self):
        t = make_temp_root("sim-t7-copy-")
        TEMPS.append(t)
        self.root = t / "full"
        shutil.copytree(BASE["info"]["root"], self.root)
        self.cdir = self.root / "config"
        p = self.cdir / "simulator_config.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["real_run_minutes"] = self.minutes
        p.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        self.det = FakeDetector()
        # 모델 API 클라이언트: 만들거나 부르면 바로 실패한다
        # 문자열 대상으로 바꾼다 (이 파일에 import 문을 두지 않는다: 그 SDK 는 정해진 한 파일만 import 한다)
        for target in (mock.patch("anthropic.Anthropic", side_effect=_boom),
                       mock.patch("anthropic.AsyncAnthropic", side_effect=_boom),
                       mock.patch("openai.OpenAI", side_effect=_boom),
                       mock.patch("openai.AsyncOpenAI", side_effect=_boom)):
            target.start()
            self.addCleanup(target.stop)
        self.srv = A.Server(str(self.root), config_dir=str(self.cdir),
                            registry_path=str(self.root / registry.REGISTRY_FILE), detector=self.det)
        self.addCleanup(self.srv.close)
        self.c = self.srv.signed_in_client()
        self.db = agent_paths.accounts_db_path(self.root)
        self.assertTrue(self.db.is_file())
        # 로그 잡기 (모든 로거)
        self.cap = _Capture()
        logging.getLogger().addHandler(self.cap)
        self.addCleanup(logging.getLogger().removeHandler, self.cap)
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "fastapi", "starlette"):
            lg = logging.getLogger(name)
            lg.addHandler(self.cap)
            self.addCleanup(lg.removeHandler, self.cap)
        self.sent = []

    def post(self, data, view="front", client=None, faces=None, headers=None):
        """한 번 부르고, 데이터 루트 파일 목록과 계정 DB 바이트가 그대로인지 본다. -> (상태, JSON)."""
        if faces is not None:
            self.det.faces = faces
        before, db_before = snapshot(self.root), self.db.read_bytes()
        q = "?view=%s" % view if view is not None else ""
        h = {"Content-Type": "application/octet-stream"}
        h.update(headers or {})
        st, _, body = (client or self.c).req(PATH + q, method="POST", raw=data, headers=h)
        self.assertEqual(snapshot(self.root), before, "the data root changed")
        self.assertEqual(self.db.read_bytes(), db_before, "the accounts database changed")
        self.sent.append(data)
        return st, json.loads(body.decode("utf-8"))

    def tearDown(self):
        # 로그에 그림 바이트나 base64 가 없다
        text = "\n".join(self.cap.lines)
        for data in self.sent:
            if len(data) >= 32:
                self.assertNotIn(base64.b64encode(data[:48]).decode("ascii")[:40], text)
                self.assertNotIn(repr(data[:24])[2:-1], text)
        self.assertNotIn("iVBORw0KGgo", text)     # PNG 의 base64 시작
        self.assertNotIn("/9j/", text)            # JPEG 의 base64 시작
        self.assertNotIn("\\x89PNG", text)

    # ---- 통과 ----
    def test_front_pass_with_minutes(self):
        st, d = self.post(png_bytes(), faces=[BASE["front"]])
        self.assertEqual(st, 200, d)
        self.assertEqual(d, {"ok": True, "reason_key": "upload.pass", "minutes": MINUTES})
        self.assertIn("{minutes}", STRINGS["ko"]["upload.pass"])
        self.assertEqual(self.det.calls, 1)

    def test_profile_pass_and_jpeg(self):
        st, d = self.post(jpeg_bytes(), view="profile", faces=[BASE["profile"]])
        self.assertEqual((st, d["ok"], d["reason_key"], d["minutes"]), (200, True, "upload.pass", MINUTES))

    # ---- 다시 찍기 안내 ----
    def test_each_reason_key(self):
        b = BASE
        cases = [("front", [], "no_face"), ("front", [b["front"], b["front"]], "multiple_faces"),
                 ("front", [b["profile"]], "not_frontal"), ("profile", [b["front"]], "not_profile"),
                 ("profile", [b["mirrored"]], "wrong_direction"), ("profile", [], "no_face")]
        for view, faces, code in cases:
            st, d = self.post(png_bytes(), view=view, faces=faces)
            self.assertEqual(st, 200, (view, code, d))
            self.assertEqual(d["ok"], False, code)
            self.assertEqual(d["reason_key"], "upload.retake." + code)
            self.assertEqual(d["minutes"], MINUTES)
            # 키는 strings.json 의 두 언어에 있다
            for lang in ("ko", "en"):
                self.assertIn(d["reason_key"], STRINGS[lang])

    # ---- 형식, 크기 ----
    def test_non_png_jpeg_refused(self):
        for data in (b"plain text, not an image", other_format_bytes("GIF"), other_format_bytes("BMP"),
                     other_format_bytes("TIFF"), face_input.PNG_MAGIC + b"broken" * 20, jpeg_bytes()[:50], b""):
            st, d = self.post(data, faces=[BASE["front"]])
            self.assertEqual((st, d), (400, {"error": "error.E_BAD_REQUEST"}), data[:12])
        self.assertEqual(self.det.calls, 0)

    def test_decompression_bomb_refused(self):
        data = bomb_png(100_000, 100_000)
        self.assertLess(len(data), 2000)
        st, d = self.post(data, faces=[BASE["front"]])
        self.assertEqual((st, d), (400, {"error": "error.E_BAD_REQUEST"}))
        self.assertEqual(self.det.calls, 0)

    def test_over_10mb_refused_from_declared_length_without_reading(self):
        # 길이만 50 MB 라고 적고 본문은 거의 보내지 않는다: 서버가 본문을 기다리지 않고 바로 413 을 준다
        cookie = self.c.cookie_header()
        s = socket.create_connection(("127.0.0.1", self.srv.port), timeout=10)
        try:
            s.sendall(("POST %s?view=front HTTP/1.1\r\nHost: 127.0.0.1\r\nCookie: %s\r\n"
                       "Content-Type: image/png\r\nContent-Length: %d\r\n\r\n" % (PATH, cookie, 50_000_000)
                       ).encode("ascii") + face_input.PNG_MAGIC)
            resp = b""
            while b"\r\n\r\n" not in resp or not resp.rstrip().endswith(b"}"):
                chunk = s.recv(4096)
                if not chunk:
                    break
                resp += chunk
        finally:
            s.close()
        self.assertTrue(resp.startswith(b"HTTP/1.1 413"), resp[:80])
        self.assertIn(b'"error.E_BAD_REQUEST"', resp)
        self.assertEqual(self.det.calls, 0)

    def test_over_10mb_chunked_refused(self):
        # 길이를 적지 않은(chunked) 본문도 10 MB 를 넘으면 413
        cookie = self.c.cookie_header()
        before = snapshot(self.root)
        resp = b""
        s = socket.create_connection(("127.0.0.1", self.srv.port), timeout=20)
        try:
            s.sendall(("POST %s?view=front HTTP/1.1\r\nHost: 127.0.0.1\r\nCookie: %s\r\n"
                       "Content-Type: image/png\r\nTransfer-Encoding: chunked\r\n\r\n" % (PATH, cookie)
                       ).encode("ascii"))
            piece = face_input.PNG_MAGIC + b"\x00" * (1024 * 1024 - 8)
            for _ in range(11):
                s.sendall(b"%x\r\n" % len(piece) + piece + b"\r\n")
            s.sendall(b"0\r\n\r\n")
            resp = b""
            while not resp.rstrip().endswith(b"}"):
                chunk = s.recv(4096)
                if not chunk:
                    break
                resp += chunk
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            s.close()
        self.assertTrue(resp.startswith(b"HTTP/1.1 413"), resp[:80])
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(self.det.calls, 0)

    def test_exactly_at_limit_is_read(self):
        # 10 MB 딱 맞는 본문은 크기로는 거절하지 않는다 (그림이 아니라서 400)
        st, d = self.post(face_input.PNG_MAGIC + b"\x00" * (backend.PHOTO_MAX_BYTES - 8))
        self.assertEqual((st, d), (400, {"error": "error.E_BAD_REQUEST"}))

    def test_bad_or_missing_view(self):
        for view in (None, "", "side", "FRONT"):
            st, d = self.post(png_bytes(), view=view, faces=[BASE["front"]])
            self.assertEqual((st, d), (400, {"error": "error.E_BAD_REQUEST"}), view)
        self.assertEqual(self.det.calls, 0)

    def test_get_not_allowed(self):
        st, _, _ = self.c.req(PATH + "?view=front")
        self.assertEqual(st, 405)

    # ---- 접근 ----
    def test_not_signed_in(self):
        # 로그인 검사(LoginRequired)는 본문을 읽지 않고 답하므로 작은 본문을 쓴다
        small = png_bytes(synthetic_image(32, 32, seed=3))
        st, d = self.post(small, client=self.srv.client(), faces=[BASE["front"]])
        self.assertEqual((st, d), (401, {"error": "error.E_LOGIN_REQUIRED"}))
        self.assertEqual(self.det.calls, 0)

    def test_safety_path(self):
        self.srv.ctx.sessions.get(self.c.cookies[A.agent_routes.COOKIE_NAME]).safety = True
        st, d = self.post(png_bytes(), faces=[BASE["front"]])
        self.assertEqual((st, d), (403, {"error": "error.E_SAFETY_PATH"}))
        self.assertEqual(self.det.calls, 0)

    # ---- 검출기 ----
    def test_detector_failure_is_503_without_details(self):
        self.det.error = RuntimeError("fictional detector failure")
        st, d = self.post(png_bytes(), faces=[BASE["front"]])
        self.assertEqual((st, d), (503, {"error": "error.E_WORKER_UNAVAILABLE"}))
        self.assertNotIn("fictional detector failure", "\n".join(self.cap.lines))

    def test_no_detector_is_503(self):
        self.srv.ctx.photo_detector = None
        st, d = self.post(png_bytes(), faces=[BASE["front"]])
        self.assertEqual((st, d), (503, {"error": "error.E_WORKER_UNAVAILABLE"}))


class RouteMinutesNullTest(RouteTest):
    """real_run_minutes 가 아직 null 이면 minutes 는 None (같은 경로 테스트를 모두 다시 돈다)."""
    minutes = None

    def test_front_pass_with_minutes(self):
        st, d = self.post(png_bytes(), faces=[BASE["front"]])
        self.assertEqual((st, d), (200, {"ok": True, "reason_key": "upload.pass", "minutes": None}))

    def test_profile_pass_and_jpeg(self):
        pass

    def test_each_reason_key(self):
        st, d = self.post(png_bytes(), faces=[])
        self.assertEqual((st, d), (200, {"ok": False, "reason_key": "upload.retake.no_face", "minutes": None}))


# ---------------- 소스 검사 ----------------
class SourceTest(unittest.TestCase):
    def route_source(self):
        src = Path(inspect.getsourcefile(backend)).read_text(encoding="utf-8")
        start = src.index("async def read_photo_body")
        end = src.index("# ---------- 채팅 에이전트 경로")
        return src[start:end]

    def test_route_logs_and_writes_nothing(self):
        body = self.route_source()
        for bad in ("log", "print(", "open(", "write", "save", "base64", "b64", "accounts(", "requests",
                    "anthropic", "openai", "model_client", "image_client"):
            self.assertNotIn(bad, body, bad)

    def test_check_photo_bytes_signature(self):
        self.assertEqual(list(inspect.signature(face_input.check_photo_bytes).parameters),
                         ["data", "view", "detector", "config"])


# ---------------- serve: 빌더가 꺼져 있어도 검출기를 넘긴다 ----------------
class ServeDetectorTest(unittest.TestCase):
    def test_lazy_detector_builds_on_first_call_only(self):
        made = []

        def fake(img):
            made.append(img.shape)
            return []
        args = mock.Mock(data_root=str(BASE["info"]["root"]), config_dir=str(BASE["info"]["config_dir"]))
        with mock.patch.object(face_input, "make_mediapipe_detector",
                               side_effect=AssertionError("mediapipe must not load")):
            d = commands._lazy_photo_detector(args, {"detector": fake})
            self.assertEqual(made, [])
            self.assertEqual(d(np.zeros((8, 8, 3), np.uint8)), [])
            self.assertEqual(d(np.zeros((8, 8, 3), np.uint8)), [])
        self.assertEqual(made, [(8, 8, 3), (8, 8, 3)])

    def test_fictional_marker(self):
        self.assertIn("FICTIONAL", FICTIONAL)


if __name__ == "__main__":
    unittest.main()

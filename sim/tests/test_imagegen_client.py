"""이미지 클라이언트, 이미지 사용량 기록과 USD 20 상한, 가짜 전송 테스트 (얼굴 빌더 T2).

- 기록 합이 상한 이상이면 generate/edit 모두 ImageBudgetReached 이고 전송은 요청을 하나도 받지 않는다.
  깨진 기록 줄도 거절한다 (AC-8 이미지 쪽).
- 가짜 호출마다 사용량 한 줄 (time, kind, 토큰, usd). usd 는 설정 요금으로 계산한다.
- 가짜 전송이 받은 요청에는 설정의 model, quality medium, size 1024x1024 가 있고, edit 요청에는 PNG 가 있다.
- 비밀 지키기: 가짜 키를 품은 예외가 나도 str(오류), __cause__/__context__, 기록 줄에 키나 원래 예외가 없다.
- 기록 파일 경로는 git 이 무시한다. openai 는 sim/imagegen/client.py 에서만 import 한다.
네트워크도, 실제 API 키도, 실제 .env 도 쓰지 않는다. 키와 이미지는 가짜(FICTIONAL) 값이다.
"""
import ast
import copy
import json
import re
import subprocess
import sys
import tempfile
import traceback
import unittest
from pathlib import Path
from unittest import mock

import sim_support as S  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

import httpx2

from imagegen import client as ic
from imagegen import fake as F
from imagegen import usage as U

SIM = S.SIM_DIR
FAKE_KEY = "sk-proj-FICTIONAL-test-key-0123456789abcdefXYZ"
PROMPT = "FICTIONAL test prompt: a plain grey square"


def config(**changes):
    cfg = copy.deepcopy(ic.load_image_config())
    cfg.update(changes)
    return cfg


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def client(self, script=None, cfg=None):
        t = F.FakeImageTransport(script)
        return ic.ImageClient(t, data_root=self.root, config=cfg or config()), t

    def write_usage(self, usds):
        path = U.usage_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            for usd in usds:
                f.write(json.dumps(U.usage_line("generate", "m", 1, 0, 1, config()["rates_usd_per_million"],
                                                usd=usd)) + "\n")
        return path

    def log_text(self):
        p = U.usage_path(self.root)
        return p.read_text(encoding="utf-8") if p.exists() else ""


class ConfigShape(unittest.TestCase):
    def test_config_values(self):
        cfg = ic.load_image_config()
        self.assertEqual(cfg["quality"], "medium")
        self.assertEqual(cfg["size"], "1024x1024")
        self.assertEqual(cfg["cap_usd"], 20)
        self.assertTrue(cfg["model"].startswith("gpt-image-2.5"))
        for k in ("text_input", "image_input", "output"):
            self.assertGreater(cfg["rates_usd_per_million"][k], 0)
        # 주인이 승인했고, 요금은 OpenAI 페이지와 비교해 일부러 높게 잡았다는 표시가 있다
        self.assertEqual(cfg["status"], "APPROVED")
        self.assertIn("SAFE SIDE", cfg["rates_note"].upper())
        self.assertIn("RE-CHECK", cfg["_note"].upper())

    def test_missing_field_refused(self):
        cfg = config()
        del cfg["size"]
        with self.assertRaises(ic.ImageConfigError):
            ic.ImageClient(F.FakeImageTransport(), config=cfg)


class Budget(Base):
    """AC-8 (이미지 쪽): 상한 도달이나 깨진 기록이면 전송을 부르지 않는다."""

    def test_at_cap_refuses_generate_and_edit(self):
        self.write_usage([10.0, 10.0])   # 합이 정확히 20 = 상한
        c, t = self.client()
        with self.assertRaises(U.ImageBudgetReached) as e1:
            c.generate(PROMPT)
        with self.assertRaises(ic.ImageBudgetReached) as e2:
            c.edit(PROMPT, F.fake_png())
        self.assertEqual(t.calls, [])
        self.assertEqual(e1.exception.reason, "cap_reached")
        self.assertEqual(e2.exception.spent_usd, 20.0)
        self.assertEqual(e2.exception.cap_usd, 20.0)

    def test_over_cap_refuses(self):
        self.write_usage([25.0])
        c, t = self.client()
        with self.assertRaises(U.ImageBudgetReached):
            c.generate(PROMPT)
        self.assertEqual(t.calls, [])

    def test_just_under_cap_still_calls(self):
        self.write_usage([19.99])
        c, t = self.client()
        c.generate(PROMPT)
        self.assertEqual(len(t.calls), 1)

    def test_broken_line_refuses(self):
        for bad in ("not json at all\n", json.dumps({"usd": "1.0"}) + "\n", json.dumps({"usd": -1}) + "\n",
                    json.dumps([1, 2]) + "\n"):
            with self.subTest(bad=bad):
                path = self.write_usage([0.1])
                with open(path, "a", encoding="utf-8") as f:
                    f.write(bad)
                c, t = self.client()
                with self.assertRaises(U.ImageBudgetReached) as e:
                    c.generate(PROMPT)
                with self.assertRaises(U.ImageBudgetReached):
                    c.edit(PROMPT, F.fake_png())
                self.assertEqual(e.exception.reason, "usage_log_unreadable")
                self.assertIsNone(e.exception.__cause__)
                self.assertEqual(t.calls, [])

    def test_lower_cap_from_config(self):
        self.write_usage([1.0])
        c, t = self.client(cfg=config(cap_usd=1))
        with self.assertRaises(U.ImageBudgetReached):
            c.generate(PROMPT)
        self.assertEqual(t.calls, [])


class UsageLines(Base):
    def test_one_line_per_call_with_rates(self):
        cfg = config()
        rates = cfg["rates_usd_per_million"]
        c, t = self.client()
        r1 = c.generate(PROMPT)
        r2 = c.edit(PROMPT, r1.png)
        lines = U.read_usage(self.root)
        self.assertEqual(len(lines), 2)
        self.assertEqual([l["kind"] for l in lines], ["generate", "edit"])
        for line, kind in zip(lines, ("generate", "edit")):
            self.assertEqual(set(line), set(U.LINE_FIELDS))
            u = F.FAKE_USAGE[kind]
            self.assertEqual((line["input_text"], line["input_image"], line["output"]),
                             (u["text"], u["image"], u["output"]))
            want = (u["text"] * rates["text_input"] + u["image"] * rates["image_input"]
                    + u["output"] * rates["output"]) / 1e6
            self.assertAlmostEqual(line["usd"], want, places=12)
            self.assertGreater(line["usd"], 0)
            self.assertEqual(line["model"], cfg["model"])
            self.assertIsNone(line["error"])
            self.assertRegex(line["time"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")
        # 돌려준 결과의 usage 는 기록한 줄과 같다
        self.assertEqual(r1.usage, lines[0])
        self.assertEqual(r2.usage, lines[1])
        self.assertAlmostEqual(c.spent_usd(), lines[0]["usd"] + lines[1]["usd"], places=9)

    def test_result_is_png(self):
        png = F.fake_png(color=(1, 2, 3))
        c, _ = self.client([png])
        r = c.generate(PROMPT)
        self.assertEqual(r.png, png)
        self.assertTrue(r.png.startswith(ic.PNG_SIGNATURE))

    def test_no_image_still_logged(self):
        c, _ = self.client([F.empty_response(text_tokens=40)])
        with self.assertRaises(ic.ImageError) as e:
            c.generate(PROMPT)
        self.assertEqual(e.exception.kind, "no_image")
        lines = U.read_usage(self.root)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["error"], "no_image")
        self.assertEqual(lines[0]["input_text"], 40)

    def test_failed_call_logs_zero_line(self):
        c, _ = self.client([F.api_error(), F.timeout_error()])
        with self.assertRaises(ic.ImageError) as e1:
            c.generate(PROMPT)
        with self.assertRaises(ic.ImageError) as e2:
            c.edit(PROMPT, F.fake_png())
        self.assertEqual((e1.exception.kind, e2.exception.kind), ("api_error", "timeout"))
        self.assertEqual(e1.exception.status_code, 500)
        self.assertEqual(e1.exception.request_id, "req_fake_1")
        lines = U.read_usage(self.root)
        self.assertEqual([(l["kind"], l["error"], l["usd"]) for l in lines],
                         [("generate", "api_error", 0.0), ("edit", "timeout", 0.0)])

    def test_missing_input_details_priced_as_image(self):
        resp = F.fake_response(text_tokens=10, image_tokens=0, output_tokens=5)
        resp.usage.input_tokens_details = None
        c, _ = self.client([resp])
        line = c.generate(PROMPT).usage
        self.assertEqual((line["input_text"], line["input_image"], line["output"]), (0, 10, 5))

    def test_bad_inputs_refused_before_call(self):
        c, t = self.client()
        for bad in ("", "   ", None, 3):
            with self.assertRaises(ValueError):
                c.generate(bad)
        for bad in (b"not a png", "x", None):
            with self.assertRaises(ValueError):
                c.edit(PROMPT, bad)
        self.assertEqual(t.calls, [])
        self.assertEqual(self.log_text(), "")


class Requests(Base):
    def test_requests_carry_config(self):
        cfg = config()
        c, t = self.client()
        front = c.generate(PROMPT).png
        c.edit("FICTIONAL profile prompt", front)
        (k1, g), (k2, e) = t.calls
        self.assertEqual((k1, k2), ("generate", "edit"))
        for req in (g, e):
            self.assertEqual(req["model"], cfg["model"])
            self.assertEqual(req["quality"], "medium")
            self.assertEqual(req["size"], "1024x1024")
            self.assertEqual(req["n"], 1)
            self.assertEqual(req["timeout"], cfg["request_timeout_s"])
        self.assertEqual(g["prompt"], PROMPT)
        self.assertNotIn("image", g)
        self.assertEqual(e["image"], front)
        self.assertTrue(e["image"].startswith(ic.PNG_SIGNATURE))
        # 승인된 프롬프트와 이미지 말고는 보내지 않는다 (사용자 정보, 계정 id 칸이 없다)
        allowed = {"model", "prompt", "quality", "size", "output_format", "n", "timeout", "image"}
        self.assertLessEqual(set(g) | set(e), allowed)
        self.assertNotIn("user", g)
        self.assertNotIn("safety_identifier", e)

    def test_fake_is_test_double_and_scripted(self):
        self.assertTrue(F.IS_TEST_DOUBLE)
        t = F.FakeImageTransport([None])
        t.generate(model="m", prompt="p")
        with self.assertRaises(F.FakeScriptExhausted):
            t.generate(model="m", prompt="p")
        self.assertEqual(len(t.requests), 2)

    def test_callable_script_item(self):
        seen = []

        def item(kind, request):
            seen.append((kind, request["prompt"]))
            return F.fake_png(color=(9, 9, 9))

        c, _ = self.client([item])
        c.generate(PROMPT)
        self.assertEqual(seen, [("generate", PROMPT)])


class _KeyCarryingError(Exception):
    """키를 문장과 request 비슷한 속성에 품은 예외 (가짜)."""

    def __init__(self):
        super().__init__("401 Unauthorized: bad key %s" % FAKE_KEY)
        self.request = {"headers": {"Authorization": "Bearer %s" % FAKE_KEY}}
        self.body = {"error": {"message": "Incorrect API key provided: %s" % FAKE_KEY}}


class NoSecretLeak(Base):
    def assert_clean(self, err, original_type):
        texts = [str(err), repr(err), "".join(traceback.format_exception(err)), self.log_text(),
                 json.dumps(vars(err), default=str)]
        for text in texts:
            self.assertNotIn(FAKE_KEY, text)
            self.assertNotIn(original_type.__name__ + ":", text)
        self.assertIsNone(err.__cause__)
        self.assertIsNone(err.__context__)
        self.assertTrue(err.__suppress_context__ or err.__context__ is None)

    def test_generic_exception_from_fake(self):
        c, _ = self.client([_KeyCarryingError()])
        with self.assertRaises(ic.ImageError) as e:
            c.generate(PROMPT)
        self.assertEqual(str(e.exception), "image call failed: api_error")
        self.assertEqual(e.exception.error_type, "_KeyCarryingError")
        self.assertEqual(len(U.read_usage(self.root)), 1)
        self.assert_clean(e.exception, _KeyCarryingError)

    def test_generic_exception_on_edit(self):
        c, _ = self.client([_KeyCarryingError()])
        with self.assertRaises(ic.ImageError) as e:
            c.edit(PROMPT, F.fake_png())
        self.assert_clean(e.exception, _KeyCarryingError)

    def test_real_transport_converts_sdk_error(self):
        """진짜 전송의 변환 경로: openai SDK 예외(요청 헤더에 가짜 키)를 중립 예외로 바꾼다. 네트워크 없음."""
        def raising(**_request):
            # RealTransport._call 이 이미 openai 를 import 했으므로 sys.modules 에서 꺼낸다 (클라이언트는 만들지 않는다)
            openai = sys.modules["openai"]
            req = httpx2.Request("POST", "https://api.openai.com/v1/images/generations",
                                 headers={"Authorization": "Bearer %s" % FAKE_KEY})
            resp = httpx2.Response(401, request=req, headers={"x-request-id": "req_fake_401"})
            raise openai.AuthenticationError("Incorrect API key provided: %s" % FAKE_KEY, response=resp,
                                             body={"type": "invalid_request_error", "message": FAKE_KEY})

        class _Images:
            generate = staticmethod(raising)
            edit = staticmethod(raising)

        class _StubSdkClient:
            images = _Images()

        transport = ic.RealTransport(_StubSdkClient())
        self.assertNotIn(FAKE_KEY, repr(transport))
        c = ic.ImageClient(transport, data_root=self.root, config=config())
        for call in (lambda: c.generate(PROMPT), lambda: c.edit(PROMPT, F.fake_png())):
            with self.assertRaises(ic.ImageError) as e:
                call()
            err = e.exception
            self.assertEqual(err.kind, "api_error")
            self.assertEqual(err.status_code, 401)
            self.assertEqual(err.request_id, "req_fake_401")
            self.assertEqual(err.error_type, "invalid_request_error")
            self.assert_clean(err, sys.modules["openai"].AuthenticationError)

    def test_real_transport_needs_key(self):
        for bad in (None, "", "   "):
            with self.assertRaises(ValueError):
                ic.real_transport(bad)

    def test_read_api_key_from_env_file(self):
        env = self.root / "fake.env"
        env.write_text("# FICTIONAL\nANTHROPIC_API_KEY=other\nexport OPENAI_API_KEY=\"%s\"\n" % FAKE_KEY,
                       encoding="utf-8")
        self.assertEqual(ic.read_api_key(env), FAKE_KEY)
        self.assertIsNone(ic.read_api_key(self.root / "missing.env"))


class UnreadableOrUnwritableLog(Base):
    """읽을 수 없거나 붙일 수 없는 기록도 상한 도달로 거절한다. 전송은 부르지 않는다 (돈 드는 호출이 기록 없이 나가지 않게)."""

    def assert_refused(self, c, t):
        for call in (lambda: c.generate(PROMPT), lambda: c.edit(PROMPT, F.fake_png())):
            with self.assertRaises(U.ImageBudgetReached) as e:
                call()
            self.assertEqual(e.exception.reason, "usage_log_unreadable")
            self.assertIsNone(e.exception.__cause__)
            self.assertIsNone(e.exception.__context__)
        self.assertEqual(t.calls, [])

    def test_directory_in_place_of_file(self):
        U.usage_path(self.root).mkdir(parents=True)
        c, t = self.client()
        self.assert_refused(c, t)

    def test_invalid_utf8(self):
        path = U.usage_path(self.root)
        path.parent.mkdir(parents=True)
        path.write_bytes(b'{"usd": 0.1}\n\xff\xfe\xfd\n')
        c, t = self.client()
        self.assert_refused(c, t)

    def test_permission_error_on_read(self):
        self.write_usage([0.1])
        c, t = self.client()
        with mock.patch("imagegen.usage.open", side_effect=PermissionError("FICTIONAL denied"), create=True):
            self.assert_refused(c, t)

    def test_cannot_create_folder(self):
        # <root>/builder 자리에 보통 파일이 있어서 폴더를 만들 수 없다
        (self.root / "builder").write_text("FICTIONAL not a folder", encoding="utf-8")
        c, t = self.client()
        self.assert_refused(c, t)

    def test_cannot_append(self):
        # 읽기는 되지만 append 로 열 수 없는 경우
        self.write_usage([0.1])
        real_open = open

        def fake_open(file, mode="r", *args, **kwargs):
            if "a" in mode:
                raise PermissionError("FICTIONAL read-only")
            return real_open(file, mode, *args, **kwargs)

        c, t = self.client()
        with mock.patch("imagegen.usage.open", side_effect=fake_open, create=True):
            self.assert_refused(c, t)

    def test_readable_log_still_works(self):
        # 정상 기록에서는 미리 열어 보는 것이 줄을 더하지 않는다
        self.write_usage([0.1])
        c, t = self.client()
        c.generate(PROMPT)
        self.assertEqual(len(t.calls), 1)
        self.assertEqual(len(U.read_usage(self.root)), 2)


class ConfigNumbers(unittest.TestCase):
    def test_bad_cap_refused(self):
        for bad in (0, -1, float("nan"), float("inf"), True, "20", None):
            with self.subTest(cap=bad):
                with self.assertRaises(ic.ImageConfigError):
                    ic.ImageClient(F.FakeImageTransport(), config=config(cap_usd=bad))

    def test_bad_rates_refused(self):
        for key in ("text_input", "image_input", "output"):
            for bad in (-0.1, float("nan"), float("inf"), True, "5", None):
                with self.subTest(rate=key, value=bad):
                    cfg = config()
                    cfg["rates_usd_per_million"][key] = bad
                    with self.assertRaises(ic.ImageConfigError):
                        ic.ImageClient(F.FakeImageTransport(), config=cfg)

    def test_zero_rate_and_float_cap_allowed(self):
        cfg = config(cap_usd=20.5)
        cfg["rates_usd_per_million"]["text_input"] = 0
        ic.ImageClient(F.FakeImageTransport(), config=cfg)

    def test_load_rejects_bad_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "image_config.json"
            path.write_text(json.dumps(config(cap_usd=0)), encoding="utf-8")
            with self.assertRaises(ic.ImageConfigError):
                ic.load_image_config(path)

    def test_real_transport_from_config_checks_retries_and_key(self):
        # 네트워크도 openai 클라이언트도 만들지 않는다: 둘 다 그 전에 거절된다
        for bad in (-1, 1.5, True, "2"):
            with self.assertRaises(ic.ImageConfigError):
                ic.real_transport_from_config("FICTIONAL", config(max_retries=bad))
        with self.assertRaises(ValueError):
            ic.real_transport_from_config("", config(max_retries=1))


class Static(unittest.TestCase):
    def test_usage_file_is_git_ignored(self):
        path = U.usage_path()
        rel = path.relative_to(S.REPO_ROOT).as_posix()
        self.assertEqual(rel, "sim/data/builder/image_usage.jsonl")
        r = subprocess.run(["git", "check-ignore", "-q", rel], cwd=S.REPO_ROOT)
        self.assertEqual(r.returncode, 0, "%s is not git-ignored" % rel)

    def test_only_client_imports_openai(self):
        skip = {SIM / "data", SIM / "models"}
        found = []
        for p in sorted(SIM.rglob("*.py")):
            if any(s in p.parents for s in skip) or "__pycache__" in p.parts:
                continue
            mods = set()
            for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    mods |= {a.name for a in node.names}
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    mods.add(node.module)
            if any(m == "openai" or m.startswith("openai.") for m in mods):
                found.append(p.relative_to(SIM).as_posix())
            if re.search(r"import_module\(\s*['\"]openai", p.read_text(encoding="utf-8")):
                found.append(p.relative_to(SIM).as_posix() + " (dynamic)")
        self.assertEqual(found, ["imagegen/client.py"])

    def test_fake_path_never_imports_openai(self):
        """가짜 전송으로 generate/edit 를 해도 openai 모듈이 올라오지 않는다 (새 프로세스에서 확인)."""
        code = (
            "import sys, tempfile\n"
            "sys.path.insert(0, %r)\n"
            "from imagegen import client as ic, fake as F\n"
            "with tempfile.TemporaryDirectory() as d:\n"
            "    c = ic.ImageClient(F.FakeImageTransport(), data_root=d)\n"
            "    r = c.generate('FICTIONAL prompt')\n"
            "    c.edit('FICTIONAL prompt', r.png)\n"
            "print('openai' in sys.modules)\n" % str(SIM))
        r = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertEqual(r.stdout.strip(), "False")


if __name__ == "__main__":
    unittest.main()

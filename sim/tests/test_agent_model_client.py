"""모델 클라이언트, 사용량 기록과 상한, 추적 기록, 가짜 전송 테스트 (T2).

- 호출마다 사용량 한 줄, 토큰 칸 전부, 설정 요금으로 계산한 usd. 캐시 토큰은 입력 요금 (AC-C24 일부).
- 기록 합이 정확히 상한이면 다음 create() 는 BudgetReached 이고 전송은 요청을 하나도 받지 않는다 (AC-C24 일부).
- API 오류, refusal 정지 이유, 시간 초과는 각각 맞는 종류의 ModelError 이고, 어떤 문장에도 키가 없다 (AC-C11 일부).
- 알려진 키 값과 비밀번호로 쓴 추적 줄에는 둘 다 없다 (AC-C25 일부).
- 정적 검사: sim/ 안에서 anthropic 을 import 하는 것은 sim/agent/model_client.py 뿐이고,
  sim/simulator/backend.py 는 여전히 HTTP 클라이언트를 import 하지 않는다.
네트워크도, 실제 API 키도, 실제 .env 도 쓰지 않는다. 키와 비밀번호는 가짜(FICTIONAL) 값이다.
"""
import ast
import copy
import json
import re
import tempfile
import traceback
import unittest
from pathlib import Path

import sim_support as S  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

import httpx2

from agent import fake_client as F
from agent import model_client as mc
from agent import paths as agent_paths
from agent import settings
from agent import trace as T
from agent import usage as U

SIM = S.SIM_DIR
FAKE_KEY = "sk-ant-api03-FICTIONAL-test-key-0123456789abcdefXYZ"
FAKE_PASSWORD = "fictional-pass-9876"
MSGS = [{"role": "user", "content": "쌍꺼풀 수술 붓기는 얼마나 가나요? (가상 질문)"}]


def config(**changes):
    cfg = copy.deepcopy(settings.load_agent_config())
    cfg.update(changes)
    return cfg


def usage_lines(root):
    p = agent_paths.usage_log_path(root)
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def write_usage(root, usd_values):
    for v in usd_values:
        U.append_usage(root, U.usage_line("agent_turn", "claude-haiku-5-5", 0, 0, 0, 0, {"input": 0, "output": 0},
                                          usd=v))


class TempRoot(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def client(self, script=(), cfg=None, **kw):
        t = F.FakeTransport(script, **kw)
        return t, mc.ModelClient(t, self.root, cfg or config())


class UsageLog(TempRoot):
    def test_one_line_per_call_with_all_fields_at_configured_rates(self):
        cfg = config(rates_usd_per_million={"input": 2.0, "output": 7.0})
        t, c = self.client([F.text_response("답 (가상)", usage=F.usage(1000, 200, cache_read=5000, cache_write=3000)),
                            F.json_response({"class": "none"}, usage=F.usage(50, 10))], cfg)
        c.create("agent_turn", messages=MSGS)
        lines = usage_lines(self.root)
        self.assertEqual(len(lines), 1)
        ln = lines[0]
        self.assertEqual(set(ln), set(U.LINE_FIELDS))
        self.assertEqual((ln["call_type"], ln["model"]), ("agent_turn", "claude-haiku-5-5"))
        self.assertEqual((ln["input"], ln["cache_read"], ln["cache_write"], ln["output"]), (1000, 5000, 3000, 200))
        self.assertAlmostEqual(ln["usd"], (1000 + 5000 + 3000) * 2.0 / 1e6 + 200 * 7.0 / 1e6, places=12)
        self.assertRegex(ln["time"], r"^\d{4}-\d{2}-\d{2}T")
        c.create("safety_check", messages=MSGS)
        lines = usage_lines(self.root)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[1]["call_type"], "safety_check")
        self.assertAlmostEqual(lines[1]["usd"], 50 * 2.0 / 1e6 + 10 * 7.0 / 1e6, places=12)
        self.assertAlmostEqual(c.spent_usd(), lines[0]["usd"] + lines[1]["usd"], places=9)

    def test_cache_tokens_priced_at_input_rate(self):
        t, c = self.client([F.text_response("a", usage=F.usage(9000, 100)),
                            F.text_response("b", usage=F.usage(1000, 100, cache_read=6000, cache_write=2000))])
        c.create("agent_turn", messages=MSGS)
        c.create("agent_turn", messages=MSGS)
        a, b = usage_lines(self.root)
        self.assertAlmostEqual(a["usd"], b["usd"], places=12)
        # 기본 설정 요금: 입력 0.10, 출력 0.50 (백만 토큰당)
        self.assertAlmostEqual(b["usd"], 9000 * 0.10 / 1e6 + 100 * 0.50 / 1e6, places=12)

    def test_missing_cache_fields_count_as_zero(self):
        u = F.usage(10, 5)
        u.cache_read_input_tokens = None
        u.cache_creation_input_tokens = None
        t, c = self.client([F.text_response("a", usage=u)])
        c.create("agent_turn", messages=MSGS)
        ln = usage_lines(self.root)[0]
        self.assertEqual((ln["cache_read"], ln["cache_write"]), (0, 0))

    def test_count_tokens_logged_free(self):
        t, c = self.client([F.token_count(4321)])
        r = c.count_tokens(messages=MSGS, system="sources")
        self.assertEqual(r.input_tokens, 4321)
        ln = usage_lines(self.root)[0]
        self.assertEqual((ln["call_type"], ln["input"], ln["output"], ln["usd"]), ("count_tokens", 4321, 0, 0.0))
        self.assertEqual(t.calls[0][0], "count_tokens")
        self.assertNotIn("max_tokens", t.requests[0])

    def test_missing_log_is_zero(self):
        self.assertEqual(U.total_usd(self.root), 0)
        self.assertEqual(U.read_usage(self.root), [])


class Budget(TempRoot):
    def test_exactly_at_cap_refuses_without_calling(self):
        write_usage(self.root, [10.0, 10.0, 10.0])   # 합 = 30 = cap_usd
        before = usage_lines(self.root)
        t, c = self.client([F.text_response("x")])
        with self.assertRaises(mc.BudgetReached) as cm:
            c.create("agent_turn", messages=MSGS)
        self.assertEqual(cm.exception.error_key, "error.E_BUDGET_REACHED")
        self.assertEqual(cm.exception.reason, "cap_reached")
        self.assertEqual(t.requests, [])
        self.assertEqual(usage_lines(self.root), before)
        with self.assertRaises(mc.BudgetReached):
            c.count_tokens(messages=MSGS)
        self.assertEqual(t.requests, [])

    def test_many_small_lines_summing_to_cap_refuse(self):
        # 0.1 을 300 번 더하면 부동소수로는 29.999999... 가 된다; 반올림으로 상한에 닿아야 한다
        write_usage(self.root, [0.1] * 300)
        t, c = self.client([F.text_response("x")], config(cap_usd=30))
        with self.assertRaises(mc.BudgetReached):
            c.create("agent_turn", messages=MSGS)
        self.assertEqual(t.requests, [])

    def test_above_cap_refuses_and_below_cap_calls(self):
        write_usage(self.root, [29.99])
        t, c = self.client([F.text_response("x")])
        c.create("agent_turn", messages=MSGS)
        self.assertEqual(len(t.requests), 1)
        write_usage(self.root, [5.0])
        with self.assertRaises(mc.BudgetReached):
            c.create("agent_turn", messages=MSGS)
        self.assertEqual(len(t.requests), 1)

    def test_corrupt_log_fails_closed(self):
        p = agent_paths.usage_log_path(self.root)
        p.parent.mkdir(parents=True)
        p.write_text('{"usd": 1.0}\nnot json\n', encoding="utf-8")
        with self.assertRaises(U.UsageLogError):
            U.total_usd(self.root)
        t, c = self.client([F.text_response("x")])
        with self.assertRaises(mc.BudgetReached) as cm:
            c.create("agent_turn", messages=MSGS)
        self.assertEqual(cm.exception.reason, "usage_log_unreadable")
        self.assertEqual(t.requests, [])


class RequestDefaults(TempRoot):
    def test_defaults_from_config(self):
        t, c = self.client([F.json_response({"class": "none"}), F.text_response("x")])
        fmt = {"type": "json_schema", "schema": {"type": "object"}}
        req = {"messages": MSGS, "output_config": {"format": fmt}}
        keep = copy.deepcopy(req)
        c.create("safety_check", **req)
        self.assertEqual(req, keep)   # 호출한 쪽의 dict 는 그대로
        r0 = t.requests[0]
        self.assertEqual(r0["model"], "claude-haiku-5-5")
        self.assertEqual(r0["timeout"], 60)
        self.assertEqual(r0["max_tokens"], 200)
        self.assertEqual(r0["output_config"], {"format": fmt, "effort": "low"})
        c.create("agent_turn", messages=MSGS, max_tokens=999)
        r1 = t.requests[1]
        self.assertEqual(r1["max_tokens"], 999)
        self.assertNotIn("output_config", r1)   # agent_turn 의 effort 는 null = 모델 기본값

    def test_other_model_and_unknown_call_type_refused(self):
        t, c = self.client([F.text_response("x")])
        with self.assertRaises(ValueError):
            c.create("agent_turn", model="claude-opus-5-5", messages=MSGS)
        with self.assertRaises(ValueError):
            c.create("chitchat", messages=MSGS)
        with self.assertRaises(ValueError):
            c.create("count_tokens", messages=MSGS)
        self.assertEqual(t.requests, [])
        self.assertEqual(usage_lines(self.root), [])


class Errors(TempRoot):
    def assert_no_key(self, exc):
        texts = [str(exc), repr(exc), "".join(traceback.format_exception(exc))] + [str(a) for a in exc.args]
        for s in texts:
            self.assertNotIn(FAKE_KEY, s)
        self.assertIsNone(exc.__cause__)
        self.assertIsNone(exc.__context__)

    def test_fake_api_error_refusal_timeout(self):
        t, c = self.client([F.api_error(529, "overloaded_error"), F.refusal_response(category="bio"),
                            F.timeout_error()])
        expect = [("api_error", "error.E_MODEL_API"), ("refusal", "error.E_MODEL_REFUSAL"),
                  ("timeout", "error.E_MODEL_TIMEOUT")]
        for kind, key in expect:
            with self.assertRaises(mc.ModelError) as cm:
                c.create("agent_turn", messages=MSGS)
            self.assertEqual((cm.exception.kind, cm.exception.error_key), (kind, key))
            self.assertEqual(str(cm.exception), "model call failed: %s" % kind)
            self.assert_no_key(cm.exception)
        self.assertEqual(len(t.requests), 3)
        # 거절 응답은 토큰을 썼으므로 기록된다; 오류와 시간 초과는 응답이 없으므로 기록되지 않는다
        self.assertEqual([ln["call_type"] for ln in usage_lines(self.root)], ["agent_turn"])

    def _sdk_errors(self):
        A = mc.anthropic
        req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages", headers={"x-api-key": FAKE_KEY})
        body = {"type": "error", "error": {"type": "api_error", "message": "bad key " + FAKE_KEY}}
        resp = httpx2.Response(500, request=req, json=body, headers={"request-id": "req_fictional"})
        return [
            (A.InternalServerError("boom " + FAKE_KEY, response=resp, body=body), "api_error"),
            (A.APITimeoutError(request=req), "timeout"),
            (A.APIConnectionError(message="conn " + FAKE_KEY, request=req), "api_error"),
        ]

    def test_real_transport_maps_sdk_errors_without_key(self):
        for exc, kind in self._sdk_errors():
            class Msgs:
                def create(self, **kw):
                    raise exc

                def count_tokens(self, **kw):
                    raise exc

            class Client:
                messages = Msgs()

            c = mc.ModelClient(mc.RealTransport(Client()), self.root, config())
            for call in (lambda: c.create("agent_turn", messages=MSGS), lambda: c.count_tokens(messages=MSGS)):
                with self.assertRaises(mc.ModelError) as cm:
                    call()
                self.assertEqual(cm.exception.kind, kind)
                self.assert_no_key(cm.exception)
        self.assertEqual(usage_lines(self.root), [])

    def test_raw_sdk_errors_from_any_transport_also_mapped(self):
        for exc, kind in self._sdk_errors():
            t, c = self.client([exc])
            with self.assertRaises(mc.ModelError) as cm:
                c.create("agent_turn", messages=MSGS)
            self.assertEqual(cm.exception.kind, kind)
            self.assert_no_key(cm.exception)

    def test_programming_errors_are_not_hidden(self):
        t, c = self.client([lambda req: 1 / 0])
        with self.assertRaises(ZeroDivisionError):
            c.create("agent_turn", messages=MSGS)


class KeyHandling(TempRoot):
    def test_read_api_key_from_given_file_only(self):
        env = self.root / "test.env"
        self.assertIsNone(mc.read_api_key(env))   # 파일 없음
        env.write_text("# 가상 키 (FICTIONAL)\nOTHER=1\nexport ANTHROPIC_API_KEY=\"%s\"\n" % FAKE_KEY, encoding="utf-8")
        self.assertEqual(mc.read_api_key(env), FAKE_KEY)
        env.write_text("ANTHROPIC_API_KEY=%s\n" % FAKE_KEY, encoding="utf-8")
        self.assertEqual(mc.read_api_key(env), FAKE_KEY)
        env.write_text("ANTHROPIC_API_KEY=\n", encoding="utf-8")
        self.assertIsNone(mc.read_api_key(env))

    def test_real_transport_builds_without_network_and_hides_key(self):
        t = mc.real_transport(FAKE_KEY)   # 클라이언트만 만든다 (요청은 보내지 않는다)
        self.assertIsInstance(t, mc.RealTransport)
        self.assertNotIn(FAKE_KEY, repr(t))
        self.assertEqual(t._client.max_retries, 2)   # SDK 기본 재시도 그대로
        with self.assertRaises(ValueError):
            mc.real_transport("  ")


class Trace(TempRoot):
    def test_trace_line_has_fields_and_no_secrets(self):
        sid = T.new_session_id()
        self.assertRegex(sid, r"^[0-9a-f]{32}$")
        rec = T.trace_record(
            sid, "제 비밀번호는 %s 이에요 (가상)" % FAKE_PASSWORD, "answer", safety_class="none",
            tool_calls=[{"name": "suggest_handoff", "input": {"reason": "key " + FAKE_KEY}}],
            citations=[{"source_id": "kdca-filler", "passage_hash": T.passage_hash("가상 구절")}],
            citation_check={"flagged": [], "note": FAKE_PASSWORD},
            duration_s=1.25, password=FAKE_PASSWORD, api_key=FAKE_KEY, case_id="c01")
        out = T.write_trace(self.root, rec, secrets=(FAKE_KEY, FAKE_PASSWORD))
        text = agent_paths.trace_log_path(self.root).read_text(encoding="utf-8")
        self.assertNotIn(FAKE_KEY, text)
        self.assertNotIn(FAKE_PASSWORD, text)
        lines = text.splitlines()
        self.assertEqual(len(lines), 1)
        d = json.loads(lines[0])
        self.assertEqual(d, out)
        for k in T.TRACE_FIELDS + ("time",):
            self.assertIn(k, d)
        self.assertEqual((d["route"], d["safety_class"], d["tool_call_count"], d["case_id"]),
                         ("answer", "none", 1, "c01"))
        self.assertEqual(d["message"], T.REMOVED)
        self.assertNotIn("password", d)
        self.assertNotIn("api_key", d)
        self.assertEqual(d["citations"][0]["source_id"], "kdca-filler")
        self.assertRegex(d["citations"][0]["passage_hash"], r"^[0-9a-f]{64}$")
        # 두 번째 턴은 두 번째 줄
        T.write_trace(self.root, T.trace_record(sid, "다음 질문 (가상)", "idk"), secrets=(FAKE_KEY,))
        self.assertEqual(len(agent_paths.trace_log_path(self.root).read_text(encoding="utf-8").splitlines()), 2)

    def test_trace_validation(self):
        good = T.trace_record(T.new_session_id(), "가상", "answer")
        for bad in ({"route": "chitchat"}, {"safety_class": "worried"}, {"tool_call_count": -1},
                    {"citations": [{"source_id": "x"}]}, {"session_id": ""}):
            rec = dict(good, **bad)
            with self.assertRaises(T.TraceError):
                T.write_trace(self.root, rec)
        rec = dict(good)
        del rec["duration_s"]
        with self.assertRaises(T.TraceError):
            T.write_trace(self.root, rec)
        self.assertFalse(agent_paths.trace_log_path(self.root).exists())
        for label in settings.ROUTE_LABELS:
            T.write_trace(self.root, dict(good, route=label))


class FakeTransportBehaviour(TempRoot):
    def test_records_deep_copies_and_runs_out_clearly(self):
        def answer(req):
            return F.text_response("받은 메시지 %d개" % len(req["messages"]))

        t, c = self.client([answer])
        msgs = copy.deepcopy(MSGS)
        r = c.create("agent_turn", messages=msgs)
        self.assertEqual(r.content[0].text, "받은 메시지 1개")
        msgs.append({"role": "user", "content": "later"})
        self.assertEqual(len(t.requests[0]["messages"]), 1)
        with self.assertRaises(F.FakeScriptExhausted):
            c.create("agent_turn", messages=MSGS)

    def test_response_shapes(self):
        r = F.text_response("일반 문장", F.cited_text("붓기는 보통 ... (가상)", cited="원문 구절", document_index=2,
                                                 document_title="가상 출처", start_char_index=5))
        self.assertEqual((r.stop_reason, [b.type for b in r.content]), ("end_turn", ["text", "text"]))
        self.assertIsNone(r.content[0].citations)
        cit = r.content[1].citations[0]
        self.assertEqual((cit.cited_text, cit.document_index, cit.document_title, cit.start_char_index,
                          cit.end_char_index, cit.type), ("원문 구절", 2, "가상 출처", 5, 10, "char_location"))
        tu = F.tool_use_response("offer_illustration", {"treatment": "double_eyelid"}, id="toolu_1")
        self.assertEqual(tu.stop_reason, "tool_use")
        b = tu.content[0]
        self.assertEqual((b.type, b.id, b.name, b.input), ("tool_use", "toolu_1", "offer_illustration",
                                                           {"treatment": "double_eyelid"}))
        self.assertEqual(json.loads(F.json_response({"class": "none"}).content[0].text), {"class": "none"})
        rf = F.refusal_response(category="bio")
        self.assertEqual((rf.stop_reason, rf.content, rf.stop_details.category), ("refusal", [], "bio"))
        d = tu.model_dump()
        self.assertEqual(d["content"][0], {"type": "tool_use", "id": "toolu_1", "name": "offer_illustration",
                                           "input": {"treatment": "double_eyelid"}})
        self.assertEqual(set(d["usage"]), {"input_tokens", "output_tokens", "cache_read_input_tokens",
                                           "cache_creation_input_tokens"})

    def test_fixed_token_count(self):
        t, c = self.client([], token_count=777)
        self.assertEqual(c.count_tokens(messages=MSGS).input_tokens, 777)
        self.assertEqual(len(t.requests), 1)


def _imports(path):
    mods = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            mods |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            mods.add(node.module)
    return mods


class StaticImports(unittest.TestCase):
    def test_only_model_client_imports_anthropic(self):
        skip = {SIM / "data", SIM / "models"}
        found = []
        for p in sorted(SIM.rglob("*.py")):
            if any(s in p.parents for s in skip) or "__pycache__" in p.parts:
                continue
            if any(m == "anthropic" or m.startswith("anthropic.") for m in _imports(p)):
                found.append(p.relative_to(SIM).as_posix())
            # import 문이 아닌 동적 import 도 막는다
            src = p.read_text(encoding="utf-8")
            if p.name != "test_agent_model_client.py" and re.search(r"import_module\(\s*['\"]anthropic", src):
                found.append(p.relative_to(SIM).as_posix() + " (dynamic)")
        self.assertEqual(found, ["agent/model_client.py"])

    def test_backend_imports_no_http_client(self):
        mods = _imports(SIM / "simulator" / "backend.py")
        for bad in ("anthropic", "requests", "httpx", "httpx2", "urllib", "urllib3", "aiohttp", "http.client",
                    "socket"):
            self.assertFalse(any(m == bad or m.startswith(bad + ".") for m in mods), bad)


if __name__ == "__main__":
    unittest.main()

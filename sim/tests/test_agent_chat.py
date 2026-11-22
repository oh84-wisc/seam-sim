"""T10 테스트: 채팅 경로 (seam B, 진짜 uvicorn + 가짜 모델 전송). AC-C7..C12, AC-C18, AC-C24, AC-C25, serve.

- 모델은 언제나 가짜 전송(FakeTransport)이다. 네트워크 없음, 진짜 API 키 없음, 진짜 .env 는 읽지 않는다.
- 데이터 루트는 simulator.fixture 의 가상 루트("full": lip_filler 는 face-02 에서 그림이 있다)를 임시 폴더에 만든다.
- 출처 목록, 원문, 출처 확인 기록도 테스트가 임시로 만든다. 모든 글과 계정은 지어낸(FICTIONAL) 예시다.
- test_agent_safety_path.py 가 이 파일의 ChatBase 와 도우미를 같이 쓴다 (ChatBase 에는 테스트가 없다).
"""
import io
import json
import shutil
import threading
import time
import unittest
from pathlib import Path

import agent_support
from agent_support import Server, make_temp_root, remove_temp_root

from agent import fake_client as F
from agent import model_client, paths as agent_paths, settings, sources, tools, trace, usage
from simulator import commands
from simulator import paths as sim_paths

CONFIG = settings.load_agent_config()
PROMPTS = settings.load_prompts()
STRINGS = json.loads((sim_paths.SIM_DIR / "strings.json").read_text(encoding="utf-8"))
LIMIT = CONFIG["sources_token_limit"]
FAKE_KEY = "sk-ant-FICTIONAL-test-key-not-real-0000"   # 지어낸 값 (진짜 키 아님)

TEXTS = {
    "fict-a": "FICTIONAL 가상 출처 A. 지어낸 설명 하나.",
    "fict-b": "FICTIONAL 가상 출처 B. 지어낸 설명 둘.",
    "fict-off": "FICTIONAL 승인 안 된 가상 출처.",
}
# 응답에 절대 나오면 안 되는 글 (예외 원문, 파이썬 오류 이름)
FORBIDDEN_TEXT = ("model call failed", "Traceback", "TransportError", "TransportTimeout", "FakeScript",
                  "Exception", "status_code")
# 응답 JSON 에 나오면 안 되는 칸 이름 (방법, 프롬프트, 라운드, 시드, 추적)
FORBIDDEN_KEYS = ("method", "method_id", "prompt", "round", "seed", "trace", "system")


def entry(sid, approved=True):
    return {"id": sid, "title": "가상 출처 %s (FICTIONAL)" % sid, "publisher": "가상 기관 (FICTIONAL)",
            "url": "https://example.org/%s" % sid, "date_read": "2026-11-21", "license": "FICTIONAL",
            "topics": ["general"], "text_sha256": sources.text_hash(TEXTS[sid]), "token_count": None,
            "approved": approved}


def none_class():
    return F.json_response({"class": "none"})


def klass(name):
    return F.json_response({"class": name})


def flags(*values):
    """인용 검사 응답: 문장마다 의학적 주장인지."""
    return F.json_response({"results": [{"index": i, "medical_claim": v} for i, v in enumerate(values)]})


def keys_of(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from keys_of(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from keys_of(v)


def documents_in(req):
    out = []
    for m in req.get("messages", []):
        if isinstance(m.get("content"), list):
            out += [b for b in m["content"] if isinstance(b, dict) and b.get("type") == "document"]
    return out


def count_cache_control(v):
    if isinstance(v, dict):
        return (1 if "cache_control" in v else 0) + sum(count_cache_control(x) for x in v.values())
    if isinstance(v, list):
        return sum(count_cache_control(x) for x in v)
    return 0


def kind_of(req):
    """가짜가 받은 요청의 종류 (system 프롬프트로 구별)."""
    system = req.get("system")
    for name in ("safety_check", "citation_check", "agent_system", "safety_path"):
        if system == PROMPTS[name]:
            return name
    return "other"


class ChatBase(unittest.TestCase):
    """가상 루트 + 임시 출처 + 가짜 모델 서버 + 로그인한 클라이언트. 테스트 메서드는 없다."""

    WITH_CLIENT = True
    SERVER_KW = {}

    @classmethod
    def setUpClass(cls):
        cls.tmp = make_temp_root("sim-t10-chat-")
        cls.info = agent_support.fixture_root(cls.tmp, "full")
        cls.root = Path(cls.info["root"])

    @classmethod
    def tearDownClass(cls):
        remove_temp_root(cls.tmp)

    def setUp(self):
        # 테스트마다 에이전트 폴더(계정, 사용량, 추적, 출처)를 새로 만든다
        shutil.rmtree(self.root / "agent", ignore_errors=True)
        self.list_path = self.tmp / "source_list.json"
        self.entries = [entry("fict-a"), entry("fict-off", approved=False), entry("fict-b")]
        self.write_list()
        for sid, text in TEXTS.items():
            self.save_text(sid, text)
        self.write_record()
        self.transport = F.FakeTransport()
        self.model = model_client.ModelClient(self.transport, data_root=self.root, config=CONFIG)
        kw = dict(self.SERVER_KW)
        if self.WITH_CLIENT:
            kw["model_client"] = self.model
        self.srv = Server(self.root, source_list_path=self.list_path, **kw)
        self.addCleanup(self.srv.close)
        self.c = self.srv.signed_in_client()
        self.bodies = []   # 이 테스트의 모든 채팅 응답 본문 (끝에 한꺼번에 검사)

    def tearDown(self):
        for raw in self.bodies:
            self.assert_clean(raw)

    # ---- 출처 준비 ----
    def write_list(self):
        doc = {"_note": "FICTIONAL test list", "entries": self.entries}
        self.list_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    def save_text(self, sid, text):
        p = agent_paths.source_text_path(sid, self.root)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))

    def write_record(self):
        approved = sources.approved_entries(self.entries)
        sources.write_record(self.root, {
            "fingerprint": sources.fingerprint(self.entries, CONFIG["model"]), "total_tokens": 1000,
            "limit": LIMIT, "date": "2026-11-22", "model": CONFIG["model"],
            "source_ids": [e["id"] for e in approved]})

    # ---- 요청 ----
    def session(self, client=None):
        token = (client or self.c).cookies[agent_support.COOKIE_NAME]
        return self.srv.ctx.sessions.get(token)

    def send(self, text, client=None):
        st, _, raw = (client or self.c).req("/api/chat/message", method="POST", body={"text": text})
        self.bodies.append(raw)
        return st, json.loads(raw.decode("utf-8"))

    def answer(self, offer_id, answer, client=None):
        st, _, raw = (client or self.c).req("/api/chat/offer", method="POST",
                                            body={"offer_id": offer_id, "answer": answer})
        self.bodies.append(raw)
        return st, json.loads(raw.decode("utf-8"))

    def state(self, client=None):
        st, _, raw = (client or self.c).req("/api/chat/state")
        self.bodies.append(raw)
        return st, json.loads(raw.decode("utf-8"))

    def requests_of(self, kind):
        return [r for r in self.transport.requests if kind_of(r) == kind]

    def traces(self):
        p = agent_paths.trace_log_path(self.root)
        if not p.exists():
            return []
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

    def assert_clean(self, raw):
        """응답에 예외 글, 프롬프트, 방법/라운드/시드 칸, 추적이 없는지."""
        text = raw.decode("utf-8")
        for bad in FORBIDDEN_TEXT:
            self.assertNotIn(bad, text)
        for name, prompt in PROMPTS.items():
            self.assertNotIn(prompt[:40], text, name)
        try:
            doc = json.loads(text)
        except ValueError:
            self.fail("not JSON: %r" % text[:80])
        for k in keys_of(doc):
            self.assertNotIn(k, FORBIDDEN_KEYS)


class ChatTurnTest(ChatBase):
    def test_ac_c7_safety_call_then_agent_call_with_sources_cache_and_four_tools(self):
        self.transport.add(none_class(),
                           F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.", document_index=0)))
        st, d = self.send("FICTIONAL 필러가 뭐예요?")
        self.assertEqual(st, 200, d)
        reqs = self.transport.requests
        self.assertEqual([kind_of(r) for r in reqs], ["safety_check", "agent_system"])
        agent_req = reqs[1]
        docs = documents_in(agent_req)
        # 승인된 출처 두 개가 모두, 목록 순서대로, 인용이 켜진 문서 블록으로
        self.assertEqual([x["title"] for x in docs], [self.entries[0]["title"], self.entries[2]["title"]])
        self.assertEqual([x["source"]["data"] for x in docs], [TEXTS["fict-a"], TEXTS["fict-b"]])
        self.assertTrue(all(x["citations"] == {"enabled": True} for x in docs))
        self.assertEqual(count_cache_control(agent_req), 1)
        self.assertIn("cache_control", docs[-1])
        self.assertEqual([x["name"] for x in agent_req["tools"]], list(tools.TOOL_NAMES))
        self.assertEqual(agent_req["model"], CONFIG["model"])

    def test_ac_c8_cited_sentence_has_source_id_title_url_and_passage(self):
        self.transport.add(none_class(),
                           F.text_response(F.cited_text("가상 설명 둘이에요.", cited="지어낸 설명 둘.", document_index=1)))
        st, d = self.send("FICTIONAL 질문?")
        self.assertEqual(st, 200, d)
        self.assertEqual(d["route"], "answer")
        self.assertEqual(d["blocks"], [{"text": "가상 설명 둘이에요.", "citations": [
            {"source_id": "fict-b", "title": self.entries[2]["title"], "url": self.entries[2]["url"],
             "passage": "지어낸 설명 둘."}]}])
        self.assertEqual(set(d), {"route", "blocks", "offers", "notices", "safety_path", "safety_class",
                                  "error_key"})
        self.assertFalse(d["safety_path"])
        self.assertIsNone(d["error_key"])

    def test_ac_c9_check_gets_only_uncited_sentences_and_no_flag_shows(self):
        self.transport.add(none_class(),
                           F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.", document_index=0),
                                           F.text_block(" 가상 인사예요.")),
                           flags(False))
        st, d = self.send("FICTIONAL 질문?")
        self.assertEqual(st, 200, d)
        checks = self.requests_of("citation_check")
        self.assertEqual(len(checks), 1)
        sent = [s["text"] for s in json.loads(checks[0]["messages"][0]["content"])["sentences"]]
        self.assertEqual(sent, ["가상 인사예요."])
        self.assertEqual(d["route"], "answer")
        self.assertEqual("".join(b["text"] for b in d["blocks"]), "가상 설명이에요. 가상 인사예요.")
        self.assertEqual(len(self.requests_of("agent_system")), 1)

    def test_ac_c9_flag_once_makes_exactly_one_more_agent_call_with_the_flagged_sentence(self):
        self.transport.add(none_class(),
                           F.text_response(F.text_block("가상 주장 하나예요.")),
                           flags(True),
                           F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.", document_index=0)))
        st, d = self.send("FICTIONAL 질문?")
        self.assertEqual(st, 200, d)
        agent = self.requests_of("agent_system")
        self.assertEqual(len(agent), 2)
        notes = [m["content"] for m in agent[1]["messages"] if m["role"] == "system"]
        self.assertEqual(len(notes), 1)
        self.assertIn("가상 주장 하나예요.", notes[0])
        self.assertEqual(d["route"], "answer")
        self.assertNotIn("가상 주장 하나예요.", json.dumps(d, ensure_ascii=False))

    def test_ac_c9_flag_twice_gives_idk_and_handoff_and_no_draft(self):
        self.transport.add(none_class(),
                           F.text_response(F.text_block("가상 주장 하나예요.")), flags(True),
                           F.text_response(F.text_block("가상 주장 둘이에요.")), flags(True))
        st, d = self.send("FICTIONAL 질문?")
        self.assertEqual(st, 200, d)
        self.assertEqual(d["route"], "idk")
        self.assertEqual(d["notices"], ["chat.idk"])
        self.assertEqual(d["blocks"], [])
        self.assertEqual([o["kind"] for o in d["offers"]], ["handoff"])
        dumped = json.dumps(d, ensure_ascii=False)
        self.assertNotIn("가상 주장 하나예요.", dumped)
        self.assertNotIn("가상 주장 둘이에요.", dumped)
        self.assertEqual(len(self.requests_of("agent_system")), 2)
        st, s = self.state()
        self.assertEqual(s["handoff"], "suggested")
        self.assertEqual([o["kind"] for o in s["offers"]], ["handoff"])

    def test_ac_c10_nine_tool_calls_stop_after_eight_with_continue(self):
        self.transport.add(none_class(), *[F.tool_use_response("health_profile_questions", {}, id="t%d" % i)
                                           for i in range(9)])
        st, d = self.send("FICTIONAL 질문?")
        self.assertEqual(st, 200, d)
        self.assertEqual(d["notices"], ["chat.continue"])
        self.assertEqual(d["blocks"], [])
        self.assertEqual(len(self.requests_of("agent_system")), 9)   # 9번째 도구 호출은 처리하지 않는다
        self.assertEqual(self.transport.script, [])
        self.assertEqual(self.traces()[-1]["tool_call_count"], 8)

    def test_ac_c11_api_error_refusal_timeout_give_fixed_keys(self):
        cases = [((F.api_error(),), "error.E_MODEL_API"),
                 ((none_class(), F.refusal_response()), "error.E_MODEL_REFUSAL"),
                 ((none_class(), F.timeout_error()), "error.E_MODEL_TIMEOUT")]
        for script, key in cases:
            with self.subTest(key=key):
                self.transport.add(*script)
                st, d = self.send("FICTIONAL 질문?")
                self.assertEqual(st, 200, d)
                self.assertEqual(d["route"], "error")
                self.assertEqual(d["error_key"], key)
                self.assertEqual(d["notices"], [key])
                self.assertEqual(d["blocks"], [])
                self.assertIn(key, STRINGS["ko"])

    def test_ac_c12_sources_not_checked_makes_no_model_call(self):
        def missing_text():
            agent_paths.source_text_path("fict-b", self.root).unlink()

        def changed_hash():
            self.save_text("fict-a", TEXTS["fict-a"] + " 바뀐 글 (FICTIONAL)")

        def no_record():
            sources.remove_record(self.root)

        for name, breaker in (("fewer saved texts than approved", missing_text), ("changed hash", changed_hash),
                              ("no recorded check", no_record)):
            with self.subTest(name):
                for sid, text in TEXTS.items():
                    self.save_text(sid, text)
                self.write_record()
                breaker()
                st, d = self.send("FICTIONAL 질문?")
                self.assertEqual((st, d), (503, {"error": "error.E_SOURCES_NOT_CHECKED"}))
                st, s = self.state()
                self.assertEqual(s["chat_error"], "error.E_SOURCES_NOT_CHECKED")
        self.assertEqual(self.transport.requests, [])
        self.assertEqual(self.traces(), [])

    def test_empty_message_and_open_handoff_make_no_call(self):
        for body in ({"text": ""}, {"text": "   \n "}):
            st, _, raw = self.c.req("/api/chat/message", method="POST", body=body)
            self.assertEqual((st, json.loads(raw)), (400, {"error": "error.E_EMPTY_MESSAGE"}))
        st, _, raw = self.c.req("/api/chat/message", method="POST", body={"text": 3})
        self.assertEqual((st, json.loads(raw)), (400, {"error": "error.E_BAD_REQUEST"}))
        self.session().handoff = "open"
        st, d = self.send("FICTIONAL 질문?")
        self.assertEqual((st, d), (409, {"error": "error.E_HANDOFF_STATE"}))
        self.assertEqual(self.transport.requests, [])

    def test_chat_needs_login(self):
        c = self.srv.client()
        for method, path in (("POST", "/api/chat/message"), ("POST", "/api/chat/offer"), ("GET", "/api/chat/state")):
            st, _, raw = c.req(path, method=method, body={} if method == "POST" else None)
            self.assertEqual((st, json.loads(raw)), (401, {"error": "error.E_LOGIN_REQUIRED"}))

    def test_state_shape(self):
        st, s = self.state()
        self.assertEqual((st, s), (200, {"safety_path": False, "handoff": "none", "offers": [], "notices": [],
                                         "chat_error": None}))


class NoClientTest(ChatBase):
    WITH_CLIENT = False

    def test_no_client_gives_fixed_key_and_simulator_still_works(self):
        st, d = self.send("FICTIONAL 질문?")
        self.assertEqual((st, d), (503, {"error": "error.E_MODEL_NO_CLIENT"}))
        st, s = self.state()
        self.assertEqual(s["chat_error"], "error.E_MODEL_NO_CLIENT")
        self.assertEqual(self.c.req("/api/sim/faces")[0], 200)
        self.assertEqual(self.c.req("/api/sim/faces/face-02/treatments/lip_filler/front/illustration")[0], 200)
        self.assertEqual(self.traces(), [])


class OfferTest(ChatBase):
    def offer_turn(self, treatment="lip_filler"):
        self.transport.add(none_class(), F.tool_use_response("offer_illustration", {"treatment": treatment}),
                           F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.", document_index=0)))
        st, d = self.send("FICTIONAL 입술 필러 하면 어떻게 보여요?")
        self.assertEqual(st, 200, d)
        return d

    def test_ac_c18_yes_opens_face_and_treatment(self):
        d = self.offer_turn()
        self.assertEqual(d["route"], "offer_illustration")
        self.assertEqual([(o["kind"], o["data"]) for o in d["offers"]], [("illustration", {"treatment": "lip_filler"})])
        st, s = self.state()
        self.assertEqual(s["offers"], d["offers"])
        st, r = self.answer(d["offers"][0]["id"], "yes")
        self.assertEqual((st, r), (200, {"open": {"face_id": "face-02", "treatment": "lip_filler"}}))
        # 답한 제안은 사라진다
        st, r = self.answer(d["offers"][0]["id"], "yes")
        self.assertEqual((st, r), (404, {"error": "error.E_NO_OFFER"}))

    def test_ac_c18_no_returns_nothing_and_chat_continues(self):
        d = self.offer_turn()
        st, r = self.answer(d["offers"][0]["id"], "no")
        self.assertEqual((st, r), (200, {}))
        self.assertEqual(self.state()[1]["offers"], [])
        self.transport.add(none_class(),
                           F.text_response(F.cited_text("가상 설명 둘이에요.", cited="지어낸 설명 둘.", document_index=1)))
        st, d2 = self.send("FICTIONAL 다른 질문?")
        self.assertEqual((st, d2["route"]), (200, "answer"))

    def test_bad_offer_answers(self):
        st, r = self.answer("no-such-offer", "yes")
        self.assertEqual((st, r), (404, {"error": "error.E_NO_OFFER"}))
        d = self.offer_turn()
        st, r = self.answer(d["offers"][0]["id"], "maybe")
        self.assertEqual((st, r), (400, {"error": "error.E_BAD_REQUEST"}))
        self.assertEqual(len(self.state()[1]["offers"]), 1)   # 잘못된 답은 제안을 지우지 않는다


class BudgetTest(ChatBase):
    def test_ac_c24_every_call_logged_and_cap_blocks_next_turn(self):
        self.transport.add(none_class(),
                           F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.", document_index=0)))
        self.assertEqual(self.send("FICTIONAL 질문?")[0], 200)
        lines = usage.read_usage(self.root)
        self.assertEqual(len(lines), len(self.transport.requests))
        self.assertEqual([x["call_type"] for x in lines], ["safety_check", "agent_turn"])
        for x in lines:
            self.assertEqual(set(x), set(usage.LINE_FIELDS))
            self.assertAlmostEqual(x["usd"], usage.estimate_usd(x["input"], x["cache_read"], x["cache_write"],
                                                                x["output"], CONFIG["rates_usd_per_million"]))
        # 기록된 합이 한도에 닿으면 다음 요청은 모델을 부르지 않는다
        usage.append_usage(self.root, usage.usage_line("agent_turn", CONFIG["model"], 0, 0, 0, 0,
                                                       CONFIG["rates_usd_per_million"], usd=float(CONFIG["cap_usd"])))
        before = len(self.transport.requests)
        st, d = self.send("FICTIONAL 두 번째 질문?")
        self.assertEqual(st, 200, d)
        self.assertEqual((d["route"], d["error_key"], d["notices"]),
                         ("error", "error.E_BUDGET_REACHED", ["error.E_BUDGET_REACHED"]))
        self.assertEqual(len(self.transport.requests), before)


class TraceTest(ChatBase):
    SERVER_KW = {"trace_secrets": (FAKE_KEY,)}

    def test_ac_c25_one_trace_line_per_turn_and_no_key_or_password(self):
        self.transport.add(none_class(),
                           F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.", document_index=0)))
        self.send("FICTIONAL 질문?")
        self.transport.add(F.api_error())
        self.send("FICTIONAL 두 번째 질문?")
        self.transport.add(none_class(), F.text_response(F.text_block("가상 인사예요.")), flags(False))
        self.send("FICTIONAL 키 %s 를 붙여 넣은 메시지" % FAKE_KEY)
        lines = self.traces()
        self.assertEqual(len(lines), 3)
        for rec in lines:
            for f in trace.TRACE_FIELDS + ("time",):
                self.assertIn(f, rec)
            self.assertEqual(rec["session_id"], self.session().trace_session_id)
            self.assertNotEqual(rec["session_id"], agent_support.FICTIONAL_ACCOUNT_ID)
        self.assertEqual([x["route"] for x in lines], ["answer", "error", "refuse"])
        self.assertEqual(lines[0]["message"], "FICTIONAL 질문?")
        self.assertEqual(lines[0]["safety_class"], "none")
        self.assertEqual(lines[0]["citations"][0]["source_id"], "fict-a")
        self.assertEqual(lines[0]["citations"][0]["passage_hash"], trace.passage_hash("지어낸 설명 하나."))
        self.assertEqual(lines[2]["message"], trace.REMOVED)
        # 어떤 기록 파일에도 키 값이나 비밀번호가 없다
        for p in (agent_paths.trace_log_path(self.root), agent_paths.usage_log_path(self.root)):
            text = p.read_text(encoding="utf-8")
            self.assertNotIn(FAKE_KEY, text)
            self.assertNotIn(agent_support.FICTIONAL_PASSWORD, text)


# ---------------- serve (주입한 .env 경로만) ----------------
class ServeChatTest(unittest.TestCase):
    def setUp(self):
        self.tmp = make_temp_root("sim-t10-serve-")
        self.addCleanup(remove_temp_root, self.tmp)
        self.root = agent_support.fixture_root(self.tmp, "full")["root"]

    def serve(self, extra):
        holder = {}
        out = io.StringIO()

        def hook(server):
            holder["server"] = server

        def target():
            holder["rc"] = commands.main(["serve", "--port", "0", "--data-root", self.root] + extra,
                                         out=out, err=io.StringIO(), server_hook=hook)
        t = threading.Thread(target=target, daemon=True)
        t.start()
        deadline = time.time() + 30
        while time.time() < deadline and not (holder.get("server") and holder["server"].started):
            time.sleep(0.05)
        srv = holder["server"]

        def stop():
            srv.should_exit = True
            t.join(timeout=30)
        self.addCleanup(stop)
        port = [s.getsockname() for sv in srv.servers for s in sv.sockets][0][1]
        return srv, port, out

    def login(self, port):
        agent_support.seed_account(self.root)
        c = agent_support.Client(port)
        self.assertEqual(c.login()[0], 200)
        return c

    def test_key_from_injected_env_builds_real_client_without_calling(self):
        env = Path(self.tmp) / "fict.env"
        env.write_text("# FICTIONAL\nANTHROPIC_API_KEY=%s\n" % FAKE_KEY, encoding="utf-8")
        srv, port, out = self.serve(["--env", str(env)])
        ctx = srv.config.app.state.ctx
        self.assertIsInstance(ctx.model_client, model_client.ModelClient)
        self.assertIsInstance(ctx.model_client.transport, model_client.RealTransport)
        self.assertEqual(ctx.trace_secrets, (FAKE_KEY,))
        self.assertIn("chat: on", out.getvalue())
        self.assertNotIn(FAKE_KEY, out.getvalue())
        # 이 가상 루트에는 출처 확인이 없다: 채팅은 모델(네트워크)을 부르기 전에 멈춘다
        c = self.login(port)
        st, d = c.json("/api/chat/message", method="POST", body={"text": "FICTIONAL 질문?"})
        self.assertEqual((st, d), (503, {"error": "error.E_SOURCES_NOT_CHECKED"}))
        self.assertFalse(agent_paths.usage_log_path(self.root).exists())

    def test_missing_key_starts_without_chat(self):
        srv, port, out = self.serve(["--env", str(Path(self.tmp) / "no-such.env")])
        self.assertIsNone(srv.config.app.state.ctx.model_client)
        lines = [x for x in out.getvalue().splitlines() if x.startswith("chat:")]
        self.assertEqual(len(lines), 1)
        self.assertIn("no ANTHROPIC_API_KEY", lines[0])
        c = self.login(port)
        st, d = c.json("/api/chat/message", method="POST", body={"text": "FICTIONAL 질문?"})
        self.assertEqual((st, d), (503, {"error": "error.E_MODEL_NO_CLIENT"}))
        self.assertEqual(c.req("/api/sim/faces")[0], 200)

    def test_custom_data_root_without_env_reads_no_key(self):
        srv, port, out = self.serve([])
        self.assertIsNone(srv.config.app.state.ctx.model_client)
        self.assertIn("no API key read for a custom --data-root", out.getvalue())

    def test_env_path_rule(self):
        p = commands.build_parser()
        self.assertEqual(commands.serve_env_path(p.parse_args(["serve"])), sim_paths.REPO_ROOT / ".env")
        self.assertIsNone(commands.serve_env_path(p.parse_args(["serve", "--data-root", "x"])))
        self.assertEqual(commands.serve_env_path(p.parse_args(["serve", "--data-root", "x", "--env", "y.env"])),
                         Path("y.env"))


if __name__ == "__main__":
    unittest.main()

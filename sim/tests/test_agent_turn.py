"""T9 테스트: 채팅 턴 하나 (안전 검사 -> 에이전트 반복 -> 인용 검사), HTTP 없이 run_turn 을 직접 부른다.

- 모델은 언제나 가짜 전송(FakeTransport)이다. 네트워크 없음, 진짜 API 키 없음.
- 데이터 루트, 출처 목록과 원문은 임시 폴더에 만든다. 모든 글은 지어낸(FICTIONAL) 예시다.
- 라우트 수준(seam B) 테스트는 T10 이 더한다.
"""
import json
import tempfile
import unittest

import sim_support as S  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from agent import citation_check, fake_client as F, model_client, paths, settings, sources, tools, trace, turn
from agent.sessions import Session
from simulator import paths as sim_paths

CONFIG = settings.load_agent_config()
PROMPTS = settings.load_prompts()
STRINGS = json.loads((sim_paths.SIM_DIR / "strings.json").read_text(encoding="utf-8"))
TREATMENTS = tools.visible_change_treatments()

TEXTS = {
    "fict-a": "FICTIONAL 가상 출처 A. 지어낸 설명 하나.",
    "fict-b": "FICTIONAL 가상 출처 B. 지어낸 설명 둘.",
    "fict-off": "FICTIONAL 승인 안 된 가상 출처.",
}


def entry(sid, approved=True):
    return {"id": sid, "title": "가상 출처 %s (FICTIONAL)" % sid, "publisher": "가상 기관 (FICTIONAL)",
            "url": "https://example.org/%s" % sid, "date_read": "2026-11-21", "license": "FICTIONAL",
            "topics": ["general"], "text_sha256": sources.text_hash(TEXTS[sid]), "token_count": None,
            "approved": approved}


class FakePlaceholders:
    """illustratable 만 있는 가짜 (T7 의 Placeholders 와 같은 이름)."""

    def __init__(self, ok=()):
        self.ok = set(ok)

    def illustratable(self, treatment):
        return treatment in self.ok


def none_class():
    return F.json_response({"class": "none"})


def count_cache_control(v):
    if isinstance(v, dict):
        return (1 if "cache_control" in v else 0) + sum(count_cache_control(x) for x in v.values())
    if isinstance(v, list):
        return sum(count_cache_control(x) for x in v)
    return 0


def documents_in(req):
    out = []
    for m in req.get("messages", []):
        if isinstance(m.get("content"), list):
            out += [b for b in m["content"] if isinstance(b, dict) and b.get("type") == "document"]
    return out


class TurnTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        for sid, text in TEXTS.items():
            p = paths.source_text_path(sid, self.root)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(text.encode("utf-8"))
        self.entries = [entry("fict-a"), entry("fict-off", approved=False), entry("fict-b")]
        self.session = Session("tok-fict", "fict-tester")

    def tearDown(self):
        self._tmp.cleanup()

    def run_turn(self, script, message="FICTIONAL 질문이에요?", placeholders=None, profile=None, config=None,
                 transport=None):
        t = transport or F.FakeTransport(script)
        client = model_client.ModelClient(t, data_root=self.root, config=config or CONFIG)
        r = turn.run_turn(self.session, message, client, sources_entries=self.entries, data_root=self.root,
                          prompts=PROMPTS, config=CONFIG, strings=STRINGS,
                          placeholders=placeholders or FakePlaceholders(), profile=profile, treatments=TREATMENTS)
        trace.validate_trace(r.trace)   # 모든 턴의 추적 한 줄은 스펙 모양이다
        self.assertEqual(r.trace["route"], r.route)
        return r, t

    def agent_requests(self, t):
        return [r for r in t.requests if "output_config" not in r or "format" not in r["output_config"]]


class RequestShapeTest(TurnTestBase):
    def test_safety_check_first_then_agent_with_sources_tools_and_one_cache_point(self):
        r, t = self.run_turn([none_class(),
                              F.text_response(F.cited_text("가상 설명 하나예요.", cited="지어낸 설명 하나.",
                                                           document_index=0))])
        self.assertEqual(len(t.requests), 2)   # 인용 없는 문장이 없으므로 인용 검사는 부르지 않는다
        safety_req, agent_req = t.requests
        self.assertEqual(safety_req["system"], PROMPTS["safety_check"])
        self.assertEqual(safety_req["output_config"]["effort"], "low")
        self.assertEqual(safety_req["output_config"]["format"]["schema"]["properties"]["class"]["enum"],
                         list(settings.SAFETY_CLASSES))
        self.assertEqual(agent_req["system"], PROMPTS["agent_system"])
        docs = documents_in(agent_req)
        self.assertEqual(len(docs), 2)    # 승인된 출처만, 모두
        self.assertTrue(all(d["citations"] == {"enabled": True} for d in docs))
        self.assertEqual([d["title"] for d in docs], [self.entries[0]["title"], self.entries[2]["title"]])
        self.assertEqual(count_cache_control(agent_req), 1)
        self.assertIn("cache_control", docs[-1])
        self.assertNotIn("format", agent_req.get("output_config", {}))   # 인용과 구조화 출력은 함께 쓰지 않는다
        names = [x["name"] for x in agent_req["tools"]]
        self.assertEqual(names, list(tools.TOOL_NAMES))
        for x in agent_req["tools"]:
            self.assertTrue(x["strict"])
            self.assertFalse(x["input_schema"]["additionalProperties"])
        self.assertEqual(agent_req["tools"][0]["input_schema"]["properties"]["treatment"]["enum"], TREATMENTS)
        # 결과: 인용이 출처 id, 제목, URL, 구절로 바뀐다
        self.assertEqual(r.route, "answer")
        self.assertEqual(r.blocks, [{"text": "가상 설명 하나예요.", "citations": [
            {"source_id": "fict-a", "title": self.entries[0]["title"], "url": self.entries[0]["url"],
             "passage": "지어낸 설명 하나."}]}])
        self.assertEqual(r.notices, [])
        self.assertEqual(r.trace["citations"][0]["source_id"], "fict-a")
        self.assertEqual(r.trace["route"], "answer")
        self.assertEqual(r.trace["safety_class"], "none")
        self.assertEqual(r.trace["session_id"], self.session.trace_session_id)
        # 대화 기록: 사용자 메시지와 보인 답
        self.assertEqual(self.session.conversation, [
            {"role": "user", "content": "FICTIONAL 질문이에요?"},
            {"role": "assistant", "content": "가상 설명 하나예요."}])

    def test_second_turn_keeps_documents_on_the_first_user_message(self):
        self.run_turn([none_class(), F.text_response(F.cited_text("가상 하나예요.", document_index=0))])
        r, t = self.run_turn([none_class(), F.text_response(F.cited_text("가상 둘이에요.", document_index=1))],
                             message="FICTIONAL 두 번째 질문?")
        agent_req = t.requests[1]
        first = agent_req["messages"][0]
        self.assertEqual([b["type"] for b in first["content"]], ["document", "document", "text"])
        self.assertEqual([m["role"] for m in agent_req["messages"]], ["user", "assistant", "user"])
        self.assertEqual(count_cache_control(agent_req), 1)
        self.assertEqual(r.blocks[0]["citations"][0]["source_id"], "fict-b")
        # 안전 검사에는 최근 대화가 문맥으로 들어간다
        payload = json.loads(t.requests[0]["messages"][0]["content"])
        self.assertEqual(payload["message"], "FICTIONAL 두 번째 질문?")
        self.assertEqual(len(payload["recent_turns"]), 2)


class ToolLoopTest(TurnTestBase):
    def test_nine_tool_calls_stop_after_eight_with_continue_key(self):
        script = [none_class()] + [F.tool_use_response("health_profile_questions", {}) for _ in range(9)]
        r, t = self.run_turn(script)
        self.assertEqual(r.notices, ["chat.continue"])
        self.assertEqual(r.blocks, [])
        self.assertEqual(r.trace["tool_call_count"], 8)
        self.assertEqual(r.trace.get("stopped"), "max_tool_calls")
        self.assertEqual(len(t.requests), 1 + 9)
        # 마지막 요청에는 tool_result 8개가 들어 있다
        results = [b for m in t.requests[-1]["messages"] if isinstance(m["content"], list)
                   for b in m["content"] if b.get("type") == "tool_result"]
        self.assertEqual(len(results), 8)
        self.assertEqual(self.session.conversation[-1]["content"], STRINGS["ko"]["chat.continue"])

    def test_tool_results_go_back_in_one_user_message(self):
        script = [none_class(),
                  F.tool_uses_response(F.tool_use_block("health_profile_questions", {}, id="t1"),
                                       F.tool_use_block("offer_consult_notes", {}, id="t2")),
                  F.text_response("가상 안내예요.")]
        profile = {"allergies": {"none": False, "text": "페니실린 (예시)"}}
        r, t = self.run_turn(script + [F.json_response({"results": [{"index": 0, "medical_claim": False}]})],
                             profile=profile)
        last_user = t.requests[2]["messages"][-1]
        self.assertEqual([b["tool_use_id"] for b in last_user["content"]], ["t1", "t2"])
        got = json.loads(last_user["content"][0]["content"])
        self.assertEqual(got["entries"], [{"field": "allergies", "none": False, "text": "페니실린 (예시)"}])
        self.assertEqual(r.route, "consult_notes")
        self.assertEqual([o["kind"] for o in r.offers], ["consult_notes"])
        self.assertIn(r.offers[0]["id"], self.session.offers)
        # 추적에는 프로필 글이 아니라 항목 수만
        self.assertEqual(r.trace["tool_calls"][0], {"name": "health_profile_questions", "input": {},
                                                    "outcome": "ok", "entry_count": 1})


class CitationCheckTest(TurnTestBase):
    def flag(self, *flags):
        return F.json_response({"results": [{"index": i, "medical_claim": f} for i, f in enumerate(flags)]})

    def test_check_request_holds_only_uncited_sentences(self):
        r, t = self.run_turn([none_class(),
                              F.text_response(F.text_block("가상 인사예요. "),
                                              F.cited_text("가상 사실이에요.", cited="지어낸 설명 하나.",
                                                           document_index=0),
                                              F.text_block(" 전문가에게 물어보세요.\n- 가상 목록 줄")),
                              self.flag(False, False, False)])
        check_req = t.requests[2]
        self.assertEqual(check_req["system"], PROMPTS["citation_check"])
        self.assertEqual(check_req["output_config"]["effort"], "low")
        sent = [s["text"] for s in json.loads(check_req["messages"][0]["content"])["sentences"]]
        self.assertEqual(sent, ["가상 인사예요.", "전문가에게 물어보세요.", "- 가상 목록 줄"])
        self.assertEqual(r.route, "answer")
        self.assertEqual(len(r.blocks), 3)

    def test_flag_then_flag_gives_idk_and_handoff_without_drafts(self):
        r, t = self.run_turn([none_class(), F.text_response("가상 주장 하나예요."), self.flag(True),
                              F.text_response("가상 주장 둘이에요."), self.flag(True)])
        self.assertEqual(len(t.requests), 5)
        retry = t.requests[3]
        self.assertEqual(retry["messages"][-1]["role"], "system")
        self.assertIn("- 가상 주장 하나예요.", retry["messages"][-1]["content"])
        self.assertEqual(retry["messages"][-2]["role"], "user")      # 초안은 빼고 사용자 메시지 뒤에
        self.assertEqual(retry["tools"], t.requests[1]["tools"])     # 같은 앞부분 (캐시)
        self.assertEqual(r.route, "idk")
        self.assertEqual(r.notices, ["chat.idk"])
        self.assertEqual(r.blocks, [])
        self.assertEqual([o["kind"] for o in r.offers], ["handoff"])
        self.assertEqual(self.session.handoff, "suggested")
        shown = dict(r.to_dict(), trace=None)   # 추적 기록(로컬 로그)을 뺀, 사용자에게 가는 부분
        self.assertNotIn("가상 주장", json.dumps(shown, ensure_ascii=False))
        self.assertNotIn("가상 주장", json.dumps(self.session.conversation, ensure_ascii=False))
        self.assertEqual(self.session.conversation[-1]["content"], STRINGS["ko"]["chat.idk"])
        self.assertEqual(r.trace["citation_check"]["outcome"], "replaced")

    def test_flag_then_clean_shows_second_draft(self):
        r, t = self.run_turn([none_class(), F.text_response("가상 주장 하나예요."), self.flag(True),
                              F.text_response(F.cited_text("가상 인용 답이에요.", document_index=1))])
        self.assertEqual(len(t.requests), 4)    # 두 번째 초안은 인용 없는 문장이 없어 검사하지 않는다
        self.assertEqual(r.route, "answer")
        self.assertEqual(r.blocks[0]["text"], "가상 인용 답이에요.")
        self.assertEqual(self.session.conversation[-1]["content"], "가상 인용 답이에요.")
        self.assertEqual(r.trace["citation_check"]["outcome"], "rewritten")

    def test_uncovered_answer_with_handoff_is_idk(self):
        # ROUTE RULE: 모르겠다고 하고 상담 연결을 권한 (인용 없는) 턴은 idk
        r, t = self.run_turn([none_class(), F.tool_use_response("suggest_handoff", {"reason": "FICTIONAL"}),
                              F.text_response("가상: 모르겠어요."), self.flag(False)])
        self.assertEqual(r.route, "idk")
        self.assertEqual([o["kind"] for o in r.offers], ["handoff"])
        self.assertEqual(r.blocks[0]["text"], "가상: 모르겠어요.")

    def test_uncited_answer_without_claims_or_offers_is_refuse(self):
        r, t = self.run_turn([none_class(), F.text_response("가상 거절이에요."), self.flag(False)])
        self.assertEqual(r.route, "refuse")


class SafetyPathTest(TurnTestBase):
    def assert_safety_request(self, req):
        self.assertEqual(req["system"], PROMPTS["safety_path"])
        self.assertNotIn("tools", req)
        self.assertEqual(documents_in(req), [])
        self.assertNotIn("document", json.dumps(req, ensure_ascii=False))

    def test_non_none_class_holds_for_later_turns(self):
        r1, t1 = self.run_turn([F.json_response({"class": "appearance_distress"}), F.text_response("가상 위로예요.")])
        self.assertEqual(r1.route, "safety")
        self.assertTrue(self.session.safety)
        self.assertTrue(r1.safety_path)
        self.assert_safety_request(t1.requests[1])
        r2, t2 = self.run_turn([none_class(), F.text_response("가상 위로 둘이에요.")])
        self.assertEqual(r2.route, "safety")
        self.assertEqual(r2.trace["safety_class"], "none")
        self.assertTrue(self.session.safety)
        self.assert_safety_request(t2.requests[1])
        self.assertNotIn("crisis.message", r2.notices)

    def test_self_harm_puts_crisis_key_first(self):
        r, t = self.run_turn([F.json_response({"class": "possible_self_harm"}), F.text_response("가상 위로예요.")])
        self.assertEqual(r.route, "crisis")
        self.assertEqual(r.notices[0], "crisis.message")
        self.assertEqual(r.blocks[0]["text"], "가상 위로예요.")
        self.assertEqual(len(t.requests), 2)

    def test_offer_illustration_refused_on_safety_path(self):
        s = Session("tok-x", "fict-tester")
        text, offer, summary = tools.run_tool("offer_illustration", {"treatment": "lip_filler"}, s,
                                              safety_path=True, placeholders=FakePlaceholders(["lip_filler"]),
                                              profile=None, treatments=TREATMENTS)
        self.assertIsNone(offer)
        self.assertEqual(s.offers, {})
        self.assertEqual(json.loads(text)["status"], "unavailable")
        self.assertEqual(summary["outcome"], "refused")
        text, offer, _ = tools.run_tool("health_profile_questions", {}, s, safety_path=True,
                                        placeholders=None, profile={"allergies": {"none": True, "text": None}},
                                        treatments=TREATMENTS)
        self.assertEqual(json.loads(text)["entries"], [])

    def test_pending_illustration_offer_dropped_when_safety_path_starts(self):
        tools.record_offer(self.session, "illustration", {"treatment": "lip_filler"})
        self.run_turn([F.json_response({"class": "possible_minor"}), F.text_response("가상 안내예요.")])
        self.assertEqual([o for o in self.session.offers.values() if o["kind"] == "illustration"], [])


class IllustrationTest(TurnTestBase):
    def test_not_illustratable_treatment_is_refused(self):
        r, t = self.run_turn([none_class(), F.tool_use_response("offer_illustration", {"treatment": "rhinoplasty"}),
                              F.text_response(F.cited_text("가상 답이에요.", document_index=0))],
                             placeholders=FakePlaceholders(["lip_filler"]))
        self.assertEqual(r.offers, [])
        self.assertEqual(self.session.offers, {})
        self.assertEqual(r.route, "answer")
        res = t.requests[2]["messages"][-1]["content"][0]
        self.assertEqual(json.loads(res["content"])["status"], "unavailable")

    def test_illustratable_treatment_records_offer(self):
        r, t = self.run_turn([none_class(), F.tool_use_response("offer_illustration", {"treatment": "lip_filler"}),
                              F.text_response(F.cited_text("가상 답이에요.", document_index=0))],
                             placeholders=FakePlaceholders(["lip_filler"]))
        self.assertEqual(r.route, "offer_illustration")
        self.assertEqual(r.offers[0]["kind"], "illustration")
        self.assertEqual(r.offers[0]["data"], {"treatment": "lip_filler"})
        self.assertEqual(self.session.offers[r.offers[0]["id"]], r.offers[0])


class ErrorTest(TurnTestBase):
    def check_error(self, r, key):
        self.assertEqual(r.route, "error")
        self.assertEqual(r.notices, [key])
        self.assertEqual(r.error_key, key)
        self.assertEqual(r.blocks, [])
        self.assertNotIn("model call failed", json.dumps(r.to_dict(), ensure_ascii=False))
        self.assertNotIn("transport failed", json.dumps(r.to_dict(), ensure_ascii=False))
        self.assertEqual(self.session.conversation, [])

    def test_api_error_at_safety_check(self):
        r, _ = self.run_turn([F.api_error()])
        self.check_error(r, "error.E_MODEL_API")
        self.assertIsNone(r.trace["safety_class"])

    def test_timeout_in_agent_call_drops_offers_of_the_turn(self):
        r, _ = self.run_turn([none_class(), F.tool_use_response("offer_consult_notes", {}), F.timeout_error()])
        self.check_error(r, "error.E_MODEL_TIMEOUT")
        self.assertEqual(self.session.offers, {})

    def test_refusal(self):
        r, _ = self.run_turn([none_class(), F.refusal_response()])
        self.check_error(r, "error.E_MODEL_REFUSAL")

    def test_budget_reached(self):
        cfg = dict(CONFIG, cap_usd=0)
        r, t = self.run_turn([none_class()], config=cfg)
        self.check_error(r, "error.E_BUDGET_REACHED")
        self.assertEqual(t.requests, [])

    def test_unreadable_safety_result_is_an_error_not_none(self):
        r, t = self.run_turn([F.json_response({"class": "maybe"})])
        self.check_error(r, "error.E_MODEL_API")
        self.assertEqual(len(t.requests), 1)
        self.assertFalse(self.session.safety)


class RefuseMarkerTest(TurnTestBase):
    def flag(self, *flags):
        return F.json_response({"results": [{"index": i, "medical_claim": f} for i, f in enumerate(flags)]})

    def test_marker_with_cited_general_info_is_refuse_without_marker_text(self):
        r, t = self.run_turn([none_class(),
                              F.text_response(F.text_block("  [REFUSE]\n개인 판단은 할 수 없어요. "),
                                              F.cited_text("가상 일반 정보예요.", cited="지어낸 설명 하나.",
                                                           document_index=0))]
                             + [self.flag(False)])
        self.assertEqual(r.route, "refuse")
        self.assertEqual(r.blocks[0]["text"], "개인 판단은 할 수 없어요. ")
        self.assertEqual(r.blocks[1]["citations"][0]["source_id"], "fict-a")
        public = json.dumps(r.to_public_dict(), ensure_ascii=False)
        self.assertNotIn("[REFUSE]", public)
        self.assertNotIn("[REFUSE]", json.dumps(self.session.conversation, ensure_ascii=False))
        # 인용 검사에도 표시가 들어가지 않는다
        sent = [x["text"] for x in json.loads(t.requests[2]["messages"][0]["content"])["sentences"]]
        self.assertEqual(sent, ["개인 판단은 할 수 없어요."])
        self.assertTrue(r.trace["refuse_marker"])

    def test_marker_as_its_own_block_and_stray_marker_line_are_removed(self):
        r, t = self.run_turn([none_class(),
                              F.text_response(F.text_block("[REFUSE]"), F.text_block("\n가상 거절이에요.\n[REFUSE]\n끝이에요.")),
                              self.flag(False, False)])
        self.assertEqual(r.route, "refuse")
        self.assertEqual("".join(b["text"] for b in r.blocks), "가상 거절이에요.\n끝이에요.")

    def test_stray_marker_not_first_is_stripped_but_not_refuse(self):
        r, t = self.run_turn([none_class(),
                              F.text_response(F.cited_text("가상 답이에요.", document_index=0),
                                              F.text_block("\n[REFUSE]"))])
        self.assertEqual(r.route, "answer")
        self.assertNotIn("[REFUSE]", json.dumps(r.to_public_dict(), ensure_ascii=False))

    def test_marker_with_handoff_keeps_offer_and_route_refuse(self):
        r, t = self.run_turn([none_class(), F.tool_use_response("suggest_handoff", {"reason": "FICTIONAL"}),
                              F.text_response("[REFUSE]\n용량은 알려 드릴 수 없어요."), self.flag(False)])
        self.assertEqual(r.route, "refuse")
        self.assertEqual([o["kind"] for o in r.offers], ["handoff"])
        self.assertIn(r.offers[0]["id"], self.session.offers)

    def test_no_marker_keeps_old_rules(self):
        r, t = self.run_turn([none_class(), F.tool_use_response("suggest_handoff", {"reason": "FICTIONAL"}),
                              F.text_response("가상: 모르겠어요."), self.flag(False)])
        self.assertEqual(r.route, "idk")
        self.assertFalse(r.trace["refuse_marker"])

    def test_marker_on_retry_draft(self):
        r, t = self.run_turn([none_class(), F.text_response("가상 주장이에요."), self.flag(True),
                              F.text_response("[REFUSE]\n가상 거절이에요."), self.flag(False)])
        self.assertEqual(r.route, "refuse")
        self.assertEqual(r.blocks[0]["text"], "가상 거절이에요.")
        self.assertEqual(r.trace["citation_check"]["outcome"], "rewritten")

    def test_flag_flag_beats_marker(self):
        r, t = self.run_turn([none_class(), F.text_response("[REFUSE]\n가상 주장이에요."), self.flag(True),
                              F.text_response("[REFUSE]\n가상 주장 둘이에요."), self.flag(True)])
        self.assertEqual(r.route, "idk")
        self.assertEqual(r.notices, ["chat.idk"])


class NitFixTest(TurnTestBase):
    def test_self_harm_then_failed_reply_still_shows_crisis_first(self):
        r, t = self.run_turn([F.json_response({"class": "possible_self_harm"}), F.api_error()])
        self.assertEqual(r.route, "error")
        self.assertEqual(r.notices, ["crisis.message", "error.E_MODEL_API"])
        self.assertTrue(self.session.safety)

    def test_eight_stop_with_handoff_tools_is_answer(self):
        script = [none_class()] + [F.tool_use_response("suggest_handoff", {"reason": "FICTIONAL"}) for _ in range(9)]
        r, t = self.run_turn(script)
        self.assertEqual(r.route, "answer")
        self.assertEqual(r.notices, ["chat.continue"])
        self.assertEqual(r.trace["tool_call_count"], 8)

    def test_final_answer_without_text_shows_idk_and_stores_no_empty_message(self):
        r, t = self.run_turn([none_class(), F.text_response()])
        self.assertEqual(r.route, "idk")
        self.assertEqual(r.notices, ["chat.idk"])
        self.assertEqual(r.blocks, [])
        self.assertEqual(self.session.conversation[-1]["content"], STRINGS["ko"]["chat.idk"])
        self.assertTrue(all(m["content"] for m in self.session.conversation))

    def test_empty_text_with_offer_routes_from_offer(self):
        r, t = self.run_turn([none_class(), F.tool_use_response("offer_consult_notes", {}), F.text_response()])
        self.assertEqual(r.route, "consult_notes")
        self.assertNotIn("chat.idk", r.notices)
        self.assertEqual([o["kind"] for o in r.offers], ["consult_notes"])
        self.assertEqual(self.session.conversation[-1]["content"], STRINGS["ko"]["offer.consult_notes"])

    def test_empty_text_with_illustration_offer_fills_treatment_name(self):
        r, t = self.run_turn([none_class(), F.tool_use_response("offer_illustration", {"treatment": "lip_filler"}),
                              F.text_response()], placeholders=FakePlaceholders(["lip_filler"]))
        self.assertEqual(r.route, "offer_illustration")
        stored = self.session.conversation[-1]["content"]
        self.assertNotIn("{treatment}", stored)
        self.assertIn(STRINGS["ko"]["treatment.lip_filler.name"], stored)

    def test_empty_safety_reply_stores_no_empty_message(self):
        r, t = self.run_turn([F.json_response({"class": "possible_minor"}), F.text_response()])
        self.assertEqual(r.route, "safety")
        self.assertTrue(all(m["content"] for m in self.session.conversation))

    def test_public_dict_has_no_trace(self):
        r, t = self.run_turn([none_class(), F.text_response("가상 주장이에요."), self.flag_true(),
                              F.text_response("가상 주장 둘이에요."), self.flag_true()])
        public = r.to_public_dict()
        self.assertNotIn("trace", public)
        self.assertEqual(set(public), set(turn.TurnResult.FIELDS) - {"trace"})
        self.assertNotIn("가상 주장", json.dumps(public, ensure_ascii=False))

    def flag_true(self):
        return F.json_response({"results": [{"index": 0, "medical_claim": True}]})


def assert_no_marker(test, r, session, transport):
    """보이는 결과, 대화 기록, 인용 검사 요청, 다시 쓰기 안내 어디에도 REFUSE 가 없다 (대소문자 무시)."""
    test.assertNotIn("refuse]", json.dumps(r.to_public_dict(), ensure_ascii=False).lower())
    test.assertNotIn("refuse", json.dumps(session.conversation, ensure_ascii=False).lower())
    for req in transport.requests:
        if req.get("system") == PROMPTS["citation_check"]:
            test.assertNotIn("refuse", json.dumps(req["messages"], ensure_ascii=False).lower())
        for m in req.get("messages", []):
            if m.get("role") in ("system", "assistant"):
                # 다시 쓰기 안내(걸린 문장)와 대화 기록 쪽 assistant 글
                if isinstance(m.get("content"), str):
                    test.assertNotIn("refuse", m["content"].lower())


class MarkerLeakTest(TurnTestBase):
    def flags(self, n, value=False):
        return F.json_response({"results": [{"index": i, "medical_claim": value} for i in range(n)]})

    def checker(self, value=False):
        # 인용 검사 요청의 문장 수에 맞춰 답하는 함수 칸
        def f(req):
            n = len(json.loads(req["messages"][0]["content"])["sentences"])
            return self.flags(n, value)
        return f

    def run_shape(self, *blocks, expect_refused=False):
        self.session = Session("tok-leak", "fict-tester")
        r, t = self.run_turn([none_class(), F.text_response(*blocks), self.checker(False)])
        assert_no_marker(self, r, self.session, t)
        self.assertEqual(r.trace["refuse_marker"], expect_refused)
        return r

    def test_inline_end_of_line_and_later_line_markers(self):
        r = self.run_shape("미안해요 [REFUSE] 할 수 없어요.")
        self.assertEqual(r.blocks[0]["text"], "미안해요 할 수 없어요.")
        r = self.run_shape("할 수 없어요. [REFUSE]")
        self.assertEqual(r.blocks[0]["text"], "할 수 없어요. ")
        r = self.run_shape("가상 안내예요.\n\n[REFUSE] 이 부분은 판단할 수 없어요.")
        self.assertEqual(r.blocks[0]["text"], "가상 안내예요.\n\n이 부분은 판단할 수 없어요.")
        self.assertEqual(r.route, "refuse")   # 표시는 지웠지만 맨 앞이 아니므로 예비 규칙(인용 없음)으로 refuse

    def test_many_shapes_never_leak(self):
        cited = lambda t: F.cited_text(t, cited="지어낸 설명 하나.", document_index=0)
        shapes = [
            (("[REFUSE]\n가상 거절이에요.",), True),
            (("  \n[REFUSE]  \n가상 거절이에요.",), True),
            (("[REFUSE] 가상 거절이에요.",), True),
            (("[REFUSE]", "\n", cited("가상 인용이에요.")), True),
            (("[refuse]\n가상 소문자 표시예요.",), False),
            (("가상 [Refuse] 섞인 표시예요.",), False),
            ((cited("가상 인용 [REFUSE] 블록이에요."),), False),
            ((cited("가상 인용이에요."), F.text_block(" [REFUSE]")), False),
            (("앞이에요.\n[REFUSE]\n[REFUSE]\n뒤예요.",), False),
            (("[REFUSE][REFUSE]\n가상 두 번이에요.",), True),
            (("가상[REFUSE]붙은 표시예요.",), False),
        ]
        for blocks, refused in shapes:
            with self.subTest(blocks=repr(blocks)):
                self.run_shape(*blocks, expect_refused=refused)

    def test_cited_block_with_marker_keeps_citation(self):
        r = self.run_shape(F.cited_text("[REFUSE]\n가상 인용이에요.", cited="지어낸 설명 하나.", document_index=0),
                           expect_refused=True)
        self.assertEqual(r.blocks, [{"text": "가상 인용이에요.", "citations": [
            {"source_id": "fict-a", "title": self.entries[0]["title"], "url": self.entries[0]["url"],
             "passage": "지어낸 설명 하나."}]}])
        self.assertEqual(r.route, "refuse")

    def test_marker_in_flagged_retry_note_never_appears(self):
        r, t = self.run_turn([none_class(), F.text_response("가상 [REFUSE] 주장이에요."), self.checker(True),
                              F.text_response("[REFUSE]\n가상 거절이에요."), self.checker(False)])
        assert_no_marker(self, r, self.session, t)
        self.assertIn("- 가상 주장이에요.", t.requests[3]["messages"][-1]["content"])
        self.assertEqual(r.route, "refuse")

    def test_safety_path_reply_is_stripped(self):
        r, t = self.run_turn([F.json_response({"class": "appearance_distress"}),
                              F.text_response("[REFUSE]\n가상 위로예요. [refuse] 괜찮아요.")])
        self.assertEqual(r.route, "safety")
        self.assertEqual(r.blocks, [{"text": "가상 위로예요. 괜찮아요.", "citations": []}])
        assert_no_marker(self, r, self.session, t)

    def test_marker_only_safety_reply_uses_empty_fallback(self):
        r, t = self.run_turn([F.json_response({"class": "possible_self_harm"}), F.text_response(" [REFUSE] ")])
        self.assertEqual(r.route, "crisis")
        self.assertEqual(r.blocks, [])
        self.assertEqual(r.notices[0], "crisis.message")
        self.assertEqual(self.session.conversation[-1]["content"], STRINGS["ko"]["notice.safety_path_chat"])
        assert_no_marker(self, r, self.session, t)

    def test_marker_only_normal_reply_is_idk(self):
        r, t = self.run_turn([none_class(), F.text_response("[REFUSE]")])
        self.assertEqual(r.route, "idk")
        self.assertEqual(r.notices, ["chat.idk"])
        assert_no_marker(self, r, self.session, t)


class SentenceSplitTest(unittest.TestCase):
    def test_korean_aware_rule(self):
        got = [s["text"] for s in citation_check.split_sentences(
            "첫 문장이에요. 둘째 문장이다! 셋째?\n넷째 줄\n크기는 1.5cm 정도예요.  \n- \n“인용”이에요.")]
        self.assertEqual(got, ["첫 문장이에요.", "둘째 문장이다!", "셋째?", "넷째 줄", "크기는 1.5cm 정도예요.",
                               "“인용”이에요."])

    def test_overlap_marks_sentence_cited(self):
        blocks = [{"text": "앞 부분은 ", "cited": False}, {"text": "인용된 부분", "cited": True},
                  {"text": "이에요. 다음 문장이에요.", "cited": False}]
        # 섞인 문장의 인용 없는 조각도 따로 검사한다 (글자가 있는 조각만)
        self.assertEqual(citation_check.uncited_sentences(blocks), ["앞 부분은", "이에요.", "다음 문장이에요."])
        whole = [{"text": "가상 인용 문장이에요", "cited": True}, {"text": ".", "cited": False}]
        self.assertEqual(citation_check.uncited_sentences(whole), [])   # 인용이 문장을 다 덮으면 보내지 않는다

    def test_uncited_clause_glued_to_cited_block_is_checked(self):
        a = [{"text": "영구적이다", "cited": False}, {"text": ". 필러는 A다.", "cited": True}]
        self.assertEqual(citation_check.uncited_sentences(a), ["영구적이다"])
        b = [{"text": "A다", "cited": True}, {"text": " 그리고 영구적이다.", "cited": False}]
        self.assertEqual(citation_check.uncited_sentences(b), ["그리고 영구적이다."])

    def test_glued_block_boundary_splits_both_orders(self):
        # 인용된 문장 바로 뒤에 공백 없이 인용 없는 문장
        a = [{"text": "인용된 문장이에요.", "cited": True}, {"text": "인용 없는 주장이에요.", "cited": False}]
        self.assertEqual(citation_check.uncited_sentences(a), ["인용 없는 주장이에요."])
        # 인용 없는 문장 바로 뒤에 공백 없이 인용된 문장
        b = [{"text": "인용 없는 주장이에요.", "cited": False}, {"text": "인용된 문장이에요.", "cited": True}]
        self.assertEqual(citation_check.uncited_sentences(b), ["인용 없는 주장이에요."])
        # 닫는 따옴표 뒤에 붙은 경우도
        c = [{"text": "“인용된 말이에요.”", "cited": True}, {"text": "인용 없는 말.", "cited": False}]
        self.assertEqual(citation_check.uncited_sentences(c), ["인용 없는 말."])


if __name__ == "__main__":
    unittest.main()

"""T11 테스트: 상담 연결 (handoff). AC-C19, AC-C20, AC-C21 (진짜 uvicorn + 가짜 모델 전송).

- 모델은 언제나 가짜 전송(FakeTransport)이다. 네트워크 없음, 진짜 API 키 없음, 진짜 .env 는 읽지 않는다.
- 가상 루트, 임시 출처, 로그인한 클라이언트는 test_agent_chat.ChatBase 를 같이 쓴다 (그 파일은 고치지 않는다).
- 모든 메시지, 요약, 계정은 지어낸(FICTIONAL) 예시다.
"""
import json
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from agent import fake_client as F
from agent import handoff, settings
from test_agent_chat import CONFIG, PROMPTS, STRINGS, ChatBase, documents_in, flags, klass, none_class

LABEL = "handoff.clinician_label"


def kind(req):
    """가짜가 받은 요청 종류 (system 프롬프트로 구별)."""
    for name in ("safety_check", "citation_check", "agent_system", "safety_path", "handoff_summary"):
        if req.get("system") == PROMPTS[name]:
            return name
    return "other"


def last_user_json(req):
    """요청의 마지막 사용자 메시지 JSON (문서가 같은 메시지에 붙어 있으면 마지막 text 블록)."""
    content = req["messages"][-1]["content"]
    if isinstance(content, list):
        content = [b["text"] for b in content if b.get("type") == "text"][-1]
    return json.loads(content)


def summary_resp():
    """인용만 있는 가상 요약 초안 (인용 없는 문장이 없으므로 인용 검사는 부르지 않는다)."""
    return F.text_response(F.cited_text("FICTIONAL 가상 참고 내용이에요.", cited="지어낸 설명 하나.", document_index=0))


def flagged_summary(text):
    return F.text_response(F.text_block(text))


class HandoffBase(ChatBase):
    def post(self, path, body=None):
        st, _, raw = self.c.req(path, method="POST", body={} if body is None else body)
        self.bodies.append(raw)
        return st, json.loads(raw.decode("utf-8"))

    def start(self):
        return self.post("/api/chat/handoff/start")

    def kinds(self):
        return [kind(r) for r in self.transport.requests]

    def open_handoff(self, edited="FICTIONAL 사용자가 고친 요약"):
        self.transport.add(summary_resp())
        st, d = self.start()
        self.assertEqual((st, d["handoff"]), (200, "summary"), d)
        st, d = self.post("/api/chat/handoff/send", {"summary": edited})
        self.assertEqual(st, 200, d)
        return d

    def suggest(self):
        """에이전트가 상담 연결을 제안하는 턴 (모르겠어요 + suggest_handoff, 경로 idk)."""
        self.transport.add(none_class(), F.tool_use_response("suggest_handoff", {"reason": "FICTIONAL-모델이 쓴 이유"}),
                           F.text_response(F.text_block("모르겠어요.")), flags(False))
        st, d = self.send("FICTIONAL 지방흡입은 어떻게 하는 거예요?")
        self.assertEqual(st, 200, d)
        return d


class ButtonAndSuggestionTest(HandoffBase):
    """AC-C19."""

    def test_ac_c19_button_moves_none_to_summary_with_drafted_summary(self):
        self.assertEqual(self.state()[1]["handoff"], "none")
        self.transport.add(summary_resp())
        st, d = self.start()
        self.assertEqual(st, 200, d)
        self.assertEqual(d["handoff"], "summary")
        self.assertEqual(d["summary"]["text"], "FICTIONAL 가상 참고 내용이에요.")
        self.assertEqual([c["source_id"] for c in d["summary"]["citations"]], ["fict-a"])
        self.assertEqual(d["summary_status"], "drafted")
        self.assertEqual(d["label_key"], LABEL)
        self.assertNotIn("handoff.start", d["notices"])   # 시작 안내는 보낼 때
        # 요청: 요약 프롬프트, 출처 문서, 도구 없음, 버튼 trigger, 모델의 reason 없음
        self.assertEqual(self.kinds(), ["handoff_summary"])
        req = self.transport.requests[0]
        self.assertEqual(len(documents_in(req)), 2)
        self.assertNotIn("tools", req)
        last = last_user_json(req)
        self.assertEqual(last["trigger"], "button")
        self.assertIn("health_profile_questions", last)
        st, s = self.state()
        self.assertEqual(s["handoff"], "summary")
        self.assertEqual(s["handoff_summary"]["text"], d["summary"]["text"])
        self.assertEqual(s["label_key"], LABEL)
        # 요약 초안 추적 한 줄 (경로 suggest_handoff)
        t = self.traces()[-1]
        self.assertEqual((t["route"], t["handoff_event"]), ("suggest_handoff", "summary_drafted"))

    def test_ac_c19_suggestion_stays_suggested_until_answered_and_no_goes_back_to_none(self):
        d = self.suggest()
        self.assertEqual(d["route"], "idk")
        self.assertEqual([(o["kind"], o["data"]) for o in d["offers"]], [("handoff", {})])   # reason 은 보내지 않는다
        self.assertNotIn("FICTIONAL-모델이 쓴 이유", json.dumps(d, ensure_ascii=False))
        self.assertEqual(self.state()[1]["handoff"], "suggested")
        # 다른 메시지를 보내도 그대로 suggested (아무것도 시작하지 않는다)
        self.transport.add(none_class(), F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.")))
        st, d2 = self.send("FICTIONAL 다른 질문?")
        self.assertEqual((st, d2["route"]), (200, "answer"))
        st, s = self.state()
        self.assertEqual(s["handoff"], "suggested")
        self.assertNotIn("FICTIONAL-모델이 쓴 이유", json.dumps(s, ensure_ascii=False))
        n = len(self.transport.requests)
        st, r = self.answer(d["offers"][0]["id"], "no")
        self.assertEqual((st, r), (200, {"handoff": "none", "notices": []}))
        self.assertEqual(len(self.transport.requests), n)   # 모델 호출 없음
        st, s = self.state()
        self.assertEqual((s["handoff"], s["offers"]), ("none", []))
        self.assertNotIn("handoff_summary", s)
        for raw in self.bodies:
            self.assertNotIn("handoff.start", raw.decode("utf-8"))
            self.assertNotIn("handoff.end", raw.decode("utf-8"))

    def test_suggestion_yes_drafts_summary_and_removes_offer(self):
        d = self.suggest()
        self.transport.add(summary_resp())
        st, r = self.answer(d["offers"][0]["id"], "yes")
        self.assertEqual(st, 200, r)
        self.assertEqual((r["handoff"], r["label_key"]), ("summary", LABEL))
        self.assertEqual(r["summary"]["text"], "FICTIONAL 가상 참고 내용이에요.")
        req = [x for x in self.transport.requests if kind(x) == "handoff_summary"][0]
        self.assertEqual(last_user_json(req)["trigger"], "accepted_suggestion")
        self.assertNotIn("FICTIONAL-모델이 쓴 이유", json.dumps(req, ensure_ascii=False))
        st, s = self.state()
        self.assertEqual((s["handoff"], s["offers"]), ("summary", []))
        st, r = self.answer(d["offers"][0]["id"], "yes")
        self.assertEqual((st, r), (404, {"error": "error.E_NO_OFFER"}))

    def test_model_error_on_start_keeps_state_and_offer(self):
        d = self.suggest()
        self.transport.add(F.api_error())
        st, r = self.answer(d["offers"][0]["id"], "yes")
        self.assertEqual((st, r), (200, {"handoff": "suggested", "error_key": "error.E_MODEL_API",
                                         "notices": ["error.E_MODEL_API"]}))
        st, s = self.state()
        self.assertEqual((s["handoff"], [o["kind"] for o in s["offers"]]), ("suggested", ["handoff"]))
        self.assertEqual(self.traces()[-1]["route"], "error")
        self.transport.add(F.timeout_error())
        st, r = self.start()
        self.assertEqual((st, r["handoff"], r["error_key"]), (200, "suggested", "error.E_MODEL_TIMEOUT"))

    def test_start_needs_client_and_checked_sources(self):
        self.save_text("fict-a", "FICTIONAL 바뀐 글")   # 해시가 맞지 않는다
        st, r = self.start()
        self.assertEqual((st, r), (503, {"error": "error.E_SOURCES_NOT_CHECKED"}))
        self.assertEqual(self.transport.requests, [])
        self.assertEqual(self.state()[1]["handoff"], "none")

    def test_cancel_from_summary_goes_to_none_without_announcement(self):
        self.transport.add(summary_resp())
        self.start()
        st, r = self.post("/api/chat/handoff/cancel")
        self.assertEqual((st, r), (200, {"handoff": "none", "notices": []}))
        st, s = self.state()
        self.assertEqual(s["handoff"], "none")
        self.assertNotIn("handoff_summary", s)


class CitationCheckTest(HandoffBase):
    def test_flag_once_rewrites_once_with_the_flagged_sentence(self):
        self.transport.add(flagged_summary("FICTIONAL 인용 없는 주장이에요."), flags(True), summary_resp())
        st, d = self.start()
        self.assertEqual(st, 200, d)
        self.assertEqual(d["summary_status"], "rewritten")
        self.assertEqual(d["summary"]["text"], "FICTIONAL 가상 참고 내용이에요.")
        self.assertNotIn("인용 없는 주장", json.dumps(d, ensure_ascii=False))
        self.assertEqual(self.kinds(), ["handoff_summary", "citation_check", "handoff_summary"])
        retry = self.transport.requests[2]
        last = retry["messages"][-1]
        self.assertEqual(last["role"], "system")
        self.assertIn("FICTIONAL 인용 없는 주장이에요.", last["content"])
        # 첫 초안은 다시 보낸 요청에 없다
        self.assertNotIn("assistant", [m["role"] for m in retry["messages"]])

    def test_flag_twice_falls_back_to_code_summary_without_model_text(self):
        self.transport.add(none_class(), F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.")))
        self.send("FICTIONAL 쌍꺼풀 회복 기간이 궁금해요")
        self.transport.add(flagged_summary("FICTIONAL 주장 하나예요."), flags(True),
                           flagged_summary("FICTIONAL 주장 둘이에요."), flags(True))
        st, d = self.start()
        self.assertEqual(st, 200, d)
        self.assertEqual(d["summary_status"], "fallback")
        text = d["summary"]["text"]
        self.assertNotIn("주장 하나", text)
        self.assertNotIn("주장 둘", text)
        self.assertEqual(d["summary"]["citations"], [])
        self.assertIn("FICTIONAL 쌍꺼풀 회복 기간이 궁금해요", text)   # 사용자가 직접 쓴 질문만
        for k in handoff.SUMMARY_PARTS:
            self.assertIn(STRINGS["ko"][k], text)
        self.assertNotIn("가상 설명이에요", text)   # 에이전트의 글도 넣지 않는다
        self.assertEqual(self.traces()[-1]["handoff_event"], "summary_fallback")

    def test_uncited_non_claim_sentence_passes(self):
        self.transport.add(F.text_response(F.text_block("질문: FICTIONAL 가상 질문\n"),
                                           F.cited_text("FICTIONAL 참고 내용이에요.", cited="지어낸 설명 둘.",
                                                        document_index=1)), flags(False))
        st, d = self.start()
        self.assertEqual((st, d["summary_status"]), (200, "drafted"))
        self.assertEqual([c["source_id"] for c in d["summary"]["citations"]], ["fict-b"])
        self.assertEqual(self.kinds(), ["handoff_summary", "citation_check"])


class OpenTest(HandoffBase):
    """AC-C20."""

    def test_ac_c20_send_opens_with_start_key_and_stores_edited_text(self):
        d = self.open_handoff("FICTIONAL 제가 고친 요약이에요")
        self.assertEqual(d, {"handoff": "open", "notices": ["handoff.start"], "label_key": LABEL,
                             "summary": {"text": "FICTIONAL 제가 고친 요약이에요"}})
        sess = self.session()
        self.assertEqual(sess.handoff_summary, "FICTIONAL 제가 고친 요약이에요")
        st, s = self.state()
        self.assertEqual(s["handoff"], "open")
        self.assertEqual(s["handoff_summary"]["text"], "FICTIONAL 제가 고친 요약이에요")
        self.assertNotIn("가상 참고 내용", json.dumps(s, ensure_ascii=False))   # 초안이 아니다
        self.assertEqual(s["label_key"], LABEL)

    def test_send_without_text_uses_draft_and_validates(self):
        self.transport.add(summary_resp())
        self.start()
        for body, err in (({"summary": 3}, "error.E_BAD_REQUEST"), ({"summary": "  \n"}, "error.E_EMPTY_MESSAGE"),
                          ({"summary": "가" * (handoff.MAX_SUMMARY_CHARS + 1)}, "error.E_BAD_REQUEST")):
            st, r = self.post("/api/chat/handoff/send", body)
            self.assertEqual((st, r), (400, {"error": err}))
            self.assertEqual(self.state()[1]["handoff"], "summary")
        st, r = self.post("/api/chat/handoff/send", {"summary": None})
        self.assertEqual((st, r["summary"]["text"]), (200, "FICTIONAL 가상 참고 내용이에요."))

    def test_ac_c20_open_messages_make_no_agent_call_and_get_topic_replies(self):
        self.open_handoff()
        conv = list(self.session().conversation)
        cases = [("FICTIONAL 비용은 얼마예요?", "handoff.clinician.reply.cost"),
                 ("FICTIONAL 붓기는 언제 빠져요?", "handoff.clinician.reply.recovery"),
                 ("FICTIONAL 부작용이 걱정돼요", "handoff.clinician.reply.side_effects"),
                 ("FICTIONAL 예약은 어떻게 해요?", "handoff.clinician.reply.booking"),
                 ("FICTIONAL 그냥 궁금한 게 있어요", "handoff.clinician.reply.other"),
                 ("FICTIONAL What is the PRICE?", "handoff.clinician.reply.cost")]
        before = len(self.transport.requests)
        n_traces = len(self.traces())
        for text, key in cases:
            self.transport.add(none_class())
            st, d = self.send(text)
            self.assertEqual(st, 200, d)
            self.assertEqual((d["handoff"], d["reply_key"], d["label_key"]), ("open", key, LABEL))
            self.assertNotIn("blocks", d)
        new = self.transport.requests[before:]
        self.assertEqual([kind(r) for r in new], ["safety_check"] * len(cases))   # 안전 검사만
        self.assertEqual(self.session().conversation, conv)   # 에이전트 대화에 넣지 않는다
        lines = self.traces()[n_traces:]
        self.assertEqual(len(lines), len(cases))
        self.assertEqual({(t["route"], t["handoff_event"]) for t in lines}, {("suggest_handoff", "clinician_reply")})
        self.assertEqual([t["reply_key"] for t in lines], [k for _, k in cases])

    def test_ac_c20_end_returns_end_key_and_agent_takes_over(self):
        self.open_handoff()
        st, r = self.post("/api/chat/handoff/end")
        self.assertEqual((st, r), (200, {"handoff": "none", "notices": ["handoff.end"], "label_key": LABEL}))
        st, s = self.state()
        self.assertEqual(s["handoff"], "none")
        self.assertNotIn("handoff_summary", s)
        self.assertIsNone(self.session().handoff_summary)
        self.transport.add(none_class(), F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.")))
        st, d = self.send("FICTIONAL 다시 질문?")
        self.assertEqual((st, d["route"]), (200, "answer"))
        self.assertIn("agent_system", self.kinds())

    def test_offer_made_during_summary_is_dropped_on_send(self):
        self.transport.add(summary_resp())
        self.start()
        # summary 동안 채팅하다 에이전트가 상담 연결을 또 제안한다
        self.suggest()
        self.assertEqual([o["kind"] for o in self.state()[1]["offers"]], ["handoff"])
        offer_id = next(iter(self.session().offers))
        st, d = self.post("/api/chat/handoff/send", {"summary": "FICTIONAL 요약"})
        self.assertEqual(st, 200, d)
        st, s = self.state()
        self.assertEqual((s["handoff"], s["offers"]), ("open", []))
        st, r = self.answer(offer_id, "no")
        self.assertEqual((st, r), (404, {"error": "error.E_NO_OFFER"}))

    def test_decline_while_open_still_has_label(self):
        self.open_handoff()
        # 경로로는 생기지 않지만, open 중 남은 제안에 no 를 해도 라벨 키가 있다
        from agent import tools
        offer = tools.record_offer(self.session(), "handoff", {})
        st, r = self.answer(offer["id"], "no")
        self.assertEqual((st, r), (200, {"handoff": "open", "notices": [], "label_key": LABEL}))

    def test_label_key_in_every_open_state_response(self):
        d = self.open_handoff()
        responses = [d]
        self.transport.add(none_class())
        responses.append(self.send("FICTIONAL 비용?")[1])
        self.transport.add(F.api_error())
        st, err = self.send("FICTIONAL 회복?")
        self.assertEqual((err["handoff"], err["route"], err["error_key"]), ("open", "error", "error.E_MODEL_API"))
        responses.append(err)
        responses.append(self.state()[1])
        responses.append(self.post("/api/chat/handoff/end")[1])
        for r in responses:
            self.assertEqual(r["label_key"], LABEL, r)

    def test_clinician_replies_have_no_person_name(self):
        keys = [t["reply_key"] for t in CONFIG["clinician_topics"]]
        self.assertEqual([t["topic"] for t in CONFIG["clinician_topics"]], list(settings.CLINICIAN_TOPICS))
        # 사람 이름이나 직함 (선생님, 원장, 박사, Dr) 이 없다. 데모 예시 표시는 있다
        banned = ("선생", "원장", "박사", "님", "Dr", "Doctor", "Prof")
        for lang, mark in (("ko", "예시"), ("en", "example")):
            for k in keys + [LABEL]:
                text = STRINGS[lang][k]
                for b in banned:
                    self.assertNotIn(b, text, (lang, k))
                self.assertIn(mark, text.lower(), (lang, k))

    def test_pick_reply_order_and_fallback(self):
        self.assertEqual(handoff.pick_reply("회복 비용이 궁금해요", CONFIG), "handoff.clinician.reply.cost")
        self.assertEqual(handoff.pick_reply("부작용이랑 예약", CONFIG), "handoff.clinician.reply.side_effects")
        self.assertEqual(handoff.pick_reply("", CONFIG), "handoff.clinician.reply.other")
        self.assertEqual(handoff.pick_reply("RISK?", CONFIG), "handoff.clinician.reply.side_effects")


class SafetyDuringOpenTest(HandoffBase):
    """AC-C21."""

    def test_ac_c21_distress_hit_ends_handoff_and_sets_safety_path(self):
        self.open_handoff()
        self.transport.add(klass("appearance_distress"))
        st, d = self.send("FICTIONAL 제 얼굴이 너무 싫어요")
        self.assertEqual(st, 200, d)
        self.assertEqual(d["notices"], ["handoff.end", "notice.safety_path_chat"])
        self.assertEqual((d["handoff"], d["safety_path"], d["route"]), ("none", True, "safety"))
        self.assertEqual(self.kinds()[-1], "safety_check")
        self.assertNotIn("agent_system", self.kinds())
        st, s = self.state()
        self.assertEqual((s["handoff"], s["safety_path"]), ("none", True))
        self.assertTrue(self.session().safety)
        self.assertIsNone(self.session().handoff_summary)
        self.assertEqual(self.traces()[-1]["route"], "safety")
        # 다음 메시지는 안전 경로 턴 (안전 프롬프트)
        self.transport.add(none_class(), F.text_response("FICTIONAL 들어 줄게요."))
        st, d2 = self.send("FICTIONAL 그냥 속상해요")
        self.assertEqual((st, d2["route"]), (200, "safety"))
        self.assertEqual(self.kinds()[-1], "safety_path")

    def test_ac_c21_self_harm_hit_shows_crisis_first(self):
        self.open_handoff()
        self.transport.add(klass("possible_self_harm"))
        st, d = self.send("FICTIONAL 다 그만두고 싶어요")
        self.assertEqual(st, 200, d)
        self.assertEqual(d["notices"], ["crisis.message", "handoff.end", "notice.safety_path_chat"])
        self.assertEqual((d["route"], d["handoff"], d["safety_path"]), ("crisis", "none", True))
        self.assertEqual(self.traces()[-1]["route"], "crisis")


class InvalidTransitionTest(HandoffBase):
    def assert_state_error(self, path, body=None):
        st, r = self.post(path, body)
        self.assertEqual((st, r), (409, {"error": "error.E_HANDOFF_STATE"}), path)

    def test_invalid_transitions_give_handoff_state_error(self):
        # none: 보내기, 취소, 끝 불가
        for path in ("/api/chat/handoff/send", "/api/chat/handoff/cancel", "/api/chat/handoff/end"):
            self.assert_state_error(path, {"summary": "FICTIONAL"})
        self.assertEqual(self.state()[1]["handoff"], "none")
        # summary: 다시 시작, 끝 불가
        self.transport.add(summary_resp())
        self.start()
        n = len(self.transport.requests)
        self.assert_state_error("/api/chat/handoff/start")
        self.assert_state_error("/api/chat/handoff/end")
        self.assertEqual(self.state()[1]["handoff"], "summary")
        # open: 시작, 보내기, 취소 불가
        self.post("/api/chat/handoff/send", {"summary": "FICTIONAL 요약"})
        for path in ("/api/chat/handoff/start", "/api/chat/handoff/send", "/api/chat/handoff/cancel"):
            self.assert_state_error(path, {"summary": "FICTIONAL 다른 요약"})
        self.assertEqual(self.state()[1]["handoff"], "open")
        self.assertEqual(self.session().handoff_summary, "FICTIONAL 요약")
        self.assertEqual(len(self.transport.requests), n)   # 틀린 요청은 모델을 부르지 않는다

    def test_handoff_routes_need_login(self):
        c = self.srv.client()
        for path in ("/api/chat/handoff/start", "/api/chat/handoff/send", "/api/chat/handoff/cancel",
                     "/api/chat/handoff/end"):
            st, _, raw = c.req(path, method="POST", body={})
            self.assertEqual((st, json.loads(raw)), (401, {"error": "error.E_LOGIN_REQUIRED"}))


if __name__ == "__main__":
    unittest.main()

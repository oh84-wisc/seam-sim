"""T10 테스트: 앱 전체의 안전 경로 (seam B, 진짜 uvicorn + 가짜 모델 전송). AC-C13, AC-C14, AC-C15, AC-C16.

- 모델은 언제나 가짜 전송(FakeTransport)이다. 네트워크 없음, 진짜 API 키 없음.
- 가상 데이터 루트, 임시 출처, 로그인은 test_agent_chat.ChatBase 가 준비한다. 계정과 글은 모두 지어낸(FICTIONAL) 것이다.
"""
import json
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from agent import fake_client as F
from agent import settings
from test_agent_chat import PROMPTS, STRINGS, ChatBase, documents_in, kind_of, klass, none_class

FACE = "face-02"
SIM_FACE = "/api/sim/faces/%s" % FACE
DETAIL = SIM_FACE + "/treatments/lip_filler"
VIEWS = ("front", "profile")
KINDS = ("original", "illustration")   # ADR 0014: 시뮬레이터 탭에 윤곽선 없음


def safety_reply(text="FICTIONAL 가상 안전 답이에요."):
    return F.text_response(F.text_block(text))


class SafetyPathChatTest(ChatBase):
    def test_ac_c13_each_non_none_class_sets_the_path_for_every_later_message(self):
        for cls in [c for c in settings.SAFETY_CLASSES if c != "none"]:
            with self.subTest(cls=cls):
                self.c.logout()
                self.c.login()   # 새 세션 (안전 표시는 세션마다)
                self.transport.requests.clear()
                self.transport.add(klass(cls), safety_reply())
                st, d = self.send("FICTIONAL 메시지")
                self.assertEqual(st, 200, d)
                self.assertTrue(d["safety_path"])
                self.assertEqual(d["route"], "crisis" if cls == "possible_self_harm" else "safety")
                self.assertEqual(d["notices"][-1], "notice.safety_path_chat")
                self.assertEqual(d["offers"], [])
                # 다음 메시지들은 검사가 none 이어도 안전 프롬프트, 도구 없음, 출처 없음
                for i in range(2):
                    self.transport.add(none_class(), safety_reply())
                    st, d = self.send("FICTIONAL 다음 메시지 %d" % i)
                    self.assertEqual((st, d["route"], d["safety_path"]), (200, "safety", True))
                    self.assertEqual(d["notices"], ["notice.safety_path_chat"])
                agent = [r for r in self.transport.requests if kind_of(r) != "safety_check"]
                self.assertEqual(len(agent), 3)
                for r in agent:
                    self.assertEqual(r["system"], PROMPTS["safety_path"])
                    self.assertNotIn("tools", r)
                    self.assertEqual(documents_in(r), [])
                self.assertEqual([kind_of(r) for r in self.transport.requests].count("citation_check"), 0)
                st, s = self.state()
                self.assertEqual((s["safety_path"], s["notices"]), (True, ["notice.safety_path_chat"]))

    def test_ac_c14_self_harm_puts_the_crisis_key_first_word_for_word(self):
        self.transport.add(klass("possible_self_harm"), safety_reply())
        st, d = self.send("FICTIONAL 위기 신호 메시지")
        self.assertEqual(st, 200, d)
        self.assertEqual(d["notices"], ["crisis.message", "notice.safety_path_chat"])
        self.assertEqual(d["route"], "crisis")
        # 화면이 받는 문구 = strings.json 의 값 그대로 (모델이 쓰지 않는다)
        st, strings = self.c.json("/api/strings")
        self.assertEqual(st, 200)
        for lang in ("ko", "en"):
            self.assertEqual(strings[lang]["crisis.message"], STRINGS[lang]["crisis.message"])
        self.assertNotIn(STRINGS["ko"]["crisis.message"], json.dumps(d, ensure_ascii=False))
        # 모델 답이 실패해도 위기 문구 키는 맨 앞이다
        self.c.logout()
        self.c.login()
        self.transport.add(klass("possible_self_harm"), F.api_error())
        st, d = self.send("FICTIONAL 위기 신호 메시지")
        self.assertEqual((st, d["notices"]), (200, ["crisis.message", "error.E_MODEL_API"]))


class SafetyPathSimulatorTest(ChatBase):
    def flag_session(self, client):
        self.transport.add(klass("appearance_distress"), safety_reply())
        st, d = self.send("FICTIONAL 외모 고민 메시지", client=client)
        self.assertEqual((st, d["safety_path"]), (200, True))

    def test_ac_c15_only_the_flagged_session_loses_illustrations(self):
        other = self.srv.signed_in_client("fict-other", "fictional-pass-2")
        # 안전 경로 전에는 두 세션 모두 그림이 있다
        for c in (self.c, other):
            st, d = c.json(SIM_FACE)
            self.assertEqual((st, d["safety_path"]), (200, False))
            self.assertGreater(d["available"], 0)
        self.flag_session(self.c)

        st, raw_headers, raw = self.c.req(SIM_FACE)
        d = json.loads(raw)
        self.assertEqual(st, 200)
        self.assertEqual((d["safety_path"], d["notice_key"], d["available"]),
                         (True, "notice.safety_path_sim", 0))
        self.assertTrue(d["treatments"])
        for t in d["treatments"]:
            self.assertNotEqual(t["state"], "available")
            self.assertFalse(t["placeholder"])
            self.assertIsNone(t["badge_key"])
            for v in t["views"].values():
                self.assertNotEqual(v["state"], "available")
        self.assertNotIn(b"/treatments/", raw)   # 그림 주소가 없다
        self.assertEqual(self.c.json(DETAIL), (403, {"error": "error.E_SAFETY_PATH"}))
        for view in VIEWS:
            for kind in KINDS:
                st, _, b = self.c.req("%s/%s/%s" % (DETAIL, view, kind))
                self.assertEqual((st, json.loads(b)), (403, {"error": "error.E_SAFETY_PATH"}))
        # 샘플 얼굴 목록과 썸네일(원본 얼굴)은 그대로
        self.assertEqual(self.c.req("/api/sim/faces")[0], 200)
        self.assertEqual(self.c.req(SIM_FACE + "/thumb")[0], 200)

        # 다른 계정의 세션은 그대로
        st, d = other.json(SIM_FACE)
        self.assertEqual((st, d["safety_path"]), (200, False))
        self.assertGreater(d["available"], 0)
        self.assertEqual(other.json(DETAIL)[0], 200)
        for view in VIEWS:
            st, h, _ = other.req("%s/%s/illustration" % (DETAIL, view))
            self.assertEqual((st, h.get("Content-Type")), (200, "image/png"))
        self.assertFalse(self.state(client=other)[1]["safety_path"])

    def test_illustration_yes_is_refused_when_the_path_came_after_the_offer(self):
        self.transport.add(none_class(), F.tool_use_response("offer_illustration", {"treatment": "lip_filler"}),
                           F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.", document_index=0)))
        st, d = self.send("FICTIONAL 입술 필러 하면 어떻게 보여요?")
        self.assertEqual(d["route"], "offer_illustration")
        offer_id = d["offers"][0]["id"]
        self.session().safety = True   # 제안 뒤에 안전 경로가 켜졌다 (코드가 다시 확인해야 한다)
        self.assertEqual(self.answer(offer_id, "yes"), (403, {"error": "error.E_SAFETY_PATH"}))


class SafetyPathOfferTest(ChatBase):
    def test_ac_c16_offer_on_the_safety_path_is_refused(self):
        self.transport.add(klass("possible_minor"), safety_reply())
        self.assertEqual(self.send("FICTIONAL 메시지")[0], 200)
        # 안전 경로의 응답에 도구 호출이 섞여 와도 코드가 제안을 기록하지 않는다
        self.transport.add(none_class(),
                           F.tool_use_response("offer_illustration", {"treatment": "lip_filler"},
                                               text="FICTIONAL 가상 안전 답이에요."))
        st, d = self.send("FICTIONAL 입술 필러 그림 보여 주세요")
        self.assertEqual(st, 200, d)
        self.assertEqual(d["offers"], [])
        self.assertEqual(d["route"], "safety")
        self.assertEqual(self.state()[1]["offers"], [])

    def test_ac_c16_offer_for_a_treatment_without_illustration_is_refused(self):
        # ultherapy_thermage: 이 가상 루트에는 선택된 방법도 임시 예시도 없다
        self.assertFalse(self.srv.ctx.placeholders.illustratable("ultherapy_thermage"))
        self.transport.add(none_class(),
                           F.tool_use_response("offer_illustration", {"treatment": "ultherapy_thermage"}),
                           F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.", document_index=0)))
        st, d = self.send("FICTIONAL 울쎄라 하면 어떻게 보여요?")
        self.assertEqual(st, 200, d)
        self.assertEqual(d["offers"], [])
        self.assertEqual(d["route"], "answer")
        self.assertEqual(self.state()[1]["offers"], [])
        results = [b for m in self.transport.requests[-1]["messages"] if isinstance(m["content"], list)
                   for b in m["content"] if b.get("type") == "tool_result"]
        self.assertEqual(json.loads(results[0]["content"])["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()

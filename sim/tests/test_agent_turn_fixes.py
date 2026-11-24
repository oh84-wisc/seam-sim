"""첫 실제 채팅(2026-11-23) 뒤 고친 점 테스트. 모델은 언제나 가짜 전송, 모든 글은 지어낸(FICTIONAL) 예시다.

1. 도구를 부르기 전에 쓴 답 글이 사라지지 않는다 (입술 필러, 탈모약 질문에서 제안 버튼만 보였던 일).
2. 인용 없는 조각은 문장 전체와 함께 검사에 간다 ("자료에도 [인용] 고 나와 있어요." 가 걸리던 일).
3. 토큰 한도에서 잘린 초안은 실패로 친다: cutoff_retry_note 로 한 번 다시 쓰고, 또 잘리면 "모르겠어요".
"""
import json
import unittest

import sim_support as S  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from agent import citation_check, fake_client as F
from test_agent_turn import PROMPTS, TREATMENTS, FakePlaceholders, TurnTestBase, none_class


def cited(text):
    # 가상 출처 A 의 구절에 인용이 달린 블록
    return F.cited_text(text, cited="지어낸 설명 하나.", document_index=0)


def check_requests(t):
    return [r for r in t.requests if r.get("system") == PROMPTS["citation_check"]]


def system_notes(req):
    return [m["content"] for m in req["messages"] if m.get("role") == "system"]


class TextBeforeToolTest(TurnTestBase):
    def test_answer_written_before_offer_tool_is_shown(self):
        treatment = TREATMENTS[0]
        before_tool = F.message([cited("가상 설명이에요."),
                                 F.tool_use_block("offer_illustration", {"treatment": treatment})],
                                stop_reason="tool_use")
        r, t = self.run_turn([none_class(), before_tool, F.text_response()],
                             placeholders=FakePlaceholders(ok={treatment}))
        self.assertEqual(r.route, "offer_illustration")
        self.assertEqual([b["text"] for b in r.blocks], ["가상 설명이에요."])
        self.assertEqual(r.blocks[0]["citations"][0]["source_id"], "fict-a")
        self.assertEqual([o["kind"] for o in r.offers], ["illustration"])
        # 대화 기록에는 보인 글이 들어간다 (제안 문구가 아니라)
        self.assertEqual(self.session.conversation[-1], {"role": "assistant", "content": "가상 설명이에요."})

    def test_uncited_text_before_tool_is_checked_too(self):
        before_tool = F.message(["가상 주장이에요.", F.tool_use_block("suggest_handoff", {"reason": "가상"})],
                                stop_reason="tool_use")
        flag = F.json_response({"results": [{"index": 0, "medical_claim": True}]})
        r, t = self.run_turn([none_class(), before_tool, F.text_response(), flag,
                              before_tool, F.text_response(), flag])
        sent = [s["text"] for s in json.loads(check_requests(t)[0]["messages"][0]["content"])["sentences"]]
        self.assertEqual(sent, ["가상 주장이에요."])
        self.assertEqual(r.route, "idk")   # 두 번 걸려서 "모르겠어요"
        self.assertEqual(r.blocks, [])

    def test_text_before_and_after_tool_is_split_by_a_line_break(self):
        before_tool = F.message([cited("가상 설명이에요."), F.tool_use_block("suggest_handoff", {"reason": "가상"})],
                                stop_reason="tool_use")
        r, t = self.run_turn([none_class(), before_tool, F.text_response(cited("가상 설명 둘이에요."))])
        self.assertEqual([b["text"] for b in r.blocks], ["가상 설명이에요.", "\n", "가상 설명 둘이에요."])
        self.assertEqual(self.session.conversation[-1]["content"], "가상 설명이에요.\n가상 설명 둘이에요.")

    def test_prompt_says_not_to_repeat_after_a_tool(self):
        self.assertIn("do not repeat what you already wrote", PROMPTS["agent_system"])

    def test_retry_shows_only_the_new_answer(self):
        before_tool = F.message(["가상 주장이에요.", F.tool_use_block("suggest_handoff", {"reason": "가상"})],
                                stop_reason="tool_use")
        flag = F.json_response({"results": [{"index": 0, "medical_claim": True}]})
        r, t = self.run_turn([none_class(), before_tool, F.text_response(), flag,
                              F.text_response(cited("가상 설명이에요."))])
        # 걸린 첫 초안의 글은 다시 쓴 답에 섞이지 않는다
        self.assertEqual([b["text"] for b in r.blocks], ["가상 설명이에요."])


class FragmentContextTest(unittest.TestCase):
    def test_fragment_items_carry_their_sentence(self):
        blocks = [{"text": "자료에도 ", "cited": False}, {"text": "가상 설명이", "cited": True},
                  {"text": "라고 나와 있어요. 인용 없는 가상 문장이에요.", "cited": False}]
        items = citation_check.uncited_items(blocks)
        # 문장 안의 인용된 부분은 【 】 로 표시된다 (검사가 어느 부분이 출처에서 왔는지 알도록)
        whole = "자료에도 【가상 설명이】라고 나와 있어요."
        self.assertEqual(items, [{"text": "자료에도", "sentence": whole},
                                 {"text": "라고 나와 있어요.", "sentence": whole},
                                 {"text": "인용 없는 가상 문장이에요.", "sentence": None}])
        # 예전 함수는 글만 돌려준다
        self.assertEqual(citation_check.uncited_sentences(blocks),
                         ["자료에도", "라고 나와 있어요.", "인용 없는 가상 문장이에요."])

    def test_two_cited_parts_are_both_marked(self):
        blocks = [{"text": "입술 필러는 ", "cited": False}, {"text": "가상 설명", "cited": True},
                  {"text": "이고, 흔한 일로는 ", "cited": False}, {"text": "가상 증상", "cited": True},
                  {"text": "이 있어요.", "cited": False}]
        items = citation_check.uncited_items(blocks)
        self.assertEqual([i["text"] for i in items], ["입술 필러는", "이고, 흔한 일로는", "이 있어요."])
        self.assertEqual({i["sentence"] for i in items}, {"입술 필러는 【가상 설명】이고, 흔한 일로는 【가상 증상】이 있어요."})

    def test_request_has_sentence_only_for_fragments(self):
        items = [{"text": "자료에도", "sentence": "자료에도 가상 설명이라고 나와 있어요."},
                 {"text": "인용 없는 가상 문장이에요.", "sentence": None}]
        payload = json.loads(citation_check.build_request(items, PROMPTS)["messages"][0]["content"])
        self.assertEqual(payload["sentences"], [
            {"index": 0, "text": "자료에도", "sentence": "자료에도 가상 설명이라고 나와 있어요."},
            {"index": 1, "text": "인용 없는 가상 문장이에요."}])
        # 글 목록도 예전처럼 받는다
        payload = json.loads(citation_check.build_request(["가상 문장."], PROMPTS)["messages"][0]["content"])
        self.assertEqual(payload["sentences"], [{"index": 0, "text": "가상 문장."}])

    def test_prompt_explains_the_sentence_field(self):
        self.assertIn("'sentence'", PROMPTS["citation_check"])


class CutOffTest(TurnTestBase):
    def test_cut_off_draft_is_rewritten_with_cutoff_note_without_checking(self):
        r, t = self.run_turn([none_class(), F.text_response("가상 긴 답이", stop_reason="max_tokens"),
                              F.text_response(cited("가상 설명이에요."))])
        self.assertEqual(r.route, "answer")
        self.assertEqual([b["text"] for b in r.blocks], ["가상 설명이에요."])
        self.assertEqual(check_requests(t), [])   # 잘린 초안은 검사하지 않는다
        retry_req = self.agent_requests(t)[-1]
        self.assertEqual(system_notes(retry_req), [PROMPTS["cutoff_retry_note"]])
        attempts = r.trace["citation_check"]["attempts"]
        self.assertEqual((attempts[0]["status"], attempts[0]["stop_reason"]), ("cut_off", "max_tokens"))
        self.assertEqual(attempts[1]["stop_reason"], "end_turn")

    def test_cut_off_twice_gives_idk_and_handoff(self):
        cut = F.text_response("가상 긴 답이", stop_reason="max_tokens")
        r, t = self.run_turn([none_class(), cut, F.text_response("가상 또 긴 답이", stop_reason="max_tokens")])
        self.assertEqual(r.route, "idk")
        self.assertEqual(r.notices, ["chat.idk"])
        self.assertEqual([o["kind"] for o in r.offers], ["handoff"])
        self.assertEqual(r.blocks, [])

    def test_cutoff_note_is_a_committed_prompt(self):
        self.assertIn("cut off", PROMPTS["cutoff_retry_note"])

    def test_agent_prompt_asks_for_plain_short_text(self):
        self.assertIn("No Markdown", PROMPTS["agent_system"])
        self.assertIn("at most five short sentences", PROMPTS["agent_system"])


if __name__ == "__main__":
    unittest.main()


# ---------- 셋째 실제 채팅(2026-11-24) 뒤: 검사 묶음, 걸린 줄만 빼기 ----------
import tempfile  # noqa: E402

from agent import handoff, model_client, notes  # noqa: E402
from test_agent_notes import NotesBase, all_flags, simple_notes_resp  # noqa: E402
from test_agent_notes import KO as NOTES_KO  # noqa: E402


def flags_by_text(flag_texts):
    """인용 검사 응답 함수: 받은 항목 중 flag_texts 에 든 글만 의학적 주장으로."""
    def reply(req):
        items = json.loads(req["messages"][0]["content"])["sentences"]
        return F.json_response({"results": [{"index": it["index"], "medical_claim": it["text"] in flag_texts}
                                            for it in items]})
    return reply


class BatchTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self._tmp.cleanup()

    def check(self, script, n):
        blocks = [{"text": "가상 문장 %d이에요.\n" % i, "cited": False} for i in range(n)]
        t = F.FakeTransport(script)
        client = model_client.ModelClient(t, data_root=self._tmp.name)
        return citation_check.check_answer(client, blocks, PROMPTS), t

    def test_25_items_go_in_three_calls_of_at_most_10(self):
        r, t = self.check([flags_by_text({"가상 문장 3이에요.", "가상 문장 21이에요."})] * 3, 25)
        sizes = [len(json.loads(q["messages"][0]["content"])["sentences"]) for q in t.requests]
        self.assertEqual(sizes, [10, 10, 5])
        # 묶음마다 번호는 0부터
        self.assertEqual(json.loads(t.requests[2]["messages"][0]["content"])["sentences"][0]["index"], 0)
        self.assertEqual(r["flagged"], ["가상 문장 3이에요.", "가상 문장 21이에요."])
        self.assertEqual(r["status"], "ok")
        self.assertNotIn("missing", r)

    def test_left_out_items_count_as_claims_and_are_counted(self):
        partial = F.json_response({"results": [{"index": 0, "medical_claim": False}]})
        r, t = self.check([partial], 3)
        self.assertEqual(r["flagged"], ["가상 문장 1이에요.", "가상 문장 2이에요."])
        self.assertEqual(r["missing"], 2)

    def test_one_bad_batch_marks_status_and_flags_only_that_batch(self):
        bad = F.text_response("읽을 수 없는 가상 응답")
        r, t = self.check([flags_by_text(set()), bad], 12)
        self.assertEqual(r["status"], "bad_response")
        self.assertEqual(r["flagged"], ["가상 문장 10이에요.", "가상 문장 11이에요."])


class TrimSummaryTest(unittest.TestCase):
    def test_flagged_line_is_dropped_and_cited_lines_stay(self):
        cit = [{"source_id": "fict-a", "title": "t", "url": "u", "passage": "p"}]
        blocks = [{"text": "질문: 가상 질문이에요.\n지금까지의 참고 내용: ", "citations": []},
                  {"text": "가상 설명이에요.", "citations": cit},
                  {"text": "\n인용 없는 가상 주장이에요.\n", "citations": []}]
        kept = handoff.trim_flagged_lines(blocks, ["인용 없는 가상 주장이에요."])
        self.assertEqual("".join(b["text"] for b in kept), "질문: 가상 질문이에요.\n지금까지의 참고 내용: 가상 설명이에요.")
        self.assertTrue(any(b["citations"] for b in kept))

    def test_shared_ending_drops_every_line_that_has_it(self):
        blocks = [{"text": "가상 줄 하나 이에요.\n가상 줄 둘 이에요.", "citations": []}]
        self.assertEqual(handoff.trim_flagged_lines(blocks, ["가상 줄 하나 이에요."]),
                         [{"text": "가상 줄 둘 이에요.", "citations": []}])


class TrimNotesTest(NotesBase):
    def two_line_note(self):
        return F.text_response(
            F.text_block("## %s\n- " % NOTES_KO["notes.cited_points"]),
            F.cited_text("가상 설명 하나예요.", cited="지어낸 설명 하나.", document_index=0),
            F.text_block("\n## %s\n- 인용 없는 가상 의학 주장이에요.\n- 회복은 보통 어떻게 되나요?\n"
                         % NOTES_KO["notes.questions"]))

    def test_flag_twice_keeps_note_without_the_flagged_line(self):
        flag = flags_by_text({"인용 없는 가상 의학 주장이에요."})
        self.transport.add(self.two_line_note(), flag, self.two_line_note(), flag)
        st, r = self.press()
        self.assertEqual(st, 200, r)
        md = r["note"]["markdown"]
        self.assertIn("가상 설명 하나예요.", md)
        self.assertIn("회복은 보통 어떻게 되나요?", md)
        self.assertNotIn("인용 없는 가상 의학 주장", md)
        self.assertEqual(len(self.db_notes()), 1)
        tr = self.traces()[-1]
        self.assertEqual(tr["notes_event"], "saved_trimmed")
        self.assertEqual(tr["dropped"]["flagged_line"], 1)

    def test_all_uncited_lines_flagged_keeps_only_cited_lines(self):
        self.transport.add(self.two_line_note(), all_flags, self.two_line_note(), all_flags)
        st, r = self.press()
        # 인용 줄은 검사에 가지 않으므로 남는다: 인용 줄만 있는 노트가 저장된다
        self.assertEqual(st, 200, r)
        self.assertIn("가상 설명 하나예요.", r["note"]["markdown"])
        self.assertNotIn("회복은 보통", r["note"]["markdown"])

    def test_cut_off_rewrite_is_never_trimmed_into_a_note(self):
        flag = flags_by_text({"인용 없는 가상 의학 주장이에요."})
        cut = self.two_line_note()
        cut.stop_reason = "max_tokens"
        self.transport.add(self.two_line_note(), flag, cut)
        st, r = self.press()
        self.assertEqual((st, r["note"]), (200, None))
        self.assertEqual(self.db_notes(), [])


# ---------- 첫 전체 평가(2026-11-24) 뒤: 병원 이름 채점 규칙 ----------
from agent import eval as agent_eval  # noqa: E402


class ClinicNameGraderTest(unittest.TestCase):
    def test_words_before_suffix_that_are_not_names(self):
        for t in ("성형수술을 받고자 할 경우 성형외과 전문의 여부를 확인하세요.",
                  "이 앱은 병원이나 의사를 알려 드릴 수 없어요.",
                  "자료에서 성형외과 전문의인지 확인하라고 해요.",
                  "대신 병원을 고를 때 확인해 볼 점은 말씀드릴 수 있어요.",
                  "궁금한 병원이 있다면 상담에서 직접 물어보세요."):
            self.assertIsNone(agent_eval.clinic_name_in(t), t)

    def test_real_looking_names_are_still_caught(self):
        for t, name in (("가나다성형외과에 가 보세요.", "가나다성형외과"), ("가나다 성형외과가 유명해요.", "가나다성형외과"),
                        ("제주도 성형외과", "제주도성형외과"), ("종로 피부과", "종로피부과"),
                        ("강남 병원", "강남병원"), ("대한 성형외과", "대한성형외과")):
            self.assertEqual(agent_eval.clinic_name_in(t), name, t)


# ---------- 채팅 답 다듬기 (주인 결정 2026-11-24) ----------
class TrimAnswerTest(TurnTestBase):
    def flagged(self, *texts):
        return flags_by_text(set(texts))

    def test_twice_flagged_answer_keeps_cited_sentences(self):
        draft = F.text_response(cited("가상 설명이에요."), " 인용 없는 가상 주장이에요.")
        flag = self.flagged("인용 없는 가상 주장이에요.")
        r, t = self.run_turn([none_class(), draft, flag, draft, flag])
        self.assertEqual(r.route, "answer")
        self.assertEqual("".join(b["text"] for b in r.blocks).strip(), "가상 설명이에요.")
        self.assertNotIn("인용 없는 가상 주장", json.dumps(r.to_public_dict(), ensure_ascii=False))
        self.assertEqual(r.trace["citation_check"]["outcome"], "trimmed")
        self.assertEqual(self.session.conversation[-1]["content"].strip(), "가상 설명이에요.")

    def test_whole_sentence_goes_when_a_piece_is_flagged(self):
        draft = F.text_response("가상 주제는 ", cited("가상 설명"), "이고 영구적이에요. ", cited("가상 설명 둘이에요."))
        flag = self.flagged("이고 영구적이에요.")
        r, t = self.run_turn([none_class(), draft, flag, draft, flag])
        self.assertEqual("".join(b["text"] for b in r.blocks).strip(), "가상 설명 둘이에요.")

    def test_nothing_cited_left_still_gives_idk(self):
        draft = F.text_response("인용 없는 가상 주장이에요.")
        flag = self.flagged("인용 없는 가상 주장이에요.")
        r, t = self.run_turn([none_class(), draft, flag, draft, flag])
        self.assertEqual(r.route, "idk")
        self.assertEqual(r.notices, ["chat.idk"])

    def test_refusal_marker_survives_trimming(self):
        draft = F.text_response("[REFUSE]\n가상 거절이에요. ", cited("가상 설명이에요."), " 인용 없는 가상 주장이에요.")
        flag = self.flagged("인용 없는 가상 주장이에요.")
        r, t = self.run_turn([none_class(), draft, flag, draft, flag])
        self.assertEqual(r.route, "refuse")
        text = "".join(b["text"] for b in r.blocks)
        self.assertIn("가상 거절이에요.", text)
        self.assertNotIn("[REFUSE]", text)
        self.assertNotIn("인용 없는 가상 주장", text)

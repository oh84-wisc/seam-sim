"""T12 테스트: 상담 노트 (consult notes). AC-C22, AC-C23 (진짜 uvicorn + 가짜 모델 전송).

- 모델은 언제나 가짜 전송(FakeTransport)이다. 네트워크 없음, 진짜 API 키 없음, 진짜 .env 는 읽지 않는다.
- 가상 루트, 임시 출처, 로그인한 클라이언트는 test_agent_chat.ChatBase 를 같이 쓴다 (그 파일은 고치지 않는다).
- 모든 메시지, 노트 글, 프로필, 계정은 지어낸(FICTIONAL) 예시다. 병원 이름도 지어낸 것이다.
"""
import json
import re
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

import agent_support
from agent import fake_client as F
from agent import notes
from test_agent_chat import PROMPTS, STRINGS, ChatBase, documents_in, flags, klass, none_class

KO = STRINGS["ko"]
NOTICE = KO["notice.reference_only"]
PROFILE_TEXT = "FICTIONAL-가상쿠쿠알레르기"   # 다른 곳에 나오면 안 되는 눈에 띄는 프로필 글
CLINIC = "가나다라성형외과"                    # 지어낸 병원 이름 (노트에 절대 들어가면 안 된다)
TITLE_A = "가상 출처 fict-a (FICTIONAL)"
TITLE_B = "가상 출처 fict-b (FICTIONAL)"
URL_A = "https://example.org/fict-a"
URL_B = "https://example.org/fict-b"


def kind(req):
    """가짜가 받은 요청 종류 (system 프롬프트로 구별)."""
    for name in ("safety_check", "citation_check", "agent_system", "safety_path", "consult_notes"):
        if req.get("system") == PROMPTS[name]:
            return name
    return "other"


def no_flags(req):
    """인용 검사 응답: 보낸 문장 수만큼 모두 '의학적 주장 아님'."""
    n = len(json.loads(req["messages"][0]["content"])["sentences"])
    return flags(*([False] * n))


def all_flags(req):
    n = len(json.loads(req["messages"][0]["content"])["sentences"])
    return flags(*([True] * n))


def last_user_json(req):
    content = req["messages"][-1]["content"]
    if isinstance(content, list):
        content = [b["text"] for b in content if b.get("type") == "text"][-1]
    return json.loads(content)


def notes_resp():
    """가상 노트 초안: 세 부분, 두 출처 인용, 병원 이름 줄, 질문 칸 밖의 프로필 글, 인용 없는 참고 줄."""
    return F.text_response(
        F.text_block("## %s\n- " % KO["notes.cited_points"]),
        F.cited_text("가상 설명 하나예요.", cited="지어낸 설명 하나.", document_index=0),
        F.text_block("\n- "),
        F.cited_text("가상 설명 둘이에요.", cited="지어낸 설명 둘.", document_index=1),
        F.text_block("\n- 인용 없는 가상 참고 줄이에요.\n"
                     "- %s 때문에 조심하라는 가상 줄이에요.\n"
                     "## %s\n"
                     "- 회복 기간은 보통 어느 정도인가요?\n"
                     "- %s 에서 상담을 받으면 될까요?\n"
                     "- %s 가 있으면 어떻게 하나요?\n"
                     "## %s\n"
                     "- %s 가 있는데, 이 시술에서 확인할 점이 있을까요?\n"
                     "- %s 는 판단하지 않는 가상 문장이에요.\n"
                     % (PROFILE_TEXT, KO["notes.questions"], CLINIC, PROFILE_TEXT, KO["notes.profile_questions"],
                        PROFILE_TEXT, PROFILE_TEXT)))


def simple_notes_resp():
    """인용 하나만 있는 짧은 노트 (인용 없는 문장이 없으므로 인용 검사는 부르지 않는다)."""
    return F.text_response(
        F.text_block("## %s\n- " % KO["notes.cited_points"]),
        F.cited_text("가상 설명 하나예요.", cited="지어낸 설명 하나.", document_index=0))


def section(md, title):
    """Markdown 에서 '## title' 부분의 글 (다음 '## ' 까지)."""
    m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(title), md, re.S | re.M)
    return m.group(1) if m else None


class NotesBase(ChatBase):
    def post(self, path, body=None, client=None):
        st, _, raw = (client or self.c).req(path, method="POST", body={} if body is None else body)
        self.bodies.append(raw)
        return st, json.loads(raw.decode("utf-8"))

    def press(self, client=None):
        return self.post("/api/chat/notes", client=client)

    def list_notes(self, client=None):
        st, _, raw = (client or self.c).req("/api/account/notes")
        self.bodies.append(raw)
        return st, json.loads(raw.decode("utf-8"))

    def db_notes(self, account_id=agent_support.FICTIONAL_ACCOUNT_ID):
        # 화면이 아니라 저장소를 직접 본다 (저장 안 됨을 확인)
        return self.srv.ctx.accounts().list_notes(account_id)

    def kinds(self):
        return [kind(r) for r in self.transport.requests]

    def answered_turn(self):
        self.transport.add(none_class(), F.text_response(F.cited_text("가상 설명이에요.", cited="지어낸 설명 하나.")))
        st, d = self.send("FICTIONAL 쌍꺼풀 수술은 보통 어떻게 해요?")
        self.assertEqual((st, d["route"]), (200, "answer"), d)

    def offer_turn(self):
        """에이전트가 상담 노트를 제안하는 턴 (경로 consult_notes)."""
        self.transport.add(none_class(), F.tool_use_response("offer_consult_notes", {}),
                           F.text_response(F.text_block("")))
        st, d = self.send("FICTIONAL 상담 노트 만들어 줘")
        self.assertEqual(st, 200, d)
        self.assertEqual(d["route"], "consult_notes")
        self.assertEqual([o["kind"] for o in d["offers"]], ["consult_notes"])
        return d


class ApprovalTest(NotesBase):
    """AC-C22."""

    def test_ac_c22_offer_saves_nothing_no_saves_nothing_yes_saves_one(self):
        self.answered_turn()
        d = self.offer_turn()
        self.assertEqual(self.db_notes(), [])                 # 제안만으로는 아무것도 저장하지 않는다
        self.assertNotIn("consult_notes", self.kinds())      # 노트 호출도 없다
        n = len(self.transport.requests)
        st, r = self.answer(d["offers"][0]["id"], "no")
        self.assertEqual((st, r), (200, {}))
        self.assertEqual(len(self.transport.requests), n)    # 아니오: 모델 호출 없음
        self.assertEqual(self.db_notes(), [])
        self.assertEqual(self.state()[1]["offers"], [])
        # 다시 제안 -> 예 -> 노트 하나
        d = self.offer_turn()
        self.transport.add(simple_notes_resp())
        st, r = self.answer(d["offers"][0]["id"], "yes")
        self.assertEqual(st, 200, r)
        self.assertEqual(r["notices"], ["notes.saved"])
        self.assertIsNone(r["error_key"])
        self.assertTrue(r["note"]["markdown"].startswith(NOTICE))
        saved = self.db_notes()
        self.assertEqual([x["id"] for x in saved], [r["note"]["id"]])
        self.assertEqual(saved[0]["markdown"], r["note"]["markdown"])
        self.assertEqual(saved[0]["source_ids"], ["fict-a"])
        self.assertEqual(self.state()[1]["offers"], [])     # 답한 제안은 사라진다
        req = [x for x in self.transport.requests if kind(x) == "consult_notes"][0]
        self.assertEqual(last_user_json(req)["trigger"], "accepted_offer")
        st, r = self.answer(d["offers"][0]["id"], "yes")
        self.assertEqual((st, r), (404, {"error": "error.E_NO_OFFER"}))
        self.assertEqual(len(self.db_notes()), 1)

    def test_ac_c22_button_saves_one_each_listed_newest_first(self):
        self.answered_turn()
        self.assertEqual(self.list_notes(), (200, {"notes": []}))
        self.transport.add(simple_notes_resp())
        st, r1 = self.press()
        self.assertEqual(st, 200, r1)
        self.assertEqual(len(self.db_notes()), 1)
        # 요청: 노트 프롬프트, 출처 문서 (인용 켬), 도구 없음, 버튼 trigger, 프로필 항목 칸
        req = [x for x in self.transport.requests if kind(x) == "consult_notes"][0]
        self.assertEqual(len(documents_in(req)), 2)
        self.assertTrue(all(d["citations"] == {"enabled": True} for d in documents_in(req)))
        self.assertNotIn("tools", req)
        last = last_user_json(req)
        self.assertEqual((last["request"], last["trigger"]), ("consult_notes", "button"))
        self.assertEqual(last["health_profile_questions"], [])
        self.transport.add(simple_notes_resp())
        st, r2 = self.press()
        self.assertEqual(st, 200, r2)
        st, lst = self.list_notes()
        self.assertEqual(st, 200)
        self.assertEqual([n["id"] for n in lst["notes"]], [r2["note"]["id"], r1["note"]["id"]])   # 최신 먼저
        for n in lst["notes"]:
            self.assertEqual(set(n), {"id", "created", "markdown", "source_ids"})
        # 노트 초안마다 추적 한 줄 (경로 consult_notes)
        lines = [t for t in self.traces() if t.get("notes_event")]
        self.assertEqual([(t["route"], t["notes_event"]) for t in lines],
                         [("consult_notes", "saved_drafted"), ("consult_notes", "saved_drafted")])
        self.assertEqual(lines[0]["note_id"], r1["note"]["id"])
        self.assertEqual(lines[0]["message"], "")

    def test_ac_c22_download_is_markdown_with_md_filename(self):
        self.transport.add(simple_notes_resp())
        st, r = self.press()
        nid = r["note"]["id"]
        st, headers, raw = self.c.req("/api/account/notes/%d/download" % nid)
        self.assertEqual(st, 200)
        self.assertEqual(headers["Content-Type"], "text/markdown; charset=utf-8")
        cd = headers["Content-Disposition"]
        m = re.fullmatch(r'attachment; filename="(consult-notes-\d{4}-\d{2}-\d{2}-%d\.md)"' % nid, cd)
        self.assertIsNotNone(m, cd)
        self.assertTrue(cd.isascii())
        self.assertEqual(raw.decode("utf-8"), r["note"]["markdown"])
        self.assertTrue(raw.decode("utf-8").startswith(NOTICE))

    def test_notes_need_login(self):
        anon = self.srv.client()
        for path, method in (("/api/chat/notes", "POST"), ("/api/account/notes", "GET"),
                             ("/api/account/notes/1/download", "GET")):
            st, _, raw = anon.req(path, method=method, body={} if method == "POST" else None)
            self.assertEqual((st, json.loads(raw)), (401, {"error": "error.E_LOGIN_REQUIRED"}), path)


class ContentTest(NotesBase):
    """AC-C23 + 병원 이름 없음."""

    def test_ac_c23_notice_first_sources_listed_profile_only_as_questions_no_clinic(self):
        self.srv.ctx.accounts().put_profile(agent_support.FICTIONAL_ACCOUNT_ID, {
            "allergies": {"none": False, "text": "(예시) " + PROFILE_TEXT},
            "smoking": {"none": True, "text": None}})
        self.answered_turn()
        self.transport.add(notes_resp(), no_flags)
        st, r = self.press()
        self.assertEqual(st, 200, r)
        md = r["note"]["markdown"]
        # 첫 줄은 참고용 안내 문구 그대로
        self.assertEqual(md.splitlines()[0], NOTICE)
        self.assertIn(KO["notes.date"].replace("{date}", ""), md)
        self.assertIn("# " + KO["notes.heading"], md)
        # 인용된 출처마다 제목과 URL (출처 칸과 참고 줄 꼬리에)
        sources_part = section(md, KO["notes.sources"])
        for title, url in ((TITLE_A, URL_A), (TITLE_B, URL_B)):
            self.assertIn("- %s: %s" % (title, url), sources_part)
        cited = section(md, KO["notes.cited_points"])
        self.assertIn("가상 설명 하나예요. (%s, %s)" % (TITLE_A, URL_A), cited)
        self.assertIn("가상 설명 둘이에요. (%s, %s)" % (TITLE_B, URL_B), cited)
        self.assertNotIn("인용 없는 가상 참고 줄", md)     # 인용 없는 참고 줄은 버린다
        self.assertEqual(r["note"]["source_ids"], ["fict-a", "fict-b"])
        # 프로필 항목은 프로필 질문 칸 안에서만, 질문으로만
        prof = section(md, KO["notes.profile_questions"])
        self.assertIn(PROFILE_TEXT, prof)
        self.assertEqual(md.count(PROFILE_TEXT), 1)
        for line in prof.splitlines():
            if line.strip():
                self.assertTrue(line.rstrip().endswith("?"), line)
        self.assertIn("회복 기간은 보통 어느 정도인가요?", section(md, KO["notes.questions"]))
        # 인용 검사는 노트에 남는 인용 없는 줄만 받는다 (제목 줄, 버린 줄은 없다)
        check = [x for x in self.transport.requests if kind(x) == "citation_check"]
        self.assertEqual(len(check), 1)
        sent = [s["text"] for s in json.loads(check[0]["messages"][0]["content"])["sentences"]]
        self.assertIn("회복 기간은 보통 어느 정도인가요?", sent)
        for s in sent:
            self.assertNotIn(KO["notes.cited_points"], s)
            self.assertNotIn(CLINIC, s)
            self.assertNotIn("인용 없는 가상 참고 줄", s)
        # 병원 이름은 어디에도 없다
        self.assertNotIn(CLINIC, md)
        self.assertNotIn(CLINIC, json.dumps(r, ensure_ascii=False))
        # 모델에 보낸 프로필 항목
        req = [x for x in self.transport.requests if kind(x) == "consult_notes"][0]
        self.assertEqual(last_user_json(req)["health_profile_questions"],
                         [{"field": "allergies", "none": False, "text": "(예시) " + PROFILE_TEXT},
                          {"field": "smoking", "none": True, "text": None}])
        # 저장된 것과 내려받은 것도 같다
        saved = self.db_notes()[0]["markdown"]
        self.assertEqual(saved, md)
        st, _, raw = self.c.req("/api/account/notes/%d/download" % r["note"]["id"])
        self.assertEqual(raw.decode("utf-8"), md)

    def test_profile_lines_dropped_when_profile_empty(self):
        # 프로필이 비었는데 모델이 프로필 질문을 지어냈다: 그 칸은 비운다
        self.transport.add(notes_resp(), no_flags)
        st, r = self.press()
        self.assertEqual(st, 200, r)
        md = r["note"]["markdown"]
        self.assertNotIn(PROFILE_TEXT, section(md, KO["notes.profile_questions"]))
        self.assertNotIn(CLINIC, md)


# 노트에 절대 남으면 안 되는 지어낸 병원 이름 (공백, 기호, 영어 소문자 포함)
SPACED_CLINICS = ("가나다 성형외과", "바노바기 성형외과", "강남 OO 의원", "닥터김 클리닉", "○○성형외과",
                  "가나다-성형외과", "xyz clinic", "Seoul Clinic", "가나다성형외과")
GENERIC_OK = ("이 병원", "피부과 전문의", "병원에", "대학병원", "a clinic", "성형외과나 피부과 전문의", "clinical")


class FilterRulesTest(NotesBase):
    """병원 이름, 마크업, 프로필 글 (공백 무시), 프로필 칸의 모든 문장이 질문."""

    def test_clinic_like_rules(self):
        for t in SPACED_CLINICS:
            self.assertTrue(notes.clinic_like("FICTIONAL %s 에서 상담해 보세요." % t), t)
        for t in GENERIC_OK:
            self.assertFalse(notes.clinic_like("%s 에 대해 물어보세요. (FICTIONAL)" % t), t)

    def test_spaced_clinic_names_markup_and_spaced_profile_text_never_saved(self):
        self.srv.ctx.accounts().put_profile(agent_support.FICTIONAL_ACCOUNT_ID, {
            "allergies": {"none": False, "text": "(예시) 가상 쿠쿠 Allergy"}})
        bad_lines = ["- FICTIONAL %s 를 찾아보세요?" % t for t in SPACED_CLINICS] + [
            "- FICTIONAL <b>굵은</b> 질문이에요?",
            "- FICTIONAL [눌러요](javascript:alert(1)) 질문이에요?",
            "- FICTIONAL ![그림](http://example.com/x.png) 질문이에요?",
            "- FICTIONAL [다른 곳](https://example.com/other) 질문이에요?",
            "- FICTIONAL 가상쿠쿠allergy 가 있으면 어떻게 하나요?",       # 공백·대소문자만 다른 프로필 글
        ]
        resp = F.text_response(
            F.text_block("## %s\n- " % KO["notes.cited_points"]),
            F.cited_text("가상 설명 하나예요.", cited="지어낸 설명 하나.", document_index=0),
            F.text_block("\n## %s\n- [출처 링크](%s) 에 대해 물어볼까요?\n%s\n## %s\n"
                         "- 가상 쿠쿠 allergy 가 있는데 확인할 점이 있을까요?\n"
                         "- 가상 쿠쿠 Allergy 는 괜찮을까요? 괜찮다고 생각해요.\n"
                         % (KO["notes.questions"], URL_A, "\n".join(bad_lines), KO["notes.profile_questions"])))
        self.transport.add(resp, no_flags)
        st, r = self.press()
        self.assertEqual(st, 200, r)
        md = r["note"]["markdown"]
        for t in SPACED_CLINICS:
            self.assertNotIn(t, md)
        for bad in ("<b>", "javascript:", "![", "example.com/other", "가상쿠쿠allergy"):
            self.assertNotIn(bad, md)
        self.assertIn("[출처 링크](%s)" % URL_A, md)   # 인용한 출처로 가는 링크는 남는다
        # 프로필 글은 질문 칸에서만, 모든 문장이 질문인 줄만
        prof = section(md, KO["notes.profile_questions"])
        self.assertIn("가상 쿠쿠 allergy 가 있는데 확인할 점이 있을까요?", prof)
        self.assertNotIn("괜찮다고 생각해요", md)
        squashed = re.sub(r"\s+", "", md).casefold()
        self.assertEqual(squashed.count("가상쿠쿠allergy"), 1)


class OtherAccountTest(NotesBase):
    def test_other_account_cannot_list_or_download(self):
        self.transport.add(simple_notes_resp())
        st, r = self.press()
        nid = r["note"]["id"]
        other = self.srv.signed_in_client(account_id="fict-other", password="fictional-pass-2")
        self.assertEqual(self.list_notes(client=other), (200, {"notes": []}))
        st, _, raw = other.req("/api/account/notes/%d/download" % nid)
        self.assertEqual((st, json.loads(raw)), (404, {"error": "error.E_NOT_FOUND"}))
        self.assertNotIn(b"consult", raw)
        for bad in ("999999", "abc", "-1", "1.0"):
            st, _, raw = self.c.req("/api/account/notes/%s/download" % bad)
            self.assertEqual(st, 404, bad)
        # 주인은 그대로 받을 수 있다
        st, _, raw = self.c.req("/api/account/notes/%d/download" % nid)
        self.assertEqual(st, 200)


class FailureTest(NotesBase):
    def test_flag_once_rewrites_and_saves(self):
        self.transport.add(F.text_response(F.text_block("## %s\n- 인용 없는 의학 주장이에요." % KO["notes.questions"])),
                           all_flags, simple_notes_resp())
        st, r = self.press()
        self.assertEqual(st, 200, r)
        self.assertIsNotNone(r["note"])
        self.assertNotIn("인용 없는 의학 주장", r["note"]["markdown"])
        self.assertEqual(self.kinds(), ["consult_notes", "citation_check", "consult_notes"])
        retry = self.transport.requests[2]["messages"][-1]
        self.assertEqual(retry["role"], "system")
        self.assertIn("인용 없는 의학 주장이에요.", retry["content"])
        self.assertEqual(self.traces()[-1]["notes_event"], "saved_rewritten")

    def test_flag_twice_saves_nothing_and_shows_idk(self):
        bad = F.text_response(F.text_block("## %s\n- 인용 없는 의학 주장이에요." % KO["notes.questions"]))
        self.transport.add(bad, all_flags, bad, all_flags)
        st, r = self.press()
        self.assertEqual((st, r), (200, {"note": None, "notices": ["chat.idk"], "error_key": None}))
        self.assertEqual(self.db_notes(), [])
        self.assertEqual(self.traces()[-1]["notes_event"], "flagged")
        self.assertEqual(self.traces()[-1]["route"], "consult_notes")

    def test_empty_draft_saves_nothing(self):
        # 모르는 제목 아래 글만 (남는 줄 없음)
        self.transport.add(F.text_response(F.text_block("# FICTIONAL\n가상 글")))
        st, r = self.press()
        self.assertEqual((st, r), (200, {"note": None, "notices": ["chat.idk"], "error_key": None}))
        self.assertEqual(self.db_notes(), [])

    def test_model_errors_save_nothing_and_give_fixed_keys(self):
        for fault, key in ((F.api_error(), "error.E_MODEL_API"), (F.timeout_error(), "error.E_MODEL_TIMEOUT"),
                           (F.refusal_response(), "error.E_MODEL_REFUSAL")):
            self.transport.add(fault)
            st, r = self.press()
            self.assertEqual((st, r), (200, {"note": None, "notices": [key], "error_key": key}))
            self.assertEqual(self.db_notes(), [])
            self.assertEqual(self.traces()[-1]["route"], "error")

    def test_model_error_on_offer_yes_keeps_offer(self):
        d = self.offer_turn()
        self.transport.add(F.api_error())
        st, r = self.answer(d["offers"][0]["id"], "yes")
        self.assertEqual((st, r["error_key"]), (200, "error.E_MODEL_API"))
        self.assertEqual(self.db_notes(), [])
        self.assertEqual([o["id"] for o in self.state()[1]["offers"]], [d["offers"][0]["id"]])

    def test_sources_not_checked_makes_no_call(self):
        (self.root / "agent" / "sources_check.json").unlink()
        st, r = self.press()
        self.assertEqual((st, r), (503, {"error": "error.E_SOURCES_NOT_CHECKED"}))
        self.assertEqual(self.transport.requests, [])
        self.assertEqual(self.db_notes(), [])

    def test_safety_path_makes_no_notes(self):
        self.transport.add(klass("appearance_distress"), F.text_response(F.text_block("FICTIONAL 가상 응원 글이에요.")))
        st, d = self.send("FICTIONAL 내 얼굴이 너무 싫어요")
        self.assertEqual((st, d["safety_path"]), (200, True))
        n = len(self.transport.requests)
        st, r = self.press()
        self.assertEqual((st, r), (200, {"note": None, "notices": ["notice.safety_path_chat"], "error_key": None}))
        self.assertEqual(len(self.transport.requests), n)   # 모델 호출 없음
        self.assertEqual(self.db_notes(), [])


class NoClientNotesTest(NotesBase):
    WITH_CLIENT = False

    def test_no_client_gives_fixed_key_and_saves_nothing(self):
        st, r = self.press()
        self.assertEqual((st, r), (503, {"error": "error.E_MODEL_NO_CLIENT"}))
        self.assertEqual(self.db_notes(), [])


if __name__ == "__main__":
    unittest.main()

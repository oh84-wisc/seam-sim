"""T8 테스트: 건강 프로필 저장과 프로필 검사 (AC-C5, AC-C6, ADR 0010).

진짜 uvicorn 을 127.0.0.1 빈 포트에 띄우고 urllib 로 부른다 (agent_support). 모델은 가짜 전송(FakeTransport)만 쓴다.
진짜 API 키를 읽지 않고, api.anthropic.com 에 연결하지 않는다. 계정과 프로필은 모두 가상(FICTIONAL, "(예시)")이다.
"""
import json
import unittest
from datetime import date

import agent_support as A
from sim_support import make_temp_root, remove_temp_root

from agent import fake_client as F
from agent import model_client as mc
from agent import paths as agent_paths
from agent import profile_check as pc
from agent import settings, usage

TEMPS = []
FIXED_CLOCK = lambda: date(2026, 3, 15)  # noqa: E731
BANNED = ("필요", "추천", "적합", "need", "suitable", "recommend")
K = {k: "profile.finding." + k for k in settings.PROFILE_FINDINGS}

# 가상 프로필: 수술 '없음' 인데 메모에 코 수술 (demo2 와 같은 꼴의 모순)
CONTRA = {
    "surgeries": {"none": True, "text": None},
    "allergies": {"none": False, "text": "페니실린 알레르기 (예시)"},
    "note": {"none": False, "text": "작년에 코 수술을 했어요 (예시)"},
}


def tearDownModule():
    for t in TEMPS:
        remove_temp_root(t)


def fresh_root():
    base = make_temp_root("sim-t8-")
    TEMPS.append(base)
    return A.fixture_root(base, "empty")["root"]


def trace_lines(root):
    p = agent_paths.trace_log_path(root)
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def contra_item(**extra):
    item = {"field": "surgeries", "value": "없음", "other_field": "note", "other_value": "작년에 코 수술"}
    item.update(extra)
    return item


class ProfileRoutesBase(unittest.TestCase):
    """가짜 모델을 단 서버 + 로그인한 가상 계정."""

    script = ()
    with_client = True
    config = None

    def setUp(self):
        self.root = fresh_root()
        self.transport = F.FakeTransport(list(self.script))
        kw = {"clock": FIXED_CLOCK}
        if self.with_client:
            self.mc = mc.ModelClient(self.transport, data_root=self.root, config=self.config)
            kw["model_client"] = self.mc
        self.srv = A.Server(self.root, **kw)
        self.addCleanup(self.srv.close)
        self.c = self.srv.signed_in_client()

    def put(self, profile):
        st, _, raw = self.c.req("/api/account/profile", method="PUT", body={"profile": profile})
        return st, json.loads(raw.decode("utf-8")), raw.decode("utf-8")

    def get(self):
        return self.c.json("/api/account/profile")

    def keys(self, findings):
        return [f["key"] for f in findings]


# ---------------- AC-C5 ----------------
class SaveTest(ProfileRoutesBase):
    def test_all_empty_saves_without_model_call(self):
        st, body, _ = self.put({})
        self.assertEqual(st, 200)
        self.assertEqual(body["profile"], {})
        # 일곱 필드 모두 '답하지 않음' (저장은 됐다)
        self.assertEqual(body["findings"], [{"key": K["not_answered"], "fields": {"field": f}}
                                            for f in settings.PROFILE_FIELDS])
        self.assertEqual(self.transport.requests, [])   # 비교할 것이 없으면 모델을 부르지 않는다
        self.assertEqual(self.get(), (200, {"profile": {}}))

    def test_all_null_fields_save(self):
        st, body, _ = self.put({f: None for f in settings.PROFILE_FIELDS})
        self.assertEqual(st, 200)
        self.assertEqual(body["profile"], {})

    def test_none_with_text_saves_and_is_reported(self):
        prof = {"surgeries": {"none": True, "text": "쌍꺼풀 수술 (예시)"}}
        st, body, _ = self.put(prof)
        self.assertEqual(st, 200)
        self.assertEqual(body["profile"], prof)
        self.assertIn({"key": K["none_with_text"], "fields": {"field": "surgeries", "value": "쌍꺼풀 수술 (예시)"}},
                      body["findings"])
        self.assertEqual(self.get()[1]["profile"], prof)   # 결과가 있어도 저장됐다

    def test_get_has_no_findings(self):
        self.put({"smoking": {"none": True, "text": None}})
        st, body = self.get()
        self.assertEqual(st, 200)
        self.assertEqual(set(body), {"profile"})   # 결과는 저장하지 않는다

    def test_bad_profile_400_and_nothing_saved(self):
        self.put({"smoking": {"none": True, "text": None}})
        for bad in ({"blood_type": {"none": True}}, {"smoking": "yes"}, [1], {"note": {"none": "x"}}):
            st, body, _ = self.put(bad)
            self.assertEqual(st, 400, bad)
            self.assertEqual(body, {"error": "error.E_BAD_PROFILE", "field": "profile"})
        st, _, raw = self.c.req("/api/account/profile", method="PUT", body={})
        self.assertEqual(st, 400)
        self.assertEqual(self.get()[1]["profile"], {"smoking": {"none": True, "text": None}})

    def test_login_required(self):
        anon = self.srv.client()
        st, body = anon.json("/api/account/profile")
        self.assertEqual((st, body), (401, {"error": "error.E_LOGIN_REQUIRED"}))
        st, _, _ = anon.req("/api/account/profile", method="PUT", body={"profile": {}})
        self.assertEqual(st, 401)


class ContradictionTest(ProfileRoutesBase):
    script = [F.json_response({"contradictions": [contra_item()]})]

    def test_contradiction_returned_with_quoted_values(self):
        st, body, _ = self.put(CONTRA)
        self.assertEqual(st, 200)
        self.assertEqual(body["profile"], CONTRA)
        self.assertIn({"key": K["contradiction"],
                       "fields": {"field": "surgeries", "value": "없음",
                                  "other_field": "note", "other_value": "작년에 코 수술"}}, body["findings"])
        self.assertNotIn(K["check_unavailable"], self.keys(body["findings"]))

    def test_request_shape(self):
        self.put(CONTRA)
        self.assertEqual(len(self.transport.requests), 1)
        req = self.transport.requests[0]
        # 호출 종류는 사용량 기록에 남는다
        self.assertEqual([u["call_type"] for u in usage.read_usage(self.root)], ["profile_check"])
        self.assertEqual(req["model"], "claude-haiku-5-5")
        self.assertEqual(req["system"], settings.load_prompts()["profile_check"])
        oc = req["output_config"]
        self.assertEqual(oc["effort"], "low")
        self.assertEqual(oc["format"]["type"], "json_schema")
        schema = oc["format"]["schema"]
        self.assertFalse(schema["additionalProperties"])
        item = schema["properties"]["contradictions"]["items"]
        self.assertFalse(item["additionalProperties"])
        self.assertEqual(sorted(item["required"]), sorted(item["properties"]))
        self.assertEqual(item["properties"]["field"]["enum"], list(settings.PROFILE_FIELDS))
        # 보내는 내용은 프로필 필드뿐 (계정 id, 비밀번호, 생년월일 없음)
        self.assertEqual(len(req["messages"]), 1)
        sent = json.loads(req["messages"][0]["content"])
        self.assertEqual(set(sent), {"profile"})
        self.assertEqual(set(sent["profile"]), set(CONTRA))
        dumped = json.dumps(req, ensure_ascii=False)
        for secret in (A.FICTIONAL_ACCOUNT_ID, A.FICTIONAL_PASSWORD, A.birth_date_for(30)):
            self.assertNotIn(secret, dumped)

    def test_one_trace_line_per_save(self):
        self.transport.add(F.json_response({"contradictions": []}))
        self.put(CONTRA)
        self.put(CONTRA)
        self.put({})   # 모델을 안 불러도 한 줄
        lines = trace_lines(self.root)
        self.assertEqual(len(lines), 3)
        sess = self.srv.ctx.sessions.get(self.c.cookies[A.COOKIE_NAME])
        for ln in lines:
            self.assertEqual(ln["route"], "profile_check")
            self.assertEqual(ln["session_id"], sess.trace_session_id)
            self.assertNotEqual(ln["session_id"], A.FICTIONAL_ACCOUNT_ID)
        self.assertEqual([ln["model_call"] for ln in lines], ["ok", "ok", "skipped"])
        text = agent_paths.trace_log_path(self.root).read_text(encoding="utf-8")
        self.assertNotIn(A.FICTIONAL_PASSWORD, text)
        self.assertNotIn("코 수술", text)   # 프로필 글은 추적에 남기지 않는다


# ---------------- AC-C6 ----------------
NASTY = {
    "contradictions": [
        # 1) 맞는 모순 + 모델이 덧붙인 자유 글 칸 (옮기면 안 된다)
        contra_item(explanation="수술이 필요해요. 추천합니다. 적합해요. You need it, suitable, recommend."),
        # 2) 인용에 금지어 (프로필에 없는 글)
        {"field": "allergies", "value": "시술이 필요 없어요", "other_field": "note", "other_value": "추천"},
        # 3) 영어 금지어 인용
        {"field": "surgeries", "value": "you need surgery", "other_field": "note", "other_value": "suitable"},
        # 4) 모르는 필드
        {"field": "advice", "value": "recommend", "other_field": "note", "other_value": "작년에 코 수술"},
        # 5) 같은 필드끼리
        {"field": "note", "value": "작년에", "other_field": "note", "other_value": "코 수술"},
        # 6) 프로필에 없는 인용
        {"field": "allergies", "value": "땅콩 알레르기", "other_field": "note", "other_value": "작년에 코 수술"},
        # 7) 답하지 않은 필드
        {"field": "medicines", "value": "없음", "other_field": "note", "other_value": "작년에 코 수술"},
        "적합합니다",
    ],
    "advice": "필요합니다 recommend suitable need 추천 적합",
}


class NoJudgmentTest(ProfileRoutesBase):
    script = [F.json_response(NASTY)]

    def assert_clean(self, text):
        low = text.lower()
        for w in BANNED:
            self.assertNotIn(w, low)

    def test_free_text_never_reaches_response_or_storage(self):
        st, body, raw = self.put(CONTRA)
        self.assertEqual(st, 200)
        self.assertIn("코 수술", raw)   # 한글이 그대로 들어 있다 (검사가 헛돌지 않는다)
        self.assert_clean(raw)
        # 1) 만 남는다, 그것도 정해진 칸만
        contras = [f for f in body["findings"] if f["key"] == K["contradiction"]]
        self.assertEqual(contras, [{"key": K["contradiction"],
                                    "fields": {"field": "surgeries", "value": "없음",
                                               "other_field": "note", "other_value": "작년에 코 수술"}}])
        st, _, raw_get = self.c.req("/api/account/profile")
        self.assert_clean(raw_get.decode("utf-8"))
        self.assert_clean(agent_paths.trace_log_path(self.root).read_text(encoding="utf-8"))
        # 모든 결과 키는 알려진 프로필 검사 키
        for f in body["findings"]:
            self.assertIn(f["key"], K.values())

    def test_non_json_text_with_banned_words(self):
        self.transport.add(F.text_response("이 시술이 필요하고 추천하며 적합합니다. You need it."))
        self.put(CONTRA)   # 첫 대본 소비
        st, body, raw = self.put(CONTRA)
        self.assertEqual(st, 200)
        self.assert_clean(raw)
        self.assertEqual(self.keys(body["findings"])[-1], K["check_unavailable"])

    def test_unknown_key_style_output_dropped(self):
        self.transport.script = [F.json_response({"contradictions": [
            {"key": "profile.finding.risk", "field": "surgeries", "value": "없음"}]})]
        st, body, raw = self.put(CONTRA)
        self.assertEqual(st, 200)
        self.assertNotIn(K["contradiction"], self.keys(body["findings"]))
        self.assertNotIn("risk", raw)


# ---------------- 모델 오류에도 저장 ----------------
class ModelFailureTest(ProfileRoutesBase):
    def check_unavailable_but_saved(self, item):
        self.transport.script = [item]
        st, body, _ = self.put(CONTRA)
        self.assertEqual(st, 200)
        self.assertEqual(body["profile"], CONTRA)
        self.assertEqual(self.keys(body["findings"])[-1], K["check_unavailable"])
        self.assertEqual(body["findings"][-1], {"key": K["check_unavailable"], "fields": {}})
        self.assertNotIn(K["contradiction"], self.keys(body["findings"]))
        # 코드 결과는 그대로 (답하지 않은 필드)
        self.assertIn({"key": K["not_answered"], "fields": {"field": "medicines"}}, body["findings"])
        self.assertEqual(self.get()[1]["profile"], CONTRA)
        return trace_lines(self.root)[-1]

    def test_api_error(self):
        ln = self.check_unavailable_but_saved(F.api_error(500))
        self.assertEqual((ln["route"], ln["model_call"], ln["error_kind"]), ("profile_check", "unavailable", "api_error"))

    def test_timeout(self):
        self.assertEqual(self.check_unavailable_but_saved(F.timeout_error())["error_kind"], "timeout")

    def test_refusal(self):
        self.assertEqual(self.check_unavailable_but_saved(F.refusal_response())["error_kind"], "refusal")

    def test_truncated(self):
        msg = F.message(['{"contradictions": ['], stop_reason="max_tokens")
        self.assertEqual(self.check_unavailable_but_saved(msg)["error_kind"], "bad_response")


class BudgetTest(ProfileRoutesBase):
    config = dict(settings.load_agent_config(), cap_usd=0)

    def test_budget_reached_still_saves(self):
        st, body, _ = self.put(CONTRA)
        self.assertEqual(st, 200)
        self.assertEqual(self.keys(body["findings"])[-1], K["check_unavailable"])
        self.assertEqual(self.transport.requests, [])
        self.assertEqual(trace_lines(self.root)[-1]["error_kind"], "budget_reached")


class NoClientTest(ProfileRoutesBase):
    with_client = False

    def test_no_model_client_still_saves(self):
        st, body, _ = self.put(CONTRA)
        self.assertEqual(st, 200)
        self.assertEqual(self.get()[1]["profile"], CONTRA)
        self.assertEqual(self.keys(body["findings"])[-1], K["check_unavailable"])
        self.assertEqual(trace_lines(self.root)[-1]["error_kind"], "no_client")


# ---------------- 모듈 단위 ----------------
class UnitTest(unittest.TestCase):
    def test_needs_model_check(self):
        self.assertFalse(pc.needs_model_check({}))
        self.assertFalse(pc.needs_model_check({"note": {"none": False, "text": "메모 (예시)"}}))
        self.assertFalse(pc.needs_model_check({"surgeries": {"none": True, "text": None},
                                               "smoking": {"none": True, "text": None}}))
        self.assertTrue(pc.needs_model_check(CONTRA))

    def test_quote_must_match_profile(self):
        resp = F.json_response({"contradictions": [
            contra_item(),
            contra_item(other_value="작년에 눈 수술"),          # 프로필에 없는 글
            contra_item(value="  없음 "),                       # 앞뒤 공백은 지우고 받는다 (중복이라 하나만)
            {"field": "allergies", "value": "없음", "other_field": "note", "other_value": "코 수술"},  # allergies 는 '없음'이 아님
        ]})
        out = pc.parse_contradictions(resp, CONTRA)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["fields"]["value"], "없음")

    def test_bad_shapes_raise(self):
        for resp in (F.text_response("not json"), F.json_response([1]), F.json_response({"x": 1}),
                     F.message([], stop_reason="end_turn")):
            with self.assertRaises(ValueError):
                pc.parse_contradictions(resp, CONTRA)


if __name__ == "__main__":
    unittest.main()

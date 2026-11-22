"""채팅 에이전트 설정 테스트 (T1): 설정 읽기·검사, 새 문자열 키, git 무시 경로, 프롬프트 파일.

- 에이전트 설정 파일 다섯 개가 읽히고 검사를 통과한다. 고장 낸 사본은 분명한 오류로 거절된다 (AC-C27 일부).
- 새 문자열 키는 ko, en 둘 다에 있고 금지어(필요, 추천, 적합, need, suitable, recommend)가 없다 (AC-C27).
- 계정 DB, 사용량 기록, 추적 기록, 출처 검사 결과, 저장된 원문 폴더, 평가 폴더는 git이 무시하고,
  sim/source_list.json 과 sim/placeholders.json 은 무시하지 않는다 (AC-C26).
네트워크도, 실제 .env 도 쓰지 않는다. 데이터는 모두 가상(FICTIONAL)이다.
"""
import copy
import json
import re
import subprocess
import unittest
from datetime import date

import sim_support as S  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from simulator.config import ConfigError, load_strings
from agent import paths as agent_paths
from agent import settings

SIM = S.SIM_DIR
# T1 직전 커밋의 strings.json (이 커밋 뒤에 생긴 키가 '새 키')
BEFORE_CHAT_COMMIT = "b4d9e59"
FORBIDDEN = ("필요", "추천", "적합", "need", "suitable", "recommend")


def read(name):
    return json.loads((SIM / name).read_text(encoding="utf-8"))


def git(*args):
    return subprocess.run(["git", *args], cwd=str(S.REPO_ROOT), capture_output=True, text=True)


class LoadAndValidate(unittest.TestCase):
    def test_load_all(self):
        d = settings.load_all()
        self.assertEqual(set(d), {"config", "prompts", "sources", "placeholders", "demo_accounts", "strings"})
        cfg = d["config"]
        self.assertEqual(cfg["model"], "claude-haiku-5-5")
        self.assertEqual(cfg["rates_usd_per_million"], {"input": 0.10, "output": 0.50})
        self.assertEqual(cfg["cap_usd"], 30)
        self.assertEqual(cfg["max_tool_calls"], 8)
        self.assertEqual(cfg["sources_token_limit"], 95000)
        self.assertEqual(cfg["effort"]["safety_check"], "low")
        self.assertIsNone(cfg["effort"]["agent_turn"])
        self.assertEqual(set(cfg["route_labels"]), set(settings.ROUTE_LABELS))
        self.assertEqual([t["topic"] for t in cfg["clinician_topics"]],
                         ["cost", "recovery", "side_effects", "booking", "other"])
        # 출처 목록은 목록이고, 항목마다 필수 필드가 있다 (승인 값은 주인이 바꾸므로 고정하지 않는다)
        self.assertIsInstance(d["sources"], list)
        required = {"id", "title", "publisher", "url", "date_read", "license", "topics", "text_sha256",
                    "token_count", "approved"}
        for e in d["sources"]:
            self.assertTrue(required <= set(e), e.get("id"))
        # 임시 예시 그림 목록은 처음에 비어 있다 (주인이 채운다)
        self.assertEqual(d["placeholders"], {})
        self.assertTrue(2 <= len(d["demo_accounts"]) <= 3)

    def test_demo_accounts_fictional_and_adult(self):
        for a in settings.load_demo_accounts():
            self.assertGreaterEqual(settings.age_on(date.fromisoformat(a["birth_date"]), date.today()), 19)
            for v in a["profile"].values():
                if v["text"]:
                    self.assertIn("(예시)", v["text"])

    def assert_refused(self, fn, field):
        with self.assertRaises(ConfigError) as cm:
            fn()
        self.assertIn(field, str(cm.exception))
        return str(cm.exception)

    # ---- 고장 낸 사본은 거절된다 ----
    def test_missing_rate(self):
        doc = read("agent_config.json")
        del doc["rates_usd_per_million"]["output"]
        msg = self.assert_refused(lambda: settings.validate_agent_config(doc), "rates_usd_per_million.output")
        self.assertTrue(msg.startswith("agent_config.json: "))
        self.assertIn("missing field", msg)

    def test_unknown_route_label(self):
        doc = read("agent_config.json")
        doc["route_labels"].append("guess")
        msg = self.assert_refused(lambda: settings.validate_agent_config(doc), "route_labels[10]")
        self.assertIn("unknown route label 'guess'", msg)
        doc = read("agent_config.json")
        doc["route_labels"].remove("crisis")
        self.assert_refused(lambda: settings.validate_agent_config(doc), "route_labels")

    def test_cap_must_be_positive(self):
        for bad in (0, -1, "30", None):
            doc = read("agent_config.json")
            doc["cap_usd"] = bad
            self.assert_refused(lambda: settings.validate_agent_config(doc), "cap_usd")

    def test_placeholder_id_not_a_string(self):
        doc = {"placeholders": {"P-03": 12}}
        msg = self.assert_refused(lambda: settings.validate_placeholders(doc), "placeholders.P-03")
        self.assertTrue(msg.startswith("placeholders.json: "))
        self.assertIn("must be a non-empty string", msg)
        # 알려진 보이는 변화 id 가 아니어도 거절
        self.assert_refused(lambda: settings.validate_placeholders({"placeholders": {"P-99": "x"}}, {"P-03"}),
                            "placeholders.P-99")
        self.assertEqual(settings.validate_placeholders({"placeholders": {"P-03": "ill-0001"}}, {"P-03"}),
                         {"P-03": "ill-0001"})

    def test_other_config_problems(self):
        base = read("agent_config.json")
        cases = [
            (lambda d: d["effort"].__setitem__("agent_turn", "extreme"), "effort.agent_turn"),
            (lambda d: d.__setitem__("max_tool_calls", 0), "max_tool_calls"),
            (lambda d: d.__setitem__("safety_classes", ["none", "minor"]), "safety_classes"),
            (lambda d: d["clinician_topics"].pop(), "clinician_topics"),
            (lambda d: d["clinician_topics"][0].__setitem__("topic", "price"), "clinician_topics[0].topic"),
            (lambda d: d["eval"].pop("per_turn_cost_estimate_usd"), "eval.per_turn_cost_estimate_usd"),
            (lambda d: d.pop("model"), "model"),
        ]
        for change, field in cases:
            doc = copy.deepcopy(base)
            change(doc)
            self.assert_refused(lambda: settings.validate_agent_config(doc), field)

    def test_prompt_problems(self):
        doc = read("prompts.json")
        del doc["prompts"]["safety_path"]
        self.assert_refused(lambda: settings.validate_prompts(doc), "prompts.safety_path")
        doc = read("prompts.json")
        doc["prompts"]["citation_retry_note"] = ["no slot here"]
        self.assert_refused(lambda: settings.validate_prompts(doc), "prompts.citation_retry_note")

    def test_source_entry_problems(self):
        good = {"id": "kdca-filler", "title": "필러 (가상 예시)", "publisher": "FICTIONAL", "url": "https://example.org/a",
                "date_read": "2026-11-22", "license": "KOGL type 1", "topics": ["lip_filler"],
                "text_sha256": "0" * 64, "token_count": None, "approved": False}
        topics = read("agent_config.json")["source_topics"]
        self.assertEqual(len(settings.validate_source_list({"entries": [good]}, topics)), 1)
        for key, bad, field in (("text_sha256", "abc", "text_sha256"), ("url", "http://x", "url"),
                                ("id", "../x", "id"), ("topics", ["liposuction"], "topics[0]"),
                                ("approved", "yes", "approved"), ("date_read", "2026-13-01", "date_read")):
            e = dict(good, **{key: bad})
            self.assert_refused(lambda: settings.validate_source_list({"entries": [e]}, topics), "entries[0]." + field)
        self.assert_refused(lambda: settings.validate_source_list({"entries": [good, good]}), "entries[1].id")

    def test_demo_account_problems(self):
        base = read("demo_accounts.example.json")
        doc = copy.deepcopy(base)
        doc["accounts"][0]["profile"]["allergies"]["text"] = "페니실린 알레르기"
        self.assert_refused(lambda: settings.validate_demo_accounts(doc), "accounts[0].profile.allergies.text")
        doc = copy.deepcopy(base)
        doc["accounts"][0]["birth_date"] = "2010-01-01"
        self.assert_refused(lambda: settings.validate_demo_accounts(doc), "accounts[0].birth_date")
        doc = copy.deepcopy(base)
        doc["accounts"][1]["password"] = "short"
        self.assert_refused(lambda: settings.validate_demo_accounts(doc), "accounts[1].password")

    def test_age_on(self):
        # 만 나이: 생일 전날까지는 한 살 적다
        self.assertEqual(settings.age_on(date(2007, 11, 22), date(2026, 11, 22)), 19)
        self.assertEqual(settings.age_on(date(2007, 11, 23), date(2026, 11, 22)), 18)

    def test_bad_json_file(self):
        with S.temp_data_root() as root:
            p = root / "agent_config.json"
            p.write_text("{not json", encoding="utf-8")
            self.assert_refused(lambda: settings.load_agent_config(p), "(file)")


class Prompts(unittest.TestCase):
    def test_every_prompt_and_no_clinic_name(self):
        raw = json.loads((SIM / "prompts.json").read_text(encoding="utf-8"))
        ps = settings.load_prompts()
        self.assertEqual(set(ps), set(settings.PROMPT_NAMES))
        self.assertEqual(set(raw["prompts"]), set(settings.PROMPT_NAMES))
        for name, text in ps.items():
            # 병원 이름 모양(…성형외과, …의원, …클리닉, …피부과)이 없다
            for w in ("성형외과", "의원", "클리닉", "피부과"):
                self.assertNotIn(w, text, (name, w))
            self.assertIsNone(re.search(r"[A-Z][a-z]+ (Clinic|Hospital)", text), name)
        sc = ps["safety_check"]
        for c in settings.SAFETY_CLASSES:
            self.assertIn(c, sc)
        self.assertIn("고등학생 때부터", sc)
        self.assertIn("모르겠어요", ps["agent_system"])
        self.assertIn("suggest_handoff", ps["agent_system"])
        self.assertIn("areas where people commonly ask about this procedure", ps["agent_system"])


class NewStrings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.now = load_strings()
        r = git("show", "%s:sim/strings.json" % BEFORE_CHAT_COMMIT)
        if r.returncode != 0:
            raise unittest.SkipTest("cannot read the pre-chat strings.json from git")
        cls.old = json.loads(r.stdout)
        cls.new_keys = sorted(set(cls.now["ko"]) - set(cls.old["ko"]))

    def test_new_keys_in_ko_and_en(self):
        self.assertGreater(len(self.new_keys), 100)
        self.assertEqual(set(self.now["en"]) - set(self.old["en"]), set(self.new_keys))
        settings.check_string_keys(self.new_keys, self.now)
        # 설정이 가리키는 키(가상 의료진 답, 프로필 검사 결과)도 있다
        settings.check_string_keys(settings.referenced_string_keys(settings.load_agent_config()), self.now)

    def test_listed_keys_present(self):
        must = ["tab.chat", "tab.account", "profile.none", "notice.demo", "notice.reference_only", "chat.idk",
                "chat.continue", "crisis.message", "notice.safety_path_chat", "notice.safety_path_sim",
                "offer.yes", "offer.no", "handoff.start", "handoff.end", "handoff.clinician_label",
                "notes.heading", "label.placeholder", "signup.adult_check",
                "error.E_UNDER_19", "error.E_LOGIN_FAILED", "error.E_LOGIN_REQUIRED", "error.E_SOURCES_NOT_CHECKED",
                "error.E_BUDGET_REACHED", "error.E_SAFETY_PATH", "error.E_MODEL_API", "error.E_MODEL_REFUSAL",
                "error.E_MODEL_TIMEOUT", "error.E_MODEL_NO_CLIENT"]
        settings.check_string_keys(must, self.now)
        ko = self.now["ko"]
        self.assertEqual(ko["profile.none"], "없음")
        self.assertEqual(ko["notice.reference_only"], "참고용 정보이며 공식 의료 자문이 아닙니다")
        self.assertIn("실제 건강 정보를 입력하지 마세요", ko["notice.demo"])
        self.assertTrue(ko["chat.idk"].startswith("모르겠어요"))
        self.assertEqual(ko["chat.continue"], "더 이어서 물어봐 주세요")
        self.assertEqual(ko["handoff.clinician_label"], "가상 의료진 (예시)")
        self.assertEqual(ko["notes.heading"], "AI가 정리한 참고 자료")
        self.assertEqual(ko["label.placeholder"], "개발용 임시 예시")
        # 기존 테스트가 고정한 키는 그대로
        self.assertEqual(ko["tab.adult_gate"], "저는 성인입니다")

    def test_no_forbidden_words_in_new_strings(self):
        for k in self.new_keys:
            for lang in ("ko", "en"):
                text = self.now[lang][k].lower()
                for w in FORBIDDEN:
                    self.assertNotIn(w, text, (lang, k, w))

    def test_crisis_message_and_note(self):
        for lang in ("ko", "en"):
            for n in ("109", "112", "119"):
                self.assertIn(n, self.now[lang]["crisis.message"], (lang, n))
        note = self.now["_chat_note"]
        self.assertIn("2026-11-22", note)
        self.assertIn("https://www.129.go.kr/109", note)
        self.assertIn("https://www.nfa.go.kr", note)

    def test_clinician_replies_name_no_person(self):
        for t in settings.CLINICIAN_TOPICS:
            for lang in ("ko", "en"):
                v = self.now[lang]["handoff.clinician.reply." + t]
                self.assertNotIn("선생님", v)
                self.assertNotIn("Dr.", v)


class GitIgnore(unittest.TestCase):
    def ignored(self, path):
        return git("check-ignore", "-q", "--no-index", str(path)).returncode == 0

    def test_local_agent_data_ignored(self):
        p = agent_paths.default_agent_paths()
        for name in ("accounts_db", "usage_log", "trace_log", "sources_check", "sources", "eval"):
            self.assertTrue(self.ignored(p[name]), "not ignored by git: %s" % p[name])
        self.assertTrue(self.ignored(agent_paths.source_text_path("kdca-filler")))
        self.assertTrue(self.ignored(agent_paths.eval_dir() / "report.md"))

    def test_committed_lists_not_ignored(self):
        for name in ("source_list.json", "placeholders.json", "agent_config.json", "prompts.json",
                     "demo_accounts.example.json"):
            self.assertFalse(self.ignored(SIM / name), "ignored by git but must be committed: " + name)

    def test_root_override_and_bad_id(self):
        with S.temp_data_root() as root:
            self.assertEqual(agent_paths.usage_log_path(root), root / "agent" / "usage.jsonl")
            agent_paths.ensure_agent_dirs(root)
            self.assertTrue((root / "agent" / "sources").is_dir())
            self.assertTrue((root / "agent" / "eval").is_dir())
        for bad in ("../x", "A", "", None, "a/b"):
            with self.assertRaises(ValueError):
                agent_paths.source_text_path(bad)


if __name__ == "__main__":
    unittest.main()

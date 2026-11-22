"""T4 테스트: 승인된 출처 읽기, 문서 블록, check_ready, `python -m agent.sources` 명령 (AC-C7 출처 부분, AC-C12).

- 모델은 언제나 가짜 전송(FakeTransport)이다. 네트워크 없음, 진짜 API 키 없음 (진짜 .env 는 읽지 않는다).
- 데이터 루트와 출처 목록은 임시 폴더에 만든다. 출처 글은 모두 지어낸(FICTIONAL) 글이다.
"""
import io
import json
import unittest
from datetime import date

import sim_support as S  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from agent import fake_client, model_client, paths, settings, sources, usage

CONFIG = settings.load_agent_config()
LIMIT = CONFIG["sources_token_limit"]
TODAY = date(2026, 11, 22)

# 지어낸 출처 원문 (줄바꿈, 한글, 끝 줄바꿈 없음 등 바이트가 그대로 지켜지는지도 본다)
TEXTS = {
    "fict-eyelid": "FICTIONAL 가상 출처 A.\n쌍꺼풀 수술 뒤 붓기에 대한 지어낸 설명.\r\n",
    "fict-nose": "FICTIONAL 가상 출처 B. 코 성형에 대한 지어낸 설명.",
    "fict-general": "﻿FICTIONAL 가상 출처 C. 상담 권리에 대한 지어낸 설명.\n",
    "fict-unapproved": "FICTIONAL 승인 안 된 가상 출처 D.\n",
}


def entry(sid, approved=True, text=None):
    return {
        "id": sid,
        "title": "가상 출처 %s (FICTIONAL)" % sid,
        "publisher": "가상 기관 (FICTIONAL)",
        "url": "https://example.org/%s" % sid,
        "date_read": "2026-11-21",
        "license": "FICTIONAL test license",
        "topics": ["general"],
        "text_sha256": sources.text_hash(text if text is not None else TEXTS[sid]),
        "token_count": None,
        "approved": approved,
    }


class SourcesBase(unittest.TestCase):
    def setUp(self):
        self.root = S.make_temp_root("sim-t4-")
        self.addCleanup(S.remove_temp_root, self.root)
        self.list_path = self.root / "source_list.json"
        self.env_path = self.root / "no-such.env"   # 없는 파일: 키를 읽을 수 없다
        self.entries = [entry("fict-eyelid"), entry("fict-unapproved", approved=False),
                        entry("fict-nose"), entry("fict-general")]
        self.write_list()
        for sid, text in TEXTS.items():
            self.save_text(sid, text)

    def write_list(self):
        doc = {"_note": "FICTIONAL test list", "entries": self.entries}
        self.list_path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    def save_text(self, sid, text):
        p = paths.source_text_path(sid, self.root)
        p.parent.mkdir(parents=True, exist_ok=True)
        # 바이트 그대로 저장 (줄바꿈 변환 없음)
        p.write_bytes(text.encode("utf-8"))

    def run_cmd(self, count=1234, transport=None, extra=()):
        self.transport = transport or fake_client.FakeTransport(token_count=count)
        out, err = io.StringIO(), io.StringIO()
        argv = ["--data-root", str(self.root), "--list", str(self.list_path), "--env", str(self.env_path), *extra]
        code = sources.main(argv, transport=self.transport, out=out, err=err, today=TODAY)
        self.out, self.err = out.getvalue(), err.getvalue()
        return code

    def record_path(self):
        return paths.sources_check_path(self.root)

    def ready(self):
        return sources.check_ready(self.root, self.list_path)


class HashTest(SourcesBase):
    def test_text_hash_equals_saved_file_bytes_hash(self):
        import hashlib
        for sid, text in TEXTS.items():
            raw = paths.source_text_path(sid, self.root).read_bytes()
            self.assertEqual(sources.text_hash(text), hashlib.sha256(raw).hexdigest())
            self.assertEqual(sources.read_text(sid, self.root), (text, sources.text_hash(text)))


class DocumentBlocksTest(SourcesBase):
    def test_every_approved_source_in_order_with_title_citations_and_one_breakpoint(self):
        blocks = sources.document_blocks(self.entries, self.root)
        approved = ["fict-eyelid", "fict-nose", "fict-general"]
        self.assertEqual(len(blocks), 3)
        for b, sid in zip(blocks, approved):
            self.assertEqual(b["type"], "document")
            self.assertEqual(b["source"], {"type": "text", "media_type": "text/plain", "data": TEXTS[sid]})
            self.assertEqual(b["title"], "가상 출처 %s (FICTIONAL)" % sid)
            self.assertEqual(b["citations"], {"enabled": True})
        # 승인 안 된 출처는 빠진다
        self.assertNotIn(TEXTS["fict-unapproved"], [b["source"]["data"] for b in blocks])
        # 캐시 지점은 마지막 출처 뒤에 딱 하나
        self.assertEqual([("cache_control" in b) for b in blocks], [False, False, True])
        self.assertEqual(blocks[-1]["cache_control"], {"type": "ephemeral"})

    def test_document_index_maps_back_to_entry(self):
        m = sources.document_index_map(self.entries)
        self.assertEqual([x["id"] for x in m], ["fict-eyelid", "fict-nose", "fict-general"])
        self.assertEqual(sources.citation_source(self.entries, 1),
                         {"id": "fict-nose", "title": "가상 출처 fict-nose (FICTIONAL)",
                          "url": "https://example.org/fict-nose", "publisher": "가상 기관 (FICTIONAL)"})
        self.assertIsNone(sources.citation_source(self.entries, 3))
        self.assertIsNone(sources.citation_source(self.entries, -1))
        self.assertIsNone(sources.citation_source(self.entries, True))

    def test_no_approved_sources_gives_no_blocks(self):
        self.assertEqual(sources.document_blocks([entry("fict-nose", approved=False)], self.root), [])


class CommandTest(SourcesBase):
    def test_good_list_exits_0_and_writes_record(self):
        code = self.run_cmd(count=40000)
        self.assertEqual(code, 0, self.out + self.err)
        rec = json.loads(self.record_path().read_text(encoding="utf-8"))
        self.assertEqual(rec["total_tokens"], 40000)
        self.assertEqual(rec["limit"], LIMIT)
        self.assertEqual(rec["date"], "2026-11-22")
        self.assertEqual(rec["model"], CONFIG["model"])
        self.assertEqual(rec["source_ids"], ["fict-eyelid", "fict-nose", "fict-general"])
        self.assertEqual(rec["fingerprint"], sources.fingerprint(self.entries, CONFIG["model"]))
        self.assertEqual(self.ready(), (True, None))
        # 요청 하나: 모든 문서 블록 + 짧은 사용자 글, 설정의 모델
        self.assertEqual(len(self.transport.requests), 1)
        req = self.transport.requests[0]
        self.assertEqual(req["model"], CONFIG["model"])
        content = req["messages"][0]["content"]
        self.assertEqual(content[:-1], sources.document_blocks(self.entries, self.root))
        self.assertEqual(content[-1]["type"], "text")
        # 무료지만 사용량 기록에 남는다
        lines = usage.read_usage(self.root)
        self.assertEqual([(x["call_type"], x["input"], x["usd"]) for x in lines], [("count_tokens", 40000, 0.0)])

    def assert_failed_and_nothing_valid(self, code):
        self.assertEqual(code, 1, self.out + self.err)
        self.assertFalse(self.record_path().exists())
        self.assertFalse(self.ready()[0])

    def test_changed_text_exits_1(self):
        self.assertEqual(self.run_cmd(), 0)
        self.save_text("fict-nose", TEXTS["fict-nose"] + " 바뀜")
        code = self.run_cmd()
        self.assert_failed_and_nothing_valid(code)
        self.assertIn("fict-nose", self.out)
        self.assertEqual(self.transport.requests, [])   # 모델을 부르지 않는다

    def test_missing_text_exits_1(self):
        self.assertEqual(self.run_cmd(), 0)
        paths.source_text_path("fict-general", self.root).unlink()
        self.assert_failed_and_nothing_valid(self.run_cmd())
        self.assertIn("fict-general", self.out)

    def test_count_at_limit_exits_1(self):
        self.assertEqual(self.run_cmd(count=1000), 0)
        self.assert_failed_and_nothing_valid(self.run_cmd(count=LIMIT))
        self.assertEqual(LIMIT, 95000)

    def test_just_under_limit_passes(self):
        self.assertEqual(self.run_cmd(count=LIMIT - 1), 0)
        self.assertTrue(self.ready()[0])

    def test_model_error_exits_1(self):
        self.assertEqual(self.run_cmd(), 0)
        t = fake_client.FakeTransport([fake_client.api_error()])
        self.assert_failed_and_nothing_valid(self.run_cmd(transport=t))

    def test_zero_approved_exits_1(self):
        self.entries = [entry("fict-nose", approved=False)]
        self.write_list()
        self.assert_failed_and_nothing_valid(self.run_cmd())
        self.assertEqual(self.ready()[1], sources.REASON_NO_APPROVED)

    def test_no_key_exits_2(self):
        out, err = io.StringIO(), io.StringIO()
        env = self.root / "empty.env"
        env.write_text("# FICTIONAL test env, no key\nOTHER=1\n", encoding="utf-8")
        for env_path in (self.env_path, env):
            code = sources.main(["--data-root", str(self.root), "--list", str(self.list_path),
                                 "--env", str(env_path)], out=out, err=err, today=TODAY)
            self.assertEqual(code, 2)
        self.assertIn("no ANTHROPIC_API_KEY", err.getvalue())
        self.assertFalse(self.record_path().exists())

    def test_bad_list_exits_2(self):
        self.list_path.write_text("{not json", encoding="utf-8")
        self.assertEqual(self.run_cmd(), 2)
        self.entries = [entry("fict-nose")]
        self.entries[0]["topics"] = ["liposuction"]   # 설정에 없는 주제
        self.write_list()
        self.assertEqual(self.run_cmd(), 2)

    def test_key_is_never_printed(self):
        secret = "sk-ant-FICTIONAL-not-a-real-key-0000"
        env = self.root / "fake.env"
        env.write_text("ANTHROPIC_API_KEY=%s\n" % secret, encoding="utf-8")
        # 키는 있지만 원문이 없으면 모델을 부르기 전에 끝난다 (네트워크 없음)
        paths.source_text_path("fict-nose", self.root).unlink()
        out, err = io.StringIO(), io.StringIO()
        code = sources.main(["--data-root", str(self.root), "--list", str(self.list_path), "--env", str(env)],
                            out=out, err=err, today=TODAY)
        self.assertEqual(code, 1)
        self.assertNotIn(secret, out.getvalue() + err.getvalue())

    def test_injected_client(self):
        t = fake_client.FakeTransport(token_count=500)
        client = model_client.ModelClient(t, data_root=self.root, config=CONFIG)
        code = sources.main(["--data-root", str(self.root), "--list", str(self.list_path),
                             "--env", str(self.env_path)], client=client, out=io.StringIO(), err=io.StringIO(),
                            today=TODAY)
        self.assertEqual(code, 0)
        self.assertEqual(len(t.requests), 1)


class CheckReadyTest(SourcesBase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.run_cmd(count=2000), 0)
        self.assertEqual(self.ready(), (True, None))

    def test_fewer_saved_texts_than_approved(self):
        paths.source_text_path("fict-eyelid", self.root).unlink()
        ok, reason = self.ready()
        self.assertFalse(ok)
        self.assertEqual(reason, "%s: fict-eyelid" % sources.REASON_MISSING_TEXT)

    def test_changed_hash(self):
        self.save_text("fict-general", "FICTIONAL 바뀐 글\n")
        ok, reason = self.ready()
        self.assertFalse(ok)
        self.assertTrue(reason.startswith(sources.REASON_HASH_MISMATCH))

    def test_list_hash_changed_too(self):
        # 원문과 목록 해시를 함께 바꾸면 원문 검사는 통과하지만 기록은 다른 목록 것이다
        new = "FICTIONAL 새 글\n"
        self.save_text("fict-general", new)
        self.entries[3] = entry("fict-general", text=new)
        self.write_list()
        self.assertEqual(self.ready(), (False, sources.REASON_OTHER_LIST))

    def test_no_record(self):
        self.record_path().unlink()
        self.assertEqual(self.ready(), (False, sources.REASON_NO_CHECK))

    def test_broken_record(self):
        self.record_path().write_text("{broken", encoding="utf-8")
        ok, reason = self.ready()
        self.assertFalse(ok)
        self.assertTrue(reason.startswith(sources.REASON_BAD_CHECK))

    def test_entry_approved_after_record(self):
        self.entries[1]["approved"] = True   # fict-unapproved 를 나중에 승인
        self.write_list()
        self.assertEqual(self.ready(), (False, sources.REASON_OTHER_LIST))
        # 명령을 다시 돌리면 다시 준비됨
        self.assertEqual(self.run_cmd(count=3000), 0)
        self.assertEqual(self.ready(), (True, None))

    def test_record_over_limit(self):
        rec = json.loads(self.record_path().read_text(encoding="utf-8"))
        rec["total_tokens"] = LIMIT
        self.record_path().write_text(json.dumps(rec), encoding="utf-8")
        ok, reason = self.ready()
        self.assertFalse(ok)
        self.assertTrue(reason.startswith(sources.REASON_OVER_LIMIT))

    def test_bad_list(self):
        self.list_path.write_text("[]", encoding="utf-8")
        ok, reason = self.ready()
        self.assertFalse(ok)
        self.assertTrue(reason.startswith(sources.REASON_BAD_LIST))


if __name__ == "__main__":
    unittest.main()

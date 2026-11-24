"""edit LoRA 학습 기록과 unit 상한 (T4, 스펙 "Training record", Seam 3 AC-3.3, AC-3.4).

요약 파일과 기록은 모두 임시 폴더의 가짜(fictional) 데이터다. 체크포인트 해시도 지어낸 값이다.
커밋된 sim/lora_training_runs.json 과 lora_config.json 은 읽기만 한다.
"""
import copy
import hashlib
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import sim_support  # noqa: F401  (sim/을 sys.path에 넣는다)
from simulator import config, lora_config, lora_runs as lr

CFG = lora_config.load_lora_config()
COMMITTED_BYTES = lr.RUNS_PATH.read_bytes()


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def _summary(name="P-01x9B", **over):
    """노트북 요약 파일 모양의 가짜 dict (FICTIONAL)."""
    target = name[len(lr.PIPELINE_PREFIX):] if name.startswith(lr.PIPELINE_PREFIX) else name
    pinned = CFG["loras"][target]
    s = {
        "config_name": name,
        "config_sha256": _sha("fictional config " + name),
        "ai_toolkit_commit": CFG["ai_toolkit_commit"],
        "base_repo": pinned["base_repo"],
        "base_revision": pinned["base_revision"],
        "steps": 100 if name.startswith(lr.PIPELINE_PREFIX) else 2000,
        "gpu": "NVIDIA A100-SXM4-40GB",
        "started": "2026-11-24T10:00:00+00:00",
        "ended": "2026-11-24T11:30:00+00:00",
        "checkpoints": [
            {"file": "%s_000001000.safetensors" % name, "sha256": _sha("ckpt1 " + name), "size": 123},
            {"file": "%s.safetensors" % name, "sha256": _sha("ckpt2 " + name), "size": 456},
        ],
    }
    s.update(over)
    return s


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lora-runs-test-"))
        # 커밋된 기록의 사본에만 쓴다
        self.record = self.tmp / "lora_training_runs.json"
        # 실제 학습 기록(run)은 빼고 빈 기록으로 시작한다 (진짜 run 이 쌓여도 테스트가 흔들리지 않게)
        doc = json.loads(COMMITTED_BYTES)
        doc["runs"] = []
        self.record.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        # 커밋된 기록은 절대 바뀌면 안 된다
        self.assertEqual(lr.RUNS_PATH.read_bytes(), COMMITTED_BYTES)

    def write_summary(self, s):
        self.n += 1
        p = self.tmp / ("run-summary-%d.json" % self.n)
        p.write_text(json.dumps(s), encoding="utf-8")
        return p

    def cli(self, *argv):
        out = io.StringIO()
        lines = []
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = lr.main(list(argv) + ["--record", str(self.record)], say=lines.append)
        return code, lines

    def add(self, s, before, after, *extra):
        p = self.write_summary(s)
        return self.cli("add", str(p), "--units-before", str(before), "--units-after", str(after), *extra)

    def reviewed_check(self, before=500, after=495):
        code, out = self.add(_summary("pipeline-check-P-01x9B"), before, after)
        self.assertEqual(code, 0, out)
        code, out = self.cli("review-check", "--note", "fictional: loaded in mflux, face-05 changed")
        self.assertEqual(code, 0, out)

    def doc(self):
        return json.loads(self.record.read_text(encoding="utf-8"))


class CommittedRecordTest(unittest.TestCase):
    # 커밋된 기록에는 진짜 run 이 쌓인다: 비어 있는지가 아니라 올바른지만 본다
    def test_committed_record_validates(self):
        doc = lr.load_runs()   # 검사를 통과해야 읽힌다
        self.assertIsInstance(doc["runs"], list)
        self.assertIn("UNVERIFIED", doc["_note"])
        self.assertIn(lr.COLAB_FAQ, doc["_note"])

    def test_committed_status_shows_used_of_cap(self):
        doc = lr.load_runs()
        lines = lr.status_lines(doc, CFG)
        # 첫 줄 = 기록된 run 들의 unit 합 / 상한
        self.assertEqual(lines[0], "units used: %s / 400 units" % lr._num(lr.units_used(doc)))


class UnitCapTest(Base):
    def test_status_sums_units_against_cap(self):
        # AC-3.3: 잔액 490->485, 485->454.5, 454.5->434.5 => 5 + 30.5 + 20 = 55.5
        self.reviewed_check(490, 485)
        self.assertEqual(self.add(_summary("P-01x9B"), 485, 454.5, "--kind", "full")[0], 0)
        self.assertEqual(self.add(_summary("P-03x4B"), 454.5, 434.5, "--kind", "full")[0], 0)
        code, lines = self.cli("status")
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[0], "units used: 55.5 / 400 units")
        self.assertEqual(lr.units_used(self.doc()), 55.5)
        text = "\n".join(lines)
        # LoRA 마다 run 과 체크포인트가 보인다
        self.assertIn("P-01x9B: 1 run(s), retrains 0 / 1", text)
        self.assertIn("P-03x4B_000001000.safetensors", text)
        self.assertIn("P-01x4B: 0 run(s)", text)

    def test_status_says_when_cap_is_reached(self):
        self.reviewed_check(500, 495)
        self.assertEqual(self.add(_summary("P-01x9B"), 495, 100, "--kind", "full")[0], 0)
        code, lines = self.cli("status")
        self.assertEqual(lines[0], "units used: 400 / 400 units")
        self.assertIn("cap is reached", lines[1])

    def test_balance_after_larger_than_before_is_refused_file_unchanged(self):
        # units 는 Colab 의 남은 잔액: 학습 뒤 잔액이 더 크면 잘못 적은 것
        before = self.record.read_bytes()
        code, out = self.add(_summary("pipeline-check-P-01x9B"), 480, 490)
        self.assertEqual(code, 1)
        self.assertIn("larger", out[-1])
        self.assertEqual(self.record.read_bytes(), before)


class RetrainTest(Base):
    def test_second_retrain_same_lora_refused_file_unchanged(self):
        # AC-3.3
        self.reviewed_check()
        self.assertEqual(self.add(_summary("P-03x9B"), 495, 480, "--kind", "full")[0], 0)
        self.assertEqual(self.add(_summary("P-03x9B"), 480, 465, "--kind", "retrain")[0], 0)
        before = self.record.read_bytes()
        code, out = self.add(_summary("P-03x9B"), 465, 450, "--kind", "retrain")
        self.assertEqual(code, 1)
        self.assertIn("at most 1 retrain", out[-1])
        self.assertEqual(self.record.read_bytes(), before)
        # 다른 LoRA 의 retrain 은 따로 센다
        self.assertEqual(self.add(_summary("P-03x4B"), 465, 450, "--kind", "full")[0], 0)
        self.assertEqual(self.add(_summary("P-03x4B"), 450, 440, "--kind", "retrain")[0], 0)

    def test_retrain_before_full_refused(self):
        self.reviewed_check()
        before = self.record.read_bytes()
        code, out = self.add(_summary("P-01x4B"), 495, 491, "--kind", "retrain")
        self.assertEqual(code, 1)
        self.assertIn("no full run", out[-1])
        self.assertEqual(self.record.read_bytes(), before)

    def test_second_full_refused(self):
        self.reviewed_check()
        self.assertEqual(self.add(_summary("P-01x4B"), 495, 491, "--kind", "full")[0], 0)
        before = self.record.read_bytes()
        code, out = self.add(_summary("P-01x4B"), 491, 488, "--kind", "full")
        self.assertEqual(code, 1)
        self.assertIn("--kind retrain", out[-1])
        self.assertEqual(self.record.read_bytes(), before)

    def test_hand_edited_second_retrain_fails_validation(self):
        self.reviewed_check()
        self.add(_summary("P-03x9B"), 495, 480, "--kind", "full")
        self.add(_summary("P-03x9B"), 480, 465, "--kind", "retrain")
        doc = self.doc()
        extra = copy.deepcopy(doc["runs"][-1])
        extra["id"] = "run-09"
        doc["runs"].append(extra)
        with self.assertRaises(lr.RunRecordError):
            lr.validate(doc, lora_cfg=CFG)


class PipelineGateTest(Base):
    def test_full_before_reviewed_check_refused_then_accepted(self):
        before = self.record.read_bytes()
        code, out = self.add(_summary("P-01x9B"), 500, 490, "--kind", "full")
        self.assertEqual(code, 1)
        self.assertIn("pipeline_check run marked reviewed", out[-1])
        self.assertEqual(self.record.read_bytes(), before)
        # 점검을 적기만 하고 확인 안 하면 여전히 거부
        self.assertEqual(self.add(_summary("pipeline-check-P-01x9B"), 500, 497)[0], 0)
        before = self.record.read_bytes()
        code, out = self.add(_summary("P-01x9B"), 497, 490, "--kind", "full")
        self.assertEqual(code, 1)
        self.assertEqual(self.record.read_bytes(), before)
        code, lines = self.cli("status")
        self.assertIn("NOT reviewed yet", "\n".join(lines))
        # review-check 뒤에는 받아들인다
        code, out = self.cli("review-check", "--note", "fictional: mflux loaded it")
        self.assertEqual(code, 0, out)
        check = self.doc()["runs"][0]
        self.assertEqual((check["kind"], check["lora"], check["reviewed"]), ("pipeline_check", "pipeline-check", True))
        self.assertEqual(check["owner_note"], "fictional: mflux loaded it")
        code, out = self.add(_summary("P-01x9B"), 497, 490, "--kind", "full")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.doc()["runs"][1]["id"], "run-02")

    def test_review_check_needs_a_check_and_a_note(self):
        before = self.record.read_bytes()
        code, out = self.cli("review-check", "--note", "x")
        self.assertEqual(code, 1)
        self.assertIn("no pipeline_check run", out[-1])
        self.add(_summary("pipeline-check-P-01x9B"), 500, 497)
        code, out = self.cli("review-check", "--note", "  ")
        self.assertEqual(code, 1)
        self.assertEqual(self.doc()["runs"][0]["reviewed"], False)
        self.assertNotEqual(self.record.read_bytes(), before)  # 점검 항목은 들어갔다

    def test_pipeline_config_cannot_be_full_and_full_needs_kind(self):
        code, out = self.add(_summary("pipeline-check-P-01x9B"), 500, 497, "--kind", "full")
        self.assertEqual(code, 1)
        self.reviewed_check()
        code, out = self.add(_summary("P-01x9B"), 495, 491)
        self.assertEqual(code, 1)
        self.assertIn("--kind", out[-1])


class SummaryTest(Base):
    def test_lora_flag_when_summary_has_no_config_name(self):
        s = _summary("pipeline-check-P-01x9B")
        del s["config_name"]
        code, out = self.add(s, 500, 498)
        self.assertEqual(code, 1)
        code, out = self.add(s, 500, 498, "--lora", "pipeline-check-P-01x9B")
        self.assertEqual(code, 0, out)
        run = self.doc()["runs"][0]
        self.assertEqual(run["lora"], "pipeline-check")
        # size 같은 요약의 다른 키는 기록에 남지 않는다
        self.assertEqual(sorted(run["checkpoints"][0]), ["file", "sha256"])
        # 요약 이름과 --lora 가 다르면 거부
        code, out = self.add(_summary("pipeline-check-P-01x9B"), 498, 497, "--lora", "pipeline-check-P-03x9B")
        self.assertEqual(code, 1)

    def test_bad_summaries_refused_file_unchanged(self):
        before = self.record.read_bytes()
        bad = [
            _summary("pipeline-check-P-01x9B", base_revision="0" * 40),
            _summary("pipeline-check-P-01x9B", config_name="P-05x9B"),
            _summary("pipeline-check-P-01x9B", config_sha256="abc"),
            _summary("pipeline-check-P-01x9B", ended="2026-11-24T09:00:00+00:00"),
            _summary("pipeline-check-P-01x9B", started="yesterday"),
            _summary("pipeline-check-P-01x9B", steps=0),
        ]
        for s in bad:
            code, out = self.add(s, 500, 499)
            self.assertEqual(code, 1, s)
        s = _summary("pipeline-check-P-01x9B")
        del s["gpu"]
        self.assertEqual(self.add(s, 500, 499)[0], 1)
        self.assertEqual(self.add(_summary("pipeline-check-P-01x9B"), 5, -1)[0], 1)
        self.assertEqual(self.record.read_bytes(), before)


class NoImageDataTest(Base):
    # AC-3.4
    def test_record_holds_no_image_data_or_paths(self):
        self.reviewed_check()
        self.add(_summary("P-01x9B"), 495, 491, "--kind", "full")
        text = self.record.read_text(encoding="utf-8")
        self.assertNotIn(".png", text.lower())
        self.assertNotIn("data:", text)
        self.assertIsNone(lr._BASE64_RE.search(text))
        for run in self.doc()["runs"]:
            for c in run["checkpoints"]:
                self.assertNotIn("/", c["file"])
                self.assertNotIn("\\", c["file"])

    def test_image_data_and_paths_refused(self):
        before = self.record.read_bytes()
        name = "pipeline-check-P-01x9B"
        ck = lambda f: [{"file": f, "sha256": _sha(f)}]  # noqa: E731
        bad = [
            _summary(name, checkpoints=ck("../outside.safetensors")),
            _summary(name, checkpoints=ck("lora/inside.safetensors")),
            _summary(name, checkpoints=ck("/abs/x.safetensors")),
            _summary(name, checkpoints=ck("sample.png")),
            _summary(name, gpu="A100", sample="face-05.png"),
            _summary(name, sample="data:image/png;base64,iVBORw0KGgo="),
            _summary(name, sample="iVBORw0KGgo" + "A" * 300),
        ]
        for s in bad:
            code, out = self.add(s, 500, 499)
            self.assertEqual(code, 1, s)
        self.assertEqual(self.record.read_bytes(), before)

    def test_validate_rejects_image_in_record(self):
        self.reviewed_check()
        doc = self.doc()
        doc["runs"][0]["gpu"] = "see screenshot.png"
        with self.assertRaises(lr.RunRecordError):
            lr.validate(doc, lora_cfg=CFG)
        doc = self.doc()
        doc["runs"][0]["checkpoints"][0]["file"] = "sub/x.safetensors"
        with self.assertRaises(lr.RunRecordError):
            lr.validate(doc, lora_cfg=CFG)


class HandEditedRecordTest(Base):
    """손으로 고친 기록도 validate 가 잡는다."""

    def setUp(self):
        super().setUp()
        self.reviewed_check()

    def test_balance_going_up_rejected(self):
        doc = self.doc()
        doc["runs"][0]["units_after"] = doc["runs"][0]["units_before"] + 1
        with self.assertRaises(lr.RunRecordError):
            lr.validate(doc, lora_cfg=CFG)

    def test_non_finite_units_rejected(self):
        for bad in (float("inf"), float("nan")):
            doc = self.doc()
            doc["runs"][0]["units_before"] = bad
            with self.assertRaises(lr.RunRecordError):
                lr.validate(doc, lora_cfg=CFG)
        # json 이 읽는 Infinity 글자도 같다
        text = self.record.read_text(encoding="utf-8").replace('"units_before": 500', '"units_before": Infinity')
        self.assertIn("Infinity", text)
        with self.assertRaises(lr.RunRecordError):
            lr.validate(json.loads(text), lora_cfg=CFG)

    def test_checkpoint_with_extra_key_rejected(self):
        doc = self.doc()
        doc["runs"][0]["checkpoints"][0]["path"] = "lora/x.safetensors"
        with self.assertRaises(lr.RunRecordError):
            lr.validate(doc, lora_cfg=CFG)

    def test_note_mentioning_data_is_fine(self):
        # "data:" 라는 말만으로는 이미지가 아니다
        doc = self.doc()
        doc["runs"][0]["owner_note"] = "fictional: training data: fine"
        lr.validate(doc, lora_cfg=CFG)
        doc["runs"][0]["owner_note"] = "see data:image/png;base64,AAAA"
        with self.assertRaises(lr.RunRecordError):
            lr.validate(doc, lora_cfg=CFG)

    def test_review_note_with_data_word_accepted_by_cli(self):
        self.add(_summary("pipeline-check-P-03x9B"), 495, 494)
        code, out = self.cli("review-check", "--note", "fictional: training data: fine")
        self.assertEqual(code, 0, out)


class ValidateShapeTest(unittest.TestCase):
    def test_bad_top_level(self):
        for doc in ([], {"runs": []}, {"_note": "x", "runs": {}}, {"_note": "x", "runs": [], "extra": 1}):
            with self.assertRaises(config.ConfigError):
                lr.validate(doc, lora_cfg=CFG)

    def test_usage_error_returns_2(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(lr.main(["add"], say=lambda *_: None), 2)


if __name__ == "__main__":
    unittest.main()

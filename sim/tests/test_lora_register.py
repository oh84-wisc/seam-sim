"""모델 등록부의 edit LoRA 항목과 Colab 전용 모델 (T3, 스펙 Seam 3).

체크포인트 파일은 모두 임시 폴더에 만든 가짜(fictional) 바이트다. sim/models/ 는 읽지 않는다.
커밋된 등록부와 lora_config.json 은 읽기만 한다.
"""
import copy
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import sim_support  # noqa: F401  (sim/을 sys.path에 넣는다)
from simulator import config, lora_config, lora_register as lr, measure

CFG = lora_config.load_lora_config()
METHODS = lr._load_methods()
COMMITTED = json.loads(measure.DEFAULT_REGISTER_PATH.read_text(encoding="utf-8"))
FAKE = b"fictional LoRA checkpoint bytes for tests\n"
FAKE2 = b"another fictional checkpoint\n" * 3


def _sha(b):
    return hashlib.sha256(b).hexdigest()


def _doc_with(entries):
    """커밋된 등록부 사본에 가짜 edit_loras 를 넣는다 (파일에는 쓰지 않음)."""
    doc = copy.deepcopy(COMMITTED)
    doc["edit_loras"] = entries
    return doc


def _entry(**over):
    e = {
        "kind": "edit_lora",
        "base_model_folder": "flux2-klein-9b-4bit",
        "base_method": "FLUX2K9",
        "visible_change": "P-01",
        "source": lr.LORA_SOURCE,
        "license": COMMITTED["colab_only"]["flux2-klein-base-9b"]["license"],
        "run_summary": "run-summary.json",
        "checkpoints": [{"file": "step-500.safetensors", "size": len(FAKE), "sha256": _sha(FAKE)},
                        {"file": "step-1000.safetensors", "size": len(FAKE2), "sha256": _sha(FAKE2)}],
    }
    e.update(over)
    return e


def _validate(doc):
    return lr.validate_edit_loras(doc, methods=METHODS, lora_cfg=CFG)


class TmpModels(unittest.TestCase):
    """임시 models 폴더에 가짜 LoRA 폴더 하나를 만든다."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "models"
        self.folder = "lora-P-01x9B"
        d = self.root / self.folder
        d.mkdir(parents=True)
        (d / "step-500.safetensors").write_bytes(FAKE)
        (d / "step-1000.safetensors").write_bytes(FAKE2)
        (d / "run-summary.json").write_text('{"note": "fictional"}', encoding="utf-8")
        self.doc = _doc_with({self.folder: _entry()})

    def tearDown(self):
        self._tmp.cleanup()


class CheckLoraTest(TmpModels):
    # AC-3.1
    def test_matching_entry_passes(self):
        _validate(self.doc)
        self.assertEqual(lr.check_lora(self.doc, self.folder, "step-500.safetensors", self.root), [])
        self.assertEqual(lr.check_register(self.doc, self.root), [])
        p = lr.require_lora(self.doc, "P-01", "FLUX2K9", self.folder, "step-1000.safetensors", self.root)
        self.assertEqual(p.name, "step-1000.safetensors")
        self.assertTrue(p.is_absolute())

    def test_missing_file_reported_by_name(self):
        (self.root / self.folder / "step-500.safetensors").unlink()
        probs = lr.check_lora(self.doc, self.folder, "step-500.safetensors", self.root)
        self.assertEqual([p["problem"] for p in probs], ["missing"])
        self.assertIn("step-500.safetensors", probs[0]["message"])
        self.assertEqual(probs[0]["error_key"], "error.E_LORA_MISSING")
        self.assertEqual(probs[0]["params"], {"file": "step-500.safetensors"})
        all_probs = lr.check_register(self.doc, self.root)
        self.assertEqual(len(all_probs), 1)
        with self.assertRaises(lr.LoraMissing) as cm:
            lr.require_lora(self.doc, "P-01", "FLUX2K9", self.folder, "step-500.safetensors", self.root)
        self.assertEqual(cm.exception.error_key, "error.E_LORA_MISSING")
        self.assertEqual(cm.exception.params, {"file": "step-500.safetensors"})

    def test_wrong_hash_reported_by_name(self):
        # 크기는 같고 내용만 다른 파일
        bad = bytes(reversed(FAKE))
        (self.root / self.folder / "step-500.safetensors").write_bytes(bad)
        probs = lr.check_lora(self.doc, self.folder, "step-500.safetensors", self.root)
        self.assertEqual([p["problem"] for p in probs], ["hash"])
        self.assertIn("step-500.safetensors", probs[0]["message"])
        self.assertEqual(probs[0]["error_key"], "error.E_LORA_HASH")
        with self.assertRaises(lr.LoraHashMismatch) as cm:
            lr.require_lora(self.doc, "P-01", "FLUX2K9", self.folder, "step-500.safetensors", self.root)
        self.assertEqual(cm.exception.params, {"file": "step-500.safetensors"})

    def test_size_differs_is_hash_problem(self):
        (self.root / self.folder / "step-1000.safetensors").write_bytes(FAKE2 + b"x")
        probs = lr.check_lora(self.doc, self.folder, "step-1000.safetensors", self.root)
        self.assertEqual(probs[0]["problem"], "hash")
        self.assertIn("size", probs[0]["message"])

    def test_not_registered(self):
        probs = lr.check_lora(self.doc, "no-such-lora", "step-500.safetensors", self.root)
        self.assertEqual(probs[0]["problem"], "not_registered")
        self.assertEqual(probs[0]["error_key"], "error.E_LORA_NOT_REGISTERED")
        probs = lr.check_lora(self.doc, self.folder, "step-9.safetensors", self.root)
        self.assertEqual(probs[0]["problem"], "not_registered")

    def test_missing_run_summary_reported(self):
        (self.root / self.folder / "run-summary.json").unlink()
        probs = lr.check_register(self.doc, self.root)
        self.assertEqual([p["problem"] for p in probs], ["missing_run_summary"])


class FindCheckpointTest(TmpModels):
    def test_found(self):
        e, c = lr.find_checkpoint(self.doc, "P-01", "FLUX2K9", self.folder, "step-500.safetensors")
        self.assertEqual(e["visible_change"], "P-01")
        self.assertEqual(c["sha256"], _sha(FAKE))

    def test_wrong_change(self):
        with self.assertRaises(lr.LoraWrongChange) as cm:
            lr.find_checkpoint(self.doc, "P-03", "FLUX2K9", self.folder, "step-500.safetensors")
        self.assertEqual(cm.exception.error_key, "error.E_LORA_WRONG_CHANGE")
        self.assertEqual(cm.exception.params, {"expected": "P-01", "vc": "P-03"})
        self.assertIsInstance(cm.exception, lr.LoraCheckError)

    def test_wrong_base_or_unknown(self):
        for args in (("P-01", "FLUX2K4", self.folder, "step-500.safetensors"),
                     ("P-01", "FLUX2K9", "other-folder", "step-500.safetensors"),
                     ("P-01", "FLUX2K9", self.folder, "nope.safetensors")):
            with self.subTest(args=args), self.assertRaises(lr.LoraNotRegistered) as cm:
                lr.find_checkpoint(self.doc, *args)
            self.assertEqual(cm.exception.error_key, "error.E_LORA_NOT_REGISTERED")
        with self.assertRaises(lr.LoraNotRegistered):
            lr.require_lora(self.doc, "P-01", "FLUX2K4", self.folder, "step-500.safetensors", self.root)


class ValidateEditLorasTest(unittest.TestCase):
    def assertRejected(self, entry, field_part, key="lora-x"):
        with self.assertRaises(lr.LoraRegisterError) as cm:
            _validate(_doc_with({key: entry}))
        self.assertIn(field_part, cm.exception.field)
        self.assertIsInstance(cm.exception, config.ConfigError)

    def test_valid_entry(self):
        out = _validate(_doc_with({"lora-x": _entry()}))
        self.assertEqual(list(out), ["lora-x"])

    # AC-3.2
    def test_required_fields(self):
        for field in ("base_model_folder", "visible_change", "license", "checkpoints", "kind",
                      "base_method", "source", "run_summary"):
            e = _entry()
            del e[field]
            with self.subTest(field=field):
                self.assertRejected(e, field)
        self.assertRejected(_entry(checkpoints=[]), "checkpoints")
        self.assertRejected(_entry(license=""), "license")

    def test_checkpoint_needs_size_and_hash(self):
        for drop in ("size", "sha256", "file"):
            e = _entry()
            del e["checkpoints"][0][drop]
            with self.subTest(drop=drop):
                self.assertRejected(e, "checkpoints[0]")
        self.assertRejected(_entry(checkpoints=[{"file": "a.safetensors", "size": 3, "sha256": "abc"}]), "sha256")
        self.assertRejected(_entry(checkpoints=[{"file": "a.safetensors", "size": True, "sha256": _sha(FAKE)}]),
                            "size")
        dup = {"file": "a.safetensors", "size": 3, "sha256": _sha(FAKE)}
        self.assertRejected(_entry(checkpoints=[dup, dict(dup)]), "checkpoints[1]")

    def test_wrong_values(self):
        self.assertRejected(_entry(kind="model"), "kind")
        self.assertRejected(_entry(visible_change="P-06"), "visible_change")
        self.assertRejected(_entry(base_method="QWEN21"), "base_method")
        self.assertRejected(_entry(base_model_folder="no-such-folder"), "base_model_folder")
        # 9B 방법인데 4B 모델 폴더: methods.json 과 맞지 않는다
        self.assertRejected(_entry(base_model_folder="flux2-klein-4b-4bit"), "base_model_folder")
        self.assertRejected(_entry(source="downloaded from somewhere"), "source")
        # 라이선스는 klein-base 9B 의 것을 따라야 한다
        self.assertRejected(_entry(license="Apache-2.0"), "license")

    def test_4b_entry(self):
        e = _entry(base_model_folder="flux2-klein-4b-4bit", base_method="FLUX2K4", visible_change="P-03",
                   license=COMMITTED["colab_only"]["flux2-klein-base-4b"]["license"])
        _validate(_doc_with({"lora-p03-4b": e}))

    # AC-3.4: 모델 폴더 밖 경로 금지
    def test_paths_stay_inside_models_folder(self):
        for bad in ("../step.safetensors", "/abs/step.safetensors", "sub/step.safetensors",
                    "..\\step.safetensors", "..safetensors", "step.bin"):
            e = _entry(checkpoints=[{"file": bad, "size": 3, "sha256": _sha(FAKE)}])
            with self.subTest(file=bad):
                self.assertRejected(e, "file")
        for bad_key in ("../outside", "/abs", "a/b", "..", "sdxl-inpaint"):
            with self.subTest(key=bad_key):
                self.assertRejected(_entry(), "edit_loras", key=bad_key)
        self.assertRejected(_entry(run_summary="../run.json"), "run_summary")
        self.assertRejected(_entry(run_summary="/tmp/run.json"), "run_summary")

    # AC-3.4: 이미지 데이터 금지
    def test_no_image_data(self):
        self.assertRejected(_entry(preview="data:image/png;base64,iVBORw0KGgo="), "preview")
        self.assertRejected(_entry(preview="A" * 5000), "preview")
        self.assertRejected(_entry(sample="face-05-front.png"), "sample")
        self.assertRejected(_entry(run_summary="summary.png"), "run_summary")


class ValidateColabOnlyTest(unittest.TestCase):
    def test_committed_passes_with_config(self):
        out = lr.validate_colab_only(COMMITTED, lora_cfg=CFG)
        self.assertEqual(set(out), {"flux2-klein-base-4b", "flux2-klein-base-9b"})

    def test_rejects_files_status_revision(self):
        for key, value, field in (("files", [{"path": "x.safetensors"}], "files"),
                                  ("status", "on_disk", "status"),
                                  ("revision", "main", "revision"),
                                  ("license", "", "license")):
            doc = copy.deepcopy(COMMITTED)
            doc["colab_only"]["flux2-klein-base-9b"][key] = value
            with self.subTest(key=key), self.assertRaises(lr.LoraRegisterError) as cm:
                lr.validate_colab_only(doc)
            self.assertIn(field, cm.exception.field)

    def test_revision_must_match_lora_config(self):
        doc = copy.deepcopy(COMMITTED)
        doc["colab_only"]["flux2-klein-base-4b"]["revision"] = "0" * 40
        lr.validate_colab_only(doc)   # 설정 없이는 모양만 본다
        with self.assertRaises(lr.LoraRegisterError):
            lr.validate_colab_only(doc, lora_cfg=CFG)
        del doc["colab_only"]["flux2-klein-base-4b"]
        with self.assertRaises(lr.LoraRegisterError):
            lr.validate_colab_only(doc, lora_cfg=CFG)


class CommittedRegisterTest(unittest.TestCase):
    def test_measure_still_loads(self):
        reg = measure.load_register()
        self.assertNotIn("colab_only", reg)
        self.assertIn("flux2-klein-9b-4bit", reg)

    def test_colab_only_klein_base(self):
        sec = lr._entries(COMMITTED["colab_only"])
        by_repo = {e["repo"]: e for e in sec.values()}
        for model in ("4B", "9B"):
            m = CFG["models"][model]
            with self.subTest(model=model):
                e = by_repo[m["base_repo"]]
                self.assertRegex(e["revision"], r"^[0-9a-f]{40}$")
                self.assertEqual(e["revision"], m["base_revision"])
                self.assertTrue(e["license"].strip())
                self.assertTrue(e["license_note"].strip())
                self.assertEqual(e["status"], "colab_only")
                self.assertEqual(e["files"], [])
                self.assertEqual(e["source"], "https://huggingface.co/" + m["base_repo"])

    # 커밋된 등록부에는 진짜 LoRA 가 쌓인다: 비어 있는지가 아니라 올바른지만 본다
    # (체크포인트 파일은 git 밖 sim/models/ 에 있어서, 파일 확인은 하지 않는다)
    def test_edit_loras_valid(self):
        self.assertIsInstance(COMMITTED["edit_loras"], dict)
        got = lr.validate_edit_loras(COMMITTED)
        self.assertEqual(set(got), set(COMMITTED["edit_loras"]))
        lr.load_lora_register()   # 전체 검사를 통과해야 읽힌다


class AddTest(TmpModels):
    def setUp(self):
        super().setUp()
        self.reg_path = Path(self._tmp.name) / "model_register.json"
        # 진짜 등록된 LoRA 는 빼고 빈 edit_loras 로 시작한다 (그 파일들은 임시 폴더에 없다)
        start = copy.deepcopy(COMMITTED)
        start["edit_loras"] = {}
        self.reg_path.write_text(json.dumps(start, indent=2), encoding="utf-8")

    def _add(self, *extra):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = lr.main(["--register", str(self.reg_path), "--models-root", str(self.root), *extra])
        return code, out.getvalue()

    def test_add_writes_matching_entry(self):
        code, out = self._add("add", self.folder, "--change", "P-01", "--base", "FLUX2K9")
        self.assertEqual(code, 0, out)
        doc = json.loads(self.reg_path.read_text(encoding="utf-8"))
        e = doc["edit_loras"][self.folder]
        self.assertEqual(e["kind"], "edit_lora")
        self.assertEqual(e["base_model_folder"], "flux2-klein-9b-4bit")
        self.assertEqual(e["visible_change"], "P-01")
        self.assertEqual(e["license"], COMMITTED["colab_only"]["flux2-klein-base-9b"]["license"])
        got = {c["file"]: (c["size"], c["sha256"]) for c in e["checkpoints"]}
        self.assertEqual(got, {"step-500.safetensors": (len(FAKE), _sha(FAKE)),
                               "step-1000.safetensors": (len(FAKE2), _sha(FAKE2))})
        # models 부분은 그대로, 전체 검사 통과, 파일 확인도 통과
        self.assertEqual(doc["models"], COMMITTED["models"])
        loaded = lr.load_lora_register(self.reg_path, methods=METHODS, lora_cfg=CFG)
        self.assertEqual(lr.check_register(loaded, self.root), [])
        self.assertEqual(measure.load_register(self.reg_path), measure.load_register())
        code, out = self._add("check")
        self.assertEqual(code, 0, out)
        # 같은 폴더를 다시 넣으면 --replace 없이는 거부
        code, out = self._add("add", self.folder, "--change", "P-01", "--base", "FLUX2K9")
        self.assertEqual(code, 1)
        self.assertIn("--replace", out)
        code, _ = self._add("add", self.folder, "--change", "P-01", "--base", "FLUX2K9", "--replace")
        self.assertEqual(code, 0)

    def test_add_refuses_unknown_base_or_change(self):
        before = self.reg_path.read_text(encoding="utf-8")
        for args in (("--change", "P-01", "--base", "QWEN21"),
                     ("--change", "P-01", "--base", "FLUX2K4L"),
                     ("--change", "P-06", "--base", "FLUX2K9"),
                     ("--change", "p-01", "--base", "FLUX2K9")):
            with self.subTest(args=args):
                code, out = self._add("add", self.folder, *args)
                self.assertEqual(code, 1)
                self.assertIn("unknown", out)
        with self.assertRaises(lr.AddError):
            lr.add(self.folder, "P-03", "FLUX2K8", register_path=self.reg_path, models_root=self.root)
        self.assertEqual(self.reg_path.read_text(encoding="utf-8"), before)

    def test_add_refuses_bad_folder(self):
        before = self.reg_path.read_text(encoding="utf-8")
        for folder in ("../models", "no-such-folder"):
            with self.subTest(folder=folder):
                code, out = self._add("add", folder, "--change", "P-01", "--base", "FLUX2K9")
                self.assertEqual(code, 1)
        empty = self.root / "empty-lora"
        empty.mkdir()
        (empty / "run-summary.json").write_text("{}", encoding="utf-8")
        code, out = self._add("add", "empty-lora", "--change", "P-01", "--base", "FLUX2K9")
        self.assertEqual(code, 1)
        self.assertIn(".safetensors", out)
        code, out = self._add("add", self.folder, "--change", "P-01", "--base", "FLUX2K9",
                              "--run-summary", "missing.json")
        self.assertEqual(code, 1)
        self.assertEqual(self.reg_path.read_text(encoding="utf-8"), before)

    def test_check_reports_problems(self):
        self._add("add", self.folder, "--change", "P-01", "--base", "FLUX2K9")
        (self.root / self.folder / "step-500.safetensors").write_bytes(bytes(reversed(FAKE)))
        code, out = self._add("check")
        self.assertEqual(code, 1)
        self.assertIn("step-500.safetensors", out)

    def test_options_after_command(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = lr.main(["add", self.folder, "--change", "P-03", "--base", "FLUX2K4",
                            "--register", str(self.reg_path), "--models-root", str(self.root)])
        self.assertEqual(code, 0, out.getvalue())
        doc = json.loads(self.reg_path.read_text(encoding="utf-8"))
        self.assertEqual(doc["edit_loras"][self.folder]["base_model_folder"], "flux2-klein-4b-4bit")

    def test_usage_error(self):
        code, _ = self._add("add", self.folder)   # --change, --base 없음
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()

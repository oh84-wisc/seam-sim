"""T6 테스트: 편집 LoRA 방법과 LoRA 셀의 검사, 고정(freeze), 새 버전 규칙 (edit-LoRA 스펙 AC-2.3, AC-2.4, 이야기 34).

설정은 임시 폴더의 사본만 쓴다. LoRA 방법, LoRA 셀, 체크포인트 이름은 모두 가상(FICTIONAL)이다.
진짜 sim/methods.json, sim/cells.json 은 읽기만 한다. 모델이나 가중치는 읽지 않는다.
"""
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, SIM_DIR, copy_config_dir

from simulator import cells, config

LORA_METHOD = "FLUX2K9L"
BASE_METHOD = "FLUX2K9"
LORA_CELL = "P-01.%s" % LORA_METHOD
PLAIN_CELL = "P-01.%s" % BASE_METHOD
CKPT = {"folder": "fictional-lora-p01-9b", "file": "fictional_000400.safetensors"}
CKPT2 = {"folder": "fictional-lora-p01-9b", "file": "fictional_000800.safetensors"}


def lora_method(methods_doc, base=BASE_METHOD, **changes):
    """바탕 방법을 그대로 베낀 가상 LoRA 방법 (edit_lora: true, base_method)."""
    m = copy.deepcopy(methods_doc["methods"][base])
    m.update(edit_lora=True, base_method=base, settings_source=FICTIONAL)
    m.update(changes)
    return m


def lora_cell(cells_doc, checkpoint=None, strength=None, frozen=False):
    """P-01 의 바탕 방법 셀을 베낀 가상 LoRA 셀 (버전 1)."""
    base = next(c for c in cells_doc["cells"] if c["cell"] == PLAIN_CELL)
    c = copy.deepcopy(base)
    c.update(cell=LORA_CELL, method=LORA_METHOD, version=1, prompt_source=FICTIONAL,
             profile_prompt_source=FICTIONAL, dropped=False, frozen=frozen,
             frozen_at="2026-11-23" if frozen else None,
             lora_checkpoint=checkpoint, lora_strength=strength)
    return c


# 진짜 설정 파일 바이트 (모듈 끝에서 바뀌지 않았는지 본다)
REAL_FILES = {}


def setUpModule():
    for name in ("methods.json", "cells.json"):
        REAL_FILES[name] = (SIM_DIR / name).read_bytes()


def tearDownModule():
    for name, data in REAL_FILES.items():
        if (SIM_DIR / name).read_bytes() != data:
            raise AssertionError("test_lora_cells changed the real sim/%s" % name)


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


class LoraConfigBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lora-cells-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        copy_config_dir(self.tmp)
        self.methods_path = self.tmp / "methods.json"
        self.cells_path = self.tmp / "cells.json"
        self.vcs = config.load_visible_changes(self.tmp / "visible_changes.json")
        mdoc = read(self.methods_path)
        mdoc["methods"][LORA_METHOD] = lora_method(mdoc)
        self.methods_path.write_text(json.dumps(mdoc, ensure_ascii=False), encoding="utf-8")
        self.mdoc = mdoc
        self.ms = config.validate_methods(mdoc, self.vcs)
        # 진짜 cells.json 에는 이제 FLUX2K9L 셀이 있다 (T8): 가상 셀과 겹치지 않게 사본에서 먼저 뺀다
        cdoc = read(self.cells_path)
        cdoc["cells"] = [c for c in cdoc["cells"] if c["method"] != LORA_METHOD]
        cells.save_doc(cdoc, self.cells_path)

    def write_cell(self, **kw):
        """임시 cells.json 에 LoRA 셀 하나를 더한다 (cells.save_doc 로, 검사를 거쳐서)."""
        doc = read(self.cells_path)
        doc["cells"].append(lora_cell(doc, **kw))
        cells.save_doc(doc, self.cells_path)
        return doc

    def cells_doc_with(self, cell):
        doc = read(self.cells_path)
        doc["cells"].append(cell)
        return doc

    def assert_cells_rejected(self, doc, field_part):
        with self.assertRaises(config.ConfigError) as cm:
            config.validate_cells(doc, self.vcs, self.ms)
        self.assertIn(field_part, cm.exception.field)


class CommittedConfigTest(unittest.TestCase):
    def test_committed_configs_still_validate(self):
        vcs = config.load_visible_changes()
        ms = config.load_methods(visible_changes=vcs)
        cs = config.load_cells(visible_changes=vcs, methods=ms)
        self.assertTrue(cs)
        for mid, m in ms.items():
            self.assertEqual(config.is_lora_method(m), bool(m.get("edit_lora")), mid)


class LoraMethodValidationTest(LoraConfigBase):
    def test_lora_method_matching_base_is_accepted(self):
        self.assertTrue(config.is_lora_method(self.ms[LORA_METHOD]))
        self.assertFalse(config.is_lora_method(self.ms[BASE_METHOD]))

    def test_shared_settings_must_equal_base(self):
        for key, bad in (("steps", 8), ("guidance", 2.5), ("working_size", 512), ("whole_photo", False),
                         ("colour_match", False), ("model_folder", "other-folder"), ("quantization", "8bit")):
            with self.subTest(key=key):
                doc = copy.deepcopy(self.mdoc)
                doc["methods"][LORA_METHOD][key] = bad
                with self.assertRaises(config.ConfigError) as cm:
                    config.validate_methods(doc, self.vcs)
                self.assertEqual(cm.exception.field, "methods.%s.%s" % (LORA_METHOD, key))

    def test_shared_setting_missing_on_one_side_is_rejected(self):
        doc = copy.deepcopy(self.mdoc)
        del doc["methods"][LORA_METHOD]["colour_match"]
        with self.assertRaises(config.ConfigError):
            config.validate_methods(doc, self.vcs)

    def test_bad_base_method(self):
        cases = {
            "missing": lambda m: m.pop("base_method"),
            "unknown": lambda m: m.update(base_method="ZZ"),
            "self": lambda m: m.update(base_method=LORA_METHOD),
            "not a string": lambda m: m.update(base_method=3),
        }
        for name, change in cases.items():
            with self.subTest(case=name):
                doc = copy.deepcopy(self.mdoc)
                change(doc["methods"][LORA_METHOD])
                with self.assertRaises(config.ConfigError) as cm:
                    config.validate_methods(doc, self.vcs)
                self.assertEqual(cm.exception.field, "methods.%s.base_method" % LORA_METHOD)

    def test_base_method_cannot_be_lora_method(self):
        doc = copy.deepcopy(self.mdoc)
        doc["methods"]["FLUX2K9LL"] = lora_method(doc, base=BASE_METHOD)
        doc["methods"]["FLUX2K9LL"]["base_method"] = LORA_METHOD
        with self.assertRaises(config.ConfigError) as cm:
            config.validate_methods(doc, self.vcs)
        self.assertIn("must not be an edit_lora method", str(cm.exception))

    def test_edit_lora_must_be_bool_and_base_method_needs_it(self):
        doc = copy.deepcopy(self.mdoc)
        doc["methods"][LORA_METHOD]["edit_lora"] = "yes"
        with self.assertRaises(config.ConfigError) as cm:
            config.validate_methods(doc, self.vcs)
        self.assertEqual(cm.exception.field, "methods.%s.edit_lora" % LORA_METHOD)
        for flag in (False, None):
            with self.subTest(flag=flag):
                doc = copy.deepcopy(self.mdoc)
                m = doc["methods"][LORA_METHOD]
                if flag is None:
                    del m["edit_lora"]
                else:
                    m["edit_lora"] = False
                with self.assertRaises(config.ConfigError) as cm:
                    config.validate_methods(doc, self.vcs)
                self.assertEqual(cm.exception.field, "methods.%s.base_method" % LORA_METHOD)


class LoraCellValidationTest(LoraConfigBase):
    """AC-2.3"""

    def test_valid_lora_cells(self):
        doc = read(self.cells_path)
        for kw in ({}, {"checkpoint": CKPT}, {"strength": 0.8}, {"checkpoint": CKPT, "strength": 1},
                   {"checkpoint": CKPT, "strength": 1.25, "frozen": True}):
            with self.subTest(kw=kw):
                config.validate_cells(self.cells_doc_with(lora_cell(doc, **kw)), self.vcs, self.ms)

    def test_lora_cell_without_fields_is_rejected(self):
        doc = read(self.cells_path)
        for k in cells.LORA_FIELDS:
            with self.subTest(missing=k):
                c = lora_cell(doc, checkpoint=CKPT, strength=1.0)
                del c[k]
                d = self.cells_doc_with(c)
                with self.assertRaises(config.ConfigError) as cm:
                    config.validate_cells(d, self.vcs, self.ms)
                self.assertTrue(cm.exception.field.endswith("." + k))
                self.assertEqual(cm.exception.problem, "missing field")

    def test_non_lora_cell_with_fields_is_rejected(self):
        for k, v in (("lora_checkpoint", CKPT), ("lora_strength", 1.0),
                     ("lora_checkpoint", None), ("lora_strength", None)):
            with self.subTest(field=k, value=v):
                doc = read(self.cells_path)
                i = next(i for i, c in enumerate(doc["cells"]) if c["cell"] == PLAIN_CELL)
                doc["cells"][i][k] = v
                with self.assertRaises(config.ConfigError) as cm:
                    config.validate_cells(doc, self.vcs, self.ms)
                self.assertEqual(cm.exception.field, "cells[%d].%s" % (i, k))

    def test_strength_must_be_positive_number(self):
        doc = read(self.cells_path)
        for bad in (0, -1, -0.5, "x", "1.0", True, False, float("nan"), float("inf"), [1], {"v": 1}):
            with self.subTest(strength=bad):
                d = self.cells_doc_with(lora_cell(doc, checkpoint=CKPT, strength=bad))
                self.assert_cells_rejected(d, "lora_strength")

    def test_bad_checkpoints(self):
        doc = read(self.cells_path)
        bads = [
            "fictional.safetensors",
            {"folder": "f"},
            {"file": "a.safetensors"},
            dict(CKPT, extra=1),
            {"folder": "", "file": "a.safetensors"},
            {"folder": "../up", "file": "a.safetensors"},
            {"folder": "a/b", "file": "a.safetensors"},
            {"folder": "/abs", "file": "a.safetensors"},
            {"folder": "a\\b", "file": "a.safetensors"},
            {"folder": "..", "file": "a.safetensors"},
            {"folder": "f", "file": "a.bin"},
            {"folder": "f", "file": ".safetensors"},
            {"folder": "f", "file": "sub/a.safetensors"},
            {"folder": "f", "file": "../a.safetensors"},
            {"folder": "f", "file": "/tmp/a.safetensors"},
            {"folder": "f", "file": " a.safetensors"},
            {"folder": 3, "file": "a.safetensors"},
            {"folder": "f", "file": None},
        ]
        for bad in bads:
            with self.subTest(checkpoint=bad):
                d = self.cells_doc_with(lora_cell(doc, checkpoint=bad, strength=1.0))
                self.assert_cells_rejected(d, "lora_checkpoint")

    def test_frozen_lora_cell_needs_both(self):
        doc = read(self.cells_path)
        for kw, field in (({"strength": 1.0}, "lora_checkpoint"), ({"checkpoint": CKPT}, "lora_strength")):
            with self.subTest(kw=kw):
                d = self.cells_doc_with(lora_cell(doc, frozen=True, **kw))
                self.assert_cells_rejected(d, field)


class LoraFreezeAndVersionTest(LoraConfigBase):
    """AC-2.4 와 이야기 34, 38-40"""

    def lora_versions(self):
        return cells.versions_of(cells.load_cells(self.cells_path), LORA_CELL)

    def test_freeze_refuses_null_checkpoint_or_strength(self):
        for kw, missing in (({}, ["lora_checkpoint", "lora_strength"]),
                            ({"strength": 1.0}, ["lora_checkpoint"]),
                            ({"checkpoint": CKPT}, ["lora_strength"])):
            with self.subTest(kw=kw):
                self.setUp()
                self.write_cell(**kw)
                before = self.cells_path.read_bytes()
                with self.assertRaises(cells.LoraNotSetError) as cm:
                    cells.freeze(LORA_CELL, path=self.cells_path, today="2026-11-23")
                self.assertEqual(cm.exception.error_key, "error.E_LORA_NOT_SET")
                self.assertEqual(cm.exception.missing, missing)
                self.assertEqual(cm.exception.cell, LORA_CELL)
                self.assertEqual(self.cells_path.read_bytes(), before)

    def test_error_key_exists_in_strings(self):
        strings = config.load_strings()
        for lang in ("ko", "en"):
            self.assertTrue(strings[lang].get(cells.LoraNotSetError.error_key))

    def test_freeze_fixes_checkpoint_strength_and_prompts(self):
        self.write_cell(checkpoint=CKPT, strength=0.9)
        e = cells.freeze(LORA_CELL, path=self.cells_path, today="2026-11-23")
        self.assertTrue(e["frozen"])
        self.assertEqual(e["frozen_at"], "2026-11-23")
        self.assertEqual(e["version"], 1)
        (v1,) = self.lora_versions()
        self.assertEqual((v1["lora_checkpoint"], v1["lora_strength"]), (CKPT, 0.9))
        self.assertTrue(v1["frozen"])

    def test_change_unfrozen_edits_in_place(self):
        """이야기 34: 고정 전에는 버전 번호가 그대로다."""
        self.write_cell()
        e = cells.change_lora(LORA_CELL, checkpoint=CKPT, path=self.cells_path)
        self.assertEqual((e["version"], e["lora_checkpoint"], e["lora_strength"]), (1, CKPT, None))
        e = cells.change_lora(LORA_CELL, strength=0.75, path=self.cells_path)
        self.assertEqual((e["version"], e["lora_checkpoint"], e["lora_strength"]), (1, CKPT, 0.75))
        e = cells.change_lora(LORA_CELL, checkpoint=CKPT2, strength=1.1, path=self.cells_path)
        self.assertEqual((e["version"], e["lora_checkpoint"], e["lora_strength"]), (1, CKPT2, 1.1))
        # null 로 되돌리기 (주지 않음과 다르다)
        e = cells.change_lora(LORA_CELL, strength=None, path=self.cells_path)
        self.assertEqual((e["lora_checkpoint"], e["lora_strength"]), (CKPT2, None))
        vs = self.lora_versions()
        self.assertEqual(len(vs), 1)
        self.assertEqual(vs[0]["version"], 1)
        self.assertFalse(vs[0]["frozen"])

    def test_change_frozen_adds_new_version_old_entry_unchanged(self):
        for kw, expect in (({"checkpoint": CKPT2}, (CKPT2, 0.9)),
                           ({"strength": 1.2}, (CKPT, 1.2)),
                           ({"checkpoint": CKPT2, "strength": 0.5}, (CKPT2, 0.5))):
            with self.subTest(kw=kw):
                self.setUp()
                self.write_cell(checkpoint=CKPT, strength=0.9)
                cells.freeze(LORA_CELL, path=self.cells_path, today="2026-11-23")
                old_line = self.lora_line(1)
                e = cells.change_lora(LORA_CELL, path=self.cells_path, **kw)
                self.assertEqual(e["version"], 2)
                self.assertFalse(e["frozen"])
                self.assertIsNone(e["frozen_at"])
                self.assertEqual((e["lora_checkpoint"], e["lora_strength"]), expect)
                v1, v2 = self.lora_versions()
                # 옛 항목은 파일에서 한 글자도 바뀌지 않았다
                self.assertEqual(self.lora_line(1), old_line)
                self.assertTrue(v1["frozen"])
                # 두 프롬프트와 출처는 새 버전에 그대로 옮겨졌다
                for k in ("edit_prompt", "prompt_source", "profile_edit_prompt", "profile_prompt_source", "dropped"):
                    self.assertEqual(v2[k], v1[k], k)
                # 새 버전은 다시 고정할 수 있다
                f = cells.freeze(LORA_CELL, path=self.cells_path, today="2026-11-24")
                self.assertEqual((f["version"], f["frozen"]), (2, True))

    def test_change_prompt_on_frozen_lora_cell_carries_lora_fields(self):
        self.write_cell(checkpoint=CKPT, strength=0.9)
        cells.freeze(LORA_CELL, path=self.cells_path, today="2026-11-23")
        e = cells.change_prompt(LORA_CELL, "FICTIONAL new front prompt", path=self.cells_path)
        self.assertEqual((e["version"], e["lora_checkpoint"], e["lora_strength"]), (2, CKPT, 0.9))

    def test_same_value_is_noop(self):
        self.write_cell(checkpoint=CKPT, strength=0.9)
        cells.freeze(LORA_CELL, path=self.cells_path, today="2026-11-23")
        before = self.cells_path.read_bytes()
        e = cells.change_lora(LORA_CELL, checkpoint=dict(CKPT), strength=0.9, path=self.cells_path)
        self.assertEqual(e["version"], 1)
        self.assertEqual(self.cells_path.read_bytes(), before)

    def test_bad_values_and_no_arguments_leave_file_unchanged(self):
        self.write_cell(checkpoint=CKPT, strength=0.9)
        before = self.cells_path.read_bytes()
        for kw in ({}, {"strength": 0}, {"strength": True}, {"strength": "x"}, {"strength": -1},
                   {"checkpoint": {"folder": "..", "file": "a.safetensors"}}, {"checkpoint": "a.safetensors"}):
            with self.subTest(kw=kw):
                with self.assertRaises(ValueError):
                    cells.change_lora(LORA_CELL, path=self.cells_path, **kw)
                self.assertEqual(self.cells_path.read_bytes(), before)

    def test_change_lora_on_non_lora_cell_is_refused(self):
        before = self.cells_path.read_bytes()
        with self.assertRaises(config.ConfigError):
            cells.change_lora(PLAIN_CELL, strength=1.0, path=self.cells_path)
        self.assertEqual(self.cells_path.read_bytes(), before)

    def test_freeze_non_lora_cell_unaffected(self):
        e = cells.freeze(PLAIN_CELL, path=self.cells_path, today="2026-11-23")
        self.assertTrue(e["frozen"])
        self.assertFalse(cells.is_lora_cell(e))

    def lora_line(self, version):
        """임시 cells.json 에서 그 LoRA 셀 버전이 적힌 줄 (셀 하나가 한 줄)."""
        for line in self.cells_path.read_text(encoding="utf-8").splitlines():
            if '"cell": "%s"' % LORA_CELL in line and '"version": %d,' % version in line:
                # 줄 끝 쉼표는 다음 항목이 있는지에 따라 붙는다: 항목 글자만 비교한다
                return line.rstrip(",")
        raise AssertionError("no line for %s v%d" % (LORA_CELL, version))


if __name__ == "__main__":
    unittest.main()

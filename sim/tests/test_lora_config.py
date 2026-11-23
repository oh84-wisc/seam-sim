"""T1: edit LoRA 학습 설정(sim/lora_config.json), 로더, 새 문자열 키 검사.

커밋된 설정은 읽기만 한다. 잘못된 설정은 임시 폴더의 사본으로만 시험한다.
"""
import copy
import json
import re
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/을 sys.path에 넣는다)
from simulator import lora_config, paths
from simulator.lora_config import LoraConfigError, caption_for, load_lora_config

CONFIG_PATH = paths.SIM_DIR / "lora_config.json"
HEX40 = re.compile(r"^[0-9a-f]{40}$")
FORBIDDEN = ("수술", "필러", "쌍꺼풀", "시술", "surgery", "filler", "procedure", "botox", "보톡스")
NEW_KEYS = (
    "method.FLUX2K4L.name", "method.FLUX2K9L.name",
    "error.E_LORA_NOT_REGISTERED", "error.E_LORA_MISSING", "error.E_LORA_HASH",
    "error.E_LORA_WRONG_CHANGE", "error.E_LORA_NOT_SET",
    "summary.lora_comparison", "summary.not_frozen",
)


def _raw():
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


class CommittedConfigTest(unittest.TestCase):
    def setUp(self):
        self.cfg = load_lora_config()

    def test_exactly_two_changes_with_both_captions(self):
        self.assertEqual(sorted(self.cfg["captions"]), ["P-01", "P-03"])
        for vc in ("P-01", "P-03"):
            for view in ("front", "profile"):
                self.assertTrue(caption_for(vc, view, self.cfg).strip())
            self.assertIn("side view", caption_for(vc, "profile", self.cfg).lower())

    def test_captions_match_spec_draft(self):
        self.assertEqual(caption_for("P-01", "front"), "Add a natural upper-eyelid crease on both eyes.")
        self.assertEqual(caption_for("P-01", "profile"),
                         "In this side view, add a natural upper-eyelid crease on the visible eye.")
        self.assertEqual(caption_for("P-03", "front"), "Make the lips naturally a little fuller.")
        self.assertEqual(caption_for("P-03", "profile"),
                         "In this side view, make the lips naturally a little fuller.")

    def test_captions_name_no_procedure(self):
        for vc, views in self.cfg["captions"].items():
            for view, text in views.items():
                for word in FORBIDDEN:
                    self.assertNotIn(word, text.lower(), "%s %s" % (vc, view))

    def test_one_shared_settings_block(self):
        raw = _raw()
        # 설정은 맨 위 한 곳에만 있고, 모델 항목에는 학습 설정이 없다
        for name, m in raw["models"].items():
            for key in lora_config.REQUIRED_SETTINGS:
                self.assertNotIn(key, m, name)
            self.assertNotIn("settings", m, name)
        for key in lora_config.REQUIRED_SETTINGS:
            self.assertGreater(self.cfg["settings"][key], 0)

    def test_models_revisions_and_commit(self):
        self.assertEqual(sorted(self.cfg["models"]), ["4B", "9B"])
        self.assertEqual(self.cfg["models"]["4B"]["mac_base_method"], "FLUX2K4")
        self.assertEqual(self.cfg["models"]["9B"]["mac_base_method"], "FLUX2K9")
        for m in self.cfg["models"].values():
            self.assertRegex(m["base_revision"], HEX40)
            self.assertIn("klein-base", m["base_repo"])
        self.assertRegex(self.cfg["ai_toolkit_commit"], HEX40)
        self.assertEqual(self.cfg["unit_cap"], 400)
        self.assertEqual(self.cfg["max_retrains_per_lora"], 1)

    def test_lora_ids(self):
        self.assertEqual(sorted(self.cfg["lora_ids"]), ["P-01x4B", "P-01x9B", "P-03x4B", "P-03x9B"])
        self.assertEqual(self.cfg["loras"]["P-03x9B"]["visible_change"], "P-03")
        self.assertEqual(self.cfg["loras"]["P-03x9B"]["mac_base_method"], "FLUX2K9")

    def test_unverified_settings_name_a_url(self):
        for key, s in _raw()["settings"].items():
            self.assertIn("https://", s["settings_source"], key)
            if not s["verified"]:
                self.assertIn("UNVERIFIED", s["settings_source"], key)

    def test_note_says_fictional(self):
        self.assertIn("FICTIONAL", _raw()["_note"])

    def test_base_methods_exist(self):
        methods = json.loads((paths.SIM_DIR / "methods.json").read_text(encoding="utf-8"))["methods"]
        for m in self.cfg["models"].values():
            self.assertIn(m["mac_base_method"], methods)


class ValidationTest(unittest.TestCase):
    def _load(self, doc):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "lora_config.json"
            p.write_text(json.dumps(doc), encoding="utf-8")
            return load_lora_config(p)

    def test_copy_loads(self):
        self.assertEqual(len(self._load(_raw())["lora_ids"]), 4)

    def test_missing_view_rejected(self):
        doc = _raw()
        del doc["captions"]["P-03"]["profile"]
        with self.assertRaises(LoraConfigError) as cm:
            self._load(doc)
        self.assertIn("profile", str(cm.exception))

    def test_non_hex_revision_rejected(self):
        for bad in ("main", "A3B4F4849157F664BDBC776FD7453C2783562F4D", "a3b4f48"):
            doc = _raw()
            doc["models"]["9B"]["base_revision"] = bad
            with self.assertRaises(LoraConfigError):
                self._load(doc)
        doc = _raw()
        doc["ai_toolkit_commit"] = "main"
        with self.assertRaises(LoraConfigError):
            self._load(doc)

    def test_non_positive_setting_rejected(self):
        for key in ("rank", "learning_rate", "steps", "pipeline_check_steps"):
            for bad in (0, -1, "10", None):
                doc = _raw()
                doc["settings"][key]["value"] = bad
                with self.assertRaises(LoraConfigError, msg="%s=%r" % (key, bad)):
                    self._load(doc)

    def test_missing_setting_rejected(self):
        doc = _raw()
        del doc["settings"]["batch_size"]
        with self.assertRaises(LoraConfigError):
            self._load(doc)

    def test_extra_change_and_procedure_word_rejected(self):
        doc = _raw()
        doc["captions"]["P-06"] = copy.deepcopy(doc["captions"]["P-01"])
        with self.assertRaises(LoraConfigError):
            self._load(doc)
        doc = _raw()
        doc["captions"]["P-03"]["front"] = "Lips after filler."
        with self.assertRaises(LoraConfigError):
            self._load(doc)

    def test_unverified_without_marker_rejected(self):
        doc = _raw()
        doc["settings"]["steps"]["verified"] = False
        doc["settings"]["steps"]["settings_source"] = "https://example.invalid/guide"
        with self.assertRaises(LoraConfigError):
            self._load(doc)

    def test_wrong_base_method_rejected(self):
        doc = _raw()
        doc["models"]["4B"]["mac_base_method"] = "FLUX2K9"
        with self.assertRaises(LoraConfigError):
            self._load(doc)

    def test_error_is_config_error(self):
        from simulator.config import ConfigError
        self.assertTrue(issubclass(LoraConfigError, ConfigError))


class NewStringsTest(unittest.TestCase):
    """AC-2.11: 새 문자열 키는 ko와 en에 모두 있고, need / 필요 / 추천 을 쓰지 않는다."""

    def test_new_keys_in_both_languages(self):
        strings = json.loads((paths.SIM_DIR / "strings.json").read_text(encoding="utf-8"))
        for lang in ("ko", "en"):
            for key in NEW_KEYS:
                v = strings[lang].get(key)
                self.assertIsInstance(v, str, "%s.%s" % (lang, key))
                self.assertTrue(v.strip(), "%s.%s" % (lang, key))
                for word in ("need", "필요", "추천"):
                    self.assertNotIn(word, v.lower(), "%s.%s" % (lang, key))


if __name__ == "__main__":
    unittest.main()

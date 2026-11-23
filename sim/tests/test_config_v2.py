"""v2 T1 테스트: 측면 부위·측면 편집 지시문·dropped·측면 워프·v2 설정·v2 문자열·가짜 측면 랜드마크.

모든 데이터는 설정 파일 사본이나 가상(FICTIONAL) 랜드마크다. 실제 얼굴·샘플 얼굴·모델을 쓰지 않는다.
"""
import json
import subprocess
import sys
import unittest

import numpy as np

import sim_support as S

from simulator import config

# T1 바로 전 커밋의 cells.json: 정면 지시문은 이 값과 글자 하나까지 같아야 한다
PRE_V2_COMMIT = "d10f85d"
AI_METHODS = ("B2", "QWEN21", "FLUX3K", "FLUX2K4", "FLUX2K9", "FLUX2K4L", "FLUX2K9L")  # FLUX2K9: 2026-11-20 (ADR 0008); LoRA 방법 2개
BACK_IN = ("P-03.QWEN21", "P-06.QWEN21", "P-07.FLUX2K4", "P-07.QWEN21")
FORBIDDEN_KO = ("필요", "추천")
FORBIDDEN_EN = ("need", "recommend")


def read(name):
    return json.loads((S.SIM_DIR / name).read_text(encoding="utf-8"))


def git(*args):
    return subprocess.run(["git", "-C", str(S.REPO_ROOT)] + list(args), capture_output=True, text=True)


class RejectHelper(unittest.TestCase):
    def assert_rejected(self, fn, field_part, file=None):
        with self.assertRaises(config.ConfigError) as cm:
            fn()
        self.assertIn(field_part, cm.exception.field)
        self.assertIn(field_part, str(cm.exception))
        if file:
            self.assertEqual(cm.exception.file, file)
            self.assertTrue(str(cm.exception).startswith(file + ":"))


# ---------------- 상수 ----------------
class Views(unittest.TestCase):
    def test_views_constant(self):
        self.assertEqual(config.VIEWS, ("front", "profile"))


# ---------------- visible_changes.json ----------------
class ProfileRegions(RejectHelper):
    def test_every_visible_change_has_profile_region_and_bounds(self):
        vcs = config.load_visible_changes()
        for vid, e in vcs.items():
            with self.subTest(vid=vid):
                for k in config.PROFILE_VC_FIELDS:
                    self.assertIn(k, e)
                self.assertIs(e["profile_draft"], True)
                self.assertIn(e["profile_region"]["form"], config.REGION_FORMS)
                self.assertLess(e["profile_min_area_pct"], e["profile_max_area_pct"])
                # 정면 부위와 범위는 그대로 남아 있다
                for k in ("region", "min_area_pct", "max_area_pct"):
                    self.assertIn(k, e)

    def test_front_region_unchanged_from_pre_v2(self):
        r = git("show", "%s:sim/visible_changes.json" % PRE_V2_COMMIT)
        if r.returncode != 0:
            self.skipTest("cannot read the pre-v2 visible_changes.json from git")
        old = json.loads(r.stdout)["visible_changes"]
        now = config.load_visible_changes()
        for vid, e in old.items():
            for k in ("region", "min_area_pct", "max_area_pct", "draft", "starts_from"):
                self.assertEqual(now[vid][k], e[k], (vid, k))

    def test_unknown_profile_form_rejected(self):
        doc = read("visible_changes.json")
        doc["visible_changes"]["P-06"]["profile_region"]["form"] = "circle"
        self.assert_rejected(lambda: config.validate_visible_changes(doc), "P-06.profile_region.form",
                             "visible_changes.json")

    def test_profile_index_out_of_range_rejected(self):
        doc = read("visible_changes.json")
        doc["visible_changes"]["P-06"]["profile_region"]["indices"][0] = 478
        self.assert_rejected(lambda: config.validate_visible_changes(doc), "P-06.profile_region.indices[0]",
                             "visible_changes.json")

    def test_profile_min_above_max_rejected(self):
        doc = read("visible_changes.json")
        e = doc["visible_changes"]["P-03"]
        e["profile_min_area_pct"], e["profile_max_area_pct"] = 2.0, 1.0
        self.assert_rejected(lambda: config.validate_visible_changes(doc), "P-03.profile_max_area_pct",
                             "visible_changes.json")

    def test_broken_profile_region_from_file_copy(self):
        with S.temp_data_root() as root:
            d = S.copy_config_dir(root / "cfg")
            doc = json.loads((d / "visible_changes.json").read_text(encoding="utf-8"))
            doc["visible_changes"]["P-07"]["profile_region"]["polyline"][1] = 999
            (d / "visible_changes.json").write_text(json.dumps(doc), encoding="utf-8")
            self.assert_rejected(lambda: config.load_all(config_dir=d), "P-07.profile_region.polyline[1]",
                                 "visible_changes.json")

    def test_profile_fields_on_only_some_changes_rejected(self):
        doc = read("visible_changes.json")
        del doc["visible_changes"]["P-08"]["profile_region"]
        self.assert_rejected(lambda: config.validate_visible_changes(doc), "P-08.profile_region")

    def test_profile_draft_must_be_bool(self):
        doc = read("visible_changes.json")
        doc["visible_changes"]["P-01"]["profile_draft"] = "yes"
        self.assert_rejected(lambda: config.validate_visible_changes(doc), "P-01.profile_draft")

    def test_old_format_without_profile_fields_still_loads(self):
        # 옛 모양 (v2 필드 없음) 은 그대로 읽힌다: 아직 바뀌지 않은 코드와 픽스처가 계속 돈다
        doc = read("visible_changes.json")
        for e in doc["visible_changes"].values():
            for k in config.PROFILE_VC_FIELDS:
                e.pop(k)
        self.assertEqual(set(config.validate_visible_changes(doc)), set(doc["visible_changes"]))

    def test_no_need_words_in_region_notes(self):
        doc = read("visible_changes.json")
        texts = [doc["_profile_note"]] + [e.get("_profile_draft_note", "") for e in doc["visible_changes"].values()]
        for t in texts:
            self.assertNotIn("need", t.lower())


# ---------------- cells.json ----------------
class Cells(RejectHelper):
    @classmethod
    def setUpClass(cls):
        vcs = config.load_visible_changes()
        cls.vcs = vcs
        cls.methods = config.load_methods(visible_changes=vcs)
        cls.cells = config.load_cells(visible_changes=vcs, methods=cls.methods)

    def test_b2_dropped_and_nothing_else(self):
        for c in self.cells:
            with self.subTest(cell=c["cell"]):
                self.assertIs(c["dropped"], c["method"] == "B2")
                if c["dropped"]:
                    self.assertIs(c["frozen"], False)

    def test_cells_back_in_list_and_not_dropped(self):
        by_id = {c["cell"]: c for c in self.cells}
        for cid in BACK_IN:
            self.assertIn(cid, by_id)
            self.assertIs(by_id[cid]["dropped"], False)

    def test_ai_cells_have_both_prompts_a_cells_none(self):
        for c in self.cells:
            with self.subTest(cell=c["cell"]):
                if c["method"] == "A":
                    self.assertIsNone(c["edit_prompt"])
                    self.assertIsNone(c["profile_edit_prompt"])
                    self.assertIsNone(c["profile_prompt_source"])
                else:
                    self.assertIn(c["method"], AI_METHODS)
                    self.assertTrue(c["edit_prompt"].strip())
                    self.assertTrue(c["profile_edit_prompt"].strip())
                    self.assertNotEqual(c["profile_edit_prompt"], c["edit_prompt"])
                    self.assertTrue(c["profile_prompt_source"].strip())

    def test_front_prompts_equal_pre_v2_values(self):
        r = git("show", "%s:sim/cells.json" % PRE_V2_COMMIT)
        if r.returncode != 0:
            self.skipTest("cannot read the pre-v2 cells.json from git")
        old = {(c["cell"], c["version"]): c for c in json.loads(r.stdout)["cells"]}
        now = {(c["cell"], c["version"]): c for c in self.cells}
        self.assertTrue(set(old) <= set(now))
        for key, c in old.items():
            # 주인이 나중에 조정해서 출처가 바뀐 지시문은 비교하지 않는다
            if now[key]["prompt_source"] == c["prompt_source"]:
                self.assertEqual(now[key]["edit_prompt"], c["edit_prompt"], key)

    def test_dropped_cell_marked_frozen_rejected(self):
        doc = read("cells.json")
        i = next(i for i, c in enumerate(doc["cells"]) if c["method"] == "B2")
        doc["cells"][i].update(frozen=True, frozen_at="2026-11-18")
        self.assert_rejected(lambda: config.validate_cells(doc, self.vcs, self.methods), "cells[%d].dropped" % i,
                             "cells.json")

    def test_ai_cell_empty_profile_prompt_rejected(self):
        doc = read("cells.json")
        i = next(i for i, c in enumerate(doc["cells"]) if c["method"] == "QWEN21")
        doc["cells"][i]["profile_edit_prompt"] = "  "
        self.assert_rejected(lambda: config.validate_cells(doc, self.vcs, self.methods),
                             "cells[%d].profile_edit_prompt" % i)

    def test_method_a_cell_with_profile_prompt_rejected(self):
        doc = read("cells.json")
        i = next(i for i, c in enumerate(doc["cells"]) if c["method"] == "A")
        doc["cells"][i]["profile_edit_prompt"] = "FICTIONAL prompt"
        self.assert_rejected(lambda: config.validate_cells(doc, self.vcs, self.methods),
                             "cells[%d].profile_edit_prompt" % i)

    def test_dropped_must_be_bool(self):
        doc = read("cells.json")
        doc["cells"][0]["dropped"] = "yes"
        self.assert_rejected(lambda: config.validate_cells(doc, self.vcs, self.methods), "cells[0].dropped")

    def test_v2_fields_on_only_some_cells_rejected(self):
        doc = read("cells.json")
        del doc["cells"][3]["profile_edit_prompt"]
        self.assert_rejected(lambda: config.validate_cells(doc, self.vcs, self.methods),
                             "cells[3].profile_edit_prompt")

    def test_old_format_cells_still_load(self):
        # 픽스처처럼 v2 필드가 없는 셀 목록은 그대로 읽힌다 (B2 가 고정돼 있어도)
        doc = read("cells.json")
        for c in doc["cells"]:
            for k in config.PROFILE_CELL_FIELDS:
                c.pop(k)
            if "lora_checkpoint" in c:
                # 고정된 LoRA 셀은 체크포인트와 강도가 있어야 한다: 가상 값을 넣는다
                c.update(lora_checkpoint={"folder": "fictional-lora", "file": "fictional.safetensors"},
                         lora_strength=1.0)
            c.update(frozen=True, frozen_at="2026-11-18")
        self.assertEqual(len(config.validate_cells(doc, self.vcs, self.methods)), len(doc["cells"]))


# ---------------- methods.json ----------------
class ProfileWarp(RejectHelper):
    def test_method_a_has_profile_warp_per_shape_change(self):
        ms = config.load_methods(visible_changes=config.load_visible_changes())
        pw = ms["A"]["profile_warp"]
        self.assertEqual(set(pw), {"P-03", "P-06", "P-07"})
        for vid, w in pw.items():
            self.assertTrue(w["kind"].strip(), vid)
            self.assertIs(w["draft"], True, vid)
        # 다른 방법에는 측면 워프가 없다
        for mid, m in ms.items():
            if mid != "A":
                self.assertNotIn("profile_warp", m)

    def test_front_warp_unchanged(self):
        r = git("show", "%s:sim/methods.json" % PRE_V2_COMMIT)
        if r.returncode != 0:
            self.skipTest("cannot read the pre-v2 methods.json from git")
        old = json.loads(r.stdout)["methods"]
        now = read("methods.json")["methods"]
        for mid, m in old.items():
            extra = set(now[mid]) - set(m)
            # whole_photo: ADR 0007 (2026-11-20) 로 AI 방법에 더해짐
            self.assertTrue(extra <= {"profile_warp", "_profile_warp_note", "whole_photo"}, (mid, extra))
            for k, v in m.items():
                if (mid, k) == ("QWEN21", "native_mask"):
                    continue   # ADR 0007: Qwen 에 마스크를 주지 않게 바뀜 (2026-11-20)
                self.assertEqual(now[mid][k], v, (mid, k))

    def test_profile_warp_unknown_change_rejected(self):
        vcs = config.load_visible_changes()
        doc = read("methods.json")
        doc["methods"]["A"]["profile_warp"]["P-99"] = {"kind": "x"}
        self.assert_rejected(lambda: config.validate_methods(doc, vcs), "methods.A.profile_warp.P-99")

    def test_profile_warp_missing_kind_rejected(self):
        doc = read("methods.json")
        del doc["methods"]["A"]["profile_warp"]["P-06"]["kind"]
        self.assert_rejected(lambda: config.validate_methods(doc), "methods.A.profile_warp.P-06.kind")

    def test_profile_warp_must_match_front_warp(self):
        doc = read("methods.json")
        del doc["methods"]["A"]["profile_warp"]["P-07"]
        self.assert_rejected(lambda: config.validate_methods(doc), "methods.A.profile_warp")


# ---------------- simulator_config.json ----------------
class Settings(RejectHelper):
    def test_v2_settings(self):
        s = config.load_settings()
        self.assertEqual(s["tuning_face"], "face-05")
        off = s["profile_seed_offset"]
        self.assertTrue(isinstance(off, int) and not isinstance(off, bool) and off != 0)
        self.assertNotIn(s["base_seed"] + off, (s["base_seed"], s["base_seed"] + 1))
        # profile_limit_frac 는 초안이라 값 자체는 보지 않는다 (T12 가 바꿀 수 있다)
        self.assertTrue(0 < s["profile_limit_frac"] <= 1)
        self.assertTrue(0 < s["profile_widen_frac_of_W"] <= 0.5)
        self.assertIn("T12", s["_profile_limit_note"])
        self.assertIn("478", s["_profile_W_note"])
        self.assertEqual(s["frontal_limit_frac_W"], 0.03)

    def bad(self, **changes):
        doc = read("simulator_config.json")
        doc.update(changes)
        return lambda: config.validate_settings(doc)

    def test_bad_values_rejected(self):
        self.assert_rejected(self.bad(profile_seed_offset=0), "profile_seed_offset", "simulator_config.json")
        self.assert_rejected(self.bad(profile_seed_offset=1), "profile_seed_offset")
        self.assert_rejected(self.bad(profile_seed_offset=1.5), "profile_seed_offset")
        self.assert_rejected(self.bad(profile_seed_offset=True), "profile_seed_offset")
        self.assert_rejected(self.bad(tuning_face=""), "tuning_face")
        self.assert_rejected(self.bad(tuning_face=5), "tuning_face")
        self.assert_rejected(self.bad(profile_limit_frac=0), "profile_limit_frac")
        self.assert_rejected(self.bad(profile_limit_frac=1.5), "profile_limit_frac")
        self.assert_rejected(self.bad(profile_widen_frac_of_W=-0.1), "profile_widen_frac_of_W")

    def test_partial_v2_settings_rejected(self):
        doc = read("simulator_config.json")
        del doc["profile_widen_frac_of_W"]
        self.assert_rejected(lambda: config.validate_settings(doc), "profile_widen_frac_of_W")

    def test_old_settings_still_load(self):
        doc = read("simulator_config.json")
        for k in ("tuning_face", "profile_limit_frac", "profile_seed_offset", "profile_widen_frac_of_W"):
            del doc[k]
        self.assertEqual(config.validate_settings(doc)["base_seed"], doc["base_seed"])


# ---------------- strings.json ----------------
NEW_KEYS = [
    "view.front", "view.profile", "view.switcher", "round.label", "round.tuning", "round.final",
    "rating.hint_views", "reason.not_profile", "reason.wrong_direction",
    "view.nav_tuning", "tuning.title", "tuning.cell", "tuning.method", "tuning.front_prompt",
    "tuning.profile_prompt", "tuning.answer", "tuning.note", "tuning.no_answer", "tuning.empty",
    "summary.faces_format", "summary.tuning_face", "summary.tuning_face_note", "summary.pass_line_all",
    "error.E_FROZEN_CELL", "error.E_DROPPED_CELL", "error.E_OLD_REGISTRY", "error.E_NO_TUNING_FACE",
    "change.P-06.name", "change.P-06.desc",
]


class StringsV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = config.load_strings()

    def test_p06_restored(self):
        self.assertEqual(self.s["ko"]["change.P-06.name"], "콧대가 높아짐")
        self.assertEqual(self.s["en"]["change.P-06.name"], "Nose bridge higher")
        self.assertIn("측면", self.s["ko"]["change.P-06.desc"])
        self.assertIn("side view", self.s["en"]["change.P-06.desc"])

    def test_view_buttons(self):
        self.assertEqual(self.s["ko"]["view.front"], "정면")
        self.assertEqual(self.s["ko"]["view.profile"], "측면")

    def test_every_new_key_in_ko_and_en(self):
        config.check_string_keys(NEW_KEYS, self.s)
        for k in NEW_KEYS:
            for lang in ("ko", "en"):
                self.assertIsInstance(self.s[lang][k], str, (lang, k))

    def test_no_forbidden_words_in_reason_region_or_new_keys(self):
        keys = set(NEW_KEYS)
        for k in self.s["ko"]:
            if k.startswith(("reason.", "region.", "fit.reason.")) or k.endswith(".region"):
                keys.add(k)
        for k in sorted(keys):
            for lang, words in (("ko", FORBIDDEN_KO), ("en", FORBIDDEN_EN)):
                v = self.s[lang][k]
                text = " ".join(v) if isinstance(v, list) else v
                for w in words:
                    self.assertNotIn(w, text.lower(), (lang, k))

    def test_config_keys_still_resolve(self):
        cfg = config.load_all()
        config.check_string_keys(config.referenced_string_keys(cfg["visible_changes"], cfg["methods"]), cfg["strings"])


# ---------------- 가짜 측면 랜드마크 ----------------
def view_offset(lm):
    """코끝(1) x - (234, 454) 가운데 x."""
    return lm[1, 0] - (lm[234, 0] + lm[454, 0]) / 2


class StubProfile(unittest.TestCase):
    def test_shape_and_nose_right(self):
        lm = S.stub_profile_landmarks()
        self.assertEqual(lm.shape, (478, 2))
        self.assertTrue(np.all(np.isfinite(lm)))
        self.assertGreater(view_offset(lm), 0)
        span = lm[:, 0].max() - lm[:, 0].min()
        self.assertGreater(view_offset(lm) / span, 0.8)     # 코끝이 오른쪽 멀리
        self.assertTrue(np.all((lm >= 0) & (lm < 1024)))

    def test_mirrored_puts_nose_left(self):
        lm = S.stub_profile_landmarks(mirrored=True)
        self.assertEqual(lm.shape, (478, 2))
        self.assertLess(view_offset(lm), 0)
        span = lm[:, 0].max() - lm[:, 0].min()
        self.assertGreater(-view_offset(lm) / span, 0.8)

    def test_small_turn_is_close_to_front(self):
        small = S.stub_profile_landmarks(turn=0.1)
        span = small[:, 0].max() - small[:, 0].min()
        self.assertLess(abs(view_offset(small)) / span, 0.2)
        front = S.stub_profile_landmarks(turn=0.0)
        self.assertAlmostEqual(view_offset(front), 0.0, places=6)

    def test_deterministic_and_no_model(self):
        self.assertTrue(np.array_equal(S.stub_profile_landmarks(), S.stub_profile_landmarks()))
        self.assertNotIn("mediapipe", sys.modules)


if __name__ == "__main__":
    unittest.main()

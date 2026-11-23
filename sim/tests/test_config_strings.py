"""T2 테스트: 설정 파일 4개 읽기·검사, 문자열 키, 데이터 경로가 git에서 무시되는지. 모델·얼굴 없음."""
import json
import subprocess
import unittest

import sim_support as S

from simulator import config, paths

F0_STRINGS_COMMIT = "23da3d1"     # T2 전의 strings.json (F0 키만 있음)
EXPECTED_CHANGES = {"P-01", "P-03", "P-06", "P-07", "P-08"}
EXPECTED_METHODS = {"A", "B2", "QWEN21", "FLUX3K", "FLUX2K4", "FLUX2K9", "FLUX2K4L", "FLUX2K9L"}  # FLUX2K9: 2026-11-20 (ADR 0008); LoRA 방법 2개 (ADR 0008)


def git(*args):
    return subprocess.run(["git", "-C", str(S.REPO_ROOT)] + list(args), capture_output=True, text=True)


def read(name):
    return json.loads((S.SIM_DIR / name).read_text(encoding="utf-8"))


class ConfigLoads(unittest.TestCase):
    def test_load_all_four_files(self):
        cfg = config.load_all()
        self.assertEqual(set(cfg["visible_changes"]), EXPECTED_CHANGES)
        self.assertEqual(set(cfg["methods"]), EXPECTED_METHODS)
        self.assertTrue(cfg["cells"])
        self.assertEqual(cfg["settings"]["face_input_size"], 1024)
        self.assertEqual(cfg["settings"]["detector_max_faces"], 2)

    def test_visible_changes_shape(self):
        vcs = config.load_visible_changes()
        self.assertEqual(set(vcs), EXPECTED_CHANGES)
        for vid, e in vcs.items():
            for k in ("treatment", "name_key", "desc_key", "region", "min_area_pct", "max_area_pct"):
                self.assertIn(k, e, vid)
            sf = e["starts_from"]
            self.assertIn(sf["value"], config.TRAIT_VALUES[sf["trait"]], vid)
            self.assertEqual(e["draft"], vid in ("P-06", "P-07", "P-08"), vid)
        self.assertEqual(vcs["P-08"]["region"]["form"], "minus")
        self.assertTrue(vcs["P-08"]["trial"])

    def test_p01_p03_copied_from_procedures(self):
        procs = read("procedures.json")["procedures"]
        vcs = config.load_visible_changes()
        for vid in ("P-01", "P-03"):
            for k in ("region", "min_area_pct", "max_area_pct"):
                self.assertEqual(vcs[vid][k], procs[vid][k], (vid, k))

    def test_cells_rules(self):
        cells = config.load_cells()
        a_changes = {c["visible_change"] for c in cells if c["method"] == "A"}
        self.assertEqual(a_changes, {"P-03", "P-06", "P-07"})
        for c in cells:
            self.assertEqual(c["version"], 1)
            self.assertIs(c["frozen"], False)
            self.assertIsNone(c["frozen_at"])
        # 모든 보이는 변화 x AI 방법 5개 (FLUX2K9 추가, 2026-11-20) + A 3개 + LoRA 셀 4개 (P-01, P-03 x LoRA 방법 2개)
        self.assertEqual(len(cells), 5 * 5 + 3 + 4)

    def test_settings_values(self):
        s = config.load_settings()
        self.assertEqual(s["frontal_limit_frac_W"], 0.03)
        self.assertIn("1.4%", s["_frontal_note"])
        self.assertEqual(s["D_frac_of_W"], 0.05)
        self.assertEqual(s["drift_tolerance_mean_abs"], 0.01)
        self.assertEqual(s["swap_start_limit_mb"], 1024)
        self.assertEqual(s["measure_limits"], {"slow_s": 600, "swap_growth_mb": 2048})


class ConfigRejects(unittest.TestCase):
    def assert_rejected(self, fn, field_part):
        with self.assertRaises(config.ConfigError) as cm:
            fn()
        self.assertIn(field_part, cm.exception.field)
        self.assertIn(field_part, str(cm.exception))

    def test_bad_trait_value(self):
        doc = read("visible_changes.json")
        doc["visible_changes"]["P-01"]["starts_from"]["value"] = "triple"
        self.assert_rejected(lambda: config.validate_visible_changes(doc), "P-01.starts_from.value")

    def test_bad_trait_value_from_file_copy(self):
        with S.temp_data_root() as root:
            d = S.copy_config_dir(root / "cfg")
            doc = json.loads((d / "visible_changes.json").read_text(encoding="utf-8"))
            doc["visible_changes"]["P-03"]["starts_from"]["value"] = "huge"
            (d / "visible_changes.json").write_text(json.dumps(doc), encoding="utf-8")
            self.assert_rejected(lambda: config.load_all(config_dir=d), "P-03.starts_from.value")

    def test_unknown_method_id(self):
        vcs = config.load_visible_changes()
        ms = config.load_methods(visible_changes=vcs)
        doc = read("cells.json")
        doc["cells"][0]["method"] = "ZZ"
        self.assert_rejected(lambda: config.validate_cells(doc, vcs, ms), "cells[0].method")

    def test_cell_points_at_unknown_visible_change(self):
        vcs = config.load_visible_changes()
        ms = config.load_methods(visible_changes=vcs)
        doc = read("cells.json")
        doc["cells"][2]["visible_change"] = "P-02"
        self.assert_rejected(lambda: config.validate_cells(doc, vcs, ms), "cells[2].visible_change")

    def test_unknown_region_form(self):
        doc = read("visible_changes.json")
        doc["visible_changes"]["P-06"]["region"]["form"] = "circle"
        self.assert_rejected(lambda: config.validate_visible_changes(doc), "P-06.region.form")


class Strings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.now = config.load_strings()
        r = git("show", "%s:sim/strings.json" % F0_STRINGS_COMMIT)
        if r.returncode != 0:
            raise unittest.SkipTest("cannot read the F0 strings.json from git")
        cls.old = json.loads(r.stdout)
        cls.new_keys = sorted(set(cls.now["ko"]) - set(cls.old["ko"]))

    def test_old_keys_unchanged(self):
        for lang in ("ko", "en"):
            for k, v in self.old[lang].items():
                self.assertEqual(self.now[lang][k], v, (lang, k))
        self.assertEqual(self.now["ko"]["label.result"], ["AI가 생성한 예시 이미지이며, 결과를 예측하지 않습니다",
                                                          "AI-generated illustration, not a prediction"])

    def test_new_keys_in_both_languages(self):
        self.assertGreater(len(self.new_keys), 100)
        self.assertEqual(set(self.now["ko"]) - set(self.old["ko"]), set(self.now["en"]) - set(self.old["en"]))
        for k in self.new_keys:
            for lang in ("ko", "en"):
                v = self.now[lang].get(k)
                self.assertTrue(isinstance(v, str) and v.strip(), (lang, k))

    def test_no_forbidden_words_in_new_strings(self):
        for k in self.new_keys:
            ko, en = self.now["ko"][k], self.now["en"][k].lower()
            self.assertNotIn("필요", ko, k)
            self.assertNotIn("추천", ko, k)
            self.assertNotIn("need", en, k)
            self.assertNotIn("recommend", en, k)

    def test_config_keys_resolve(self):
        cfg = config.load_all()
        config.check_string_keys(config.referenced_string_keys(cfg["visible_changes"], cfg["methods"]), self.now)

    def test_key_texts(self):
        ko = self.now["ko"]
        self.assertEqual(ko["rating.question"], "'{change}' 예시로 쓸 수 있나요?")
        self.assertIn("{change}", self.now["en"]["rating.question"])
        self.assertEqual(ko["rating.hint"], "예 = 1배에서 보임·부위·방향 맞음·밖은 그대로·자연스러움")
        self.assertEqual([ko["rating.answer." + a] for a in ("yes", "no", "not_sure")], ["예", "아니오", "잘 모르겠음"])
        self.assertEqual(ko["tab.adult_gate"], "저는 성인입니다")
        self.assertEqual(ko["fit.reason.eyelid.double"], "이 얼굴은 이미 쌍꺼풀이 있어 예시 그림이 없습니다")
        # 막는 특징마다 중립적인 이유 키가 하나씩 있다
        for trait, values in config.TRAIT_VALUES.items():
            self.assertIn("fit.reason.%s.%s" % (trait, values[1]), ko)
        for key in ("error.E_UNFROZEN_CELL", "error.E_NOT_REGISTERED", "error.E_FORBIDDEN_HOST", "error.E_BAD_ANSWER",
                    "method.QWEN21.name", "method.FLUX3K.name", "method.FLUX2K4.name", "fit.reason.no_example"):
            self.assertIn(key, ko)


class DataPathsIgnored(unittest.TestCase):
    def test_default_paths_are_git_ignored(self):
        targets = [str(p) for p in paths.default_data_paths().values()] + [str(paths.ratings_path())]
        self.assertIn(str(S.SIM_DIR / "results" / "ratings.json"), targets)
        for t in targets:
            r = git("check-ignore", "-q", "--no-index", t)
            self.assertEqual(r.returncode, 0, "not ignored by git: " + t)

    def test_root_override(self):
        with S.temp_data_root() as root:
            self.assertEqual(paths.manifest_path(root), root / "manifest.json")
            self.assertEqual(paths.face_input_dir("face-01", root), root / "face_inputs" / "face-01" / "front")
            self.assertEqual(paths.ratings_path(root), root / "ratings.json")
            paths.ensure_data_dirs(root)
            self.assertTrue((root / "illustrations").is_dir())

    def test_synthetic_helpers(self):
        img = S.synthetic_image(64, 32)
        self.assertEqual(img.shape, (32, 64, 3))
        self.assertEqual(S.stub_landmarks().shape, (478, 2))


if __name__ == "__main__":
    unittest.main()

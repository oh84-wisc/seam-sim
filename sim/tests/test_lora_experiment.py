"""실험 묶음 `training_faces.py pack --experiment NAME` (2026-11-29, 주인 결정: P-01x4B 를 512 px 로 다시 학습).

보통 묶음은 예전과 바이트까지 같아야 하고, 실험 묶음은 그 실험의 LoRA 설정 파일 하나만 달라야 한다.
그림은 모두 가상(FICTIONAL) 합성 PNG 이다 (test_training_pack.py 와 같은 방식). 진짜 sim/lora_config.json 은 읽기만 한다.
"""
import hashlib
import json
import unittest
import zipfile

import sim_support as S
from test_training_faces import png_bytes
from test_training_pack import fake_doc, snapshot

from simulator import lora_config, lora_pack, training_faces as tf

EXP = "P-01x4B-512"


def _raw():
    return json.loads((S.SIM_DIR / "lora_config.json").read_text(encoding="utf-8"))


class ExperimentConfigTest(unittest.TestCase):
    def test_committed_experiment(self):
        cfg = lora_config.load_lora_config()
        self.assertEqual(cfg["experiments"][EXP], {"lora": "P-01x4B", "settings": {"resolution": 512}})
        # 공통 설정은 그대로 1024 (실험이 공통 값을 바꾸지 않는다)
        self.assertEqual(cfg["settings"]["resolution"], 1024)

    def test_no_experiments_is_fine(self):
        raw = _raw()
        raw.pop("experiments")
        self.assertEqual(lora_config.validate_lora_config(raw)["experiments"], {})

    def bad(self, change):
        raw = _raw()
        change(raw["experiments"])
        with self.assertRaises(lora_config.LoraConfigError):
            lora_config.validate_lora_config(raw)

    def test_unknown_lora_rejected(self):
        self.bad(lambda e: e[EXP].update(lora="P-06x4B"))

    def test_only_resolution_may_change(self):
        self.bad(lambda e: e[EXP]["settings"].update(steps={"value": 10, "verified": True, "settings_source": "https://x"}))

    def test_value_must_be_positive_whole_number(self):
        for v in (0, -512, 512.5, True, "512"):
            self.bad(lambda e, v=v: e[EXP]["settings"]["resolution"].update(value=v))

    def test_unverified_needs_marker_and_url(self):
        self.bad(lambda e: e[EXP]["settings"]["resolution"].update(verified=False))
        self.bad(lambda e: e[EXP]["settings"]["resolution"].update(settings_source="no url"))

    def test_bad_name_rejected(self):
        self.bad(lambda e: e.update({"../x": e[EXP]}))

    def test_empty_settings_rejected(self):
        self.bad(lambda e: e[EXP].update(settings={}))


class ExperimentConfigFileTest(unittest.TestCase):
    def setUp(self):
        self.cfg = lora_config.load_lora_config()

    def test_default_configs_ignore_experiments(self):
        # experiments 칸이 있어도 없어도 보통 설정은 바이트까지 같다 (예전 실행과 같은 설정 해시)
        raw = _raw()
        raw.pop("experiments")
        without = lora_config.validate_lora_config(raw)
        for vc in lora_config.LORA_CHANGES:
            for m in lora_config.MODEL_BASE_METHODS:
                self.assertEqual(lora_pack._json_bytes(lora_pack.training_config(self.cfg, vc, m)),
                                 lora_pack._json_bytes(lora_pack.training_config(without, vc, m)))

    def test_experiment_config_differs_only_in_resolution_and_meta(self):
        base = lora_pack.training_config(self.cfg, "P-01", "4B")
        exp = lora_pack.training_config(self.cfg, "P-01", "4B", experiment=EXP)
        self.assertEqual(exp["config"]["process"][0]["datasets"][0]["resolution"], [512])
        self.assertEqual(exp["config"]["name"], "P-01x4B")   # 이름은 그대로: 노트북과 lora_runs 가 그대로 쓴다
        self.assertEqual(exp["meta"]["experiment"], EXP)
        self.assertEqual(exp["meta"]["experiment_settings"], {"resolution": 512})
        # 해상도와 meta 표시를 지우면 보통 설정과 같다
        exp["config"]["process"][0]["datasets"][0]["resolution"] = base["config"]["process"][0]["datasets"][0]["resolution"]
        exp["meta"].pop("experiment")
        exp["meta"].pop("experiment_settings")
        self.assertEqual(exp, base)
        # 공통 설정 원본은 바뀌지 않는다
        self.assertEqual(self.cfg["settings"]["resolution"], 1024)

    def test_experiment_for_another_lora_refused(self):
        with self.assertRaises(lora_pack.PackError):
            lora_pack.training_config(self.cfg, "P-03", "4B", experiment=EXP)


class ExperimentPackTest(unittest.TestCase):
    def setUp(self):
        self.faces = S.make_temp_root("sim-exp-faces-")
        self.data = S.make_temp_root("sim-exp-data-")
        self.addCleanup(S.remove_temp_root, self.faces)
        self.addCleanup(S.remove_temp_root, self.data)
        (self.faces / tf.AFTER_FOLDER).mkdir()
        self.doc = fake_doc()
        for k, f in enumerate(self.doc["faces"]):
            for i, (_, rel, _) in enumerate(tf.face_files(f)):
                (self.faces / rel).write_bytes(png_bytes(10 * k + i))
        self.list_path = self.faces / "list.json"
        self.list_path.write_text(json.dumps(self.doc), encoding="utf-8")

    def pack(self, *extra):
        lines = []
        code = tf.main(["pack", *extra], say=lines.append, list_path=self.list_path, folder=self.faces)
        return code, "\n".join(lines)

    def read(self, folder):
        with zipfile.ZipFile(self.data / folder / lora_pack.PACK_FILE) as z:
            return {n: z.read(n) for n in z.namelist()}

    def test_experiment_pack_differs_in_one_config_only(self):
        code, text = self.pack("--data-root", str(self.data))
        self.assertEqual(code, 0, text)
        normal = self.read(lora_pack.PACK_FOLDER)
        code, text = self.pack("--experiment", EXP, "--data-root", str(self.data))
        self.assertEqual(code, 0, text)
        self.assertIn("only P-01x4B's config differs", text)
        exp = self.read("lora-pack-" + EXP)
        self.assertEqual(sorted(exp), sorted(normal))
        differ = sorted(n for n in normal if normal[n] != exp[n])
        self.assertEqual(differ, ["configs/P-01-4B.json", lora_pack.MANIFEST])
        c = json.loads(exp["configs/P-01-4B.json"].decode("utf-8"))
        self.assertEqual(c["config"]["process"][0]["datasets"][0]["resolution"], [512])
        man = json.loads(exp[lora_pack.MANIFEST].decode("utf-8"))
        self.assertEqual(man["experiment"]["name"], EXP)
        self.assertNotIn("experiment", json.loads(normal[lora_pack.MANIFEST].decode("utf-8")))
        # manifest 의 해시가 실험 설정 파일과 맞는다 (노트북의 묶음 확인을 통과한다)
        listed = {e["path"]: e["sha256"] for e in man["files"]}
        self.assertEqual(listed["configs/P-01-4B.json"], hashlib.sha256(exp["configs/P-01-4B.json"]).hexdigest())

    def test_experiment_pack_leaves_normal_pack_alone(self):
        self.pack("--data-root", str(self.data))
        before = (self.data / lora_pack.PACK_FOLDER / lora_pack.PACK_FILE).read_bytes()
        self.pack("--data-root", str(self.data), "--experiment", EXP)
        self.assertEqual((self.data / lora_pack.PACK_FOLDER / lora_pack.PACK_FILE).read_bytes(), before)

    def test_unknown_experiment_refused_and_writes_nothing(self):
        before = snapshot(self.data)
        code, text = self.pack("--data-root", str(self.data), "--experiment", "nope")
        self.assertEqual(code, 1)
        self.assertIn("unknown experiment", text)
        self.assertEqual(snapshot(self.data), before)

    def test_repeated_or_dangling_flags_show_usage(self):
        for extra in (["--experiment"], ["--experiment", EXP, "--experiment", EXP], ["--data-root"], ["--other", "x"]):
            code, text = self.pack(*extra)
            self.assertEqual(code, 2, extra)
            self.assertIn("--experiment NAME", text)


if __name__ == "__main__":
    unittest.main()

"""T4 테스트 (sample-faces-v2): 옛(stale) 얼굴 입력 막기 (이야기 29, 30, 33, 34).

얼굴 입력의 meta 에 적힌 이미지 해시가 등록부의 그 얼굴, 그 장면 해시와 다르면 러너(tune, batch)와
measure 가 그 얼굴을 쓰지 않는다. 얼굴을 다시 만든 뒤 intake 를 안 했을 때 옛 얼굴의 랜드마크가 쓰이지 않게.

모든 그림, 랜드마크, 등록부, 설정은 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
얼굴 입력은 진짜 intake 코드(face_input.make_face_input)와 가짜 검출기로 만든다 (fixture.write_faces).
모델을 읽지 않고, 임시 폴더에만 쓴다.
"""
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, copy_config_dir

from simulator import commands, config, face_input, fixture, measure, paths, registry, runner

TUNING_FACE = "face-05"
CELL = "P-03.FW"
OTHER_HASH = "f" * 64   # 등록부에 넣을 "다른 그림" 해시 (가상)
STALE_FRONT = "face input for face-05 front is from a different image; run intake again"
STALE_PROFILE = "face input for face-05 profile is from a different image; run intake again"
FAKE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake:FakeWholeChange", "process": "in_process",
    "model_folder": None, "working_size": 256, "steps": None, "guidance": None, "quantization": None,
    "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": None, "settings_source": FICTIONAL,
}
TRAITS = {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"}


class Env:
    """임시 폴더: config (설정 사본 + fake 방법 + 고정 전 셀 하나), data (얼굴 그림 + intake 결과), 등록부."""

    def __init__(self, status="approved"):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t4-stale-"))
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.config_dir = copy_config_dir(self.tmp / "config")
        (self.config_dir / "methods.json").write_text(json.dumps({"methods": {"FW": FAKE}}), encoding="utf-8")
        cell = {"cell": CELL, "visible_change": "P-03", "method": "FW", "version": 1,
                "edit_prompt": "FICTIONAL front edit prompt", "prompt_source": FICTIONAL,
                "profile_edit_prompt": "FICTIONAL profile edit prompt", "profile_prompt_source": FICTIONAL,
                "dropped": False, "frozen": False, "frozen_at": None}
        (self.config_dir / "cells.json").write_text(json.dumps({"_note": FICTIONAL, "cells": [cell]}),
                                                    encoding="utf-8")
        s = json.loads((self.config_dir / "simulator_config.json").read_text(encoding="utf-8"))
        s["tuning_face"] = TUNING_FACE
        (self.config_dir / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
        self.settings = config.load_settings(config.config_path("settings", self.config_dir))
        vcs = config.load_visible_changes(config.config_path("visible_changes", self.config_dir))
        self.root = self.tmp / "data"
        self.reg_path = self.tmp / "face_registry.json"
        # 얼굴 그림을 쓰고, 해시를 등록부에 넣고, intake(진짜 make_face_input)로 두 장면 얼굴 입력을 만든다
        faces = [fixture.fictional_face(TUNING_FACE, 1, TRAITS)]
        fixture.write_faces(self.root, faces, self.settings, vcs, registry_path=self.reg_path)
        self.reg_doc = json.loads(self.reg_path.read_text(encoding="utf-8"))
        if status != "approved":
            # intake 뒤에 상태를 바꾼다 (상태가 아직 정해지지 않은 얼굴: 이야기 34)
            f = self.reg_doc["faces"][0]
            f["status"] = status
            f["owner_checks"] = {"adult_looking": None, "not_real_person": None}
            registry.save_registry(self.reg_doc, self.reg_path)

    def set_hash(self, view, sha):
        """등록부의 face-05 장면 해시를 바꿔 파일로 저장한다 (얼굴을 다시 만든 상황 흉내)."""
        self.reg_doc["faces"][0]["views"][view]["image_sha256"] = sha
        registry.save_registry(self.reg_doc, self.reg_path)

    def reg(self):
        return registry.validate_registry(json.loads(json.dumps(self.reg_doc)))

    def tune(self):
        lines = []
        s = runner.run_tune([CELL], root=self.root, config_dir=self.config_dir, registry_doc=self.reg(),
                            allow_fake=True, log=lines.append)
        return s, lines

    def cmd(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        rc = commands.main(list(argv) + ["--data-root", str(self.root), "--config-dir", str(self.config_dir),
                                         "--registry", str(self.reg_path)],
                           out=out, err=err, run_options={"allow_fake": True})
        return rc, out.getvalue(), err.getvalue()

    def meta_path(self, view):
        return paths.face_input_dir(TUNING_FACE, view, self.root) / face_input.META_FILE

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class EnvCase(unittest.TestCase):
    status = "approved"

    def setUp(self):
        self.env = Env(self.status)
        self.addCleanup(self.env.close)


class IntakeWritesHashTest(EnvCase):
    def test_intake_meta_has_registered_hash_and_matches(self):
        # intake 는 meta 에 그림 해시를 적는다 (출력 형식은 그대로): 등록부 해시와 같다
        for view in face_input.VIEWS:
            sha = self.env.reg_doc["faces"][0]["views"][view]["image_sha256"]
            meta = json.loads(self.env.meta_path(view).read_text(encoding="utf-8"))
            self.assertEqual(meta["image_sha256"], sha)
            self.assertTrue(face_input.face_input_matches(TUNING_FACE, view, sha, self.env.root))

    def test_matches_is_false_for_other_or_null_hash_and_missing_input(self):
        self.assertFalse(face_input.face_input_matches(TUNING_FACE, "front", OTHER_HASH, self.env.root))
        self.assertFalse(face_input.face_input_matches(TUNING_FACE, "front", None, self.env.root))
        sha = self.env.reg_doc["faces"][0]["views"]["front"]["image_sha256"]
        self.assertFalse(face_input.face_input_matches("face-99", "front", sha, self.env.root))
        with self.assertRaises(ValueError):
            face_input.face_input_matches(TUNING_FACE, "side", sha, self.env.root)


class StaleTuneTest(EnvCase):
    def test_changed_front_hash_skips_face_05_then_restore_runs_again(self):
        s, lines = self.env.tune()
        self.assertEqual((s["ran"], s["ok"]), (1, 1))
        self.assertEqual([l for l in lines if "different image" in l], [])
        good = self.env.reg_doc["faces"][0]["views"]["front"]["image_sha256"]
        # 얼굴을 다시 만들어 정면 해시가 바뀌었다 (intake 는 아직 안 함)
        self.env.set_hash("front", OTHER_HASH)
        s, lines = self.env.tune()
        self.assertEqual((s["planned"], s["ran"]), (0, 0))
        self.assertEqual(s["skipped"], [{"face_id": TUNING_FACE, "cell": CELL, "version": 1,
                                         "reason": runner.SKIP_NO_FACE_INPUT, "stale": True, "views": ["front"]}])
        self.assertIn(STALE_FRONT, lines)
        self.assertNotIn(STALE_PROFILE, lines)
        # 해시를 되돌리면 다시 돈다
        self.env.set_hash("front", good)
        s, lines = self.env.tune()
        self.assertEqual((s["ran"], s["ok"], s["skipped"]), (1, 1, []))

    def test_tune_command_prints_stale_line(self):
        self.env.set_hash("front", OTHER_HASH)
        rc, out, err = self.env.cmd("tune", CELL)
        self.assertEqual(rc, commands.OK, err)
        self.assertIn(STALE_FRONT, out)
        self.assertIn("no_face_input in front", out)

    def test_meta_without_hash_is_stale(self):
        p = self.env.meta_path("profile")
        meta = json.loads(p.read_text(encoding="utf-8"))
        del meta["image_sha256"]
        p.write_text(json.dumps(meta), encoding="utf-8")
        sha = self.env.reg_doc["faces"][0]["views"]["profile"]["image_sha256"]
        self.assertFalse(face_input.face_input_matches(TUNING_FACE, "profile", sha, self.env.root))
        s, lines = self.env.tune()
        self.assertEqual(s["ran"], 0)
        self.assertEqual([(k["reason"], k.get("stale"), k.get("views")) for k in s["skipped"]],
                         [(runner.SKIP_NO_FACE_INPUT, True, ["profile"])])
        self.assertIn(STALE_PROFILE, lines)

    def test_missing_meta_file_is_stale(self):
        self.env.meta_path("front").unlink()
        s, lines = self.env.tune()
        self.assertEqual(s["ran"], 0)
        self.assertIn(STALE_FRONT, lines)

    def test_no_face_input_is_plain_skip_without_stale(self):
        # 얼굴 입력이 아예 없으면 예전처럼 "no_face_input" 만 (stale 표시도, 다른 그림 문장도 없다)
        shutil.rmtree(paths.face_input_dir(TUNING_FACE, "profile", self.env.root))
        s, lines = self.env.tune()
        self.assertEqual(s["skipped"], [{"face_id": TUNING_FACE, "cell": CELL, "version": 1,
                                         "reason": runner.SKIP_NO_FACE_INPUT}])
        self.assertEqual([l for l in lines if "different image" in l], [])


class StaleMeasureTest(EnvCase):
    def test_tuning_face_inputs_refuses_stale_input(self):
        fid, fis = measure.tuning_face_inputs(self.env.settings, self.env.root, self.env.reg())
        self.assertEqual((fid, sorted(fis)), (TUNING_FACE, ["front", "profile"]))
        self.env.set_hash("profile", OTHER_HASH)
        with self.assertRaises(measure.MeasureError) as cm:
            measure.tuning_face_inputs(self.env.settings, self.env.root, self.env.reg())
        self.assertEqual(str(cm.exception), STALE_PROFILE)


class StatusNullTest(EnvCase):
    status = None

    def test_tune_with_status_null_exits_2(self):
        # 이야기 34: 조율 얼굴이 승인되지 않았으면 (상태 null) tune 은 예전처럼 시작하지 않는다 (exit 2)
        rc, out, err = self.env.cmd("tune", CELL)
        self.assertEqual(rc, commands.NOT_STARTED)
        self.assertIn("E_NO_TUNING_FACE", err)
        self.assertFalse(paths.manifest_path(self.env.root).exists())


if __name__ == "__main__":
    unittest.main()

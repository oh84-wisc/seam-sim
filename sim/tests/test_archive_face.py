"""T5 테스트 (sample-faces-v2): archive-face 명령 (이야기 1-16, 26-29, 31-33, 41, 42).

명령줄(commands.main)로만 본다: 출력, 종료 코드, 남은 파일. 보관하면
- 두 장면 그림, 두 장면 얼굴 입력, intake 윤곽 그림이 <data root>/archive/<얼굴>-<날짜>/ 로 옮겨진다 (지우지 않음)
- 그 얼굴의 기록에 archived_face 가 붙고, 등록부에 옛 항목 전체가 남고, 살아 있는 항목은 v2 문서로 다시 채워진다
- 거절이면 종료 코드 2 이고 아무것도 쓰지 않는다; 옮기다 실패하면 종료 코드 1 이고 모두 되돌린다.

모든 그림, 랜드마크, 등록부, 설정, 기록, 평가는 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
가짜 검출기(fixture.fixture_detector)를 쓰고 모델을 읽지 않는다. 임시 폴더에만 쓴다 (sim/data 는 절대 안 씀).
"""
import copy
import datetime
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, REPO_ROOT, SIM_DIR, copy_config_dir

from PIL import Image

from simulator import (archive, backend, commands, config, face_input, face_prompts_v2, fixture, manifest, paths,
                       placeholders, ratings, registry)

DAY = datetime.date(2026, 11, 24)
AID = "face-05@2026-11-24"
ARCHIVE_REL = "archive/face-05-2026-11-24"
CELL = {"cell": "P-03.FW", "visible_change": "P-03", "method": "FW", "version": 1,
        "edit_prompt": "FICTIONAL front edit prompt", "prompt_source": FICTIONAL,
        "profile_edit_prompt": "FICTIONAL profile edit prompt", "profile_prompt_source": FICTIONAL,
        "dropped": False, "frozen": False, "frozen_at": None}
FAKE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake:FakeWholeChange", "process": "in_process",
    "model_folder": None, "working_size": 256, "steps": None, "guidance": None, "quantization": None,
    "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": None, "settings_source": FICTIONAL,
}
FACES = ("face-02", "face-05")


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def tree(folder):
    """폴더 안의 모든 것 -> {상대 경로: 파일 해시 또는 'dir'}. 쓰기 전/후 비교용."""
    out = {}
    folder = Path(folder)
    for dirpath, dirnames, filenames in os.walk(folder):
        for d in dirnames:
            out[(Path(dirpath) / d).relative_to(folder).as_posix()] = "dir"
        for f in filenames:
            p = Path(dirpath) / f
            out[p.relative_to(folder).as_posix()] = _sha(p)
    return out


class Env:
    """임시 폴더: config (설정 사본 + fake 방법 + 셀 하나 + 임시 예시 목록), data (face-02, face-05), 등록부.

    face-05 에 조정 기록 두 개 (하나는 평가됨, 하나는 임시 예시), face-02 에 조정 기록 하나.
    final_record: face-05 에 최종 기록을 더한다. final_rating: face-05 기록에 최종 라운드 평가를 더한다.
    """

    def __init__(self, final_record=False, final_rating=False):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t5-archive-"))
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.config_dir = copy_config_dir(self.tmp / "config")
        (self.config_dir / "methods.json").write_text(json.dumps({"methods": {"FW": FAKE}}), encoding="utf-8")
        (self.config_dir / "cells.json").write_text(json.dumps({"_note": FICTIONAL, "cells": [CELL]}),
                                                    encoding="utf-8")
        s = json.loads((self.config_dir / "simulator_config.json").read_text(encoding="utf-8"))
        s["tuning_face"] = "face-05"
        (self.config_dir / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
        self.settings = config.load_settings(config.config_path("settings", self.config_dir))
        self.vcs = config.load_visible_changes(config.config_path("visible_changes", self.config_dir))
        self.detector = fixture.fixture_detector(self.vcs)
        self.root = self.tmp / "data"
        self.reg_path = self.tmp / "face_registry.json"
        # 1. 얼굴 그림 두 장면 + 등록부 + 얼굴 입력 (진짜 intake 코드, 가짜 검출기)
        faces = [fixture.fictional_face(f, i + 1, fixture.TRAITS[f]) for i, f in enumerate(FACES)]
        fixture.write_faces(self.root, faces, self.settings, self.vcs, registry_path=self.reg_path)
        # face-05 에 후속 메시지와 날짜를 넣는다 (옛 항목이 통째로 보관되는지 보려고)
        doc = self.reg_doc()
        f5 = self.entry(doc, "face-05")
        f5["views"]["front"]["follow_ups"] = ["FICTIONAL follow-up: softer light"]
        f5["views"]["front"]["generated_on"] = "2026-11-10"
        f5["views"]["profile"]["generated_on"] = "2026-11-11"
        registry.save_registry(doc, self.reg_path)
        # 2. intake: 윤곽 그림과 특징 시트까지 (명령 그대로)
        rc, out, err = self.cmd("intake")
        assert rc == 0, out + err
        # 3. 기록과 평가 (조정 라운드만, 최종은 상황에 따라)
        rm = fixture.RecordMaker(self.root, self.vcs, settings=self.settings)
        self.t1 = rm.add("face-05", CELL, kind=manifest.TUNING)["id"]
        self.t2 = rm.add("face-05", CELL, kind=manifest.TUNING, n=1)["id"]
        self.t02 = rm.add("face-02", CELL, kind=manifest.TUNING)["id"]
        self.final05 = rm.add("face-05", CELL, kind=manifest.FINAL)["id"] if final_record else None
        rm.save()
        answers = {self.t1: ("tuning", "yes", "FICTIONAL note")}
        if final_rating:
            # 앞뒤가 맞지 않는 가상 평가: face-05 기록에 최종 라운드 답 (최종 평가 거절만 따로 보려고)
            answers[self.t2] = ("final", "yes", "FICTIONAL note")
        fixture.write_ratings(self.root, answers, self.settings["shuffle_seed"])
        # 4. 임시 예시 목록: P-03 -> face-05 의 조정 기록
        (self.config_dir / "placeholders.json").write_text(
            json.dumps({"_note": FICTIONAL, "placeholders": {"P-03": self.t2}}), encoding="utf-8")

    # ---- 도우미 ----
    def reg_doc(self):
        return json.loads(self.reg_path.read_text(encoding="utf-8"))

    @staticmethod
    def entry(doc, face_id):
        return next(e for e in doc["faces"] if e["id"] == face_id)

    def cmd(self, *argv, today=DAY, **kw):
        out, err = io.StringIO(), io.StringIO()
        # 임시 예시 목록은 백엔드와 같은 규칙(placeholders.default_path)으로 읽는다: 테스트는 그 자리를 임시 파일로 바꾼다
        with mock.patch.object(placeholders, "default_path", return_value=self.config_dir / "placeholders.json"):
            rc = commands.main(list(argv) + ["--data-root", str(self.root), "--config-dir", str(self.config_dir),
                                             "--registry", str(self.reg_path)],
                               out=out, err=err, detector=self.detector, swap_reader=lambda: 0.0,
                               run_options={"allow_fake": True}, today=today, **kw)
        return rc, out.getvalue(), err.getvalue()

    def snapshot(self):
        return tree(self.tmp)

    def face_files(self, face_id):
        """그 얼굴의 그림, 얼굴 입력, intake 윤곽 그림 -> {데이터 루트 기준 경로: 해시}."""
        out = {}
        for rel, h in tree(self.root).items():
            if h == "dir":
                continue
            if rel in ("faces/%s.png" % face_id, "faces/%s-90.png" % face_id) \
                    or rel.startswith("face_inputs/%s/" % face_id) or rel.startswith("overlays/intake/%s/" % face_id):
                out[rel] = h
        return out

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def expected_reset(old, face_id):
    """스펙대로 다시 채운 살아 있는 항목."""
    filled = face_prompts_v2.fill(face_id)
    e = copy.deepcopy(old)
    for view in ("front", "profile"):
        e["views"][view].update(image_sha256=None, generated_on=None, follow_ups=[])
    e["views"]["front"]["face_prompt"] = filled["front_prompt"]
    e["views"]["profile"]["face_prompt"] = filled["profile_prompt"]
    e["status"] = None
    e["owner_checks"] = {"adult_looking": None, "not_real_person": None}
    e["traits"] = {t: {"value": v, "confirmed": False} for t, v in filled["planned_traits"].items()}
    return e


class EnvCase(unittest.TestCase):
    env_kw = {}

    def setUp(self):
        self.env = Env(**self.env_kw)
        self.addCleanup(self.env.close)


# ---------------- 보관: 옮기기, 표시, 다시 채우기 ----------------
class ArchiveTest(EnvCase):
    def test_moves_marks_resets_and_reports(self):
        env = self.env
        before = env.face_files("face-05")
        self.assertIn("faces/face-05.png", before)
        self.assertIn("faces/face-05-90.png", before)
        for prefix in ("face_inputs/face-05/front/", "face_inputs/face-05/profile/",
                       "overlays/intake/face-05/front/", "overlays/intake/face-05/profile/"):
            self.assertTrue(any(k.startswith(prefix) for k in before), prefix)
        old_doc = env.reg_doc()
        old_entry = copy.deepcopy(env.entry(old_doc, "face-05"))
        placeholders_before = (env.config_dir / "placeholders.json").read_bytes()
        ratings_before = paths.ratings_path(env.root).read_bytes()

        rc, out, err = env.cmd("archive-face", "face-05")
        self.assertEqual(rc, 0, out + err)

        # 1. 옮겨졌다 (복사가 아님): 옛 자리는 비었고, 보관 폴더에 같은 하위 폴더 이름, 같은 해시
        after = tree(env.root)
        for rel, h in before.items():
            self.assertNotIn(rel, after, rel)
            self.assertEqual(after.get("%s/%s" % (ARCHIVE_REL, rel)), h, rel)
        self.assertEqual(env.face_files("face-05"), {})
        # 2. 출력: 옮긴 파일마다 한 줄, 표시한 기록마다 한 줄, 임시 예시 알림
        for rel in before:
            self.assertIn("moved       %s -> %s/%s" % (rel, ARCHIVE_REL, rel), out)
        for rid in (env.t1, env.t2):
            self.assertIn("marked      record %s archived_face=%s" % (rid, AID), out)
        self.assertNotIn(env.t02, out)
        self.assertIn("placeholder for P-03 points at archived record %s: remove that line from "
                      "placeholders.json and re-pick later" % env.t2, out)
        self.assertIn("archived face-05 as %s: moved %d file(s)" % (AID, len(before)), out)
        # 임시 예시 목록과 평가 파일은 한 바이트도 바뀌지 않는다
        self.assertEqual((env.config_dir / "placeholders.json").read_bytes(), placeholders_before)
        self.assertEqual(paths.ratings_path(env.root).read_bytes(), ratings_before)

        # 3. 등록부: 보관 항목 하나 (옛 항목 전체), 살아 있는 항목은 스펙대로 다시 채움
        doc = env.reg_doc()
        self.assertEqual(len(doc["archived_faces"]), 1)
        item = doc["archived_faces"][0]
        self.assertEqual(item, {"archive_id": AID, "face_id": "face-05", "archived_on": "2026-11-24",
                                "folder": ARCHIVE_REL, "entry": old_entry})
        self.assertEqual(item["entry"]["views"]["front"]["follow_ups"], ["FICTIONAL follow-up: softer light"])
        self.assertEqual(env.entry(doc, "face-05"), expected_reset(old_entry, "face-05"))
        self.assertEqual(env.entry(doc, "face-02"), env.entry(old_doc, "face-02"))
        registry.load_registry(env.reg_path)   # 규칙에 맞는다

        # 4. manifest: face-05 기록만 모두 표시
        recs = manifest.load(env.root)["records"]
        for r in recs:
            if r["face_id"] == "face-05":
                self.assertEqual(r.get(manifest.ARCHIVED_FACE), AID)
            else:
                self.assertNotIn(manifest.ARCHIVED_FACE, r)
        # 기록이 가리키는 그림 파일은 그대로 있다 (기록의 파일은 옮기지 않는다)
        for r in recs:
            for p in manifest.all_file_paths(r, env.root):
                self.assertTrue(p.is_file(), p)

    def test_face_02_is_byte_identical(self):
        env = self.env
        files = env.face_files("face-02")
        self.assertEqual(len([k for k in files if k.startswith("faces/")]), 2)
        entry = env.entry(env.reg_doc(), "face-02")
        recs = [r for r in manifest.load(env.root)["records"] if r["face_id"] == "face-02"]
        rc, out, err = env.cmd("archive-face", "face-05")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(env.face_files("face-02"), files)
        self.assertEqual(env.entry(env.reg_doc(), "face-02"), entry)
        self.assertEqual([r for r in manifest.load(env.root)["records"] if r["face_id"] == "face-02"], recs)

    def test_check_prints_same_plan_and_writes_nothing(self):
        env = self.env
        snap = env.snapshot()
        rc, out, err = env.cmd("archive-face", "face-05", "--check")
        self.assertEqual(rc, 0, out + err)
        self.assertEqual(env.snapshot(), snap)
        self.assertIn("check only: nothing is written", out)
        self.assertIn("nothing was written", out)
        # 진짜 실행과 같은 계획 줄 (가상 기록 id 는 결정적이고, 경로는 데이터 루트 기준)
        other = Env()
        self.addCleanup(other.close)
        rc2, out2, err2 = other.cmd("archive-face", "face-05")
        self.assertEqual(rc2, 0, out2 + err2)

        def plan_lines(text):
            return [l for l in text.splitlines()
                    if l.startswith(("move ", "not present", "mark ", "placeholder for", "reset "))]
        self.assertTrue(plan_lines(out))
        self.assertEqual(plan_lines(out), plan_lines(out2))

    def test_half_made_face_lists_missing_files_as_not_present(self):
        env = self.env
        # 측면 그림과 측면 얼굴 입력이 아직 없는 얼굴 (임시 폴더에서만 치운다)
        (env.root / "faces" / "face-05-90.png").unlink()
        shutil.rmtree(paths.face_input_dir("face-05", "profile", env.root))
        before = env.face_files("face-05")
        rc, out, err = env.cmd("archive-face", "face-05")
        self.assertEqual(rc, 0, out + err)
        self.assertRegex(out, r"not present profile image +faces/face-05-90.png")
        self.assertRegex(out, r"not present profile face input +face_inputs/face-05/profile")
        after = tree(env.root)
        for rel, h in before.items():
            self.assertEqual(after.get("%s/%s" % (ARCHIVE_REL, rel)), h, rel)
        self.assertEqual(len(env.reg_doc()["archived_faces"]), 1)


# ---------------- 거절: 종료 코드 2, 아무것도 쓰지 않음 ----------------
class RefusalTest(unittest.TestCase):
    def _refused(self, env, face_id, needle):
        snap = env.snapshot()
        rc, out, err = env.cmd("archive-face", face_id)
        self.assertEqual(rc, 2, out + err)
        self.assertIn("error: refused: ", err)
        self.assertIn(needle, err)
        self.assertIn("nothing was archived", out)
        self.assertEqual(env.snapshot(), snap)
        # --check 도 같은 거절
        rc, out, err = env.cmd("archive-face", face_id, "--check")
        self.assertEqual(rc, 2)
        self.assertEqual(env.snapshot(), snap)

    def _env(self, **kw):
        env = Env(**kw)
        self.addCleanup(env.close)
        return env

    def test_unknown_face_id(self):
        self._refused(self._env(), "face-99", "unknown face id 'face-99'")

    def test_face_with_final_record(self):
        env = self._env(final_record=True)
        self._refused(env, "face-05", "final illustration record(s) (%s)" % env.final05)

    def test_face_with_final_round_rating(self):
        env = self._env(final_rating=True)
        self._refused(env, "face-05", "final-round rating(s) (%s)" % env.t2)

    def test_existing_archive_folder(self):
        env = self._env()
        (env.root / ARCHIVE_REL).mkdir(parents=True)
        self._refused(env, "face-05", "already exists")

    def test_invalid_registry(self):
        env = self._env()
        doc = env.reg_doc()
        env.entry(doc, "face-02")["status"] = "maybe"
        env.reg_path.write_text(json.dumps(doc), encoding="utf-8")
        self._refused(env, "face-05", "is not valid")

    def test_face_02_has_no_v2_row(self):
        self._refused(self._env(), "face-02", "face-02 has no row in the v2 face prompts doc")

    def test_second_run_same_day_is_refused(self):
        env = self._env()
        rc, out, err = env.cmd("archive-face", "face-05")
        self.assertEqual(rc, 0, out + err)
        self._refused(env, "face-05", "already exists")


# ---------------- 실패하면 되돌리기 ----------------
class RollbackTest(EnvCase):
    def test_forced_failure_on_third_move_moves_everything_back(self):
        env = self.env
        snap = env.snapshot()
        real = archive.move_file
        calls = []

        def flaky(src, dst):
            calls.append((src, dst))
            if len(calls) == 3:
                raise OSError("FICTIONAL forced move failure")
            return real(src, dst)

        with mock.patch.object(archive, "move_file", side_effect=flaky):
            rc, out, err = env.cmd("archive-face", "face-05")
        self.assertEqual(rc, 1, out + err)
        self.assertIn("archive-face failed: moving", err)
        self.assertIn("the 2 file(s) moved so far were moved back", err)
        self.assertIn("registry and records file unchanged", err)
        # 2 개 옮김 + 실패 1 + 되돌리기 2
        self.assertEqual(len(calls), 5)
        # 모든 파일이 제자리, 등록부와 manifest 도 그대로, 보관 폴더도 남지 않는다
        self.assertEqual(env.snapshot(), snap)
        self.assertFalse((env.root / ARCHIVE_REL).exists())

    def test_registry_save_failure_restores_records_and_files(self):
        env = self.env
        snap = env.snapshot()
        with mock.patch.object(archive.registry, "save_registry", side_effect=OSError("FICTIONAL disk full")):
            rc, out, err = env.cmd("archive-face", "face-05")
        self.assertEqual(rc, 1, out + err)
        self.assertIn("saving the registry", err)
        self.assertIn("records file restored", err)
        self.assertEqual(env.snapshot(), snap)

    def test_manifest_save_failure_moves_files_back(self):
        env = self.env
        snap = env.snapshot()
        with mock.patch.object(archive.manifest, "save", side_effect=OSError("FICTIONAL disk full")):
            rc, out, err = env.cmd("archive-face", "face-05")
        self.assertEqual(rc, 1, out + err)
        self.assertIn("saving the records file", err)
        self.assertEqual(env.snapshot(), snap)


# ---------------- 보관 뒤: register, intake, tune (끝까지) ----------------
class AfterArchiveTest(EnvCase):
    def _new_images(self):
        """새 가상 face-05 그림 두 장을 얼굴 폴더에 넣는다 (옛 것과 다른 그림)."""
        folder = self.env.root / "faces"
        Image.fromarray(fixture.fixture_face_image(3)).save(folder / "face-05.png", format="PNG")
        Image.fromarray(fixture.fixture_profile_image(3)).save(folder / "face-05-90.png", format="PNG")
        return {v: _sha(folder / registry.view_file_name("face-05", v)) for v in ("front", "profile")}

    def test_register_accepts_new_images_but_still_guards_approved_faces(self):
        env = self.env
        self.assertEqual(env.cmd("archive-face", "face-05")[0], 0)
        new = self._new_images()
        rc, out, err = env.cmd("register")
        self.assertEqual(rc, 0, out + err)
        self.assertRegex(out, r"recorded face-05 front")
        self.assertRegex(out, r"recorded face-05 profile")
        doc = env.reg_doc()
        for v in ("front", "profile"):
            self.assertEqual(env.entry(doc, "face-05")["views"][v]["image_sha256"], new[v])
        registry.load_registry(env.reg_path)
        # 보관하지 않은 승인된 얼굴(face-02)의 바뀐 그림은 여전히 거절 (이야기 27)
        Image.fromarray(fixture.fixture_face_image(4)).save(env.root / "faces" / "face-02.png", format="PNG")
        rc, out, err = env.cmd("register", str(env.root / "faces" / "face-02.png"))
        self.assertEqual(rc, 1, out + err)
        self.assertIn("REFUSED  face-02 front", out)
        self.assertEqual(env.entry(env.reg_doc(), "face-02"), env.entry(doc, "face-02"))

    def test_end_to_end_archive_register_intake_tune(self):
        env = self.env
        self.assertEqual(env.cmd("archive-face", "face-05")[0], 0)
        new = self._new_images()
        self.assertEqual(env.cmd("register")[0], 0)
        # 주인이 손으로: 특징 확인, 두 확인, 승인
        doc = env.reg_doc()
        f5 = env.entry(doc, "face-05")
        f5["traits"] = {t: {"value": v, "confirmed": True} for t, v in fixture.TRAITS["face-05"].items()}
        f5["owner_checks"] = {"adult_looking": True, "not_real_person": True}
        f5["status"] = "approved"
        registry.save_registry(doc, env.reg_path)

        # intake 전: tune 은 face-05 를 얼굴 입력 없음으로 건너뛴다
        rc, out, err = env.cmd("tune", "P-03.FW")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("skipped  face-05        P-03.FW v1 (no_face_input)", out)
        self.assertIn("tuning: planned 0, ran 0", out)

        # intake --check: 새 그림의 검출, 장면 검사, 부위 검사를 보여 주고 아무것도 쓰지 않는다
        snap = env.snapshot()
        rc, out, err = env.cmd("intake", "--check")
        self.assertEqual(rc, 0, out + err)
        self.assertRegex(out, r"face-05 +status=approved, hash matches, .*one face, frontal")
        self.assertRegex(out, r"face-05 \(profile\) +status=approved, hash matches, .*profile facing the right edge")
        self.assertEqual(env.snapshot(), snap)

        # intake: 새 얼굴 입력 (해시가 새 그림과 같다), 윤곽 그림, 특징 시트에 새 얼굴
        rc, out, err = env.cmd("intake")
        self.assertEqual(rc, 0, out + err)
        for v in ("front", "profile"):
            self.assertTrue(face_input.face_input_matches("face-05", v, new[v], env.root))
            self.assertTrue(any((env.root / "overlays" / "intake" / "face-05" / v).iterdir()))
        self.assertIn("trait sheet: ", out)
        self.assertIn("face-05 front, face-05 profile", out)
        self.assertTrue(paths.trait_sheet_path(env.root).is_file())
        # 보관 폴더의 옛 파일은 그대로 있다
        self.assertTrue((env.root / ARCHIVE_REL / "faces" / "face-05.png").is_file())

        # tune: 이제 face-05 에서 돈다. 새 기록은 현재 기록이다
        rc, out, err = env.cmd("tune", "P-03.FW")
        self.assertEqual(rc, 0, out + err)
        self.assertIn("tuning: planned 1, ran 1, ok 1, failed 0", out)
        recs = manifest.load(env.root)["records"]
        current = [r for r in recs if r["face_id"] == "face-05" and manifest.is_current(r)]
        self.assertEqual(len(current), 1)
        self.assertEqual(len([r for r in recs if r.get(manifest.ARCHIVED_FACE) == AID]), 2)


# ---------------- git 과 범위 ----------------
class DefaultRootFilesTest(EnvCase):
    """평가 파일과 임시 예시 목록은 백엔드(serve)와 같은 규칙으로 찾는다."""

    def test_explicit_default_data_root_reads_default_ratings_file(self):
        env = self.env
        # 기본 평가 파일(임시 자리)에만 face-05 기록의 최종 라운드 평가가 있다; <root>/ratings.json 에는 없다
        default_ratings = env.tmp / "results" / "ratings.json"
        fixture.write_ratings(env.root, {env.t2: ("final", "yes", "FICTIONAL note")},
                              env.settings["shuffle_seed"], path=default_ratings)
        self.assertEqual(ratings.load(path=paths.ratings_path(env.root))["entries"][env.t1]["round"], "tuning")
        snap = env.snapshot()
        # --data-root 를 기본 데이터 루트와 같은 폴더로 준다 (예: sim/ 에서 --data-root data)
        with mock.patch.object(paths, "DEFAULT_DATA_ROOT", env.root), \
                mock.patch.object(paths, "DEFAULT_RATINGS_PATH", default_ratings):
            self.assertEqual(commands.archive_ratings_path(mock.Mock(data_root=str(env.root))), default_ratings)
            self.assertEqual(commands.archive_ratings_path(mock.Mock(data_root=None)), default_ratings)
            for extra in ((), ("--check",)):
                rc, out, err = env.cmd("archive-face", "face-05", *extra)
                self.assertEqual(rc, 2, out + err)
                self.assertIn("final-round rating(s) (%s) in %s" % (env.t2, default_ratings), err)
                self.assertEqual(env.snapshot(), snap)

    def test_ratings_and_placeholders_follow_the_backend_rule(self):
        env = self.env
        # 다른 데이터 루트: <root>/ratings.json (백엔드 resolve_paths 와 같은 값)
        args = mock.Mock(data_root=str(env.root))
        self.assertEqual(commands.archive_ratings_path(args), backend.resolve_paths(str(env.root))["ratings_path"])
        self.assertEqual(commands.archive_ratings_path(args), paths.ratings_path(env.root))
        # 임시 예시 목록: 백엔드가 쓰는 sim/placeholders.json (설정 폴더의 사본이 아니다)
        self.assertEqual(commands.archive_placeholders_path(), placeholders.default_path())
        self.assertEqual(placeholders.default_path(), SIM_DIR / "placeholders.json")


class ScopeTest(unittest.TestCase):
    def test_archive_folder_is_git_ignored(self):
        r = subprocess.run(["git", "check-ignore", "-v", "sim/data/archive/face-05-2026-11-24/x.png"],
                           cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.strip())

    def test_archive_module_never_deletes(self):
        src = (SIM_DIR / "simulator" / "archive.py").read_text(encoding="utf-8")
        for word in ("unlink", "rmtree", "remove", "os.rm", "send2trash"):
            self.assertNotIn(word, src)
        self.assertIn("shutil.move", src)

    def test_paths_helpers(self):
        root = Path("/tmp/FICTIONAL-root")
        self.assertEqual(paths.archive_dir(root), root / "archive")
        self.assertEqual(paths.face_archive_dir("face-05", DAY, root), root / "archive" / "face-05-2026-11-24")
        self.assertEqual(paths.face_archive_dir("face-05", "2026-11-24", root),
                         root / "archive" / "face-05-2026-11-24")

    def test_help_lists_archive_face_with_common_options(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", out), self.assertRaises(SystemExit) as cm:
            commands.main(["archive-face", "--help"])
        self.assertEqual(cm.exception.code, 0)
        for opt in ("--data-root", "--config-dir", "--registry", "--check"):
            self.assertIn(opt, out.getvalue())


if __name__ == "__main__":
    unittest.main()

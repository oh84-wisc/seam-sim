"""얼굴 만들기 T4 테스트: 만든 얼굴 저장소, 얼굴 입력, 계정 DB 가리키기, 후보 파일 정리.

- 이미지는 단색 가상 PNG (FICTIONAL), 얼굴 검출기는 색을 보고 가짜 랜드마크를 돌려주는 함수.
- 데이터 루트와 계정 DB 는 임시 폴더에만 쓴다. 네트워크도 API 도 쓰지 않는다.
"""
import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

import sim_support as S

from agent import accounts
from builder import build_log as BL, picks as P, store
from imagegen.fake import fake_png
from simulator import config, face_input

TABLE = P.load_table()
SETTINGS = config.load_settings()
PICKS = {tid: t["values"][1]["id"] for tid, t in TABLE["traits"].items()}
FULL = P.normalise(PICKS, TABLE)
ACCOUNT = "demo_alice"      # 가상 계정 id
OTHER = "demo_bob"
PASSWORD = "fictional-pass-123"

# 색 -> 가짜 검출 결과 (test_builder_build 와 같은 방법)
FRONT_OK = fake_png(64, (10, 200, 10))
PROFILE_OK = fake_png(64, (10, 10, 200))
FRONT_OK2 = fake_png(64, (12, 198, 12))
PROFILE_OK2 = fake_png(64, (12, 12, 198))
NO_FACE = fake_png(64, (10, 200, 200))
_FACES = {
    (10, 200, 10): [S.stub_profile_landmarks(turn=0.0)],
    (12, 198, 12): [S.stub_profile_landmarks(turn=0.0)],
    (10, 10, 200): [S.stub_profile_landmarks(turn=1.0)],
    (12, 12, 198): [S.stub_profile_landmarks(turn=1.0)],
    (10, 200, 200): [],
}


def fake_detector(img):
    """가운데 픽셀 색으로 가짜 얼굴 목록을 고른다 (mediapipe 없음)."""
    h, w = img.shape[:2]
    return list(_FACES.get(tuple(int(x) for x in img[h // 2, w // 2]), []))


def make_candidate(n=1, front=FRONT_OK, profile=PROFILE_OK, scene="scene-x"):
    """run_build 후보와 같은 모양의 가상 후보."""
    def view(png):
        return {"png": png, "prompt": "FICTIONAL prompt", "attempt": 1, "sha256": BL.sha256(png),
                "landmarks": [[0.0, 0.0]] * 478, "code_check": {"ok": True}, "verdicts": []}
    return {"candidate": n, "scene_id": scene, "front": view(front), "profile": view(profile),
            "label_key": "label.original", "label_applied": False}


def make_log(build_id="20261126-100000-abc123"):
    return {"format_version": 1, "build_id": build_id, "picks": FULL, "status": "done", "meta": {}}


def all_files(folder):
    return sorted(str(p.relative_to(folder)) for p in Path(folder).rglob("*") if p.is_file())


class StoreHarness(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="builder-t4-store-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.db = accounts.open(self.root / "agent" / "accounts.sqlite3")
        self.db.create_account(ACCOUNT, PASSWORD, "1990-01-01")
        self.db.create_account(OTHER, PASSWORD, "1985-05-05")

    def save(self, account=ACCOUNT, cand=None, replace=False, log=None):
        return store.save_built_face(account, cand or make_candidate(), PICKS, log or make_log(),
                                     detector=fake_detector, face_settings=SETTINGS, table=TABLE,
                                     root=self.root, accounts=self.db, replace=replace)


class SaveBuiltFace(StoreHarness):
    def test_pick_writes_views_face_inputs_picks_traits_log_and_pointer(self):
        """Pick: 두 장면, 두 얼굴 입력 (샘플 얼굴처럼 읽힌다), 고른 값, 특징 (confirmed), 기록, DB 가리키기."""
        bf = self.save()
        self.assertRegex(bf["built_face_id"], r"^built-[0-9a-f]{12}$")
        self.assertEqual(bf["kind"], "built")
        folder = Path(bf["dir"])
        self.assertEqual((folder / "front.png").read_bytes(), FRONT_OK)
        self.assertEqual((folder / "profile.png").read_bytes(), PROFILE_OK)
        for view in ("front", "profile"):
            fi = face_input.load_face_input(bf["built_face_id"], root=bf["face_input_root"], view=view)
            self.assertEqual(fi["landmarks"].shape, (478, 2))
            self.assertEqual(fi["size"], SETTINGS["face_input_size"])
            self.assertEqual(fi["meta"]["view"], view)
            self.assertEqual(fi["meta"]["source"], "built")
            self.assertEqual(fi["meta"]["image_sha256"], BL.sha256(FRONT_OK if view == "front" else PROFILE_OK))
            # 같은 내용을 store 도우미로도 읽는다
            fi2 = store.load_built_face_input(ACCOUNT, view, root=self.root)
            self.assertEqual(fi2["image_path"], fi["image_path"])
        self.assertEqual(bf["picks"], FULL)
        self.assertEqual(bf["traits"], P.traits_for(PICKS, TABLE))
        self.assertTrue(bf["traits"])
        self.assertTrue(all(t["confirmed"] is True for t in bf["traits"].values()))
        self.assertEqual(BL.read_log(bf["build_log_path"])["build_id"], make_log()["build_id"])
        self.assertTrue(Path(bf["illustrations_dir"]).is_dir())
        ptr = self.db.get_built_face(ACCOUNT)
        self.assertEqual(ptr["built_face_id"], bf["built_face_id"])
        self.assertTrue(ptr["created"] and ptr["updated"])
        # DB 가리키기와 맞으면 accounts 를 줘도 읽힌다
        self.assertEqual(store.load_built_face(ACCOUNT, self.root, self.db)["built_face_id"], bf["built_face_id"])
        # 다른 계정에는 없다
        self.assertIsNone(store.load_built_face(OTHER, self.root, self.db))
        self.assertIsNone(self.db.get_built_face(OTHER))

    def test_build_log_path_is_accepted(self):
        p = BL.BuildLog("20261126-100000-ffffff", FULL, 1, {}, {}).write(self.root / "logs")
        bf = self.save(log=p)
        self.assertEqual(bf["build_id"], "20261126-100000-ffffff")

    def test_no_account_id_in_file_names_or_contents(self):
        """계정 id 원문은 파일 이름에도, 파일 내용에도 남지 않는다 (키는 해시)."""
        bf = self.save()
        base = store.builder_root(self.root)
        for p in base.rglob("*"):
            self.assertNotIn(ACCOUNT, str(p.relative_to(base)))
            if p.is_file() and p.suffix == ".json":
                self.assertNotIn(ACCOUNT, p.read_text(encoding="utf-8"))
        self.assertIn(store.account_key(ACCOUNT), bf["dir"])

    def test_face_input_rejected_writes_nothing(self):
        """얼굴 입력 단계가 거절하면 아무것도 쓰지 않는다 (DB 가리키기도 없음)."""
        with self.assertRaises(store.FaceInputRejected) as cm:
            self.save(cand=make_candidate(front=NO_FACE))
        self.assertEqual((cm.exception.view, cm.exception.reason), ("front", "no_face"))
        self.assertEqual(cm.exception.error_key, "error.E_FACE_INPUT")
        self.assertIsNone(store.load_built_face(ACCOUNT, self.root))
        self.assertIsNone(self.db.get_built_face(ACCOUNT))
        acc = store.account_dir(ACCOUNT, self.root)
        self.assertEqual(all_files(acc) if acc.exists() else [], [])

    def test_bad_picks_raise_before_writing(self):
        with self.assertRaises(P.PickError):
            store.save_built_face(ACCOUNT, make_candidate(), {"nose": "no_such_value"}, make_log(),
                                  detector=fake_detector, face_settings=SETTINGS, table=TABLE, root=self.root,
                                  accounts=self.db)
        self.assertFalse(store.account_dir(ACCOUNT, self.root).exists())


class ReplaceAndDelete(StoreHarness):
    def test_replace_needs_confirm_then_replaces(self):
        """Replace: replace=True 없이는 거절 (확인 필요), 있으면 옛 파일이 모두 사라지고 새 얼굴이 저장된다."""
        old = self.save()
        old_files = all_files(old["dir"])
        new_cand = make_candidate(2, FRONT_OK2, PROFILE_OK2, "scene-y")
        with self.assertRaises(store.ReplaceNeedsConfirm) as cm:
            self.save(cand=new_cand, log=make_log("20261126-110000-def456"))
        self.assertEqual(cm.exception.error_key, "error.E_CONFIRM_REPLACE")
        # 거절되면 옛 얼굴 그대로
        self.assertEqual(all_files(old["dir"]), old_files)
        self.assertEqual(self.db.get_built_face(ACCOUNT)["built_face_id"], old["built_face_id"])

        new = self.save(cand=new_cand, replace=True, log=make_log("20261126-110000-def456"))
        self.assertNotEqual(new["built_face_id"], old["built_face_id"])
        acc = store.account_dir(ACCOUNT, self.root)
        files = all_files(acc)
        # 옛 id 의 얼굴 입력도, 임시/옛 폴더도 남지 않는다
        self.assertFalse(any(old["built_face_id"] in f for f in files))
        self.assertFalse(any("built.old" in f or "built.tmp" in f for f in files))
        self.assertEqual((Path(new["dir"]) / "front.png").read_bytes(), FRONT_OK2)
        self.assertEqual(new["scene_id"], "scene-y")
        self.assertEqual(self.db.get_built_face(ACCOUNT)["built_face_id"], new["built_face_id"])

    def test_pointer_alone_also_needs_confirm(self):
        """폴더가 없어도 DB 가리키기가 있으면 확인이 필요하다."""
        self.db.set_built_face(ACCOUNT, "built-000000000000")
        with self.assertRaises(store.ReplaceNeedsConfirm):
            self.save()

    def test_delete_removes_every_file_and_pointer(self):
        """Delete: 그 계정의 만든 얼굴 폴더 아래 파일이 하나도 남지 않고, DB 가리키기도 없다."""
        bf = self.save()
        # 예시 그림 자리에 파일이 있어도 같이 지운다
        (Path(bf["illustrations_dir"]) / "x.json").write_text("{}", encoding="utf-8")
        self.save(account=OTHER)
        acc = store.account_dir(ACCOUNT, self.root)
        self.assertTrue(all_files(acc))
        self.assertTrue(store.delete_built_face(ACCOUNT, self.root, self.db))
        self.assertFalse(acc.exists())
        self.assertIsNone(self.db.get_built_face(ACCOUNT))
        self.assertIsNone(store.load_built_face(ACCOUNT, self.root))
        # 다른 계정의 만든 얼굴은 그대로
        self.assertIsNotNone(store.load_built_face(OTHER, self.root, self.db))
        # 두 번째 삭제: 지울 것이 없다
        self.assertFalse(store.delete_built_face(ACCOUNT, self.root, self.db))

    def test_pointer_mismatch_hides_folder(self):
        self.save()
        self.db.clear_built_face(ACCOUNT)
        self.assertIsNone(store.load_built_face(ACCOUNT, self.root, self.db))
        self.assertIsNotNone(store.load_built_face(ACCOUNT, self.root))


class CandidateFiles(StoreHarness):
    def test_write_read_and_cleanup(self):
        bid = "20261126-120000-aaaaaa"
        sums = store.write_candidates(bid, ACCOUNT, [make_candidate(1), make_candidate(2, FRONT_OK2, PROFILE_OK2)],
                                      self.root)
        self.assertEqual([s["candidate"] for s in sums], [1, 2])
        self.assertEqual(store.candidate_owner(bid, self.root), store.account_key(ACCOUNT))
        c = store.read_candidate(bid, 2, self.root)
        self.assertEqual(c["front"]["png"], FRONT_OK2)
        self.assertEqual(c["profile"]["sha256"], BL.sha256(PROFILE_OK2))
        self.assertEqual(len(store.list_candidate_files(bid, self.root)), 7)   # 4 PNG + 2 JSON + owner
        with self.assertRaises(store.UnknownCandidate):
            store.read_candidate(bid, 3, self.root)
        with self.assertRaises(store.UnknownCandidate):
            store.candidate_image_path(bid, 1, "side", self.root)
        with self.assertRaises(ValueError):
            store.candidate_dir("../x", self.root)
        self.assertTrue(store.cleanup_candidates(bid, self.root))
        self.assertEqual(store.list_candidate_files(bid, self.root), [])

    def test_cleanup_abandoned_keeps_only_listed_builds(self):
        """cleanup_abandoned 는 고르지 않고 남은 빌드의 후보 파일을 지운다 (keep 은 남긴다)."""
        for bid in ("b-1", "b-2", "b-3"):
            store.write_candidates(bid, ACCOUNT, [make_candidate(1)], self.root)
        removed = store.cleanup_abandoned(self.root, keep=["b-2"])
        self.assertEqual(removed, ["b-1", "b-3"])
        self.assertEqual(sorted(p.name for p in store.candidates_root(self.root).iterdir()), ["b-2"])
        self.assertEqual(store.cleanup_abandoned(self.root), ["b-2"])
        self.assertEqual(store.cleanup_abandoned(self.root / "nowhere"), [])


class StoreHardening(StoreHarness):
    def test_trailing_newline_ids_rejected(self):
        """빌드 id 와 얼굴 id 는 끝에 줄바꿈이 붙어도 거절한다 (fullmatch)."""
        with self.assertRaises(ValueError):
            store.candidate_dir("20261126-100000-abc123\n", self.root)
        with self.assertRaises(ValueError):
            face_input.make_face_input_from_image(FRONT_OK, "built-abcdefabcdef\n", fake_detector, SETTINGS,
                                                  root=self.root)
        self.assertFalse((self.root / "face_inputs").exists())

    def test_unknown_account_writes_nothing(self):
        """DB 에 없는 계정이면 폴더를 바꾸기 전에 거절한다 (가리키기 없는 파일이 남지 않는다)."""
        with self.assertRaises(accounts.UnknownAccount):
            self.save(account="nobody_here")
        self.assertFalse(store.account_dir("nobody_here", self.root).exists())

    def test_account_removed_during_save_leaves_nothing(self):
        """저장하는 사이에 계정이 없어지면 (바꿔 넣기 직전 확인) 새 폴더를 버린다."""
        real = self.db.has_account
        calls = {"n": 0}

        def flaky(aid):
            calls["n"] += 1
            return real(aid) if calls["n"] == 1 else False
        self.db.has_account = flaky
        with self.assertRaises(accounts.UnknownAccount):
            self.save()
        acc = store.account_dir(ACCOUNT, self.root)
        self.assertEqual(all_files(acc) if acc.exists() else [], [])
        self.assertIsNone(self.db.get_built_face(ACCOUNT))

    def test_cleanup_stale_built_folders(self):
        bf = self.save()
        acc = store.account_dir(ACCOUNT, self.root)
        for name in ("built.tmp-abc", "built.old-1234"):
            (acc / name / "face_inputs").mkdir(parents=True)
            (acc / name / "front.png").write_bytes(FRONT_OK)
        removed = store.cleanup_stale_built_folders(self.root)
        self.assertEqual(len(removed), 2)
        self.assertEqual(sorted(p.name for p in acc.iterdir()), ["built"])
        self.assertEqual(store.load_built_face(ACCOUNT, self.root)["built_face_id"], bf["built_face_id"])
        self.assertEqual(store.cleanup_stale_built_folders(self.root / "nowhere"), [])


class FaceInputFromImage(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="builder-t4-fi-"))
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_same_files_as_sample_face(self):
        r = face_input.make_face_input_from_image(PROFILE_OK, "built-abcdefabcdef", fake_detector, SETTINGS,
                                                  root=self.root, view="profile")
        self.assertEqual((r["status"], r["written"]), ("ok", True))
        folder = Path(r["dir"])
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["image.png", "landmarks.json", "meta.json"])
        self.assertTrue(face_input.face_input_exists("built-abcdefabcdef", self.root, "profile"))

    def test_rejections_write_nothing(self):
        for png, view, reason in ((NO_FACE, "front", "no_face"), (PROFILE_OK, "front", "not_frontal"),
                                  (FRONT_OK, "profile", "not_profile")):
            r = face_input.make_face_input_from_image(png, "built-abcdefabcdef", fake_detector, SETTINGS,
                                                      root=self.root, view=view)
            self.assertEqual((r["status"], r["reason"], r["written"]), ("rejected", reason, False))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_array_input_and_bad_arguments(self):
        img = S.np.zeros((80, 100, 3), S.np.uint8)
        img[:, :] = (10, 200, 10)
        r = face_input.make_face_input_from_image(img, "built-abcdefabcdef", fake_detector, SETTINGS,
                                                  root=self.root)
        self.assertEqual(r["status"], "ok")
        self.assertIsNone(r["image_sha256"])
        with self.assertRaises(ValueError):
            face_input.make_face_input_from_image(FRONT_OK, "../evil", fake_detector, SETTINGS, root=self.root)
        with self.assertRaises(ValueError):
            face_input.make_face_input_from_image(FRONT_OK, "built-abcdefabcdef", fake_detector, SETTINGS,
                                                  root=None)
        with self.assertRaises(ValueError):
            face_input.make_face_input_from_image(FRONT_OK, "built-abcdefabcdef", fake_detector, SETTINGS,
                                                  root=self.root, view="side")


# 이 변경 전의 계정 DB 모양 (built_faces 표 없음). 예전 파일이 그대로 열리는지 본다.
OLD_SCHEMA = [
    """CREATE TABLE accounts (id TEXT PRIMARY KEY, password_hash TEXT NOT NULL, salt TEXT NOT NULL,
       birth_date TEXT NOT NULL, created TEXT NOT NULL)""",
    "CREATE TABLE health_profiles (account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE, %s, "
    "updated TEXT NOT NULL)",
    """CREATE TABLE consult_notes (id INTEGER PRIMARY KEY AUTOINCREMENT,
       account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, created TEXT NOT NULL,
       markdown TEXT NOT NULL, source_ids TEXT NOT NULL)""",
    "CREATE INDEX consult_notes_by_account ON consult_notes(account_id)",
]


class OldAccountsDatabase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="builder-t4-db-"))
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_old_schema_file_still_opens_and_works(self):
        from agent import settings
        path = self.root / "old.sqlite3"
        cols = ", ".join("%s_text TEXT NULL, %s_none INTEGER NULL" % (f, f) for f in settings.PROFILE_FIELDS)
        conn = sqlite3.connect(str(path))
        with conn:
            for sql in OLD_SCHEMA:
                conn.execute(sql % cols if "%s" in sql else sql)
        conn.close()
        # 예전 코드로 만든 계정 하나를 넣어 둔다 (새 코드의 해시 함수 = 예전과 같다)
        first = accounts.open(self.root / "seed.sqlite3")
        first.create_account(ACCOUNT, PASSWORD, "1990-01-01")
        first.add_note(ACCOUNT, "FICTIONAL note")
        seed = sqlite3.connect(str(self.root / "seed.sqlite3"))
        row = seed.execute("SELECT id, password_hash, salt, birth_date, created FROM accounts").fetchone()
        seed.close()
        conn = sqlite3.connect(str(path))
        with conn:
            conn.execute("INSERT INTO accounts VALUES (?, ?, ?, ?, ?)", row)
            conn.execute("INSERT INTO consult_notes (account_id, created, markdown, source_ids) VALUES (?, ?, ?, ?)",
                         (ACCOUNT, "2026-11-01T10:00:00+09:00", "FICTIONAL old note", "[]"))
        conn.close()

        db = accounts.open(path)
        self.assertIsNotNone(db.verify(ACCOUNT, PASSWORD))
        self.assertEqual([n["markdown"] for n in db.list_notes(ACCOUNT)], ["FICTIONAL old note"])
        self.assertEqual(db.get_profile(ACCOUNT), {})
        self.assertIsNone(db.get_built_face(ACCOUNT))
        ptr = db.set_built_face(ACCOUNT, "built-0123456789ab")
        self.assertEqual(ptr["built_face_id"], "built-0123456789ab")
        db.create_account(OTHER, PASSWORD, "1985-05-05")
        self.assertIsNotNone(db.verify(OTHER, PASSWORD))
        # 다시 열어도 그대로
        db2 = accounts.open(path)
        self.assertEqual(db2.get_built_face(ACCOUNT)["built_face_id"], "built-0123456789ab")

    def test_pointer_timestamps(self):
        db = accounts.open(self.root / "a.sqlite3")
        db.create_account(ACCOUNT, PASSWORD, "1990-01-01")
        a = db.set_built_face(ACCOUNT, "built-aaaaaaaaaaaa", now="2026-11-26T10:00:00+09:00")
        b = db.set_built_face(ACCOUNT, "built-aaaaaaaaaaaa", now="2026-11-26T11:00:00+09:00")
        self.assertEqual((b["created"], b["updated"]), (a["created"], "2026-11-26T11:00:00+09:00"))
        c = db.set_built_face(ACCOUNT, "built-bbbbbbbbbbbb", now="2026-11-26T12:00:00+09:00")
        self.assertEqual(c["created"], "2026-11-26T12:00:00+09:00")
        with self.assertRaises(accounts.UnknownAccount):
            db.set_built_face("nobody_here", "built-aaaaaaaaaaaa")
        self.assertTrue(db.clear_built_face(ACCOUNT))
        self.assertFalse(db.clear_built_face(ACCOUNT))


class GitIgnored(unittest.TestCase):
    def test_default_paths_are_git_ignored(self):
        """새 데이터 파일의 기본 위치는 모두 git 이 무시한다."""
        if shutil.which("git") is None:
            self.skipTest("git not available")
        built = store.built_dir(ACCOUNT)
        paths = [built / "built_face.json", built / "front.png", built / "build_log.json",
                 built / "face_inputs" / "built-abcdefabcdef" / "front" / "landmarks.json",
                 built / "illustrations" / "x.json",
                 store.candidate_dir("20261126-100000-abc123") / "owner.json",
                 store.candidate_dir("20261126-100000-abc123") / "1.json",
                 BL.default_log_dir() / "build-20261126-100000-abc123.json"]
        for p in paths:
            r = subprocess.run(["git", "check-ignore", "-q", str(p)], cwd=str(S.REPO_ROOT))
            self.assertEqual(r.returncode, 0, str(p))


if __name__ == "__main__":
    unittest.main()

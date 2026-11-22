"""T3 테스트: 예시 계정 넣기 명령 `python -m agent.seed` (명령 경계, 임시 데이터 루트).

- 두 번 실행하면 예시 계정이 한 번만 들어가고, 끝 코드는 0 다음 1 이다.
- DB에는 원래 비밀번호가 없고, 저장된 해시는 그 소금과 scrypt로 다시 계산한 값과 같다 (AC-C2 일부).
- 깨진 예시 계정 파일이면 끝 코드 2, 아무것도 만들지 않는다.
계정과 프로필은 모두 가상(FICTIONAL)이며 프로필 글에는 '(예시)'가 붙어 있다. 네트워크 없음.
진짜 sim/data 는 건드리지 않는다 (항상 --data-root 로 임시 폴더를 준다).
"""
import hashlib
import json
import sqlite3
import subprocess
import sys
import unittest

import sim_support as S  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from agent import accounts, paths, settings

DEMO = json.loads((S.SIM_DIR / "demo_accounts.example.json").read_text(encoding="utf-8"))["accounts"]


def run_seed(*argv):
    """sim/ 폴더에서 `python -m agent.seed ...` 를 실제 프로세스로 실행한다."""
    return subprocess.run([sys.executable, "-m", "agent.seed", *argv], cwd=str(S.SIM_DIR),
                          capture_output=True, text=True, timeout=120)


class SeedCommandTest(unittest.TestCase):
    def setUp(self):
        self.root = S.make_temp_root("sim-t3-")
        self.addCleanup(S.remove_temp_root, self.root)
        self.db = paths.accounts_db_path(self.root)

    def rows(self, sql):
        conn = sqlite3.connect(str(self.db))
        try:
            return conn.execute(sql).fetchall()
        finally:
            conn.close()

    def test_seed_twice_adds_each_demo_account_once(self):
        r = run_seed("--data-root", str(self.root))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        for a in DEMO:
            self.assertIn("added %s" % a["id"], r.stdout)
        ids = sorted(x[0] for x in self.rows("SELECT id FROM accounts"))
        self.assertEqual(ids, sorted(a["id"] for a in DEMO))
        self.assertTrue(2 <= len(ids) <= 3)

        # 두 번째 실행: 모두 건너뛰고 끝 코드 1, 행 수는 그대로
        r2 = run_seed("--data-root", str(self.root))
        self.assertEqual(r2.returncode, 1, r2.stdout + r2.stderr)
        for a in DEMO:
            self.assertIn("skipped %s" % a["id"], r2.stdout)
        self.assertEqual(len(self.rows("SELECT id FROM accounts")), len(DEMO))
        self.assertEqual(len(self.rows("SELECT account_id FROM health_profiles")),
                         len([a for a in DEMO if a["profile"]]))

    def test_no_plain_password_and_hash_verifies_with_scrypt_and_salt(self):
        r = run_seed("--data-root", str(self.root))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        raw = self.db.read_bytes()
        by_id = {a["id"]: a for a in DEMO}
        for aid, h, salt in self.rows("SELECT id, password_hash, salt FROM accounts"):
            pw = by_id[aid]["password"]
            # 원래 비밀번호는 DB 파일 어디에도 없다 (출력에도 없다)
            self.assertNotIn(pw.encode("utf-8"), raw)
            self.assertNotIn(pw, r.stdout + r.stderr)
            self.assertNotEqual(h, pw)
            # 저장된 소금으로 scrypt를 다시 돌리면 저장된 해시와 같다
            again = hashlib.scrypt(pw.encode("utf-8"), salt=bytes.fromhex(salt), n=accounts.SCRYPT_N,
                                   r=accounts.SCRYPT_R, p=accounts.SCRYPT_P, dklen=accounts.SCRYPT_DKLEN)
            self.assertEqual(again.hex(), h)
            self.assertFalse(hashlib.scrypt(b"wrong-pass-9", salt=bytes.fromhex(salt), n=accounts.SCRYPT_N,
                                            r=accounts.SCRYPT_R, p=accounts.SCRYPT_P,
                                            dklen=accounts.SCRYPT_DKLEN).hex() == h)
        # 계정마다 소금이 다르다
        salts = [x[0] for x in self.rows("SELECT salt FROM accounts")]
        self.assertEqual(len(set(salts)), len(salts))

    def test_seeded_profiles_are_fictional_and_match_the_example_file(self):
        r = run_seed("--data-root", str(self.root))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        store = accounts.open(self.db)
        for a in DEMO:
            prof = store.get_profile(a["id"])
            self.assertEqual(prof, accounts.validate_profile(a["profile"]))
            for v in prof.values():
                if v["text"]:
                    self.assertIn(settings.EXAMPLE_LABEL, v["text"])
            # 저장소 함수로도 로그인이 되고, 틀린 비밀번호와 없는 id는 같은 결과
            self.assertEqual(store.verify(a["id"], a["password"])["id"], a["id"])
            self.assertIsNone(store.verify(a["id"], "wrong-pass-9"))
        self.assertIsNone(store.verify("nobody-here", "wrong-pass-9"))
        # 예시 계정 파일에 '(예시)' 프로필 글이 적어도 하나는 있다
        self.assertTrue(any(v["text"] for a in DEMO for v in a["profile"].values()))

    def test_broken_accounts_file_exits_2_and_writes_nothing(self):
        bad = self.root / "bad_accounts.json"
        bad.write_text("{ this is not json", encoding="utf-8")
        r = run_seed("--data-root", str(self.root), "--accounts", str(bad))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("cannot read the demo accounts file", r.stderr)
        self.assertFalse(self.db.exists())

        # 모양은 JSON이지만 검사에 걸리는 파일 (짧은 비밀번호)
        doc = {"accounts": [dict(DEMO[0], password="short")]}
        bad.write_text(json.dumps(doc), encoding="utf-8")
        r = run_seed("--data-root", str(self.root), "--accounts", str(bad))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertFalse(self.db.exists())

        # 없는 파일
        r = run_seed("--data-root", str(self.root), "--accounts", str(self.root / "missing.json"))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_unwritable_data_root_exits_2(self):
        # 데이터 루트 자리에 파일이 있으면 agent/ 폴더를 만들 수 없다
        blocker = self.root / "not_a_dir"
        blocker.write_text("FICTIONAL", encoding="utf-8")
        r = run_seed("--data-root", str(blocker))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("cannot open the accounts store", r.stderr)

    def test_help_exits_0(self):
        r = run_seed("--help")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("--data-root", r.stdout)
        self.assertIn("--accounts", r.stdout)


if __name__ == "__main__":
    unittest.main()

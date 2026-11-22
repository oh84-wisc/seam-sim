"""T6 테스트: 가입(성인 확인), 로그인, 로그아웃, 세션 쿠키, 로그인이 필요한 경로 (seam B, AC-C1..C4).

진짜 uvicorn 을 127.0.0.1 빈 포트에 띄우고 urllib 로 부른다 (agent_support). 데이터 루트는 simulator.fixture 가
임시 폴더에 만든 가상(FICTIONAL) 루트이고, 계정도 모두 가상이다. 모델은 부르지 않는다. 네트워크는 127.0.0.1 만.
"""
import hashlib
import sqlite3
import threading
import unittest
from datetime import date
from pathlib import Path

import agent_support as A
from sim_support import make_temp_root, remove_temp_root

from agent import accounts, paths as agent_paths, sessions

TEMPS = []
ROOT = {}
# 성인 확인을 날짜와 상관없이 같게: 서버의 "오늘"을 고정한다
FIXED_TODAY = date(2026, 3, 15)
FIXED_CLOCK = lambda: FIXED_TODAY  # noqa: E731
LOGIN_REQUIRED = "error.E_LOGIN_REQUIRED"


def setUpModule():
    base = make_temp_root("sim-t6-")
    TEMPS.append(base)
    ROOT["full"] = A.fixture_root(base, "full")


def tearDownModule():
    for t in TEMPS:
        remove_temp_root(t)


def fresh_root():
    """가상 루트 하나 (테스트마다 새로). 계정 DB 는 아직 없다."""
    base = make_temp_root("sim-t6-")
    TEMPS.append(base)
    return A.fixture_root(base, "empty")["root"]


def rows(root, sql, args=()):
    db = agent_paths.accounts_db_path(root)
    if not db.exists():
        return []
    conn = sqlite3.connect(str(db))
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


# ---------------- AC-C1: 성인 확인 ----------------
class SignupAdultCheckTest(unittest.TestCase):
    def setUp(self):
        self.root = fresh_root()
        self.srv = A.Server(self.root, clock=FIXED_CLOCK)
        self.addCleanup(self.srv.close)

    def test_exactly_19_today_succeeds_and_signs_in(self):
        c = self.srv.client()
        birth = A.birth_date_for(19, FIXED_TODAY)
        self.assertEqual(birth, "2007-03-15")
        st, body = c.signup("fict-adult19", "fictional-pass-1", birth)
        self.assertEqual((st, body), (200, {"account": {"id": "fict-adult19", "birth_date": birth}}))
        # 가입하면 바로 로그인된다
        self.assertIn(A.COOKIE_NAME, c.cookies)
        self.assertEqual(c.json("/api/auth/me"), (200, {"account": {"id": "fict-adult19", "birth_date": birth}}))
        self.assertEqual(rows(self.root, "SELECT id FROM accounts"), [("fict-adult19",)])

    def test_one_day_short_gives_under_19_and_writes_nothing(self):
        c = self.srv.client()
        birth = A.birth_date_for(19, FIXED_TODAY, days_short=1)
        self.assertEqual(birth, "2007-03-16")
        profile = {"allergies": {"none": False, "text": "페니실린 알레르기 (예시)"}}
        st, body = c.signup("fict-minor", "fictional-pass-1", birth, profile=profile)
        self.assertEqual(st, 400)
        self.assertEqual(body, {"error": "error.E_UNDER_19", "field": "birth_date",
                                "support_key": "signup.under_19_support"})
        # 쿠키도, 세션도, 행도 없다
        self.assertEqual(c.cookies, {})
        self.assertEqual(self.srv.ctx.sessions.count(), 0)
        self.assertEqual(rows(self.root, "SELECT id FROM accounts"), [])
        self.assertEqual(rows(self.root, "SELECT account_id FROM health_profiles"), [])
        self.assertEqual(c.json("/api/auth/me")[0], 401)

    def test_supportive_key_exists_in_both_languages(self):
        st, strings = self.srv.client().json("/api/strings")
        self.assertEqual(st, 200)
        for lang in ("ko", "en"):
            for k in ("signup.under_19_support", "error.E_UNDER_19", "error.E_LOGIN_FAILED", LOGIN_REQUIRED):
                self.assertTrue(strings[lang].get(k), "%s.%s" % (lang, k))

    def test_other_signup_errors_use_store_keys(self):
        c = self.srv.client()
        adult = A.birth_date_for(30, FIXED_TODAY)
        cases = [
            (("x", "fictional-pass-1", adult), "error.E_BAD_ID", "id"),
            (("fict-short", "short", adult), "error.E_PASSWORD_SHORT", "password"),
            (("fict-date", "fictional-pass-1", "2000-13-40"), "error.E_BAD_BIRTH_DATE", "birth_date"),
        ]
        for args, key, field in cases:
            st, body = c.signup(*args)
            self.assertEqual((st, body), (400, {"error": key, "field": field}), args)
        self.assertEqual(c.signup("fict-twice", "fictional-pass-1", adult)[0], 200)
        st, body = self.srv.client().signup("fict-twice", "fictional-pass-2", adult)
        self.assertEqual((st, body), (400, {"error": "error.E_ID_TAKEN", "field": "id"}))
        # JSON 이 아닌 본문
        st, body = c.json("/api/auth/signup", method="POST", raw=b"not json")
        self.assertEqual((st, body), (400, {"error": "error.E_BAD_REQUEST"}))
        st, body = c.json("/api/auth/signup", method="POST", body=["list"])
        self.assertEqual((st, body), (400, {"error": "error.E_BAD_REQUEST"}))


# ---------------- AC-C2: 비밀번호 해시, 같은 로그인 실패 ----------------
class PasswordAndLoginTest(unittest.TestCase):
    def setUp(self):
        self.root = fresh_root()
        self.srv = A.Server(self.root, clock=FIXED_CLOCK)
        self.addCleanup(self.srv.close)
        self.pw = "fictional-pass-77"
        st, _ = self.srv.client().signup("fict-hash", self.pw, A.birth_date_for(25, FIXED_TODAY))
        self.assertEqual(st, 200)

    def test_stored_hash_is_scrypt_with_salt_not_plain(self):
        (h, salt), = rows(self.root, "SELECT password_hash, salt FROM accounts WHERE id = ?", ("fict-hash",))
        self.assertNotEqual(h, self.pw)
        self.assertNotIn(self.pw, h)
        again = hashlib.scrypt(self.pw.encode("utf-8"), salt=bytes.fromhex(salt), n=accounts.SCRYPT_N,
                               r=accounts.SCRYPT_R, p=accounts.SCRYPT_P, dklen=accounts.SCRYPT_DKLEN)
        self.assertEqual(again.hex(), h)
        # DB 파일 어디에도 원래 비밀번호가 없다
        self.assertNotIn(self.pw.encode("utf-8"), agent_paths.accounts_db_path(self.root).read_bytes())

    def test_wrong_password_and_unknown_id_look_the_same(self):
        c = self.srv.client()
        st1, h1, b1 = c.req("/api/auth/login", method="POST", body={"id": "fict-hash", "password": "wrong-pass-1"})
        st2, h2, b2 = c.req("/api/auth/login", method="POST", body={"id": "fict-nobody", "password": self.pw})
        self.assertEqual((st1, b1), (st2, b2))
        self.assertEqual(st1, 401)
        self.assertEqual(b1, b'{"error":"error.E_LOGIN_FAILED"}')
        self.assertIsNone(h1.get("Set-Cookie"))
        self.assertIsNone(h2.get("Set-Cookie"))
        self.assertEqual(c.cookies, {})
        # 틀린 모양의 값도 같은 응답
        st3, _, b3 = c.req("/api/auth/login", method="POST", body={"id": 5, "password": None})
        self.assertEqual((st3, b3), (st1, b1))

    def test_right_password_logs_in(self):
        c = self.srv.client()
        st, body = c.login("fict-hash", self.pw)
        self.assertEqual((st, body["account"]["id"]), (200, "fict-hash"))
        self.assertEqual(c.json("/api/auth/me")[0], 200)


# ---------------- AC-C3: 로그인이 필요한 경로 ----------------
LOCKED = [
    ("GET", "/api/sim/faces"), ("GET", "/api/sim/faces/face-02"), ("GET", "/api/sim/faces/face-02/thumb"),
    ("GET", "/api/sim/faces/face-02/treatments/lip_filler"),
    ("GET", "/api/sim/faces/face-02/treatments/lip_filler/front/illustration"),
    ("GET", "/api/sim/does-not-exist"), ("GET", "/api/sim"),
    ("POST", "/api/chat/message"), ("GET", "/api/chat/does-not-exist"), ("POST", "/api/chat/handoff/start"),
    ("GET", "/api/account/profile"), ("PUT", "/api/account/profile"), ("GET", "/api/account/notes"),
    ("GET", "/api/account/does-not-exist"),
    ("GET", "/api/auth/me"), ("POST", "/api/auth/logout"),
]


class LoginRequiredTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = ROOT["full"]["root"]
        base = Path(TEMPS[0])
        cls.static = base / "static"
        for name in ("viewer", "dist"):
            (cls.static / name).mkdir(parents=True, exist_ok=True)
            (cls.static / name / "index.html").write_text("<!doctype html><p>fictional page</p>", encoding="utf-8")
        cls.srv = A.Server(cls.root, review=True, viewer_dir=cls.static / "viewer", app_dir=cls.static / "dist")

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def assert_locked(self, c, extra_headers=None):
        for method, path in LOCKED:
            body = {} if method in ("POST", "PUT") else None
            st, body = c.json(path, method=method, body=body, headers=extra_headers)
            self.assertEqual((st, body), (401, {"error": LOGIN_REQUIRED}), (method, path))

    def test_without_session_locked_routes_give_401(self):
        self.assert_locked(self.srv.client())

    def test_made_up_cookie_gives_401(self):
        c = self.srv.client()
        c.cookies[A.COOKIE_NAME] = "made-up-token-not-from-the-server"
        self.assert_locked(c)

    def test_public_routes_work_without_session(self):
        c = self.srv.client()
        self.assertEqual(c.json("/api/mode"), (200, {"review_mode": True}))
        self.assertEqual(c.req("/api/strings")[0], 200)
        # 검토 모드의 검토 경로 (주인의 검토 뷰어용)
        for path in ("/api/review/items?round=final", "/api/review/items?round=tuning", "/api/review/tuning",
                     "/api/review/summary"):
            self.assertEqual(c.req(path)[0], 200, path)
        st, body = c.json("/api/review/ratings", method="POST", body={"id": "x", "round": "final", "answer": "x"})
        self.assertNotEqual(st, 401)
        # 정적 파일
        self.assertEqual(c.req("/app/")[0], 200)
        self.assertEqual(c.req("/review/")[0], 200)
        # 가입과 로그인
        self.assertEqual(c.signup("fict-public", "fictional-pass-1", A.birth_date_for(40))[0], 200)
        c2 = self.srv.client()
        self.assertEqual(c2.login("fict-public", "fictional-pass-1")[0], 200)

    def test_host_check_still_comes_first(self):
        st, body = self.srv.client().json("/api/sim/faces", host="evil.example")
        self.assertEqual((st, body), (403, {"error": "error.E_FORBIDDEN_HOST"}))

    def test_signed_in_then_logout_old_cookie_gives_401(self):
        c = self.srv.signed_in_client("fict-logout", "fictional-pass-9")
        old = c.cookie_header()
        self.assertEqual(c.req("/api/sim/faces")[0], 200)
        self.assertEqual(c.json("/api/auth/me")[1]["account"]["id"], "fict-logout")
        st, body = c.logout()
        self.assertEqual((st, body), (200, {"ok": True}))
        self.assertTrue(any("Max-Age=0" in line for line in c.last_set_cookies))
        self.assertEqual(c.cookies, {})
        # 옛 쿠키를 그대로 다시 보내도 401
        stale = self.srv.client()
        self.assert_locked(stale, extra_headers={"Cookie": old})

    def test_review_routes_404_without_review_mode_and_no_session(self):
        with A.Server(self.root, review=False) as s:
            c = s.client()
            self.assertEqual(c.json("/api/mode"), (200, {"review_mode": False}))
            st, body = c.json("/api/review/items?round=final")
            self.assertEqual((st, body["error"]), (404, "error.E_REVIEW_MODE_OFF"))
            self.assertEqual(c.json("/api/sim/faces")[0], 401)

    def test_sessions_end_at_restart(self):
        c = self.srv.signed_in_client("fict-restart", "fictional-pass-3")
        old = c.cookie_header()
        with A.Server(self.root, review=True) as s2:
            st, body = s2.client().json("/api/auth/me", headers={"Cookie": old})
            self.assertEqual((st, body), (401, {"error": LOGIN_REQUIRED}))

    def test_session_starts_empty(self):
        c = self.srv.signed_in_client("fict-fields", "fictional-pass-4")
        s = self.srv.ctx.sessions.get(c.cookies[A.COOKIE_NAME])
        self.assertEqual(s.account_id, "fict-fields")
        self.assertRegex(s.trace_session_id, r"^[0-9a-f]{32}$")
        self.assertNotIn("fict-fields", s.trace_session_id)
        self.assertEqual((s.conversation, s.safety, s.handoff, s.offers), ([], False, "none", {}))


# ---------------- AC-C4: 쿠키 ----------------
class CookieTest(unittest.TestCase):
    def setUp(self):
        self.root = fresh_root()
        self.srv = A.Server(self.root)
        self.addCleanup(self.srv.close)

    def check_cookie_line(self, lines):
        self.assertEqual(len(lines), 1, lines)
        parts = [p.strip() for p in lines[0].split(";")]
        name, _, token = parts[0].partition("=")
        self.assertEqual(name, A.COOKIE_NAME)
        self.assertIn("HttpOnly", parts)
        self.assertIn("SameSite=Strict", parts)
        self.assertIn("Path=/", parts)
        self.assertNotIn("Secure", parts)   # 127.0.0.1 의 http 라서 (agent_routes 설명)
        self.assertGreaterEqual(len(token), 43)   # token_urlsafe(32)
        return token

    def test_signup_and_login_cookie_is_httponly_samesite_strict_and_random(self):
        c = self.srv.client()
        c.signup("fict-cookie", "fictional-pass-1", A.birth_date_for(33))
        t1 = self.check_cookie_line(c.last_set_cookies)
        c.login("fict-cookie", "fictional-pass-1")
        t2 = self.check_cookie_line(c.last_set_cookies)
        self.assertNotEqual(t1, t2)
        self.assertNotIn("fict-cookie", t2)
        # 다시 로그인하면 들고 온 옛 세션은 지워진다
        self.assertIsNone(self.srv.ctx.sessions.get(t1))
        self.assertIsNotNone(self.srv.ctx.sessions.get(t2))

    def test_default_clock_is_todays_date(self):
        # clock 을 주지 않으면 서버의 오늘 날짜(date.today)로 만 나이를 센다
        c = self.srv.client()
        st, body = c.signup("fict-today-short", "fictional-pass-1", A.birth_date_for(19, days_short=1))
        self.assertEqual((st, body["error"]), (400, "error.E_UNDER_19"))
        self.assertEqual(c.signup("fict-today-19", "fictional-pass-1", A.birth_date_for(19))[0], 200)


# ---------------- 세션 표 (여러 스레드) ----------------
class SessionStoreTest(unittest.TestCase):
    def test_many_threads_get_unique_tokens(self):
        store = sessions.SessionStore()
        made = []
        lock = threading.Lock()

        def work():
            for _ in range(50):
                s = store.create("fict-thread")
                with lock:
                    made.append(s.token)

        threads = [threading.Thread(target=work) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(set(made)), 400)
        self.assertEqual(store.count(), 400)
        self.assertTrue(store.delete(made[0]))
        self.assertFalse(store.delete(made[0]))
        self.assertIsNone(store.get(made[0]))
        self.assertIsNone(store.get(None))


if __name__ == "__main__":
    unittest.main()

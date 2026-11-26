"""계정 저장소: 계정(비밀번호 해시 + 소금), 건강 프로필(계정당 하나), 상담 노트 (ADR 0010),
만든 얼굴 가리키기(계정당 하나: id 와 시각만, 파일은 builder.store, ADR 0016).

- 로컬 SQLite 파일 하나 (기본 <데이터 루트>/agent/accounts.sqlite3, git 무시). 네트워크 없음.
- 비밀번호는 hashlib.scrypt + 계정마다 새로 만든 소금으로 해시해서 저장한다. 원래 비밀번호는 저장도, 반환도 하지 않는다.
- 성인 확인: 생년월일로 만 나이를 계산해서 만 19세 미만이면 아무것도 쓰기 전에 거절한다.
- SQL은 모두 ? 자리표시(파라미터)로만 값을 넣는다. 열 이름은 settings.PROFILE_FIELDS 상수에서만 만든다.

오류는 AccountError(.error_key = strings.json 의 키). 웹 경로(T6)는 error_key를 그대로 400 응답에 쓴다.
없는 계정에 프로필/노트를 쓰려 하면 UnknownAccount(.error_key = "error.E_LOGIN_REQUIRED").

scrypt 설정: n=2**14, r=8, p=1, dklen=32 (메모리 약 16MB, 한 번에 수십 ms). OWASP가 제시하는
scrypt 최소값(N=2^17 등)보다 낮다 — 로컬 데모라서 속도를 택했다. 실제 서비스라면 다시 정해야 한다.
"""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from datetime import date, datetime
from pathlib import Path

from agent import settings

# ---------- scrypt 설정 (테스트도 이 값으로 다시 계산해 본다) ----------
SCRYPT_N = 2 ** 14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SALT_BYTES = 16

# 프로필 글 한 칸의 최대 길이 (너무 긴 입력을 막는다)
MAX_PROFILE_TEXT = 2000
# 생년월일로 받는 가장 이른 해 (그보다 이르면 잘못 입력한 것으로 본다)
MIN_BIRTH_YEAR = 1900

# 열 이름은 상수에서만 만든다 (사용자 입력이 SQL 문장에 들어가지 않게)
_COLUMN_RE = re.compile(r"^[a-z_]+$")
for _f in settings.PROFILE_FIELDS:
    assert _COLUMN_RE.match(_f), _f


class AccountError(ValueError):
    """계정 입력 오류. error_key는 strings.json 의 키 (예: error.E_UNDER_19). field는 문제가 된 입력 이름."""

    def __init__(self, error_key, message, field=None):
        self.error_key, self.field = error_key, field
        super().__init__(message)


class UnknownAccount(LookupError):
    """그런 계정이 없다 (로그인 세션이 오래됐거나 계정이 지워짐)."""

    error_key = "error.E_LOGIN_REQUIRED"


# ---------- 작은 도우미 ----------
def _now():
    """지금 시각 (이 컴퓨터의 시간대, 초 단위 ISO 문자열)."""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _hash_password(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                          dklen=SCRYPT_DKLEN)


# 없는 id로 로그인할 때도 scrypt를 한 번 돌리기 위한 가짜 소금과 해시 (응답 시간이 비슷하게)
_DUMMY_SALT = secrets.token_bytes(SALT_BYTES)
_DUMMY_HASH = _hash_password("dummy-password-for-timing", _DUMMY_SALT)


def age_man(birth_date, today=None):
    """만 나이. today가 없으면 이 컴퓨터의 오늘 날짜.

    2월 29일생: 평년에는 3월 1일에 한 살 더해진다 (2월 28일에는 아직 아니다).
    (민법 기간 계산을 따른 해석이며 법률 자문이 아니다.)
    """
    return settings.age_on(parse_birth_date(birth_date), today or date.today())


def is_adult(birth_date, today=None):
    """만 19세 이상이면 True."""
    return age_man(birth_date, today) >= settings.ADULT_AGE


def check_account_id(account_id):
    """계정 id 모양 검사. 끝에 줄바꿈이 붙은 것도 막으려고 fullmatch를 쓴다."""
    if not isinstance(account_id, str) or not settings.ACCOUNT_ID_RE.fullmatch(account_id):
        raise AccountError("error.E_BAD_ID", "account id must be 3-32 letters, digits, '.', '-' or '_'", "id")
    return account_id


def check_password(password):
    if not isinstance(password, str) or len(password) < settings.MIN_PASSWORD:
        raise AccountError("error.E_PASSWORD_SHORT",
                           "password must be at least %d characters" % settings.MIN_PASSWORD, "password")
    return password


def parse_birth_date(value):
    """date 또는 'YYYY-MM-DD' 문자열 -> date. 잘못된 날짜면 E_BAD_BIRTH_DATE."""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        d = value
    elif isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            d = date.fromisoformat(value)
        except ValueError:
            d = None
    else:
        d = None
    if d is None or d.year < MIN_BIRTH_YEAR:
        raise AccountError("error.E_BAD_BIRTH_DATE", "birth date must be a real date YYYY-MM-DD", "birth_date")
    return d


def check_birth_date(value, today=None):
    """생년월일 검사 + 성인 확인. 미래 날짜는 잘못된 날짜, 만 19세 미만은 E_UNDER_19."""
    today = today or date.today()
    d = parse_birth_date(value)
    if d > today:
        raise AccountError("error.E_BAD_BIRTH_DATE", "birth date is in the future", "birth_date")
    if settings.age_on(d, today) < settings.ADULT_AGE:
        raise AccountError("error.E_UNDER_19", "must be at least %d (만 나이)" % settings.ADULT_AGE, "birth_date")
    return d


def validate_profile(profile):
    """건강 프로필 검사 + 정리. -> {필드: {"none": bool, "text": str|None}} (답한 필드만).

    - 필드는 settings.PROFILE_FIELDS 만. 모르는 필드나 모양이 틀리면 E_BAD_PROFILE.
    - 값이 None, 또는 none=False 이고 글이 비었으면 '답하지 않음'으로 보고 결과에서 뺀다.
    - 글 앞뒤 공백은 지우고, 빈 글은 None. none=True 와 글이 같이 있어도 그대로 둔다 (프로필 검사가 짚는다).
    """
    if profile is None:
        return {}
    if not isinstance(profile, dict):
        raise AccountError("error.E_BAD_PROFILE", "profile must be an object {field: {none, text}}", "profile")
    out = {}
    for field, v in profile.items():
        if field not in settings.PROFILE_FIELDS:
            raise AccountError("error.E_BAD_PROFILE", "unknown profile field %r" % (field,), "profile")
        if v is None:
            continue
        if not isinstance(v, dict) or not set(v) <= {"none", "text"}:
            raise AccountError("error.E_BAD_PROFILE", "profile.%s must be {none, text}" % field, "profile")
        none = v.get("none", False)
        text = v.get("text")
        if not isinstance(none, bool):
            raise AccountError("error.E_BAD_PROFILE", "profile.%s.none must be true or false" % field, "profile")
        if text is not None and not isinstance(text, str):
            raise AccountError("error.E_BAD_PROFILE", "profile.%s.text must be a string or null" % field, "profile")
        text = (text or "").strip() or None
        if text is not None and len(text) > MAX_PROFILE_TEXT:
            raise AccountError("error.E_BAD_PROFILE",
                               "profile.%s.text is longer than %d characters" % (field, MAX_PROFILE_TEXT), "profile")
        if not none and text is None:
            continue   # 답하지 않은 필드
        out[field] = {"none": none, "text": text}
    return out


# ---------- 저장소 ----------
class AccountStore:
    """SQLite 계정 저장소. 호출마다 연결을 새로 열고 닫는다 (서버의 여러 스레드에서 써도 안전하게)."""

    def __init__(self, db_path):
        self.path = Path(db_path)
        # 부모 폴더가 없으면 만든다 (<데이터 루트>/agent/)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._create_tables()

    def _connect(self):
        conn = sqlite3.connect(str(self.path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _create_tables(self):
        # 건강 프로필 열: 필드마다 글(text)과 '없음' 표시(none). 둘 다 비어 있을 수 있다.
        cols = ",\n".join("  %s_text TEXT NULL,\n  %s_none INTEGER NULL" % (f, f) for f in settings.PROFILE_FIELDS)
        conn = self._connect()
        try:
            with conn:
                conn.execute("""CREATE TABLE IF NOT EXISTS accounts (
  id TEXT PRIMARY KEY,
  password_hash TEXT NOT NULL,
  salt TEXT NOT NULL,
  birth_date TEXT NOT NULL,
  created TEXT NOT NULL)""")
                conn.execute("""CREATE TABLE IF NOT EXISTS health_profiles (
  account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
%s,
  updated TEXT NOT NULL)""" % cols)
                conn.execute("""CREATE TABLE IF NOT EXISTS consult_notes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
  created TEXT NOT NULL,
  markdown TEXT NOT NULL,
  source_ids TEXT NOT NULL)""")
                conn.execute("CREATE INDEX IF NOT EXISTS consult_notes_by_account ON consult_notes(account_id)")
                # 만든 얼굴(built face) 가리키기 (얼굴 만들기, ADR 0016). 계정당 하나.
                # CREATE TABLE IF NOT EXISTS 라서 예전 모양의 DB 파일도 열 때 이 표만 더해진다 (다른 표는 그대로).
                conn.execute("""CREATE TABLE IF NOT EXISTS built_faces (
  account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
  built_face_id TEXT NOT NULL,
  created TEXT NOT NULL,
  updated TEXT NOT NULL)""")
        finally:
            conn.close()

    # ----- 계정 -----
    def create_account(self, account_id, password, birth_date, today=None, profile=None):
        """새 계정 (+ 선택 건강 프로필). -> {"id", "birth_date", "created"}.

        모든 검사를 쓰기 전에 끝낸다: 만 19세 미만이면 계정 행도, 프로필도 남지 않는다.
        오류 (AccountError.error_key): E_BAD_ID, E_PASSWORD_SHORT, E_BAD_BIRTH_DATE, E_UNDER_19, E_BAD_PROFILE, E_ID_TAKEN.
        """
        check_account_id(account_id)
        check_password(password)
        birth = check_birth_date(birth_date, today)
        prof = validate_profile(profile)

        # 계정마다 새 소금을 만들어 해시한다
        salt = secrets.token_bytes(SALT_BYTES)
        digest = _hash_password(password, salt)
        created = _now()
        conn = self._connect()
        try:
            # 계정과 프로필을 한 트랜잭션으로 쓴다 (하나가 실패하면 둘 다 없던 일)
            with conn:
                conn.execute("INSERT INTO accounts (id, password_hash, salt, birth_date, created) VALUES (?, ?, ?, ?, ?)",
                             (account_id, digest.hex(), salt.hex(), birth.isoformat(), created))
                if prof:
                    self._write_profile(conn, account_id, prof)
        except sqlite3.IntegrityError:
            raise AccountError("error.E_ID_TAKEN", "account id %r is already taken" % account_id, "id") from None
        finally:
            conn.close()
        return {"id": account_id, "birth_date": birth.isoformat(), "created": created}

    def has_account(self, account_id):
        return self.get_account(account_id) is not None

    def get_account(self, account_id):
        """-> {"id", "birth_date", "created"} 또는 None. 해시와 소금은 돌려주지 않는다."""
        if not isinstance(account_id, str):
            return None
        conn = self._connect()
        try:
            row = conn.execute("SELECT id, birth_date, created FROM accounts WHERE id = ?", (account_id,)).fetchone()
        finally:
            conn.close()
        return dict(row) if row else None

    def verify(self, account_id, password):
        """로그인 확인. 맞으면 get_account 와 같은 dict, 아니면 None.

        없는 id와 틀린 비밀번호는 똑같이 None이다. 없는 id에도 scrypt를 한 번 돌려 걸리는 시간을 비슷하게 한다.
        """
        if not isinstance(password, str):
            password = ""
        row = None
        if isinstance(account_id, str):
            conn = self._connect()
            try:
                row = conn.execute("SELECT id, password_hash, salt, birth_date, created FROM accounts WHERE id = ?",
                                   (account_id,)).fetchone()
            finally:
                conn.close()
        if row is None:
            # 결과는 버리지만 계산은 한다 (시간 차이로 id가 있는지 알 수 없게)
            hmac.compare_digest(_hash_password(password, _DUMMY_SALT), _DUMMY_HASH)
            return None
        digest = _hash_password(password, bytes.fromhex(row["salt"]))
        if not hmac.compare_digest(digest, bytes.fromhex(row["password_hash"])):
            return None
        return {"id": row["id"], "birth_date": row["birth_date"], "created": row["created"]}

    # ----- 건강 프로필 -----
    def _write_profile(self, conn, account_id, prof):
        """프로필 행 전체를 바꾼다 (없던 필드는 NULL = 답하지 않음)."""
        names, values = ["account_id"], [account_id]
        for f in settings.PROFILE_FIELDS:
            v = prof.get(f)
            names += ["%s_text" % f, "%s_none" % f]
            values += [v["text"] if v else None, (1 if v["none"] else 0) if v else None]
        names.append("updated")
        values.append(_now())
        conn.execute("INSERT OR REPLACE INTO health_profiles (%s) VALUES (%s)"
                     % (", ".join(names), ", ".join("?" for _ in names)), values)

    def put_profile(self, account_id, profile):
        """건강 프로필 전체를 바꾼다 (부분 수정이 아님). -> 저장된 모양 (get_profile 과 같음).

        잘못된 모양이면 AccountError(E_BAD_PROFILE), 계정이 없으면 UnknownAccount.
        """
        prof = validate_profile(profile)
        if not self.has_account(account_id):
            raise UnknownAccount(account_id)
        conn = self._connect()
        try:
            with conn:
                self._write_profile(conn, account_id, prof)
        finally:
            conn.close()
        return self.get_profile(account_id)

    def get_profile(self, account_id):
        """-> {필드: {"none": bool, "text": str|None}} (답한 필드만, 없으면 {}). 계정이 없으면 None."""
        if not self.has_account(account_id):
            return None
        conn = self._connect()
        try:
            row = conn.execute("SELECT * FROM health_profiles WHERE account_id = ?", (account_id,)).fetchone()
        finally:
            conn.close()
        out = {}
        if row is None:
            return out
        for f in settings.PROFILE_FIELDS:
            text, none = row["%s_text" % f], row["%s_none" % f]
            # 둘 다 비었으면 답하지 않은 필드 -> 결과에서 뺀다
            if none is None and text is None:
                continue
            if not none and text is None:
                continue
            out[f] = {"none": bool(none), "text": text}
        return out

    # ----- 상담 노트 -----
    def add_note(self, account_id, markdown, source_ids=(), created=None):
        """상담 노트 하나 저장 (사용자가 승인한 뒤에만 부른다). -> 새 노트 id (int)."""
        if not isinstance(markdown, str) or not markdown.strip():
            raise ValueError("markdown must be a non-empty string")
        ids = list(source_ids)
        if not all(isinstance(s, str) for s in ids):
            raise ValueError("source_ids must be strings")
        if not self.has_account(account_id):
            raise UnknownAccount(account_id)
        conn = self._connect()
        try:
            with conn:
                cur = conn.execute(
                    "INSERT INTO consult_notes (account_id, created, markdown, source_ids) VALUES (?, ?, ?, ?)",
                    (account_id, created or _now(), markdown, json.dumps(ids, ensure_ascii=False)))
                return cur.lastrowid
        finally:
            conn.close()

    @staticmethod
    def _note(row):
        return {"id": row["id"], "created": row["created"], "markdown": row["markdown"],
                "source_ids": json.loads(row["source_ids"])}

    def list_notes(self, account_id):
        """그 계정의 노트 목록, 최신 먼저 (같은 시각이면 id가 큰 것 먼저). 각 항목은 get_note 와 같은 dict."""
        conn = self._connect()
        try:
            rows = conn.execute("SELECT id, created, markdown, source_ids FROM consult_notes WHERE account_id = ? "
                                "ORDER BY created DESC, id DESC", (account_id,)).fetchall()
        finally:
            conn.close()
        return [self._note(r) for r in rows]

    def get_note(self, account_id, note_id):
        """-> {"id", "created", "markdown", "source_ids"} 또는 None. 다른 계정의 노트도 None (있다는 것도 알리지 않는다)."""
        if isinstance(note_id, bool):
            return None
        if not isinstance(note_id, int):
            try:
                note_id = int(note_id)
            except (TypeError, ValueError):
                return None
        conn = self._connect()
        try:
            row = conn.execute("SELECT id, created, markdown, source_ids FROM consult_notes WHERE id = ? AND account_id = ?",
                               (note_id, account_id)).fetchone()
        finally:
            conn.close()
        return self._note(row) if row else None

    # ----- 만든 얼굴 가리키기 (파일은 builder.store 가 쓴다; 여기에는 id 와 시각만) -----
    def set_built_face(self, account_id, built_face_id, now=None):
        """그 계정의 만든 얼굴 id 를 적는다 (있으면 바꾼다). -> get_built_face 와 같은 dict.

        같은 id 를 다시 적으면 created 는 그대로, updated 만 바뀐다. 다른 id 면 created 도 새로.
        계정이 없으면 UnknownAccount.
        """
        if not isinstance(built_face_id, str) or not built_face_id:
            raise ValueError("built_face_id must be a non-empty string")
        if not self.has_account(account_id):
            raise UnknownAccount(account_id)
        now = now or _now()
        conn = self._connect()
        try:
            with conn:
                row = conn.execute("SELECT built_face_id, created FROM built_faces WHERE account_id = ?",
                                   (account_id,)).fetchone()
                created = row["created"] if row and row["built_face_id"] == built_face_id else now
                conn.execute("INSERT OR REPLACE INTO built_faces (account_id, built_face_id, created, updated) "
                             "VALUES (?, ?, ?, ?)", (account_id, built_face_id, created, now))
        finally:
            conn.close()
        return self.get_built_face(account_id)

    def get_built_face(self, account_id):
        """-> {"built_face_id", "created", "updated"} 또는 None (없거나 계정이 없음)."""
        if not isinstance(account_id, str):
            return None
        conn = self._connect()
        try:
            row = conn.execute("SELECT built_face_id, created, updated FROM built_faces WHERE account_id = ?",
                               (account_id,)).fetchone()
        finally:
            conn.close()
        return dict(row) if row else None

    def clear_built_face(self, account_id):
        """그 계정의 만든 얼굴 가리키기를 지운다. 지운 것이 있으면 True."""
        if not isinstance(account_id, str):
            return False
        conn = self._connect()
        try:
            with conn:
                cur = conn.execute("DELETE FROM built_faces WHERE account_id = ?", (account_id,))
                return cur.rowcount > 0
        finally:
            conn.close()


def open(db_path):  # noqa: A001  (계획서의 이름 accounts.open 을 그대로 쓴다)
    """계정 저장소를 연다 (파일과 표가 없으면 만든다). -> AccountStore."""
    return AccountStore(db_path)

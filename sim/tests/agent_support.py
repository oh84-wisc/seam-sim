"""채팅 에이전트 테스트 도우미 (seam B): 진짜 uvicorn 서버, 쿠키를 기억하는 클라이언트, 가입/로그인, 가상 데이터 루트.

여기서 만드는 계정과 데이터는 모두 가상(FICTIONAL)이다. 네트워크는 127.0.0.1 만 쓴다 (프록시도 쓰지 않는다).
HTTP 클라이언트(urllib)는 테스트 쪽에서만 쓴다. backend.py 는 HTTP 클라이언트를 import 하지 않는다.

쓰는 법:
    info = agent_support.fixture_root(base_dir)               # simulator.fixture 의 가상 루트 ("full" 기본)
    with agent_support.Server(info["root"], model_client=fake) as srv:   # create_app 키워드는 그대로 전달
        c = srv.client()                                      # 쿠키를 기억하는 클라이언트
        c.signup("fict-a", "fictional-pass-1", agent_support.birth_date_for(30))
        st, body = c.json("/api/auth/me")
"""
import json
import threading
import time
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, make_temp_root, remove_temp_root  # noqa: F401  (다른 테스트가 같이 쓴다)

from agent import accounts, paths as agent_paths
from simulator import agent_routes, backend, fixture

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # 프록시를 절대 쓰지 않는다
COOKIE_NAME = agent_routes.COOKIE_NAME

# 기존 서버 도우미(test_backend*.py)가 로그인할 때 쓰는 가상 계정
FICTIONAL_ACCOUNT_ID = "fict-tester"
FICTIONAL_PASSWORD = "fictional-pass-1"


def birth_date_for(age_years, today=None, days_short=0):
    """오늘(today) 딱 만 age_years 살이 되는 생년월일 "YYYY-MM-DD". days_short 일 만큼 늦게 태어난 날 (나이 하나 모자람).

    2월 29일에 오늘이 걸리면 그 해에 2월 29일이 없을 수 있어서 2월 28일로 한다.
    """
    today = today or date.today()
    try:
        birth = today.replace(year=today.year - age_years)
    except ValueError:
        birth = today.replace(year=today.year - age_years, day=28)
    return (birth + timedelta(days=days_short)).isoformat()


def fixture_root(base, scenario="full"):
    """simulator.fixture 로 가상 데이터 루트를 base/<scenario> 에 만든다. -> fixture.build 의 dict ("root" 등)."""
    return fixture.build(Path(base) / scenario, scenario)


def accounts_store(root):
    """그 데이터 루트의 계정 저장소 (<root>/agent/accounts.sqlite3)."""
    return accounts.open(agent_paths.accounts_db_path(root))


def seed_account(root, account_id=FICTIONAL_ACCOUNT_ID, password=FICTIONAL_PASSWORD, birth_date=None, profile=None):
    """가상 계정 하나를 데이터 루트에 넣는다 (이미 있으면 그대로 둔다). -> 계정 id."""
    store = accounts_store(root)
    if not store.has_account(account_id):
        store.create_account(account_id, password, birth_date or birth_date_for(30), profile=profile)
    return account_id


class Client:
    """127.0.0.1 서버를 부르는 작은 클라이언트. 받은 세션 쿠키를 기억해서 다음 요청에 붙인다."""

    def __init__(self, port):
        self.port = port
        self.cookies = {}          # 이름 -> 값
        self.last_set_cookies = []  # 마지막 응답의 Set-Cookie 줄들 (그대로)

    def cookie_header(self):
        return "; ".join("%s=%s" % kv for kv in self.cookies.items())

    def _remember(self, headers):
        self.last_set_cookies = headers.get_all("Set-Cookie") or []
        for line in self.last_set_cookies:
            name, _, rest = line.partition("=")
            value = rest.split(";", 1)[0]
            attrs = [a.strip().lower() for a in rest.split(";")[1:]]
            if value == "" or "max-age=0" in attrs:
                self.cookies.pop(name.strip(), None)   # 지우라는 쿠키
            else:
                self.cookies[name.strip()] = value

    def req(self, path, method="GET", body=None, raw=None, headers=None, host=None, cookies=True):
        """-> (상태, 응답 헤더, 본문 바이트). cookies=False 면 기억한 쿠키를 붙이지 않는다."""
        data = raw if raw is not None else (json.dumps(body).encode("utf-8") if body is not None else None)
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (self.port, path), data=data, method=method)
        if data is not None:
            r.add_header("Content-Type", "application/json")
        if host is not None:
            r.add_header("Host", host)
        if cookies and self.cookies:
            r.add_header("Cookie", self.cookie_header())
        for k, v in (headers or {}).items():
            r.add_header(k, v)
        try:
            with OPENER.open(r, timeout=30) as f:
                self._remember(f.headers)
                return f.status, f.headers, f.read()
        except urllib.error.HTTPError as e:
            self._remember(e.headers)
            return e.code, e.headers, e.read()

    def json(self, path, **kw):
        """-> (상태, JSON 본문)."""
        status, _, b = self.req(path, **kw)
        return status, json.loads(b.decode("utf-8"))

    def signup(self, account_id, password, birth_date, profile=None):
        body = {"id": account_id, "password": password, "birth_date": birth_date}
        if profile is not None:
            body["profile"] = profile
        return self.json("/api/auth/signup", method="POST", body=body)

    def login(self, account_id=FICTIONAL_ACCOUNT_ID, password=FICTIONAL_PASSWORD):
        return self.json("/api/auth/login", method="POST", body={"id": account_id, "password": password})

    def logout(self):
        return self.json("/api/auth/logout", method="POST", body={})


def sign_in(root, port, account_id=FICTIONAL_ACCOUNT_ID, password=FICTIONAL_PASSWORD):
    """가상 계정을 루트에 넣고 그 서버에 로그인한다. -> 요청에 붙일 Cookie 헤더 값 ("psim_session=...")."""
    seed_account(root, account_id, password)
    c = Client(port)
    status, body = c.login(account_id, password)
    if status != 200:
        raise RuntimeError("fictional test login failed: %s %s" % (status, body))
    return c.cookie_header()


class Server:
    """create_app + make_server(포트 0, 127.0.0.1) 를 스레드에서 띄운다 (진짜 uvicorn).

    create_app 의 키워드(model_client, clock, viewer_dir, ...)는 그대로 넘긴다. with 문으로 쓰면 끝에 멈춘다.
    """

    def __init__(self, root, review=False, **create_app_kw):
        self.root = root
        self.app = backend.create_app(root, review, **create_app_kw)
        self.ctx = self.app.state.ctx
        self.srv = backend.make_server(self.app, 0)
        self.thread = threading.Thread(target=self.srv.run, daemon=True)
        self.thread.start()
        t0 = time.time()
        while not self.srv.started:
            if time.time() - t0 > 20 or not self.thread.is_alive():
                raise RuntimeError("server did not start")
            time.sleep(0.02)
        self.addrs = [s.getsockname() for srv in self.srv.servers for s in srv.sockets]
        self.port = self.addrs[0][1]

    def client(self):
        """쿠키가 비어 있는 새 클라이언트."""
        return Client(self.port)

    def signed_in_client(self, account_id=FICTIONAL_ACCOUNT_ID, password=FICTIONAL_PASSWORD):
        """가상 계정을 루트에 넣고 로그인한 클라이언트."""
        seed_account(self.root, account_id, password)
        c = self.client()
        status, body = c.login(account_id, password)
        if status != 200:
            raise RuntimeError("fictional test login failed: %s %s" % (status, body))
        return c

    def close(self):
        self.srv.should_exit = True
        self.thread.join(timeout=20)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

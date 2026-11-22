"""로그인 세션: 서버 메모리에만 있는 "토큰 -> 세션" 표 (스펙 'Accounts and sessions').

- 토큰은 secrets.token_urlsafe(32) 로 만든 무작위 글자다. 쿠키에는 이 토큰만 들어간다.
- 세션은 메모리에만 있다: 로그아웃하면 지워지고, 서버를 다시 켜면 모두 없어진다 (파일에 쓰지 않는다).
- uvicorn 이 처리 함수를 여러 스레드에서 돌릴 수 있으므로, 표를 읽고 쓸 때는 언제나 잠금(lock)을 잡는다.
- 세션마다 lock 이 하나 더 있다: 나중 단위(채팅 턴, 상담 연결)가 같은 세션의 요청을 한 번에 하나씩 처리할 때 쓴다.

세션이 들고 있는 것 (나중 단위가 채운다):
  account_id        로그인한 계정 id
  trace_session_id  추적 기록에 쓰는 무작위 id (trace.new_session_id, 계정 id 와 관계없음)
  conversation      대화 목록 (모델에 보내는 messages 모양, 처음에는 [])
  safety            안전 경로 표시 (한 번 True 가 되면 로그아웃까지 그대로)
  handoff           상담 연결 상태: "none" | "suggested" | "summary" | "open"
  handoff_summary   상담 연결 요약 초안 (없으면 None)
  offers            기다리는 제안 {제안 id: 제안 dict}
  extra             나중 단위가 쓰는 작은 값들 (예: 상담 노트 제안 횟수)
"""
import secrets
import threading
import time

from agent import trace

TOKEN_BYTES = 32
HANDOFF_STATES = ("none", "suggested", "summary", "open")


class Session:
    """로그인 한 번 = 세션 하나. 값은 메모리에만 있다."""

    def __init__(self, token, account_id):
        self.token = token
        self.account_id = account_id
        self.trace_session_id = trace.new_session_id()
        self.created = time.time()
        self.conversation = []
        self.safety = False
        self.handoff = "none"
        self.handoff_summary = None
        self.offers = {}
        self.extra = {}
        # 같은 세션의 요청을 한 번에 하나씩 처리하고 싶을 때 쓰는 잠금 (with session.lock: ...)
        self.lock = threading.RLock()


class SessionStore:
    """토큰 -> Session. 모든 동작은 잠금 안에서 한다 (여러 스레드에서 불러도 안전)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._by_token = {}

    def create(self, account_id):
        """새 세션을 만들고 돌려준다. 토큰은 무작위 (secrets.token_urlsafe(32))."""
        with self._lock:
            token = secrets.token_urlsafe(TOKEN_BYTES)
            while token in self._by_token:          # 거의 일어나지 않지만, 겹치면 다시 만든다
                token = secrets.token_urlsafe(TOKEN_BYTES)
            s = Session(token, account_id)
            self._by_token[token] = s
            return s

    def get(self, token):
        """토큰으로 세션을 찾는다. 없거나 글자가 아니면 None."""
        if not isinstance(token, str) or not token:
            return None
        with self._lock:
            return self._by_token.get(token)

    def delete(self, token):
        """로그아웃: 세션을 지운다. 지웠으면 True, 원래 없었으면 False."""
        if not isinstance(token, str):
            return False
        with self._lock:
            return self._by_token.pop(token, None) is not None

    def count(self):
        with self._lock:
            return len(self._by_token)

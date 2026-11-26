"""채팅 에이전트 쪽 웹 경로 (seam B): 가입, 로그인, 로그아웃, 내 계정. 나중 단위(T8, T10-T12)가 여기에 더한다.

backend.create_app 이 register(app, ctx) 를 부른다. ctx 는 backend.Context 이고, 이 파일이 쓰는 것은:
  ctx.accounts()   계정 저장소 (agent.accounts.AccountStore, 처음 쓸 때 연다)
  ctx.sessions     세션 표 (agent.sessions.SessionStore, 메모리에만)
  ctx.today()      오늘 날짜 (성인 확인에 쓴다; 테스트는 create_app(clock=...) 으로 바꾼다)
  ctx.model_client 모델 클라이언트 (없으면 None; 이 단위는 쓰지 않는다)

로그인 확인은 두 겹이다:
  1) backend.LoginRequired: /api/ 아래에서 공개 경로가 아닌 모든 주소를 세션 없이 부르면 401 (없는 주소도).
  2) 경로 안에서 require_session(request) 로 세션을 꺼낸다 (세션이 없으면 RouteError 401).

나중 단위가 경로를 더하는 방법 (register 안이나 자기 register_xxx(app, ctx) 함수에서):
    @app.post("/api/chat/message")
    async def chat_message(request: Request):
        session = require_session(request)        # Session (없으면 401 error.E_LOGIN_REQUIRED)
        body = await read_json(request)           # dict (아니면 400 error.E_BAD_REQUEST)
        ...
        raise RouteError(409, "error.E_HANDOFF_STATE")   # 오류는 {"error": 키, ...} 로 바뀐다

응답 모양:
  POST /api/auth/signup {id, password, birth_date: "YYYY-MM-DD", profile?}
       200 {"account": {"id", "birth_date"}} + 세션 쿠키 (가입하면 바로 로그인된다)
       400 {"error": "error.E_UNDER_19", "field": "birth_date", "support_key": "signup.under_19_support"} (아무것도 안 씀)
       400 {"error": <AccountError 키>, "field": <id|password|birth_date|profile>}  (E_BAD_ID, E_PASSWORD_SHORT,
           E_BAD_BIRTH_DATE, E_BAD_PROFILE, E_ID_TAKEN)
       400 {"error": "error.E_BAD_REQUEST"} (JSON 이 아님)
  POST /api/auth/login {id, password}
       200 {"account": {"id", "birth_date"}} + 세션 쿠키
       401 {"error": "error.E_LOGIN_FAILED"}  없는 id 와 틀린 비밀번호가 똑같다 (상태도 본문도)
  POST /api/auth/logout  (로그인 필요) 200 {"ok": true} + 쿠키 지우기. 그 토큰은 다시 쓸 수 없다.
  GET  /api/auth/me      (로그인 필요) 200 {"account": {"id", "birth_date"}}
  로그인이 필요한데 세션이 없으면 401 {"error": "error.E_LOGIN_REQUIRED"}.
  GET  /api/account/profile (로그인 필요) 200 {"profile": {필드: {"none", "text"}}}  (프로필이 없으면 {})
       결과(findings)는 저장하지 않으므로 GET 에는 없다. 결과는 PUT 응답에서만 온다.
  PUT  /api/account/profile {profile} (로그인 필요)
       200 {"profile": 저장된 프로필, "findings": [{"key": "profile.finding.<종류>", "fields": {...}}]}
       결과가 있어도 언제나 저장한다. 모델 오류/없음이면 코드 결과 + profile.finding.check_unavailable.
       400 {"error": "error.E_BAD_PROFILE", "field": "profile"}  (profile 칸이 없거나 모양이 틀림, 아무것도 안 씀)

채팅 (T10, 로그인 필요; 자세한 모양은 아래 "채팅" 부분의 설명):
  POST /api/chat/message {text}            -> 200 턴 결과 | 400 E_EMPTY_MESSAGE/E_BAD_REQUEST | 409 E_HANDOFF_STATE
                                              | 503 E_MODEL_NO_CLIENT | 503 E_SOURCES_NOT_CHECKED
  POST /api/chat/offer {offer_id, answer}  -> 200 {"open": {"face_id","treatment"}} | 200 {} | 404 E_NO_OFFER ...
  GET  /api/chat/state                     -> 200 {"safety_path","handoff","offers","notices","chat_error"}
                                              (+ "handoff_summary", "label_key" 이 summary/open 상태일 때)

상담 연결 (T11, 로그인 필요; 자세한 모양은 아래 "상담 연결" 부분의 설명):
  POST /api/chat/handoff/start   none|suggested -> summary (요약 초안)
  POST /api/chat/handoff/send    {summary} summary -> open (handoff.start)
  POST /api/chat/handoff/cancel  summary -> none (안내 없음)
  POST /api/chat/handoff/end     open -> none (handoff.end)
  POST /api/chat/offer           handoff 제안: yes -> summary, no -> none (안내 없음)

상담 노트 (T12, 로그인 필요; 자세한 모양은 아래 "상담 노트" 부분의 설명):
  POST /api/chat/notes                       버튼 = 승인: 초안 -> 저장 -> {"note", "notices", "error_key"}
  POST /api/chat/offer                       consult_notes 제안: yes -> 같은 일, no -> {} (아무것도 저장 안 함)
  GET  /api/account/notes                    {"notes": [...]} 최신 먼저
  GET  /api/account/notes/{id}/download      text/markdown 파일 (.md), 내 노트만 (아니면 404)

쿠키: psim_session=<무작위 토큰>; HttpOnly; Path=/; SameSite=Strict
  - HttpOnly: 페이지의 자바스크립트가 토큰을 읽지 못한다.
  - SameSite=Strict: 다른 사이트에서 시작한 요청에는 쿠키가 붙지 않는다.
  - Secure 는 일부러 붙이지 않는다: 서버는 127.0.0.1 의 http 로만 돌고 (https 없음), Secure 쿠키는
    http 에서 브라우저가 보내지 않기 때문이다. 밖으로 배포하는 서비스라면 https + Secure 가 필요하다.
"""
import json
import logging
import time

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from agent import accounts
from agent import handoff as agent_handoff
from agent import notes as agent_notes
from agent import profile_check
from agent import settings as agent_settings
from agent import sources as agent_sources
from agent import tools as agent_tools
from agent import trace as agent_trace
from agent import turn as agent_turn
from agent.model_client import BudgetReached, ModelError

log = logging.getLogger("simulator.agent_routes")

COOKIE_NAME = "psim_session"
MAX_BODY_BYTES = 64 * 1024
LOGIN_REQUIRED_KEY = "error.E_LOGIN_REQUIRED"
LOGIN_FAILED_KEY = "error.E_LOGIN_FAILED"
UNDER_19_KEY = "error.E_UNDER_19"
UNDER_19_SUPPORT_KEY = "signup.under_19_support"
BAD_REQUEST_KEY = "error.E_BAD_REQUEST"
BAD_PROFILE_KEY = "error.E_BAD_PROFILE"
# 채팅 (T10)
EMPTY_MESSAGE_KEY = "error.E_EMPTY_MESSAGE"
NO_CLIENT_KEY = "error.E_MODEL_NO_CLIENT"
SOURCES_KEY = "error.E_SOURCES_NOT_CHECKED"
HANDOFF_STATE_KEY = "error.E_HANDOFF_STATE"
NO_OFFER_KEY = "error.E_NO_OFFER"
NOT_FOUND_KEY = "error.E_NOT_FOUND"
SAFETY_PATH_KEY = "error.E_SAFETY_PATH"
SAFETY_CHAT_NOTICE_KEY = "notice.safety_path_chat"
ANSWERS = ("yes", "no")


class RouteError(Exception):
    """에이전트 경로의 오류 응답: HTTP 상태 + strings.json 의 오류 키 (+ 덧붙일 값)."""

    def __init__(self, status, error_key, **extra):
        super().__init__(error_key)
        self.status, self.error_key, self.extra = status, error_key, extra


def error_response(status, error_key, **extra):
    """오류 응답 하나: {"error": 키, ...덧붙일 값}."""
    return JSONResponse(dict(extra, error=error_key), status_code=status)


# ---------------- 쿠키와 세션 ----------------

def session_token(request):
    """요청 쿠키의 세션 토큰 (없으면 None)."""
    return request.cookies.get(COOKIE_NAME)


def current_session(ctx, request):
    """지금 요청의 세션 (로그인 안 했으면 None)."""
    return ctx.sessions.get(session_token(request))


def require_session(request):
    """로그인한 세션을 돌려준다. 세션이 없으면 401 error.E_LOGIN_REQUIRED (RouteError)."""
    s = current_session(request.app.state.ctx, request)
    if s is None:
        raise RouteError(401, LOGIN_REQUIRED_KEY)
    return s


def set_session_cookie(response, token):
    # 쿠키 글은 직접 쓴다 (대소문자까지 정확히: HttpOnly, SameSite=Strict). Secure 가 없는 이유는 모듈 설명.
    response.headers.append("set-cookie", "%s=%s; HttpOnly; Path=/; SameSite=Strict" % (COOKIE_NAME, token))


def clear_session_cookie(response):
    # 빈 값 + Max-Age=0 이면 브라우저가 쿠키를 지운다
    response.headers.append("set-cookie", "%s=; Max-Age=0; HttpOnly; Path=/; SameSite=Strict" % COOKIE_NAME)


async def read_json(request):
    """요청 본문을 JSON 객체(dict)로 읽는다. 너무 크거나, JSON 이 아니거나, 객체가 아니면 400."""
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise RouteError(400, BAD_REQUEST_KEY)
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RouteError(400, BAD_REQUEST_KEY)
    if not isinstance(body, dict):
        raise RouteError(400, BAD_REQUEST_KEY)
    return body


def _account_out(acc):
    """응답에 넣는 계정 정보: id 와 생년월일만 (해시, 소금은 절대 없음)."""
    return {"id": acc["id"], "birth_date": acc["birth_date"]}


def _signed_in(ctx, request, acc):
    """새 세션을 만들고 쿠키를 붙인 응답. 이미 들고 온 옛 세션은 지운다."""
    old = session_token(request)
    if old:
        ctx.sessions.delete(old)
    s = ctx.sessions.create(acc["id"])
    resp = JSONResponse({"account": _account_out(acc)})
    set_session_cookie(resp, s.token)
    return resp


# ---------------- 경로 ----------------

def register(app, ctx):
    """가입, 로그인, 로그아웃, 내 계정 경로를 앱에 붙인다."""

    @app.exception_handler(RouteError)
    async def _route_error(request, exc):
        return error_response(exc.status, exc.error_key, **exc.extra)

    @app.post("/api/auth/signup")
    async def signup(request: Request):
        body = await read_json(request)
        try:
            # 성인 확인(만 19세)과 모든 입력 검사는 저장소가 쓰기 전에 한다
            acc = ctx.accounts().create_account(body.get("id"), body.get("password"), body.get("birth_date"),
                                                today=ctx.today(), profile=body.get("profile"))
        except accounts.AccountError as e:
            if e.error_key == UNDER_19_KEY:
                # 만 19세 미만: 아무것도 쓰지 않았다. 따뜻한 안내 문구 키를 같이 보낸다
                raise RouteError(400, UNDER_19_KEY, field=e.field, support_key=UNDER_19_SUPPORT_KEY)
            raise RouteError(400, e.error_key, field=e.field)
        # 가입하면 바로 로그인된다 (계획 메모)
        return _signed_in(ctx, request, acc)

    @app.post("/api/auth/login")
    async def login(request: Request):
        body = await read_json(request)
        acc = ctx.accounts().verify(body.get("id"), body.get("password"))
        if acc is None:
            # 없는 id 와 틀린 비밀번호는 똑같은 401 응답 (어느 쪽인지 알려 주지 않는다)
            raise RouteError(401, LOGIN_FAILED_KEY)
        return _signed_in(ctx, request, acc)

    @app.post("/api/auth/logout")
    async def logout(request: Request):
        s = require_session(request)
        ctx.sessions.delete(s.token)
        resp = JSONResponse({"ok": True})
        clear_session_cookie(resp)
        return resp

    @app.get("/api/auth/me")
    async def me(request: Request):
        s = require_session(request)
        acc = ctx.accounts().get_account(s.account_id)
        if acc is None:
            # 계정이 사라졌다 (예: DB 파일을 지움): 세션도 지우고 다시 로그인하게 한다
            ctx.sessions.delete(s.token)
            raise RouteError(401, LOGIN_REQUIRED_KEY)
        return {"account": _account_out(acc)}

    register_profile(app, ctx)
    register_chat(app, ctx)
    register_handoff(app, ctx)
    register_notes(app, ctx)


# ---------------- 건강 프로필 (T8) ----------------

def _save_and_check(ctx, s, raw_profile):
    """스레드에서 돈다 (모델 호출이 느리므로). 세션 잠금 안에서: 검사 -> 저장 -> 프로필 검사 + 추적 한 줄."""
    with s.lock:   # 한 세션의 요청은 한 번에 하나씩
        try:
            profile = accounts.validate_profile(raw_profile)
            stored = ctx.accounts().put_profile(s.account_id, profile)
        except accounts.AccountError as e:
            raise RouteError(400, e.error_key, field=e.field)
        except accounts.UnknownAccount:
            ctx.sessions.delete(s.token)
            raise RouteError(401, LOGIN_REQUIRED_KEY)
        # 저장은 이미 끝났다. 검사는 결과만 만든다 (저장을 막지 않는다)
        findings = profile_check.check_profile(stored, ctx.model_client, ctx.root, s.trace_session_id)
        return {"profile": stored, "findings": findings}


def register_profile(app, ctx):
    """내 건강 프로필 보기/저장 경로."""

    @app.get("/api/account/profile")
    async def get_profile(request: Request):
        s = require_session(request)
        profile = ctx.accounts().get_profile(s.account_id)
        if profile is None:
            # 계정이 사라졌다: 다시 로그인하게 한다
            ctx.sessions.delete(s.token)
            raise RouteError(401, LOGIN_REQUIRED_KEY)
        return {"profile": profile}

    @app.put("/api/account/profile")
    async def put_profile(request: Request):
        s = require_session(request)
        body = await read_json(request)
        if "profile" not in body:
            raise RouteError(400, BAD_PROFILE_KEY, field="profile")
        # 모델 호출은 이벤트 루프 밖 스레드에서 (다른 요청을 막지 않게)
        return await run_in_threadpool(_save_and_check, ctx, s, body["profile"])


# ---------------- 채팅 (T10) ----------------
#
# POST /api/chat/message {"text": 글}
#   턴을 돌리기 전에 (모델을 부르지 않고) 차례로 확인한다. 걸리면 {"error": 키} 만 돌려준다:
#     text 가 글자가 아님              -> 400 error.E_BAD_REQUEST
#     빈 글 (공백뿐)                   -> 400 error.E_EMPTY_MESSAGE
#     상담 연결이 "open"               -> 모델 대신 안전 검사 + 가상 의료진 답 (T11, 아래 "상담 연결" 설명)
#     모델 클라이언트 없음 (.env 키 없음) -> 503 error.E_MODEL_NO_CLIENT
#     출처 확인 안 됨 (sources.check_ready) -> 503 error.E_SOURCES_NOT_CHECKED
#   턴이 돌았으면 언제나 200 + TurnResult.to_public_dict() (trace 는 절대 보내지 않는다):
#     {"route", "blocks": [{"text", "citations": [{"source_id","title","url","passage"}]}],
#      "offers": [{"id","kind","data"}], "notices": [키...], "safety_path": bool,
#      "safety_class": 이번 검사 결과|null, "error_key": 키|null}
#   모델 오류·거절·시간 초과·비용 한도도 "턴이 돈 것"이다: 200, route "error", error_key 와 notices 에 고정 키
#   (error.E_MODEL_API / E_MODEL_REFUSAL / E_MODEL_TIMEOUT / E_BUDGET_REACHED). 위기 신호가 있었으면 notices 맨 앞이
#   crisis.message. 예외 글은 응답에 절대 없다. 턴마다 추적 한 줄을 쓴다 (trace.write_trace).
#
# POST /api/chat/offer {"offer_id": id, "answer": "yes"|"no"}
#   answer 가 yes/no 가 아님 -> 400 error.E_BAD_REQUEST, 기다리는 제안이 아님 -> 404 error.E_NO_OFFER.
#   제안 종류마다 처리 함수 하나 (OFFER_ANSWERS[kind]). 처리 함수가 없는 종류 -> 409 error.E_NO_OFFER (제안은 남는다).
#   illustration: no -> 200 {} (제안을 지운다, 채팅은 그대로 이어진다)
#                 yes -> 제안을 지우고, 안전 경로면 403 error.E_SAFETY_PATH, 열 얼굴이 없어졌으면 409 error.E_NO_OFFER,
#                        아니면 200 {"open": {"face_id", "treatment"}} (시뮬레이터 탭을 그 얼굴과 시술로 연다)
#   handoff (T11): 아래 "상담 연결" 설명. T12 (consult_notes) 는 register_offer_answer("consult_notes", 함수) 처럼 더한다.
#   함수 모양: fn(ctx, session, offer, answer) -> dict (응답 본문). 세션 잠금 안, 스레드에서 불린다. 오류는 RouteError.
#
# GET /api/chat/state
#   {"safety_path": bool, "handoff": "none"|"suggested"|"summary"|"open",
#    "offers": [{"id","kind","data"}] (기다리는 제안), "notices": ["notice.safety_path_chat"] 또는 [],
#    "chat_error": null | "error.E_MODEL_NO_CLIENT" | "error.E_SOURCES_NOT_CHECKED"}  (대화 내용과 trace 는 없다)
#
# 비밀: 추적 줄에서 ctx.trace_secrets (serve 가 넣는 API 키) 를 지운다. 비밀번호는 로그인 때만 쓰고 세션에
# 남지 않으므로 채팅 경로는 비밀번호를 모른다 (넘길 것도, 기록될 것도 없다).

# 제안 종류 -> 답 처리 함수 fn(ctx, session, offer, answer) -> dict
OFFER_ANSWERS = {}


def register_offer_answer(kind, fn):
    """제안 종류 하나의 예/아니오 처리 함수를 더한다 (T11 handoff, T12 consult_notes 가 쓴다)."""
    OFFER_ANSWERS[kind] = fn
    return fn


def public_offer(offer):
    """브라우저로 보내는 제안 모양 {"id", "kind", "data"}.

    handoff 제안의 data 는 언제나 {} 이다: 모델이 쓴 reason 글은 인용 검사를 거치지 않으므로 화면에 보내지 않는다.
    """
    data = {} if offer.get("kind") == "handoff" else dict(offer.get("data") or {})
    return {"id": offer["id"], "kind": offer["kind"], "data": data}


def chat_unavailable_key(ctx, config=None):
    """채팅을 지금 쓸 수 없는 이유 키 (쓸 수 있으면 None). 모델은 부르지 않는다."""
    if ctx.model_client is None:
        return NO_CLIENT_KEY
    ok, _reason = agent_sources.check_ready(ctx.root, ctx.source_list_path, config=config,
                                            config_path=ctx.agent_config_path)
    # reason 은 주인용 영어 글이다. 화면에는 고정 키만 보낸다
    return None if ok else SOURCES_KEY


def _write_turn_trace(ctx, record):
    """턴의 추적 한 줄을 쓴다. 실패해도 사용자의 답은 막지 않고, 경고 한 줄만 남긴다 (내용, 비밀 없음)."""
    try:
        agent_trace.write_trace(ctx.root, record, secrets=ctx.trace_secrets)
    except (OSError, agent_trace.TraceError) as e:
        log.warning("chat: trace line not written (%s)", type(e).__name__)


def _chat_turn(ctx, s, text):
    """스레드에서 돈다. 세션 잠금 안에서: 확인 (모델 호출 없음) -> run_turn -> 추적 한 줄 -> 공개 결과."""
    with s.lock:   # 한 세션의 요청은 한 번에 하나씩
        if s.handoff == "open":
            # 상담 연결 중: 에이전트는 답하지 않는다. 안전 검사 + 가상 의료진 답 (T11)
            return _handoff_message(ctx, s, text)
        if ctx.model_client is None:
            raise RouteError(503, NO_CLIENT_KEY)
        # 설정, 프롬프트, 출처 목록은 요청마다 파일에서 새로 읽는다 (작은 JSON; 고친 파일이 바로 쓰인다)
        config = agent_settings.load_agent_config(ctx.agent_config_path)
        ok, _reason = agent_sources.check_ready(ctx.root, ctx.source_list_path, config=config)
        if not ok:
            # 출처 확인이 지금 목록과 맞지 않는다: 모델을 부르지 않는다
            raise RouteError(503, SOURCES_KEY)
        entries = agent_sources.load_list(ctx.source_list_path, config)
        prompts = agent_settings.load_prompts(ctx.prompts_path)
        profile = ctx.accounts().get_profile(s.account_id)
        if profile is None:
            # 계정이 사라졌다: 다시 로그인하게 한다
            ctx.sessions.delete(s.token)
            raise RouteError(401, LOGIN_REQUIRED_KEY)
        treatments = agent_tools.visible_change_treatments(ctx.vcs())
        result = agent_turn.run_turn(
            s, text, ctx.model_client, sources_entries=entries, data_root=ctx.root, prompts=prompts,
            config=config, strings=ctx.strings(), placeholders=ctx.placeholders, profile=profile,
            treatments=treatments)
        # 추적은 서버 쪽 기록에만 (숨긴 초안이 들어 있으므로 응답에는 절대 넣지 않는다)
        _write_turn_trace(ctx, result.trace)
        out = result.to_public_dict()
        # 제안도 공개 모양으로 (handoff 제안의 모델 reason 글은 보내지 않는다, T11)
        out["offers"] = [public_offer(o) for o in out["offers"]]
        return out


def _answer_illustration(ctx, s, offer, answer):
    """그림 제안의 답. no -> {} . yes -> 안전 경로를 다시 보고 열 얼굴 {"open": {"face_id", "treatment"}}."""
    s.offers.pop(offer["id"], None)   # 답한 제안은 더 기다리지 않는다
    if answer == "no":
        return {}
    if s.safety:
        # 제안 뒤에 안전 경로가 켜졌을 수 있다: 코드가 다시 확인해서 거절한다
        raise RouteError(403, SAFETY_PATH_KEY)
    treatment = (offer.get("data") or {}).get("treatment")
    target = ctx.placeholders.open_target(treatment) if ctx.placeholders is not None else None
    if target is None:
        # 그 사이 그림을 보여 줄 수 없게 됐다 (예: 목록이 바뀜)
        raise RouteError(409, NO_OFFER_KEY)
    face_id, t = target
    return {"open": {"face_id": face_id, "treatment": t}}


register_offer_answer("illustration", _answer_illustration)


def _answer_offer(ctx, s, offer_id, answer):
    """스레드에서 돈다. 세션 잠금 안에서 제안을 찾아 종류별 처리 함수에 넘긴다."""
    with s.lock:
        offer = s.offers.get(offer_id) if isinstance(offer_id, str) else None
        if offer is None:
            raise RouteError(404, NO_OFFER_KEY)
        fn = OFFER_ANSWERS.get(offer.get("kind"))
        if fn is None:
            # 아직 처리하는 단위가 없는 종류 (T11/T12 전): 제안은 그대로 두고 고정 키만
            raise RouteError(409, NO_OFFER_KEY)
        return fn(ctx, s, offer, answer)


def _notify_safety_path(ctx, s):
    """세션이 안전 경로로 바뀐 그때 부른다: ctx.builder_hooks.on_safety_path 의 함수들 (없으면 아무것도 안 함).
    실패는 로그에 종류만 남기고 채팅 응답은 그대로 둔다."""
    hooks = getattr(ctx, "builder_hooks", None)
    for fn in list(getattr(hooks, "on_safety_path", None) or ()):
        try:
            fn(s.account_id)
        except Exception as e:  # noqa: BLE001
            log.warning("safety path hook failed (%s)", type(e).__name__)


def register_chat(app, ctx):
    """채팅 메시지, 제안 답, 채팅 상태 경로."""

    @app.post("/api/chat/message")
    async def chat_message(request: Request):
        s = require_session(request)
        body = await read_json(request)
        text = body.get("text")
        if not isinstance(text, str):
            raise RouteError(400, BAD_REQUEST_KEY)
        text = text.strip()
        if not text:
            raise RouteError(400, EMPTY_MESSAGE_KEY)
        # 모델 호출은 느리므로 이벤트 루프 밖 스레드에서
        was_safety = bool(s.safety)
        try:
            return await run_in_threadpool(_chat_turn, ctx, s, text)
        finally:
            # 이 메시지로 안전 경로가 켜졌으면 바로 알린다 (얼굴 만들기: 그 계정의 빌드 취소, 후보 지우기)
            if not was_safety and s.safety:
                _notify_safety_path(ctx, s)

    @app.post("/api/chat/offer")
    async def chat_offer(request: Request):
        s = require_session(request)
        body = await read_json(request)
        answer = body.get("answer")
        if answer not in ANSWERS:
            raise RouteError(400, BAD_REQUEST_KEY)
        return await run_in_threadpool(_answer_offer, ctx, s, body.get("offer_id"), answer)

    def _state(s):
        # 잠금은 잡지 않는다: 긴 턴이 도는 동안에도 상태를 바로 읽을 수 있게 (dict 복사는 한 번에 끝난다)
        offers = [public_offer(o) for o in dict(s.offers).values()]
        safety, handoff = bool(s.safety), s.handoff
        out = {"safety_path": safety, "handoff": handoff, "offers": offers,
               "notices": [SAFETY_CHAT_NOTICE_KEY] if safety else [],
               "chat_error": chat_unavailable_key(ctx)}
        out.update(handoff_state_extra(s))   # summary/open 이면 요약 글과 라벨 키 (T11)
        return out

    @app.get("/api/chat/state")
    async def chat_state(request: Request):
        s = require_session(request)
        # 출처 확인은 파일 해시를 읽으므로 스레드에서
        return await run_in_threadpool(_state, s)


# ---------------- 상담 연결 (T11) ----------------
#
# 상태 규칙은 agent/handoff.py 의 모듈 설명. 틀린 상태의 요청 -> 409 {"error": "error.E_HANDOFF_STATE"} (상태 그대로).
# 모든 상담 연결 경로는 스레드에서, 세션 잠금 안에서 돈다.
#
# POST /api/chat/handoff/start {}   (버튼 = 승인)  none|suggested -> summary
#   모델 없음 503 E_MODEL_NO_CLIENT, 출처 확인 안 됨 503 E_SOURCES_NOT_CHECKED (요약은 출처를 인용하므로). 상태 그대로.
#   200 {"handoff": "summary", "summary": {"text", "citations": [{"source_id","title","url","passage"}]},
#        "summary_status": "drafted"|"rewritten"|"trimmed"|"fallback", "label_key": "handoff.clinician_label", "notices": []}
#   모델 오류·비용 한도: 200 {"handoff": 이전 상태, "error_key": 키, "notices": [키]} (상태도 제안도 그대로)
#   기다리던 handoff 제안은 summary 로 갈 때 지운다. 요약 초안마다 추적 한 줄 (경로 suggest_handoff).
# POST /api/chat/offer {offer_id, answer} (handoff 제안)
#   yes -> /handoff/start 와 같은 응답 (trigger "accepted_suggestion"). 오류면 제안이 남는다.
#   no  -> 200 {"handoff": "none", "notices": []} (안내 없음, 제안 지움). 상태가 summary/open 이면 상태는 그대로.
#   상태가 summary/open 인데 yes (오래된 제안) -> 제안을 지우고 409 E_HANDOFF_STATE.
# POST /api/chat/handoff/send {"summary": 글 | null}   summary -> open
#   글은 사용자가 고친 그대로 저장한다 (session.handoff_summary). null/없음 = 초안 그대로.
#   글이 아님 400 E_BAD_REQUEST, 공백뿐 400 E_EMPTY_MESSAGE, 4000자 넘음 400 E_BAD_REQUEST.
#   200 {"handoff": "open", "notices": ["handoff.start"], "label_key": "handoff.clinician_label",
#        "summary": {"text": 보낸 글}}
# POST /api/chat/handoff/cancel {}  summary -> none.  200 {"handoff": "none", "notices": []}
# POST /api/chat/handoff/end {}     open -> none.     200 {"handoff": "none", "notices": ["handoff.end"],
#                                                         "label_key": "handoff.clinician_label"}
# POST /api/chat/message 이 open 일 때 (에이전트 호출 없음, 안전 검사 하나만):
#   200 {"handoff": "open", "reply_key": "handoff.clinician.reply.<topic>", "label_key": "handoff.clinician_label",
#        "notices": [], "safety_path", "safety_class": "none", "error_key": null}
#   안전 검사가 걸림 -> 연결 끝 + 안전 경로: 200 {"route": "crisis"|"safety", "handoff": "none", "blocks": [], "offers": [],
#        "notices": ["crisis.message"?, "handoff.end", "notice.safety_path_chat"], "safety_path": true,
#        "safety_class", "error_key": null, "label_key"}
#   모델 오류 -> 200 {"handoff": "open", "route": "error", "error_key": 키, "notices": [키], "label_key"} (open 그대로)
#   모델 없음 503 E_MODEL_NO_CLIENT. open 인데 보낸 요약이 없는 세션 (경로로는 생기지 않는 상태) -> 409.
#   메시지마다 추적 한 줄: 경로 suggest_handoff (handoff_event clinician_reply) / crisis / safety / error.

SUMMARY_MAX = agent_handoff.MAX_SUMMARY_CHARS


def _handoff_message(ctx, s, text):
    """open 상태의 채팅 메시지 (세션 잠금 안에서 불린다)."""
    if s.handoff_summary is None:
        # open 은 요약을 보내야만 된다. 요약 없는 open 은 틀린 상태이므로 모델을 부르지 않는다
        raise RouteError(409, HANDOFF_STATE_KEY)
    if ctx.model_client is None:
        raise RouteError(503, NO_CLIENT_KEY)
    config = agent_settings.load_agent_config(ctx.agent_config_path)
    prompts = agent_settings.load_prompts(ctx.prompts_path)
    try:
        body, rec = agent_handoff.open_message(s, text, ctx.model_client, prompts=prompts, config=config,
                                               strings=ctx.strings())
    except (ModelError, BudgetReached) as e:
        # 안전 검사를 못 했다: 고정 오류 키만, 연결은 open 그대로
        _write_turn_trace(ctx, agent_handoff.error_trace(s, text, e.error_key, getattr(e, "kind", None)
                                                         or "budget_reached", "clinician_reply"))
        return {"handoff": "open", "route": "error", "error_key": e.error_key, "notices": [e.error_key],
                "label_key": agent_handoff.LABEL_KEY, "safety_path": bool(s.safety)}
    _write_turn_trace(ctx, rec)
    return body


def _start_handoff(ctx, s, trigger):
    """세션 잠금 안에서: 상태 확인 -> 요약 초안 (모델 호출) -> summary. 오류면 상태 그대로."""
    try:
        agent_handoff.require_state(s, ("none", "suggested"), "start")
    except agent_handoff.HandoffStateError:
        raise RouteError(409, HANDOFF_STATE_KEY)
    config = agent_settings.load_agent_config(ctx.agent_config_path)
    key = chat_unavailable_key(ctx, config)
    if key is not None:
        # 모델이 없거나 출처 확인이 맞지 않는다: 모델을 부르지 않는다
        raise RouteError(503, key)
    entries = agent_sources.load_list(ctx.source_list_path, config)
    prompts = agent_settings.load_prompts(ctx.prompts_path)
    profile = ctx.accounts().get_profile(s.account_id)
    if profile is None:
        ctx.sessions.delete(s.token)
        raise RouteError(401, LOGIN_REQUIRED_KEY)
    started = time.monotonic()
    try:
        draft = agent_handoff.draft_summary(s, ctx.model_client, sources_entries=entries, data_root=ctx.root,
                                            prompts=prompts, profile=profile, strings=ctx.strings(),
                                            trigger=trigger)
    except (ModelError, BudgetReached) as e:
        _write_turn_trace(ctx, agent_handoff.error_trace(s, "", e.error_key, getattr(e, "kind", None)
                                                         or "budget_reached", "summary_error"))
        return {"handoff": s.handoff, "error_key": e.error_key, "notices": [e.error_key]}
    _write_turn_trace(ctx, agent_handoff.summary_trace(s, draft, round(time.monotonic() - started, 3)))
    agent_handoff.enter_summary(s, {"text": draft["text"], "citations": draft["citations"],
                                    "status": draft["status"]})
    return {"handoff": "summary", "summary": {"text": draft["text"], "citations": draft["citations"]},
            "summary_status": draft["status"], "label_key": agent_handoff.LABEL_KEY, "notices": []}


def _answer_handoff(ctx, s, offer, answer):
    """상담 연결 제안의 답 (세션 잠금 안). no -> none (안내 없음). yes -> 요약 초안 (버튼과 같다)."""
    if answer == "no":
        agent_handoff.decline(s)
        out = {"handoff": s.handoff, "notices": []}
        if s.handoff == "open":
            out["label_key"] = agent_handoff.LABEL_KEY   # open 상태의 응답에는 언제나 라벨 키
        return out
    if s.handoff not in ("none", "suggested"):
        # 이미 연결 중인데 오래된 제안에 yes: 제안은 지우고 상태는 그대로
        s.offers.pop(offer["id"], None)
        raise RouteError(409, HANDOFF_STATE_KEY)
    # 성공하면 enter_summary 가 제안을 지운다. 오류면 제안이 남아 다시 답할 수 있다
    return _start_handoff(ctx, s, "accepted_suggestion")


register_offer_answer("handoff", _answer_handoff)


def _locked(s, fn, *args):
    """세션 잠금 안에서 fn 을 부르고, 상태 오류는 409 로 바꾼다."""
    with s.lock:
        try:
            return fn(*args)
        except agent_handoff.HandoffStateError:
            raise RouteError(409, HANDOFF_STATE_KEY)


def _send_summary(s, raw):
    if s.handoff != "summary":
        raise RouteError(409, HANDOFF_STATE_KEY)
    if raw is None:
        # 글을 안 보냈으면 초안 그대로
        raw = (agent_handoff.draft_of(s) or {}).get("text") or ""
    if not isinstance(raw, str):
        raise RouteError(400, BAD_REQUEST_KEY)
    text = raw.strip()
    if not text:
        raise RouteError(400, EMPTY_MESSAGE_KEY)
    if len(text) > SUMMARY_MAX:
        raise RouteError(400, BAD_REQUEST_KEY)
    # 저장하는 것은 사용자가 보낸 (고친) 글이다. 초안이 아니다
    notices = agent_handoff.send(s, text)
    return {"handoff": "open", "notices": notices, "label_key": agent_handoff.LABEL_KEY,
            "summary": {"text": s.handoff_summary}}


def _cancel(s):
    agent_handoff.cancel(s)
    return {"handoff": "none", "notices": []}


def _end(s):
    notices = agent_handoff.end(s)
    return {"handoff": "none", "notices": notices, "label_key": agent_handoff.LABEL_KEY}


def handoff_state_extra(s):
    """GET /api/chat/state 에 더할 칸 (summary/open 일 때만): 다시 불러와도 화면을 그릴 수 있게."""
    if s.handoff == "summary":
        d = agent_handoff.draft_of(s) or {}
        return {"handoff_summary": {"text": d.get("text") or "", "citations": list(d.get("citations") or [])},
                "label_key": agent_handoff.LABEL_KEY}
    if s.handoff == "open":
        return {"handoff_summary": {"text": s.handoff_summary or "", "citations": []},
                "label_key": agent_handoff.LABEL_KEY}
    return {}


def register_handoff(app, ctx):
    """상담 연결 시작, 보내기, 취소, 끝 경로."""

    def _start_locked(s):
        with s.lock:
            return _start_handoff(ctx, s, "button")

    @app.post("/api/chat/handoff/start")
    async def handoff_start(request: Request):
        s = require_session(request)
        await read_json_or_empty(request)
        return await run_in_threadpool(_start_locked, s)

    @app.post("/api/chat/handoff/send")
    async def handoff_send(request: Request):
        s = require_session(request)
        body = await read_json(request)
        return await run_in_threadpool(_locked, s, _send_summary, s, body.get("summary"))

    @app.post("/api/chat/handoff/cancel")
    async def handoff_cancel(request: Request):
        s = require_session(request)
        await read_json_or_empty(request)
        return await run_in_threadpool(_locked, s, _cancel, s)

    @app.post("/api/chat/handoff/end")
    async def handoff_end(request: Request):
        s = require_session(request)
        await read_json_or_empty(request)
        return await run_in_threadpool(_locked, s, _end, s)


async def read_json_or_empty(request):
    """본문이 없어도 되는 POST: 비었으면 {}, 있으면 read_json 과 같은 규칙."""
    raw = await request.body()
    if not raw.strip():
        return {}
    return await read_json(request)


# ---------------- 상담 노트 (T12) ----------------
#
# 규칙과 Markdown 모양은 agent/notes.py 의 모듈 설명. 노트는 승인 뒤에만 만든다 (버튼 = 승인, 제안에 yes).
# 모든 노트 만들기는 스레드에서, 세션 잠금 안에서 돈다.
#
# POST /api/chat/notes {}   (버튼 = 승인)
#   모델 없음 503 E_MODEL_NO_CLIENT, 출처 확인 안 됨 503 E_SOURCES_NOT_CHECKED (모델 호출 없음, 저장 없음).
#   200 {"note": {"id", "created", "markdown", "source_ids"}, "notices": ["notes.saved"], "error_key": null}
#   인용 검사 두 번 걸림 / 남은 글 없음: 200 {"note": null, "notices": ["chat.idk"], "error_key": null} (저장 없음)
#   안전 경로: 200 {"note": null, "notices": ["notice.safety_path_chat"], "error_key": null} (모델 호출 없음, 저장 없음)
#   모델 오류·비용 한도: 200 {"note": null, "notices": [키], "error_key": 키} (저장 없음, 기다리던 제안은 남는다)
#   노트를 만들었으면 (저장 여부와 상관없이) 기다리던 consult_notes 제안을 지운다.
# POST /api/chat/offer {offer_id, answer} (consult_notes 제안)
#   yes -> /api/chat/notes 와 같은 응답 (trigger "accepted_offer"). no -> 200 {} (제안을 지운다, 저장 없음).
# GET /api/account/notes
#   200 {"notes": [{"id", "created", "markdown", "source_ids"}]} 최신 먼저. 다른 계정의 노트는 없다.
# GET /api/account/notes/{id}/download
#   200 text/markdown; charset=utf-8, Content-Disposition: attachment; filename="consult-notes-YYYY-MM-DD-<id>.md"
#   없는 노트, 다른 계정의 노트, 숫자가 아닌 id -> 404 {"error": "error.E_NOT_FOUND"} (있는지도 알리지 않는다).
# 노트 초안마다 추적 한 줄 (경로 consult_notes, 오류는 error).


def _drop_notes_offers(s):
    # 기다리던 상담 노트 제안을 모두 지운다 (이미 답했거나 버튼을 눌렀다)
    for oid in [k for k, o in s.offers.items() if o.get("kind") == "consult_notes"]:
        del s.offers[oid]


def _make_notes(ctx, s, trigger):
    """세션 잠금 안에서: 확인 (모델 호출 없음) -> 초안 -> 저장 -> 추적 한 줄."""
    config = agent_settings.load_agent_config(ctx.agent_config_path)
    key = chat_unavailable_key(ctx, config)
    if key is not None:
        # 모델이 없거나 출처 확인이 맞지 않는다: 모델을 부르지 않는다 (제안은 남는다)
        raise RouteError(503, key)
    entries = agent_sources.load_list(ctx.source_list_path, config)
    prompts = agent_settings.load_prompts(ctx.prompts_path)
    store = ctx.accounts()
    profile = store.get_profile(s.account_id)
    if profile is None:
        # 계정이 사라졌다: 다시 로그인하게 한다
        ctx.sessions.delete(s.token)
        raise RouteError(401, LOGIN_REQUIRED_KEY)
    started = time.monotonic()
    try:
        result = agent_notes.draft(s, ctx.model_client, sources_entries=entries, data_root=ctx.root,
                                   prompts=prompts, profile=profile, strings=ctx.strings(), today=ctx.today(),
                                   trigger=trigger)
    except (ModelError, BudgetReached) as e:
        # 모델 오류: 고정 키만, 아무것도 저장하지 않는다. 제안은 남아 다시 답할 수 있다
        _write_turn_trace(ctx, agent_notes.error_trace(s, e.error_key, getattr(e, "kind", None)
                                                       or "budget_reached", trigger))
        return {"note": None, "notices": [e.error_key], "error_key": e.error_key}
    note = None
    if result["markdown"] is not None:
        try:
            # 승인 뒤의 초안만 여기서 저장한다
            note = agent_notes.save_note(store, s.account_id, result)
        except accounts.UnknownAccount:
            ctx.sessions.delete(s.token)
            raise RouteError(401, LOGIN_REQUIRED_KEY)
    _drop_notes_offers(s)
    _write_turn_trace(ctx, agent_notes.notes_trace(s, result, note["id"] if note else None, trigger,
                                                   round(time.monotonic() - started, 3)))
    return {"note": agent_notes.public_note(note) if note else None,
            "notices": agent_notes.result_notices(result), "error_key": None}


def _answer_consult_notes(ctx, s, offer, answer):
    """상담 노트 제안의 답 (세션 잠금 안). no -> {} (저장 없음). yes -> 버튼과 같다."""
    if answer == "no":
        s.offers.pop(offer["id"], None)
        return {}
    return _make_notes(ctx, s, "accepted_offer")


register_offer_answer("consult_notes", _answer_consult_notes)


def _note_id(raw):
    # 주소의 노트 id: 숫자만 (아니면 None -> 404)
    return int(raw) if isinstance(raw, str) and raw.isascii() and raw.isdigit() and len(raw) < 19 else None


def register_notes(app, ctx):
    """상담 노트 만들기, 목록, 내려받기 경로."""

    def _notes_locked(s):
        with s.lock:   # 한 세션의 요청은 한 번에 하나씩
            return _make_notes(ctx, s, "button")

    @app.post("/api/chat/notes")
    async def chat_notes(request: Request):
        s = require_session(request)
        await read_json_or_empty(request)
        # 모델 호출은 느리므로 이벤트 루프 밖 스레드에서
        return await run_in_threadpool(_notes_locked, s)

    @app.get("/api/account/notes")
    async def list_notes(request: Request):
        s = require_session(request)
        # 내 계정의 노트만, 최신 먼저 (저장소가 정렬한다)
        rows = await run_in_threadpool(ctx.accounts().list_notes, s.account_id)
        return {"notes": [agent_notes.public_note(n) for n in rows]}

    @app.get("/api/account/notes/{note_id}/download")
    async def download_note(request: Request, note_id: str):
        s = require_session(request)
        nid = _note_id(note_id)
        note = None if nid is None else await run_in_threadpool(ctx.accounts().get_note, s.account_id, nid)
        if note is None:
            # 없는 노트와 다른 계정의 노트는 똑같이 404 (있다는 것도 알리지 않는다)
            raise RouteError(404, NOT_FOUND_KEY)
        name = agent_notes.download_filename(note)
        return Response(note["markdown"].encode("utf-8"), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="%s"' % name})

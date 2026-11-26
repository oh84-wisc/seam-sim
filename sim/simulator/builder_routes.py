"""얼굴 만들기(face builder) HTTP 경로 (스펙 "API" 의 builder routes, ADR 0016, ADR 0010, ADR 0012).

backend.create_app 이 register_builder(app, ctx) 를 부른다. 모든 경로는 /api/builder/ 아래에 있고,
로그인 검사(backend.LoginRequired)가 먼저 401 error.E_LOGIN_REQUIRED 를 준다 (로그인한 계정만).

경로 (응답의 문장은 모두 strings.json 의 키):
  GET    /api/builder/table
         -> {"status": "DRAFT"|"APPROVED", "traits": [{"id", "name_key", "slot", "values": [{"id", "name_key",
             "icon_key", "warning_key", "default", "fit_effect": {"trait","value"}|null,
             "does_not_fit": [시술 id...]}]}], "defaults": {특징: 값}, "warnings": [...기본값의 주의],
             "fit_preview": [기본값의 맞음 미리보기 항목], "available": bool, "unavailable_key": 키|null,
             "daily_limit", "builds_today", "builds_left_today", "next_start", "limit_key": 키|null,
             "has_built_face": bool}
         "does_not_fit" = 그 값 하나만 바꾸고 나머지는 기본값일 때 맞지 않는 시술 id (그 값이 주는 맞음).
  POST   /api/builder/fit-preview {"picks": {특징: 값}}
         -> {"picks": 모든 특징 (빠진 것은 기본값), "fit_preview": [...], "warnings": [...]}
         잘못된 값: 400 error.E_BAD_REQUEST
  POST   /api/builder/build {"picks": {...}}  -> 빌드 상태 (아래 모양)
         거절: 503 error.E_BUILDER_UNAVAILABLE (클라이언트 없음), 503 error.E_IMAGE_BUDGET (이미지 상한),
               409 error.E_BUILD_RUNNING, 429 error.E_BUILD_LIMIT (+ "next_start"), 400 error.E_BAD_REQUEST
  GET    /api/builder/build                  -> 빌드 상태
  GET    /api/builder/build/candidates/<n>/<view>   (view = front | profile)
         -> AI 생성 라벨 띠(label.original)를 붙인 PNG. 그 빌드를 시작한 계정만. 아니면 404 error.E_NOT_FOUND.
  POST   /api/builder/build/cancel           -> 빌드 상태 (돌고 있으면 "cancelling", 끝난 결과면 "cancelled")
  POST   /api/builder/pick {"candidate": n, "replace": bool?}
         -> {"built_face": {"built_face_id", "kind": "built", "created", "updated", "picks", "traits",
             "label_key", "name_key"}}
         이미 만든 얼굴이 있고 replace 가 true 가 아니면 409 error.E_CONFIRM_REPLACE (+ "confirm_key"), 아무것도
         바꾸지 않는다. 얼굴 입력 단계가 거절: 422 error.E_FACE_INPUT (+ "view", "reason"). 없는 후보: 404.
  DELETE /api/builder/built-face             -> {"deleted": bool}

빌드 상태 모양 (runner_bg.BuildManager.status 에 화면용 키를 더한 것):
  {"state", "state_key": "builder.state.<state>", "message_key": 끝난 상태의 안내 키|null, "build_id",
   "images_used", "max_images", "candidates_ready",
   "candidates": [{"candidate", "scene_id", "views": {"front": 주소, "profile": 주소}}],
   "stop_reason", "error_key", "daily_limit", "builds_today", "builds_left", "next_start",
   "limit_key": 키|null, "label_key": "label.original"}

안전 경로 (세션의 safety 표시): 모든 빌더 경로가 403 error.E_SAFETY_PATH. 그 계정의 빌드가 돌고 있거나
결과(후보)가 남아 있으면 그 자리에서 취소한다 (후보 파일도 지운다). 그래서 안전 경로가 된 뒤에는
상태도 후보 그림도 보이지 않는다.

빌드 관리자(BuildManager)는 create_app 이 넣는다 (ctx.builder). 없으면 (이미지 클라이언트나 검출기가 없다)
빌더는 "쓸 수 없음" (error.E_BUILDER_UNAVAILABLE) 이고 서버는 그대로 돈다.
계정 id 는 이 파일에서 OpenAI 나 Haiku 로 보내지 않는다 (관리자에게는 고른 값만 넘긴다).

만든 얼굴의 예시 그림 줄 (T7): IllustrationQueues (아래) 가 계정마다 줄 하나와 스레드 하나를 맡는다.
고르면 시작 (after_pick), 지우기/바꾸기 전에 끝까지 멈춤 (before_change, 시간 제한 없음) 뒤 after_change 로 풀기,
안전 경로로 바뀌면 멈춤, 서버 시작에 저장된 상태로 이어서 (resume_all).
"""
import io
import logging
import re
import sqlite3
import threading

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from PIL import Image
from starlette.concurrency import run_in_threadpool

from agent.accounts import UnknownAccount
from builder import picks as P
from builder import runner_bg, store
from imagegen.client import ImageUsageLogError
from simulator import agent_routes, fit as sim_fit, labels

log = logging.getLogger("simulator.builder_routes")

PREFIX = "/api/builder"
# 후보 번호는 주소에서 ASCII 숫자 1-3자리만 (그 밖은 404). "²" 나 아주 긴 숫자로 int() 가 깨지지 않게
CANDIDATE_RE = re.compile(r"[0-9]{1,3}")
HOOK_FAILED_KEY = "error.E_BUILT_FACE_BUSY"
VIEWS = store.VIEWS                         # ("front", "profile")
SAFETY_PATH_KEY = "error.E_SAFETY_PATH"
NOT_FOUND_KEY = "error.E_NOT_FOUND"
BAD_REQUEST_KEY = "error.E_BAD_REQUEST"
UNAVAILABLE_KEY = "error.E_BUILDER_UNAVAILABLE"
IMAGE_BUDGET_KEY = runner_bg.E_IMAGE_BUDGET
FACE_INPUT_KEY = "error.E_FACE_INPUT"
CONFIRM_REPLACE_KEY = "error.E_CONFIRM_REPLACE"
REPLACE_CONFIRM_TEXT_KEY = "builder.confirm.replace"
LIMIT_KEY = "builder.limit.reached"
CANDIDATE_LABEL_KEY = "label.original"
BUILT_FACE_NAME_KEY = "builder.built_face.name"
# 빌드 상태 -> 화면 안내 키 (끝난 상태만; 돌고 있으면 진행 표시 builder.progress 를 쓴다)
MESSAGE_KEYS = {
    "done": "builder.result.done",
    "none_passed": "builder.result.none_passed",
    "budget_reached": "builder.result.budget_reached",
    "cancelled": "builder.result.cancelled",
    "failed": "builder.result.failed",
}
STATES = ("idle", "running", "cancelling", "done", "none_passed", "budget_reached", "cancelled", "failed")


class BuilderHooks:
    """만든 얼굴이 바뀌기 전/후에 부를 함수 목록 (T7 이 예시 그림 줄(IllustrationQueue)을 여기에 붙인다).

    - before_change(account_id): 만든 얼굴을 지우거나 바꿔 넣기 바로 전에 부른다.
      T7: 그 계정의 queue.stop() (시간 제한 없이) 을 여기서 불러야 한다. 멈춘 뒤에는 그 폴더에 아무것도 쓰지 않는다.
      훅이 실패하면 지우기/바꾸기를 하지 않고 500 error.E_BUILT_FACE_BUSY (예외 글은 응답에 없고 로그에 종류만).
    - after_pick(account_id, built_face): 후보를 골라 저장한 뒤에 부른다 (T7: 예시 그림 줄 시작).
      훅이 실패해도 고르기는 이미 저장되었으므로 200 그대로 (로그에 종류만 남긴다).
    - on_safety_path(account_id): 채팅에서 세션이 안전 경로로 바뀐 바로 그때 agent_routes 가 부른다.
      register_builder 가 "그 계정의 빌드 취소 + 후보 지우기" 를 하나 붙여 둔다. 실패는 로그만.
    - after_change(account_id): before_change 를 부른 지우기/바꾸기가 끝난 뒤 (성공이든 실패든) 언제나 부른다.
      T7: 막아 둔 예시 그림 줄을 풀고, 얼굴이 남아 있으면 (바꾸기 실패) 그 줄을 다시 시작한다. 실패는 로그만.
    """

    def __init__(self):
        self.before_change = []
        self.after_pick = []
        self.on_safety_path = []
        self.after_change = []


def _call_hooks(fns, *args, name):
    """훅을 차례로 부른다. 실패하면 로그에 종류만 남기고 False (예외 글은 내보내지 않는다)."""
    ok = True
    for fn in list(fns):
        try:
            fn(*args)
        except Exception as e:  # noqa: BLE001 (훅 하나의 실패가 서버를 깨지 않게)
            log.warning("builder hook %s failed (%s)", name, type(e).__name__)
            ok = False
    return ok


class _Refused(Exception):
    """빌더 경로의 오류 응답 (상태 + strings 키 + 덧붙일 값)."""

    def __init__(self, status, error_key, **extra):
        super().__init__(error_key)
        self.status, self.error_key, self.extra = status, error_key, extra


# ---------------- 작은 도우미 ----------------

def state_key(state):
    return "builder.state." + state


def candidate_url(n, view):
    return "%s/build/candidates/%d/%s" % (PREFIX, int(n), view)


def public_status(st):
    """관리자 상태에 화면용 키를 더한다. 후보는 번호, 장면, 그림 주소만 (해시는 보내지 않는다)."""
    out = dict(st)
    out["state_key"] = state_key(st["state"])
    out["message_key"] = MESSAGE_KEYS.get(st["state"])
    out["candidates"] = [{"candidate": c["candidate"], "scene_id": c.get("scene_id"),
                          "views": {v: candidate_url(c["candidate"], v) for v in VIEWS}}
                         for c in st.get("candidates") or []]
    out["limit_key"] = LIMIT_KEY if st.get("builds_left") == 0 else None
    out["label_key"] = CANDIDATE_LABEL_KEY
    return out


def fit_items(fit_result, vcs):
    """fit.fit 결과 -> 화면용 목록 (visible_changes 순서). 문장 없이 키와 id 만."""
    out = []
    for vid, vc in vcs.items():
        r = fit_result.get(vc["treatment"])
        if r is None:
            continue
        out.append({"treatment": vc["treatment"], "treatment_key": vc.get("treatment_key"),
                    "visible_change": vid, "state": r["state"], "state_key": "fit.state." + r["state"],
                    "trait": r["trait"], "reason_key": r["reason_key"]})
    return out


def value_fit(table, defaults, trait_id, value_id, vcs):
    """그 값 하나만 고르고 나머지는 기본값일 때 맞지 않는 시술 id 목록 (값이 주는 맞음)."""
    picks = dict(defaults)
    picks[trait_id] = value_id
    res = sim_fit.fit({"traits": P.traits_for(picks, table)}, vcs)
    return [vc["treatment"] for vc in vcs.values() if res[vc["treatment"]]["state"] == sim_fit.DOES_NOT_FIT]


def table_payload(table, vcs):
    """고르기 표 응답의 표 부분 (특징, 값, 키, 기본값, 값이 주는 맞음)."""
    defaults = P.defaults(table)
    traits = []
    for tid, t in table["traits"].items():
        values = []
        for v in t["values"]:
            values.append({"id": v["id"], "name_key": v["name_key"], "icon_key": v.get("icon_key"),
                           "warning_key": v.get("warning_key"), "default": bool(v["default"]),
                           "fit_effect": dict(v["fit"]) if v["fit"] else None,
                           "does_not_fit": value_fit(table, defaults, tid, v["id"], vcs)})
        traits.append({"id": tid, "name_key": t["name_key"], "slot": t["slot"], "values": values})
    return {"status": table.get("status"), "traits": traits, "defaults": defaults,
            "warnings": P.warnings_for(defaults, table),
            "fit_preview": fit_items(P.fit_preview(defaults, vcs, table), vcs)}


def labelled_png(raw_path, ctx):
    """후보 원본(띠 없음) PNG 에 AI 생성 라벨 띠(label.original)를 붙인 PNG 바이트."""
    with Image.open(raw_path) as im:
        rgb = im.convert("RGB")
    out, _ = labels.add_label(rgb, "original", ctx.strings(), font=ctx.font())
    buf = io.BytesIO()
    Image.fromarray(out).save(buf, format="PNG", compress_level=1)
    return buf.getvalue()


# ---------------- 경로 ----------------

def register_builder(app, ctx):
    """빌더 경로를 앱에 붙인다. ctx.builder (BuildManager 또는 None), ctx.builder_hooks 를 쓴다."""
    if not hasattr(ctx, "builder_hooks") or ctx.builder_hooks is None:
        ctx.builder_hooks = BuilderHooks()

    @app.exception_handler(_Refused)
    async def _refused(request, exc):
        return JSONResponse(dict(exc.extra, error=exc.error_key), status_code=exc.status)

    @app.exception_handler(P.BuilderConfigError)
    async def _table_error(request, exc):
        # 고르기 표 파일이 잘못되었다: 주인이 고쳐야 한다 (글은 보내지 않는다)
        return JSONResponse({"error": "error.E_CONFIG"}, status_code=500)

    def manager():
        return getattr(ctx, "builder", None)

    def stop_for_safety(account_id):
        """안전 경로: 그 계정의 빌드를 멈추고 남은 후보를 지운다. 관리자가 없으면 아무것도 안 한다."""
        m = manager()
        if m is None:
            return
        st = m.status(account_id)
        if st["state"] not in (runner_bg.IDLE, runner_bg.CANCELLED):
            m.cancel(account_id)

    # 채팅에서 안전 경로로 바뀌는 순간 agent_routes 가 부른다 (다음 빌더 요청을 기다리지 않는다)
    ctx.builder_hooks.on_safety_path.append(stop_for_safety)

    def before_change(account_id):
        # 만든 얼굴을 지우거나 바꾸기 전 훅 (T7: 예시 그림 줄 멈추기). 실패하면 아무것도 바꾸지 않는다
        if not _call_hooks(ctx.builder_hooks.before_change, account_id, name="before_change"):
            raise _Refused(500, HOOK_FAILED_KEY)

    def table():
        m = manager()
        return m.table if m is not None else P.load_table()

    def session_of(request):
        """로그인한 세션. 안전 경로면 그 계정의 빌드를 취소하고 403 (모든 빌더 경로가 이 길을 지난다)."""
        s = agent_routes.require_session(request)
        if s.safety:
            # 안전 경로가 된 뒤에는 아무것도 보이지 않게: 돌고 있으면 멈추고, 남은 후보는 지운다
            stop_for_safety(s.account_id)
            raise _Refused(403, SAFETY_PATH_KEY)
        return s

    def need_manager():
        m = manager()
        if m is None:
            raise _Refused(503, UNAVAILABLE_KEY)
        return m

    def unavailable_key():
        """빌더를 지금 쓸 수 없는 이유 키 (쓸 수 있으면 None). 이미지 API 는 부르지 않는다 (기록만 읽는다)."""
        m = manager()
        if m is None:
            return UNAVAILABLE_KEY
        try:
            spent = m.image_client.spent_usd()
        except ImageUsageLogError:
            return IMAGE_BUDGET_KEY
        return IMAGE_BUDGET_KEY if spent >= m.image_client.cap_usd else None

    def build_error(e):
        return _Refused(e.http_status, e.error_key, **e.extra)

    async def read_body(request):
        try:
            return await agent_routes.read_json(request)
        except agent_routes.RouteError as e:
            raise _Refused(e.status, e.error_key)

    def picks_of(body):
        picks = body.get("picks", {})
        if picks is None:
            picks = {}
        if not isinstance(picks, dict):
            raise _Refused(400, BAD_REQUEST_KEY)
        return picks

    # ---------- 고르기 표 ----------
    @app.get(PREFIX + "/table")
    async def builder_table(request: Request):
        s = session_of(request)
        out = table_payload(table(), ctx.vcs())
        reason = unavailable_key()
        out.update(available=reason is None, unavailable_key=reason)
        m = manager()
        if m is not None:
            info = m.limit_info(s.account_id)
            out.update(daily_limit=info["daily_limit"], builds_today=info["builds_today"],
                       builds_left_today=info["builds_left"], next_start=info["next_start"],
                       limit_key=LIMIT_KEY if info["builds_left"] == 0 else None)
        else:
            out.update(daily_limit=runner_bg.DAILY_LIMIT, builds_today=None, builds_left_today=None,
                       next_start=None, limit_key=None)
        out["has_built_face"] = store.has_built_face(s.account_id, ctx.root, ctx.accounts())
        return out

    @app.post(PREFIX + "/fit-preview")
    async def builder_fit_preview(request: Request):
        session_of(request)
        picks = picks_of(await read_body(request))
        t = table()
        try:
            full = P.normalise(picks, t)
        except P.PickError:
            raise _Refused(400, BAD_REQUEST_KEY)
        vcs = ctx.vcs()
        return {"picks": full, "fit_preview": fit_items(P.fit_preview(full, vcs, t), vcs),
                "warnings": P.warnings_for(full, t)}

    # ---------- 빌드 ----------
    @app.post(PREFIX + "/build")
    async def builder_start(request: Request):
        s = session_of(request)
        picks = picks_of(await read_body(request))
        m = need_manager()

        def start():
            try:
                # 관리자에게는 계정 id 와 고른 값만 준다 (계정 id 는 프롬프트에 들어가지 않는다)
                return public_status(m.start(s.account_id, picks))
            except runner_bg.BuildError as e:
                raise build_error(e)
            except P.PickError:
                raise _Refused(400, BAD_REQUEST_KEY)
        return await run_in_threadpool(start)

    @app.get(PREFIX + "/build")
    async def builder_status(request: Request):
        s = session_of(request)
        return public_status(need_manager().status(s.account_id))

    @app.post(PREFIX + "/build/cancel")
    async def builder_cancel(request: Request):
        s = session_of(request)
        m = need_manager()
        return await run_in_threadpool(lambda: public_status(m.cancel(s.account_id)))

    @app.get(PREFIX + "/build/candidates/{n}/{view}")
    async def builder_candidate_image(n: str, view: str, request: Request):
        s = session_of(request)
        m = need_manager()
        if view not in VIEWS or not CANDIDATE_RE.fullmatch(n):
            raise _Refused(404, NOT_FOUND_KEY)
        st = m.status(s.account_id)

        def image():
            try:
                # 그 계정의 지금 빌드만 본다: 다른 계정의 빌드는 여기서 보이지 않는다 (404)
                p = m.candidate_image_path(s.account_id, st["build_id"], int(n), view)
            except runner_bg.BuildError as e:
                raise build_error(e)
            if p is None or not p.is_file():
                raise _Refused(404, NOT_FOUND_KEY)
            return labelled_png(p, ctx)
        body = await run_in_threadpool(image)
        return Response(content=body, media_type="image/png", headers={"Cache-Control": "no-store"})

    # ---------- 고르기, 지우기 ----------
    @app.post(PREFIX + "/pick")
    async def builder_pick(request: Request):
        s = session_of(request)
        body = await read_body(request)
        m = need_manager()
        cand, replace = body.get("candidate"), body.get("replace", False)
        if isinstance(cand, bool) or not isinstance(cand, int) or not isinstance(replace, bool):
            raise _Refused(400, BAD_REQUEST_KEY)

        def pick():
            accounts = ctx.accounts()
            # 먼저 후보를 확인한다 (그 계정의 끝난 빌드에 있는 번호인지). 없으면 훅을 부르기 전에 404
            st = m.status(s.account_id)
            if st["state"] not in runner_bg.PICKABLE or cand not in [c["candidate"] for c in st["candidates"]]:
                raise _Refused(404, NOT_FOUND_KEY)
            changing = replace and store.has_built_face(s.account_id, ctx.root, accounts)
            try:
                if changing:
                    # 바꿔 넣기 전: 옛 얼굴의 예시 그림 줄을 멈춘다 (T7 이 훅을 붙인다)
                    before_change(s.account_id)
                try:
                    bf = m.pick(s.account_id, cand, replace=replace)
                except runner_bg.BuildError as e:
                    raise build_error(e)
                except store.ReplaceNeedsConfirm as e:
                    # 이미 만든 얼굴이 있다: 확인 문구 키를 같이 보낸다. 후보와 옛 얼굴은 그대로
                    raise _Refused(409, e.error_key, confirm_key=REPLACE_CONFIRM_TEXT_KEY)
                except store.FaceInputRejected as e:
                    raise _Refused(422, e.error_key, view=getattr(e, "view", None),
                                   reason=getattr(e, "reason", None))
                except UnknownAccount:
                    raise _Refused(401, agent_routes.LOGIN_REQUIRED_KEY)
                # 저장은 끝났다: 훅이 실패해도 200 (로그에 종류만). T7: 새 얼굴의 예시 그림 줄을 시작한다
                _call_hooks(ctx.builder_hooks.after_pick, s.account_id, bf, name="after_pick")
            finally:
                if changing:
                    # 바꾸기가 끝났다 (성공이든 실패든): 막아 둔 줄을 푼다 (실패면 옛 얼굴의 줄이 다시 돈다)
                    _call_hooks(ctx.builder_hooks.after_change, s.account_id, name="after_change")
            return {"built_face": {"built_face_id": bf["built_face_id"], "kind": bf["kind"],
                                   "created": bf["created"], "updated": bf["updated"], "picks": bf["picks"],
                                   "traits": bf["traits"], "label_key": bf.get("label_key") or CANDIDATE_LABEL_KEY,
                                   "name_key": BUILT_FACE_NAME_KEY}}
        return await run_in_threadpool(pick)

    @app.delete(PREFIX + "/built-face")
    async def builder_delete(request: Request):
        s = session_of(request)

        def delete():
            # T7: 지우기 전에 그 계정의 IllustrationQueue.stop() (시간 제한 없이) 을 부르는 훅을 붙인다.
            # 멈춘 줄은 그 뒤로 폴더에 아무것도 쓰지 않으므로, 지운 폴더가 다시 생기지 않는다.
            try:
                before_change(s.account_id)
                return {"deleted": bool(store.delete_built_face(s.account_id, ctx.root, ctx.accounts()))}
            finally:
                # 지우기가 끝났다: 막아 둔 줄을 푼다 (지웠으면 다시 만들 얼굴이 없다)
                _call_hooks(ctx.builder_hooks.after_change, s.account_id, name="after_change")
        return await run_in_threadpool(delete)


# ---------------- 만든 얼굴의 예시 그림 줄 (T7, ADR 0015) ----------------

def _spawn_thread(target):
    """기본 스레드 시작: 데몬 스레드 하나 (서버가 꺼지면 같이 끝난다)."""
    t = threading.Thread(target=target, name="illustration-queue", daemon=True)
    t.start()
    return t


class IllustrationQueues:
    """계정마다 만든 얼굴 하나의 예시 그림 줄(IllustrationQueue)과 그 줄을 돌리는 스레드 하나.

    ctx: backend.Context (데이터 루트, 계정 DB, 설정, 요약, 문자열, 글꼴을 읽는다).
    options: IllustrationQueue 에 넘길 값 dict. "model_client" (Haiku 판정) 와 "detector" 가 둘 다 있어야
             줄이 돈다 (can_run). 나머지 키 (allow_fake, methods, runner_factory, worker_options, swap_reader,
             judge, post_composite, face_settings) 는 그대로 넘긴다. None 이면 줄은 돌지 않고 상태만 보인다.
    spawn: 스레드 시작 함수 (테스트는 바로 돌리거나 미룬다). 기본은 데몬 스레드.

    규칙:
    - 얼굴 하나에 줄 하나, 줄 하나에 스레드 하나. 스레드는 queue.run() 을 할 일이 없거나 멈출 때까지 돌고 끝난다.
      시술을 열면 (bump) 또는 목록을 볼 때 스레드가 없고 할 일이 있으면 다시 시작한다.
    - 지우기/바꾸기 전 (before_change): 그 계정을 막고 (새 줄을 만들지 않음) queue.stop() 을 시간 제한 없이 부른다.
      after_change / after_pick 이 막음을 푼다.
    - 안전 경로 (on_safety_path): 채팅 응답을 기다리게 하지 않도록 멈춤은 다른 스레드에서 한다
      (stop() 은 맨 먼저 멈춤 표시를 세우므로 그 뒤로 파일은 쓰지 않는다).
    - 서버 시작 (resume_all): 계정 DB 에서 만든 얼굴이 있는 계정을 찾아 저장된 상태로 줄을 다시 만들고 돌린다.
    계정 id 는 줄에도, 지시문에도 넘기지 않는다 (줄은 만든 얼굴 dict 만 받는다).
    """

    def __init__(self, ctx, options=None, spawn=None):
        self.ctx = ctx
        self.options = dict(options or {})
        self.spawn = spawn or _spawn_thread
        self._lock = threading.RLock()
        self._entries = {}     # 계정 키 -> {"queue", "thread", "built_face_id"}
        self._blocked = set()  # 지우기/바꾸기 중인 계정 키 (그동안 새 줄을 만들지 않는다)
        # 안전 경로로 멈추는 중인 줄 (계정 키 -> 줄). 멈춤이 끝날 때까지 남겨 둔다: 그동안 새 줄을 만들지 않고,
        # 다른 세션의 지우기/바꾸기(before_change)가 이 줄도 끝까지 기다린다 (도는 작업 중에 폴더를 지우지 않게).
        self._stopping = {}

    @property
    def can_run(self):
        """판정 클라이언트와 검출기가 있어야 줄이 돈다."""
        return self.options.get("model_client") is not None and self.options.get("detector") is not None

    # ---------- 줄 만들기 ----------
    def _new_queue(self, bf):
        """저장된 상태(있으면)로 줄을 만든다. 선택된 방법은 요약에서, 셀은 cells.json 에서."""
        from builder import illustrations as IL   # 줄을 쓸 때만 읽는다
        ctx = self.ctx
        vcs = ctx.vcs()
        cells = ctx.cells(vcs, ctx.methods(vcs))
        chosen = IL.chosen_from_summary(ctx.summary(ctx.registry()))
        kw = {k: v for k, v in self.options.items() if k not in ("model_client", "detector")}
        return IL.IllustrationQueue(bf, chosen=chosen, cells=cells, model_client=self.options.get("model_client"),
                                    detector=self.options.get("detector"), config_dir=ctx.config_dir,
                                    strings=ctx.strings(), font=ctx.font(), **kw)

    def queue_for(self, account_id, start=True):
        """그 계정의 만든 얼굴 줄. 만든 얼굴이 없으면 None, 지우기/바꾸기 중이면 BUSY.
        start: 할 일이 있고 스레드가 없으면 시작한다 (can_run 일 때만)."""
        key = store.account_key(account_id)
        with self._lock:
            if key in self._blocked or key in self._stopping:
                return BUSY
            bf = store.load_built_face(account_id, self.ctx.root, self.ctx.accounts())
            entry = self._entries.get(key)
            if bf is None:
                if entry is not None:
                    # 얼굴이 없어졌다 (보통은 before_change 가 먼저 멈춘다): 멈춤 표시만 세운다
                    self._entries.pop(key, None)
                    entry["queue"].stop(timeout=0)
                return None
            if entry is None or entry["built_face_id"] != bf["built_face_id"] or entry["queue"].stopped:
                if entry is not None and not entry["queue"].stopped:
                    entry["queue"].stop(timeout=0)
                entry = {"queue": self._new_queue(bf), "thread": None, "built_face_id": bf["built_face_id"]}
                self._entries[key] = entry
            if start:
                self._ensure_running(entry)
            return entry["queue"]

    def _ensure_running(self, entry):
        """스레드가 없고 할 일이 있으면 스레드 하나를 시작한다 (한 줄에 둘을 시작하지 않는다)."""
        q = entry["queue"]
        if not self.can_run or q.stopped or q.paused is not None or not q.pending():
            return
        t = entry["thread"]
        if t is not None and t.is_alive():
            return
        entry["thread"] = None
        entry["thread"] = self.spawn(lambda: self._run_loop(q))

    @staticmethod
    def _run_loop(q):
        """스레드 본문: 할 일이 없거나, 멈추거나(상한, worker), stop() 될 때까지 작업을 하나씩 돈다."""
        try:
            while not q.stopped:
                done = q.run()
                if not done or done[-1]["outcome"] in ("paused", "stopped"):
                    break
        except Exception as e:  # noqa: BLE001 (줄 하나의 버그가 서버를 깨지 않게)
            log.warning("illustration queue stopped by an error (%s)", type(e).__name__)
        finally:
            # 일이 끝나면 열어 둔 worker 를 닫는다 (모델 메모리를 놓는다). 다른 호출이 작업 중이면 그쪽이 닫는다
            lock = getattr(q, "_run_lock", None)
            if lock is not None and lock.acquire(blocking=False):
                try:
                    q.close()
                finally:
                    lock.release()

    def open_treatment(self, account_id, treatment):
        """시술을 열었다: 기다리는 작업이면 줄 맨 앞으로 (bump). 멈춘 줄이면 다시 돌 수 있게 하고 스레드를 확인한다.
        -> 줄 (또는 None / BUSY)."""
        q = self.queue_for(account_id, start=False)
        if q is None or q is BUSY:
            return q
        q.bump(treatment)
        if q.paused is not None and self.can_run:
            q.resume()   # 상한이면 다음 작업 전에 다시 보고 곧바로 멈춘다 (유료 호출 없음)
        with self._lock:
            entry = self._entries.get(store.account_key(account_id))
            if entry is not None and entry["queue"] is q:
                self._ensure_running(entry)
        return q

    # ---------- 훅 ----------
    def before_change(self, account_id):
        """지우기/바꾸기 전: 막고, 줄을 끝까지 멈춘다 (시간 제한 없음). 그 뒤로 그 폴더에 아무것도 쓰지 않는다."""
        key = store.account_key(account_id)
        with self._lock:
            self._blocked.add(key)
            entry = self._entries.pop(key, None)
            stopping = self._stopping.get(key)
        if entry is not None:
            entry["queue"].stop()
        if stopping is not None:
            # 안전 경로로 멈추는 중인 줄: 그 작업이 끝날 때까지 기다린다 (stop() 은 여러 번 불러도 된다)
            stopping.stop()

    def after_change(self, account_id):
        """지우기/바꾸기가 끝났다: 막음을 풀고, 얼굴이 남아 있으면 그 줄을 다시 시작한다."""
        with self._lock:
            self._blocked.discard(store.account_key(account_id))
        if self.can_run:
            self.queue_for(account_id)

    def after_pick(self, account_id, built_face):
        """새 만든 얼굴: 막음을 풀고 그 얼굴의 줄을 만들어 돌린다 (옛 줄은 멈춘다)."""
        with self._lock:
            self._blocked.discard(store.account_key(account_id))
        self.queue_for(account_id, start=True)

    def on_safety_path(self, account_id):
        """안전 경로: 그 계정의 줄을 멈춘다. 채팅 응답을 붙잡지 않도록 기다림은 다른 스레드에서 한다."""
        key = store.account_key(account_id)
        with self._lock:
            entry = self._entries.pop(key, None)
            if entry is None:
                return
            q = entry["queue"]
            self._stopping[key] = q

        def stop_then_forget():
            try:
                q.stop()   # 시간 제한 없음: 도는 작업이 끝나면 worker 를 닫는다
            finally:
                with self._lock:
                    # 멈춤이 끝났다: 그 줄만 지운다 (지우기/바꾸기의 막음은 그쪽이 푼다)
                    if self._stopping.get(key) is q:
                        del self._stopping[key]
        # 멈춤 표시는 지금 바로 (stop() 의 첫 단계와 같다): 이 뒤로 그 줄은 파일을 쓰지 않는다
        with q.lock:
            q._stopped = True
        _spawn_thread(stop_then_forget)

    # ---------- 서버 시작 ----------
    def resume_all(self):
        """서버 시작: 만든 얼굴이 있는 계정마다 저장된 상태로 줄을 다시 만들고 남은 작업을 돌린다 (AC-18).
        -> 다시 만든 줄 수. 계정 DB 파일이 없으면 0 (파일을 만들지 않는다)."""
        if not self.can_run:
            return 0
        n = 0
        for account_id in built_face_accounts(self.ctx.root):
            try:
                if self.queue_for(account_id) not in (None, BUSY):
                    n += 1
            except Exception as e:  # noqa: BLE001 (얼굴 하나가 깨져도 서버는 뜬다)
                log.warning("could not resume an illustration queue (%s)", type(e).__name__)
        return n

    def stop_all(self, timeout=None):
        """모든 줄을 멈춘다 (테스트 정리, 서버 끝)."""
        with self._lock:
            queues = [e["queue"] for e in self._entries.values()] + list(self._stopping.values())
            self._entries.clear()
        for q in queues:
            q.stop(timeout=timeout)


BUSY = object()   # queue_for: 지우기/바꾸기 중 (잠깐 기다렸다 다시)


def built_face_accounts(root):
    """계정 DB 에서 만든 얼굴 가리키기가 있는 계정 id 목록. DB 파일이 없으면 [] (파일을 만들지 않는다)."""
    from agent import paths as agent_paths
    p = agent_paths.accounts_db_path(root)
    if not p.is_file():
        return []
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % p.resolve().as_posix(), uri=True, timeout=10)
    except sqlite3.Error:
        return []
    try:
        return [r[0] for r in conn.execute("SELECT account_id FROM built_faces ORDER BY account_id")]
    except sqlite3.Error:
        return []   # 표가 아직 없는 옛 DB
    finally:
        conn.close()


def attach_illustration_queues(ctx, queues):
    """예시 그림 줄 관리자를 만든 얼굴 훅에 붙인다 (register_builder 뒤에 부른다)."""
    hooks = ctx.builder_hooks
    hooks.before_change.append(queues.before_change)
    hooks.after_change.append(queues.after_change)
    hooks.after_pick.append(queues.after_pick)
    hooks.on_safety_path.append(queues.on_safety_path)

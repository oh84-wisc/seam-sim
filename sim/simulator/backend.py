"""로컬 백엔드 (seam B): FastAPI + uvicorn, 127.0.0.1 에서만 듣는다. (simulator v2: 두 장면, 라운드)

실행: cd sim && ../.venv/bin/python -m simulator.backend --data-root DIR [--review] [--port N]
- 주소는 언제나 127.0.0.1 이다 (--host 옵션은 일부러 없다).
- Host 헤더가 localhost 나 127.0.0.1 (포트는 있어도 됨)이 아니면 403 으로 거절한다.
- 밖으로 나가는 호출은 모델 클라이언트(agent.model_client, create_app(model_client=...))와 얼굴 만들기의
  이미지 클라이언트(imagegen.client.ImageClient, create_app(image_client=...))만 한다. 이 파일은 HTTP 클라이언트
  라이브러리도 anthropic 도 openai 도 import 하지 않는다 (no outside calls except the model and image clients).
- 이미지는 기록(manifest)이나 등록부의 id 로만 찾는다. 클라이언트가 준 경로로 파일을 읽지 않는다.

모드:
- 검토 모드(--review): 라운드별 가려진 평가 항목, 평가 저장, 조정 결과, 요약 경로가 켜진다. 꺼져 있으면 404.
- 시뮬레이터 경로와 문자열 경로는 언제나 켜져 있다. 시뮬레이터 응답에는 방법 id, 방법 이름 키, 프롬프트,
  라운드, 시드가 절대 들어가지 않는다. 최종 라운드에서 "예"를 받은 그림만 보여 준다.
  예외: 선택된 방법이 없는 보이는 변화의 임시 예시 그림 (ADR 0011, simulator/placeholders.py). 그 그림의 얼굴에서만
  available + placeholder: true + badge_key "label.placeholder" 이고, 다른 맞는 얼굴은 no_example.
  선택된 방법이 생기면 임시 예시는 무시된다. 임시 예시 그림 id 도 응답에 넣지 않는다 (주소는 얼굴/시술 뿐).

경로 (응답 모양은 각 함수 설명):
  GET  /api/mode, /api/strings
  POST /api/auth/signup, /api/auth/login, /api/auth/logout; GET /api/auth/me   (agent_routes.py)
  GET  /api/review/items?round=tuning|final|real   가려진 항목 (기록에 있는 장면의 링크만: 정면만 있는 기록은 정면만)
  POST /api/review/ratings {id, round, answer, note}
  GET  /api/review/tuning                           조정 결과 (셀마다 가장 최근 조정 기록)
  GET  /api/review/summary                          요약 (최종 라운드만)
  GET  /api/review/images/<id>/<view>/<kind>        kind = original | illustration | outline
  GET/POST /api/review/marking/...                  얼굴 만들기 평가의 주인 표시 (marking_routes.py, 검토 모드만)
  GET  /api/sim/faces, /api/sim/faces/<face>/thumb, /api/sim/faces/<face>
  GET  /api/sim/faces/<face>/treatments/<t>, /api/sim/faces/<face>/treatments/<t>/<view>/<kind>
                                                    kind = original | illustration (outline 은 404, ADR 0014)
  POST /api/sim/photo-check?view=front|profile    본문 = PNG/JPEG 바이트 (10 MB 까지). 메모리에서만 검사 (sim_photo_check)
  POST /api/chat/message, /api/chat/offer; GET /api/chat/state   (agent_routes.py, T10)
  GET  /api/builder/table, /api/builder/build, /api/builder/build/candidates/<n>/<view>
  POST /api/builder/fit-preview, /api/builder/build, /api/builder/build/cancel, /api/builder/pick
  DELETE /api/builder/built-face                    얼굴 만들기 (builder_routes.py, 모양은 그 파일 설명)
                                                    안전 경로 세션에는 모두 403 error.E_SAFETY_PATH

만든 얼굴 (얼굴 만들기 T7, ADR 0015; id "built-<12 hex>", 그 계정에게만, 남의 얼굴은 404 error.E_UNKNOWN_FACE):
- /api/sim/faces: 샘플 얼굴 뒤에 {"face_id", "kind": "built", "name_key": "builder.built_face.name",
  "label_key": "label.original", "thumb"} 하나 (샘플 항목 모양은 그대로). 안전 경로 세션에는 없다.
- /api/sim/faces/<built>: {"face_id", "kind", "name_key", "treatments", "badge_key": "label.auto_checked",
  "available": ready 수, "safety_path": false}. 항목 상태: making | ready | failed_check | does_not_fit |
  no_chosen_method (built_face_treatments 설명). 임시 예시 그림은 절대 쓰지 않는다.
- /treatments/<t>: 열면 그 작업을 줄 맨 앞으로 (bump). 준비 전에도 200 (views 는 ready 일 때만 링크, 아니면 None).
- 그림 주소: ready 이고 파일이 있을 때만 (라벨 붙은 저장 파일), 아니면 404.
- 안전 경로: 목록에서 숨기고 상세, 시술, 썸네일, 그림은 모두 403 error.E_SAFETY_PATH.

실제 인물 얼굴 (ADR 0017, id "real-NN", 승인된 role real 얼굴 중 그 얼굴에 있는 장면의 얼굴 입력이 모두 있는 것):
- 설정 simulator_config.json 의 show_real_faces 가 true 일 때만 (기본 false, 켜는 곳은 작업 사본뿐).
  켜져 있으면 로그인한 어느 계정이든 본다. 안전 경로 세션에는 목록에서 숨긴다.
- /api/sim/faces: 샘플 얼굴 뒤, 만든 얼굴 앞에 얼굴마다 {"face_id", "kind": "real", "number" (등록부 순서 1, 2, ...),
  "name_key": "real.name" ({number}), "badge_key": "real.badge", "label_key": "label.real_original",
  "views": ["front"] 또는 ["front", "profile"], "thumb"}. 사람 이름이나 id 를 보이는 글자로 쓰지 않는다.
- /api/sim/faces/<real>: {"face_id", "kind", "number", "name_key", "badge_key", "label_key", "views", "treatments",
  "available", "safety_path": false}. 시술 항목 모양은 샘플 얼굴과 같고 views 는 그 얼굴의 장면만
  (real_face_treatments 설명: 보여 줄 셀, real 라운드 "예" 규칙). 임시 예시 그림은 절대 쓰지 않는다.
- /treatments/<t>: 샘플 얼굴 모양 + kind, number, name_key, badge_key; views 링크는 그 얼굴의 장면만,
  label_keys {"original": "label.real_original", "illustration": "label.result"}. available 이 아니면 404.
- 그림: 얼굴에 없는 장면은 404. 썸네일은 label.real_original 띠 (label.original 이 아니다).
- 스위치가 꺼져 있으면 썸네일, 상세, 시술, 그림 모두 404 error.E_UNKNOWN_FACE. 안전 경로는 403 error.E_SAFETY_PATH.
  (시술과 그림 주소는 안전 경로 검사가 맨 앞이라 스위치와 상관없이 403.)
- 채팅 에이전트의 그림 제안(placeholders.open_target)은 샘플 얼굴만 본다: 실제 인물 얼굴을 절대 고르지 않는다.

안전 경로 (채팅 에이전트 T10, 그 세션에만): 세션의 safety 표시가 켜져 있으면
- GET /api/sim/faces/<face>: 시술 항목은 남지만 모두 state "no_example", reason_key "notice.safety_path_sim",
  placeholder false, badge_key null 이고 "available": 0, "safety_path": true, "notice_key": "notice.safety_path_sim".
  (보통 세션의 응답에는 "safety_path": false 가 붙는다.)
- GET /api/sim/faces/<face>/treatments/<t> 와 그 아래 그림 주소(원본, 예시 그림)는 모두 403 error.E_SAFETY_PATH.
- 얼굴 목록 /api/sim/faces 와 썸네일 /thumb 는 그대로다: 샘플 얼굴 원본(AI 로 만든 얼굴)일 뿐 시술 예시 그림이 아니다.
  (시뮬레이터 탭은 윤곽선 그림을 더 이상 주지 않는다. 윤곽선은 검토 모드의 그림 주소에만 남는다, ADR 0014.)

경로 정하기 (create_app):
- data_root: 데이터 루트 (기본 sim/data).
- config_dir: 설정 폴더. 주지 않았는데 <data_root>/config/cells.json 이 있으면 그 폴더 (가상 데이터 루트 모양),
  아니면 sim/.
- registry_path: 주지 않았는데 <data_root>/face_registry.json 이 있으면 그 파일, 아니면 sim/face_registry.json.
- ratings_path: 저장과 요약이 같은 파일 하나를 쓴다. 주지 않으면 데이터 루트가 기본(sim/data)일 때
  sim/results/ratings.json, 다른 데이터 루트면 paths.ratings_path(data_root) = <data_root>/ratings.json.

로그인 (채팅 에이전트 T6, 경로는 simulator/agent_routes.py):
- /api/ 아래 주소는 세션 쿠키(psim_session)가 있어야 한다 (/api/sim/*, /api/chat/*, /api/account/*,
  /api/auth/logout, /api/auth/me, 그리고 아직 없는 주소도). 없으면 401 error.E_LOGIN_REQUIRED.
- 공개(로그인 없이): /api/auth/signup, /api/auth/login, /api/strings, /api/mode, /api/review/* (검토 모드가
  아니면 원래대로 404), 그리고 /api/ 밖의 정적 파일 (/app/, /review/).
- 세션은 메모리에만 있다 (agent/sessions.py). 계정 DB 는 <data_root>/agent/accounts.sqlite3 (처음 쓸 때 연다).
- Host 검사가 가장 바깥, 그다음 로그인 검사, 그다음 경로.

응답의 문장은 모두 strings.json 의 키다. 오류 응답은 {"error": "<error.* 키>"}.
"""
import argparse
import io
import json
import random
import re
import sys
import threading
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image
from starlette.concurrency import run_in_threadpool

from agent import accounts as agent_accounts
from agent import paths as agent_paths
from agent import sessions as agent_sessions
from builder import store as builder_store
from simulator import agent_routes, builder_routes, marking_routes
from simulator import cells as cells_mod
from simulator import config, face_input, fit, labels, manifest, paths, placeholders, ratings, registry, summary

DEFAULT_PORT = 8765
BIND_HOST = "127.0.0.1"
# 허용하는 Host 헤더: localhost 또는 127.0.0.1, 뒤에 :포트 는 있어도 된다
_HOST_RE = re.compile(r"^(localhost|127\.0\.0\.1)(:\d{1,5})?$")
VIEWS = manifest.VIEWS                      # ("front", "profile")
VIEW_KEYS = {v: "view." + v for v in VIEWS}
# 주소에 쓰는 그림 종류 -> 기록의 파일 종류 (윤곽선 = 기록의 overlay 파일, 러너가 장면별 부위로 그린 것)
IMAGE_FILE_KIND = {"original": "original", "outline": "overlay", "illustration": "illustration"}
# 시뮬레이터 탭(/api/sim)이 주는 그림 종류: 원본과 예시 그림 두 가지뿐 (ADR 0014, 윤곽선은 빠짐).
# 여기에 없는 종류(outline 포함)를 부르면 404 error.E_NOT_FOUND.
SIM_IMAGE_KINDS = ("original", "illustration")
ITEM_IMAGE_KINDS = ("original", "illustration")          # 가려진 평가 항목의 링크
REVIEW_IMAGE_KINDS = ("original", "illustration", "outline")
LABEL_KEYS = {"original": "label.original", "outline": "label.overlay", "illustration": "label.result"}
# 시뮬레이터 탭 응답의 라벨 키: 원본과 예시 그림 것만 (윤곽선 라벨 label.overlay 는 검토용으로만 남는다)
SIM_LABEL_KEYS = {k: LABEL_KEYS[k] for k in SIM_IMAGE_KINDS}
HINT_KEY = "rating.hint_views"
# 상태 (시뮬레이터 탭)
AVAILABLE = "available"
DOES_NOT_FIT = "does_not_fit"
NO_EXAMPLE = "no_example"
NO_EXAMPLE_REASON_KEY = "fit.reason.no_example"
MAX_BODY_BYTES = 64 * 1024
# 안전 경로 (채팅 에이전트 T10): 이 세션의 시뮬레이터에는 예시 그림이 없다
SAFETY_PATH_KEY = "error.E_SAFETY_PATH"
SAFETY_SIM_NOTICE_KEY = "notice.safety_path_sim"
# 만든 얼굴 (얼굴 만들기 T7, ADR 0015). 상태: making | ready | failed_check | does_not_fit | no_chosen_method
BUILT_KIND = "built"
BUILT_NAME_KEY = "builder.built_face.name"
BUILT_READY = "ready"
BUILT_MAKING = "making"
AUTO_CHECKED_BADGE_KEY = "label.auto_checked"     # "자동 확인만 거친 예시 그림 (사람이 검토하지 않음)" (안전 문구)
WAIT_KEY = "builder.wait.making"                   # 만드는 중 안내
ROUGH_TIME_KEY = "builder.wait.rough_time"         # 대략 걸리는 시간 (5분쯤)
WORKER_UNAVAILABLE_KEY = "error.E_WORKER_UNAVAILABLE"
# 실제 인물 얼굴 (ADR 0017): 이름은 번호만 ("실제 인물 {number}"), 배지와 원본 라벨은 실제 사진용 키
REAL_KIND = "real"
REAL_NAME_KEY = "real.name"                         # "실제 인물 {number}" (사람 이름이나 id 는 절대 보이지 않는다)
REAL_BADGE_KEY = "real.badge"                       # "실제 사진 · 본인 동의" (안전 문구)
REAL_LABEL_KEY = "label." + labels.REAL_ORIGINAL    # "원본(실제 사진)" (AI 로 만든 얼굴이라는 문구는 쓰지 않는다)
REAL_LABEL_KEYS = {"original": REAL_LABEL_KEY, "illustration": LABEL_KEYS["illustration"]}
BUILT_BUSY_KEY = "error.E_BUILT_FACE_BUSY"
# 사진 확인 (업로드 자리, ADR 0017): 본문 한도 10 MB, 결과 키는 strings.json 의 upload.* (T1)
PHOTO_MAX_BYTES = 10 * 1024 * 1024
PHOTO_PASS_KEY = "upload.pass"                      # "알맞은 사진이에요 ... (약 {minutes}분) ..."
PHOTO_RETAKE_PREFIX = "upload.retake."              # + no_face | multiple_faces | not_frontal | not_profile | wrong_direction
PHOTO_BAD_FORMAT_KEY = "error.E_BAD_REQUEST"        # PNG/JPEG 가 아님, 깨짐, 너무 큰 크기(압축 폭탄)
PHOTO_TOO_LARGE_KEY = "error.E_BAD_REQUEST"         # 413 (본문이 10 MB 를 넘음). 따로 된 문자열 키는 아직 없다
PHOTO_UNAVAILABLE_KEY = "error.E_WORKER_UNAVAILABLE"   # 503 검출기를 쓸 수 없음


class ApiError(Exception):
    """오류 응답 하나: HTTP 상태 + strings.json 의 오류 키 (+ 덧붙일 값)."""

    def __init__(self, status, error_key, **extra):
        super().__init__(error_key)
        self.status, self.error_key, self.extra = status, error_key, extra


def host_allowed(host):
    """Host 헤더 검사: localhost / 127.0.0.1 (포트는 선택)만 허용."""
    return bool(host) and _HOST_RE.match(host.strip().lower()) is not None


class LocalHostOnly:
    """모든 요청의 Host 헤더를 먼저 본다 (정적 파일 포함). 아니면 403 error.E_FORBIDDEN_HOST."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            host = ""
            for k, v in scope.get("headers") or []:
                if k == b"host":
                    host = v.decode("latin-1")
                    break
            if not host_allowed(host):
                if scope["type"] == "http":
                    resp = JSONResponse({"error": "error.E_FORBIDDEN_HOST"}, status_code=403)
                    await resp(scope, receive, send)
                else:
                    await send({"type": "websocket.close", "code": 1008})
                return
        await self.app(scope, receive, send)


# 로그인 없이 부를 수 있는 /api/ 주소 (나머지 /api/ 주소는 모두 로그인 필요)
PUBLIC_API_PATHS = ("/api/auth/signup", "/api/auth/login", "/api/strings", "/api/mode")
PUBLIC_API_PREFIXES = ("/api/review/",)   # 검토 뷰어용 (검토 모드가 아니면 경로가 404 를 준다)


def needs_login(path):
    """이 주소에 로그인이 필요한지. /api/ 밖(정적 파일)은 아니다. /api/ 안은 공개 목록에 없으면 필요하다."""
    if path != "/api" and not path.startswith("/api/"):
        return False
    if path in PUBLIC_API_PATHS or path == "/api/review":
        return False
    return not any(path.startswith(p) for p in PUBLIC_API_PREFIXES)


class LoginRequired:
    """로그인 검사 (Host 검사 바로 안쪽). 로그인이 필요한 주소에 살아 있는 세션이 없으면 401 error.E_LOGIN_REQUIRED.

    없는 주소도 먼저 401 을 준다 (로그인하지 않은 사람에게는 어떤 주소가 있는지도 알려 주지 않는다).
    """

    def __init__(self, app, ctx):
        self.app = app
        self.ctx = ctx

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and needs_login(scope.get("path") or ""):
            # 쿠키에서 토큰을 꺼내 세션 표에서 찾는다 (요청 본문은 읽지 않는다)
            token = Request(scope).cookies.get(agent_routes.COOKIE_NAME)
            if self.ctx.sessions.get(token) is None:
                resp = JSONResponse({"error": agent_routes.LOGIN_REQUIRED_KEY}, status_code=401)
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)


class Context:
    """한 앱이 쓰는 경로와 작은 캐시. 설정과 기록은 요청마다 새로 읽는다 (언제나 최신 파일)."""

    def __init__(self, data_root, review_mode, config_dir, cells_path, registry_path, ratings_path,
                 strings_path, model_client=None, clock=None, agent_files=None, trace_secrets=()):
        self.root = Path(paths.data_root(data_root))
        self.review_mode = bool(review_mode)
        self.config_dir = config_dir
        self.cells_path = cells_path
        self.registry_path = registry_path
        self.ratings_path = ratings_path
        self.strings_path = strings_path
        self._font = None
        self._thumbs = {}
        # 채팅 에이전트 (T6): 세션 표(메모리), 계정 저장소(처음 쓸 때 연다), 모델 클라이언트, 오늘 날짜
        self.sessions = agent_sessions.SessionStore()
        self.model_client = model_client
        self.clock = clock if clock is not None else date.today
        self._accounts = None
        self._accounts_lock = threading.Lock()
        # 임시 예시 그림 도우미 (placeholders.Placeholders). create_app 이 얼굴 목록 함수와 함께 넣는다
        self.placeholders = None
        # 얼굴 만들기 (builder_routes.py): 빌드 관리자(create_app 이 넣는다, 없으면 None)와 만든 얼굴 훅
        self.builder = None
        self.builder_hooks = None
        # 만든 얼굴의 예시 그림 줄 관리자 (builder_routes.IllustrationQueues, create_app 이 넣는다)
        self.illustrations = None
        # 채팅 경로(T10)가 읽는 에이전트 파일 경로 {"config", "prompts", "sources"} (None = 기본 sim/ 의 파일)
        agent_files = agent_files or {}
        self.agent_config_path = agent_files.get("config")
        self.prompts_path = agent_files.get("prompts")
        self.source_list_path = agent_files.get("sources")
        # 추적 기록에서 지울 비밀 값 (serve 가 API 키를 넣는다). 화면이나 로그에 절대 내보내지 않는다
        self.trace_secrets = tuple(x for x in trace_secrets if isinstance(x, str) and x)

    def accounts(self):
        """계정 저장소 (<data_root>/agent/accounts.sqlite3). 처음 부를 때 연다 (앱을 만들기만 해서는 파일이 안 생긴다)."""
        with self._accounts_lock:
            if self._accounts is None:
                self._accounts = agent_accounts.open(agent_paths.accounts_db_path(self.root))
            return self._accounts

    def today(self):
        """성인 확인에 쓰는 오늘 날짜 (테스트는 create_app(clock=...) 로 바꾼다)."""
        return self.clock()

    # ---- 읽기 (모두 파일에서 새로) ----
    def vcs(self):
        return config.load_visible_changes(config.config_path("visible_changes", self.config_dir))

    def methods(self, vcs):
        return config.load_methods(config.config_path("methods", self.config_dir), vcs)

    def cells(self, vcs, methods):
        return cells_mod.load_cells(cells_mod.cells_path(self.cells_path, self.config_dir), vcs, methods)

    def settings(self):
        return config.load_settings(config.config_path("settings", self.config_dir))

    def registry(self):
        return registry.load_registry(self.registry_path)

    def manifest(self):
        return manifest.load(self.root)

    def ratings(self):
        return ratings.load(path=self.ratings_path, config_dir=self.config_dir)

    def strings(self):
        return config.load_strings(self.strings_path)

    def summary(self, reg):
        # 요약은 최종 라운드만 센다 (summary.py). 한 번도 고정된 적 없는 셀과 버린 셀은 넣지 않는다
        return summary.summarize_from_root(self.root, config_dir=self.config_dir, cells_path=self.cells_path,
                                           registry_doc=reg, ratings_path=self.ratings_path,
                                           skip_never_frozen=True)

    def font(self):
        if self._font is None:
            self._font = labels.load_font()
        return self._font


def resolve_paths(data_root=None, config_dir=None, cells_path=None, registry_path=None, ratings_path=None):
    """create_app 의 경로 규칙 (모듈 설명 참고). -> dict."""
    root = Path(paths.data_root(data_root))
    if config_dir is None and (root / "config" / config.CONFIG_FILES["cells"]).is_file():
        config_dir = root / "config"
    if registry_path is None and (root / registry.REGISTRY_FILE).is_file():
        registry_path = root / registry.REGISTRY_FILE
    if ratings_path is None:
        is_default = data_root is None or root.resolve() == paths.DEFAULT_DATA_ROOT.resolve()
        ratings_path = paths.DEFAULT_RATINGS_PATH if is_default else paths.ratings_path(root)
    return {"data_root": root, "config_dir": config_dir, "cells_path": cells_path,
            "registry_path": registry_path, "ratings_path": Path(ratings_path)}


# ---------------- 작은 도우미 ----------------

def _png_response(path, root):
    """기록에 적힌 파일을 보낸다. 데이터 루트 밖이거나 없으면 404."""
    if path is None:
        raise ApiError(404, "error.E_NOT_FOUND")
    p = Path(path).resolve()
    base = Path(root).resolve()
    if base not in p.parents or not p.is_file():
        raise ApiError(404, "error.E_NOT_FOUND")
    return FileResponse(str(p), media_type="image/png", headers={"Cache-Control": "no-store"})


def _current_versions(all_cells):
    """현재 버전인 (셀, 버전) 모음."""
    return {(c["cell"], c["version"]) for c in cells_mod.current_cells(all_cells).values()}


def _round_or_400(value):
    """주소의 round 값 검사: "tuning", "final", "real" 만. 아니면 400 error.E_BAD_REQUEST."""
    if value not in ratings.ROUNDS:
        raise ApiError(400, "error.E_BAD_REQUEST")
    return value


def _blind_records(mdoc, all_cells, round):
    """그 라운드의 가려진 평가 대상 (manifest 순서).

    = 그 라운드 종류(tuning / final / real)의 성공(ok) 기록 중 현재 셀 버전인 것. 실패 기록, 옛 버전 기록,
    다른 라운드의 기록은 빠진다. 보관된 얼굴의 기록(archived_face)도 빠진다: 옛 얼굴 그림을 새 얼굴
    그림처럼 평가하지 않게 한다. (rateable_ids 는 그대로 둔다: 옛 평가가 평가 파일에서 계속 유효해야 한다.)
    """
    ok_ids = ratings.rateable_ids(mdoc, round)
    cur = _current_versions(all_cells)
    return [r for r in manifest.current_records(mdoc)
            if r["id"] in ok_ids and (r.get("cell"), r.get("cell_version")) in cur]


def _shuffled(records, seed):
    """라운드의 섞기 시드로 순서를 섞는다 (같은 시드 -> 언제나 같은 순서)."""
    out = list(records)
    random.Random(seed).shuffle(out)
    return out


def _all_files_exist(rec, root, views=VIEWS):
    """views 의 장면마다 세 파일(원본, 윤곽선, 예시 그림)이 모두 있는지.

    views: 볼 장면들. 샘플 얼굴은 기본 두 장면. 실제 인물 얼굴은 그 얼굴에 있는 장면만 넘긴다
    (정면만 있는 얼굴이면 정면 세 파일만). 기록에 없는 장면은 file_path 가 None 이라 False.
    """
    for view in views:
        for k in IMAGE_FILE_KIND.values():
            p = manifest.file_path(rec, k, root, view)
            if p is None or not p.is_file():
                return False
    return True


def _view_links(base, kinds, views=VIEWS):
    """장면마다 그림 링크 {"front": {종류: 주소}, "profile": {...}}. 주소에는 id 와 장면, 종류만 있다.

    views: 링크를 만들 장면들 (기본 두 장면). 검토 경로는 기록에 있는 장면만 넘긴다
    (정면만 있는 기록이면 {"front": ...} 하나뿐, 빈 측면 자리가 생기지 않는다).
    """
    return {view: {k: "%s/%s/%s" % (base, view, k) for k in kinds} for view in views}


def _treatment_info(vc):
    """시뮬레이터 응답에 넣는 시술 정보: 키만 (방법 정보 없음)."""
    return {"treatment": vc["treatment"], "treatment_key": vc.get("treatment_key"),
            "change_key": vc.get("name_key"), "desc_key": vc.get("desc_key"),
            "region_key": vc.get("region_key"), "trial": bool(vc.get("trial"))}


def face_treatments(face, vcs, summ, mdoc, root, placeholder_records=None):
    """얼굴 하나의 시술 목록 (선택된 방법이 있는 시술 + 임시 예시가 있는 시술). 최종 기록과 최종 평가만 본다.

    placeholder_records: {보이는 변화 id: 쓸 만한 임시 예시 기록} (placeholders.Placeholders.valid_records).
    선택된 방법이 없고 임시 예시가 있는 보이는 변화는 목록에 들어간다:
    - 맞음 규칙은 똑같다 (does_not_fit / 확인 전은 그대로).
    - 맞는 얼굴이 그 임시 예시 그림의 얼굴이면 available, placeholder: true, badge_key "label.placeholder".
    - 맞는 다른 얼굴은 no_example (fit.reason.no_example).
    선택된 방법이 있으면 임시 예시는 완전히 무시한다. 항목마다 placeholder (bool) 와 badge_key (키 또는 None) 가 있다.

    상태 (두 장면에 같다; 맞음은 장면과 상관없다):
    - does_not_fit: 확인된 특징이 막는다 (reason_key = 그 변화의 fit.reason.<trait>.<value>)
    - no_example : 특징이 확인 전 (reason_key = fit.reason.unconfirmed),
                   또는 맞지만 선택된 셀에 이 얼굴의 최종 "예" 그림이 없다 (reason_key = fit.reason.no_example):
                   최종 답이 no / not_sure / 평가 전, 실패, 시도한 얼굴이 아님(부위가 범위 밖) 등
    - available  : 맞고, 선택된 셀(현재 버전)에 이 얼굴의 최종 "예" 그림이 두 장면 모두 있다
    -> [(항목 dict, "예" 기록 또는 None), ...]  (visible_changes.json 순서)
    """
    rows = {(r["cell"], r["version"]): r for r in summ["cells"]}
    placeholder_records = placeholder_records or {}
    out, seen = [], set()
    for vc_id, v in summ["visible_changes"].items():
        chosen = v["chosen"]
        vc = vcs.get(vc_id)
        # 선택된 방법이 없으면 임시 예시 기록을 쓴다 (선택된 방법이 있으면 임시 예시는 보지도 않는다)
        ph = placeholder_records.get(vc_id) if chosen is None else None
        if (chosen is None and ph is None) or vc is None or vc["treatment"] in seen:
            continue   # 통과한 셀도 임시 예시도 없는 시술은 목록에 넣지 않는다
        seen.add(vc["treatment"])
        f = fit.fit_one(face, vc_id, vc)
        rec = None
        if f["state"] == fit.DOES_NOT_FIT:
            state, reason = DOES_NOT_FIT, f["reason_key"]
        elif f["state"] == fit.UNCONFIRMED:
            state, reason = NO_EXAMPLE, fit.UNCONFIRMED_REASON_KEY
        elif ph is not None:
            # 임시 예시: 그 그림의 얼굴에서만 보여 준다 (파일 검사는 placeholders 가 이미 했다)
            if ph.get("face_id") == face["id"]:
                state, reason, rec = AVAILABLE, None, ph
            else:
                state, reason = NO_EXAMPLE, NO_EXAMPLE_REASON_KEY
        else:
            # 요약의 얼굴 상태가 "yes" 인 그림만 (no, not_sure, 평가 전, 실패는 절대 아님)
            row = rows.get((chosen["cell"], chosen["version"])) or {"faces": []}
            rid = next((x["illustration_id"] for x in row["faces"]
                        if x["face_id"] == face["id"] and x["status"] == summary.F_YES), None)
            cand = manifest.get(mdoc, rid) if rid else None
            # 보관된 얼굴의 기록은 절대 보여 주지 않는다 (시뮬레이터는 언제나 한 얼굴만 일관되게 보여 준다)
            if (cand is not None and manifest.is_current(cand) and cand.get("kind") == manifest.FINAL
                    and cand.get("status") == manifest.OK and _all_files_exist(cand, root)):
                state, reason, rec = AVAILABLE, None, cand
            else:
                state, reason = NO_EXAMPLE, NO_EXAMPLE_REASON_KEY
        item = _treatment_info(vc)
        item.update(state=state, state_key="state." + state, reason_key=reason)
        # 배지는 임시 예시 그림이 실제로 보일 때만 ("개발용 임시 예시")
        is_ph = ph is not None and rec is not None
        item.update(placeholder=is_ph, badge_key=placeholders.BADGE_KEY if is_ph else None)
        # 장면을 바꿔도 같은 상태와 이유를 보여 준다 (맞음은 두 장면에 같다)
        item["views"] = {view: {"state": state, "state_key": "state." + state, "reason_key": reason}
                         for view in VIEWS}
        out.append((item, rec))
    return out


def real_face_treatments(face, vcs, summ, mdoc, rdoc, all_cells, root, overrides=None):
    """실제 인물 얼굴 하나의 시술 목록 (ADR 0017). 항목 모양은 샘플 얼굴(face_treatments)과 같다.

    보여 줄 셀 (보이는 변화마다):
    - 설정의 덮어쓰기 셀(overrides {보이는 변화 id: 셀 id})이 있으면 그 셀의 현재 버전.
      셀이 없거나 다른 보이는 변화의 셀이면 그 변화는 no_example (조용히 다른 셀로 바꾸지 않는다).
    - 아니면 선택된 방법의 현재 셀 (요약의 chosen: final 기록과 final 평가로 정해진다).
    - 둘 다 없으면 목록에 넣지 않는다. 임시 예시 그림(placeholder)은 절대 쓰지 않는다.
    available 은 다음이 모두 맞을 때만:
      그 얼굴, 그 셀 버전의 현재(보관되지 않은) kind real 기록이 ok 이고, 얼굴에 있는 장면의 파일이 모두 있고,
      real 라운드 평가가 "yes". (no, not_sure, 평가 전, 보관된 기록, final 기록은 모두 no_example.)
    항목의 views 는 그 얼굴에 있는 장면만 (정면만 있는 얼굴이면 {"front": ...}).
    -> [(항목 dict, 기록 또는 None), ...]  (visible_changes.json 순서)
    """
    overrides = overrides or {}
    fviews = registry.face_views(face)
    cur = cells_mod.current_cells(all_cells)
    real_yes = {rid for rid, e in ratings.round_entries(rdoc, ratings.REAL).items() if e["answer"] == ratings.YES}
    # 이 얼굴의 현재 ok real 기록만 (셀, 버전) 으로 찾는다
    recs = {(r.get("cell"), r.get("cell_version")): r for r in manifest.current_records(mdoc)
            if r.get("face_id") == face["id"] and r.get("kind") == manifest.REAL and r.get("status") == manifest.OK}
    out, seen = [], set()
    for vc_id, v in summ["visible_changes"].items():
        vc = vcs.get(vc_id)
        if vc is None or vc["treatment"] in seen:
            continue
        chosen = v["chosen"]
        if vc_id in overrides:
            c = cur.get(overrides[vc_id])
            # 덮어쓰기 셀이 그 보이는 변화의 셀일 때만 쓴다
            shown = (c["cell"], c["version"]) if c is not None and c["visible_change"] == vc_id else None
        elif chosen is not None:
            shown = (chosen["cell"], chosen["version"])
        else:
            continue   # 선택된 방법도 덮어쓰기도 없는 시술은 목록에 넣지 않는다
        seen.add(vc["treatment"])
        f = fit.fit_one(face, vc_id, vc)
        rec = None
        if f["state"] == fit.DOES_NOT_FIT:
            state, reason = DOES_NOT_FIT, f["reason_key"]
        elif f["state"] == fit.UNCONFIRMED:
            state, reason = NO_EXAMPLE, fit.UNCONFIRMED_REASON_KEY
        else:
            cand = recs.get(shown) if shown is not None else None
            if cand is not None and cand["id"] in real_yes and _all_files_exist(cand, root, fviews):
                state, reason, rec = AVAILABLE, None, cand
            else:
                state, reason = NO_EXAMPLE, NO_EXAMPLE_REASON_KEY
        item = _treatment_info(vc)
        item.update(state=state, state_key="state." + state, reason_key=reason, placeholder=False, badge_key=None)
        item["views"] = {view: {"state": state, "state_key": "state." + state, "reason_key": reason}
                         for view in fviews}
        out.append((item, rec))
    return out


def safety_path_item(item):
    """안전 경로 세션에 보낼 시술 항목: available 을 없애고 (no_example + 안내 키), 배지도 없앤다. 원래 항목은 그대로."""
    out = dict(item)
    out.update(state=NO_EXAMPLE, state_key="state." + NO_EXAMPLE, reason_key=SAFETY_SIM_NOTICE_KEY,
               placeholder=False, badge_key=None)
    out["views"] = {view: {"state": NO_EXAMPLE, "state_key": "state." + NO_EXAMPLE,
                           "reason_key": SAFETY_SIM_NOTICE_KEY} for view in VIEWS}
    return out


def built_face_treatments(states, vcs, can_run):
    """만든 얼굴의 시술 목록 (visible_changes 순서). states = IllustrationQueue.states().

    항목 모양은 샘플 얼굴 항목과 같고 (treatment, treatment_key, change_key, desc_key, region_key, trial, state,
    state_key "state.<state>", reason_key, placeholder (언제나 false: 임시 예시 그림은 만든 얼굴에 절대 쓰지 않는다),
    badge_key (ready 만 label.auto_checked), views {장면: {state, state_key, reason_key}}) 다음이 더해진다:
      job (making 만: pending | running), position (기다림 줄 0부터 | None),
      wait_key / rough_time_key (making 만: builder.wait.making, builder.wait.rough_time),
      paused_key (making 이고 줄이 멈췄으면 그 이유 키; 줄을 돌릴 수 없으면 error.E_WORKER_UNAVAILABLE).
    -> [항목, ...]
    """
    by_vc = {st["visible_change"]: st for st in states.values()}
    out = []
    for vc_id, vc in vcs.items():
        st = by_vc.get(vc_id)
        if st is None:
            continue
        state = st["state"]
        making = state == BUILT_MAKING
        item = _treatment_info(vc)
        item.update(state=state, state_key="state." + state, reason_key=st["reason_key"], placeholder=False,
                    badge_key=AUTO_CHECKED_BADGE_KEY if state == BUILT_READY else None)
        paused = st.get("paused_key") if making else None
        if making and paused is None and not can_run:
            paused = WORKER_UNAVAILABLE_KEY   # 이 서버에는 예시 그림을 만들 클라이언트가 없다
        item.update(job=st["job"] if making else None, position=st["position"] if making else None,
                    wait_key=WAIT_KEY if making else None, rough_time_key=ROUGH_TIME_KEY if making else None,
                    paused_key=paused)
        item["views"] = {view: {"state": state, "state_key": "state." + state, "reason_key": st["reason_key"]}
                         for view in VIEWS}
        out.append(item)
    return out


def _labelled_built_thumb(ctx, bf):
    """만든 얼굴의 정면 얼굴 입력에 label.original 띠를 붙인 PNG 바이트 (파일 시각으로 캐시)."""
    img_p = paths.face_input_dir(bf["built_face_id"], view=manifest.FRONT, root=bf["face_input_root"]) \
        / face_input.IMAGE_FILE
    key = (str(img_p), img_p.stat().st_mtime_ns)
    if key not in ctx._thumbs:
        fi = face_input.load_face_input(bf["built_face_id"], root=bf["face_input_root"], view=manifest.FRONT)
        labelled, _ = labels.add_label(fi["image"], "original", ctx.strings(), font=ctx.font())
        buf = io.BytesIO()
        Image.fromarray(labelled).save(buf, format="PNG", compress_level=1)
        ctx._thumbs[key] = buf.getvalue()
    return ctx._thumbs[key]


def _labelled_thumb(ctx, face_id, label_kind="original"):
    """정면 얼굴 입력 이미지에 라벨 띠를 붙인 PNG 바이트 (파일 시각으로 캐시).

    label_kind: 샘플 얼굴은 "original" (AI 로 만든 얼굴), 실제 인물 얼굴은 labels.REAL_ORIGINAL (실제 사진)."""
    img_p = paths.face_input_dir(face_id, view=manifest.FRONT, root=ctx.root) / face_input.IMAGE_FILE
    key = (face_id, label_kind, img_p.stat().st_mtime_ns)
    if key not in ctx._thumbs:
        fi = face_input.load_face_input(face_id, root=ctx.root, view=manifest.FRONT)
        labelled, _ = labels.add_label(fi["image"], label_kind, ctx.strings(), font=ctx.font())
        buf = io.BytesIO()
        Image.fromarray(labelled).save(buf, format="PNG", compress_level=1)
        ctx._thumbs[key] = buf.getvalue()
    return ctx._thumbs[key]


def tuning_results(mdoc, rdoc, all_cells, vcs, methods):
    """조정 결과: 조정 기록이 있는 셀마다 가장 최근 조정 기록 하나 (cells 순서).

    -> [{"cell", "version", "current", "frozen", "visible_change", "change_key", "treatment", "treatment_key",
         "method", "method_name_key", "face_id", "id", "status", "status_key", "reason", "reason_key",
         "prompts": {"front", "profile"}, "answer", "answer_key", "note", "changed_at", "runs",
         "views": {"front": {original, illustration, outline}, "profile": {...}} | None}, ...]
    answer 는 그 기록의 조정 라운드 답 (평가 전이면 None, answer_key 는 tuning.no_answer).
    """
    latest, runs = {}, {}
    # 현재 기록만 센다: 보관된 얼굴의 조정 기록은 "가장 최근"도 아니고 실행 횟수에도 들지 않는다
    for r in manifest.current_records(mdoc):
        if r.get("kind") != manifest.TUNING:
            continue
        latest[r["cell"]] = r            # 나중 기록이 이긴다 (조정 기록은 언제나 뒤에 더해진다)
        runs[r["cell"]] = runs.get(r["cell"], 0) + 1
    current = cells_mod.current_cells(all_cells)
    entries = ratings.round_entries(rdoc, ratings.TUNING)
    order = list(dict.fromkeys(c["cell"] for c in all_cells))
    order += [c for c in latest if c not in order]
    out = []
    for cell_id in order:
        r = latest.get(cell_id)
        if r is None:
            continue
        vc = vcs.get(r["visible_change"]) or {}
        cur = current.get(cell_id)
        e = entries.get(r["id"])
        ok = r.get("status") == manifest.OK
        reason_key = ("reason." + r["reason"]) if r.get("reason") else None
        out.append({
            "cell": cell_id, "version": r.get("cell_version"),
            "current": cur is not None and cur["version"] == r.get("cell_version"),
            "frozen": bool(cur and cur.get("frozen")),
            "visible_change": r["visible_change"], "change_key": vc.get("name_key"),
            "treatment": vc.get("treatment"), "treatment_key": vc.get("treatment_key"),
            "method": r["method"], "method_name_key": (methods.get(r["method"]) or {}).get("name_key"),
            "face_id": r["face_id"], "id": r["id"],
            "status": r.get("status"), "status_key": "status." + str(r.get("status")),
            "reason": r.get("reason"), "reason_key": reason_key,
            # 이 조정 기록에 실제로 쓴 정면, 측면 프롬프트 (정확히 그대로)
            # 기록에 없는 장면(정면만 있는 얼굴의 측면)은 None
            "prompts": {view: (manifest.view_record(r, view).get("edit_prompt")
                               if view in manifest.record_views(r) else None) for view in VIEWS},
            "answer": e["answer"] if e else None,
            "answer_key": ("rating.answer." + e["answer"]) if e else "tuning.no_answer",
            "note": e["note"] if e else "", "changed_at": e["changed_at"] if e else None,
            "runs": runs[cell_id],
            "views": (_view_links("/api/review/images/%s" % r["id"], REVIEW_IMAGE_KINDS, manifest.record_views(r))
                      if ok else None),
        })
    return out


# ---------------- 얼굴 만들기 ----------------

class _LazyAccounts:
    """계정 저장소를 처음 쓸 때 연다 (앱을 만들기만 해서는 계정 DB 파일이 생기지 않게)."""

    def __init__(self, ctx):
        self._ctx = ctx

    def __getattr__(self, name):
        return getattr(self._ctx.accounts(), name)


def _make_build_manager(ctx, image_client, detector, build_manager, model_client=None, options=None):
    """빌드 관리자를 정한다 (create_app 설명 참고). -> BuildManager 또는 None.
    model_client: 빌더의 Haiku 클라이언트 (없으면 채팅의 ctx.model_client). options: BuildManager 에 더 넘길 값
    (예: log_dir, daily_limit; serve 의 가짜 모드가 빌드 기록을 따로 둘 때)."""
    if build_manager is not None:
        return build_manager
    mc = model_client if model_client is not None else ctx.model_client
    if image_client is None or detector is None or mc is None:
        return None
    from builder import runner_bg   # 얼굴 만들기를 켤 때만 읽는다
    # 서버 시작: BuildManager 가 만들어질 때 고르지 않고 남은 후보와 멈춘 저장 폴더를 지운다
    return runner_bg.BuildManager(model_client=mc, image_client=image_client, detector=detector,
                                  accounts=_LazyAccounts(ctx), data_root=ctx.root, face_settings=ctx.settings(),
                                  **dict(options or {}))


# ---------------- 앱 ----------------

def create_app(data_root=None, review_mode=False, *, config_dir=None, cells_path=None, registry_path=None,
               ratings_path=None, strings_path=None, viewer_dir=None, app_dir=None, model_client=None, clock=None,
               placeholders_path=None, agent_config_path=None, prompts_path=None, source_list_path=None,
               trace_secrets=(), image_client=None, detector=None, build_manager=None, builder_model_client=None,
               builder_options=None, illustrations=None, illustration_spawn=None):
    """FastAPI 앱을 만든다. 경로 규칙은 모듈 설명과 resolve_paths 를 본다.

    viewer_dir / app_dir: 정적 폴더 (기본 sim/viewer/ -> /review/, web/dist/ -> /app/). 앱을 만들 때
    그 폴더가 있을 때만 붙인다.
    model_client: 채팅 에이전트의 모델 클라이언트 (agent.model_client.ModelClient 또는 테스트의 가짜). 없으면 None.
    clock: 오늘 날짜를 돌려주는 함수 (기본 date.today). 성인 확인 테스트가 날짜를 고정할 때 쓴다.
    placeholders_path: 임시 예시 그림 목록 (기본 sim/placeholders.json). ctx.placeholders 가 그것을 쓴다.
    agent_config_path / prompts_path / source_list_path: 채팅 경로가 읽는 sim/agent_config.json, sim/prompts.json,
        sim/source_list.json 대신 쓸 파일 (테스트가 임시 출처 목록을 줄 때). 요청마다 새로 읽는다.
    trace_secrets: 추적 기록에서 지울 비밀 값 (serve 가 API 키를 넣는다; 테스트의 가짜 클라이언트는 키가 없다).
    image_client / detector / build_manager: 얼굴 만들기 (builder_routes.py).
        build_manager 를 주면 그것을 쓴다 (테스트: 가짜 클라이언트, 시계, 스레드 시작 함수를 넣은 BuildManager).
        아니면 image_client(imagegen.client.ImageClient), detector(정사각 RGB -> 랜드마크 목록), model_client 가
        모두 있을 때만 BuildManager 를 만든다 (만들 때 고르지 않고 남은 후보를 지운다 = 서버 시작 정리).
        하나라도 없으면 빌더는 "쓸 수 없음" (error.E_BUILDER_UNAVAILABLE) 이고 다른 경로는 그대로 돈다.
    builder_model_client: 빌더(빌드 에이전트)의 Haiku 클라이언트 (없으면 model_client). serve 의 가짜 모드는
        채팅을 끄고 빌더에만 가짜 클라이언트를 준다.
    builder_options: BuildManager 에 더 넘길 값 (log_dir, daily_limit ...).
    illustrations: 만든 얼굴의 예시 그림 줄 설정 dict (builder_routes.IllustrationQueues 의 options):
        "model_client" (판정 Haiku) 와 "detector" 가 있어야 줄이 돈다. 나머지(allow_fake, methods, runner_factory,
        worker_options, ...)는 IllustrationQueue 로 그대로 간다. None 이면 줄은 돌지 않고 상태만 보인다
        (만드는 중 시술에는 paused_key error.E_WORKER_UNAVAILABLE). 돌 수 있으면 앱을 만들 때 (= 서버 시작)
        만든 얼굴이 있는 계정의 줄을 저장된 상태로 다시 만들어 남은 작업을 돌린다 (AC-18).
    illustration_spawn: 줄 스레드 시작 함수 (테스트용; 기본은 데몬 스레드).
    """
    rp = resolve_paths(data_root, config_dir, cells_path, registry_path, ratings_path)
    ctx = Context(rp["data_root"], review_mode, rp["config_dir"], rp["cells_path"], rp["registry_path"],
                  rp["ratings_path"], strings_path, model_client=model_client, clock=clock,
                  agent_files={"config": agent_config_path, "prompts": prompts_path, "sources": source_list_path},
                  trace_secrets=trace_secrets)
    app = FastAPI(title="simulator local backend", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ctx = ctx
    # 얼굴 만들기: 빌드 관리자 (없으면 None = 빌더를 쓸 수 없음)
    ctx.builder = _make_build_manager(ctx, image_client, detector, build_manager, builder_model_client,
                                      builder_options)
    # 사진 확인(/api/sim/photo-check)도 같은 검출기를 쓴다 (없으면 그 경로만 503)
    ctx.photo_detector = detector

    @app.exception_handler(ApiError)
    async def _api_error(request, exc):
        return JSONResponse(dict(exc.extra, error=exc.error_key), status_code=exc.status)

    @app.exception_handler(config.ConfigError)
    async def _config_error(request, exc):
        return JSONResponse({"error": "error.E_CONFIG"}, status_code=500)

    @app.exception_handler(ratings.RatingsFileError)
    async def _ratings_file_error(request, exc):
        return JSONResponse({"error": "error.E_CONFIG"}, status_code=500)

    @app.exception_handler(manifest.ManifestFormatError)
    async def _manifest_format_error(request, exc):
        # 옛 형식(1) 기록 파일: 주인이 옆으로 옮겨야 한다 (COMMANDS.md 0단계)
        return JSONResponse({"error": "error.E_CONFIG"}, status_code=500)

    def need_review():
        # 검토 모드가 아니면 검토 경로는 없는 것과 같다 (404)
        if not ctx.review_mode:
            raise ApiError(404, "error.E_REVIEW_MODE_OFF")

    # ---------- 언제나 켜진 경로 ----------
    @app.get("/api/mode")
    async def get_mode():
        return {"review_mode": ctx.review_mode}

    @app.get("/api/strings")
    async def get_strings():
        s = ctx.strings()
        return {"ko": s.get("ko", {}), "en": s.get("en", {})}

    # ---------- 검토 모드 경로 ----------
    def round_items(round):
        """그 라운드의 가려진 항목 (라운드 시드로 섞은 순서). -> (vcs, 기록 목록, 평가 dict)."""
        vcs = ctx.vcs()
        all_cells = ctx.cells(vcs, ctx.methods(vcs))
        rdoc = ctx.ratings()
        seed = ratings.round_seed(rdoc, round, settings=ctx.settings())
        recs = _shuffled(_blind_records(ctx.manifest(), all_cells, round), seed)
        return vcs, recs, rdoc

    @app.get("/api/review/items")
    async def review_items(request: Request):
        need_review()
        rnd = _round_or_400(request.query_params.get("round"))
        vcs, recs, rdoc = round_items(rnd)
        entries = ratings.round_entries(rdoc, rnd)
        items = []
        for r in recs:
            e = entries.get(r["id"])
            vc = vcs.get(r["visible_change"]) or {}
            # 방법, 시드, 셀, 버전, 프롬프트, 얼굴, 파일 이름은 넣지 않는다 (가려진 평가)
            items.append({
                "id": r["id"],
                "change_key": vc.get("name_key"),
                "desc_key": vc.get("desc_key"),
                # 기록에 있는 장면만 보낸다 (real 라운드의 정면만 있는 기록은 정면 한 쌍만)
                "views": _view_links("/api/review/images/%s" % r["id"], ITEM_IMAGE_KINDS, manifest.record_views(r)),
                "answer": e["answer"] if e else None,
                "note": e["note"] if e else "",
                "changes": e["changes"] if e else 0,
            })
        done = sum(1 for i in items if i["answer"] is not None)
        return {"round": rnd, "round_key": "round." + rnd, "question_key": ratings.QUESTION_KEY,
                "hint_key": HINT_KEY, "view_keys": VIEW_KEYS, "total": len(items), "done": done,
                "items": items}

    @app.post("/api/review/ratings")
    async def save_rating(request: Request):
        need_review()
        raw = await request.body()
        if len(raw) > MAX_BODY_BYTES:
            raise ApiError(400, "error.E_BAD_REQUEST")
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise ApiError(400, "error.E_BAD_REQUEST")
        if not isinstance(body, dict):
            raise ApiError(400, "error.E_BAD_REQUEST")
        rid, rnd, answer, note = body.get("id"), body.get("round"), body.get("answer"), body.get("note")
        # 짝이 없는 대리 문자(lone surrogate)는 파일에 쓸 수 없다 -> 저장 전에 400
        for v in (rid, note):
            if isinstance(v, str):
                try:
                    v.encode("utf-8")
                except UnicodeEncodeError:
                    raise ApiError(400, "error.E_BAD_REQUEST")
        vcs = ctx.vcs()
        mdoc = ctx.manifest()
        # 그 라운드의 현재 버전 항목만 저장할 수 있다 (라운드가 틀리면 save_rating 이 먼저 거절한다)
        valid = set()
        if rnd in ratings.ROUNDS:
            valid = {r["id"] for r in _blind_records(mdoc, ctx.cells(vcs, ctx.methods(vcs)), rnd)}
        try:
            entry = ratings.save_rating(rid, rnd, answer, note, manifest_doc=mdoc, valid_ids=valid,
                                        path=ctx.ratings_path, settings=ctx.settings())
        except ratings.RatingsFileError:
            raise
        except ratings.RatingError as e:
            raise ApiError(400, e.error_key)
        return {"id": rid, "round": rnd, "entry": entry}

    def tuning_list():
        vcs = ctx.vcs()
        methods = ctx.methods(vcs)
        return tuning_results(ctx.manifest(), ctx.ratings(), ctx.cells(vcs, methods), vcs, methods)

    @app.get("/api/review/tuning")
    async def review_tuning():
        need_review()
        cells_out = tuning_list()
        return {"title_key": "tuning.title", "empty_key": "tuning.empty", "round": ratings.TUNING,
                "round_key": "round." + ratings.TUNING, "tuning_face": ctx.settings().get("tuning_face"),
                "view_keys": VIEW_KEYS, "total": len(cells_out), "cells": cells_out}

    @app.get("/api/review/summary")
    async def review_summary():
        need_review()
        out = ctx.summary(ctx.registry())
        # 요약은 최종 라운드만 센다
        out.update(round=ratings.FINAL, round_key="round." + ratings.FINAL)
        return out

    @app.get("/api/review/images/{illustration_id}/{view}/{kind}")
    async def review_image(illustration_id: str, view: str, kind: str):
        need_review()
        if view not in VIEWS or kind not in REVIEW_IMAGE_KINDS:
            raise ApiError(404, "error.E_NOT_FOUND")
        vcs = ctx.vcs()
        mdoc = ctx.manifest()
        all_cells = ctx.cells(vcs, ctx.methods(vcs))
        # id 는 기록에서만 찾는다: 세 라운드(tuning, final, real)의 가려진 평가 대상 + 조정 결과에 보이는 성공 기록.
        # 기록에 없는 장면(정면만 있는 기록의 측면)은 file_path 가 None 이라 404.
        allowed = {}
        for rnd in ratings.ROUNDS:
            allowed.update((r["id"], r) for r in _blind_records(mdoc, all_cells, rnd))
        for t in tuning_list():
            if t["status"] == manifest.OK:
                allowed[t["id"]] = manifest.get(mdoc, t["id"])
        rec = allowed.get(illustration_id)
        if rec is None:
            raise ApiError(404, "error.E_UNKNOWN_ILLUSTRATION")
        return _png_response(manifest.file_path(rec, IMAGE_FILE_KIND[kind], ctx.root, view), ctx.root)

    # ---------- 시뮬레이터 경로 (언제나 켜짐, 방법 정보 없음) ----------
    def sim_faces(reg):
        """보여 줄 샘플 얼굴: 승인된 평가용 얼굴 중 정면과 측면 얼굴 입력이 모두 있는 것."""
        return [f for f in registry.approved_rated_faces(reg)
                if all(face_input.face_input_exists(f["id"], root=ctx.root, view=v) for v in VIEWS)]

    def sim_face(reg, face_id):
        for f in sim_faces(reg):
            if f["id"] == face_id:
                return f
        raise ApiError(404, "error.E_UNKNOWN_FACE")

    def sim_state(face_id):
        reg = ctx.registry()
        face = sim_face(reg, face_id)
        vcs = ctx.vcs()
        mdoc = ctx.manifest()
        ph = ctx.placeholders.valid_records(vcs, mdoc)
        return face, face_treatments(face, vcs, ctx.summary(reg), mdoc, ctx.root, ph)

    def all_face_states():
        """모든 샘플 얼굴의 시술 목록 (얼굴 목록 순서). -> [(face_id, [(항목, 기록), ...]), ...]

        채팅 에이전트의 open_target 이 이것만 본다. 실제 인물 얼굴과 만든 얼굴은 절대 넣지 않는다
        (sim_faces 는 승인된 rated 얼굴뿐이다; ADR 0017 US 40: 그림 제안이 실제 인물 얼굴을 고르지 않는다)."""
        reg = ctx.registry()
        vcs = ctx.vcs()
        mdoc = ctx.manifest()
        summ = ctx.summary(reg)
        ph = ctx.placeholders.valid_records(vcs, mdoc)
        return [(f["id"], face_treatments(f, vcs, summ, mdoc, ctx.root, ph)) for f in sim_faces(reg)]

    # 채팅 에이전트(T9/T10)가 "이 시술 그림을 보여 줄 수 있나 / 어느 얼굴을 열까"를 묻는 도우미
    ctx.placeholders = placeholders.Placeholders(placeholders_path, root=ctx.root, face_states=all_face_states)

    def sim_available(face_id, treatment):
        face, items = sim_state(face_id)
        for item, rec in items:
            if item["treatment"] == treatment:
                if rec is None:
                    raise ApiError(404, "error.E_UNKNOWN_TREATMENT", state=item["state"],
                                   reason_key=item["reason_key"])
                return face, item, rec
        raise ApiError(404, "error.E_UNKNOWN_TREATMENT")

    def on_safety_path(request):
        """이 요청의 세션이 안전 경로인지 (다른 세션과 상관없다: 세션마다 따로 본다)."""
        s = agent_routes.current_session(ctx, request)
        return s is not None and bool(s.safety)

    # ---- 실제 인물 얼굴 (ADR 0017): 설정 스위치가 켜졌을 때만, 안전 경로에는 아무것도 ----
    def real_faces(reg):
        """보여 줄 실제 인물 얼굴 -> [(번호, 얼굴), ...]. 번호는 등록부 순서로 1, 2, ...
        승인된 role real 얼굴 중 그 얼굴에 있는 장면의 얼굴 입력이 모두 있는 것만."""
        out = []
        for i, f in enumerate(registry.approved_real_faces(reg)):
            if all(face_input.face_input_exists(f["id"], root=ctx.root, view=v) for v in registry.face_views(f)):
                out.append((i + 1, f))
        return out

    def is_real_id(reg, face_id):
        """주소의 id 가 등록부의 role real 얼굴인지 (승인 여부와 상관없이)."""
        f = registry.get_face(reg, face_id)
        return f is not None and f.get("role") == registry.ROLE_REAL

    def real_face_or_error(request, reg, face_id):
        """실제 인물 얼굴 주소의 문지기. -> (번호, 얼굴, 설정).
        스위치가 꺼져 있으면 404 (없는 얼굴과 같다), 안전 경로면 403, 보여 줄 수 없는 얼굴이면 404."""
        settings = ctx.settings()
        if not config.show_real_faces(settings):
            raise ApiError(404, "error.E_UNKNOWN_FACE")
        refuse_on_safety_path(request)
        for n, f in real_faces(reg):
            if f["id"] == face_id:
                return n, f, settings
        raise ApiError(404, "error.E_UNKNOWN_FACE")

    def real_state(request, reg, face_id):
        """실제 인물 얼굴의 (번호, 얼굴, [(항목, 기록), ...])."""
        n, face, settings = real_face_or_error(request, reg, face_id)
        vcs = ctx.vcs()
        all_cells = ctx.cells(vcs, ctx.methods(vcs))
        items = real_face_treatments(face, vcs, ctx.summary(reg), ctx.manifest(), ctx.ratings(), all_cells,
                                     ctx.root, config.real_override_cells(settings, face["id"]))
        return n, face, items

    def real_available(request, reg, face_id, treatment):
        """available 인 실제 인물 시술 -> (번호, 얼굴, 항목, 기록). 아니면 404 (샘플 얼굴과 같은 모양)."""
        n, face, items = real_state(request, reg, face_id)
        for item, rec in items:
            if item["treatment"] == treatment:
                if rec is None:
                    raise ApiError(404, "error.E_UNKNOWN_TREATMENT", state=item["state"],
                                   reason_key=item["reason_key"])
                return n, face, item, rec
        raise ApiError(404, "error.E_UNKNOWN_TREATMENT")

    def real_face_item(n, f):
        """얼굴 목록의 실제 인물 항목. 이름은 번호 키뿐 (사람 이름도, 얼굴 id 도 글자로 보이지 않는다)."""
        return {"face_id": f["id"], "kind": REAL_KIND, "number": n, "name_key": REAL_NAME_KEY,
                "badge_key": REAL_BADGE_KEY, "label_key": REAL_LABEL_KEY,
                "views": list(registry.face_views(f)), "thumb": "/api/sim/faces/%s/thumb" % f["id"]}

    def refuse_on_safety_path(request):
        # 안전 경로 세션에는 시술 상세와 그림 주소(원본, 윤곽선, 예시 그림 모두)를 주지 않는다: 403
        if on_safety_path(request):
            raise ApiError(403, SAFETY_PATH_KEY)

    # ---- 만든 얼굴 (T7): 주인 계정에게만, 안전 경로에는 아무것도 (목록에서 숨기고 나머지는 403) ----
    def is_built_id(face_id):
        return bool(builder_store.BUILT_ID_RE.fullmatch(face_id or ""))

    def own_built_face(request):
        """이 세션 계정의 만든 얼굴 (없으면 None). 다른 계정의 얼굴은 절대 돌려주지 않는다."""
        s = agent_routes.current_session(ctx, request)
        if s is None:
            return None, None
        return s.account_id, builder_store.load_built_face(s.account_id, ctx.root, ctx.accounts())

    def built_face_or_404(request, face_id):
        """주소의 만든 얼굴 id 가 이 계정의 얼굴이면 (계정 id, 얼굴). 안전 경로면 403, 아니면 404 (남의 얼굴도)."""
        refuse_on_safety_path(request)
        account_id, bf = own_built_face(request)
        if bf is None or bf["built_face_id"] != face_id:
            raise ApiError(404, "error.E_UNKNOWN_FACE")
        return account_id, bf

    def built_queue(account_id, open_treatment=None):
        """그 계정의 예시 그림 줄. open_treatment 를 주면 그 시술을 줄 맨 앞으로 (bump). 지우는 중이면 409."""
        if open_treatment is not None:
            q = ctx.illustrations.open_treatment(account_id, open_treatment)
        else:
            q = ctx.illustrations.queue_for(account_id)
        if q is builder_routes.BUSY:
            raise ApiError(409, BUILT_BUSY_KEY)
        if q is None:
            raise ApiError(404, "error.E_UNKNOWN_FACE")
        return q

    def built_items(account_id, open_treatment=None):
        q = built_queue(account_id, open_treatment)
        return built_face_treatments(q.states(), ctx.vcs(), ctx.illustrations.can_run)

    @app.get("/api/sim/faces")
    async def sim_face_list(request: Request):
        reg = ctx.registry()
        faces = sim_faces(reg)
        out = [{"face_id": f["id"], "number": i + 1, "thumb": "/api/sim/faces/%s/thumb" % f["id"]}
               for i, f in enumerate(faces)]
        # 순서: 샘플 얼굴 -> 실제 인물 얼굴 -> 만든 얼굴
        if not on_safety_path(request):
            # 실제 인물 얼굴은 설정 스위치가 켜졌을 때만 (로그인한 어느 계정이든). 안전 경로에는 보이지 않는다
            if config.show_real_faces(ctx.settings()):
                out.extend(real_face_item(n, f) for n, f in real_faces(reg))
            # 만든 얼굴은 그 계정에게만, 하나. 안전 경로 세션에는 보이지 않는다
            account_id, bf = own_built_face(request)
            if bf is not None:
                out.append({"face_id": bf["built_face_id"], "kind": BUILT_KIND, "name_key": BUILT_NAME_KEY,
                            "label_key": "label.original",
                            "thumb": "/api/sim/faces/%s/thumb" % bf["built_face_id"]})
                if ctx.illustrations.can_run:
                    # 다시 로그인했거나 안전 경로로 멈췄던 줄: 남은 작업을 이어서 돌린다
                    await run_in_threadpool(ctx.illustrations.queue_for, account_id)
        return {"count": len(out), "views": list(VIEWS), "view_keys": VIEW_KEYS, "faces": out}

    @app.get("/api/sim/faces/{face_id}/thumb")
    async def sim_thumb(face_id: str, request: Request):
        if is_built_id(face_id):
            _, bf = built_face_or_404(request, face_id)
            body = await run_in_threadpool(_labelled_built_thumb, ctx, bf)
            return Response(content=body, media_type="image/png", headers={"Cache-Control": "no-store"})
        reg = ctx.registry()
        if is_real_id(reg, face_id):
            # 실제 인물 얼굴: 실제 사진 라벨 (label.original 의 "AI 로 만든 얼굴" 문구는 쓰지 않는다)
            real_face_or_error(request, reg, face_id)
            body = await run_in_threadpool(_labelled_thumb, ctx, face_id, labels.REAL_ORIGINAL)
            return Response(content=body, media_type="image/png", headers={"Cache-Control": "no-store"})
        sim_face(reg, face_id)
        return Response(content=_labelled_thumb(ctx, face_id), media_type="image/png",
                        headers={"Cache-Control": "no-store"})

    @app.get("/api/sim/faces/{face_id}")
    async def sim_face_treatments(face_id: str, request: Request):
        if is_built_id(face_id):
            account_id, bf = built_face_or_404(request, face_id)
            treatments = await run_in_threadpool(built_items, account_id)
            return {"face_id": bf["built_face_id"], "kind": BUILT_KIND, "name_key": BUILT_NAME_KEY,
                    "treatments": treatments, "badge_key": AUTO_CHECKED_BADGE_KEY,
                    "available": sum(1 for t in treatments if t["state"] == BUILT_READY), "safety_path": False}
        reg = ctx.registry()
        if is_real_id(reg, face_id):
            n, face, items = await run_in_threadpool(real_state, request, reg, face_id)
            treatments = [item for item, _ in items]
            return {"face_id": face["id"], "kind": REAL_KIND, "number": n, "name_key": REAL_NAME_KEY,
                    "badge_key": REAL_BADGE_KEY, "label_key": REAL_LABEL_KEY,
                    "views": list(registry.face_views(face)), "treatments": treatments,
                    "available": sum(1 for t in treatments if t["state"] == AVAILABLE), "safety_path": False}
        face, items = sim_state(face_id)
        treatments = [item for item, _ in items]
        if on_safety_path(request):
            # 안전 경로: 시술 목록은 남기되 어느 것도 available 이 아니다 (그림 주소도, 배지도 없다).
            # 화면은 그림 대신 notice_key 의 안내 문구를 보인다.
            treatments = [safety_path_item(t) for t in treatments]
            return {"face_id": face["id"], "treatments": treatments, "available": 0,
                    "safety_path": True, "notice_key": SAFETY_SIM_NOTICE_KEY}
        return {"face_id": face["id"], "treatments": treatments,
                "available": sum(1 for t in treatments if t["state"] == AVAILABLE), "safety_path": False}

    @app.get("/api/sim/faces/{face_id}/treatments/{treatment}")
    async def sim_treatment(face_id: str, treatment: str, request: Request):
        refuse_on_safety_path(request)
        if is_built_id(face_id):
            return await built_treatment(face_id, treatment, request)
        reg = ctx.registry()
        if is_real_id(reg, face_id):
            n, face, item, _ = await run_in_threadpool(real_available, request, reg, face_id, treatment)
            base = "/api/sim/faces/%s/treatments/%s" % (face["id"], item["treatment"])
            out = dict(item)
            # 링크는 그 얼굴에 있는 장면만. 원본 라벨 키는 실제 사진용, 예시 그림은 label.result 그대로
            out.update(face_id=face["id"], kind=REAL_KIND, number=n, name_key=REAL_NAME_KEY,
                       badge_key=REAL_BADGE_KEY, region_note_key="region.note",
                       views=_view_links(base, SIM_IMAGE_KINDS, registry.face_views(face)), view_keys=VIEW_KEYS,
                       label_keys=dict(REAL_LABEL_KEYS))
            return out
        face, item, _ = sim_available(face_id, treatment)
        base = "/api/sim/faces/%s/treatments/%s" % (face["id"], item["treatment"])
        out = dict(item)
        # 부위 설명 키는 region_note_key 만 보낸다 (윤곽선 설명 region_caption_key 는 뺐다, ADR 0014).
        # 그림 링크와 라벨 키는 원본, 예시 그림 두 가지만. 임시 예시 그림(placeholder)도 이 같은 길을 지난다.
        out.update(face_id=face["id"], region_note_key="region.note",
                   views=_view_links(base, SIM_IMAGE_KINDS), view_keys=VIEW_KEYS, label_keys=dict(SIM_LABEL_KEYS))
        return out

    @app.get("/api/sim/faces/{face_id}/treatments/{treatment}/{view}/{kind}")
    async def sim_image(face_id: str, treatment: str, view: str, kind: str, request: Request):
        refuse_on_safety_path(request)
        # 시뮬레이터 종류(원본, 예시 그림)가 아니면 404. outline 도 여기서 404 가 된다.
        if view not in VIEWS or kind not in SIM_IMAGE_KINDS:
            raise ApiError(404, "error.E_NOT_FOUND")
        if is_built_id(face_id):
            account_id, bf = built_face_or_404(request, face_id)
            q = await run_in_threadpool(built_queue, account_id)
            # ready 이고 파일이 있을 때만 (만드는 중, 확인 실패, 맞지 않음, 방법 없음은 모두 404)
            return _png_response(q.file_path(treatment, view, kind), bf["illustrations_dir"])
        reg = ctx.registry()
        if is_real_id(reg, face_id):
            _, face, _, rec = await run_in_threadpool(real_available, request, reg, face_id, treatment)
            # 얼굴에 없는 장면 (정면만 있는 얼굴의 측면) 은 404
            if view not in registry.face_views(face):
                raise ApiError(404, "error.E_NOT_FOUND")
            return _png_response(manifest.file_path(rec, IMAGE_FILE_KIND[kind], ctx.root, view), ctx.root)
        _, _, rec = sim_available(face_id, treatment)
        return _png_response(manifest.file_path(rec, IMAGE_FILE_KIND[kind], ctx.root, view), ctx.root)

    async def built_treatment(face_id, treatment, request):
        """만든 얼굴의 시술 상세. 열면 그 작업이 줄 맨 앞으로 간다 (bump).

        -> 목록 항목 + face_id, kind "built", name_key, region_note_key, view_keys, label_keys,
           views: ready 면 {장면: {"original": 주소, "illustration": 주소}} (ADR 0014), 아니면 None.
           (샘플 얼굴과 달리 준비 전 상태도 200 으로 준다: 만드는 중이면 wait_key 와 rough_time_key 로 기다림을 보인다.)
        없는 시술은 404 error.E_UNKNOWN_TREATMENT."""
        account_id, bf = built_face_or_404(request, face_id)
        items = await run_in_threadpool(built_items, account_id, treatment)
        item = next((t for t in items if t["treatment"] == treatment), None)
        if item is None:
            raise ApiError(404, "error.E_UNKNOWN_TREATMENT")
        base = "/api/sim/faces/%s/treatments/%s" % (bf["built_face_id"], item["treatment"])
        out = dict(item)
        out.update(face_id=bf["built_face_id"], kind=BUILT_KIND, name_key=BUILT_NAME_KEY, region_note_key="region.note",
                   view_keys=VIEW_KEYS, label_keys=dict(SIM_LABEL_KEYS),
                   views=_view_links(base, SIM_IMAGE_KINDS) if item["state"] == BUILT_READY else None)
        return out

    # ---------- 사진 확인 (업로드 자리, ADR 0017): 메모리에서만 검사, 저장/전송/기록 없음 ----------
    async def read_photo_body(request):
        """본문을 최대 PHOTO_MAX_BYTES 까지만 읽는다. 넘으면 다 읽기 전에 413."""
        declared = request.headers.get("content-length")
        if declared is not None:
            try:
                n = int(declared)
            except ValueError:
                raise ApiError(400, "error.E_BAD_REQUEST")
            # 적힌 길이가 이미 넘으면 본문을 한 바이트도 읽지 않고 거절한다
            if n > PHOTO_MAX_BYTES:
                raise ApiError(413, PHOTO_TOO_LARGE_KEY)
        buf = bytearray()
        async for chunk in request.stream():
            buf.extend(chunk)
            # 길이를 적지 않은(chunked) 본문도 한도를 넘는 순간 멈춘다
            if len(buf) > PHOTO_MAX_BYTES:
                buf.clear()
                raise ApiError(413, PHOTO_TOO_LARGE_KEY)
        return buf

    async def refuse_after_draining(request, exc):
        """거절하기 전에 본문을 (한도까지) 읽어 버린다. 다 읽지 않고 답하면 서버가 연결을 끊어서
        브라우저가 오류 응답 대신 네트워크 오류를 보기 때문이다. 읽은 조각은 바로 버린다."""
        seen = 0
        async for chunk in request.stream():
            seen += len(chunk)
            if seen > PHOTO_MAX_BYTES:
                break
        raise exc

    @app.post("/api/sim/photo-check")
    async def sim_photo_check(request: Request, view: str = ""):
        """사진 한 장이 그 장면에 알맞은지 본다 (ADR 0017 업로드 자리). 예시 그림은 만들지 않는다.

        요청: POST /api/sim/photo-check?view=front|profile, 본문 = PNG 또는 JPEG 파일 바이트 그대로 (10 MB 까지).
        -> 200 {"ok": bool, "reason_key": "upload.pass" | "upload.retake.<코드>", "minutes": 숫자 | None}
        오류: 401 로그인 없음 (LoginRequired), 403 안전 경로, 400 장면/형식/깨진 그림, 413 너무 큼,
        503 검출기를 쓸 수 없음. 그림은 파일, DB, 로그 어디에도 남기지 않고 어떤 API 로도 보내지 않는다.
        """
        try:
            refuse_on_safety_path(request)
            if view not in VIEWS:
                raise ApiError(400, "error.E_BAD_REQUEST")
        except ApiError as e:
            await refuse_after_draining(request, e)
        data = await read_photo_body(request)
        try:
            if not face_input.photo_magic_ok(data):
                raise ApiError(400, PHOTO_BAD_FORMAT_KEY)
            detector = ctx.photo_detector
            if detector is None:
                raise ApiError(503, PHOTO_UNAVAILABLE_KEY)
            settings = ctx.settings()
            try:
                # 무거운 일(그림 풀기, 검출기)은 스레드에서 한다
                code = await run_in_threadpool(face_input.check_photo_bytes, bytes(data), view, detector, settings)
            except face_input.PhotoFormatError:
                raise ApiError(400, PHOTO_BAD_FORMAT_KEY)
            except Exception:  # noqa: BLE001 (검출기 고장: 오류 글도 로그도 남기지 않는다)
                raise ApiError(503, PHOTO_UNAVAILABLE_KEY)
        finally:
            # 사진 바이트를 바로 버린다
            data.clear()
            del data
        if code == face_input.OK:
            return {"ok": True, "reason_key": PHOTO_PASS_KEY, "minutes": config.real_run_minutes(settings)}
        if code not in face_input.PHOTO_REASONS:
            raise ApiError(503, PHOTO_UNAVAILABLE_KEY)   # not_registered 같은 코드는 절대 밖으로 내보내지 않는다
        return {"ok": False, "reason_key": PHOTO_RETAKE_PREFIX + code, "minutes": config.real_run_minutes(settings)}

    # ---------- 주인 표시 페이지 경로 (/api/review/marking/*, 검토 모드만. 꺼져 있으면 404) ----------
    marking_routes.register(app, ctx)
    # ---------- 채팅 에이전트 경로 (가입, 로그인 ...) ----------
    agent_routes.register(app, ctx)
    # ---------- 얼굴 만들기 경로 (/api/builder/*) ----------
    builder_routes.register_builder(app, ctx)
    # ---------- 만든 얼굴의 예시 그림 줄 (T7): 고르면 시작, 지우기/바꾸기/안전 경로 전에 멈춤, 서버 시작에 이어서 ----------
    ctx.illustrations = builder_routes.IllustrationQueues(ctx, illustrations, illustration_spawn)
    builder_routes.attach_illustration_queues(ctx, ctx.illustrations)
    ctx.illustrations.resume_all()

    # ---------- 정적 파일 (폴더가 있을 때만) ----------
    from starlette.staticfiles import StaticFiles

    class AlwaysCheckStatic(StaticFiles):
        """정적 파일마다 "쓰기 전에 서버에 바뀌었는지 물어봐" (no-cache) 를 붙인다.
        이 헤더가 없으면 브라우저가 옛 페이지를 며칠씩 그대로 써서, 고친 화면이 안 보인다 (2026-11-18).
        바뀌지 않았으면 서버는 304 만 보내므로 느려지지 않는다."""

        def file_response(self, *args, **kwargs):
            response = super().file_response(*args, **kwargs)
            response.headers["Cache-Control"] = "no-cache"
            return response

    vdir = Path(viewer_dir) if viewer_dir is not None else paths.SIM_DIR / "viewer"
    adir = Path(app_dir) if app_dir is not None else paths.REPO_ROOT / "web" / "dist"
    if vdir.is_dir():
        app.mount("/review", AlwaysCheckStatic(directory=str(vdir), html=True), name="review")
    if adir.is_dir():
        app.mount("/app", AlwaysCheckStatic(directory=str(adir), html=True), name="app")

    # 로그인 검사 (Host 검사 안쪽). add_middleware 는 나중에 더한 것이 바깥이 된다
    app.add_middleware(LoginRequired, ctx=ctx)
    # Host 검사는 가장 바깥에 둔다 (모든 경로 앞)
    app.add_middleware(LocalHostOnly)
    return app


def make_server(app, port=DEFAULT_PORT, log_level="warning"):
    """uvicorn 서버 객체. 주소는 언제나 127.0.0.1 (바꿀 수 없다). port=0 이면 빈 포트."""
    import uvicorn
    cfg = uvicorn.Config(app, host=BIND_HOST, port=int(port), log_level=log_level, access_log=False,
                         proxy_headers=False, server_header=False)
    return uvicorn.Server(cfg)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Local simulator backend (127.0.0.1 only).")
    ap.add_argument("--data-root", default=None, help="data root (default sim/data)")
    ap.add_argument("--review", action="store_true", help="turn on review mode (blind rating per round, tuning results, summary)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--config-dir", default=None, help="config folder (default: <data-root>/config if present, else sim/)")
    ap.add_argument("--registry", default=None,
                    help="face registry (default: <data-root>/face_registry.json if present, else sim/face_registry.json)")
    args = ap.parse_args(argv)
    app = create_app(args.data_root, args.review, config_dir=args.config_dir, registry_path=args.registry)
    ctx = app.state.ctx
    print("backend on http://%s:%d  review=%s  data=%s  ratings=%s" % (
        BIND_HOST, args.port, ctx.review_mode, ctx.root, ctx.ratings_path), flush=True)
    make_server(app, args.port, log_level="info").run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

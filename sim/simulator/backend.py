"""로컬 백엔드 (seam B): FastAPI + uvicorn, 127.0.0.1 에서만 듣는다.

실행: cd sim && ../.venv/bin/python -m simulator.backend --data-root DIR [--review] [--port N]
- 주소는 언제나 127.0.0.1 이다 (--host 옵션은 일부러 없다).
- Host 헤더가 localhost 나 127.0.0.1 (포트는 있어도 됨)이 아니면 403 으로 거절한다.
- 밖으로 나가는 네트워크 호출은 하지 않는다 (HTTP 클라이언트 라이브러리를 import 하지 않는다).
- 이미지는 기록(manifest)이나 등록부의 id 로만 찾는다. 클라이언트가 준 경로로 파일을 읽지 않는다.

모드:
- 검토 모드(--review): 가려진 평가 항목, 평가 저장, 연습 항목, 요약 경로가 켜진다. 꺼져 있으면 404.
- 시뮬레이터 경로와 문자열 경로는 언제나 켜져 있다. 시뮬레이터 응답에는 방법 id, 방법 이름,
  방법 이름 키가 절대 들어가지 않는다. 평가에서 "예"를 받은 그림만 보여 준다.

경로 정하기 (create_app):
- data_root: 데이터 루트 (기본 sim/data).
- config_dir: 설정 폴더. 주지 않았는데 <data_root>/config/cells.json 이 있으면 그 폴더 (가상 데이터 루트 모양),
  아니면 sim/.
- registry_path: 주지 않았는데 <data_root>/face_registry.json 이 있으면 그 파일, 아니면 sim/face_registry.json.
- ratings_path: 저장과 요약이 같은 파일 하나를 쓴다. 주지 않으면 데이터 루트가 기본(sim/data)일 때
  sim/results/ratings.json, 다른 데이터 루트면 paths.ratings_path(data_root) = <data_root>/ratings.json.

응답의 문장은 모두 strings.json 의 키다. 오류 응답은 {"error": "<error.* 키>"}.
"""
import argparse
import io
import json
import random
import re
import sys
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image

from simulator import cells as cells_mod
from simulator import config, face_input, fit, labels, manifest, paths, ratings, registry, summary

DEFAULT_PORT = 8765
BIND_HOST = "127.0.0.1"
# 허용하는 Host 헤더: localhost 또는 127.0.0.1, 뒤에 :포트 는 있어도 된다
_HOST_RE = re.compile(r"^(localhost|127\.0\.0\.1)(:\d{1,5})?$")
IMAGE_KINDS = ("original", "overlay", "illustration")
REVIEW_IMAGE_KINDS = ("original", "illustration", "overlay")
# 상태 (시뮬레이터 탭)
AVAILABLE = "available"
DOES_NOT_FIT = "does_not_fit"
NO_EXAMPLE = "no_example"
NO_EXAMPLE_REASON_KEY = "fit.reason.no_example"
MAX_BODY_BYTES = 64 * 1024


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


class Context:
    """한 앱이 쓰는 경로와 작은 캐시. 설정과 기록은 요청마다 새로 읽는다 (언제나 최신 파일)."""

    def __init__(self, data_root, review_mode, config_dir, cells_path, registry_path, ratings_path,
                 strings_path):
        self.root = Path(paths.data_root(data_root))
        self.review_mode = bool(review_mode)
        self.config_dir = config_dir
        self.cells_path = cells_path
        self.registry_path = registry_path
        self.ratings_path = ratings_path
        self.strings_path = strings_path
        self._font = None
        self._thumbs = {}

    # ---- 읽기 (모두 파일에서 새로) ----
    def vcs(self):
        return config.load_visible_changes(config.config_path("visible_changes", self.config_dir))

    def methods(self, vcs):
        return config.load_methods(config.config_path("methods", self.config_dir), vcs)

    def cells(self, vcs, methods):
        return cells_mod.load_cells(cells_mod.cells_path(self.cells_path, self.config_dir), vcs, methods)

    def registry(self):
        return registry.load_registry(self.registry_path)

    def manifest(self):
        return manifest.load(self.root)

    def ratings(self):
        return ratings.load(path=self.ratings_path, config_dir=self.config_dir)

    def strings(self):
        return config.load_strings(self.strings_path)

    def summary(self, reg):
        # 요약 화면에는 한 번도 고정된 적 없는 셀(버린 B2, 탈락한 셀)을 넣지 않는다 (2026-11-18)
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


def _blind_records(mdoc, all_cells):
    """가려진 평가 대상: 평가용 + 성공 + 현재 셀 버전 기록 (manifest 순서). 실패와 연습 기록은 빠진다."""
    ok_ids = ratings.rateable_ids(mdoc)
    cur = _current_versions(all_cells)
    return [r for r in mdoc["records"]
            if r["id"] in ok_ids and (r.get("cell"), r.get("cell_version")) in cur]


def _shuffled(records, seed):
    """저장된 섞기 시드로 순서를 섞는다 (같은 시드 -> 언제나 같은 순서)."""
    out = list(records)
    random.Random(seed).shuffle(out)
    return out


def _all_files_exist(rec, root):
    for k in IMAGE_KINDS:
        p = manifest.file_path(rec, k, root)
        if p is None or not p.is_file():
            return False
    return True


def _treatment_info(vc):
    """시뮬레이터 응답에 넣는 시술 정보: 키만 (방법 정보 없음)."""
    return {"treatment": vc["treatment"], "treatment_key": vc.get("treatment_key"),
            "change_key": vc.get("name_key"), "desc_key": vc.get("desc_key"),
            "region_key": vc.get("region_key"), "trial": bool(vc.get("trial"))}


def face_treatments(face, vcs, summ, mdoc, root):
    """얼굴 하나의 시술 목록 (선택된 방법이 있는 시술만).

    상태:
    - does_not_fit: 확인된 특징이 막는다 (reason_key = 그 변화의 fit.reason.<trait>.<value>)
    - no_example : 특징이 확인 전 (reason_key = fit.reason.unconfirmed),
                   또는 맞지만 선택된 셀에 이 얼굴의 "예" 그림이 없다 (reason_key = fit.reason.no_example)
    - available  : 맞고, 선택된 셀(현재 버전)에 이 얼굴의 "예" 평가 그림이 있다
    -> [(항목 dict, "예" 기록 또는 None), ...]  (visible_changes.json 순서)
    """
    rows = {(r["cell"], r["version"]): r for r in summ["cells"]}
    out, seen = [], set()
    for vc_id, v in summ["visible_changes"].items():
        chosen = v["chosen"]
        vc = vcs.get(vc_id)
        if chosen is None or vc is None or vc["treatment"] in seen:
            continue   # 통과한 셀이 없는 시술은 목록에 넣지 않는다
        seen.add(vc["treatment"])
        f = fit.fit_one(face, vc_id, vc)
        rec = None
        if f["state"] == fit.DOES_NOT_FIT:
            state, reason = DOES_NOT_FIT, f["reason_key"]
        elif f["state"] == fit.UNCONFIRMED:
            state, reason = NO_EXAMPLE, fit.UNCONFIRMED_REASON_KEY
        else:
            # 요약의 얼굴 상태가 "yes" 인 그림만 (no, not_sure, 평가 전, 실패는 절대 아님)
            row = rows.get((chosen["cell"], chosen["version"])) or {"faces": []}
            rid = next((x["illustration_id"] for x in row["faces"]
                        if x["face_id"] == face["id"] and x["status"] == summary.F_YES), None)
            cand = manifest.get(mdoc, rid) if rid else None
            if (cand is not None and cand.get("kind") == "rated" and cand.get("status") == manifest.OK
                    and _all_files_exist(cand, root)):
                state, reason, rec = AVAILABLE, None, cand
            else:
                state, reason = NO_EXAMPLE, NO_EXAMPLE_REASON_KEY
        item = _treatment_info(vc)
        item.update(state=state, state_key="state." + state, reason_key=reason)
        out.append((item, rec))
    return out


def _labelled_thumb(ctx, face_id):
    """얼굴 입력 이미지에 label.original 띠를 붙인 PNG 바이트 (파일 시각으로 캐시)."""
    img_p = paths.face_input_dir(face_id, ctx.root) / face_input.IMAGE_FILE
    key = (face_id, img_p.stat().st_mtime_ns)
    if key not in ctx._thumbs:
        fi = face_input.load_face_input(face_id, ctx.root)
        labelled, _ = labels.add_label(fi["image"], "original", ctx.strings(), font=ctx.font())
        buf = io.BytesIO()
        Image.fromarray(labelled).save(buf, format="PNG", compress_level=1)
        ctx._thumbs[key] = buf.getvalue()
    return ctx._thumbs[key]


# ---------------- 앱 ----------------

def create_app(data_root=None, review_mode=False, *, config_dir=None, cells_path=None, registry_path=None,
               ratings_path=None, strings_path=None, viewer_dir=None, app_dir=None):
    """FastAPI 앱을 만든다. 경로 규칙은 모듈 설명과 resolve_paths 를 본다.

    viewer_dir / app_dir: 정적 폴더 (기본 sim/viewer/ -> /review/, web/dist/ -> /app/). 앱을 만들 때
    그 폴더가 있을 때만 붙인다.
    """
    rp = resolve_paths(data_root, config_dir, cells_path, registry_path, ratings_path)
    ctx = Context(rp["data_root"], review_mode, rp["config_dir"], rp["cells_path"], rp["registry_path"],
                  rp["ratings_path"], strings_path)
    app = FastAPI(title="simulator local backend", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ctx = ctx

    @app.exception_handler(ApiError)
    async def _api_error(request, exc):
        return JSONResponse(dict(exc.extra, error=exc.error_key), status_code=exc.status)

    @app.exception_handler(config.ConfigError)
    async def _config_error(request, exc):
        return JSONResponse({"error": "error.E_CONFIG"}, status_code=500)

    @app.exception_handler(ratings.RatingsFileError)
    async def _ratings_file_error(request, exc):
        return JSONResponse({"error": "error.E_CONFIG"}, status_code=500)

    def need_review():
        # 검토 모드가 아니면 검토/연습 경로는 없는 것과 같다 (404)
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
    def blind_list():
        vcs = ctx.vcs()
        all_cells = ctx.cells(vcs, ctx.methods(vcs))
        mdoc = ctx.manifest()
        rdoc = ctx.ratings()
        recs = _shuffled(_blind_records(mdoc, all_cells), rdoc["shuffle_seed"])
        return vcs, recs, rdoc

    @app.get("/api/review/items")
    async def review_items():
        need_review()
        vcs, recs, rdoc = blind_list()
        items = []
        for r in recs:
            e = rdoc["entries"].get(r["id"])
            # 방법, 시드, 셀, 버전, 파일 이름은 넣지 않는다 (가려진 평가)
            items.append({
                "id": r["id"],
                "change_key": (vcs.get(r["visible_change"]) or {}).get("name_key"),
                "images": {k: "/api/review/images/%s/%s" % (r["id"], k) for k in ("original", "illustration")},
                "answer": e["answer"] if e else None,
                "note": e["note"] if e else "",
                "changes": e["changes"] if e else 0,
            })
        done = sum(1 for i in items if i["answer"] is not None)
        return {"question_key": ratings.QUESTION_KEY, "hint_key": "rating.hint", "total": len(items),
                "done": done, "items": items}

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
        rid, answer, note = body.get("id"), body.get("answer"), body.get("note")
        # 짝이 없는 대리 문자(lone surrogate)는 파일에 쓸 수 없다 -> 저장 전에 400
        for v in (rid, note):
            if isinstance(v, str):
                try:
                    v.encode("utf-8")
                except UnicodeEncodeError:
                    raise ApiError(400, "error.E_BAD_REQUEST")
        vcs = ctx.vcs()
        valid = {r["id"] for r in _blind_records(ctx.manifest(), ctx.cells(vcs, ctx.methods(vcs)))}
        try:
            entry = ratings.save_rating(rid, answer, note, path=ctx.ratings_path, valid_ids=valid,
                                        config_dir=ctx.config_dir)
        except ratings.RatingsFileError:
            raise
        except ratings.RatingError as e:
            raise ApiError(400, e.error_key)
        return {"id": rid, "entry": entry}

    @app.get("/api/review/practice")
    async def review_practice():
        need_review()
        vcs = ctx.vcs()
        methods = ctx.methods(vcs)
        cur = _current_versions(ctx.cells(vcs, methods))
        strings_ko = ctx.strings().get("ko", {})
        items = []
        for r in ctx.manifest()["records"]:
            if r.get("kind") != "practice":
                continue
            ok = r.get("status") == manifest.OK
            reason_key = ("reason." + r["reason"]) if r.get("reason") else None
            if reason_key is not None and reason_key not in strings_ko:
                reason_key = "reason.error"
            items.append({
                "id": r["id"], "face_id": r["face_id"], "visible_change": r["visible_change"],
                "change_key": (vcs.get(r["visible_change"]) or {}).get("name_key"),
                "method": r["method"], "method_name_key": (methods.get(r["method"]) or {}).get("name_key"),
                "edit_prompt": r.get("edit_prompt"), "cell": r.get("cell"), "version": r.get("cell_version"),
                "current": (r.get("cell"), r.get("cell_version")) in cur,
                "status": r.get("status"), "status_key": "status." + str(r.get("status")),
                "reason": r.get("reason"), "reason_key": reason_key, "gen_seconds": r.get("gen_seconds"),
                "images": ({k: "/api/review/images/%s/%s" % (r["id"], k) for k in REVIEW_IMAGE_KINDS}
                           if ok else None),
            })
        return {"items": items, "total": len(items)}

    @app.get("/api/review/summary")
    async def review_summary():
        need_review()
        return ctx.summary(ctx.registry())

    @app.get("/api/review/images/{illustration_id}/{kind}")
    async def review_image(illustration_id: str, kind: str):
        need_review()
        if kind not in REVIEW_IMAGE_KINDS:
            raise ApiError(404, "error.E_NOT_FOUND")
        vcs = ctx.vcs()
        mdoc = ctx.manifest()
        # id 는 기록에서만 찾는다: 가려진 평가 대상 또는 성공한 연습 기록
        allowed = {r["id"]: r for r in _blind_records(mdoc, ctx.cells(vcs, ctx.methods(vcs)))}
        for r in mdoc["records"]:
            if r.get("kind") == "practice" and r.get("status") == manifest.OK:
                allowed[r["id"]] = r
        rec = allowed.get(illustration_id)
        if rec is None:
            raise ApiError(404, "error.E_UNKNOWN_ILLUSTRATION")
        return _png_response(manifest.file_path(rec, kind, ctx.root), ctx.root)

    # ---------- 시뮬레이터 경로 (언제나 켜짐, 방법 정보 없음) ----------
    def sim_faces(reg):
        """보여 줄 샘플 얼굴: 승인된 평가용 얼굴 중 얼굴 입력이 있는 것 (연습 얼굴은 절대 아님)."""
        return [f for f in registry.approved_rated_faces(reg) if face_input.face_input_exists(f["id"], ctx.root)]

    def sim_face(reg, face_id):
        for f in sim_faces(reg):
            if f["id"] == face_id:
                return f
        raise ApiError(404, "error.E_UNKNOWN_FACE")

    def sim_state(face_id):
        reg = ctx.registry()
        face = sim_face(reg, face_id)
        vcs = ctx.vcs()
        return face, face_treatments(face, vcs, ctx.summary(reg), ctx.manifest(), ctx.root)

    def sim_available(face_id, treatment):
        face, items = sim_state(face_id)
        for item, rec in items:
            if item["treatment"] == treatment:
                if rec is None:
                    raise ApiError(404, "error.E_UNKNOWN_TREATMENT", state=item["state"],
                                   reason_key=item["reason_key"])
                return face, item, rec
        raise ApiError(404, "error.E_UNKNOWN_TREATMENT")

    @app.get("/api/sim/faces")
    async def sim_face_list():
        faces = sim_faces(ctx.registry())
        return {"count": len(faces),
                "faces": [{"face_id": f["id"], "number": i + 1, "thumb": "/api/sim/faces/%s/thumb" % f["id"]}
                          for i, f in enumerate(faces)]}

    @app.get("/api/sim/faces/{face_id}/thumb")
    async def sim_thumb(face_id: str):
        sim_face(ctx.registry(), face_id)
        return Response(content=_labelled_thumb(ctx, face_id), media_type="image/png",
                        headers={"Cache-Control": "no-store"})

    @app.get("/api/sim/faces/{face_id}")
    async def sim_face_treatments(face_id: str):
        face, items = sim_state(face_id)
        treatments = [item for item, _ in items]
        return {"face_id": face["id"], "treatments": treatments,
                "available": sum(1 for t in treatments if t["state"] == AVAILABLE)}

    @app.get("/api/sim/faces/{face_id}/treatments/{treatment}")
    async def sim_treatment(face_id: str, treatment: str):
        face, item, _ = sim_available(face_id, treatment)
        base = "/api/sim/faces/%s/treatments/%s/" % (face["id"], item["treatment"])
        out = dict(item)
        out.update(face_id=face["id"], region_caption_key="region.caption", region_note_key="region.note",
                   images={k: base + k for k in IMAGE_KINDS},
                   label_keys={"original": "label.original", "overlay": "label.overlay",
                               "illustration": "label.result"})
        return out

    @app.get("/api/sim/faces/{face_id}/treatments/{treatment}/{kind}")
    async def sim_image(face_id: str, treatment: str, kind: str):
        if kind not in IMAGE_KINDS:
            raise ApiError(404, "error.E_NOT_FOUND")
        _, _, rec = sim_available(face_id, treatment)
        return _png_response(manifest.file_path(rec, kind, ctx.root), ctx.root)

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
    ap.add_argument("--review", action="store_true", help="turn on review mode (blind rating, practice, summary)")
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

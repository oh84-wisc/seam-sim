"""주인 표시 페이지의 경로 (얼굴 만들기 T11, 이야기 56-58, AC-24 표시 절반).

검토 모드(--review)에서만 켜진다. 꺼져 있으면 모든 경로가 404 error.E_REVIEW_MODE_OFF (다른 검토 경로와 같다).
주소는 /api/review/marking/ 아래라서 다른 검토 경로처럼 로그인 없이 부른다 (주인 혼자 쓰는 로컬 서버).
평가 실행 폴더는 <데이터 루트>/builder/eval/<run id>/ (builder.eval). 주인의 답은 그 안의 marking/marks.json.

가리기 규칙 (판정 에이전트의 답이 주인의 답을 끌고 가지 않게):
- 후보 목록: 표시하지 않은 후보에는 판정(judge)이 없다. 표시를 저장한 후보에만 judge 가 들어간다.
- 예시 그림 목록: 저장된 시드로 섞은 순서. 방법, 셀, 빌드 폴더, 자동 확인 결과는 넣지 않는다.
  평가를 저장한 항목에만 자동 확인 결과(judge)가 들어간다.
- 후보 그림은 띠 없는 원본이라 보낼 때 label.original 띠를 붙인다. 예시 그림 파일은 이미 띠가 있다.

경로:
  GET  /api/review/marking/runs
       -> {"runs": [{run_id, mode, fictional, started_at, finished_at, candidates, candidates_marked,
                     illustrations, illustrations_rated, agreement}]}   (새 실행이 먼저)
  GET  /api/review/marking/runs/<run>/candidates
       -> {run_id, fictional, question_key, hint_key, label_key, total, done, items: [후보]}
          후보 = {id, index, candidate, picks: [{trait, value, trait_key, value_key}],
                  views: {front: 주소, profile: 주소}, marks: null | {특징: yes|no}, changes,
                  judge: null | {특징: {front, profile, visible}}}      (judge 는 표시한 후보에만)
  POST /api/review/marking/runs/<run>/candidates  {id, marks: {특징: yes|no}}  (고른 값 전부)
       -> {id, entry, item (judge 포함), agreement}
  GET  /api/review/marking/runs/<run>/candidates/<id>/<view>   -> 띠를 붙인 PNG
  GET  /api/review/marking/runs/<run>/illustrations
       -> {run_id, fictional, question_key, hint_key, total, done, items: [항목]}   (저장된 시드로 섞은 순서)
          항목 = {id, change_key, desc_key, views: {장면: {original: 주소, illustration: 주소}},
                  answer, note, changes, judge: null | {passed, attempts}}  (judge 는 평가한 항목에만)
  POST /api/review/marking/runs/<run>/illustrations  {id, answer yes|no|not_sure, note?}
       -> {id, entry, judge, agreement}
  GET  /api/review/marking/runs/<run>/illustrations/<id>/<view>/<kind>   kind = original | illustration
오류: 404 error.E_REVIEW_MODE_OFF / error.E_NOT_FOUND, 400 error.E_BAD_REQUEST / error.E_BAD_ANSWER,
      500 error.E_CONFIG (marks.json 모양이 틀림).
"""
import io
import json
import re
from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from PIL import Image
from starlette.concurrency import run_in_threadpool

from builder import eval as E
from simulator import labels, ratings

PREFIX = "/api/review/marking"
VIEWS = ("front", "profile")
KINDS = ("original", "illustration")
RUN_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,80}")
ITEM_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,120}")
MAX_BODY_BYTES = 64 * 1024
TRAIT_QUESTION_KEY = "view.marking_trait_question"
TRAIT_HINT_KEY = "view.marking_trait_hint"
HINT_KEY = "rating.hint_views"
CANDIDATE_LABEL_KEY = "label.original"


class MarkingRefused(Exception):
    """표시 경로의 오류 응답: HTTP 상태 + strings.json 의 오류 키."""

    def __init__(self, status, error_key):
        super().__init__(error_key)
        self.status, self.error_key = status, error_key


def _labelled_candidate(path, ctx):
    """후보 원본(띠 없음) PNG 에 AI 생성 라벨 띠(label.original)를 붙인 PNG 바이트 (T6 API 와 같은 방법)."""
    with Image.open(path) as im:
        rgb = im.convert("RGB")
    out, _ = labels.add_label(rgb, "original", ctx.strings(), font=ctx.font())
    buf = io.BytesIO()
    Image.fromarray(out).save(buf, format="PNG", compress_level=1)
    return buf.getvalue()


def _png(body=None, path=None):
    headers = {"Cache-Control": "no-store"}
    if path is not None:
        body = Path(path).read_bytes()
    return Response(content=body, media_type="image/png", headers=headers)


def register(app, ctx):
    """표시 경로를 앱에 붙인다 (backend.create_app 이 부른다). 검토 모드 검사는 요청마다 한다."""

    @app.exception_handler(MarkingRefused)
    async def _refused(request, exc):
        return JSONResponse({"error": exc.error_key}, status_code=exc.status)

    @app.exception_handler(E.EvalError)
    async def _bad_marks(request, exc):
        # marks.json 이나 실행 폴더 모양이 틀림 (손으로 고쳤을 때): 파일은 그대로 두고 알린다
        return JSONResponse({"error": "error.E_CONFIG"}, status_code=500)

    def need_review():
        # 검토 모드가 아니면 표시 경로는 없는 것과 같다 (다른 검토 경로처럼 404)
        if not ctx.review_mode:
            raise MarkingRefused(404, "error.E_REVIEW_MODE_OFF")

    def run_dir_of(run_id):
        """주소의 run id -> 평가 실행 폴더. 모양이 틀리거나 run.json 이 없으면 404 (주소로 다른 폴더를 못 연다)."""
        if not RUN_ID_RE.fullmatch(run_id or ""):
            raise MarkingRefused(404, "error.E_NOT_FOUND")
        base = E.eval_root(ctx.root).resolve()
        d = (base / run_id).resolve()
        if d.parent != base or not (d / "run.json").is_file():
            raise MarkingRefused(404, "error.E_NOT_FOUND")
        return d

    async def read_body(request):
        raw = await request.body()
        if len(raw) > MAX_BODY_BYTES:
            raise MarkingRefused(400, "error.E_BAD_REQUEST")
        try:
            body = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise MarkingRefused(400, "error.E_BAD_REQUEST")
        if not isinstance(body, dict):
            raise MarkingRefused(400, "error.E_BAD_REQUEST")
        return body

    def run_info(d):
        try:
            return json.loads((d / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def agreement_of(d):
        try:
            r = json.loads((d / "report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return r.get("judge_owner_agreement")

    # ---------- 실행 목록 ----------
    def list_runs():
        base = E.eval_root(ctx.root)
        out = []
        if base.is_dir():
            for d in sorted((p for p in base.iterdir() if (p / "run.json").is_file()), reverse=True):
                if not RUN_ID_RE.fullmatch(d.name):
                    continue
                info = run_info(d)
                marks = E.load_marks(d)
                cands = E.marking_candidates(d)
                ills = E.marking_illustrations(d)
                out.append({"run_id": d.name, "mode": info.get("mode"), "fictional": info.get("fictional"),
                            "started_at": info.get("started_at"), "finished_at": info.get("finished_at"),
                            "candidates": len(cands),
                            "candidates_marked": sum(1 for c in cands if c["id"] in marks["traits"]),
                            "illustrations": len(ills),
                            "illustrations_rated": sum(1 for i in ills if i["id"] in marks["illustrations"]),
                            "agreement": agreement_of(d)})
        return {"runs": out}

    @app.get(PREFIX + "/runs")
    async def marking_runs():
        need_review()
        return await run_in_threadpool(list_runs)

    # ---------- 후보 (특징 표시) ----------
    def candidate_out(run_id, c, entry):
        """밖으로 보내는 후보 하나. 표시하지 않았으면 judge 는 None (가리기)."""
        base = "%s/runs/%s/candidates/%s" % (PREFIX, run_id, c["id"])
        return {"id": c["id"], "index": c["index"], "candidate": c["candidate"], "picks": c["picks"],
                "views": {v: "%s/%s" % (base, v) for v in VIEWS},
                "marks": entry["marks"] if entry else None,
                "changes": entry["changes"] if entry else 0,
                "judge": c["judge"] if entry else None}

    def list_candidates(run_id):
        d = run_dir_of(run_id)
        marks = E.load_marks(d)
        items = [candidate_out(run_id, c, marks["traits"].get(c["id"])) for c in E.marking_candidates(d)]
        return {"run_id": run_id, "fictional": run_info(d).get("fictional"),
                "question_key": TRAIT_QUESTION_KEY, "hint_key": TRAIT_HINT_KEY, "label_key": CANDIDATE_LABEL_KEY,
                "total": len(items), "done": sum(1 for i in items if i["marks"] is not None), "items": items}

    @app.get(PREFIX + "/runs/{run_id}/candidates")
    async def marking_candidates(run_id: str):
        need_review()
        return await run_in_threadpool(list_candidates, run_id)

    @app.post(PREFIX + "/runs/{run_id}/candidates")
    async def save_candidate(run_id: str, request: Request):
        need_review()
        d = run_dir_of(run_id)
        body = await read_body(request)
        cid, marks = body.get("id"), body.get("marks")
        if not isinstance(cid, str) or not ITEM_ID_RE.fullmatch(cid):
            raise MarkingRefused(400, "error.E_BAD_REQUEST")

        def save():
            try:
                entry = E.save_trait_marks(d, cid, marks)
            except KeyError:
                raise MarkingRefused(404, "error.E_NOT_FOUND")
            except ValueError:
                raise MarkingRefused(400, "error.E_BAD_REQUEST")
            c = {x["id"]: x for x in E.marking_candidates(d)}[cid]
            # 저장한 뒤에만 판정 에이전트의 답을 돌려준다
            return {"id": cid, "entry": entry, "item": candidate_out(run_id, c, entry), "agreement": agreement_of(d)}
        return await run_in_threadpool(save)

    @app.get(PREFIX + "/runs/{run_id}/candidates/{cid}/{view}")
    async def candidate_image(run_id: str, cid: str, view: str):
        need_review()
        d = run_dir_of(run_id)
        if view not in VIEWS or not ITEM_ID_RE.fullmatch(cid):
            raise MarkingRefused(404, "error.E_NOT_FOUND")

        def image():
            c = {x["id"]: x for x in E.marking_candidates(d)}.get(cid)
            if c is None or c["images"].get(view) is None:
                raise MarkingRefused(404, "error.E_NOT_FOUND")
            return _labelled_candidate(c["images"][view], ctx)
        return _png(await run_in_threadpool(image))

    # ---------- 예시 그림 (가려진 평가) ----------
    def illustration_out(run_id, i, entry, vcs):
        """밖으로 보내는 예시 그림 하나: 보이는 변화 이름만. 방법, 빌드, 자동 확인 결과는 평가 전에는 없다."""
        vc = vcs.get(i["visible_change"]) or {}
        base = "%s/runs/%s/illustrations/%s" % (PREFIX, run_id, i["id"])
        return {"id": i["id"], "change_key": vc.get("name_key"), "desc_key": vc.get("desc_key"),
                "views": {v: {k: "%s/%s/%s" % (base, v, k) for k in KINDS} for v in VIEWS if v in i["images"]},
                "answer": entry["answer"] if entry else None,
                "note": entry["note"] if entry else "",
                "changes": entry["changes"] if entry else 0,
                "judge": ({"passed": i["judge"]["passed"], "attempts": i["judge"]["attempts"]} if entry else None)}

    def list_illustrations(run_id):
        d = run_dir_of(run_id)
        items = E.shuffled_illustrations(d)   # 저장된 시드로 섞는다 (처음이면 시드를 만들어 적는다)
        marks = E.load_marks(d)
        vcs = ctx.vcs()
        out = [illustration_out(run_id, i, marks["illustrations"].get(i["id"]), vcs) for i in items]
        return {"run_id": run_id, "fictional": run_info(d).get("fictional"),
                "question_key": ratings.QUESTION_KEY, "hint_key": HINT_KEY,
                "total": len(out), "done": sum(1 for i in out if i["answer"] is not None), "items": out}

    @app.get(PREFIX + "/runs/{run_id}/illustrations")
    async def marking_illustrations(run_id: str):
        need_review()
        return await run_in_threadpool(list_illustrations, run_id)

    @app.post(PREFIX + "/runs/{run_id}/illustrations")
    async def save_illustration(run_id: str, request: Request):
        need_review()
        d = run_dir_of(run_id)
        body = await read_body(request)
        iid, answer, note = body.get("id"), body.get("answer"), body.get("note", "")
        if not isinstance(iid, str) or not ITEM_ID_RE.fullmatch(iid):
            raise MarkingRefused(400, "error.E_BAD_REQUEST")
        if answer not in E.RATING_ANSWERS:
            raise MarkingRefused(400, "error.E_BAD_ANSWER")
        if isinstance(note, str):
            try:
                note.encode("utf-8")   # 짝이 없는 대리 문자는 파일에 쓸 수 없다
            except UnicodeEncodeError:
                raise MarkingRefused(400, "error.E_BAD_REQUEST")

        def save():
            try:
                entry = E.save_illustration_rating(d, iid, answer, note)
            except KeyError:
                raise MarkingRefused(404, "error.E_NOT_FOUND")
            except ValueError:
                raise MarkingRefused(400, "error.E_BAD_REQUEST")
            i = {x["id"]: x for x in E.marking_illustrations(d)}[iid]
            # 평가를 저장한 뒤에만 자동 확인 결과를 돌려준다
            return {"id": iid, "entry": entry,
                    "judge": {"passed": i["judge"]["passed"], "attempts": i["judge"]["attempts"]},
                    "agreement": agreement_of(d)}
        return await run_in_threadpool(save)

    @app.get(PREFIX + "/runs/{run_id}/illustrations/{iid}/{view}/{kind}")
    async def illustration_image(run_id: str, iid: str, view: str, kind: str):
        need_review()
        d = run_dir_of(run_id)
        if view not in VIEWS or kind not in KINDS or not ITEM_ID_RE.fullmatch(iid):
            raise MarkingRefused(404, "error.E_NOT_FOUND")

        def find():
            i = {x["id"]: x for x in E.marking_illustrations(d)}.get(iid)
            p = None if i is None else (i["images"].get(view) or {}).get(kind)
            if p is None:
                raise MarkingRefused(404, "error.E_NOT_FOUND")
            return p   # 예시 그림 파일은 이미 라벨 띠가 붙어 있다 (T5)
        return _png(path=await run_in_threadpool(find))

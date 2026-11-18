"""러너: 연습 실행(practice)과 일괄 실행(batch)으로 예시 그림을 만든다.

일괄 실행 (run_batch):
- 짝(pair) = 승인된 평가용(rated) 얼굴 x 고정된(frozen) 셀의 현재 버전. 아래를 모두 만족하는 짝만 만든다:
  맞음(fit)이 fits, 얼굴 입력이 있음, 부위 면적이 범위 안, 방법의 run_locally 가 false 가 아님.
  연습 얼굴은 절대 쓰지 않는다.
- 셀을 직접 고르면(cell_ids) 그중 고정 전 셀이 하나라도 있을 때 아무것도 만들지 않고 UnfrozenCellError
  (오류 키 error.E_UNFROZEN_CELL). 고르지 않으면 고정된 현재 버전만 돌리고, 고정 전 셀은 summary 의
  skipped 에 "unfrozen" 으로 적는다.
- 이미 ok 기록이 있는 짝은 건너뛴다 (멈춘 일괄 실행을 이어 하기, skipped "done").
- failed / drift 기록이 있는 짝도 건너뛴다 (skipped "failed_drift"): 드리프트 재시도는 딱 한 번뿐이고,
  다시 만들면 여러 장 중 고르기가 된다 (ADR-0001). 실패는 그대로 보이고 요약에서 "예 아님"으로 센다.
  failed / not_supported 도 건너뛴다 (skipped "not_supported", 다시 해도 같다).
- failed / error 기록(멈춤, worker 종료, 시간 초과, swap 높음, 시작 실패, 합성/저장 오류)만 다시 만들고
  그 기록 자리를 바꾼다 (짝 하나에 기록 하나). 다시 한 짝 수는 summary["retried_failed"].

연습 실행 (run_practice): 같은 길을 연습 얼굴 하나로만 간다. 고정 전 셀도 되고, 기록은 kind "practice".
연습은 프롬프트를 고르는 일이라 맞음(fit)은 보지 않고, 매번 새로 만들어 그 짝의 옛 연습 기록을 바꾼다
(고정 전 프롬프트는 같은 버전에서 고쳐지므로).

짝 하나의 순서:
  얼굴 입력(이미지 + 랜드마크)을 방법의 작업 크기로 줄임 -> generate -> 원래 크기(1024)로 되돌림
  -> 원본 위에 부위 안에서만 합성 (native mask 모델도 합성한다) -> 드리프트 검사
  -> ok 면 라벨 붙은 예시 그림, 라벨 붙은 원본, 윤곽선 원본을 데이터 루트 아래에 저장.
- 시드: 시드를 쓰는 방법은 simulator_config.json 의 base_seed 로 시작한다 (모든 짝이 같은 시작 시드).
  드리프트면 딱 한 번 base_seed + 1 로 다시 한다. 그래도 드리프트면 failed / drift, 이미지는 남기지 않는다.
  시드를 안 쓰는 방법(A)은 다시 하지 않고, 시드는 None 으로 적는다.
- 예외, worker 종료, 시간 초과는 failed / error 가 되고 다음 짝으로 간다.
- 방법별로 묶어서 돌린다. 방법마다 준비(prepare / worker 시작)는 한 번.
  worker 가 작업 중에 끝나면 그 방법의 다음 짝 전에 새로 시작한다.
  worker 를 시작하지 못하면 (swap 높음, 준비 실패) 그 방법의 남은 짝은 모두 failed / error.
- 파일 이름은 예시 그림 id 만 쓴다 (방법 이름, 버전, 시드가 파일 이름에 나오지 않는다).

화면에 보이는 글자는 strings.json 에만 있다. 여기 오류 문장(영어)은 콘솔용이고, error_key 로 strings 키를 준다.
"""
import os
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from simulator import cells as cells_mod
from simulator import compose, config, face_input, fit, labels, manifest, paths, regions, registry
from simulator.methods import base

RATED = "rated"
PRACTICE = "practice"

# 실패 이유 (manifest 의 reason)
REASON_DRIFT = "drift"
REASON_ERROR = "error"
REASON_NOT_SUPPORTED = "not_supported"

# 건너뛴 이유 (summary 의 skipped[].reason)
SKIP_UNFROZEN = "unfrozen"
SKIP_NOT_RUN_LOCALLY = "not_run_locally"
SKIP_NO_FACE_INPUT = "no_face_input"
SKIP_REGION = "region_out_of_bounds"
SKIP_DONE = "done"
SKIP_FAILED_DRIFT = "failed_drift"
SKIP_NOT_SUPPORTED = "not_supported"


class RunnerError(ValueError):
    """러너가 시작하지 않고 멈추는 오류. error_key 는 strings.json 의 키."""
    error_key = "error.E_CONFIG"


class UnfrozenCellError(RunnerError):
    """고정 전 셀을 평가용 얼굴에 돌리려 했다."""
    error_key = "error.E_UNFROZEN_CELL"

    def __init__(self, cell_ids):
        self.cells = list(cell_ids)
        super().__init__("refusing to run unfrozen cell(s) on rated faces: %s (freeze them first)"
                         % ", ".join(self.cells))


class UnknownCellError(RunnerError):
    error_key = "error.E_UNKNOWN_CELL"

    def __init__(self, cell_ids):
        self.cells = list(cell_ids)
        super().__init__("unknown cell(s): %s" % ", ".join(self.cells))


class NoPracticeFaceError(RunnerError):
    error_key = "error.E_UNKNOWN_FACE"

    def __init__(self):
        super().__init__("no approved practice face in the registry")


# ---------------- 설정 읽기 ----------------
def _setup(config_dir, cells_path, reg, registry_path, methods, strings, font_path, root):
    """한 번 실행에 필요한 설정을 모은다."""
    vcs = config.load_visible_changes(config.config_path("visible_changes", config_dir))
    if methods is None:
        methods = config.load_methods(config.config_path("methods", config_dir), vcs)
    settings = config.load_settings(config.config_path("settings", config_dir))
    cpath = cells_mod.cells_path(cells_path, config_dir)
    all_cells = cells_mod.load_cells(cpath, vcs, methods)
    if reg is None:
        reg = registry.load_registry(registry_path)
    return {"config_dir": config_dir, "visible_changes": vcs, "methods": methods, "settings": settings,
            "cells": all_cells, "registry": reg, "root": root,
            "strings": strings if strings is not None else config.load_strings(),
            "font": labels.load_font(font_path), "face_inputs": {}}


def _face_input(ctx, face_id):
    """얼굴 입력을 한 번만 읽어 둔다."""
    if face_id not in ctx["face_inputs"]:
        ctx["face_inputs"][face_id] = face_input.load_face_input(face_id, ctx["root"])
    return ctx["face_inputs"][face_id]


def _choose_cells(ctx, cell_ids, kind):
    """돌릴 셀(현재 버전 항목) 목록과 건너뛴 셀 목록."""
    cur = cells_mod.current_cells(ctx["cells"])
    skipped = []
    if cell_ids is None:
        chosen = list(cur.values())
    else:
        unknown = [c for c in cell_ids if c not in cur]
        if unknown:
            raise UnknownCellError(unknown)
        chosen = [cur[c] for c in dict.fromkeys(cell_ids)]
    if kind == RATED:
        unfrozen = [c["cell"] for c in chosen if not c["frozen"]]
        if unfrozen and cell_ids is not None:
            # 직접 고른 셀 중 고정 전 셀이 있으면 아무것도 만들지 않는다
            raise UnfrozenCellError(unfrozen)
        for c in chosen:
            if not c["frozen"]:
                skipped.append({"face_id": None, "cell": c["cell"], "version": c["version"],
                                "reason": SKIP_UNFROZEN})
        chosen = [c for c in chosen if c["frozen"]]
    out = []
    for c in chosen:
        if ctx["methods"][c["method"]]["run_locally"] is False:
            # run_locally false = 이 컴퓨터에서 돌리지 않기로 한 방법. null(아직 안 잼)은 돌린다.
            skipped.append({"face_id": None, "cell": c["cell"], "version": c["version"],
                            "reason": SKIP_NOT_RUN_LOCALLY})
        else:
            out.append(c)
    return out, skipped


def _plan(ctx, faces, chosen, use_fit):
    """짝 목록을 만든다. 방법 순서(methods.json 순서) -> 얼굴 순서 -> 셀 순서로 정렬해 방법별로 묶는다."""
    pairs, skipped = [], []
    for face in faces:
        fid = face["id"]
        has_input = face_input.face_input_exists(fid, ctx["root"])
        for c in chosen:
            vc_id = c["visible_change"]
            vc = ctx["visible_changes"][vc_id]
            base_skip = {"face_id": fid, "cell": c["cell"], "version": c["version"]}
            if use_fit:
                f = fit.fit_one(face, vc_id, vc)
                if f["state"] != fit.FITS:
                    skipped.append(dict(base_skip, reason=f["state"]))
                    continue
            if not has_input:
                skipped.append(dict(base_skip, reason=SKIP_NO_FACE_INPUT))
                continue
            fi = _face_input(ctx, fid)
            chk = regions.check_region(vc, fi["landmarks"], fi["image"].shape[:2])
            if chk["status"] != regions.OK:
                skipped.append(dict(base_skip, reason=SKIP_REGION))
                continue
            pairs.append({"face_id": fid, "cell": c})
    order = {mid: i for i, mid in enumerate(ctx["methods"])}
    pairs.sort(key=lambda p: order[p["cell"]["method"]])   # 안정 정렬: 같은 방법 안에서는 얼굴, 셀 순서 유지
    return pairs, skipped


# ---------------- 방법 실행기 (같은 프로세스 / worker) ----------------
class StartFailed(Exception):
    """방법을 준비하지 못했다. detail: 짧은 코드."""

    def __init__(self, detail, message):
        super().__init__(message)
        self.detail = detail
        self.message = message


class InProcessRunner:
    """같은 프로세스에서 도는 방법 (방법 A). 준비는 한 번."""

    def __init__(self, method_id, entry, settings, allow_fake):
        self.method_id = method_id
        self.method = base.make_method(method_id, entry, settings, allow_fake=allow_fake)
        self.starts = 0
        self.failed = None

    def ensure(self):
        if self.failed is not None:
            raise self.failed
        if self.method.prepared:
            return
        self.starts += 1
        try:
            self.method.prepare()
        except Exception as e:
            self.failed = StartFailed("prepare_failed", "%s: %s" % (type(e).__name__, str(e)[:300]))
            raise self.failed

    def generate(self, face_in, vc_id, vc, edit_prompt, seed):
        r = base.run_generate(self.method, face_in, vc_id, vc, edit_prompt, seed)
        r["peak_rss_mb"] = None   # 같은 프로세스는 따로 재지 않는다
        if not r["ok"]:
            r["detail"] = "exception"
            r["message"] = "%s: %s" % (r.get("error_type"), r.get("message"))
        return r

    def close(self):
        self.method.close()


class WorkerRunner:
    """worker 프로세스에서 도는 방법. 작업 중 worker 가 끝나면 다음 짝 전에 다시 시작한다."""

    def __init__(self, method_id, settings, config_dir, allow_fake, swap_reader, tmp_root, options):
        from simulator import worker   # worker 를 쓰는 방법이 있을 때만 불러온다
        self.worker = worker
        self.method_id = method_id
        self.client = worker.WorkerClient(method_id, settings, config_dir=config_dir, swap_reader=swap_reader,
                                          allow_fake=allow_fake, tmp_root=tmp_root, **(options or {}))
        self.starts = 0
        self.failed = None

    def ensure(self):
        if self.failed is not None:
            raise self.failed
        if self.client.alive():
            return
        self.starts += 1
        try:
            self.client.start()
        except self.worker.SwapTooHigh as e:
            self.failed = StartFailed("swap_high", str(e))
            raise self.failed
        except self.worker.WorkerStartError as e:
            self.failed = StartFailed("worker_start", str(e))
            raise self.failed

    def generate(self, face_in, vc_id, vc, edit_prompt, seed):
        r = self.client.generate(face_in, vc_id, vc, edit_prompt, seed)
        if not r["ok"]:
            if r["reason"] == self.worker.WORKER_EXIT:
                # worker 가 끝났거나 시간 초과: failed / error 로 적고, 다음 짝 전에 다시 시작한다
                r["reason"] = REASON_ERROR
                r["detail"] = "timeout" if r.get("detail") == "timeout" else "worker_exit"
                r["message"] = "%s (exit code %s)" % (r.get("message"), r.get("exit_code"))
            else:
                r["detail"] = "exception"
                r["message"] = "%s: %s" % (r.get("error_type"), r.get("message"))
        return r

    def close(self):
        self.client.close()


# ---------------- 파일 저장 ----------------
def _write_png(img, path):
    """PNG 를 안전하게 쓴다 (임시 파일 -> os.replace)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".png")
    try:
        with os.fdopen(fd, "wb") as f:
            Image.fromarray(img).save(f, format="PNG", compress_level=3)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _save_files(ctx, record_id, original, result, vc, lm):
    """라벨 붙은 예시 그림, 라벨 붙은 원본, 윤곽선 원본을 저장한다 (모두 원래 크기, 이름은 id 만).
    -> {"illustration", "original", "overlay"}: 데이터 루트 기준 상대 경로."""
    root, strings, font = ctx["root"], ctx["strings"], ctx["font"]
    outline = regions.draw_outline(original, vc["region"], lm)
    images = {
        "illustration": (labels.add_label(result, "result", strings, font=font)[0], paths.illustrations_dir(root)),
        "original": (labels.add_label(original, "original", strings, font=font)[0], paths.originals_dir(root)),
        "overlay": (labels.add_label(outline, "overlay", strings, font=font)[0], paths.overlays_dir(root)),
    }
    written, files = [], {}
    try:
        for kind, (img, folder) in images.items():
            p = folder / (record_id + ".png")
            _write_png(img, p)
            written.append(p)
            files[kind] = manifest.relative(p, root)
    except BaseException:
        for p in written:   # 일부만 쓰였으면 지운다
            p.unlink(missing_ok=True)
        raise
    return files


def _remove_files(record, root):
    for k in manifest.FILE_KINDS:
        p = manifest.file_path(record, k, root)
        if p is not None:
            p.unlink(missing_ok=True)


def _default_post_composite(entry):
    """합성 뒤 고리. 테스트 대역(fake) 방법일 때만 fake 모듈을 늦게 불러 드리프트를 넣는다. 진짜 방법은 None."""
    if not base.is_fake_runner(entry.get("runner")):
        return None
    from simulator.methods import fake   # 테스트 전용 모듈: fake runner 일 때만 import

    def hook(result, geometry, entry):
        amount = fake.post_composite_drift(entry)
        return fake.apply_post_composite_drift(result, geometry.outside, amount) if amount else result
    return hook


# ---------------- 짝 하나 ----------------
def _run_pair(ctx, pair, runner, kind, doc, post_composite):
    """짝 하나를 만들고 기록 dict 를 돌려준다 (저장은 부른 쪽이 한다)."""
    cell = pair["cell"]
    mid, vc_id = cell["method"], cell["visible_change"]
    entry = ctx["methods"][mid]
    vc = ctx["visible_changes"][vc_id]
    settings = ctx["settings"]
    fi = _face_input(ctx, pair["face_id"])
    original, lm = fi["image"], np.asarray(fi["landmarks"], dtype=np.float64)
    h, w = original.shape[:2]
    rec = dict(face_id=pair["face_id"], visible_change=vc_id, method=mid, cell=cell["cell"],
               cell_version=cell["version"], edit_prompt=cell["edit_prompt"], kind=kind)
    record_id = manifest.new_id(doc)

    def failed(reason, detail, message, seed, attempts, r=None, dc=None):
        r = r or {}
        return manifest.make_record(
            doc, record_id=record_id, seed=seed, status=manifest.FAILED, reason=reason, detail=detail,
            message=message, attempts=attempts,
            change_inside_mean=(dc or {}).get("change_inside_mean"),
            drift_outside_mean=(dc or {}).get("drift_outside_mean"),
            gen_seconds=r.get("gen_seconds"), peak_rss_mb=r.get("peak_rss_mb"),
            gpu_mem_peak_mb=r.get("gpu_mem_peak_mb"), notes=r.get("notes"), **rec)

    # 시드: 시드를 쓰는 방법은 [base_seed, base_seed + 1] (두 번째는 드리프트일 때만), 아니면 [None]
    seeds = [settings["base_seed"], settings["base_seed"] + 1] if entry["seeded"] else [None]

    # 준비 (방법별 한 번; 실패하면 이 짝은 failed / error)
    try:
        runner.ensure()
    except StartFailed as e:
        return failed(REASON_ERROR, e.detail, e.message, None, 0)   # 아무것도 만들지 않았으니 시드 없음

    # 부위 기하 (원래 크기 기준): 합성과 드리프트 검사에 쓴다
    region = regions.region_mask(vc["region"], lm, (h, w))
    geo = compose.build_geometry(region, regions.face_width(lm), settings["D_frac_of_W"])
    # 얼굴 입력을 작업 크기로: 이미지와 랜드마크를 함께 바꾼다
    ws = int(entry["working_size"])
    work = {"image": compose.to_working(original, ws), "landmarks": lm * np.array([ws / w, ws / h])}

    attempts, r, dc = 0, None, None
    for seed in seeds:
        attempts += 1
        r = runner.generate(work, vc_id, vc, cell["edit_prompt"], seed)
        if not r["ok"]:
            reason = REASON_NOT_SUPPORTED if r["reason"] == REASON_NOT_SUPPORTED else REASON_ERROR
            return failed(reason, r.get("detail"), r.get("message"), seed, attempts, r)
        try:
            raw = compose.from_working(np.asarray(r["image"], dtype=np.uint8), original.shape)
            # 색 맞추기 (colour_match 가 켜진 방법만): 모델이 사진 전체 색을 바꿨으면 그 차이를 없앤 뒤 합성한다
            if entry.get("colour_match"):
                raw, colour = compose.match_colour(original, raw, geo, settings.get("colour_ring_frac_of_W"))
                r = dict(r, notes=dict(r.get("notes") or {}, colour_match=colour))
            result = compose.composite(original, raw, geo, entry["feather_frac_of_W"])
            if post_composite is not None:
                result = post_composite(result, geo, entry)
            dc = compose.drift_check(original, result, geo, settings["drift_tolerance_mean_abs"])
        except ValueError as e:   # 크기 불일치, 바깥 영역 없음 등
            return failed(REASON_ERROR, "composite", str(e)[:300], seed, attempts, r)
        if dc["status"] == compose.OK:
            try:
                files = _save_files(ctx, record_id, original, result, vc, lm)
            except Exception as e:
                return failed(REASON_ERROR, "save", "%s: %s" % (type(e).__name__, str(e)[:300]), seed, attempts, r, dc)
            return manifest.make_record(
                doc, record_id=record_id, seed=seed, status=manifest.OK, attempts=attempts,
                change_inside_mean=dc["change_inside_mean"], drift_outside_mean=dc["drift_outside_mean"],
                gen_seconds=r.get("gen_seconds"), peak_rss_mb=r.get("peak_rss_mb"),
                gpu_mem_peak_mb=r.get("gpu_mem_peak_mb"), files=files, notes=r.get("notes"), **rec)
        # 드리프트: 다음 시드가 있으면 한 번 더, 없으면 실패 (이미지는 저장하지 않는다)
    return failed(REASON_DRIFT, None, "changed outside the dilated region (mean %.4f > %.4f)"
                  % (dc["drift_outside_mean"], dc["tolerance"]), seeds[-1], attempts, r, dc)


# ---------------- 실행 ----------------
def _execute(ctx, kind, faces, cell_ids, use_fit, allow_fake, swap_reader, worker_options, post_composite,
             log, skip_done):
    chosen, skipped = _choose_cells(ctx, cell_ids, kind)
    pairs, sk = _plan(ctx, faces, chosen, use_fit)
    skipped += sk
    root = ctx["root"]
    doc = manifest.load(root)
    todo, retried_failed = [], 0
    for p in pairs:
        c = p["cell"]
        old = manifest.find_pair(doc, p["face_id"], c["visible_change"], c["method"], c["version"], kind)
        skip_reason = None
        if skip_done and old is not None:
            if old["status"] == manifest.OK:
                skip_reason = SKIP_DONE
            elif old["reason"] == REASON_DRIFT:
                # 드리프트 실패는 이미 한 번 다시 했다: 또 만들면 여러 장 중 고르기가 된다 (ADR-0001)
                skip_reason = SKIP_FAILED_DRIFT
            elif old["reason"] == REASON_NOT_SUPPORTED:
                skip_reason = SKIP_NOT_SUPPORTED   # 다시 해도 같다
            else:
                retried_failed += 1               # failed / error (멈춤, worker 종료 등) 만 다시 한다
        if skip_reason is not None:
            skipped.append({"face_id": p["face_id"], "cell": c["cell"], "version": c["version"],
                            "reason": skip_reason})
        else:
            todo.append(p)
    summary = {"kind": kind, "faces": [f["id"] for f in faces],
               "cells": [{"cell": c["cell"], "version": c["version"]} for c in chosen],
               "planned": len(pairs), "ran": 0, "ok": 0, "failed": 0, "retried_failed": retried_failed,
               "records": [], "skipped": skipped, "methods": {}}
    # 방법별로 묶어서 돈다 (todo 는 이미 방법 순서로 정렬돼 있다)
    groups = {}
    for p in todo:
        groups.setdefault(p["cell"]["method"], []).append(p)
    tmp_root = paths.data_root(root) / ".worker_tmp"
    for mid, group in groups.items():
        entry = ctx["methods"][mid]
        hook = post_composite if post_composite is not None else _default_post_composite(entry)
        if entry["process"] == "in_process":
            runner = InProcessRunner(mid, entry, ctx["settings"], allow_fake)
        else:
            tmp_root.mkdir(parents=True, exist_ok=True)
            runner = WorkerRunner(mid, ctx["settings"], ctx["config_dir"], allow_fake, swap_reader, tmp_root,
                                  worker_options)
        info = {"process": entry["process"], "pairs": len(group), "starts": 0, "ok": 0, "failed": 0}
        summary["methods"][mid] = info
        try:
            for p in group:
                rec = _run_pair(ctx, p, runner, kind, doc, hook)
                old = manifest.put(doc, rec)
                if old is not None and old["id"] != rec["id"]:
                    _remove_files(old, root)   # 바뀐 옛 기록의 파일은 지운다
                manifest.save(doc, root)       # 짝마다 저장: 중간에 멈춰도 이어 할 수 있다
                summary["ran"] += 1
                summary["records"].append(rec["id"])
                key = "ok" if rec["status"] == manifest.OK else "failed"
                summary[key] += 1
                info[key] += 1
                if log:
                    log("%s %s %s v%d: %s%s" % (kind, p["face_id"], rec["cell"], rec["cell_version"], rec["status"],
                                                "" if rec["reason"] is None else " (%s)" % rec["reason"]))
        finally:
            info["starts"] = runner.starts
            runner.close()
    if tmp_root.is_dir():
        try:
            tmp_root.rmdir()
        except OSError:
            pass
    return summary


def run_batch(cell_ids=None, *, root=None, config_dir=None, cells_path=None, registry_doc=None,
              registry_path=None, methods=None, allow_fake=False, swap_reader=None, worker_options=None,
              post_composite=None, strings=None, font_path=None, log=None):
    """일괄 실행: 승인된 평가용 얼굴 x 고정된 셀 (현재 버전).

    cell_ids: None 이면 모든 셀의 고정된 현재 버전, 아니면 그 셀들 (고정 전이 있으면 UnfrozenCellError).
    root: 데이터 루트 (기본 sim/data). config_dir: 설정 폴더 (기본 sim/). cells_path: cells.json (기본 config_dir 안).
    registry_doc: 검사된 등록부 dict (registry.validate_registry 결과) 또는 registry_path.
    methods: {id: entry} 를 직접 줄 수 있다 (기본은 config_dir 의 methods.json). worker 방법은 언제나
             config_dir 의 methods.json 을 읽으므로, worker 방법을 쓰려면 그 파일에 있어야 한다.
    allow_fake: 테스트 대역 방법 허용 (테스트만). swap_reader, worker_options: WorkerClient 에 넘긴다.
    post_composite: 합성 뒤 고리 f(result, geometry, entry) -> result (기본: fake 방법의 드리프트 주입만).
    -> summary dict (설명은 _execute: kind, faces, cells, planned, ran, ok, failed, records, skipped, methods)
    """
    ctx = _setup(config_dir, cells_path, registry_doc, registry_path, methods, strings, font_path, root)
    faces = registry.approved_rated_faces(ctx["registry"])
    return _execute(ctx, RATED, faces, cell_ids, True, allow_fake, swap_reader, worker_options, post_composite,
                    log, skip_done=True)


def run_practice(cell_ids=None, *, root=None, config_dir=None, cells_path=None, registry_doc=None,
                 registry_path=None, methods=None, allow_fake=False, swap_reader=None, worker_options=None,
                 post_composite=None, strings=None, font_path=None, log=None):
    """연습 실행: 연습 얼굴 하나 x 고른 셀 (현재 버전, 고정 전이어도 된다). 기록은 kind "practice".

    맞음(fit)은 보지 않는다 (연습 얼굴로 모든 셀의 프롬프트를 고르기 위해). 얼굴 입력과 부위 면적은 본다.
    매번 새로 만들고, 그 짝의 옛 연습 기록(과 파일)을 바꾼다. 인자는 run_batch 와 같다.
    """
    ctx = _setup(config_dir, cells_path, registry_doc, registry_path, methods, strings, font_path, root)
    face = registry.practice_face(ctx["registry"])
    if face is None:
        raise NoPracticeFaceError()
    return _execute(ctx, PRACTICE, [face], cell_ids, False, allow_fake, swap_reader, worker_options,
                    post_composite, log, skip_done=False)

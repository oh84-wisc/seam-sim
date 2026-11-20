"""러너: 조율 실행(tune)과 일괄 실행(batch)으로 예시 그림을 두 장면(정면, 측면)에서 만든다.

짝(pair) = 얼굴 하나 x 셀 버전 하나. 짝 하나를 만들면 정면과 측면 예시 그림을 함께 만들고,
기록(manifest, 형식 2) 하나에 두 장면을 함께 적는다.

조율 실행 (run_tune):
- 설정의 조율 얼굴(simulator_config.json tuning_face, 코드에 적힌 id 가 아니다) 하나에서만 돈다.
  그 얼굴이 승인된 평가용 얼굴이 아니면 NoTuningFaceError (error.E_NO_TUNING_FACE).
- 셀을 고르지 않으면 고정 전이고 버리지(dropped) 않은 모든 셀의 현재 버전. 고르면 그 셀들인데,
  고정된 셀이 하나라도 있으면 FrozenCellError (error.E_FROZEN_CELL), 버린 셀이 있으면 DroppedCellError
  (error.E_DROPPED_CELL): 아무것도 만들지 않는다.
- 맞음(fit)을 본다: 조율 얼굴에 맞지 않는 셀은 건너뛴다. 두 장면 얼굴 입력과 두 장면 부위 범위도 본다.
- 돌릴 때마다 kind "tuning" 기록을 새로 더한다 (옛 조율 기록은 그대로). 기록에는 그때 쓴 정면, 측면
  프롬프트가 그대로 적힌다 (고정 전 프롬프트는 같은 버전에서 고쳐지므로).

일괄 실행 (run_batch):
- 짝 = 승인된 평가용 얼굴 x 고정된(frozen), 버리지 않은 셀의 현재 버전. 아래를 모두 만족하는 짝만 만든다:
  맞음(fit)이 fits, 두 장면 얼굴 입력이 있음, 두 장면 모두 부위 면적이 범위 안, 방법의 run_locally 가 false 가 아님.
  조율 얼굴도 평가용 얼굴이라 함께 돈다.
- 셀을 직접 고르면(cell_ids) 그중 버린 셀이 있으면 DroppedCellError, 고정 전 셀이 있으면 UnfrozenCellError
  (error.E_UNFROZEN_CELL): 아무것도 만들지 않는다. 고르지 않으면 고정된 현재 버전만 돌리고, 고정 전 셀은
  summary 의 skipped 에 "unfrozen", 버린 셀은 "dropped" 로 적는다.
- 기록은 kind "final", 얼굴 x 셀 버전마다 하나.
- 이미 ok 기록이 있는 짝은 건너뛴다 (멈춘 일괄 실행을 이어 하기, skipped "done").
- failed / drift 기록이 있는 짝도 건너뛴다 (skipped "failed_drift"): 드리프트 재시도는 장면마다 딱 한 번뿐이고,
  다시 만들면 여러 장 중 고르기가 된다 (ADR-0001). failed / not_supported 도 건너뛴다 (다시 해도 같다).
- failed / error 기록(멈춤, worker 종료, 시간 초과, swap 높음, 시작 실패, 합성/저장 오류)만 다시 만들고
  그 기록 자리를 바꾼다 (짝 하나에 기록 하나). 다시 한 짝 수는 summary["retried_failed"].

짝 하나의 순서 (_run_pair): 정면을 먼저, 그다음 측면 (_run_view). 장면 하나는:
  그 장면의 얼굴 입력(이미지 + 랜드마크)을 방법의 작업 크기로 줄임 -> generate -> 원래 크기(1024)로 되돌림
  -> 원본 위에 그 장면 부위(측면은 넓힌 부위) 안에서만 합성 -> 드리프트 검사.
- 시드: 시드를 쓰는 방법은 정면 base_seed, 측면 base_seed + profile_seed_offset. 드리프트면 그 장면만
  딱 한 번 시드 + 1 로 다시 한다 (다른 장면은 다시 하지 않는다). 그래도 드리프트면 실패.
  시드를 안 쓰는 방법(A)은 다시 하지 않고, 시드는 None 으로 적는다.
- 한 장면이라도 실패하면 기록은 failed, reason 은 그 장면의 이유, detail 은 "<장면>:<코드>".
  정면이 실패하면 측면은 부르지 않는다. 실패한 짝은 어느 장면의 파일도 남기지 않는다.
- 두 장면 모두 ok 일 때만 두 장면의 라벨 붙은 예시 그림, 라벨 붙은 원본, 윤곽선 원본을 저장한다:
  <데이터 루트>/{illustrations,originals,overlays}/<장면>/<id>.png (파일 이름은 예시 그림 id 만).
- 예외, worker 종료, 시간 초과는 failed / error 가 되고 다음 짝으로 간다.
- 방법별로 묶어서 돌린다. 방법마다 준비(prepare / worker 시작)는 한 번.
  worker 가 작업 중에 끝나면 다음 generate 전에 새로 시작한다.
  worker 를 시작하지 못하면 (swap 높음, 준비 실패) 그 방법의 남은 짝은 모두 failed / error.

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

TUNING = manifest.TUNING
FINAL = manifest.FINAL
FRONT = manifest.FRONT
PROFILE = manifest.PROFILE
VIEWS = manifest.VIEWS

# 실패 이유 (manifest 의 reason)
REASON_DRIFT = "drift"
REASON_ERROR = "error"
REASON_NOT_SUPPORTED = "not_supported"

# 건너뛴 이유 (summary 의 skipped[].reason)
SKIP_UNFROZEN = "unfrozen"
SKIP_FROZEN = "frozen"
SKIP_DROPPED = "dropped"
SKIP_NOT_RUN_LOCALLY = "not_run_locally"
SKIP_NO_FACE_INPUT = "no_face_input"
SKIP_REGION = "region_out_of_bounds"
SKIP_DONE = "done"
SKIP_FAILED_DRIFT = "failed_drift"
SKIP_NOT_SUPPORTED = "not_supported"

# 이 러너가 쓰는 v2 설정 키 (없으면 시작하지 않는다)
V2_SETTINGS = ("tuning_face", "profile_seed_offset", "profile_widen_frac_of_W")


class RunnerError(ValueError):
    """러너가 시작하지 않고 멈추는 오류. error_key 는 strings.json 의 키."""
    error_key = "error.E_CONFIG"


class UnfrozenCellError(RunnerError):
    """고정 전 셀을 평가용 얼굴 일괄 실행(final)에 돌리려 했다."""
    error_key = "error.E_UNFROZEN_CELL"

    def __init__(self, cell_ids):
        self.cells = list(cell_ids)
        super().__init__("refusing to run unfrozen cell(s) on rated faces: %s (freeze them first)"
                         % ", ".join(self.cells))


class FrozenCellError(RunnerError):
    """고정된 셀을 조율하려 했다 (고정된 프롬프트는 바꾸지 않는다)."""
    error_key = "error.E_FROZEN_CELL"

    def __init__(self, cell_ids):
        self.cells = list(cell_ids)
        super().__init__("refusing to tune frozen cell(s): %s (a frozen cell is final; change its prompt to make "
                         "the next version, then tune that)" % ", ".join(self.cells))


class DroppedCellError(RunnerError):
    """버린(dropped) 셀은 절대 돌리지 않는다."""
    error_key = "error.E_DROPPED_CELL"

    def __init__(self, cell_ids):
        self.cells = list(cell_ids)
        super().__init__("refusing to run dropped cell(s): %s (dropped cells are never run)" % ", ".join(self.cells))


class UnknownCellError(RunnerError):
    error_key = "error.E_UNKNOWN_CELL"

    def __init__(self, cell_ids):
        self.cells = list(cell_ids)
        super().__init__("unknown cell(s): %s" % ", ".join(self.cells))


class NoTuningFaceError(RunnerError):
    """설정의 조율 얼굴이 등록부에 승인된 평가용 얼굴로 없다."""
    error_key = "error.E_NO_TUNING_FACE"

    def __init__(self, face_id):
        self.face_id = face_id
        super().__init__("tuning face %r (simulator_config.json tuning_face) is not an approved rated face in the "
                         "registry" % (face_id,))


# ---------------- 설정 읽기 ----------------
def _setup(config_dir, cells_path, reg, registry_path, methods, strings, font_path, root):
    """한 번 실행에 필요한 설정을 모은다."""
    vcs = config.load_visible_changes(config.config_path("visible_changes", config_dir))
    if methods is None:
        methods = config.load_methods(config.config_path("methods", config_dir), vcs)
    settings = config.load_settings(config.config_path("settings", config_dir))
    missing = [k for k in V2_SETTINGS if k not in settings]
    if missing:
        raise RunnerError("simulator_config.json lacks %s (simulator v2 settings); re-copy the template"
                          % ", ".join(missing))
    cpath = cells_mod.cells_path(cells_path, config_dir)
    all_cells = cells_mod.load_cells(cpath, vcs, methods)
    if reg is None:
        reg = registry.load_registry(registry_path)
    return {"config_dir": config_dir, "visible_changes": vcs, "methods": methods, "settings": settings,
            "cells": all_cells, "registry": reg, "root": root,
            "strings": strings if strings is not None else config.load_strings(),
            "font": labels.load_font(font_path), "face_inputs": {}}


def _face_input(ctx, face_id, view):
    """얼굴 입력(장면 하나)을 한 번만 읽어 둔다. 결과 dict 에 "view" 가 들어 있다."""
    key = (face_id, view)
    if key not in ctx["face_inputs"]:
        ctx["face_inputs"][key] = face_input.load_face_input(face_id, ctx["root"], view=view)
    return ctx["face_inputs"][key]


def _has_both_inputs(ctx, face_id):
    """두 장면 얼굴 입력이 모두 있으면 True."""
    return all(face_input.face_input_exists(face_id, ctx["root"], view=v) for v in VIEWS)


def _skip(face_id, cell, reason, **extra):
    return dict({"face_id": face_id, "cell": cell["cell"], "version": cell["version"], "reason": reason}, **extra)


def _choose_cells(ctx, cell_ids, kind):
    """돌릴 셀(현재 버전 항목) 목록과 건너뛴 셀 목록.

    final: 고정된 셀만 (고른 셀 중 고정 전이 있으면 UnfrozenCellError).
    tuning: 고정 전 셀만 (고른 셀 중 고정된 셀이 있으면 FrozenCellError).
    둘 다: 버린 셀은 돌리지 않는다 (고른 셀 중 있으면 DroppedCellError).
    """
    cur = cells_mod.current_cells(ctx["cells"])
    skipped = []
    named = cell_ids is not None
    if not named:
        chosen = list(cur.values())
    else:
        unknown = [c for c in cell_ids if c not in cur]
        if unknown:
            raise UnknownCellError(unknown)
        chosen = [cur[c] for c in dict.fromkeys(cell_ids)]
    # 버린 셀: 절대 돌리지 않는다
    dropped = [c for c in chosen if cells_mod.is_dropped(c)]
    if dropped and named:
        raise DroppedCellError([c["cell"] for c in dropped])
    skipped += [_skip(None, c, SKIP_DROPPED) for c in dropped]
    chosen = [c for c in chosen if not cells_mod.is_dropped(c)]
    if kind == FINAL:
        unfrozen = [c for c in chosen if not c["frozen"]]
        if unfrozen and named:
            # 직접 고른 셀 중 고정 전 셀이 있으면 아무것도 만들지 않는다
            raise UnfrozenCellError([c["cell"] for c in unfrozen])
        skipped += [_skip(None, c, SKIP_UNFROZEN) for c in unfrozen]
        chosen = [c for c in chosen if c["frozen"]]
    else:
        frozen = [c for c in chosen if c["frozen"]]
        if frozen and named:
            # 고정된 셀은 조율하지 않는다
            raise FrozenCellError([c["cell"] for c in frozen])
        skipped += [_skip(None, c, SKIP_FROZEN) for c in frozen]
        chosen = [c for c in chosen if not c["frozen"]]
    out = []
    for c in chosen:
        if ctx["methods"][c["method"]]["run_locally"] is False:
            # run_locally false = 이 컴퓨터에서 돌리지 않기로 한 방법. null(아직 안 잼)은 돌린다.
            skipped.append(_skip(None, c, SKIP_NOT_RUN_LOCALLY))
        else:
            out.append(c)
    return out, skipped


def _region_checks(ctx, face_id, vc_ids):
    """얼굴 하나의 두 장면 부위 범위 검사 (regions.check_face_views). 한 장면이라도 밖이면 그 변화 전체가 밖."""
    lms, sizes = {}, {}
    for v in VIEWS:
        fi = _face_input(ctx, face_id, v)
        lms[v] = fi["landmarks"]
        sizes[v] = fi["image"].shape[:2]
    vcs = {vc_id: ctx["visible_changes"][vc_id] for vc_id in vc_ids}
    return regions.check_face_views(vcs, lms, sizes, ctx["settings"]["profile_widen_frac_of_W"])


def _plan(ctx, faces, chosen):
    """짝 목록을 만든다. 방법 순서(methods.json 순서) -> 얼굴 순서 -> 셀 순서로 정렬해 방법별로 묶는다."""
    pairs, skipped = [], []
    vc_ids = list(dict.fromkeys(c["visible_change"] for c in chosen))
    for face in faces:
        fid = face["id"]
        has_input = _has_both_inputs(ctx, fid)
        checks = None
        for c in chosen:
            vc_id = c["visible_change"]
            f = fit.fit_one(face, vc_id, ctx["visible_changes"][vc_id])
            if f["state"] != fit.FITS:
                skipped.append(_skip(fid, c, f["state"]))
                continue
            if not has_input:
                skipped.append(_skip(fid, c, SKIP_NO_FACE_INPUT))
                continue
            if checks is None:
                checks = _region_checks(ctx, fid, vc_ids)
            chk = checks[vc_id]
            if chk["status"] != regions.OK:
                skipped.append(_skip(fid, c, SKIP_REGION, views=list(chk["out_of_bounds_views"])))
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


def view_file_path(file_kind, view, record_id, root=None):
    """장면 하나의 파일 경로: <데이터 루트>/<종류 폴더>/<장면>/<id>.png (이름은 id 만)."""
    folders = {"illustration": paths.illustrations_dir(root), "original": paths.originals_dir(root),
               "overlay": paths.overlays_dir(root)}
    return folders[file_kind] / view / (record_id + ".png")


class _SaveFailed(Exception):
    """장면 하나의 파일을 저장하지 못했다 (view: 그 장면)."""

    def __init__(self, view, error):
        super().__init__("%s: %s" % (type(error).__name__, str(error)[:300]))
        self.view = view


def _save_files(ctx, record_id, done, vc):
    """두 장면의 라벨 붙은 예시 그림, 라벨 붙은 원본, 윤곽선 원본을 저장한다 (모두 원래 크기).

    done: {장면: {"original", "result", "lm"}}. 하나라도 실패하면 이미 쓴 파일(두 장면 모두)을 지우고 _SaveFailed.
    -> {장면: {"illustration", "original", "overlay"}}: 데이터 루트 기준 상대 경로.
    """
    root, strings, font = ctx["root"], ctx["strings"], ctx["font"]
    widen = ctx["settings"]["profile_widen_frac_of_W"]
    written, out = [], {}
    view = FRONT
    try:
        for view in VIEWS:
            d = done[view]
            # 윤곽선은 그 장면의 부위 (측면은 넓힌 부위)
            outline = regions.draw_view_outline(d["original"], vc, d["lm"], view,
                                                widen if view == PROFILE else None)
            images = {
                "illustration": labels.add_label(d["result"], "result", strings, font=font)[0],
                "original": labels.add_label(d["original"], "original", strings, font=font)[0],
                "overlay": labels.add_label(outline, "overlay", strings, font=font)[0],
            }
            files = {}
            for kind, img in images.items():
                p = view_file_path(kind, view, record_id, root)
                _write_png(img, p)
                written.append(p)
                files[kind] = manifest.relative(p, root)
            out[view] = files
    except Exception as e:
        for p in written:   # 일부만 쓰였으면 두 장면 모두 지운다
            p.unlink(missing_ok=True)
        raise _SaveFailed(view, e)
    return out


def _remove_files(record, root):
    for p in manifest.all_file_paths(record, root):
        p.unlink(missing_ok=True)


def _default_post_composite(entry):
    """합성 뒤 고리. 테스트 대역(fake) 방법일 때만 fake 모듈을 늦게 불러 드리프트를 넣는다. 진짜 방법은 None.

    이 고리는 장면과 시드도 받는다 (takes_view): 한 장면에서만 드리프트하는 fake (FakeDriftOnView) 를 위해."""
    if not base.is_fake_runner(entry.get("runner")):
        return None
    from simulator.methods import fake   # 테스트 전용 모듈: fake runner 일 때만 import

    def hook(result, geometry, entry, view=None, seed=None):
        amount = fake.post_composite_drift(entry, view, seed)
        return fake.apply_post_composite_drift(result, geometry.outside, amount) if amount else result
    hook.takes_view = True
    return hook


# ---------------- 장면 하나 ----------------
def view_seeds(entry, settings, view):
    """장면의 시드 목록: [첫 시드, 드리프트 때 한 번 더 쓸 시드]. 시드를 안 쓰는 방법은 [None] (다시 하지 않음).

    정면 = base_seed, 측면 = base_seed + profile_seed_offset. 다시 할 때는 + 1."""
    if not entry["seeded"]:
        return [None]
    first = settings["base_seed"] + (settings["profile_seed_offset"] if view == PROFILE else 0)
    return [first, first + 1]


def _run_view(ctx, pair, runner, view, post_composite):
    """짝 하나의 장면 하나를 만든다 (저장은 하지 않는다).

    -> {"ok": bool, "view": 장면 기록 필드 dict, 실패면 "reason", "detail" ("<장면>:<코드>"), "message",
        ok 면 "result", "original", "lm" (원래 크기)}
    """
    cell = pair["cell"]
    mid, vc_id = cell["method"], cell["visible_change"]
    entry = ctx["methods"][mid]
    vc = ctx["visible_changes"][vc_id]
    settings = ctx["settings"]
    fi = _face_input(ctx, pair["face_id"], view)
    original, lm = fi["image"], np.asarray(fi["landmarks"], dtype=np.float64)
    h, w = original.shape[:2]
    prompt = cells_mod.prompt_for(cell, view)
    seeds = view_seeds(entry, settings, view)
    # ADR 0007: 사진 전체를 편집하는 AI 방법은 부위 합성을 하지 않고, 드리프트로 실패하거나 다시 하지 않는다 (한 번만)
    whole_photo = bool(entry.get("whole_photo"))
    if whole_photo:
        seeds = seeds[:1]

    def fields(seed, attempts, r=None, dc=None):
        r, dc = r or {}, dc or {}
        return dict(edit_prompt=prompt, seed=seed, attempts=attempts,
                    change_inside_mean=dc.get("change_inside_mean"), drift_outside_mean=dc.get("drift_outside_mean"),
                    gen_seconds=r.get("gen_seconds"), peak_rss_mb=r.get("peak_rss_mb"),
                    gpu_mem_peak_mb=r.get("gpu_mem_peak_mb"), notes=r.get("notes"))

    def failed(reason, code, message, seed, attempts, r=None, dc=None):
        # detail 맨 앞에 장면 이름: 어느 장면이 실패했는지 보인다
        return {"ok": False, "reason": reason, "detail": "%s:%s" % (view, code or reason),
                "message": "%s: %s" % (view, message), "view": fields(seed, attempts, r, dc)}

    # 준비 (방법별 한 번; worker 가 끝났으면 다시 시작; 실패하면 이 장면은 failed / error)
    try:
        runner.ensure()
    except StartFailed as e:
        return failed(REASON_ERROR, e.detail, e.message, None, 0)   # 아무것도 만들지 않았으니 시드 없음

    # 부위 기하 (원래 크기, 그 장면의 부위와 W): 합성과 드리프트 검사에 쓴다
    geo = base.view_geometry(fi, vc, settings)
    # 얼굴 입력을 작업 크기로: 이미지와 랜드마크를 함께 바꾸고, 장면 이름도 넘긴다
    ws = int(entry["working_size"])
    work = {"image": compose.to_working(original, ws), "landmarks": lm * np.array([ws / w, ws / h]), "view": view}

    attempts, r, dc = 0, None, None
    for seed in seeds:
        attempts += 1
        r = runner.generate(work, vc_id, vc, prompt, seed)
        if not r["ok"]:
            reason = REASON_NOT_SUPPORTED if r["reason"] == REASON_NOT_SUPPORTED else REASON_ERROR
            return failed(reason, r.get("detail"), r.get("message"), seed, attempts, r)
        try:
            raw = compose.from_working(np.asarray(r["image"], dtype=np.uint8), original.shape)
            # 색 맞추기 (colour_match 가 켜진 방법만): 모델이 사진 전체 색을 바꿨으면 그 차이를 없앤 뒤 합성한다.
            # 사진 전체 편집 방법은 부위 바깥 전체에서 색 차이를 잰다 (ADR 0007 결정 3)
            if entry.get("colour_match"):
                raw, colour = compose.match_colour(original, raw, geo, settings.get("colour_ring_frac_of_W"),
                                                   all_outside=whole_photo)
                r = dict(r, notes=dict(r.get("notes") or {}, colour_match=colour))
            if whole_photo:
                # 합성하지 않는다: 모델이 만든 사진 전체를 그대로 쓴다 (윤곽이 부위 경계에서 잘리지 않게)
                result = raw
                r = dict(r, notes=dict(r.get("notes") or {}, whole_photo=True))
            else:
                result = compose.composite(original, raw, geo, entry["feather_frac_of_W"])
            if post_composite is not None:
                if getattr(post_composite, "takes_view", False):
                    result = post_composite(result, geo, entry, view=view, seed=seed)
                else:
                    result = post_composite(result, geo, entry)
            dc = compose.drift_check(original, result, geo, settings["drift_tolerance_mean_abs"])
        except ValueError as e:   # 크기 불일치, 바깥 영역 없음 등
            return failed(REASON_ERROR, "composite", str(e)[:300], seed, attempts, r)
        # 사진 전체 편집 방법은 바깥 변화를 기록만 하고 통과시킨다 (판단은 주인의 평가 조건 3)
        if dc["status"] == compose.OK or whole_photo:
            return {"ok": True, "view": fields(seed, attempts, r, dc), "result": result, "original": original,
                    "lm": lm}
        # 드리프트: 다음 시드가 있으면 이 장면만 한 번 더, 없으면 실패 (이미지는 저장하지 않는다)
    return failed(REASON_DRIFT, None, "changed outside the dilated region (mean %.4f > %.4f)"
                  % (dc["drift_outside_mean"], dc["tolerance"]), seeds[-1], attempts, r, dc)


# ---------------- 짝 하나 ----------------
def _run_pair(ctx, pair, runner, kind, doc, post_composite):
    """짝 하나를 두 장면에서 만들고 기록 dict 를 돌려준다 (기록 저장은 부른 쪽이 한다).

    정면 -> 측면 순서. 한 장면이라도 실패하면 failed 기록 (그 장면의 이유), 파일은 하나도 남기지 않는다."""
    cell = pair["cell"]
    vc = ctx["visible_changes"][cell["visible_change"]]
    record_id = manifest.new_id(doc)
    shared = dict(face_id=pair["face_id"], visible_change=cell["visible_change"], method=cell["method"],
                  cell=cell["cell"], cell_version=cell["version"], kind=kind, record_id=record_id)
    # 아직 돌리지 않은 장면도 그 장면 프롬프트는 적어 둔다
    views = {v: {"edit_prompt": cells_mod.prompt_for(cell, v)} for v in VIEWS}
    done = {}
    for view in VIEWS:
        out = _run_view(ctx, pair, runner, view, post_composite)
        views[view] = out["view"]
        if not out["ok"]:
            # 이 장면이 실패: 다음 장면은 부르지 않는다
            return manifest.make_record(doc, status=manifest.FAILED, reason=out["reason"], detail=out["detail"],
                                        message=out["message"], views=views, **shared)
        done[view] = out
    # 두 장면 모두 ok: 이제야 파일을 저장한다
    try:
        files = _save_files(ctx, record_id, done, vc)
    except _SaveFailed as e:
        return manifest.make_record(doc, status=manifest.FAILED, reason=REASON_ERROR, detail="%s:save" % e.view,
                                    message="%s: %s" % (e.view, e), views=views, **shared)
    for view in VIEWS:
        views[view]["files"] = files[view]
    return manifest.make_record(doc, status=manifest.OK, views=views, **shared)


def record_lines(rec):
    """기록 하나를 콘솔 줄로: 첫 줄은 짝, 그다음 장면마다 한 줄 (상태, 시드, 시도 횟수, 드리프트)."""
    lines = ["%s %s %s v%d: %s%s" % (rec["kind"], rec["face_id"], rec["cell"], rec["cell_version"], rec["status"],
                                     "" if rec["reason"] is None else " (%s)" % rec["reason"])]
    for v in VIEWS:
        vr = rec["views"][v]
        st = manifest.view_status(rec, v)
        line = "  %-8s %-8s seed %s, attempts %d" % (v, st, vr["seed"], vr["attempts"])
        if vr["drift_outside_mean"] is not None:
            line += ", drift outside %.4f" % vr["drift_outside_mean"]
        if st == manifest.VIEW_FAILED:
            line += " [%s] %s" % (rec["detail"], rec["message"] or "")
        lines.append(line.rstrip())
    return lines


# ---------------- 실행 ----------------
def _execute(ctx, kind, faces, cell_ids, allow_fake, swap_reader, worker_options, post_composite, log):
    chosen, skipped = _choose_cells(ctx, cell_ids, kind)
    pairs, sk = _plan(ctx, faces, chosen)
    skipped += sk
    root = ctx["root"]
    doc = manifest.load(root)
    todo, retried_failed = [], 0
    for p in pairs:
        c = p["cell"]
        skip_reason = None
        if kind == FINAL:
            # final 만 이어 하기: 조율(tuning)은 돌릴 때마다 새 기록을 더한다
            old = manifest.find_pair(doc, p["face_id"], c["visible_change"], c["method"], c["version"], FINAL)
            if old is not None:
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
            skipped.append(_skip(p["face_id"], c, skip_reason))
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
                # final: 같은 짝의 옛 기록 자리를 바꾼다. tuning: 언제나 더한다.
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
                    for line in record_lines(rec):
                        log(line)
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
    """일괄 실행: 승인된 평가용 얼굴 x 고정된, 버리지 않은 셀 (현재 버전), 두 장면. 기록은 kind "final".

    cell_ids: None 이면 모든 셀의 고정된 현재 버전, 아니면 그 셀들 (고정 전이 있으면 UnfrozenCellError,
              버린 셀이 있으면 DroppedCellError).
    root: 데이터 루트 (기본 sim/data). config_dir: 설정 폴더 (기본 sim/). cells_path: cells.json (기본 config_dir 안).
    registry_doc: 검사된 등록부 dict (registry.validate_registry 결과) 또는 registry_path.
    methods: {id: entry} 를 직접 줄 수 있다 (기본은 config_dir 의 methods.json). worker 방법은 언제나
             config_dir 의 methods.json 을 읽으므로, worker 방법을 쓰려면 그 파일에 있어야 한다.
    allow_fake: 테스트 대역 방법 허용 (테스트만). swap_reader, worker_options: WorkerClient 에 넘긴다.
    post_composite: 합성 뒤 고리 f(result, geometry, entry) -> result (기본: fake 방법의 드리프트 주입만).
    log: 줄 하나를 받는 함수 (record_lines 의 줄들).
    -> summary dict: kind, faces, cells, planned, ran, ok, failed, retried_failed, records (id 목록),
       skipped ([{face_id, cell, version, reason[, views]}]), methods ({id: {process, pairs, starts, ok, failed}})
    """
    ctx = _setup(config_dir, cells_path, registry_doc, registry_path, methods, strings, font_path, root)
    faces = registry.approved_rated_faces(ctx["registry"])
    return _execute(ctx, FINAL, faces, cell_ids, allow_fake, swap_reader, worker_options, post_composite, log)


def run_tune(cell_ids=None, *, root=None, config_dir=None, cells_path=None, registry_doc=None,
             registry_path=None, methods=None, allow_fake=False, swap_reader=None, worker_options=None,
             post_composite=None, strings=None, font_path=None, log=None):
    """조율 실행: 조율 얼굴(설정 tuning_face) 하나 x 고정 전, 버리지 않은 셀 (현재 버전), 두 장면.

    cell_ids: None 이면 고정 전이고 버리지 않은 모든 셀, 아니면 그 셀들 (고정된 셀이 있으면 FrozenCellError,
              버린 셀이 있으면 DroppedCellError). 조율 얼굴에 맞지 않는 셀은 건너뛴다 (skipped 에 fit 상태).
    돌릴 때마다 kind "tuning" 기록을 새로 더한다 (옛 조율 기록은 그대로). 인자는 run_batch 와 같다.
    -> summary dict (run_batch 와 같은 모양) + "tuning_face"
    """
    ctx = _setup(config_dir, cells_path, registry_doc, registry_path, methods, strings, font_path, root)
    tuning_face = ctx["settings"]["tuning_face"]
    faces = [f for f in registry.approved_rated_faces(ctx["registry"]) if f["id"] == tuning_face]
    if not faces:
        raise NoTuningFaceError(tuning_face)
    summary = _execute(ctx, TUNING, faces, cell_ids, allow_fake, swap_reader, worker_options, post_composite, log)
    summary["tuning_face"] = tuning_face
    return summary

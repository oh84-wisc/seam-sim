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

편집 LoRA 셀 (방법의 edit_lora 가 true, ADR 0008):
- 셀의 lora_checkpoint 나 lora_strength 가 아직 null 이면 조율도 일괄 실행도 돌리지 않고 건너뛴다
  (skipped "lora_not_set", missing 에 비어 있는 필드 이름, error_key "error.E_LORA_NOT_SET").
- 값이 있으면 worker 를 그 셀의 lora 옵션 {folder, file, strength, visible_change} 로 시작한다.
  worker 는 (방법, 체크포인트, 강도) 하나마다 하나: 설정이 바뀌면 앞 worker 를 닫고 새로 시작한다.
- 장면 기록의 notes 에 lora_folder, lora_file, lora_strength 를 적는다 (어떤 LoRA 를 얼마나 세게 썼는지).
- 조율 훑기 (run_tune 의 lora_sweep, 이야기 35): LoRA 셀 하나를 여러 (체크포인트, 강도) 설정으로 한 번에 돌린다.
  설정 하나 = 조율 항목(기록) 하나, 두 장면. 시드는 장면별 규칙 그대로라 설정만 다르다. cells.json 은 바꾸지 않는다
  (고른 설정은 나중에 주인이 change_lora 로 적는다). 같은 설정, 같은 두 프롬프트의 ok 조율 기록이 이미 있으면
  그 설정은 건너뛴다 (skipped "done"); 설정이 하나라도 다르면 건너뛰지 않는다. 훑기가 아닌 조율은 예전처럼 언제나 더한다.

실제 인물 얼굴 실행 (run_real, 명령 real-batch, ADR 0017):
- role real 이고 승인된 얼굴 하나에서만 돈다 (샘플 얼굴(rated)이나 없는 얼굴이면 NotRealFaceError).
  batch 와 tune 은 approved_rated_faces (rated 만) 를 쓰므로 real 얼굴을 절대 고르지 않는다.
- 셀을 고르지 않으면: 보이는 변화마다 요약(summary.chosen_methods)의 선택된 방법의 현재 셀 하나.
  셀을 고르면(--cells): 그 셀들만. 고른 셀 중 고정 전이면 UnfrozenCellError, 버린 셀이면 DroppedCellError,
  방법의 작업용 사본 run_locally 가 true 가 아니면 NotLocalCellError: 아무것도 만들지 않는다.
  선택된 방법 셀이 이 규칙에 걸리면 그 변화만 건너뛴다 (skipped "unfrozen" / "not_run_locally").
  run_locally 가 true 인 방법만 돌리므로 사진은 이 컴퓨터 밖(API, Colab)으로 절대 나가지 않는다.
- 얼굴에 있는 장면만 만든다 (registry.face_views): 정면만 있는 얼굴은 정면 그림만.
- 맞지 않는 변화는 건너뛴다 (기록 없음). 나머지 규칙(시드, 드리프트 재시도 한 번, 파일 저장, 이어 하기)은
  일괄 실행과 같다. 기록은 kind "real", 얼굴 x 셀 버전마다 하나.
- 원본의 라벨 띠는 label.real_original (실제 사진), 예시 그림은 label.result 그대로. 임시 예시(placeholder)는 쓰지 않는다.
- 장면 그림 하나마다 벽시계 시간(time.monotonic)을 재서 장면 기록 notes.wall_seconds 에 적고,
  얼굴 하나 전체 시간(모델 준비 포함)과 함께 summary["timing"] 과 콘솔에 보여 준다.

화면에 보이는 글자는 strings.json 에만 있다. 여기 오류 문장(영어)은 콘솔용이고, error_key 로 strings 키를 준다.
"""
import os
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

from simulator import cells as cells_mod
from simulator import compose, config, face_input, fit, labels, manifest, paths, regions, registry
from simulator.methods import base

TUNING = manifest.TUNING
FINAL = manifest.FINAL
REAL = manifest.REAL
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
SKIP_LORA_NOT_SET = "lora_not_set"   # LoRA 셀의 체크포인트나 강도가 아직 null
SKIP_NO_CHOSEN = "no_chosen_method"  # real-batch: 그 보이는 변화에 선택된 방법이 아직 없다
LORA_NOT_SET_KEY = "error.E_LORA_NOT_SET"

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


class LoraSweepError(RunnerError):
    """조율 훑기(lora_sweep)를 시작할 수 없다: 셀이 하나가 아님, LoRA 셀이 아님, 값이 틀림 등.

    아무것도 만들지 않는다. 셀에 비어 있는 값을 채워 써야 하는데 그 값이 null 이면 error.E_LORA_NOT_SET."""

    def __init__(self, message, error_key="error.E_CONFIG", missing=None):
        self.error_key = error_key
        self.missing = list(missing or [])
        super().__init__(message)


class NotRealFaceError(RunnerError):
    """real-batch 는 승인된 role real 얼굴에서만 돈다 (샘플 얼굴, 없는 얼굴, 승인 전 얼굴은 거절)."""
    error_key = "error.E_UNKNOWN_FACE"

    def __init__(self, face_id, why):
        self.face_id = face_id
        super().__init__("refusing to run real-batch on %r: %s (real-batch only runs on an approved face with role "
                         "real)" % (face_id, why))


class RealUnfrozenCellError(UnfrozenCellError):
    """real-batch 에 고정 전 셀을 골랐다."""

    def __init__(self, cell_ids):
        self.cells = list(cell_ids)
        RunnerError.__init__(self, "refusing to run unfrozen cell(s) on a real face: %s (freeze them first)"
                             % ", ".join(self.cells))


class NotLocalCellError(RunnerError):
    """real-batch 에 run_locally 가 true 가 아닌 방법의 셀을 골랐다 (실제 사진은 이 컴퓨터 밖으로 나가지 않는다)."""
    error_key = "error.E_CONFIG"

    def __init__(self, cell_ids):
        self.cells = list(cell_ids)
        super().__init__("refusing to run cell(s) %s on a real face: the method's run_locally is not true in the "
                         "working methods.json (a real photo only goes to methods measured to run on this Mac)"
                         % ", ".join(self.cells))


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


def _has_both_inputs(ctx, face_id, face=None):
    """두 장면 얼굴 입력이 모두 있고, 둘 다 등록부의 그 장면 그림에서 만들어졌으면 True.

    face: 등록부 항목 (없으면 ctx 의 등록부에서 찾는다). 장면마다 meta 의 image_sha256 이 등록부 해시와
    같아야 한다 (face_input.face_input_matches). 다른 그림의 옛 얼굴 입력은 쓰지 않는다 (이야기 30).
    """
    return _input_state(ctx, face_id, face)[0]


def _input_state(ctx, face_id, face=None):
    """-> (쓸 수 있음 True/False, 다른 그림에서 만든(stale) 장면 목록).

    입력이 아예 없는 장면은 stale 목록에 넣지 않는다 (그냥 "얼굴 입력 없음")."""
    if face is None:
        face = ctx["registry"]["faces"].get(face_id)
    # 얼굴에 있는 장면만 본다 (정면만 있는 얼굴은 정면 입력 하나)
    views = registry.face_views(face) if face is not None else VIEWS
    if not all(face_input.face_input_exists(face_id, ctx["root"], view=v) for v in views):
        return False, []
    stale = []
    for v in views:
        expected = face["views"][v]["image_sha256"] if face is not None else None
        if not face_input.face_input_matches(face_id, v, expected, ctx["root"]):
            stale.append(v)
    return not stale, stale


def _skip(face_id, cell, reason, **extra):
    return dict({"face_id": face_id, "cell": cell["cell"], "version": cell["version"], "reason": reason}, **extra)


# ---------------- 편집 LoRA 셀 ----------------
def lora_missing(cell):
    """LoRA 셀에서 아직 null 인 LoRA 필드 이름 목록 (LoRA 셀이 아니면 빈 목록)."""
    if not cells_mod.is_lora_cell(cell):
        return []
    return [k for k in cells_mod.LORA_FIELDS if cell.get(k) is None]


def lora_option(cell):
    """셀의 worker lora 옵션 {folder, file, strength, visible_change}. LoRA 셀이 아니면 None.

    체크포인트나 강도가 null 이면 ValueError (그런 셀은 _choose_cells 가 미리 건너뛴다)."""
    if not cells_mod.is_lora_cell(cell):
        return None
    missing = lora_missing(cell)
    if missing:
        raise ValueError("cell %s has no LoRA %s yet" % (cell["cell"], ", ".join(missing)))
    ck = cell["lora_checkpoint"]
    return {"folder": ck["folder"], "file": ck["file"], "strength": cell["lora_strength"],
            "visible_change": cell["visible_change"]}


def lora_notes(cell):
    """기록 notes 에 더할 LoRA 메모 (LoRA 셀이 아니면 빈 dict)."""
    opt = lora_option(cell)
    if opt is None:
        return {}
    return {"lora_folder": opt["folder"], "lora_file": opt["file"], "lora_strength": opt["strength"]}


def sweep_settings(cell, lora_sweep):
    """훑기 설정 목록을 셀에 맞춰 확정한다. -> [(체크포인트 dict, 강도), ...] (같은 설정은 한 번만).

    lora_sweep: [(체크포인트 {folder, file} 또는 None, 강도 또는 None), ...]. None 은 "셀의 지금 값을 쓴다".
    셀이 LoRA 셀이 아니거나, 값이 틀리거나, 채워야 할 셀의 지금 값이 null 이면 LoraSweepError."""
    if not cells_mod.is_lora_cell(cell):
        raise LoraSweepError("cell %s is not an edit LoRA cell; --lora-strength / --lora-checkpoint only work "
                             "with one LoRA cell" % cell["cell"])
    if not lora_sweep:
        raise LoraSweepError("the LoRA sweep is empty")
    out = []
    for ck, st in lora_sweep:
        missing = []
        if ck is None:
            ck = cell.get("lora_checkpoint")   # 체크포인트를 안 주면 셀의 지금 체크포인트
            if ck is None:
                missing.append("lora_checkpoint")
        if st is None:
            st = cell.get("lora_strength")     # 강도를 안 주면 셀의 지금 강도
            if st is None:
                missing.append("lora_strength")
        if missing:
            raise LoraSweepError("cell %s has no %s yet; give it in the sweep (--lora-checkpoint / --lora-strength) "
                                 "or set it with change_lora" % (cell["cell"], ", ".join(missing)),
                                 error_key=LORA_NOT_SET_KEY, missing=missing)
        problem = config.lora_checkpoint_problem(ck)
        if problem is not None:
            raise LoraSweepError("LoRA checkpoint %r: %s" % (ck, problem))
        problem = config.lora_strength_problem(st)
        if problem is not None:
            raise LoraSweepError("LoRA strength %r: %s" % (st, problem))
        setting = ({"folder": ck["folder"], "file": ck["file"]}, st)
        if setting not in out:
            out.append(setting)
    return out


def _sweep_cells(cell, settings):
    """훑기 설정마다 셀의 사본을 만든다 (메모리에서만; cells.json 은 그대로). 사본 하나 = 조율 항목 하나."""
    return [dict(cell, lora_checkpoint=dict(ck), lora_strength=st) for ck, st in settings]


def _same_setting_done(doc, face_id, cell):
    """같은 얼굴, 셀 버전, 두 프롬프트, LoRA 설정의 ok 조율 기록이 이미 있으면 True (훑기 다시 하기를 건너뜀)."""
    want = lora_notes(cell)
    # 현재 기록만 본다: 보관된 얼굴의 기록은 같은 설정이어도 새 얼굴에서 다시 돌려야 한다
    for r in manifest.current_records(doc):
        if (r["kind"] != TUNING or r["status"] != manifest.OK or r["face_id"] != face_id
                or r["cell"] != cell["cell"] or r["cell_version"] != cell["version"]):
            continue
        same = True
        for v in VIEWS:
            vr = r["views"][v]
            notes = vr.get("notes") or {}
            if vr.get("edit_prompt") != cells_mod.prompt_for(cell, v):
                same = False
            elif any(notes.get(k) != want[k] for k in want):
                same = False   # 체크포인트나 강도가 다르면 다른 조율 항목
        if same:
            return True
    return False


def _choose_cells(ctx, cell_ids, kind, sweep=None):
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
        missing = lora_missing(c)
        if ctx["methods"][c["method"]]["run_locally"] is False:
            # run_locally false = 이 컴퓨터에서 돌리지 않기로 한 방법. null(아직 안 잼)은 돌린다.
            skipped.append(_skip(None, c, SKIP_NOT_RUN_LOCALLY))
        elif sweep is not None:
            # 조율 훑기: 설정마다 셀 사본 하나 (셀에 비어 있는 값이 있어도 훑기 값으로 채웠다)
            out.extend(_sweep_cells(c, sweep_settings(c, sweep)))
        elif missing:
            # LoRA 체크포인트나 강도가 아직 없다: 어떤 LoRA 를 쓸지 모르니 돌리지 않는다
            skipped.append(_skip(None, c, SKIP_LORA_NOT_SET, missing=missing, error_key=LORA_NOT_SET_KEY))
        else:
            out.append(c)
    return out, skipped


def _region_checks(ctx, face_id, vc_ids, views=VIEWS):
    """얼굴 하나의 (있는) 장면 부위 범위 검사 (regions.check_face_views). 한 장면이라도 밖이면 그 변화 전체가 밖."""
    lms, sizes = {}, {}
    for v in views:
        fi = _face_input(ctx, face_id, v)
        lms[v] = fi["landmarks"]
        sizes[v] = fi["image"].shape[:2]
    vcs = {vc_id: ctx["visible_changes"][vc_id] for vc_id in vc_ids}
    return regions.check_face_views(vcs, lms, sizes, ctx["settings"]["profile_widen_frac_of_W"])


def _plan(ctx, faces, chosen, log=None):
    """짝 목록을 만든다. 방법 순서(methods.json 순서) -> 얼굴 순서 -> 셀 순서로 정렬해 방법별로 묶는다.

    log: 줄 하나를 받는 함수. 얼굴 입력이 다른 그림에서 만들어졌으면 그 얼굴, 장면을 알린다 (없으면 print)."""
    pairs, skipped = [], []
    vc_ids = list(dict.fromkeys(c["visible_change"] for c in chosen))
    say = log if log is not None else print
    for face in faces:
        fid = face["id"]
        fviews = registry.face_views(face)   # 이 얼굴에 있는 장면들
        has_input, stale = _input_state(ctx, fid, face)
        if stale and chosen:
            # 옛 얼굴 입력: 그 장면 그림이 등록부 해시와 다르다. 얼굴마다 한 번씩 알린다 (영어 콘솔 문장)
            for v in stale:
                say("face input for %s %s is from a different image; run intake again" % (fid, v))
        checks = None
        for c in chosen:
            vc_id = c["visible_change"]
            f = fit.fit_one(face, vc_id, ctx["visible_changes"][vc_id])
            if f["state"] != fit.FITS:
                skipped.append(_skip(fid, c, f["state"]))
                continue
            if not has_input:
                # stale: 얼굴 입력은 있지만 다른 그림에서 만들었다 (views = 그 장면들)
                extra = {"stale": True, "views": list(stale)} if stale else {}
                skipped.append(_skip(fid, c, SKIP_NO_FACE_INPUT, **extra))
                continue
            if checks is None:
                checks = _region_checks(ctx, fid, vc_ids, fviews)
            chk = checks[vc_id]
            if chk["status"] != regions.OK:
                skipped.append(_skip(fid, c, SKIP_REGION, views=list(chk["out_of_bounds_views"])))
                continue
            pairs.append({"face_id": fid, "cell": c, "views": fviews})
    order = {mid: i for i, mid in enumerate(ctx["methods"])}
    pairs.sort(key=lambda p: order[p["cell"]["method"]])   # 안정 정렬: 같은 방법 안에서는 얼굴, 셀 순서 유지
    return pairs, skipped


# ---------------- 방법 실행기 (같은 프로세스 / worker) ----------------
class StartFailed(Exception):
    """방법을 준비하지 못했다. detail: 짧은 코드.

    error_key / params: 준비 오류에 strings.json 키가 있으면 그 키와 값 (예: error.E_LORA_MISSING, {"file": ..}).
    없으면 None / {}. 장면 기록의 notes 에 그대로 적어서 나중에 화면이 문장을 만들 수 있게 한다."""

    def __init__(self, detail, message, error_key=None, params=None):
        super().__init__(message)
        self.detail = detail
        self.message = message
        self.error_key = error_key
        self.params = dict(params or {})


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
            self.failed = StartFailed("prepare_failed", "%s: %s" % (type(e).__name__, str(e)[:300]),
                                      getattr(e, "error_key", None), getattr(e, "params", None))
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

    def __init__(self, method_id, settings, config_dir, allow_fake, swap_reader, tmp_root, options, lora=None):
        from simulator import worker   # worker 를 쓰는 방법이 있을 때만 불러온다
        self.worker = worker
        self.method_id = method_id
        self.lora = lora   # LoRA 셀이면 {folder, file, strength, visible_change}, 아니면 None
        opts = dict(options or {})
        if lora is not None:
            opts["lora"] = lora   # 이 worker 는 이 LoRA 설정 하나만 쓴다
        self.client = worker.WorkerClient(method_id, settings, config_dir=config_dir, swap_reader=swap_reader,
                                          allow_fake=allow_fake, tmp_root=tmp_root, **opts)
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
            # strings 키(error_key)와 값(params)도 함께 넘긴다 (LoRA 준비 실패를 화면에 보여 줄 때 쓴다)
            self.failed = StartFailed("worker_start", str(e), getattr(e, "error_key", None),
                                      getattr(e, "params", None))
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


def _save_files(ctx, record_id, done, vc, original_label="original"):
    """장면마다 라벨 붙은 예시 그림, 라벨 붙은 원본, 윤곽선 원본을 저장한다 (모두 원래 크기).

    done: {장면: {"original", "result", "lm"}} (만든 장면만). 하나라도 실패하면 이미 쓴 파일(모든 장면)을 지우고 _SaveFailed.
    original_label: 원본에 붙일 라벨 종류. 샘플 얼굴은 "original" (AI로 생성한 얼굴), real 얼굴은
        "real_original" (실제 사진). 예시 그림은 언제나 "result".
    -> {장면: {"illustration", "original", "overlay"}}: 데이터 루트 기준 상대 경로.
    """
    root, strings, font = ctx["root"], ctx["strings"], ctx["font"]
    written, out = [], {}
    view = FRONT
    try:
        for view in [v for v in VIEWS if v in done]:
            d = done[view]
            # 윤곽선은 그 장면의 부위. 측면도 넓히지 않은 부위로 그린다 (사용자에게 보이는 그림)
            outline = regions.draw_shown_outline(d["original"], vc, d["lm"], view)
            images = {
                "illustration": labels.add_label(d["result"], "result", strings, font=font)[0],
                "original": labels.add_label(d["original"], original_label, strings, font=font)[0],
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
    extra_notes = lora_notes(cell)   # LoRA 셀이면 어떤 체크포인트를 어떤 강도로 썼는지

    def fields(seed, attempts, r=None, dc=None):
        r, dc = r or {}, dc or {}
        notes = r.get("notes")
        if extra_notes:
            notes = dict(notes or {}, **extra_notes)
        return dict(edit_prompt=prompt, seed=seed, attempts=attempts,
                    change_inside_mean=dc.get("change_inside_mean"), drift_outside_mean=dc.get("drift_outside_mean"),
                    gen_seconds=r.get("gen_seconds"), peak_rss_mb=r.get("peak_rss_mb"),
                    gpu_mem_peak_mb=r.get("gpu_mem_peak_mb"), notes=notes)

    def failed(reason, code, message, seed, attempts, r=None, dc=None):
        # detail 맨 앞에 장면 이름: 어느 장면이 실패했는지 보인다
        return {"ok": False, "reason": reason, "detail": "%s:%s" % (view, code or reason),
                "message": "%s: %s" % (view, message), "view": fields(seed, attempts, r, dc)}

    # 준비 (방법별 한 번; worker 가 끝났으면 다시 시작; 실패하면 이 장면은 failed / error)
    try:
        runner.ensure()
    except StartFailed as e:
        # 아무것도 만들지 않았으니 시드 없음. strings 키가 있으면 notes 에 적는다
        start_r = {"notes": {"error_key": e.error_key, "params": e.params}} if e.error_key else None
        return failed(REASON_ERROR, e.detail, e.message, None, 0, start_r)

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

    정면 -> 측면 순서. 한 장면이라도 실패하면 failed 기록 (그 장면의 이유), 파일은 하나도 남기지 않는다.
    pair["views"]: 그 얼굴에 있는 장면들 (없으면 두 장면). 정면만 있는 얼굴은 정면만 만들고 기록에도 정면만 적는다.
    kind "real": 장면 그림 하나마다 벽시계 시간(초)을 notes.wall_seconds 에 적고, 원본 라벨은 실제 사진 라벨이다."""
    cell = pair["cell"]
    vc = ctx["visible_changes"][cell["visible_change"]]
    record_id = manifest.new_id(doc)
    fviews = tuple(pair.get("views") or VIEWS)
    shared = dict(face_id=pair["face_id"], visible_change=cell["visible_change"], method=cell["method"],
                  cell=cell["cell"], cell_version=cell["version"], kind=kind, record_id=record_id)
    if fviews != VIEWS:
        shared["face_views"] = fviews   # 두 장면이 아닌 얼굴만: 기록에 있는 장면만 적는다
    clock = ctx.get("clock") or time.monotonic
    # 아직 돌리지 않은 장면도 그 장면 프롬프트는 적어 둔다
    views = {v: {"edit_prompt": cells_mod.prompt_for(cell, v)} for v in fviews}
    done = {}
    for view in fviews:
        started = clock()
        out = _run_view(ctx, pair, runner, view, post_composite)
        views[view] = out["view"]
        if kind == REAL:
            # 장면 그림 하나의 벽시계 시간 (준비, 생성, 합성, 드리프트 검사 포함; 저장은 빼고)
            views[view]["notes"] = dict(views[view].get("notes") or {}, wall_seconds=round(clock() - started, 3))
        if not out["ok"]:
            # 이 장면이 실패: 다음 장면은 부르지 않는다
            return manifest.make_record(doc, status=manifest.FAILED, reason=out["reason"], detail=out["detail"],
                                        message=out["message"], views=views, **shared)
        done[view] = out
    # 두 장면 모두 ok: 이제야 파일을 저장한다
    try:
        files = _save_files(ctx, record_id, done, vc,
                            original_label=labels.REAL_ORIGINAL if kind == REAL else "original")
    except _SaveFailed as e:
        return manifest.make_record(doc, status=manifest.FAILED, reason=REASON_ERROR, detail="%s:save" % e.view,
                                    message="%s: %s" % (e.view, e), views=views, **shared)
    for view in fviews:
        views[view]["files"] = files[view]
    return manifest.make_record(doc, status=manifest.OK, views=views, **shared)


def record_lines(rec):
    """기록 하나를 콘솔 줄로: 첫 줄은 짝, 그다음 장면마다 한 줄 (상태, 시드, 시도 횟수, 드리프트)."""
    lines = ["%s %s %s v%d: %s%s" % (rec["kind"], rec["face_id"], rec["cell"], rec["cell_version"], rec["status"],
                                     "" if rec["reason"] is None else " (%s)" % rec["reason"])]
    # LoRA 기록이면 어떤 설정이었는지 콘솔(주인용)에만 덧붙인다: 훑기 항목끼리 구별된다
    ln = rec["views"][FRONT].get("notes") or {}
    if ln.get("lora_file") is not None:
        lines[0] += " [LoRA %s/%s, strength %s]" % (ln.get("lora_folder"), ln["lora_file"], ln.get("lora_strength"))
    for v in manifest.record_views(rec):   # 기록에 있는 장면만 (정면만 있는 얼굴은 정면 한 줄)
        vr = rec["views"][v]
        st = manifest.view_status(rec, v)
        line = "  %-8s %-8s seed %s, attempts %d" % (v, st, vr["seed"], vr["attempts"])
        if vr["drift_outside_mean"] is not None:
            line += ", drift outside %.4f" % vr["drift_outside_mean"]
        wall = (vr.get("notes") or {}).get("wall_seconds")
        if wall is not None:
            line += ", %.1f s" % wall   # real 기록: 이 장면 그림 하나의 벽시계 시간
        if st == manifest.VIEW_FAILED:
            line += " [%s] %s" % (rec["detail"], rec["message"] or "")
        lines.append(line.rstrip())
    return lines


# ---------------- 실행 ----------------
def _execute(ctx, kind, faces, cell_ids, allow_fake, swap_reader, worker_options, post_composite, log,
             sweep=None, preselected=None):
    """preselected: (셀 목록, 건너뛴 목록) 을 미리 골랐으면 (real-batch) 그대로 쓴다. 없으면 _choose_cells."""
    if preselected is not None:
        chosen, skipped = list(preselected[0]), list(preselected[1])
    else:
        chosen, skipped = _choose_cells(ctx, cell_ids, kind, sweep)
    pairs, sk = _plan(ctx, faces, chosen, log)
    skipped += sk
    root = ctx["root"]
    doc = manifest.load(root)
    todo, retried_failed = [], 0
    for p in pairs:
        c = p["cell"]
        skip_reason = None
        if kind in (FINAL, REAL):
            # final, real 만 이어 하기: 조율(tuning)은 돌릴 때마다 새 기록을 더한다
            # 현재 기록만 본다: 보관된 얼굴의 final 기록은 새 final 을 막지 않는다 (put 도 그 기록을 바꾸지 않는다)
            # real 은 real 기록만 본다 (kind 가 짝 열쇠에 들어 있어 final 기록과 섞이지 않는다)
            old = manifest.find_pair(doc, p["face_id"], c["visible_change"], c["method"], c["version"], kind,
                                     current_only=True)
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
        elif sweep is not None and _same_setting_done(doc, p["face_id"], c):
            # 조율 훑기만: 같은 설정의 ok 조율 기록이 이미 있으면 다시 만들지 않는다
            skip_reason = SKIP_DONE
        if skip_reason is not None:
            skipped.append(_skip(p["face_id"], c, skip_reason, **_sweep_extra(c, sweep)))
        else:
            todo.append(p)
    # 훑기면 같은 셀 사본이 여럿이다: summary 의 cells 에는 한 번만 적는다
    cell_list = list(dict.fromkeys((c["cell"], c["version"]) for c in chosen))
    summary = {"kind": kind, "faces": [f["id"] for f in faces],
               "cells": [{"cell": cid, "version": ver} for cid, ver in cell_list],
               "planned": len(pairs), "ran": 0, "ok": 0, "failed": 0, "retried_failed": retried_failed,
               "records": [], "skipped": skipped, "methods": {}}
    # 방법별로 묶어서 돈다 (todo 는 이미 방법 순서로 정렬돼 있다).
    # LoRA 방법은 (방법, 체크포인트, 강도) 마다 따로 묶는다: 묶음 하나 = worker 하나.
    groups = {}
    for p in todo:
        opt = lora_option(p["cell"])
        key = (p["cell"]["method"],) if opt is None else \
            (p["cell"]["method"], opt["folder"], opt["file"], opt["strength"], opt["visible_change"])
        groups.setdefault(key, []).append(p)
    tmp_root = paths.data_root(root) / ".worker_tmp"
    for key, group in groups.items():
        mid = key[0]
        entry = ctx["methods"][mid]
        lora = lora_option(group[0]["cell"])
        hook = post_composite if post_composite is not None else _default_post_composite(entry)
        if entry["process"] == "in_process":
            # 같은 프로세스 방법은 LoRA 설정을 방법 항목의 "lora" 로 받는다 (worker 와 같은 모양)
            runner = InProcessRunner(mid, entry if lora is None else dict(entry, lora=lora), ctx["settings"],
                                     allow_fake)
        else:
            tmp_root.mkdir(parents=True, exist_ok=True)
            runner = WorkerRunner(mid, ctx["settings"], ctx["config_dir"], allow_fake, swap_reader, tmp_root,
                                  worker_options, lora=lora)
        # 같은 방법의 묶음이 여럿이면 (LoRA 설정이 여럿) 숫자를 더한다
        info = summary["methods"].setdefault(mid, {"process": entry["process"], "pairs": 0, "starts": 0, "ok": 0,
                                                   "failed": 0})
        info["pairs"] += len(group)
        starts_before = info["starts"]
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
                if kind == REAL:
                    # 장면 그림 하나마다 걸린 시간 (기록 notes.wall_seconds 에서 읽는다)
                    for v in manifest.record_views(rec):
                        sec = (rec["views"][v].get("notes") or {}).get("wall_seconds")
                        if sec is not None:
                            summary.setdefault("illustrations", []).append(
                                {"record": rec["id"], "face_id": rec["face_id"], "cell": rec["cell"],
                                 "version": rec["cell_version"], "view": v, "status": manifest.view_status(rec, v),
                                 "seconds": sec})
        finally:
            info["starts"] = starts_before + runner.starts
            runner.close()   # 다음 묶음(다른 LoRA 설정)으로 가기 전에 이 worker 를 닫는다
    if tmp_root.is_dir():
        try:
            tmp_root.rmdir()
        except OSError:
            pass
    return summary


def _sweep_extra(cell, sweep):
    """훑기의 건너뛴 항목에 어떤 설정이었는지 더한다 (콘솔과 summary 용; 기록에는 들어가지 않는다)."""
    return {"lora": lora_notes(cell)} if sweep is not None else {}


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
             post_composite=None, strings=None, font_path=None, log=None, lora_sweep=None):
    """조율 실행: 조율 얼굴(설정 tuning_face) 하나 x 고정 전, 버리지 않은 셀 (현재 버전), 두 장면.

    cell_ids: None 이면 고정 전이고 버리지 않은 모든 셀, 아니면 그 셀들 (고정된 셀이 있으면 FrozenCellError,
              버린 셀이 있으면 DroppedCellError). 조율 얼굴에 맞지 않는 셀은 건너뛴다 (skipped 에 fit 상태).
    돌릴 때마다 kind "tuning" 기록을 새로 더한다 (옛 조율 기록은 그대로). 인자는 run_batch 와 같다.
    lora_sweep: 조율 훑기 [(체크포인트 {folder, file} 또는 None, 강도 또는 None), ...] (이야기 35).
        cell_ids 에 LoRA 셀이 딱 하나 있어야 한다 (아니면 LoraSweepError, 아무것도 만들지 않음).
        None 값은 셀의 지금 값으로 채운다 (그 값이 null 이면 LoraSweepError, error.E_LORA_NOT_SET).
        설정마다 조율 기록 하나 (두 장면). 같은 설정, 같은 프롬프트의 ok 조율 기록이 있으면 skipped "done".
        훑기는 cells.json 을 바꾸지 않는다.
    -> summary dict (run_batch 와 같은 모양) + "tuning_face" (+ 훑기면 "lora_sweep": [{lora_folder, lora_file,
       lora_strength}, ...] 확정된 설정 순서대로)
    """
    if lora_sweep is not None:
        ids = list(dict.fromkeys(cell_ids or []))
        if len(ids) != 1:
            raise LoraSweepError("--lora-strength / --lora-checkpoint need exactly one named LoRA cell (got %d)"
                                 % len(ids))
        lora_sweep = list(lora_sweep)
    ctx = _setup(config_dir, cells_path, registry_doc, registry_path, methods, strings, font_path, root)
    tuning_face = ctx["settings"]["tuning_face"]
    faces = [f for f in registry.approved_rated_faces(ctx["registry"]) if f["id"] == tuning_face]
    if not faces:
        raise NoTuningFaceError(tuning_face)
    summary = _execute(ctx, TUNING, faces, cell_ids, allow_fake, swap_reader, worker_options, post_composite, log,
                       sweep=lora_sweep)
    summary["tuning_face"] = tuning_face
    if lora_sweep is not None:
        cell = cells_mod.current_cells(ctx["cells"])[cell_ids[0]]
        summary["lora_sweep"] = [lora_notes(c) for c in _sweep_cells(cell, sweep_settings(cell, lora_sweep))]
    return summary


# ---------------- 실제 인물 얼굴: real-batch (ADR 0017) ----------------
def _real_face(ctx, face_id):
    """real-batch 를 돌릴 얼굴 항목. 승인된 role real 얼굴이 아니면 NotRealFaceError."""
    face = registry.get_face(ctx["registry"], face_id)
    if face is None:
        raise NotRealFaceError(face_id, "no such face in the registry")
    if face["role"] != registry.ROLE_REAL:
        # 샘플 얼굴(rated)은 batch / tune 으로만 돈다
        raise NotRealFaceError(face_id, "its role is %s, not real" % face["role"])
    if face not in registry.approved_real_faces(ctx["registry"]):
        raise NotRealFaceError(face_id, "it is not approved (status %s)" % face["status"])
    return face


def _runs_locally(ctx, cell):
    """방법의 (작업용 사본) run_locally 가 정확히 true 일 때만 True. null(아직 안 잼)도 False."""
    return ctx["methods"][cell["method"]].get("run_locally") is True


def _ratings_path(root):
    """평가 파일 경로: 백엔드(backend.resolve_paths)와 같은 규칙.

    기본 데이터 루트(sim/data)면 sim/results/ratings.json, 다른 데이터 루트면 <root>/ratings.json.
    (예전에는 늘 <root>/ratings.json 을 읽어서, 기본 루트에서는 평가가 하나도 없는 것으로 보였다.)"""
    r = Path(paths.data_root(root))
    if r.resolve() == Path(paths.DEFAULT_DATA_ROOT).resolve():
        return paths.DEFAULT_RATINGS_PATH
    return paths.ratings_path(r)


def _chosen_cells_from_summary(ctx):
    """요약(summary.chosen_methods)의 보이는 변화마다 선택된 방법 -> {vc id: 그 (vc, 방법) 의 현재 셀 또는 None}.

    요약은 final 기록과 final 평가만 센다 (real 기록, real 평가는 세지 않는다)."""
    # 필요할 때만 불러온다 (요약은 평가 파일도 읽는다). 둘 다 API 나 Colab 을 부르지 않는다
    from simulator import ratings as ratings_mod
    from simulator import summary as summary_mod
    reg = ctx["registry"]
    has, reg_status = summary_mod.face_status(reg, ctx["visible_changes"], ctx["root"], ctx["settings"])
    s = summary_mod.summarize(registry_doc=reg, visible_changes=ctx["visible_changes"], methods=ctx["methods"],
                              cells=ctx["cells"], records=manifest.load(ctx["root"]),
                              ratings_doc=ratings_mod.load(path=_ratings_path(ctx["root"])), face_inputs=has,
                              region_status=reg_status, settings=ctx["settings"])
    cur = cells_mod.current_cells(ctx["cells"])
    out = {}
    for vc_id, mid in summary_mod.chosen_methods(s).items():
        match = [c for c in cur.values() if c["visible_change"] == vc_id and c["method"] == mid] if mid else []
        out[vc_id] = match[0] if match else None
    return out


def _real_cells(ctx, face, cell_ids, chosen):
    """real-batch 로 돌릴 셀 목록과 건너뛴 목록.

    cell_ids 를 주면 그 셀들만: 모르는 셀, 버린 셀, 고정 전 셀, run_locally 가 true 가 아닌 방법의 셀이 하나라도 있으면
    오류 (아무것도 만들지 않는다). 안 주면 보이는 변화마다 선택된 방법의 현재 셀 (chosen 또는 요약에서):
    맞지 않는 변화는 건너뛰고(기록 없음), 돌릴 수 없는 셀은 그 변화만 건너뛴다.
    """
    fid = face["id"]
    skipped = []
    cur = cells_mod.current_cells(ctx["cells"])
    if cell_ids is not None:
        unknown = [c for c in cell_ids if c not in cur]
        if unknown:
            raise UnknownCellError(unknown)
        picked = [cur[c] for c in dict.fromkeys(cell_ids)]
        dropped = [c["cell"] for c in picked if cells_mod.is_dropped(c)]
        if dropped:
            raise DroppedCellError(dropped)
        unfrozen = [c["cell"] for c in picked if not c["frozen"]]
        if unfrozen:
            raise RealUnfrozenCellError(unfrozen)
        not_local = [c["cell"] for c in picked if not _runs_locally(ctx, c)]
        if not_local:
            # 이 컴퓨터에서 돈다고 잰 방법만: 실제 사진은 API 나 Colab 으로 절대 보내지 않는다
            raise NotLocalCellError(not_local)
    else:
        if chosen is None:
            chosen = _chosen_cells_from_summary(ctx)
        picked = []
        for vc_id in ctx["visible_changes"]:
            c = chosen.get(vc_id)
            if isinstance(c, str):
                c = cur.get(c)
            if c is None:
                # 선택된 방법이 아직 없는 변화: 그 변화가 이 얼굴에 맞을 때만 알린다
                f = fit.fit_one(face, vc_id, ctx["visible_changes"][vc_id])
                if f["state"] == fit.FITS:
                    skipped.append({"face_id": fid, "cell": vc_id, "version": None, "reason": SKIP_NO_CHOSEN})
                continue
            if cells_mod.is_dropped(c):
                skipped.append(_skip(fid, c, SKIP_DROPPED))
            elif not c["frozen"]:
                skipped.append(_skip(fid, c, SKIP_UNFROZEN))
            elif not _runs_locally(ctx, c):
                skipped.append(_skip(fid, c, SKIP_NOT_RUN_LOCALLY))
            else:
                picked.append(c)
    out = []
    for c in picked:
        missing = lora_missing(c)
        if missing:
            skipped.append(_skip(fid, c, SKIP_LORA_NOT_SET, missing=missing, error_key=LORA_NOT_SET_KEY))
        else:
            out.append(c)
    return out, skipped


def run_real(face_id, cell_ids=None, *, root=None, config_dir=None, cells_path=None, registry_doc=None,
             registry_path=None, methods=None, allow_fake=False, swap_reader=None, worker_options=None,
             post_composite=None, strings=None, font_path=None, log=None, chosen=None, clock=None):
    """실제 인물 얼굴 하나(role real, 승인됨)에 셀을 돌린다. 기록은 kind "real", 얼굴에 있는 장면만.

    face_id: real 얼굴 id (예: real-01). 다른 얼굴이면 NotRealFaceError.
    cell_ids: None 이면 보이는 변화마다 요약의 선택된 방법의 현재 셀. 아니면 그 셀들 (고정되어 있고, 버리지 않았고,
              방법의 run_locally 가 true 여야 한다; 아니면 오류, 아무것도 만들지 않음).
    chosen: (테스트용) 요약 대신 쓸 {vc id: 셀 id 또는 셀 항목 또는 None}.
    clock: (테스트용) 초를 돌려주는 함수 (기본 time.monotonic).
    나머지 인자는 run_batch 와 같다.
    -> summary dict (run_batch 와 같은 모양) + "face_id", "views" (얼굴에 있는 장면),
       "illustrations": [{record, face_id, cell, version, view, status, seconds}] (장면 그림마다 벽시계 초),
       "face_seconds": 얼굴 하나 전체 벽시계 초 (모델 준비 포함), "face_minutes"
    """
    ctx = _setup(config_dir, cells_path, registry_doc, registry_path, methods, strings, font_path, root)
    ctx["clock"] = clock or time.monotonic
    face = _real_face(ctx, face_id)
    selected = _real_cells(ctx, face, None if cell_ids is None else list(cell_ids), chosen)
    started = ctx["clock"]()
    summary = _execute(ctx, REAL, [face], cell_ids, allow_fake, swap_reader, worker_options, post_composite, log,
                       preselected=selected)
    total = round(ctx["clock"]() - started, 3)
    summary.setdefault("illustrations", [])
    summary["face_id"] = face_id
    summary["views"] = list(registry.face_views(face))
    summary["face_seconds"] = total
    summary["face_minutes"] = round(total / 60.0, 2)
    return summary


# ---------------- 만든 얼굴: 셀 하나를 얼굴 하나에 (ADR 0015) ----------------
# 일괄 실행(run_batch)과 같은 장면 단계(_run_view: 시드 규칙, LoRA 옵션, 작업 크기, 합성, 드리프트 검사)를 쓰지만,
# 등록부, 기록(manifest), 데이터 루트의 illustrations/ 폴더는 건드리지 않는다. 파일 저장은 부르는 쪽이 한다.
# 아래 세 함수는 기존 동작을 하나도 바꾸지 않는 "더하기만 한" 입구다.

def cell_context(*, root, config_dir=None, methods=None, strings=None, font_path=None, font=None):
    """만든 얼굴용 실행 설정. root = 얼굴 입력이 있는 폴더 (만든 얼굴의 face_input_root).

    등록부는 읽지 않는다 (만든 얼굴은 등록부에 없다). 셀 목록도 읽지 않는다 (셀 항목을 직접 받는다).
    font: 이미 읽은 글꼴 (없으면 font_path 또는 기본 글꼴을 읽는다).
    """
    vcs = config.load_visible_changes(config.config_path("visible_changes", config_dir))
    if methods is None:
        methods = config.load_methods(config.config_path("methods", config_dir), vcs)
    settings = config.load_settings(config.config_path("settings", config_dir))
    missing = [k for k in V2_SETTINGS if k not in settings]
    if missing:
        raise RunnerError("simulator_config.json lacks %s (simulator v2 settings); re-copy the template"
                          % ", ".join(missing))
    return {"config_dir": config_dir, "visible_changes": vcs, "methods": methods, "settings": settings,
            "cells": [], "registry": {"faces": {}}, "root": root,
            "strings": strings if strings is not None else config.load_strings(),
            "font": font if font is not None else labels.load_font(font_path), "face_inputs": {}}


def open_cell_runner(ctx, cell, *, allow_fake=False, swap_reader=None, worker_options=None, tmp_root=None):
    """셀의 방법을 돌릴 실행기 (InProcessRunner 또는 WorkerRunner). LoRA 셀이면 그 셀의 고정된 LoRA 설정으로.

    일괄 실행과 같은 규칙: 같은 프로세스 방법은 항목의 "lora" 로, worker 방법은 worker 의 lora 옵션으로 받는다.
    다 쓰면 부르는 쪽이 .close() 한다. LoRA 값이 비어 있으면 ValueError (lora_option).
    """
    mid = cell["method"]
    entry = ctx["methods"][mid]
    lora = lora_option(cell)
    if entry["process"] == "in_process":
        return InProcessRunner(mid, entry if lora is None else dict(entry, lora=lora), ctx["settings"], allow_fake)
    tmp = Path(tmp_root) if tmp_root is not None else Path(ctx["root"]) / ".worker_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    return WorkerRunner(mid, ctx["settings"], ctx["config_dir"], allow_fake, swap_reader, tmp, worker_options,
                        lora=lora)


def run_cell_on_face(ctx, cell, face_id, method_runner, *, seed_shift=0, post_composite=None):
    """셀 하나(고정된 설정 그대로)를 얼굴 하나의 두 장면에 돌린다. 파일은 저장하지 않는다.

    seed_shift: 시드 규칙의 base_seed 에 더할 값 (0 = 셀의 시드 규칙 그대로; 자동 확인 재시도는 다른 값).
    post_composite: 합성 뒤 고리 (기본: fake 방법의 드리프트 주입만, 진짜 방법은 없음).
    -> {"ok": bool, "views": {장면: 장면 기록 필드 (edit_prompt, seed, attempts, ...)},
        ok 면 "images": {장면: {"result", "original", "lm"}} (원래 크기 배열),
        실패면 "reason" (drift|error|not_supported), "detail" ("<장면>:<코드>"), "message"}
    정면을 먼저, 그다음 측면. 정면이 실패하면 측면은 부르지 않는다 (_run_pair 와 같다).
    """
    entry = ctx["methods"][cell["method"]]
    hook = post_composite if post_composite is not None else _default_post_composite(entry)
    run_ctx = ctx
    if seed_shift:
        # 시드만 옮긴 설정 사본 (얼굴 입력 캐시는 같이 쓴다)
        run_ctx = dict(ctx, settings=dict(ctx["settings"], base_seed=ctx["settings"]["base_seed"] + int(seed_shift)))
    pair = {"face_id": face_id, "cell": cell}
    views = {v: {"edit_prompt": cells_mod.prompt_for(cell, v)} for v in VIEWS}
    images = {}
    for view in VIEWS:
        out = _run_view(run_ctx, pair, method_runner, view, hook)
        views[view] = out["view"]
        if not out["ok"]:
            return {"ok": False, "views": views, "reason": out["reason"], "detail": out["detail"],
                    "message": out["message"]}
        images[view] = {"result": out["result"], "original": out["original"], "lm": out["lm"]}
    return {"ok": True, "views": views, "images": images}


def labelled_images(ctx, result, original):
    """예시 그림과 원본에 라벨 띠를 붙인다 (일괄 실행의 저장과 같은 라벨). -> {"illustration", "original"} 배열."""
    return {"illustration": labels.add_label(result, "result", ctx["strings"], font=ctx["font"])[0],
            "original": labels.add_label(original, "original", ctx["strings"], font=ctx["font"])[0]}


def write_png(img, path):
    """PNG 를 안전하게 쓴다 (임시 파일 -> os.replace). 만든 얼굴 예시 그림 저장에 쓴다."""
    _write_png(img, path)

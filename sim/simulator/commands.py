"""주인(owner)용 명령: `python -m simulator <명령>` (sim/ 폴더에서 실행).

명령 8개:
  register  등록부에 적힌 샘플 얼굴 파일의 SHA-256 을 적는다 (얼굴 폴더 밖 파일은 거절).
            상태(status), 특징(traits), 주인 확인(owner_checks)은 절대 바꾸지 않는다: 주인이 손으로 고친다.
  intake    승인된 얼굴의 두 장면(정면, 측면)마다 얼굴 입력을 만들고, 두 장면 모두에 부위 윤곽 그림,
            얼굴별 맞음(fit) 표, 특징 시트를 남긴다. 정면을 먼저 모두 처리하고, 그다음 측면을 처리한다.
            --check 는 등록부의 모든 파일(두 장면)을 검사만 한다 (아무것도 쓰지 않는다).
  measure   AI 방법 하나를 조율 얼굴(설정 tuning_face, 예: face-05)의 두 장면(정면, 측면)에서 재어 본다
            (measure.measure). 장면별 초, 메모리, swap 과 판정에 쓰는 값(더 느린 장면의 초, 세션 전체 swap)을 보여 준다.
  tune      조율 얼굴(설정 tuning_face)로 고정 전 셀을 두 장면에서 돌린다 (runner.run_tune).
            --lora-strength / --lora-checkpoint (여러 번 줄 수 있음): LoRA 셀 하나를 여러 설정으로 훑는다.
            설정(체크포인트 x 강도) 하나마다 조율 항목 하나. cells.json 은 바꾸지 않는다.
  freeze    셀의 정면, 측면 편집 프롬프트를 함께 고정한다. 주인이 셀 id 를 직접 쳐야만 고정된다.
            버린(dropped) 셀은 고정하지 않는다.
  batch     평가용 얼굴 x 고정된 셀 일괄 실행, 두 장면 (runner.run_batch). role real 얼굴은 절대 고르지 않는다.
  real-batch FACE [--cells CELL ...]  실제 인물 얼굴(role real) 하나에 보이는 변화마다 선택된 방법의 현재 셀
            (또는 --cells 의 고정된 셀들)을 얼굴에 있는 장면만 돌린다 (runner.run_real, 기록 kind real, ADR 0017).
            run_locally 가 true 인 방법만 (사진은 이 컴퓨터 밖으로 나가지 않는다). 그림마다, 얼굴마다 초를 보여 준다.
  archive-face  샘플 얼굴 하나를 보관한다 (archive.py): 두 장면 그림, 얼굴 입력, intake 윤곽 그림을
            <data root>/archive/<얼굴>-<날짜>/ 로 옮기고 (지우지 않는다), 그 얼굴의 기록에 archived_face 를 적고,
            등록부에 옛 항목을 남긴 뒤 살아 있는 항목을 v2 문서로 다시 채운다. --check 는 계획만 보여 준다.
  serve     로컬 백엔드 (127.0.0.1 만). --review 로 평가 모드를 켠다. 채팅의 진짜 모델 클라이언트는 .env 의
            ANTHROPIC_API_KEY 로 만든다 (--env FILE; 기본은 --data-root 가 없을 때만 저장소의 .env).
            키가 없으면 채팅 경로만 error.E_MODEL_NO_CLIENT 로 답하고 시뮬레이터, 검토 경로는 그대로 된다.
            얼굴 만들기(빌더)는 같은 .env 의 OPENAI_API_KEY (이미지), 채팅의 Haiku 클라이언트, MediaPipe 검출기가
            모두 있을 때만 켜진다. 만든 얼굴의 예시 그림 줄도 같은 Haiku 클라이언트와 검출기, 진짜 방법을 쓴다.
            --fake-builder (개발용, 기본 꺼짐): 키를 하나도 읽지 않고 빌더에 가짜만 넣는다 (가짜 이미지 = 그 데이터
            루트의 승인된 샘플 얼굴 입력 사본, 가짜 Haiku, 그 그림을 아는 가짜 검출기, methods/fake.py 방법).
            채팅은 꺼진다. --env 와 함께 쓰면 거절한다 (진짜 키와 섞지 않는다). 유료 호출은 없다.

콘솔 글자는 주인용 영어다. 사용자에게 보이는 글자는 strings.json 에만 있다 (윤곽 그림의 라벨 띠도 거기서 온다).
맞음 표에는 need / 필요 / 추천 같은 말을 쓰지 않는다.

종료 코드: 0 = 잘 됨, 1 = 끝났지만 거절/실패/취소가 있음, 2 = 시작하지 못함 (설정 오류, 고정 전 셀 등).
테스트는 main() 의 키워드 인자로 검출기, 입력(stdin), 출력, 서버 고리 등을 바꿔 끼운다.
"""
import argparse
import datetime
import io
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image

from simulator import cells as cells_mod
from simulator import archive, config, face_input, fit, labels, manifest, paths, regions, registry, trait_sheet

COMMANDS = ("register", "intake", "measure", "tune", "freeze", "batch", "serve")
# 보관 명령은 위 목록에 넣지 않는다: 기존 테스트가 위 일곱 개를 그대로 확인한다 (이 명령은 HANDLERS 에만 있다)
EXTRA_COMMANDS = ("archive-face", "real-batch")
INTAKE_OVERLAY_FOLDER = "intake"   # 윤곽 그림은 <data root>/overlays/intake/<face id>/<장면>/<보이는 변화>.png

OK, DONE_WITH_PROBLEMS, NOT_STARTED = 0, 1, 2


# ---------------- 출력 ----------------
class Console:
    """주인용 콘솔 출력. 테스트는 StringIO 를 넣는다."""

    def __init__(self, out=None, err=None):
        self.out = out if out is not None else sys.stdout
        self.err = err if err is not None else sys.stderr

    def say(self, text=""):
        print(text, file=self.out, flush=True)

    def error(self, text):
        print("error: " + text, file=self.err, flush=True)


# ---------------- 경로 ----------------
def resolve_paths(args):
    """데이터 루트, 설정 폴더, 등록부, cells.json 경로를 정한다.

    백엔드와 같은 규칙: --config-dir 이 없고 <data root>/config/cells.json 이 있으면 그 폴더,
    --registry 가 없고 <data root>/face_registry.json 이 있으면 그 파일. 아니면 sim/ 의 기본 파일.
    """
    root = Path(paths.data_root(getattr(args, "data_root", None)))
    config_dir = getattr(args, "config_dir", None)
    if config_dir is None and (root / "config" / config.CONFIG_FILES["cells"]).is_file():
        config_dir = root / "config"
    reg_path = getattr(args, "registry", None)
    if reg_path is None:
        local = root / registry.REGISTRY_FILE
        reg_path = local if local.is_file() else registry.DEFAULT_REGISTRY_PATH
    cpath = cells_mod.cells_path(getattr(args, "cells", None), config_dir)
    return {"root": root, "config_dir": Path(config_dir) if config_dir is not None else None,
            "registry_path": Path(reg_path), "cells_path": Path(cpath)}


def _inside(path, folder):
    """path 가 folder 바로 안의 파일인지 (심볼릭 링크는 따라가서 본다)."""
    rp = Path(path).resolve()
    return rp.parent == Path(folder).resolve()


def _write_png(img, path):
    """PNG 를 임시 파일에 쓰고 바꿔 끼운다 (반쯤 쓴 파일이 남지 않게)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, format="PNG")
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(buf.getvalue())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# ---------------- register ----------------
def cmd_register(args, env):
    """등록부의 장면별 image_sha256 만 채운다 (얼굴에 있는 장면만: 정면, 측면이 있으면 측면도).
    다른 칸(상태, 특징, 주인 확인)은 손대지 않는다."""
    c = env["console"]
    p = resolve_paths(args)
    reg_path = p["registry_path"]
    raw = json.loads(reg_path.read_text(encoding="utf-8"))
    reg = registry.validate_registry(raw, file=reg_path.name)
    folder = registry.faces_folder(reg).resolve()
    c.say("registry: %s" % reg_path)
    c.say("faces folder: %s" % folder)
    if not folder.is_dir():
        c.error("faces folder does not exist: %s" % folder)
        return NOT_STARTED

    # 파일 이름 -> (얼굴 항목, 장면). 얼굴마다 정면(<얼굴>.png)은 꼭 있고, 측면(<얼굴>-90.png)은 있을 때만 (ADR 0017)
    by_file = {}
    for e in raw["faces"]:
        for view in registry.face_views(e):
            by_file[e["views"][view]["file"]] = (e, view)
    refused = []
    # 1. 어떤 장면을 등록할지: 파일을 주면 그 파일만, 아니면 등록부의 모든 얼굴의 '있는 장면' 전부
    if args.files:
        targets = []
        for f in args.files:
            fp = Path(f)
            if not fp.is_absolute():
                fp = Path.cwd() / fp
            if not _inside(fp, folder):
                refused.append(f)
                c.say("REFUSED  %s: outside the faces folder (only files in %s can be registered)" % (f, folder))
                continue
            hit = by_file.get(fp.resolve().name)
            if hit is None:
                refused.append(f)
                c.say("REFUSED  %s: no registry entry has this file name (add the entry by hand first)" % f)
                continue
            targets.append(hit)
    else:
        targets = [(e, view) for e in raw["faces"] for view in registry.face_views(e)]

    # 2. 장면마다 해시 계산. 승인된 얼굴의 어느 장면이든 해시가 바뀌면 (그림이 바뀜) 거절한다.
    changed, missing = 0, []
    for e, view in targets:
        v = e["views"][view]
        name = "%s %s" % (e["id"], view)
        fp = folder / v["file"]
        if not fp.exists():
            missing.append(name)
            c.say("missing  %-22s %s (file not in the faces folder yet)" % (name, v["file"]))
            continue
        if not _inside(fp, folder) or not fp.resolve().is_file():
            refused.append(name)
            c.say("REFUSED  %-22s %s: points outside the faces folder" % (name, v["file"]))
            continue
        sha = registry.sha256_of_file(fp)
        if v["image_sha256"] == sha:
            c.say("same     %-22s %s %s" % (name, v["file"], sha[:12]))
        elif e["status"] == "approved" and v["image_sha256"] is not None:
            refused.append(name)
            c.say("REFUSED  %-22s %s: the image changed after approval (set status to null by hand, "
                  "then register again)" % (name, v["file"]))
        else:
            v["image_sha256"] = sha
            changed += 1
            c.say("recorded %-22s %s %s" % (name, v["file"], sha[:12]))

    # 3. 폴더에 있지만 등록부에 없는 파일은 알려만 준다
    for f in sorted(x.name for x in folder.iterdir() if x.is_file() and not x.name.startswith(".")):
        if f not in by_file:
            c.say("note     %s is in the faces folder but not in the registry (not registered)" % f)

    if changed:
        try:
            registry.save_registry(raw, reg_path)
        except config.ConfigError as ex:
            c.error("registry not saved: %s" % ex)
            return NOT_STARTED
        c.say("saved %d hash(es) to %s" % (changed, reg_path))
    else:
        c.say("registry unchanged")
    c.say("next: open %s and set traits (confirmed), owner_checks and status by hand" % reg_path.name)
    return DONE_WITH_PROBLEMS if refused else OK


# ---------------- 맞음(fit) 표 ----------------
def _region_text(check):
    """부위 면적 검사 결과를 짧은 글자로. check 는 장면 하나의 check_region 결과 또는
    regions.check_face_views 의 변화 하나 결과 ({"status", "out_of_bounds_views", "views"})."""
    if check is None:
        return "no face input"
    if "views" in check:
        # 두 장면 결과: 모든 장면이 범위 안이어야 ok. 장면마다 면적을 보여 준다
        parts = []
        for view, c in check["views"].items():
            if c["status"] == regions.OK:
                parts.append("%s %.2f%%" % (view, c["area_pct"]))
            else:
                parts.append("%s %s %.2f%% (allowed %.2f-%.2f%%)" % (
                    view, c.get("bound"), c["area_pct"], c["min_area_pct"], c["max_area_pct"]))
        if check["status"] == regions.OK:
            return "ok " + ", ".join(parts)
        return "out of bounds in %s: %s" % ("+".join(check["out_of_bounds_views"]), ", ".join(parts))
    pct = check.get("area_pct")
    if check["status"] == regions.OK:
        return "ok %.2f%%" % pct
    return "out of bounds: %s %.2f%% (allowed %.2f-%.2f%%)" % (
        check.get("bound"), pct, check["min_area_pct"], check["max_area_pct"])


def _trait_text(r):
    if r["state"] == fit.FITS:
        return "%s=%s" % (r["trait"], r["value"])
    if r["state"] == fit.DOES_NOT_FIT:
        return "blocking trait %s=%s" % (r["trait"], r["value"])
    return "%s not confirmed" % r["trait"]


def fit_report_lines(reg, visible_changes, faces, region_checks):
    """얼굴별 맞음 표 (콘솔용 영어). region_checks: {face id: {vc id: check_face_views 결과(또는 check_region
    결과)} | None}. 맞음(fit)은 얼굴의 특징만 보므로 두 장면에 같다; 부위 칸만 장면별 면적을 보여 준다.

    -> 줄 목록. 상태는 fits / does_not_fit / unconfirmed 만 쓴다.
    """
    results = fit.fit_registry(reg, visible_changes, faces)
    lines = ["Fit report: fits / does_not_fit (with the blocking face trait) / unconfirmed.",
             "%-14s %-20s %-6s %-13s %-32s %s" % ("face", "treatment", "change", "state", "face trait", "region")]
    for e in faces:
        checks = region_checks.get(e["id"])
        for treatment, r in results[e["id"]].items():
            vc_id = r["visible_change"]
            check = checks.get(vc_id) if checks else None
            lines.append("%-14s %-20s %-6s %-13s %-32s %s" % (
                e["id"], treatment, vc_id, r["state"], _trait_text(r), _region_text(check)))
    return lines


# ---------------- intake ----------------
def _load_refs(cfg_dir):
    vcs = config.load_visible_changes(config.config_path("visible_changes", cfg_dir))
    settings = config.load_settings(config.config_path("settings", cfg_dir))
    # 두 장면 intake 에는 측면 설정(검사 기준, 넓히기)과 측면 부위가 꼭 있어야 한다 (옛 설정 사본이면 멈춘다)
    if "profile_limit_frac" not in settings:
        raise config.ConfigError(config.CONFIG_FILES["settings"], "profile_limit_frac",
                                 "missing (old settings file?): move the old copy aside and re-copy the template "
                                 "(COMMANDS.md step 0)")
    for vc_id, vc in vcs.items():
        if vc.get("profile_region") is None:
            raise config.ConfigError(config.CONFIG_FILES["visible_changes"], vc_id + ".profile_region",
                                     "missing (old visible_changes file?): move the old copy aside and re-copy "
                                     "the template (COMMANDS.md step 0)")
    return vcs, settings


def _detector(env, settings):
    """검출기: 테스트가 넣은 것, 아니면 진짜 MediaPipe (그때만 import)."""
    if env.get("detector") is not None:
        return env["detector"]
    return face_input.make_mediapipe_detector(settings)


def intake_overlay_path(face_id, view, vc_id, root=None):
    """intake 윤곽 그림 경로: <data root>/overlays/intake/<face id>/<장면>/<보이는 변화 id>.png"""
    return paths.overlays_dir(root) / INTAKE_OVERLAY_FOLDER / face_id / view / ("%s.png" % vc_id)


def save_intake_overlays(face_id, visible_changes, root, strings=None, font=None, view=registry.FRONT,
                         widen_frac_of_W=None):
    """얼굴 입력(장면 하나) 위에 보이는 변화마다 부위 윤곽을 그리고 label.overlay 띠를 붙여 저장한다.

    측면은 넓힌 부위(regions.view_mask)의 윤곽을 그린다 (widen_frac_of_W = 설정의 profile_widen_frac_of_W).
    -> 저장한 경로 목록. 위치: intake_overlay_path(face id, 장면, 보이는 변화 id)
    """
    fi = face_input.load_face_input(face_id, root, view)
    saved = []
    for vc_id, vc in visible_changes.items():
        drawn = regions.draw_view_outline(fi["image"], vc, fi["landmarks"], view, widen_frac_of_W)
        labelled, _ = labels.add_label(drawn, "overlay", strings=strings, font=font)
        target = intake_overlay_path(face_id, view, vc_id, root)
        _write_png(labelled, target)
        saved.append(target)
    return saved


def _swap_text(reader):
    try:
        return "%.0f MB" % float(reader())
    except Exception:  # swap 을 못 읽어도 검사는 계속한다
        return "unknown"


def cmd_intake(args, env):
    c = env["console"]
    p = resolve_paths(args)
    root, reg = p["root"], registry.load_registry(p["registry_path"])
    vcs, settings = _load_refs(p["config_dir"])
    folder = registry.faces_folder(reg).resolve()
    c.say("registry: %s" % p["registry_path"])
    c.say("faces folder: %s" % folder)
    if args.check:
        return _intake_check(args, env, reg, vcs, settings, folder)

    approved = trait_sheet.approved_faces(reg)
    if not approved:
        c.error("no approved face in the registry (set status to approved by hand after register)")
        return NOT_STARTED
    c.say("data root: %s" % root)
    detector = _detector(env, settings)
    strings = config.load_strings()
    font = labels.load_font()
    widen = settings["profile_widen_frac_of_W"]
    problems = 0
    landmarks = {e["id"]: {} for e in approved}   # 얼굴 id -> {장면: 랜드마크} (통과한 장면만)
    # 1. 정면을 모든 얼굴에 대해 먼저, 그다음 측면. 장면마다 얼굴 입력을 만든다 (거절이면 그 장면은 쓰지 않는다)
    #    config.VIEWS 는 '장면 순서'로만 쓴다. 얼굴에 없는 장면(정면만 있는 얼굴의 측면)은 건너뛴다
    for view in config.VIEWS:
        for e in approved:
            if view not in registry.face_views(e):
                continue
            view_name = registry.view_file(e, view)
            fp = folder / view_name
            if not fp.is_file() or not _inside(fp, folder):
                problems += 1
                c.say("%-14s MISSING  %s (%s) is not a file in the faces folder" % (e["id"], view_name, view))
                continue
            t0 = time.perf_counter()
            res = face_input.make_face_input(fp, reg, detector, settings, root, vcs, view=view)
            secs = time.perf_counter() - t0
            if res["status"] != face_input.OK:
                problems += 1
                c.say("%-14s REJECTED %s (%s view, %.1f s)" % (e["id"], res["reason"], view, secs))
                continue
            landmarks[e["id"]][view] = face_input.load_face_input(e["id"], root, view)["landmarks"]
            # 2. 부위 윤곽 그림 (이 장면, 모든 보이는 변화, label.overlay 띠)
            saved = save_intake_overlays(e["id"], vcs, root, strings, font, view, widen)
            if view == registry.FRONT:
                check_text = "frontal offset %.2f%% of W" % (100 * res["offset_frac"])
            else:
                check_text = "profile offset %.2f%% of span, facing the right edge" % (100 * res["offset_frac"])
            c.say("%-14s ok       %s view, %s, %.1f s, face input %s, %d overlays in %s" % (
                e["id"], view, check_text, secs, res["dir"], len(saved), saved[0].parent))
    # 부위 검사는 얼굴에 있는 장면을 함께 본다: 한 장면이라도 범위를 벗어나면 그 얼굴 x 변화는 region_out_of_bounds
    #    (정면만 있는 얼굴은 정면만 통과하면 된다)
    checks = {}
    for e in approved:
        got = landmarks[e["id"]]
        if all(v in got for v in registry.face_views(e)):
            checks[e["id"]] = regions.check_face_views(vcs, got, int(settings["face_input_size"]), widen)
        else:
            checks[e["id"]] = None
    # 3. 맞음 표
    c.say("")
    for line in fit_report_lines(reg, vcs, approved, checks):
        c.say(line)
    # 4. 특징 시트
    c.say("")
    sheet = trait_sheet.make_trait_sheet(reg, root)
    if sheet["path"]:
        c.say("trait sheet: %s (rows: %s)" % (sheet["path"], ", ".join("%s %s" % (f, v) for f, v in sheet["rows"])))
    else:
        c.say("trait sheet: not written (no face input)")
    # 시트가 '없다'고 하는 장면 중, 얼굴에 원래 없는 장면(정면만 있는 얼굴의 측면)은 빠진 것이 아니다
    views_of = {e["id"]: registry.face_views(e) for e in approved}
    really_missing = [(f, v) for f, v in sheet["missing_views"] if v in views_of.get(f, config.VIEWS)]
    if really_missing:
        c.say("trait sheet is missing: %s" % ", ".join("%s %s" % (f, v) for f, v in really_missing))
    return DONE_WITH_PROBLEMS if problems else OK


def _intake_check(args, env, reg, vcs, settings, folder):
    """등록부의 모든 파일 (승인 여부와 상관없이) 을 검사만 한다. 아무 파일도 쓰지 않는다."""
    c = env["console"]
    swap_reader = env.get("swap_reader")
    if swap_reader is None:
        from simulator import worker
        swap_reader = worker.read_swap_used_mb
    c.say("check only: nothing is written. swap used at start: %s" % _swap_text(swap_reader))
    detector = _detector(env, settings)
    size = int(settings["face_input_size"])
    limit = float(settings["frontal_limit_frac_W"])
    widen = settings["profile_widen_frac_of_W"]
    problems, checked = 0, []
    found_lm = {e["id"]: {} for e in reg["faces"].values()}   # 얼굴 id -> {장면: 랜드마크} (통과한 장면만)
    # 정면을 모든 얼굴에 대해 먼저, 그다음 측면 (intake 와 같은 순서)
    for view in config.VIEWS:
        for e in reg["faces"].values():
            # 정면 줄은 예전 모양 그대로, 측면 줄은 "(profile)" 을 붙인다
            label = e["id"] if view == registry.FRONT else "%s (profile)" % e["id"]
            if view not in registry.face_views(e):
                # 정면만 있는 얼굴 (ADR 0017): 측면이 없는 것은 문제가 아니다. 알려만 주고 넘어간다
                c.say("%-14s not present (this face has a front view only; not a problem)" % label)
                continue
            ventry = registry.view_entry(e, view)
            fp = folder / ventry["file"]
            if not fp.is_file() or not _inside(fp, folder):
                problems += 1
                c.say("%-14s MISSING  %s is not a file in the faces folder" % (label, ventry["file"]))
                continue
            checked.append((e, view))
            sha = registry.sha256_of_file(fp)
            if ventry["image_sha256"] is None:
                sha_text = "hash not recorded (run register)"
            elif ventry["image_sha256"] == sha:
                sha_text = "hash matches"
            else:
                sha_text = "HASH DIFFERS from registry"
            # 얼굴 입력과 같은 길: 가운데 정사각형 -> 검출 -> 장면 검사 -> 부위 면적
            t0 = time.perf_counter()
            sq = face_input.square_image(face_input.read_rgb(fp), size)
            found = [np.asarray(a, dtype=np.float64).reshape(-1, 2) for a in (detector(sq) or [])]
            secs = time.perf_counter() - t0
            head = "%-14s status=%s, %s, %.1f s" % (label, e["status"], sha_text, secs)
            if len(found) != 1:
                problems += 1
                c.say("%s: %s (%d faces found)" % (head, face_input.NO_FACE if not found else face_input.MULTIPLE_FACES,
                                                     len(found)))
                continue
            chk = face_input.check_landmarks(found[0], view, settings, vcs)
            off = chk["offset_frac"]
            if chk["reason"] is not None:
                problems += 1
                if view == registry.FRONT:
                    c.say("%s: %s (offset %.2f%% of W, limit %.2f%%)" % (head, chk["reason"], 100 * off, 100 * limit))
                else:
                    c.say("%s: %s (offset %.2f%% of span, limit %.2f%% toward the right edge)" % (
                        head, chk["reason"], 100 * off, 100 * float(settings["profile_limit_frac"])))
                continue
            found_lm[e["id"]][view] = found[0]
            bad = [k for k, v in chk["regions"].items() if v["status"] != regions.OK]
            if bad:
                problems += 1
            view_text = ("frontal (offset %.2f%% of W)" % (100 * off) if view == registry.FRONT
                         else "profile facing the right edge (offset %.2f%% of span)" % (100 * off))
            c.say("%s: one face, %s, regions %s" % (
                head, view_text, "all in bounds" if not bad else "out of bounds: " + ", ".join(bad)))
    # 얼굴에 있는 장면이 모두 통과한 얼굴만 부위를 함께 검사한다 (한 장면이라도 범위 밖이면 region_out_of_bounds)
    checks = {}
    for e in reg["faces"].values():
        got = found_lm[e["id"]]
        checks[e["id"]] = (regions.check_face_views(vcs, got, size, widen)
                           if all(v in got for v in registry.face_views(e)) else None)
    c.say("")
    for line in fit_report_lines(reg, vcs, list(reg["faces"].values()), checks):
        c.say(line)
    c.say("")
    # 요약 줄은 실제로 검사한 장면 이름을 적는다 (늘 'front and profile' 이 아니다)
    seen = [v for v in config.VIEWS if any(cv == v for _, cv in checked)]
    views_text = " and ".join(seen) if seen else "no view"
    c.say("checked %d file(s) (%s); swap used at end: %s" % (len(checked), views_text, _swap_text(swap_reader)))
    return DONE_WITH_PROBLEMS if problems else OK


# ---------------- measure ----------------
def cmd_measure(args, env):
    from simulator import measure
    c = env["console"]
    p = resolve_paths(args)
    kw = dict(visible_change_id=args.visible_change, config_dir=p["config_dir"],
              measurements_path=args.measurements, root=p["root"], registry_path=p["registry_path"],
              write_methods=not args.no_write_methods, log=c.say)
    kw.update(env.get("run_options") or {})
    try:
        rec = measure.measure(args.method_id, **kw)
    except (measure.MeasureError, config.ConfigError, FileNotFoundError) as ex:
        c.error(str(ex))
        return NOT_STARTED
    for line in measure_lines(rec, args.measurements or measure.DEFAULT_MEASUREMENTS_PATH):
        c.say(line)
    return OK if rec["status"] == "ok" else DONE_WITH_PROBLEMS


def _num(v, fmt="%.1f"):
    """숫자를 글자로 (없으면 "-")."""
    return "-" if v is None else fmt % float(v)


def measure_lines(rec, measurements_path=None):
    """측정 기록 하나를 주인용 영어 줄들로 바꾼다 -> [str].

    장면마다 한 줄 (초, 메모리, 그 장면 동안의 swap 증가), 그다음 판정에 쓰는 값:
    더 느린 장면의 초 (한도 slow_s 와 비교) 와 세션 전체 swap 증가 (한도 swap_growth_mb 와 비교).
    """
    from simulator import measure
    limits = rec.get("limits") or {}
    totals = rec.get("totals") or {}
    lines = ["measure %s on tuning face %s, visible change %s, cell %s v%s" % (
        rec.get("method"), rec.get("face_id"), rec.get("visible_change"), rec.get("cell"), rec.get("cell_version")),
        "model ready in %s s" % _num(rec.get("prepare_seconds")),
        "per view:  %-8s %-9s %10s %10s %14s %16s" % ("view", "status", "gen s", "wall s", "peak memory MB",
                                                       "swap growth MB")]
    # 장면별 줄: 정면 먼저, 그다음 측면
    for view in measure.VIEWS:
        vr = (rec.get("views") or {}).get(view) or {}
        status = vr.get("status") or "not_run"
        if vr.get("reason"):
            status += " (%s)" % vr["reason"]
        lines.append("           %-8s %-9s %10s %10s %14s %16s" % (
            view, status, _num(vr.get("gen_seconds"), "%.2f"), _num(vr.get("wall_seconds"), "%.2f"),
            _num(vr.get("peak_memory_mb")), _num(vr.get("swap_growth_mb"))))
    # 판정에 쓰는 값: 더 느린 장면의 초, 세션 전체 swap 증가
    lines.append("judged:    slower view %s: %s s (limit %s s); session swap growth %s MB (limit %s MB)" % (
        totals.get("slowest_view") or "-", _num(rec.get("gen_seconds"), "%.2f"), _num(limits.get("slow_s"), "%g"),
        _num(rec.get("swap_growth_mb")), _num(limits.get("swap_growth_mb"), "%g")))
    lines.append("total:     both views %s s, peak memory %s MB, swap before %s MB, max %s MB, after %s MB" % (
        _num(totals.get("gen_seconds"), "%.2f"), _num(rec.get("peak_memory_mb")), _num(rec.get("swap_before_mb")),
        _num(rec.get("swap_max_mb")), _num(rec.get("swap_after_mb"))))
    lines.append("status:    %s%s" % (rec.get("status"), "" if not rec.get("reason") else " (%s%s): %s" % (
        rec["reason"], " in " + rec["failed_view"] if rec.get("failed_view") else "", rec.get("message"))))
    exceeded = ", ".join(rec.get("exceeded") or []) or "none"
    written = "written to methods.json" if rec.get("methods_updated") else "methods.json not changed"
    lines.append("verdict:   %s (run_locally %s, exceeded: %s; %s)" % (
        rec.get("verdict"), json.dumps(rec.get("run_locally")), exceeded, written))
    if measurements_path is not None:
        lines.append("record:    %s in %s" % (rec.get("id"), measurements_path))
    return lines


# ---------------- tune / batch ----------------
def _print_summary(c, summary, root):
    if summary.get("tuning_face"):
        c.say("tuning face: %s" % summary["tuning_face"])
    c.say("%s: planned %d, ran %d, ok %d, failed %d" % (
        summary["kind"], summary["planned"], summary["ran"], summary["ok"], summary["failed"]))
    for s in summary["skipped"]:
        views = " in %s" % ", ".join(s["views"]) if s.get("views") else ""
        # LoRA 값이 비어서 건너뛰었으면 어떤 필드가 비었는지 보여 준다
        missing = ": missing %s" % ", ".join(s["missing"]) if s.get("missing") else ""
        lora = s.get("lora") or {}
        setting = " [LoRA %s/%s, strength %s]" % (lora["lora_folder"], lora["lora_file"], lora["lora_strength"]) \
            if lora else ""
        c.say("skipped  %-14s %s v%s (%s%s%s)%s" % (s["face_id"] or "-", s["cell"], s["version"], s["reason"], views,
                                                    missing, setting))
    for mid, info in summary["methods"].items():
        c.say("method   %-8s pairs %d, ok %d, failed %d, starts %d" % (
            mid, info["pairs"], info["ok"], info["failed"], info["starts"]))
    c.say("files: %s/{illustrations,originals,overlays}/{front,profile}/<id>.png, records: %s"
          % (root, paths.manifest_path(root)))


def parse_lora_strength(text):
    """--lora-strength 값 하나를 숫자로. 틀리면 (None, 문장)."""
    try:
        v = float(text)
    except (TypeError, ValueError):
        return None, "--lora-strength %r: must be a number" % (text,)
    problem = config.lora_strength_problem(v)
    if problem is not None:
        return None, "--lora-strength %r: %s" % (text, problem.replace("must be null or a", "must be a"))
    return v, None


def parse_lora_checkpoint(text):
    """--lora-checkpoint FOLDER/FILE 하나를 {folder, file} 로. 틀리면 (None, 문장)."""
    parts = text.split("/")
    if len(parts) != 2:
        return None, "--lora-checkpoint %r: must be FOLDER/FILE (folder under sim/models/, then the file)" % (text,)
    ck = {"folder": parts[0], "file": parts[1]}
    problem = config.lora_checkpoint_problem(ck)
    if problem is not None:
        return None, "--lora-checkpoint %r: %s" % (text, problem)
    return ck, None


def lora_sweep_from_args(args, cell_ids):
    """tune 의 훑기 옵션을 runner 의 lora_sweep 으로. -> (lora_sweep 또는 None, 오류 문장 또는 None).

    체크포인트 x 강도 모든 조합. 한쪽만 주면 다른 쪽은 None (= 셀의 지금 값; runner 가 채우고, null 이면 거절)."""
    strengths = getattr(args, "lora_strength", None) or []
    checkpoints = getattr(args, "lora_checkpoint", None) or []
    if not strengths and not checkpoints:
        return None, None   # 훑기 아님: 셀의 지금 설정으로 돈다
    if cell_ids is None or len(set(cell_ids)) != 1:
        return None, ("--lora-strength / --lora-checkpoint need exactly one named LoRA cell (got %d); e.g. "
                      "python -m simulator tune P-01.FLUX2K9L --lora-strength 0.8 --lora-strength 1.0"
                      % (0 if cell_ids is None else len(set(cell_ids))))
    sts, cks = [], []
    for t in strengths:
        v, problem = parse_lora_strength(t)
        if problem:
            return None, problem
        sts.append(v)
    for t in checkpoints:
        v, problem = parse_lora_checkpoint(t)
        if problem:
            return None, problem
        cks.append(v)
    return [(ck, st) for ck in (cks or [None]) for st in (sts or [None])], None


def _run(args, env, kind):
    from simulator import runner
    c = env["console"]
    p = resolve_paths(args)
    kw = dict(root=p["root"], config_dir=p["config_dir"], cells_path=p["cells_path"],
              registry_path=p["registry_path"], log=c.say)
    kw.update(env.get("run_options") or {})
    fn = runner.run_tune if kind == "tune" else runner.run_batch
    cell_ids = list(args.cells_to_run) or None
    if kind == "tune":
        # 조율 훑기 옵션: 틀리면 아무것도 돌리지 않고 멈춘다
        sweep, problem = lora_sweep_from_args(args, cell_ids)
        if problem:
            c.error(problem)
            return NOT_STARTED
        if sweep is not None:
            kw["lora_sweep"] = sweep
    try:
        summary = fn(cell_ids, **kw)
    except runner.UnfrozenCellError as ex:
        c.error("%s [%s]. Freeze a cell with: python -m simulator freeze CELL" % (ex, ex.error_key))
        return NOT_STARTED
    except runner.RunnerError as ex:
        c.error("%s [%s]" % (ex, ex.error_key))
        return NOT_STARTED
    except (config.ConfigError, manifest.ManifestFormatError, FileNotFoundError) as ex:
        c.error(str(ex))
        return NOT_STARTED
    for st in summary.get("lora_sweep") or []:
        c.say("sweep    LoRA %s/%s, strength %s" % (st["lora_folder"], st["lora_file"], st["lora_strength"]))
    _print_summary(c, summary, p["root"])
    return DONE_WITH_PROBLEMS if summary["failed"] else OK


def cmd_tune(args, env):
    return _run(args, env, "tune")


def real_batch_lines(summary):
    """real-batch 결과의 시간 줄: 장면 그림마다 한 줄, 그리고 얼굴 전체 한 줄 (초와 분)."""
    lines = []
    for it in summary.get("illustrations") or []:
        lines.append("time     %s %s v%s %-8s %-8s %.1f s" % (it["face_id"], it["cell"], it["version"], it["view"],
                                                            it["status"], it["seconds"]))
    n = len(summary.get("illustrations") or [])
    total = summary["face_seconds"]
    lines.append("time     %s total %.1f s = %.1f min for %d illustration(s), views %s (includes model loading)"
                 % (summary["face_id"], total, total / 60.0, n, ", ".join(summary["views"])))
    return lines


def cmd_real_batch(args, env):
    """real-batch: 실제 인물 얼굴 하나에 선택된 방법(또는 --cells) 을 돌리고 시간을 보여 준다."""
    from simulator import runner
    c = env["console"]
    p = resolve_paths(args)
    kw = dict(root=p["root"], config_dir=p["config_dir"], cells_path=p["cells_path"],
              registry_path=p["registry_path"], log=c.say)
    kw.update(env.get("run_options") or {})
    cell_ids = list(args.cells_to_run) if args.cells_to_run else None
    try:
        summary = runner.run_real(args.face_id, cell_ids, **kw)
    except runner.RunnerError as ex:
        # 샘플 얼굴, 고정 전 셀, 이 컴퓨터에서 돌지 않는 방법 등: 아무것도 만들지 않았다
        c.error("%s [%s]" % (ex, ex.error_key))
        return NOT_STARTED
    except (config.ConfigError, manifest.ManifestFormatError, FileNotFoundError) as ex:
        c.error(str(ex))
        return NOT_STARTED
    c.say("real face: %s (views %s)" % (summary["face_id"], ", ".join(summary["views"])))
    c.say("%s: planned %d, ran %d, ok %d, failed %d" % (
        summary["kind"], summary["planned"], summary["ran"], summary["ok"], summary["failed"]))
    for s in summary["skipped"]:
        views = " in %s" % ", ".join(s["views"]) if s.get("views") else ""
        missing = ": missing %s" % ", ".join(s["missing"]) if s.get("missing") else ""
        what = s["cell"] if s["version"] is None else "%s v%s" % (s["cell"], s["version"])
        c.say("skipped  %-14s %s (%s%s%s)" % (s["face_id"] or "-", what, s["reason"], views, missing))
    for line in real_batch_lines(summary):
        c.say(line)
    c.say("files: %s/{illustrations,originals,overlays}/{%s}/<id>.png, records: %s (kind real)"
          % (p["root"], ",".join(summary["views"]), paths.manifest_path(p["root"])))
    return DONE_WITH_PROBLEMS if summary["failed"] else OK


def cmd_batch(args, env):
    return _run(args, env, "batch")


# ---------------- freeze ----------------
def cmd_freeze(args, env):
    """셀과 두 편집 프롬프트(정면, 측면)를 보여 주고, 주인이 셀 id 를 그대로 쳐야만 고정한다.

    이 버전의 조율 기록을 장면별로 보여 준다. 버린(dropped) 셀은 묻지 않고 거절한다."""
    c = env["console"]
    p = resolve_paths(args)
    vcs = config.load_visible_changes(config.config_path("visible_changes", p["config_dir"]))
    methods = config.load_methods(config.config_path("methods", p["config_dir"]), vcs)
    all_cells = cells_mod.load_cells(p["cells_path"], vcs, methods)
    try:
        entry = cells_mod.current(all_cells, args.cell)
    except KeyError:
        c.error("unknown cell %r in %s" % (args.cell, p["cells_path"]))
        return NOT_STARTED
    c.say("cells file:     %s" % p["cells_path"])
    c.say("cell:           %s (version %d)" % (entry["cell"], entry["version"]))
    c.say("visible change: %s, method: %s" % (entry["visible_change"], entry["method"]))
    # 두 장면의 편집 프롬프트 (고정하면 둘 다 함께 고정된다)
    for view, label in ((cells_mod.FRONT, "front"), (cells_mod.PROFILE, "profile")):
        source_key = cells_mod.PROMPT_FIELDS[view][1]
        prompt = cells_mod.prompt_for(entry, view)
        c.say("%s prompt source: %s" % (label, entry.get(source_key)))
        c.say("%s edit prompt:" % label)
        c.say("  %s" % (prompt if prompt is not None else "(none: this method does not use an edit prompt)"))
    if cells_mod.is_lora_cell(entry):
        # LoRA 셀: 체크포인트와 강도도 프롬프트와 함께 고정되므로 같이 보여 준다 (이야기 38)
        ck = entry.get("lora_checkpoint")
        c.say("LoRA checkpoint: %s" % ("%s/%s" % (ck["folder"], ck["file"]) if ck else "(null: not set)"))
        st = entry.get("lora_strength")
        c.say("LoRA strength:   %s" % (st if st is not None else "(null: not set)"))
    if cells_mod.is_dropped(entry):
        ex = cells_mod.DroppedCellError(entry["cell"])
        c.error("%s [%s]" % (ex, ex.error_key))
        return NOT_STARTED
    if cells_mod.is_lora_cell(entry):
        # 체크포인트나 강도가 아직 null 이면 묻지 않고 거절한다 (반쯤 정한 LoRA 셀은 고정하지 않는다)
        missing = [k for k in cells_mod.LORA_FIELDS if entry.get(k) is None]
        if missing:
            ex = cells_mod.LoraNotSetError(entry["cell"], missing)
            c.error("%s; set them with change_lora first [%s]" % (ex, ex.error_key))
            return NOT_STARTED
    # 이 버전의 조율 기록을 장면별로 보여 준다 (주인이 결과를 보고 고정하므로)
    from simulator import runner
    try:
        # 현재 기록만 보여 준다: 보관된 얼굴의 조정 기록을 보고 고정하면 헷갈린다
        mdoc = manifest.load(p["root"])
        recs = manifest.query({"records": manifest.current_records(mdoc)}, kind=manifest.TUNING,
                              cell=entry["cell"], cell_version=entry["version"])
    except (ValueError, OSError) as ex:
        c.say("tuning:         could not read records (%s)" % ex)
        recs = []
    if recs:
        for r in recs:
            c.say("tuning record %s (%s)" % (r["id"], r["created_at"]))
            for line in runner.record_lines(r):
                c.say("  " + line)
    else:
        c.say("tuning:         no tuning illustration for this version in %s" % p["root"])
    if entry["frozen"]:
        c.say("already frozen on %s; nothing changed" % entry["frozen_at"])
        return OK
    stdin = env.get("stdin") or sys.stdin
    c.out.write("Type the cell id (%s) to freeze it, anything else cancels: " % entry["cell"])
    c.out.flush()
    answer = stdin.readline()
    if answer.strip() != entry["cell"]:
        c.say("")
        c.say("not frozen: the typed text did not match; %s is unchanged" % p["cells_path"].name)
        return DONE_WITH_PROBLEMS
    try:
        done = cells_mod.freeze(entry["cell"], p["cells_path"], visible_changes=vcs, methods=methods)
    except cells_mod.LoraNotSetError as ex:
        # 안전망: 확인 중에 파일이 바뀌어 LoRA 값이 비었으면 고정하지 않는다 (파일은 그대로)
        c.error("%s; set them with change_lora first [%s]" % (ex, ex.error_key))
        return NOT_STARTED
    c.say("frozen %s version %d on %s (front and profile prompts)" % (done["cell"], done["version"],
                                                                       done["frozen_at"]))
    if cells_mod.is_lora_cell(done):
        c.say("frozen with LoRA %s/%s, strength %s" % (done["lora_checkpoint"]["folder"],
                                                       done["lora_checkpoint"]["file"], done["lora_strength"]))
    return OK


# ---------------- archive-face ----------------
def _shown(path, root):
    """콘솔에 보일 경로: 데이터 루트 안이면 상대 경로, 밖이면 절대 경로."""
    try:
        return Path(path).relative_to(root).as_posix()
    except ValueError:
        return str(path)


def archive_ratings_path(args):
    """평가 파일 경로: 백엔드(serve)의 규칙을 그대로 쓴다 (backend.resolve_paths, 규칙의 두 번째 사본을 만들지 않는다).

    기본 데이터 루트(--data-root 없음, 또는 sim/data 와 같은 폴더)면 sim/results/ratings.json, 아니면 <root>/ratings.json.
    """
    from simulator import backend   # fastapi 는 필요할 때만 읽는다 (serve 와 같다)
    return backend.resolve_paths(getattr(args, "data_root", None))["ratings_path"]


def archive_placeholders_path():
    """임시 예시 목록: 백엔드(serve)가 쓰는 것과 같은 파일 (placeholders.default_path, sim/placeholders.json; 읽기만)."""
    from simulator import placeholders
    return placeholders.default_path()


def cmd_archive_face(args, env):
    """샘플 얼굴 하나를 보관한다. 거절이면 2, 옮기기/저장 실패면 1 (옮긴 파일은 되돌린다), 잘 되면 0.

    --check 는 같은 계획을 보여 주고 아무것도 쓰지 않는다."""
    c = env["console"]
    p = resolve_paths(args)
    root = p["root"]
    today = env.get("today") or datetime.date.today()
    pl = archive.plan(args.face_id, root, p["registry_path"], today=today,
                      ratings_path=archive_ratings_path(args),
                      placeholders_path=archive_placeholders_path())
    c.say("registry: %s" % p["registry_path"])
    c.say("data root: %s" % root)
    c.say("archive: %s -> %s" % (pl["archive_id"], pl["archive_dir"]))
    if args.check:
        c.say("check only: nothing is written")
    # 1. 거절: 아무것도 쓰기 전에 모두 검사했다
    if pl["refusals"]:
        for r in pl["refusals"]:
            c.error("refused: " + r)
        c.say("nothing was archived")
        return NOT_STARTED
    # 2. 계획: 옮길 파일, 없는 파일, 표시할 기록, 임시 예시 알림
    for m in pl["moves"]:
        c.say("move        %-24s %s -> %s" % (m["what"], _shown(m["src"], root), _shown(m["dst"], root)))
    for n in pl["not_present"]:
        c.say("not present %-24s %s" % (n["what"], _shown(n["path"], root)))
    for r in pl["records"]:
        c.say("mark        record %s (%s %s v%s, %s) archived_face=%s" % (
            r["id"], r.get("kind"), r.get("cell"), r.get("cell_version"), r.get("status"), pl["archive_id"]))
    if not pl["records"]:
        c.say("mark        no current record of %s in %s" % (pl["face_id"], paths.manifest_path(root)))
    for vc, rid in pl["placeholders"]:
        c.say("placeholder for %s points at archived record %s: remove that line from placeholders.json and "
              "re-pick later" % (vc, rid))
    if pl["placeholder_problem"]:
        c.say("note: " + pl["placeholder_problem"])
    c.say("reset       %s in %s: hashes, dates, status and owner checks to null; traits to the v2 planned values "
          "(unconfirmed); face prompts from the v2 doc; follow-ups emptied; old entry kept in archived_faces as %s"
          % (pl["face_id"], p["registry_path"].name, pl["archive_id"]))
    if args.check:
        c.say("check only: %d file(s) would move, %d record(s) would be marked; nothing was written"
              % (len(pl["moves"]), len(pl["records"])))
        return OK
    # 3. 실행: 옮기기 -> manifest -> 등록부. 실패하면 남은 상태를 알린다
    try:
        res = archive.apply(pl, log=lambda m: c.say("moved       %s -> %s" % (_shown(m["src"], root),
                                                                              _shown(m["dst"], root))))
    except archive.ArchiveError as ex:
        c.error("archive-face failed: %s" % ex)
        return DONE_WITH_PROBLEMS
    for rid in res["marked"]:
        c.say("marked      record %s archived_face=%s" % (rid, pl["archive_id"]))
    c.say("archived %s as %s: moved %d file(s) to %s, marked %d record(s), registry saved to %s"
          % (pl["face_id"], pl["archive_id"], len(res["moved"]), pl["archive_dir"], len(res["marked"]),
             res["registry_path"]))
    c.say("next: make the new images with the v2 prompts, put them in the faces folder, then run register")
    return OK


# ---------------- serve ----------------
def serve_env_path(args):
    """API 키를 읽을 .env 경로, 또는 None (읽지 않음).

    - --env FILE 을 주면 그 파일.
    - --data-root 를 주지 않았으면 (진짜 데이터 루트 sim/data) 저장소의 .env.
    - --data-root 를 줬는데 --env 가 없으면 읽지 않는다: 다른 데이터 루트는 사용량 기록(비용 한도 $30)이 따로라서
      진짜 키로 한도를 새로 시작하게 되기 때문이다. 테스트와 가상 데이터 루트가 진짜 .env 를 읽지 않게도 한다.
    """
    if getattr(args, "env", None):
        return Path(args.env)
    if args.data_root is None:
        return paths.REPO_ROOT / ".env"
    return None


def serve_model_client(args, c):
    """serve 의 모델 클라이언트 -> (ModelClient 또는 None, 추적에서 지울 비밀 목록). 키 값은 절대 출력하지 않는다."""
    env_path = serve_env_path(args)
    if env_path is None:
        c.say("chat: off - no API key read for a custom --data-root (pass --env FILE to use one); "
              "chat routes answer error.E_MODEL_NO_CLIENT, simulator and review routes work")
        return None, ()
    from agent import model_client, settings as agent_settings   # anthropic 은 이 명령에서만 읽는다
    key = model_client.read_api_key(env_path)
    if not key:
        c.say("chat: off - no ANTHROPIC_API_KEY in %s; chat routes answer error.E_MODEL_NO_CLIENT, "
              "simulator and review routes work" % env_path)
        return None, ()
    cfg = agent_settings.load_agent_config()
    client = model_client.ModelClient(model_client.real_transport(key), data_root=paths.data_root(args.data_root),
                                      config=cfg)
    c.say("chat: on - model %s, cost cap $%s from the usage log (key read from %s)" % (
        cfg["model"], cfg["cap_usd"], env_path))
    return client, (key,)


def _locked_detector(detect):
    """검출기를 한 번에 하나만 부르게 감싼다 (빌드 스레드와 예시 그림 줄 스레드가 같은 MediaPipe 를 쓴다)."""
    lock = threading.Lock()

    def locked(img):
        with lock:
            return detect(img)
    return locked


def _lazy_photo_detector(args, env):
    """사진 확인용 검출기 (빌더가 꺼져 있을 때). 처음 부를 때만 검출기를 만들고 (진짜 MediaPipe 또는 테스트의
    가짜), 한 번에 하나만 부른다. 서버 시작 때는 mediapipe 를 읽지 않는다. 만들지 못하면 부를 때마다 오류가 난다
    (사진 확인 경로만 503)."""
    lock = threading.Lock()
    held = {}

    def detect(img):
        with lock:
            if "detector" not in held:
                from simulator import backend
                cfg_dir = backend.resolve_paths(args.data_root, args.config_dir)["config_dir"]
                settings = config.load_settings(config.config_path("settings", cfg_dir))
                held["detector"] = _detector(env or {}, settings)
            return held["detector"](img)
    return detect


def serve_builder_clients(args, c, chat_client, env=None):
    """serve 의 진짜 빌더 클라이언트 -> (create_app 키워드 dict, 추적에서 지울 비밀 목록).

    OPENAI_API_KEY 는 채팅 키와 같은 .env 규칙(serve_env_path)으로 읽는다. 키 값은 절대 출력하지 않는다.
    빌더 = 이미지 클라이언트 + 채팅의 Haiku 클라이언트(빌드 에이전트, 판정) + MediaPipe 검출기. 하나라도 없으면 꺼진다.
    """
    env_path = serve_env_path(args)
    if chat_client is None:
        c.say("builder: off - it needs the chat's Haiku client (see the chat line); /api/builder answers "
              "error.E_BUILDER_UNAVAILABLE")
        return {}, ()
    from imagegen import client as image_mod   # openai 는 키가 있을 때 real_transport 안에서만 읽는다
    key = image_mod.read_api_key(env_path)
    if not key:
        c.say("builder: off - no OPENAI_API_KEY in %s; /api/builder answers error.E_BUILDER_UNAVAILABLE" % env_path)
        return {}, ()
    from simulator import backend
    try:
        cfg = image_mod.load_image_config()
        image_client = image_mod.ImageClient(image_mod.real_transport_from_config(key, cfg),
                                             data_root=paths.data_root(args.data_root), config=cfg)
        cfg_dir = backend.resolve_paths(args.data_root, args.config_dir)["config_dir"]
        settings = config.load_settings(config.config_path("settings", cfg_dir))
        # 검출기: 테스트가 넣은 것 (main(detector=...)), 아니면 진짜 MediaPipe
        detector = _locked_detector(_detector(env or {}, settings))
    except Exception as e:  # noqa: BLE001 (빌더만 끈다; 글은 종류만, 키는 절대 출력하지 않는다)
        c.say("builder: off - could not set up the image client or the face detector (%s)" % type(e).__name__)
        return {}, ()
    c.say("builder: on - image model %s, image cost cap $%s from the image usage log (key read from %s); "
          "illustrations on built faces use the chosen methods and the chat's Haiku client" % (
              cfg["model"], cfg["cap_usd"], env_path))
    return {"image_client": image_client, "detector": detector,
            "illustrations": {"model_client": chat_client, "detector": detector}}, (key,)


# ---------------- serve --fake-builder (개발용 가짜, 유료 호출 없음) ----------------
# 예시 그림 줄의 가짜 방법 항목 (methods/fake.py 의 FakeWholeChange: 부위 안만 색이 뒤집힌다).
FAKE_METHOD_ENTRY = {
    "runner": "simulator.methods.fake:FakeWholeChange", "process": "in_process", "model_folder": None,
    "working_size": 256, "steps": None, "guidance": None, "quantization": None, "feather_frac_of_W": 0.03,
    "native_mask": False, "seeded": True, "deterministic": False, "uses_edit_prompt": True, "run_locally": None,
    "settings_source": "FICTIONAL fake for serve --fake-builder (test double, not a real method)",
}


def _sha256(data):
    import hashlib
    return hashlib.sha256(bytes(data)).hexdigest()


def fake_sample_faces(data_root, registry_path=None):
    """가짜 빌더가 쓸 샘플 얼굴: 그 데이터 루트 등록부의 승인된 평가용 얼굴 중 정면, 측면 얼굴 입력이 모두 있는 것.

    얼굴 입력 image.png 는 샘플 얼굴(AI 로 만든 얼굴, 실제 사진 아님)을 정사각형으로 자른 사본이다.
    -> [{"face_id", "front": {"png": 바이트, "image": 배열, "landmarks": 배열}, "profile": {...}}, ...]
    """
    reg = registry.load_registry(registry_path)
    out = []
    for f in registry.approved_rated_faces(reg):
        views = {}
        for view in (registry.FRONT, registry.PROFILE):
            if not face_input.face_input_exists(f["id"], root=data_root, view=view):
                break
            fi = face_input.load_face_input(f["id"], root=data_root, view=view)
            views[view] = {"png": Path(fi["image_path"]).read_bytes(), "image": fi["image"],
                           "landmarks": np.asarray(fi["landmarks"], dtype=np.float64)}
        if len(views) == 2:
            out.append(dict(views, face_id=f["id"]))
    return out


def _thumb(img):
    """가까운 그림 찾기용 작은 흑백 그림 (32 x 32)."""
    return np.asarray(Image.fromarray(np.asarray(img, dtype=np.uint8)).convert("L").resize((32, 32)),
                      dtype=np.float32)


def nearest_face_detector(faces):
    """가짜 검출기: 받은 그림과 가장 비슷한 샘플 얼굴 입력(정면/측면)의 저장된 랜드마크를 그 크기에 맞춰 돌려준다.
    샘플 얼굴 사본(후보), 그 얼굴 입력, 부위만 바꾼 가짜 예시 그림 모두 같은 얼굴을 찾는다. 모델을 읽지 않는다."""
    table = [(_thumb(f[v]["image"]), f[v]["landmarks"], f[v]["image"].shape[:2])
             for f in faces for v in (registry.FRONT, registry.PROFILE)]

    def detect(img):
        t = _thumb(img)
        thumb, lm, (h, w) = min(table, key=lambda row: float(np.mean(np.abs(row[0] - t))))
        scale = np.array([img.shape[1] / float(w), img.shape[0] / float(h)])
        return [lm * scale]
    return detect


def _fake_transports():
    """가짜 전송 모듈 (테스트 대역). --fake-builder 일 때만 읽는다."""
    from agent import fake_client
    from imagegen import fake as image_fake
    return fake_client, image_fake


class FakeBuilderHaiku:
    """가짜 Haiku 전송 (--fake-builder 와 테스트 전용). 네트워크도 키도 쓰지 않는다.

    - 빌드 에이전트 호출 (요청에 tools 가 있다): 후보마다 generate_front -> report_check(front, 모두 yes) ->
      make_profile -> report_check(profile, 모두 yes) -> accept_candidate 순서로 도구를 부른다 (3 후보면 빌드가 끝난다).
      몇 번째 차례인지는 요청의 assistant 메시지 수로 센다 (요청마다 대화 전체가 온다).
    - 예시 그림 판정 호출 (tools 없음): 네 조건 모두 yes (구조화된 출력 JSON).
    """

    IS_TEST_DOUBLE = True

    def __init__(self):
        self.calls = 0

    def create(self, **request):
        F, _ = _fake_transports()
        from builder import face_check, illustration_check
        self.calls += 1
        messages = request.get("messages") or []
        if not request.get("tools"):
            return F.json_response({"conditions": [{"id": i, "answer": "yes", "reason": "FICTIONAL fake judge"}
                                                   for i in illustration_check.CONDITION_IDS]})
        k = sum(1 for m in messages if m.get("role") == "assistant")
        cand, step = k // 5 + 1, k % 5
        try:
            intro = json.loads(messages[0]["content"][0]["text"])
            traits = [t["trait"] for t in intro["trait_picks"]]
        except (KeyError, IndexError, TypeError, ValueError):
            traits = []

        def verdicts(view):
            return [{"item": i, "result": "yes", "reason": "FICTIONAL fake check"}
                    for i in list(face_check.items_for(view)) + traits]
        if step == 0:
            return F.tool_use_response("generate_front", {"candidate": cand})
        if step == 1:
            return F.tool_use_response("report_check", {"candidate": cand, "view": "front",
                                                        "verdicts": verdicts("front")})
        if step == 2:
            return F.tool_use_response("make_profile", {"candidate": cand})
        if step == 3:
            return F.tool_use_response("report_check", {"candidate": cand, "view": "profile",
                                                        "verdicts": verdicts("profile")})
        return F.tool_use_response("accept_candidate", {"candidate": cand})

    def count_tokens(self, **request):
        F, _ = _fake_transports()
        return F.token_count(100)


def sample_face_image_transport(faces, delay=0.0):
    """가짜 이미지 전송: generate 는 샘플 얼굴 정면 사본을 차례로, edit 는 받은 정면의 같은 얼굴 측면 사본을 돌려준다.
    요청은 프롬프트만 최근 몇 개 남긴다 (이미지 바이트를 메모리에 쌓지 않는다)."""
    _, image_fake = _fake_transports()

    class SampleFaceImages(image_fake.FakeImageTransport):
        def __init__(self):
            super().__init__(None)
            self.lock = threading.Lock()
            self.turn = 0
            self.profile_for = {_sha256(f["front"]["png"]): f["profile"]["png"] for f in faces}

        def _answer(self, kind, request):
            with self.lock:
                self.calls.append((kind, {"prompt": request.get("prompt")}))
                del self.calls[:-20]
                if kind == "generate":
                    png = faces[self.turn % len(faces)]["front"]["png"]
                    self.turn += 1
                else:
                    png = self.profile_for.get(_sha256(request.get("image") or b""), faces[0]["profile"]["png"])
            if delay:
                time.sleep(delay)   # 화면에서 진행 표시를 볼 수 있게
            return self._to_response(kind, png)
    return SampleFaceImages()


class _SlowRunner:
    """가짜 방법 실행기를 감싸서 장면마다 delay 초 기다린다 (화면에서 '만드는 중'을 볼 수 있게)."""

    def __init__(self, inner, delay):
        self.inner, self.delay = inner, delay

    def ensure(self):
        self.inner.ensure()

    def generate(self, *a, **k):
        if self.delay:
            time.sleep(self.delay)
        return self.inner.generate(*a, **k)

    def close(self):
        self.inner.close()


def fake_builder_kwargs(args, c):
    """--fake-builder 의 create_app 키워드. 키를 읽지 않고, 가짜 사용량 기록은 <데이터 루트>/builder/fake_clients/ 에 따로
    둔다 (진짜 $30 / $20 상한 기록을 건드리지 않는다). 샘플 얼굴 입력이 없으면 None."""
    from agent import model_client, settings as agent_settings
    from imagegen import client as image_mod
    from simulator import backend, runner
    rp = backend.resolve_paths(args.data_root, args.config_dir, registry_path=args.registry)
    root = rp["data_root"]
    faces = fake_sample_faces(root, rp["registry_path"])
    if not faces:
        c.error("--fake-builder needs approved sample faces with front and profile face inputs in %s "
                "(run intake first, or use a fixture data root)" % root)
        return None
    fake_root = root / "builder" / "fake_clients"
    delay = float(args.fake_delay)
    detector = nearest_face_detector(faces)
    haiku = model_client.ModelClient(FakeBuilderHaiku(), data_root=fake_root,
                                     config=agent_settings.load_agent_config())
    image_client = image_mod.ImageClient(sample_face_image_transport(faces, delay / 5.0), data_root=fake_root,
                                         config=image_mod.load_image_config())
    vcs = config.load_visible_changes(config.config_path("visible_changes", rp["config_dir"]))
    real_methods = config.load_methods(config.config_path("methods", rp["config_dir"]), vcs)
    # 진짜 방법 id 마다 가짜 항목 (선택된 셀은 그대로 쓰고, 실행만 가짜로)
    fake_methods = {mid: dict(FAKE_METHOD_ENTRY, name_key=e.get("name_key")) for mid, e in real_methods.items()}

    def runner_factory(ctx, cell):
        return _SlowRunner(runner.open_cell_runner(ctx, cell, allow_fake=True), delay)
    c.say("builder: FAKES ON (--fake-builder, development only) - no API key read, no paid call. Candidates are "
          "copies of the sample face inputs %s; fake Haiku accepts 3 candidates and passes every illustration "
          "check; illustrations use the test-double method methods/fake.py (colour flip inside the region), "
          "%.1f s per view. Fake usage and build logs go to %s. Built faces are saved in this data root like "
          "real ones." % (", ".join(f["face_id"] for f in faces), delay, fake_root))
    return {"image_client": image_client, "detector": detector, "builder_model_client": haiku,
            "builder_options": {"log_dir": fake_root / "build_logs"},
            "illustrations": {"model_client": haiku, "detector": detector, "allow_fake": True,
                              "methods": fake_methods, "runner_factory": runner_factory}}


def cmd_serve(args, env):
    from simulator import backend   # fastapi 는 이 명령에서만 읽는다
    c = env["console"]
    if args.fake_builder:
        # 개발용 가짜 빌더: 진짜 키와 절대 섞지 않는다 (--env 를 주면 거절)
        if args.env:
            c.error("--fake-builder cannot be combined with --env (fakes never mix with live API keys)")
            return NOT_STARTED
        if args.fake_delay < 0:
            c.error("--fake-delay must be 0 or more")
            return NOT_STARTED
        kw = fake_builder_kwargs(args, c)
        if kw is None:
            return NOT_STARTED
        client, secrets = None, ()
        c.say("chat: off - --fake-builder reads no API key; chat routes answer error.E_MODEL_NO_CLIENT")
    else:
        # 진짜 모델 클라이언트: .env 의 ANTHROPIC_API_KEY 로 만든다. 키가 없으면 채팅만 꺼진다
        client, secrets = serve_model_client(args, c)
        # 진짜 빌더: 같은 .env 의 OPENAI_API_KEY + 채팅 Haiku + MediaPipe. 하나라도 없으면 빌더만 꺼진다
        kw, more = serve_builder_clients(args, c, client, env)
        secrets = tuple(secrets) + tuple(more)
    if kw.get("detector") is None:
        # 빌더가 꺼져 있어도 사진 확인(/api/sim/photo-check)은 검출기가 있어야 한다: 처음 쓸 때 만든다
        kw = dict(kw, detector=_lazy_photo_detector(args, env))
    app = backend.create_app(args.data_root, args.review, config_dir=args.config_dir, registry_path=args.registry,
                             model_client=client, trace_secrets=secrets, **kw)
    server = backend.make_server(app, args.port, log_level="info")
    ctx = app.state.ctx
    c.say("backend on http://%s:%d  review=%s  data=%s  ratings=%s  (Ctrl+C stops it)" % (
        backend.BIND_HOST, args.port, ctx.review_mode, ctx.root, ctx.ratings_path))
    if ctx.review_mode:
        # 평가 모드: 평가(조율 라운드, 최종 라운드), 조율 결과 페이지, 요약은 /review/ 아래에 있다
        c.say("review pages: http://%s:%d/review/ (rating of the tuning and final rounds, tuning results, "
              "summary of the final round)" % (backend.BIND_HOST, args.port))
    if env.get("server_hook") is not None:
        env["server_hook"](server)   # 테스트: 서버 객체를 받아 주소를 읽고 멈춘다
    server.run()
    return OK


# ---------------- argparse ----------------
def _common(sp, registry_opt=True, cells_opt=False):
    sp.add_argument("--data-root", default=None, help="data root (default sim/data)")
    sp.add_argument("--config-dir", default=None,
                    help="config folder (default: <data-root>/config if it has cells.json, else sim/)")
    if registry_opt:
        sp.add_argument("--registry", default=None,
                        help="face registry (default: <data-root>/face_registry.json if present, "
                             "else sim/face_registry.json)")
    if cells_opt:
        sp.add_argument("--cells", default=None, help="cells.json (default: the one in the config folder)")


def build_parser():
    ap = argparse.ArgumentParser(
        prog="python -m simulator",
        description="Owner commands for the face-illustration simulator (run from sim/). "
                    "Order: register -> confirm faces in the registry by hand -> intake --check, intake -> measure -> "
                    "tune and rate in serve --review (repeat) -> freeze -> batch -> final rating and summary in "
                    "serve --review. See sim/COMMANDS.md (step 0 moves old working copies aside).")
    sub = ap.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True

    sp = sub.add_parser("register", help="record the SHA-256 of sample-face files in the registry's faces folder")
    sp.add_argument("files", nargs="*", help="files inside the faces folder (default: every registry entry)")
    _common(sp)

    sp = sub.add_parser("intake", help="make face inputs (front and profile) for approved faces; print the fit "
                                       "report; save region overlays of both views and the trait sheet")
    sp.add_argument("--check", action="store_true",
                    help="only check every registry file, both views (detection, frontal / profile view check, "
                         "region bounds); write nothing")
    _common(sp)

    sp = sub.add_parser("measure", help="measure one AI method on the tuning face (simulator_config.json "
                                        "tuning_face), front and profile: seconds, memory and swap per view")
    sp.add_argument("method_id", help="method id, e.g. B2")
    sp.add_argument("--visible-change", default=None, help="visible change id, e.g. P-03 (default: first cell)")
    sp.add_argument("--no-write-methods", action="store_true",
                    help="do not write run_locally into methods.json")
    sp.add_argument("--measurements", default=None, help="measurements file (default sim/measurements.json)")
    _common(sp)

    sp = sub.add_parser("tune", help="make tuning illustrations (front and profile) of the tuning face "
                                     "(simulator_config.json tuning_face) for unfrozen cells")
    sp.add_argument("cells_to_run", nargs="*", metavar="CELL",
                    help="only these cells (none may be frozen or dropped; default: every unfrozen, not dropped "
                         "cell)")
    sp.add_argument("--lora-strength", action="append", default=None, metavar="NUMBER",
                    help="LoRA strength to sweep (repeat for several); needs exactly one LoRA cell. Each checkpoint "
                         "x strength becomes its own tuning item. Default: the cell's current strength")
    sp.add_argument("--lora-checkpoint", action="append", default=None, metavar="FOLDER/FILE",
                    help="LoRA checkpoint to sweep, a folder under sim/models/ and its .safetensors file (repeat for "
                         "several); needs exactly one LoRA cell. Default: the cell's current checkpoint")
    _common(sp, cells_opt=True)

    sp = sub.add_parser("freeze", help="freeze a cell's front and profile edit prompts (you type the cell id "
                                       "to confirm)")
    sp.add_argument("cell", metavar="CELL", help="cell id, e.g. P-03.B2")
    _common(sp, registry_opt=False, cells_opt=True)

    sp = sub.add_parser("batch", help="make final illustrations (front and profile) for every approved rated "
                                      "face x frozen cell that fits")
    sp.add_argument("cells_to_run", nargs="*", metavar="CELL",
                    help="only these cells (all must be frozen; default: every frozen cell)")
    _common(sp, cells_opt=True)

    sp = sub.add_parser("real-batch", help="make illustrations for one real face (role real) with each fitting "
                                           "visible change's chosen method, only the views the face has; prints "
                                           "seconds per illustration and per face")
    sp.add_argument("face_id", metavar="FACE", help="real face id, e.g. real-01 (a sample face is refused)")
    sp.add_argument("--cells", dest="cells_to_run", nargs="+", default=None, metavar="CELL",
                    help="run these frozen cells instead of the chosen methods (each method must have run_locally "
                         "true in the working methods.json)")
    _common(sp)

    sp = sub.add_parser("archive-face", help="archive one sample face: move its images, face inputs and intake "
                                             "overlays to <data root>/archive/<face id>-<date>/, mark its records "
                                             "and reset its registry entry from the v2 prompts doc")
    sp.add_argument("face_id", metavar="FACE", help="face id, e.g. face-05")
    sp.add_argument("--check", action="store_true", help="only print the plan; move, mark and save nothing")
    _common(sp)

    sp = sub.add_parser("serve", help="start the local backend on 127.0.0.1")
    sp.add_argument("--review", action="store_true", help="turn on review mode (blind rating of tuning and final "
                                                              "rounds, tuning results page, summary)")
    sp.add_argument("--port", type=int, default=8765, help="port (default 8765; 0 = any free port)")
    sp.add_argument("--env", default=None,
                    help=".env file with ANTHROPIC_API_KEY for the chat and OPENAI_API_KEY for the face builder "
                         "(default: the repo .env, but only when --data-root is not given; without a key the chat "
                         "routes answer error.E_MODEL_NO_CLIENT and the builder error.E_BUILDER_UNAVAILABLE)")
    sp.add_argument("--fake-builder", action="store_true",
                    help="development only: wire fake image, Haiku, detector and illustration method into the face "
                         "builder (no API key read, no paid call, chat off). Cannot be combined with --env")
    sp.add_argument("--fake-delay", type=float, default=3.0,
                    help="with --fake-builder: seconds each fake illustration view takes (default 3.0; a fake "
                         "image takes a fifth of it)")
    _common(sp)
    return ap


HANDLERS = {"register": cmd_register, "intake": cmd_intake, "measure": cmd_measure, "tune": cmd_tune,
            "freeze": cmd_freeze, "batch": cmd_batch, "archive-face": cmd_archive_face, "serve": cmd_serve,
            "real-batch": cmd_real_batch}


def main(argv=None, *, out=None, err=None, stdin=None, detector=None, swap_reader=None, run_options=None,
         server_hook=None, today=None):
    """명령 하나를 실행하고 종료 코드를 돌려준다.

    테스트용 키워드: out/err (출력), stdin (freeze 확인 입력), detector (가짜 검출기),
    swap_reader (intake --check), run_options (runner / measure 에 더 넘길 인자, 예: allow_fake),
    server_hook (serve: 서버 객체를 받는 함수), today (archive-face 의 날짜; 없으면 이 컴퓨터의 오늘).
    """
    args = build_parser().parse_args(argv)
    env = {"console": Console(out, err), "stdin": stdin, "detector": detector, "swap_reader": swap_reader,
           "run_options": run_options, "server_hook": server_hook, "today": today}
    try:
        return HANDLERS[args.command](args, env)
    except config.ConfigError as ex:
        env["console"].error(str(ex))
        return NOT_STARTED

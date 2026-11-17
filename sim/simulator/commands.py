"""주인(owner)용 명령: `python -m simulator <명령>` (sim/ 폴더에서 실행).

명령 7개:
  register  등록부에 적힌 샘플 얼굴 파일의 SHA-256 을 적는다 (얼굴 폴더 밖 파일은 거절).
            상태(status), 특징(traits), 주인 확인(owner_checks)은 절대 바꾸지 않는다: 주인이 손으로 고친다.
  intake    승인된 얼굴로 얼굴 입력을 만들고, 부위 윤곽 그림, 얼굴별 맞음(fit) 표, 특징 시트를 남긴다.
            --check 는 등록부의 모든 파일을 검사만 한다 (아무것도 쓰지 않는다).
  measure   AI 방법 하나를 연습 얼굴로 재어 본다 (measure.measure).
  practice  연습 얼굴로 셀을 돌린다 (runner.run_practice).
  freeze    셀의 편집 프롬프트를 고정한다. 주인이 셀 id 를 직접 쳐야만 고정된다.
  batch     평가용 얼굴 x 고정된 셀 일괄 실행 (runner.run_batch).
  serve     로컬 백엔드 (127.0.0.1 만). --review 로 평가 모드를 켠다.

콘솔 글자는 주인용 영어다. 사용자에게 보이는 글자는 strings.json 에만 있다 (윤곽 그림의 라벨 띠도 거기서 온다).
맞음 표에는 need / 필요 / 추천 같은 말을 쓰지 않는다.

종료 코드: 0 = 잘 됨, 1 = 끝났지만 거절/실패/취소가 있음, 2 = 시작하지 못함 (설정 오류, 고정 전 셀 등).
테스트는 main() 의 키워드 인자로 검출기, 입력(stdin), 출력, 서버 고리 등을 바꿔 끼운다.
"""
import argparse
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image

from simulator import cells as cells_mod
from simulator import config, face_input, fit, labels, manifest, paths, regions, registry, trait_sheet

COMMANDS = ("register", "intake", "measure", "practice", "freeze", "batch", "serve")
INTAKE_OVERLAY_FOLDER = "intake"   # 윤곽 그림은 <data root>/overlays/intake/<face id>/<보이는 변화>.png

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
    """등록부의 image_sha256 만 채운다. 다른 칸(상태, 특징, 주인 확인)은 손대지 않는다."""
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

    by_file = {e["file"]: e for e in raw["faces"]}
    refused = []
    # 1. 어떤 얼굴을 등록할지: 파일을 주면 그 파일만, 아니면 등록부의 모든 얼굴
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
            entry = by_file.get(fp.resolve().name)
            if entry is None:
                refused.append(f)
                c.say("REFUSED  %s: no registry entry has this file name (add the entry by hand first)" % f)
                continue
            targets.append(entry)
    else:
        targets = list(raw["faces"])

    # 2. 해시 계산. 승인된 얼굴의 해시가 바뀌면 (그림이 바뀜) 거절한다.
    changed, missing = 0, []
    for e in targets:
        fp = folder / e["file"]
        if not fp.exists():
            missing.append(e["id"])
            c.say("missing  %-14s %s (file not in the faces folder yet)" % (e["id"], e["file"]))
            continue
        if not _inside(fp, folder) or not fp.resolve().is_file():
            refused.append(e["id"])
            c.say("REFUSED  %-14s %s: points outside the faces folder" % (e["id"], e["file"]))
            continue
        sha = registry.sha256_of_file(fp)
        if e["image_sha256"] == sha:
            c.say("same     %-14s %s %s" % (e["id"], e["file"], sha[:12]))
        elif e["status"] == "approved" and e["image_sha256"] is not None:
            refused.append(e["id"])
            c.say("REFUSED  %-14s %s: the image changed after approval (set status to null by hand, "
                  "then register again)" % (e["id"], e["file"]))
        else:
            e["image_sha256"] = sha
            changed += 1
            c.say("recorded %-14s %s %s" % (e["id"], e["file"], sha[:12]))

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
    """부위 면적 검사 결과를 짧은 글자로."""
    if check is None:
        return "no face input"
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
    """얼굴별 맞음 표 (콘솔용 영어). region_checks: {face id: {vc id: check_region 결과} | None}.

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
    return vcs, settings


def _detector(env, settings):
    """검출기: 테스트가 넣은 것, 아니면 진짜 MediaPipe (그때만 import)."""
    if env.get("detector") is not None:
        return env["detector"]
    return face_input.make_mediapipe_detector(settings)


def save_intake_overlays(face_id, visible_changes, root, strings=None, font=None):
    """얼굴 입력 위에 보이는 변화마다 부위 윤곽을 그리고 label.overlay 띠를 붙여 저장한다.

    -> 저장한 경로 목록. 위치: <data root>/overlays/intake/<face id>/<보이는 변화 id>.png
    """
    fi = face_input.load_face_input(face_id, root)
    out_dir = paths.overlays_dir(root) / INTAKE_OVERLAY_FOLDER / face_id
    saved = []
    for vc_id, vc in visible_changes.items():
        drawn = regions.draw_outline(fi["image"], vc["region"], fi["landmarks"])
        labelled, _ = labels.add_label(drawn, "overlay", strings=strings, font=font)
        target = out_dir / ("%s.png" % vc_id)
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
    problems, checks = 0, {}
    # 1. 승인된 얼굴마다 얼굴 입력을 만든다 (거절이면 아무것도 쓰지 않는다)
    for e in approved:
        fp = folder / e["file"]
        if not fp.is_file() or not _inside(fp, folder):
            problems += 1
            checks[e["id"]] = None
            c.say("%-14s MISSING  %s is not a file in the faces folder" % (e["id"], e["file"]))
            continue
        t0 = time.perf_counter()
        res = face_input.make_face_input(fp, reg, detector, settings, root, vcs)
        secs = time.perf_counter() - t0
        if res["status"] != face_input.OK:
            problems += 1
            checks[e["id"]] = None
            c.say("%-14s REJECTED %s (%.1f s)" % (e["id"], res["reason"], secs))
            continue
        checks[e["id"]] = res["regions"]
        # 2. 부위 윤곽 그림 (label.overlay 띠)
        saved = save_intake_overlays(e["id"], vcs, root, strings, font)
        c.say("%-14s ok       frontal offset %.2f%% of W, %.1f s, face input %s, %d overlays in %s" % (
            e["id"], 100 * res["frontal_offset_frac_W"], secs, res["dir"], len(saved), saved[0].parent))
    # 3. 맞음 표
    c.say("")
    for line in fit_report_lines(reg, vcs, approved, checks):
        c.say(line)
    # 4. 특징 시트
    c.say("")
    sheet = trait_sheet.make_trait_sheet(reg, root)
    if sheet["path"]:
        c.say("trait sheet: %s (faces: %s)" % (sheet["path"], ", ".join(sheet["faces"])))
    else:
        c.say("trait sheet: not written (no face input)")
    if sheet["missing"]:
        c.say("trait sheet is missing: %s" % ", ".join(sheet["missing"]))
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
    problems, checks, checked = 0, {}, []
    for e in reg["faces"].values():
        fp = folder / e["file"]
        checks[e["id"]] = None
        if not fp.is_file() or not _inside(fp, folder):
            problems += 1
            c.say("%-14s MISSING  %s is not a file in the faces folder" % (e["id"], e["file"]))
            continue
        checked.append(e)
        sha = registry.sha256_of_file(fp)
        if e["image_sha256"] is None:
            sha_text = "hash not recorded (run register)"
        elif e["image_sha256"] == sha:
            sha_text = "hash matches"
        else:
            sha_text = "HASH DIFFERS from registry"
        # 얼굴 입력과 같은 길: 가운데 정사각형 -> 검출 -> 정면 -> 부위 면적
        t0 = time.perf_counter()
        sq = face_input.square_image(face_input.read_rgb(fp), size)
        found = [np.asarray(a, dtype=np.float64).reshape(-1, 2) for a in (detector(sq) or [])]
        secs = time.perf_counter() - t0
        head = "%-14s status=%s, %s, %.1f s" % (e["id"], e["status"], sha_text, secs)
        if len(found) != 1:
            problems += 1
            c.say("%s: %s (%d faces found)" % (head, face_input.NO_FACE if not found else face_input.MULTIPLE_FACES,
                                                 len(found)))
            continue
        off = face_input.frontal_offset_frac_W(found[0])
        if off > limit:
            problems += 1
            c.say("%s: %s (offset %.2f%% of W, limit %.2f%%)" % (head, face_input.NOT_FRONTAL, 100 * off, 100 * limit))
            continue
        checks[e["id"]] = regions.check_face_regions(vcs, found[0], size)
        bad = [k for k, v in checks[e["id"]].items() if v["status"] != regions.OK]
        if bad:
            problems += 1
        c.say("%s: one face, frontal (offset %.2f%% of W), regions %s" % (
            head, 100 * off, "all in bounds" if not bad else "out of bounds: " + ", ".join(bad)))
    c.say("")
    for line in fit_report_lines(reg, vcs, list(reg["faces"].values()), checks):
        c.say(line)
    c.say("")
    c.say("checked %d file(s); swap used at end: %s" % (len(checked), _swap_text(swap_reader)))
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
    keys = ("method", "visible_change", "status", "reason", "message", "prepare_seconds", "gen_seconds",
            "peak_memory_mb", "swap_growth_mb", "exceeded", "verdict", "methods_updated")
    c.say(json.dumps({k: rec.get(k) for k in keys}, indent=2))
    return OK if rec["status"] == "ok" else DONE_WITH_PROBLEMS


# ---------------- practice / batch ----------------
def _print_summary(c, summary, root):
    c.say("%s: planned %d, ran %d, ok %d, failed %d" % (
        summary["kind"], summary["planned"], summary["ran"], summary["ok"], summary["failed"]))
    for s in summary["skipped"]:
        c.say("skipped  %-14s %s v%s (%s)" % (s["face_id"] or "-", s["cell"], s["version"], s["reason"]))
    for mid, info in summary["methods"].items():
        c.say("method   %-8s pairs %d, ok %d, failed %d, starts %d" % (
            mid, info["pairs"], info["ok"], info["failed"], info["starts"]))
    c.say("files: %s/{illustrations,originals,overlays}/<id>.png, records: %s" % (root, paths.manifest_path(root)))


def _run(args, env, kind):
    from simulator import runner
    c = env["console"]
    p = resolve_paths(args)
    kw = dict(root=p["root"], config_dir=p["config_dir"], cells_path=p["cells_path"],
              registry_path=p["registry_path"], log=c.say)
    kw.update(env.get("run_options") or {})
    fn = runner.run_practice if kind == "practice" else runner.run_batch
    cell_ids = list(args.cells_to_run) or None
    try:
        summary = fn(cell_ids, **kw)
    except runner.UnfrozenCellError as ex:
        c.error("%s [%s]. Freeze a cell with: python -m simulator freeze CELL" % (ex, ex.error_key))
        return NOT_STARTED
    except runner.RunnerError as ex:
        c.error("%s [%s]" % (ex, ex.error_key))
        return NOT_STARTED
    except (config.ConfigError, FileNotFoundError) as ex:
        c.error(str(ex))
        return NOT_STARTED
    _print_summary(c, summary, p["root"])
    return DONE_WITH_PROBLEMS if summary["failed"] else OK


def cmd_practice(args, env):
    return _run(args, env, "practice")


def cmd_batch(args, env):
    return _run(args, env, "batch")


# ---------------- freeze ----------------
def cmd_freeze(args, env):
    """셀과 편집 프롬프트를 보여 주고, 주인이 셀 id 를 그대로 쳐야만 고정한다."""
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
    c.say("prompt source:  %s" % entry.get("prompt_source"))
    c.say("edit prompt:")
    c.say("  %s" % (entry["edit_prompt"] if entry["edit_prompt"] is not None
                    else "(none: this method does not use an edit prompt)"))
    # 이 버전의 연습 기록을 보여 준다 (주인이 결과를 보고 고정하므로)
    try:
        recs = manifest.query(manifest.load(p["root"]), kind="practice", cell=entry["cell"],
                              cell_version=entry["version"])
    except (ValueError, OSError):
        recs = []
    if recs:
        for r in recs:
            c.say("practice:       %s %s%s" % (r["id"], r["status"], "" if r["reason"] is None else " (%s)" % r["reason"]))
    else:
        c.say("practice:       no practice illustration for this version in %s" % p["root"])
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
    done = cells_mod.freeze(entry["cell"], p["cells_path"], visible_changes=vcs, methods=methods)
    c.say("frozen %s version %d on %s" % (done["cell"], done["version"], done["frozen_at"]))
    return OK


# ---------------- serve ----------------
def cmd_serve(args, env):
    from simulator import backend   # fastapi 는 이 명령에서만 읽는다
    c = env["console"]
    app = backend.create_app(args.data_root, args.review, config_dir=args.config_dir, registry_path=args.registry)
    server = backend.make_server(app, args.port, log_level="info")
    ctx = app.state.ctx
    c.say("backend on http://%s:%d  review=%s  data=%s  ratings=%s  (Ctrl+C stops it)" % (
        backend.BIND_HOST, args.port, ctx.review_mode, ctx.root, ctx.ratings_path))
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
                    "Order: register -> edit the registry by hand -> intake -> measure -> practice -> "
                    "freeze -> batch -> serve --review. See sim/COMMANDS.md.")
    sub = ap.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True

    sp = sub.add_parser("register", help="record the SHA-256 of sample-face files in the registry's faces folder")
    sp.add_argument("files", nargs="*", help="files inside the faces folder (default: every registry entry)")
    _common(sp)

    sp = sub.add_parser("intake", help="make face inputs for approved faces; print the fit report; "
                                       "save region overlays and the trait sheet")
    sp.add_argument("--check", action="store_true",
                    help="only check every registry file (detection, frontal, region bounds); write nothing")
    _common(sp)

    sp = sub.add_parser("measure", help="measure one AI method on the practice face")
    sp.add_argument("method_id", help="method id, e.g. B2")
    sp.add_argument("--visible-change", default=None, help="visible change id, e.g. P-03 (default: first cell)")
    sp.add_argument("--no-write-methods", action="store_true",
                    help="do not write run_locally into methods.json")
    sp.add_argument("--measurements", default=None, help="measurements file (default sim/measurements.json)")
    _common(sp)

    sp = sub.add_parser("practice", help="make practice illustrations of the practice face for the given cells")
    sp.add_argument("cells_to_run", nargs="+", metavar="CELL", help="cell id, e.g. P-03.B2")
    _common(sp, cells_opt=True)

    sp = sub.add_parser("freeze", help="freeze a cell's edit prompt (you type the cell id to confirm)")
    sp.add_argument("cell", metavar="CELL", help="cell id, e.g. P-03.B2")
    _common(sp, registry_opt=False, cells_opt=True)

    sp = sub.add_parser("batch", help="make illustrations for every approved rated face x frozen cell that fits")
    sp.add_argument("cells_to_run", nargs="*", metavar="CELL",
                    help="only these cells (all must be frozen; default: every frozen cell)")
    _common(sp, cells_opt=True)

    sp = sub.add_parser("serve", help="start the local backend on 127.0.0.1")
    sp.add_argument("--review", action="store_true", help="turn on review mode (blind rating, practice, summary)")
    sp.add_argument("--port", type=int, default=8765, help="port (default 8765; 0 = any free port)")
    _common(sp)
    return ap


HANDLERS = {"register": cmd_register, "intake": cmd_intake, "measure": cmd_measure, "practice": cmd_practice,
            "freeze": cmd_freeze, "batch": cmd_batch, "serve": cmd_serve}


def main(argv=None, *, out=None, err=None, stdin=None, detector=None, swap_reader=None, run_options=None,
         server_hook=None):
    """명령 하나를 실행하고 종료 코드를 돌려준다.

    테스트용 키워드: out/err (출력), stdin (freeze 확인 입력), detector (가짜 검출기),
    swap_reader (intake --check), run_options (runner / measure 에 더 넘길 인자, 예: allow_fake),
    server_hook (serve: 서버 객체를 받는 함수).
    """
    args = build_parser().parse_args(argv)
    env = {"console": Console(out, err), "stdin": stdin, "detector": detector, "swap_reader": swap_reader,
           "run_options": run_options, "server_hook": server_hook}
    try:
        return HANDLERS[args.command](args, env)
    except config.ConfigError as ex:
        env["console"].error(str(ex))
        return NOT_STARTED

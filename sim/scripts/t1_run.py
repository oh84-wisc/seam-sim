"""T1: transfer check on ONE ChatGPT-generated face (T-01), methods A and B2 (spec specs/T1-transfer-check.md).

Throwaway, local only: no network, no paid API, T-01 is never uploaded. Frozen files are only READ.
Usage: .venv/bin/python f0/scripts/t1_run.py --methods A        (setup + method A + sheet)
       .venv/bin/python f0/scripts/t1_run.py --methods B2       (only after a restart; swap gate inside)
"""
import argparse
import csv
import hashlib
import json
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cv2
import numpy as np
from PIL import Image, ImageDraw

import f0lib
import h_drift
import h_sampler
import m_a
import t1_lib

ROOT = f0lib.ROOT
SRC = f0lib.DATA / "transfer" / "T-01.png"
OUT = ROOT / "results" / "transfer"
RAWD = f0lib.DATA / "transfer_work"          # git-ignored work folder (raw results, masks)
EDIT_SEED = 3101                              # one edit seed for T-01, recorded here and in the CSV
COLS = ["face_id", "procedure_id", "method_id", "status", "failure_reason", "gen_seconds", "peak_rss_mb",
        "swap_before_mb", "swap_after_mb", "swap_max_delta_mb", "change_inside_mean", "drift_outside_mean",
        "drift_outside_face_mean", "drift_raw_outside_mean", "edit_seed", "steps", "guidance", "area_pct",
        "area_check", "output_raw_path", "notes"]


def setup():
    """T1-1 and T1-2: check the source, resize, find landmarks. Returns (img, lm, header_notes)."""
    im = Image.open(SRC)
    if im.mode != "RGB" or im.width != im.height:
        raise SystemExit("T-01 must be a square RGB image, got %s %s" % (im.mode, im.size))
    sha = hashlib.sha256(SRC.read_bytes()).hexdigest()
    method = "none (already 1024)" if im.size == (1024, 1024) else "PIL LANCZOS resize %dx%d -> 1024x1024" % im.size
    img = im if im.size == (1024, 1024) else im.resize((1024, 1024), Image.LANCZOS)
    RAWD.mkdir(parents=True, exist_ok=True)
    img.save(RAWD / "T-01_1024.png")
    lm = f0lib.detect(np.array(img))
    if lm is None:                                   # T1-2: stop, never place landmarks by hand
        raise SystemExit("T1-2: MediaPipe found no face on T-01. Stopping; no hand-placed landmarks.")
    notes = ["source=f0/data/transfer/T-01.png", "source_size=%dx%d" % im.size, "source_mode=RGB",
             "source_sha256=" + sha, "resize=" + method, "edit_seed=%d" % EDIT_SEED,
             "provenance_file=" + ("present" if (SRC.parent / "T-01_PROVENANCE.txt").exists() else "absent")]
    return img, lm, notes


def read_rows(path):
    if not path.exists():
        return []
    lines = [l for l in path.read_text(encoding="utf-8").splitlines() if not l.startswith("#")]
    return list(csv.DictReader(lines))


def write_rows(path, header_notes, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write("# T1 transfer check: ONE AI-generated face (T-01), one rater, not part of F0. Illustrations, not predictions.\n")
        for n in header_notes:
            f.write("# " + n + "\n")
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(rows)


def run_cell(method, img_arr, geom, proc, pid, state):
    """One result. Returns (row, result_array or None)."""
    row = {c: "" for c in COLS}
    row.update(face_id="T-01", procedure_id=pid, method_id=method, edit_seed=EDIT_SEED)
    sw0 = h_sampler.read_swap_mb()
    t0 = time.perf_counter()
    try:
        if method == "A":
            field, _ = m_a.displacement_field(geom.region, geom.dist, geom.D, proc["warp"])
            out = m_a.warp_image(img_arr, field, geom.dist, geom.D)
            row.update(steps="n/a", guidance="n/a")
        else:
            out, raw = state["b2"](img_arr, geom, proc)
            row.update(steps=state["cfg"]["steps"], guidance=state["cfg"]["guidance"])
            row["drift_raw_outside_mean"] = "%.4f" % h_drift.raw_outside_drift(img_arr, raw, geom)
            Image.fromarray(raw).save(RAWD / ("T-01_%s_B2_rawinpaint.png" % pid))
        row["gen_seconds"] = "%.3f" % (time.perf_counter() - t0)
        sw1 = h_sampler.read_swap_mb()
        row.update(swap_before_mb="%.1f" % sw0, swap_after_mb="%.1f" % sw1,
                   swap_max_delta_mb="%.1f" % (max(sw0, sw1) - state["baseline"]),
                   peak_rss_mb="%.0f" % (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1048576))
        if out.std() <= 10:
            raise ValueError("bad_output")
        m = h_drift.drift_metrics(img_arr, out, geom)
        row.update({k: "%.4f" % v for k, v in m.items()})
        row["status"] = "ok"
        return row, out
    except Exception as e:                                     # recorded failure, no silent retry
        row.update(status="failed", failure_reason="error:" + type(e).__name__,
                   gen_seconds="%.3f" % (time.perf_counter() - t0))
        sys.stderr.write("T1 %s %s failed: %r\n" % (method, pid, e))
        return row, None


def make_b2():
    """Load SDXL inpainting once (offline), return (callable, cfg). Same settings as F0 (m_b2.B2_CFG)."""
    import m_b2
    import torch
    m_b2.go_offline()
    cfg = dict(m_b2.B2_CFG)
    meth = m_b2.MethodB2()
    meth.load(cfg)

    def gen(img_arr, geom, proc):
        gen_ = torch.Generator("cpu").manual_seed(EDIT_SEED)
        mask = Image.fromarray((geom.region * 255).astype(np.uint8))
        res = meth.pipe(prompt=proc["b2_prompt"], image=Image.fromarray(img_arr), mask_image=mask, height=1024,
                        width=1024, num_inference_steps=int(cfg["steps"]), guidance_scale=float(cfg["guidance"]),
                        strength=float(cfg["strength"]), generator=gen_)
        torch.mps.synchronize()
        raw = np.asarray(res.images[0].convert("RGB"))
        feather = float(proc["b2_feather_frac_of_W"]) * geom.W
        return m_b2.composite(img_arr, raw, geom.dist, geom.D, feather), raw
    return gen, cfg


def build_outputs(img, procs, rows):
    """T1-6: labeled sheet and Compare-ready pairs (labeled original and labeled result, same size 1024x1104)."""
    pairs = OUT / "pairs"
    pairs.mkdir(parents=True, exist_ok=True)
    orig_l = f0lib.add_label(img, "original")
    orig_l.save(OUT / "T-01_original_labeled.png")
    methods = ["A", "B2"]
    T = 480
    TH = int(T * 1104 / 1024)                  # tile height incl. the label strip
    font = f0lib._font()
    sheet = Image.new("RGB", (T * 3, (TH + 28) * len(procs)), (40, 40, 44))
    d = ImageDraw.Draw(sheet)
    for r, pid in enumerate(procs):
        tiles = [("original", orig_l)]
        for m in methods:
            p = RAWD / ("T-01_%s_%s.png" % (pid, m))
            row = next((x for x in rows if x["procedure_id"] == pid and x["method_id"] == m), None)
            if row and row["status"] == "ok" and p.exists():
                lab = f0lib.add_label(Image.open(p).convert("RGB"), "result")
                lab.save(pairs / ("T-01_%s_%s_result.png" % (pid, m)))
                orig_l.save(pairs / ("T-01_%s_%s_original.png" % (pid, m)))
                tiles.append((m, lab))
            else:
                tiles.append((m, None))
        for c, (name, tile) in enumerate(tiles):
            x, y = c * T, r * (TH + 28)
            d.text((x + 6, y + 3), "%s  %s" % (pid, name), font=font, fill=(245, 245, 245))
            if tile is None:
                d.rectangle([x + 4, y + 28, x + T - 4, y + 28 + TH - 4], outline=(120, 120, 120))
                d.text((x + 20, y + 28 + TH // 2), "%s: no result (not run or failed)" % name, font=font, fill=(200, 200, 200))
            else:
                sheet.paste(tile.resize((T, int(T * tile.height / tile.width)), Image.LANCZOS), (x, y + 28))
    sheet.save(OUT / "T1_sheet.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--methods", default="A")
    methods = ap.parse_args().methods.split(",")
    OUT.mkdir(parents=True, exist_ok=True)
    img, lm, notes = setup()
    img_arr = np.asarray(img)
    procs = json.loads((ROOT / "procedures.json").read_text(encoding="utf-8"))["procedures"]
    geoms, area_rows = {}, []
    for pid, proc in procs.items():                    # T1-3: area vs frozen bounds, reported not hidden
        g = h_drift.build_geometry(lm, proc)
        geoms[pid] = g
        a = t1_lib.area_pct(g.region)
        area_rows.append((pid, a, t1_lib.area_check(a, proc)))
    sw = h_sampler.read_swap_mb()
    print("swap used before run: %.1f MB" % sw)
    state = {"baseline": sw}
    rows = [r for r in read_rows(OUT / "transfer.csv") if r["method_id"] not in methods]
    for m in methods:
        if m == "B2":
            if not t1_lib.swap_gate(sw):               # T1-5 / D57: stop, owner restarts
                print("STOP: swap used %.0f MB is not below 1024 MB. B2 not run; owner should restart the Mac." % sw)
                notes.append("B2 not run: swap used %.0f MB at start (limit 1024 MB, D57)" % sw)
                continue
            state["b2"], state["cfg"] = make_b2()
        consecutive_slow = 0
        for pid, proc in procs.items():
            row, out = run_cell(m, img_arr, geoms[pid], proc, pid, state)
            a = next(x for x in area_rows if x[0] == pid)
            row.update(area_pct="%.3f" % a[1], area_check=a[2])
            if out is not None:
                path = RAWD / ("T-01_%s_%s.png" % (pid, m))
                Image.fromarray(out).save(path)
                row["output_raw_path"] = str(path.relative_to(ROOT.parent))
            rows.append(row)
            print(m, pid, row["status"], row["gen_seconds"], "drift_out", row["drift_outside_mean"])
            if m == "B2":                               # stop rules (F0 6.1) 2 and 3 for B2; 4 = crash ends the process
                slow = row["gen_seconds"] != "" and float(row["gen_seconds"]) > 600
                consecutive_slow = consecutive_slow + 1 if slow else 0
                swap_hit = row["swap_max_delta_mb"] != "" and float(row["swap_max_delta_mb"]) > 2048
                if consecutive_slow >= 2 or swap_hit or row["status"] == "failed":
                    notes.append("B2 stopped early after %s (slow x2, swap +2GB, or failure); remaining cells not run" % pid)
                    break
    rows.sort(key=lambda r: (r["method_id"], r["procedure_id"]))
    notes += ["area_checks: " + "; ".join("%s=%.3f%% %s" % x for x in area_rows)]
    old = (OUT / "transfer.csv")
    write_rows(old, notes, rows)
    build_outputs(img, list(procs), rows)
    (OUT / "area_checks.json").write_text(json.dumps({p: {"area_pct": a, "check": c} for p, a, c in area_rows}, indent=1))
    (OUT / "landmarks_W_D.json").write_text(json.dumps({"W": geoms["P-01"].W, "D": geoms["P-01"].D}))


if __name__ == "__main__":
    main()

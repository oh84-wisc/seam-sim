"""T1 part 2: method B2 on T-01 through the F0 worker/sampler path (spec T1-4, T1-5).

Uses the frozen F0 worker (m_b2.py -> h_worker.worker_main) as a separate process, the F0 1 s sampler (h_sampler.Sampler)
and the F0 rule numbers (h_rules.RuleConfig). It does NOT use h_harness.Harness, because that writes measurements.csv /
runs.json (frozen). Nothing frozen is edited. Local only: no network, no paid API, no upload of T-01.
Usage: .venv/bin/python f0/scripts/t1_b2.py
"""
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import numpy as np
from PIL import Image

import f0lib
import h_drift
import h_rules
import h_sampler
import m_b2
import t1_lib
import t1_run as T

PYTHON = sys.executable
HARD_TIMEOUT_S = h_rules.RULE_CFG_DEFAULT.hard_timeout_s     # 20 minutes (F0 rule 2)
SLOW_S = h_rules.RULE_CFG_DEFAULT.slow_s                     # 10 minutes (F0 rule 2)
SWAP_CAP_MB = h_rules.RULE_CFG_DEFAULT.swap_cap_mb           # +2 GB over the run baseline (F0 rule 3)


def reader(proc, q):
    for line in proc.stdout:
        try:
            q.put(json.loads(line))
        except ValueError:
            pass
    q.put(None)


def kill(proc):
    if proc is not None and proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)          # 20-minute hard timeout: kill the whole worker group
        except ProcessLookupError:
            pass
        proc.wait()


def main():
    sw0 = h_sampler.read_swap_mb()
    print("swap used before run: %.1f MB" % sw0)
    if not t1_lib.swap_gate(sw0):                         # T1-5: stop, nothing else is done
        raise SystemExit("STOP: swap used %.1f MB is not below 1024 MB. B2 not run; owner should restart the Mac." % sw0)
    T.OUT.mkdir(parents=True, exist_ok=True)
    img, lm, notes = T.setup()
    img_arr = np.asarray(img)
    procs = json.loads((T.ROOT / "procedures.json").read_text(encoding="utf-8"))["procedures"]
    geoms, area_rows = {}, []
    maskdir = T.RAWD / "masks"
    maskdir.mkdir(parents=True, exist_ok=True)
    for pid, proc in procs.items():
        g = h_drift.build_geometry(lm, proc)
        geoms[pid] = g
        a = t1_lib.area_pct(g.region)
        area_rows.append((pid, a, t1_lib.area_check(a, proc)))
        Image.fromarray((g.region * 255).astype(np.uint8)).save(maskdir / (pid + ".png"))
    # worker: the frozen F0 B2 worker in its own process group (so the hard timeout can kill it cleanly)
    cfg = dict(m_b2.B2_CFG, method_id="B2")
    cfg_path = T.RAWD / "worker_cfg_B2.json"
    cfg_path.write_text(json.dumps(cfg))
    errlog = open(T.RAWD / "worker_B2.log", "ab")          # git-ignored work folder
    proc = subprocess.Popen([PYTHON, str(Path(m_b2.__file__)), "--config", str(cfg_path)], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=errlog, text=True, bufsize=1, start_new_session=True)
    q = queue.Queue()
    threading.Thread(target=reader, args=(proc, q), daemon=True).start()
    t_load = time.time()
    ready = q.get(timeout=1800)
    if not ready or ready.get("type") != "ready":
        kill(proc)
        raise SystemExit("B2 worker died during load (see %s)" % (T.RAWD / "worker_B2.log"))
    load_s = ready["model_load_seconds"]
    baseline = h_sampler.swap_baseline()                  # F0 rule: median of 3 readings after the model load
    print("model load %.1f s, swap baseline after load %.1f MB" % (load_s, baseline))
    rows = [r for r in T.read_rows(T.OUT / "transfer.csv") if r["method_id"] != "B2"]
    consecutive_slow, total_gen, stop = 0, 0.0, None
    for pid, proc_def in procs.items():
        row = {c: "" for c in T.COLS}
        row.update(face_id="T-01", procedure_id=pid, method_id="B2", edit_seed=T.EDIT_SEED, steps=cfg["steps"],
                   guidance=cfg["guidance"], area_pct="%.3f" % next(a[1] for a in area_rows if a[0] == pid),
                   area_check=next(a[2] for a in area_rows if a[0] == pid))
        g = geoms[pid]
        out_p, raw_p = T.RAWD / ("T-01_%s_B2.png" % pid), T.RAWD / ("T-01_%s_B2_rawinpaint.png" % pid)
        job = dict(face_id="T-01", procedure_id=pid, attempt=1, edit_seed=T.EDIT_SEED, input_path=str(T.RAWD / "T-01_1024.png"),
                   mask_path=str(maskdir / (pid + ".png")), procedure=proc_def, W=g.W, D_px=g.D,
                   output_path=str(out_p), extra_output_path=str(raw_p))
        sampler = h_sampler.Sampler(proc.pid, interval=1.0)
        sampler.start()
        t0 = time.monotonic()
        proc.stdin.write(json.dumps({"type": "job", "job_id": "T-01/%s/1" % pid, "job": job}) + "\n")
        proc.stdin.flush()
        reason, msg = None, None
        try:
            msg = q.get(timeout=HARD_TIMEOUT_S)
        except queue.Empty:
            reason = "timeout"                            # F0 rule 2: one attempt reaching 20 minutes
            kill(proc)
        elapsed = time.monotonic() - t0
        summ = sampler.stop()
        if reason is None and msg is None:                # worker died without a result (F0 rule 4)
            reason = "oom" if proc.wait() < 0 else "error"
        mx, inc = summ.swap_deltas(baseline)
        row.update(peak_rss_mb="%.0f" % summ.peak_rss_mb if summ.peak_rss_mb else "", swap_before_mb="%.1f" % summ.swap_start_mb,
                   swap_after_mb="%.1f" % summ.swap_end_mb, swap_max_delta_mb="%.1f" % mx)
        if reason:
            row.update(status="failed", failure_reason=reason, gen_seconds="%.3f" % elapsed)
        elif not msg["ok"]:
            row.update(status="failed", failure_reason="error:" + str(msg.get("notes", "")), gen_seconds="%.3f" % msg["gen_seconds"])
        else:
            out = np.asarray(Image.open(out_p).convert("RGB"))
            raw = np.asarray(Image.open(raw_p).convert("RGB"))
            row.update(gen_seconds="%.3f" % msg["gen_seconds"])
            if msg.get("gpu_mem_peak_mb") is not None:
                row["notes"] = "gpu_mem_peak_mb=%.0f (mps driver sampled)" % msg["gpu_mem_peak_mb"]
            if out.std() <= 10:
                row.update(status="failed", failure_reason="bad_output")
            else:
                m = h_drift.drift_metrics(img_arr, out, g)
                row.update({k: "%.4f" % v for k, v in m.items()})
                row["drift_raw_outside_mean"] = "%.4f" % h_drift.raw_outside_drift(img_arr, raw, g)
                row["status"] = "ok"
                row["output_raw_path"] = str(out_p.relative_to(T.ROOT.parent))
        rows.append(row)
        gs = float(row["gen_seconds"]) if row["gen_seconds"] else 0.0
        total_gen += gs
        print("B2", pid, row["status"], row["gen_seconds"], "swap_delta", row["swap_max_delta_mb"], "drift_out", row["drift_outside_mean"], flush=True)
        # F0 stop rules 2, 3, 4, 5 (rule 1 = setup cap, not applicable here: no setup problem)
        consecutive_slow = consecutive_slow + 1 if gs > SLOW_S else 0
        if reason in ("timeout", "oom"):
            stop = "rule %d (%s) after %s" % (2 if reason == "timeout" else 4, reason, pid)
        elif consecutive_slow >= 2:
            stop = "rule 2 (two consecutive attempts above 10 min) after %s" % pid
        elif mx > SWAP_CAP_MB:
            stop = "rule 3 (swap +%.0f MB over baseline) after %s" % (mx, pid)
        elif total_gen > 28800:
            stop = "rule 5 (8 h budget) after %s" % pid
        elif row["status"] == "failed":
            stop = "failure (%s) after %s; no retry per T1 spec" % (row["failure_reason"], pid)
        if stop:
            notes.append("B2 stopped early: " + stop + "; remaining cells not run")
            print("STOP:", stop)
            break
    if proc.poll() is None:
        try:
            proc.stdin.write(json.dumps({"type": "quit"}) + "\n")
            proc.stdin.flush()
            proc.wait(timeout=30)
        except Exception:
            pass
        kill(proc)
    notes.append("B2 via F0 worker m_b2.py (separate process), F0 Sampler 1 s, hard timeout %d s; model_load_seconds=%.1f; "
                 "swap_baseline_mb=%.1f; swap_gate_at_start_mb=%.1f; settings=%s" % (HARD_TIMEOUT_S, load_s, baseline, sw0,
                 {k: cfg[k] for k in ("steps", "guidance", "strength", "memory_options")}))
    notes.append("peak_rss_mb for B2 = F0 sampler (worker RSS, max of 1 s samples); for A it was ru_maxrss in-process")
    rows.sort(key=lambda r: (r["method_id"], r["procedure_id"]))
    notes += ["area_checks: " + "; ".join("%s=%.3f%% %s" % x for x in area_rows)]
    T.write_rows(T.OUT / "transfer.csv", notes, rows)
    T.build_outputs(img, list(procs), rows)
    print("done; total gen seconds %.1f" % total_gen)


if __name__ == "__main__":
    main()

"""Harness (S3) shared pieces: constants, paths, row and run stores, final-row logic, AC-M1 checks.

Throwaway spike code. All faces are AI-generated. No visible UI text lives here (strings.json).
Spec: specs/F0-spike.md sections 6.3, 7.1, 7.2, 12 (AC-M1).
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

import f0lib

METHODS = ["A", "B1", "B2", "B3", "B4"]
STATUSES = ("ok", "failed", "skipped", "not_applicable")
FAILED_REASONS = ("error", "bad_output", "timeout", "oom")
OWNER_SKIP_REASON = "owner_decision_not_run"       # spec A5 / D65: the owner decided not to run the method
SKIP_REASONS = tuple("stop_rule_%d" % n for n in range(1, 6)) + (OWNER_SKIP_REASON,)
NA_REASON = "not_applicable"

# spec 7.1, in order
COLUMNS = [
    "run_id", "superseded", "face_id", "procedure_id", "method_id", "attempt", "timestamp", "status",
    "failure_reason", "is_first_image", "gen_seconds", "peak_rss_mb", "gpu_mem_peak_mb",
    "mem_pressure_min_free_pct", "swap_max_delta_mb", "swap_image_increase_mb", "change_inside_mean",
    "drift_outside_mean", "drift_outside_face_mean", "drift_raw_outside_mean", "drift_flag_auto",
    "noop_flag_auto", "edit_seed", "steps", "guidance", "quantization", "model_id", "model_sha256",
    "frozen_hash", "output_raw_path", "output_labeled_path", "notes",
]
BOOL_COLS = {"superseded", "is_first_image", "drift_flag_auto", "noop_flag_auto"}
INT_COLS = {"attempt", "edit_seed"}
FLOAT_COLS = {"gen_seconds", "peak_rss_mb", "gpu_mem_peak_mb", "mem_pressure_min_free_pct", "swap_max_delta_mb",
              "swap_image_increase_mb", "change_inside_mean", "drift_outside_mean", "drift_outside_face_mean",
              "drift_raw_outside_mean", "guidance"}
MIXED_INT = {"steps"}          # int, or the text n/a
# ok rows need all fields except these (spec 7.1); drift_raw_outside_mean is required for B2 only.
OK_OPTIONAL = {"failure_reason", "drift_raw_outside_mean", "gpu_mem_peak_mb", "notes"}
FAILED_REQUIRED = ["run_id", "face_id", "procedure_id", "method_id", "attempt", "timestamp", "status",
                   "failure_reason", "gen_seconds"]
ID_REQUIRED = ["run_id", "face_id", "procedure_id", "method_id", "timestamp", "status", "failure_reason"]
NOTE_AI = "Faces in this project are AI-generated. Harness data, throwaway spike (F0)."


# ---------------- time ----------------
def iso(t):
    """epoch seconds -> ISO 8601 text with local offset, millisecond precision."""
    return _dt.datetime.fromtimestamp(t).astimezone().isoformat(timespec="milliseconds")


def to_epoch(ts):
    if isinstance(ts, (int, float)):
        return float(ts)
    return _dt.datetime.fromisoformat(ts).timestamp()


# ---------------- paths ----------------
class Paths:
    """All harness locations. Tests pass temp dirs; the real run uses f0/ defaults."""

    def __init__(self, root=None, data=None, results=None):
        self.root = Path(root) if root else f0lib.ROOT
        self.data = Path(data) if data else self.root / "data"
        self.results = Path(results) if results else self.root / "results"

    raw = property(lambda s: s.data / "raw")
    labeled = property(lambda s: s.data / "labeled")
    calibration = property(lambda s: s.data / "calibration")
    masks = property(lambda s: s.data / "masks")
    landmarks = property(lambda s: s.data / "landmarks")
    logs = property(lambda s: s.data / "logs")
    measurements = property(lambda s: s.results / "measurements.csv")
    pilot_csv = property(lambda s: s.results / "pilot.csv")
    runs_json = property(lambda s: s.results / "runs.json")
    frozen = property(lambda s: s.results / "FROZEN.txt")
    procedures = property(lambda s: s.root / "procedures.json")
    decision_config = property(lambda s: s.root / "decision_config.json")
    analysis_config = property(lambda s: s.root / "analysis_config.json")

    def rel(self, p):
        return str(Path(p).relative_to(self.root))


def load_analysis_config(paths):
    cfg = json.loads(paths.analysis_config.read_text(encoding="utf-8"))
    return {"drift_flag_threshold": float(cfg["drift_flag_threshold"]),
            "noop_threshold": float(cfg["noop_threshold"])}


# ---------------- frozen hash (spec 4.2) ----------------
def compute_frozen_hash(paths):
    h = hashlib.sha256()
    h.update(paths.procedures.read_bytes())
    h.update(paths.decision_config.read_bytes())
    return h.hexdigest()


def write_frozen(paths, date):
    """Used by the S5 freeze step (and tests). analysis_config.json is deliberately NOT part of the hash."""
    paths.results.mkdir(parents=True, exist_ok=True)
    paths.frozen.write_text("frozen_hash: %s\ndate: %s\n" % (compute_frozen_hash(paths), date), encoding="utf-8")


def read_frozen_hash(paths):
    if not paths.frozen.exists():
        return None
    m = re.search(r"\b([0-9a-f]{64})\b", paths.frozen.read_text(encoding="utf-8"))
    return m.group(1) if m else None


# ---------------- value formatting ----------------
def fmt_value(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        return repr(round(v, 4))
    return str(v)


def parse_value(col, s):
    if s is None or s == "":
        return None
    if col in BOOL_COLS:
        return s == "true"
    if col in INT_COLS:
        return int(s)
    if col in FLOAT_COLS or col in MIXED_INT:
        try:
            return int(s) if col in MIXED_INT else float(s)
        except ValueError:
            return s            # "n/a"
    return s


def _atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# ---------------- row validation (spec 7.1, AC-M1) ----------------
def _empty(v):
    return v is None or v == ""


def row_problems(row, faces, procs):
    p = []
    extra = set(row) - set(COLUMNS)
    if extra:
        p.append("unknown columns %s" % sorted(extra))
    if row.get("face_id") not in faces:
        p.append("face_id outside the face set: %r" % row.get("face_id"))
    if row.get("procedure_id") not in procs:
        p.append("procedure_id outside the procedure set: %r" % row.get("procedure_id"))
    if row.get("method_id") not in METHODS:
        p.append("unknown method_id %r" % row.get("method_id"))
    st = row.get("status")
    if st not in STATUSES:
        p.append("bad status %r" % st)
        return p
    if st == "ok":
        need = [c for c in COLUMNS if c not in OK_OPTIONAL]
        if row.get("method_id") == "B2":
            need.append("drift_raw_outside_mean")
        p += ["ok row missing %s" % c for c in need if _empty(row.get(c))]
    elif st == "failed":
        p += ["failed row missing %s" % c for c in FAILED_REQUIRED if _empty(row.get(c))]
        if row.get("failure_reason") not in FAILED_REASONS:
            p.append("failed row reason %r not a code" % row.get("failure_reason"))
    else:
        p += ["%s row missing %s" % (st, c) for c in ID_REQUIRED if _empty(row.get(c))]
        want = NA_REASON if st == "not_applicable" else None
        r = row.get("failure_reason")
        if st == "skipped" and r not in SKIP_REASONS:
            p.append("skipped row reason %r not a stop_rule code or %r" % (r, OWNER_SKIP_REASON))
        if want and r != want:
            p.append("not_applicable row reason must be %r" % want)
    return p


# ---------------- stores ----------------
class RowStore:
    """Append-only CSV (one fsync per row). `#` lines are comments (the AI-generated header note)."""

    def __init__(self, path, faces, procs):
        self.path = Path(path)
        self.faces = set(faces)
        self.procs = set(procs)

    def read(self):
        if not self.path.exists():
            return []
        with open(self.path, encoding="utf-8", newline="") as f:
            lines = [ln for ln in f if not ln.startswith("#")]
        out = []
        for d in csv.DictReader(lines):
            out.append({c: parse_value(c, d.get(c)) for c in COLUMNS})
        return out

    def append(self, row):
        probs = row_problems(row, self.faces, self.procs)
        if probs:
            raise ValueError("row rejected: " + "; ".join(probs))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        with open(self.path, "a", encoding="utf-8", newline="") as f:
            if new:
                f.write("# " + NOTE_AI + "\n")
                csv.writer(f).writerow(COLUMNS)
            csv.writer(f).writerow([fmt_value(row.get(c)) for c in COLUMNS])
            f.flush()
            os.fsync(f.fileno())

    def rewrite(self, rows):
        """Atomic rewrite (rerun supersede, flag recompute)."""
        import io
        buf = io.StringIO()
        buf.write("# " + NOTE_AI + "\n")
        w = csv.writer(buf)
        w.writerow(COLUMNS)
        for r in rows:
            w.writerow([fmt_value(r.get(c)) for c in COLUMNS])
        _atomic_write(self.path, buf.getvalue())

    def supersede_method(self, method):
        rows = self.read()
        n = 0
        for r in rows:
            if r["method_id"] == method and not r["superseded"]:
                r["superseded"] = True
                n += 1
        if n:
            self.rewrite(rows)
        return n


class RunStore:
    """runs.json: {"_note": ..., "runs": [record, ...]}; atomic writes."""

    def __init__(self, path):
        self.path = Path(path)

    def load(self):
        if not self.path.exists():
            return []
        return json.loads(self.path.read_text(encoding="utf-8"))["runs"]

    def save(self, runs):
        _atomic_write(self.path, json.dumps({"_note": NOTE_AI, "runs": runs}, indent=1, ensure_ascii=False) + "\n")

    def upsert(self, rec):
        runs = self.load()
        for i, r in enumerate(runs):
            if r["run_id"] == rec["run_id"]:
                runs[i] = rec
                break
        else:
            runs.append(rec)
        self.save(runs)

    def supersede_method(self, method, pilot=False):
        runs = self.load()
        for r in runs:
            if r["method"] == method and bool(r.get("pilot")) == pilot:
                r["superseded"] = True
        self.save(runs)


# ---------------- final rows (spec 2, 6.3) ----------------
def active(rows):
    return [r for r in rows if not r["superseded"]]


def cell_key(r):
    return (r["face_id"], r["procedure_id"], r["method_id"])


def final_rows(rows):
    """Final row per cell: the latest row (timestamp, then file order) of a non-superseded run.
    Viewer, medians and decide.py must use this; superseded rows are ignored."""
    best = {}
    for i, r in enumerate(rows):
        if r["superseded"]:
            continue
        k = cell_key(r)
        key = (to_epoch(r["timestamp"]), i)
        if k not in best or key >= best[k][0]:
            best[k] = (key, r)
    return {k: v[1] for k, v in best.items()}


def check_set(rows, runs, faces, procs, methods=METHODS, complete=True):
    """AC-M1 checks on a whole data set. Returns a list of problems (empty = pass)."""
    p = []
    fin = final_rows(rows)
    for r in rows:
        p += ["row %s/%s/%s a%s: %s" % (r["face_id"], r["procedure_id"], r["method_id"], r["attempt"], x)
              for x in row_problems(r, faces, procs)]
    cells = [(f, pr, m) for m in methods for f in faces for pr in procs]
    missing = [c for c in cells if c not in fin]
    if complete and missing:
        p.append("%d cells have no final row" % len(missing))
    fin_m = {k: v for k, v in fin.items() if k[2] in methods}      # only the methods being checked
    if complete and len(fin_m) != len(cells):
        p.append("final rows %d != %d" % (len(fin_m), len(cells)))
    p += ["final row outside the set: %r" % (k,) for k in fin_m if k not in set(cells)]
    for k, r in fin.items():
        if r["status"] not in STATUSES:
            p.append("final row bad status %r" % (k,))
    for rec in runs:
        if "memory_options" not in rec:
            p.append("run %s has no memory_options field (A3)" % rec.get("run_id"))
    runmap = {rec["run_id"]: rec for rec in runs}
    for r in rows:
        if r["status"] == "ok" and r["gpu_mem_peak_mb"] == "n/a" and r["method_id"] != "A":
            if "gpu counter unavailable" not in str(runmap.get(r["run_id"], {}).get("gpu_counter_note", "")):
                p.append("n/a GPU value for %s without a 'gpu counter unavailable' run note" % r["method_id"])
    return p

"""Stop rules 1-6 (spec 6.1), reconstructed from rows and run records only (so a resume sees the same counters).

Pure functions: no clock, no I/O. Rows come from RowStore.read(), runs from RunStore.load().
Method A is exempt from rule 2 (except the hard timeout), rule 3 and rule 5.
"""
from __future__ import annotations

from dataclasses import dataclass

from h_common import to_epoch


@dataclass(frozen=True)
class RuleConfig:
    setup_cap_min: float = 120.0       # rule 1: 2 hours of setup effort
    slow_s: float = 600.0              # rule 2: an attempt above 10 min is slow
    hard_timeout_s: float = 1200.0     # rule 2: 20 min kills the worker
    swap_cap_mb: float = 2048.0        # rule 3: 2 GB above the run baseline
    budget_s: float = 28800.0          # rule 5: 8 hours of gen_seconds


RULE_CFG_DEFAULT = RuleConfig()


@dataclass(frozen=True)
class Fired:
    rule: int
    detail: str

    @property
    def reason(self):
        return "stop_rule_%d" % self.rule


def _scope(rows, runs, method, pilot):
    """Non-superseded rows and runs of one method (rows already come from the matching CSV)."""
    rs = [r for r in runs if r["method"] == method and not r.get("superseded") and bool(r.get("pilot")) == pilot]
    ids = {r["run_id"] for r in rs}
    rw = [r for r in rows if r["method_id"] == method and not r["superseded"] and r["run_id"] in ids]
    return rw, rs


def _attempts(rows):
    return sorted((r for r in rows if r["status"] in ("ok", "failed")), key=lambda r: to_epoch(r["timestamp"]))


def setup_effort_min(run):
    return (to_epoch(run["setup_end"]) - to_epoch(run["setup_start"])) / 60.0 - float(run.get("waiting_minutes") or 0)


def rule1_effort(rows, runs):
    """Setup effort in minutes that counts toward rule 1 (waiting_minutes excluded): all runs if the method has no
    successful image yet, else the runs up to and including the one that produced the first success.
    A first success that came only after the cap was exceeded does not rescue the method (spec 6.1 rule 1)."""
    runs = sorted((r for r in runs if r.get("setup_start") and r.get("setup_end")), key=lambda r: to_epoch(r["setup_start"]))
    if not runs:
        return None
    oks = sorted((r for r in rows if r["status"] == "ok"), key=lambda r: to_epoch(r["timestamp"]))
    eff = 0.0
    for r in runs:
        eff += setup_effort_min(r)
        if oks and r["run_id"] == oks[0]["run_id"]:
            break
    return eff


def swap_by_run(rows, runs):
    """{run_id: (max swap_max_delta_mb over the run's rows, checklist_ticked)}; cumulative over the run by design."""
    out = {}
    for run in runs:
        vals = [r["swap_max_delta_mb"] for r in rows
                if r["run_id"] == run["run_id"] and isinstance(r["swap_max_delta_mb"], (int, float))]
        if vals:
            out[run["run_id"]] = (max(vals), bool(run.get("quiet_checklist_ticked")))
    return out


def swap_breach_uncounted(rows, runs, cfg=RULE_CFG_DEFAULT):
    """Run ids whose swap delta exceeded the cap while the quiet-machine checklist was NOT ticked."""
    return sorted(rid for rid, (mx, ticked) in swap_by_run(rows, runs).items() if mx > cfg.swap_cap_mb and not ticked)


def persisted_stop(rows, runs, method, pilot=False):
    """A stop rule already written down (run record or skipped rows): survives a resume."""
    rw, rs = _scope(rows, runs, method, pilot)
    for run in rs:
        f = run.get("stop_rule_fired")
        if f:
            return Fired(int(f["rule"]), f.get("detail", "persisted in run record"))
    for r in rw:
        if r["status"] == "skipped" and str(r["failure_reason"]).startswith("stop_rule_"):
            return Fired(int(r["failure_reason"].rsplit("_", 1)[1]), "persisted skipped row")
    return None


def evaluate(rows, runs, method, cfg=RULE_CFG_DEFAULT, pilot=False):
    """Return the lowest-numbered rule 1-5 that holds now, or None. Pilot: rules 1-4 only (spec 4.2)."""
    rw, rs = _scope(rows, runs, method, pilot)
    att = _attempts(rw)
    exempt = method == "A"
    # rule 1 (uses cfg's cap)
    eff = rule1_effort(rw, rs)
    if eff is not None and eff > cfg.setup_cap_min:
        return Fired(1, "setup effort %.0f min above the %.0f min cap without an early success" % (eff, cfg.setup_cap_min))
    # rule 2
    for r in att:
        if r["status"] == "failed" and r["failure_reason"] == "timeout":
            return Fired(2, "hard timeout on %s/%s" % (r["face_id"], r["procedure_id"]))
    if not exempt:
        for a, b in zip(att, att[1:]):
            if _gt(a["gen_seconds"], cfg.slow_s) and _gt(b["gen_seconds"], cfg.slow_s):
                return Fired(2, "two consecutive attempts above %.0f s" % cfg.slow_s)
    # rule 3
    if not exempt:
        for rid, (mx, ticked) in swap_by_run(rw, rs).items():
            if mx > cfg.swap_cap_mb and ticked:
                return Fired(3, "run %s swap delta %.0f MB above the %.0f MB cap" % (rid, mx, cfg.swap_cap_mb))
    # rule 4
    for r in att:
        if r["status"] == "failed" and r["failure_reason"] == "oom":
            return Fired(4, "worker killed or out of memory on %s/%s" % (r["face_id"], r["procedure_id"]))
    for run in rs:
        if run.get("unresponsive_reported"):
            return Fired(4, "owner reported the Mac unresponsive (run %s)" % run["run_id"])
    # rule 5
    if not exempt and not pilot:
        total = sum(float(r["gen_seconds"]) for r in att if isinstance(r["gen_seconds"], (int, float)))
        if total > cfg.budget_s:
            return Fired(5, "generation budget %.0f s above %.0f s" % (total, cfg.budget_s))
    return None


def _gt(v, limit):
    return isinstance(v, (int, float)) and v > limit


def method_stop(rows, runs, method, cfg=RULE_CFG_DEFAULT, pilot=False):
    """Persisted stop first, then freshly evaluated."""
    return persisted_stop(rows, runs, method, pilot) or evaluate(rows, runs, method, cfg, pilot)


def incomplete_cells(rows, method):
    """Rule 6: cells whose final row is `failed` after two failed attempts, reason not timeout/oom."""
    from h_common import final_rows
    fin = final_rows(rows)
    bad = []
    for (f, p, m), r in fin.items():
        if m != method or r["status"] != "failed" or r["failure_reason"] in ("timeout", "oom"):
            continue
        n = sum(1 for x in rows if not x["superseded"] and (x["face_id"], x["procedure_id"], x["method_id"]) == (f, p, m)
                and x["status"] == "failed")
        if n >= 2:
            bad.append((f, p))
    return sorted(bad)


def is_incomplete(rows, method, faces, procs):
    """Incomplete = fewer than all cells with final status ok (spec 2)."""
    from h_common import final_rows
    fin = final_rows(rows)
    n_ok = sum(1 for (f, p, m), r in fin.items() if m == method and r["status"] == "ok")
    return n_ok < len(faces) * len(procs)

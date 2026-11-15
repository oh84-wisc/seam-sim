"""1 s sampler for one attempt (spec 7.2): worker RSS, memory pressure (free %), swap. Plus the run swap baseline.

GPU counters live in the worker process (h_worker.py) because MLX and MPS counters are per process.
Readers are injectable so tests can script swap/pressure values.
"""
from __future__ import annotations

import re
import statistics
import subprocess
import threading
import time
from dataclasses import dataclass


# ---------------- readers ----------------
def parse_swapusage(text):
    """'vm.swapusage: total = 6144.00M  used = 4888.94M  free = ...' -> used in MB."""
    m = re.search(r"used = ([0-9.]+)([KMG])", text)
    if not m:
        raise ValueError("cannot parse swapusage")
    return float(m.group(1)) * {"K": 1 / 1024, "M": 1.0, "G": 1024.0}[m.group(2)]


def parse_memory_pressure(text):
    m = re.search(r"free percentage: *([0-9]+)%", text)
    if not m:
        raise ValueError("cannot parse memory_pressure")
    return float(m.group(1))


def read_swap_mb():
    return parse_swapusage(subprocess.run(["sysctl", "vm.swapusage"], capture_output=True, text=True, timeout=5).stdout)


def read_free_pct():
    return parse_memory_pressure(subprocess.run(["/usr/bin/memory_pressure"], capture_output=True, text=True, timeout=10).stdout)


def read_rss_mb(pid):
    """RSS of the worker plus its children, in MB. RSS under-reports GPU memory on this Mac (spec 7.2)."""
    import psutil
    p = psutil.Process(pid)
    total = p.memory_info().rss
    for c in p.children(recursive=True):
        try:
            total += c.memory_info().rss
        except psutil.Error:
            pass
    return total / (1024 * 1024)


@dataclass
class Readers:
    swap: callable = read_swap_mb
    free_pct: callable = read_free_pct
    rss: callable = read_rss_mb


def swap_baseline(read=read_swap_mb, sleep=time.sleep, gap=5.0, n=3):
    """Median of n readings `gap` seconds apart, taken once per run after the model load."""
    vals = []
    for i in range(n):
        if i:
            sleep(gap)
        vals.append(float(read()))
    return statistics.median(vals)


# ---------------- sampler ----------------
@dataclass
class Summary:
    peak_rss_mb: float | None
    min_free_pct: float | None
    swap_start_mb: float | None
    swap_end_mb: float | None
    swap_max_mb: float | None
    n: int

    def swap_deltas(self, baseline_mb):
        """(swap_max_delta_mb vs the RUN baseline, swap_image_increase_mb end minus start)."""
        mx = None if self.swap_max_mb is None else self.swap_max_mb - baseline_mb
        inc = None if self.swap_start_mb is None else self.swap_end_mb - self.swap_start_mb
        return mx, inc


def summarize(samples):
    """samples: list of (rss, free_pct, swap), each possibly None."""
    def col(i):
        return [s[i] for s in samples if s[i] is not None]
    rss, free, swap = col(0), col(1), col(2)
    return Summary(max(rss) if rss else None, min(free) if free else None,
                   swap[0] if swap else None, swap[-1] if swap else None, max(swap) if swap else None, len(samples))


class Sampler:
    """Samples at start, every `interval` s, and at stop, for one attempt."""

    def __init__(self, pid, readers=None, interval=1.0):
        self.pid = pid
        self.r = readers or Readers()
        self.interval = interval
        self.samples = []
        self._stop = threading.Event()
        self._t = None

    def _safe(self, fn, *a):
        try:
            return fn(*a)
        except Exception:
            return None

    def sample_once(self):
        self.samples.append((self._safe(self.r.rss, self.pid), self._safe(self.r.free_pct), self._safe(self.r.swap)))

    def start(self):
        self.sample_once()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _loop(self):
        nxt = time.monotonic() + self.interval
        while not self._stop.wait(max(0.0, nxt - time.monotonic())):
            self.sample_once()
            nxt += self.interval

    def stop(self):
        self._stop.set()
        if self._t:
            self._t.join()
        self.sample_once()
        return summarize(self.samples)

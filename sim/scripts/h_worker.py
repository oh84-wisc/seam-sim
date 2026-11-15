"""Worker-side framework (spec 6.1): one persistent process per run, JSON lines over stdin/stdout.

A method subclasses `Method` and calls `worker_main(MyMethod)`. gen_seconds is measured here, around
`generate()` only (not spawn, not model load, not file saving); `generate()` must force evaluation itself
(e.g. mx.eval) before returning. Ordinary exceptions become a failed result and the worker keeps running.
GPU counters live here (per-process). Prompts, seeds and regions arrive in `job` (AC-R3).
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time

import numpy as np


class Method:
    def load(self, cfg):
        """Load the model once. Return info: model_id, model_sha256, quantization, revision, memory_options."""
        return {}

    def generate(self, job):
        """Return {"image": HxWx3 uint8, "steps":..., "guidance":..., "extra_image": optional, "notes": optional}."""
        raise NotImplementedError

    def unload(self):
        pass


# ---------------- GPU counters ----------------
class NoCounter:
    name = "none"

    def begin(self):
        pass

    def end(self):
        return None


class MlxCounter:
    name = "mlx"

    def begin(self):
        import mlx.core as mx
        mx.reset_peak_memory()

    def end(self):
        import mlx.core as mx
        return mx.get_peak_memory() / (1024 * 1024)


class MpsSampledCounter:
    """PyTorch MPS has no peak counter: max of samples of the driver-allocated memory (as in the S2 numbers)."""
    name = "mps_driver_sampled"

    def __init__(self, interval=1.0):
        self.interval = interval

    def _read(self):
        import torch
        return torch.mps.driver_allocated_memory() / (1024 * 1024)

    def begin(self):
        self.peak = self._read()
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _loop(self):
        while not self._stop.wait(self.interval):
            self.peak = max(self.peak, self._read())

    def end(self):
        self._stop.set()
        self._t.join()
        self.peak = max(self.peak, self._read())
        return self.peak


def make_counter(name):
    return {"none": NoCounter, "mlx": MlxCounter, "mps": MpsSampledCounter}[name]()


# ---------------- protocol ----------------
def _save_png(arr, path):
    from PIL import Image
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.fromarray(np.ascontiguousarray(arr)).save(path, compress_level=1)


def worker_main(method_cls, argv=None):
    argv = argv or sys.argv[1:]
    cfg = json.loads(open(argv[argv.index("--config") + 1], encoding="utf-8").read())
    proto = os.fdopen(os.dup(1), "w", buffering=1)   # keep a private channel; library prints go to stderr
    os.dup2(2, 1)
    ppid = os.getppid()

    def watchdog():                                   # parent (harness) died: do not linger holding GPU memory
        while True:
            time.sleep(1.0)
            if os.getppid() != ppid:
                os._exit(3)
    threading.Thread(target=watchdog, daemon=True).start()

    def send(obj):
        proto.write(json.dumps(obj) + "\n")
        proto.flush()

    counter = make_counter(cfg.get("gpu_counter", "none"))
    method = method_cls()
    t0 = time.perf_counter()
    info = method.load(cfg) or {}
    load_s = time.perf_counter() - t0
    info = dict(info)
    info.setdefault("memory_options", cfg.get("memory_options", []))
    send({"type": "ready", "model_load_seconds": load_s, "info": info, "gpu_counter": counter.name, "pid": os.getpid()})

    for line in sys.stdin:
        msg = json.loads(line)
        if msg["type"] == "quit":
            break
        job = msg["job"]
        res = {"type": "result", "job_id": msg["job_id"]}
        try:
            counter.begin()
            t1 = time.perf_counter()
            out = method.generate(job)
            gen_s = time.perf_counter() - t1
            gpu = counter.end()
            res.update(ok=True, gen_seconds=gen_s, gpu_mem_peak_mb=gpu, steps=out.get("steps", "n/a"),
                       guidance=out.get("guidance", "n/a"), notes=out.get("notes", ""))
            _save_png(out["image"], job["output_path"])           # saving is outside the timed call
            res["output_path"] = job["output_path"]
            if out.get("extra_image") is not None:
                _save_png(out["extra_image"], job["extra_output_path"])
                res["extra_output_path"] = job["extra_output_path"]
        except Exception as e:                                    # ordinary exception: failed, keep running
            res.update(ok=False, error="error", gen_seconds=time.perf_counter() - t1 if "t1" in locals() else 0.0,
                       gpu_mem_peak_mb=None, notes=type(e).__name__)
            sys.stderr.write("generate failed: %r\n" % (e,))
        send(res)
    method.unload()

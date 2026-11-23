"""AI 방법을 별도 프로세스(worker)에서 돌린다. F0 sim/scripts/h_worker.py 의 생각을 옮겨 왔다 (import 하지 않음).

규칙:
- 한 번에 모델 하나: worker 하나 = 방법 하나. prepare 는 한 번, generate 는 여러 번.
- swap 사용량이 settings["swap_start_limit_mb"] (1024 MB) 보다 "작을 때만" worker 를 시작한다.
- worker 환경에는 HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1, HF_DATASETS_OFFLINE=1 이 켜져 있다.
- generate 가 예외를 던지면 오류 결과가 되고 worker 는 계속 산다.
- worker 가 끝나 버리면(exit) 오류 결과(reason "worker_exit")가 되고, 클라이언트는 새 worker 를 시작할 수 있다.
- 클라이언트는 멈춘 worker 를 영원히 기다리지 않는다 (시작/작업 시간 제한, 넘으면 worker 를 죽인다).

JSON-lines 프로토콜 (한 줄에 JSON 하나, stdout 은 프로토콜 전용; 라이브러리 출력은 stderr 로 간다):
  worker -> 클라이언트 (시작):  {"type": "ready", "method_id", "pid", "prepare_seconds", "info": {...}}
                       또는:  {"type": "prepare_failed", "method_id", "error_type", "message",
                               "error_key": strings.json 키|null, "params": {...}} (그 뒤 종료 코드 2)
  클라이언트 -> worker:        {"type": "generate", "job_id", "image_path" (.npy, HxWx3 uint8),
                               "landmarks": [[x, y], ...], "view": "front"|"profile",
                               "visible_change_id", "visible_change": {...},
                               "edit_prompt": str|null, "seed": int|null, "output_path" (.npy)}
                               ("view" 가 없으면 worker 는 "front" 로 본다: 예전 클라이언트와 맞춘다)
  worker -> 클라이언트:        {"type": "result", "job_id", "ok": true, "output_path", "gen_seconds",
                               "gpu_mem_peak_mb", "peak_rss_mb", "notes"}
                       또는:  {"type": "result", "job_id", "ok": false, "reason": "error"|"not_supported",
                               "error_type", "message", "gen_seconds", "gpu_mem_peak_mb": null, "peak_rss_mb", "notes"}
  클라이언트 -> worker:        {"type": "quit"}  (worker 는 close 후 종료 코드 0)
이미지는 JSON 안에 넣지 않고 임시 .npy 파일 경로로 주고받는다 (무손실, 빠름).

실행: python -m simulator.worker <방법 id> [--config-dir 폴더] [--allow-fake]  (cwd = sim/)
     LoRA 방법이면: [--lora-folder 폴더 --lora-file 파일 --lora-strength 강도 --lora-change P-01]
     (네 개를 모두 준다. worker 는 이 값을 방법 항목의 entry["lora"] 로 넣고 prepare 한다.)
"""
import json
import os
import queue
import resource
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import numpy as np

OFFLINE_ENV = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1"}
WORKER_FLAG = "SIM_WORKER_PROCESS"
SIM_DIR = Path(__file__).resolve().parent.parent
DEFAULT_START_TIMEOUT_S = 600.0     # prepare(모델 읽기)까지 기다리는 최대 시간
CLOSE_TIMEOUT_S = 10.0              # quit 뒤 끝나기를 기다리는 시간, 넘으면 죽인다
WORKER_EXIT = "worker_exit"


# ---------------- swap 게이트 ----------------
def read_swap_used_mb():
    """지금 swap 사용량 (MB). 기본 읽기 함수 (psutil)."""
    import psutil
    return psutil.swap_memory().used / (1024 * 1024)


def swap_allows_start(used_mb, limit_mb):
    """swap 사용량이 한도보다 "작을 때만" True (같으면 False). F0 t1_lib.swap_gate 와 같다."""
    return float(used_mb) < float(limit_mb)


class WorkerError(Exception):
    pass


class SwapTooHigh(WorkerError):
    """swap 사용량이 한도 이상이라 worker 를 시작하지 않았다."""

    def __init__(self, used_mb, limit_mb):
        super().__init__("swap used %.0f MB is not below the limit %.0f MB" % (used_mb, limit_mb))
        self.used_mb = used_mb
        self.limit_mb = limit_mb


class WorkerStartError(WorkerError):
    """worker 가 ready 를 보내지 못했다. reason: "prepare_failed" | "worker_exit" | "timeout".

    error_key / params: prepare 오류가 strings.json 키를 가지고 있으면 그 키와 값 (예: error.E_LORA_MISSING,
    {"file": ...}). 화면은 이 값으로 문장을 만든다. 없으면 None / {}.
    """

    def __init__(self, reason, message, exit_code=None, error_key=None, params=None):
        super().__init__("%s: %s" % (reason, message))
        self.reason = reason
        self.message = message
        self.exit_code = exit_code
        self.error_key = error_key
        self.params = dict(params or {})


# worker 명령줄의 LoRA 옵션 이름 <-> entry["lora"] 의 키
LORA_FLAGS = (("--lora-folder", "folder"), ("--lora-file", "file"), ("--lora-strength", "strength"),
              ("--lora-change", "visible_change"))


def check_lora_option(lora):
    """WorkerClient 의 lora 옵션 확인 -> 같은 dict (복사본). None 이면 None. 키가 빠졌으면 WorkerError."""
    if lora is None:
        return None
    keys = [k for _, k in LORA_FLAGS]
    if not isinstance(lora, dict) or any(lora.get(k) is None for k in keys):
        raise WorkerError("lora option must be a dict with %s" % keys)
    return {k: lora[k] for k in keys}


def default_job_timeout_s(settings):
    """작업 하나를 기다리는 최대 시간: '느림' 기준(measure_limits.slow_s, 600 s)의 두 배."""
    return 2.0 * float(settings.get("measure_limits", {}).get("slow_s", 600))


def error_result(reason, message="", error_type=None, detail=None, exit_code=None, gen_seconds=None,
                 peak_rss_mb=None, notes=None, job_id=None):
    """모든 실패 결과의 모양 (클라이언트가 돌려주는 dict)."""
    return {"ok": False, "job_id": job_id, "reason": reason, "error_type": error_type, "message": message,
            "detail": detail, "exit_code": exit_code, "gen_seconds": gen_seconds, "gpu_mem_peak_mb": None,
            "peak_rss_mb": peak_rss_mb, "notes": notes or {}}


# ---------------- 클라이언트 쪽 ----------------
class WorkerClient:
    """방법 하나를 위한 worker 프로세스 하나를 시작하고, 작업을 보내고, 닫는다.

    c = WorkerClient("B2", settings)       # settings = config.load_settings()
    (LoRA 방법: WorkerClient("FLUX2K9L", settings, lora={"folder", "file", "strength", "visible_change"}))
    ready = c.start()                      # swap 검사 -> 프로세스 시작 -> prepare 끝날 때까지 기다림
    r = c.generate(face_input, "P-03", vc, edit_prompt, seed)
    c.close()
    """

    def __init__(self, method_id, settings, config_dir=None, swap_reader=None, allow_fake=False,
                 start_timeout_s=DEFAULT_START_TIMEOUT_S, job_timeout_s=None, stderr_path=None,
                 python=None, tmp_root=None, lora=None):
        self.method_id = method_id
        self.lora = check_lora_option(lora)   # LoRA 방법이면 {folder, file, strength, visible_change}, 아니면 None
        self.settings = settings
        self.config_dir = Path(config_dir) if config_dir is not None else SIM_DIR
        self.swap_reader = swap_reader or read_swap_used_mb   # 테스트는 가짜 읽기 함수를 넣는다
        self.allow_fake = allow_fake
        self.start_timeout_s = float(start_timeout_s)
        self.job_timeout_s = float(job_timeout_s) if job_timeout_s is not None else default_job_timeout_s(settings)
        self.stderr_path = stderr_path     # None 이면 worker 의 stderr 는 이 프로세스의 stderr 로 간다
        self.python = python or sys.executable
        self.tmp_root = tmp_root
        self.proc = None
        self.ready = None
        self._lines = None
        self._tmp = None
        self._stderr_file = None

    # 시작 ------------------------------------------------------------
    def command(self):
        cmd = [self.python, "-m", "simulator.worker", self.method_id, "--config-dir", str(self.config_dir)]
        if self.allow_fake:
            cmd.append("--allow-fake")
        if self.lora is not None:
            # LoRA 설정은 명령줄로 넘긴다 (worker 가 entry["lora"] 로 넣는다)
            for flag, key in LORA_FLAGS:
                cmd += [flag, str(self.lora[key])]
        return cmd

    def environment(self):
        """worker 환경: 지금 환경 + 오프라인 스위치 3개 + `simulator` 를 import 할 수 있는 PYTHONPATH."""
        env = dict(os.environ)
        env.update(OFFLINE_ENV)
        env[WORKER_FLAG] = "1"
        env["PYTHONPATH"] = str(SIM_DIR) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        env["PYTHONUNBUFFERED"] = "1"
        return env

    def start(self):
        """-> ready 메시지 dict. swap 이 한도 이상이면 SwapTooHigh, 시작 실패는 WorkerStartError."""
        if self.alive():
            return self.ready
        self._cleanup()   # 앞서 끝난 worker 가 남긴 것을 정리한다
        self.proc, self.ready = None, None
        limit = float(self.settings["swap_start_limit_mb"])
        used = float(self.swap_reader())
        if not swap_allows_start(used, limit):
            raise SwapTooHigh(used, limit)
        self._tmp = Path(tempfile.mkdtemp(prefix="sim-worker-", dir=self.tmp_root))
        if self.stderr_path is not None:
            self._stderr_file = open(self.stderr_path, "ab")
        self.proc = subprocess.Popen(self.command(), cwd=str(SIM_DIR), env=self.environment(),
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._stderr_file,
                                     text=True, encoding="utf-8", bufsize=1)
        # 읽기 스레드: worker 의 stdout 줄을 큐에 넣는다. 끝나면 None 을 넣는다 (시간 제한을 걸기 위해)
        self._lines = queue.Queue()
        threading.Thread(target=self._read_lines, args=(self.proc.stdout, self._lines), daemon=True).start()
        msg = self._next_message(self.start_timeout_s)
        if msg is None or msg == "timeout" or msg.get("type") != "ready":
            if msg == "timeout":
                reason, text = "timeout", "no ready message within %.0f s" % self.start_timeout_s
            elif msg is None:
                reason, text = WORKER_EXIT, "worker exited before ready"
            elif msg.get("type") == "prepare_failed":
                reason, text = "prepare_failed", "%s: %s" % (msg.get("error_type"), msg.get("message"))
            else:
                reason, text = "error", "unexpected message %r" % msg.get("type")
            code = self._kill()
            self._cleanup()
            # prepare 오류의 strings.json 키와 값도 넘긴다 (화면에 {file} 같은 빈칸이 그대로 나오지 않게)
            failed = isinstance(msg, dict) and msg.get("type") == "prepare_failed"
            raise WorkerStartError(reason, text, code,
                                   error_key=msg.get("error_key") if failed else None,
                                   params=msg.get("params") if failed and isinstance(msg.get("params"), dict)
                                   else None)
        self.ready = msg
        return msg

    @staticmethod
    def _read_lines(stream, q):
        try:
            for line in stream:
                q.put(line)
        except (OSError, ValueError):
            pass
        q.put(None)

    def _next_message(self, timeout):
        """다음 JSON 메시지 dict. 끝났으면 None, 시간이 지나면 "timeout"."""
        deadline = time.monotonic() + timeout
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                return "timeout"
            try:
                line = self._lines.get(timeout=left)
            except queue.Empty:
                return "timeout"
            if line is None:
                return None
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue   # 프로토콜이 아닌 줄은 무시한다
            if isinstance(msg, dict):
                return msg

    # 상태 ------------------------------------------------------------
    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def _kill(self):
        """worker 를 죽이고 종료 코드를 돌려준다."""
        if self.proc is None:
            return None
        if self.proc.poll() is None:
            self.proc.kill()
        try:
            return self.proc.wait(timeout=CLOSE_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return None

    def _cleanup(self):
        if self.proc is not None:
            for s in (self.proc.stdin, self.proc.stdout):
                try:
                    if s:
                        s.close()
                except OSError:
                    pass
        if self._stderr_file is not None:
            self._stderr_file.close()
            self._stderr_file = None
        if self._tmp is not None:
            for f in self._tmp.glob("*"):
                f.unlink(missing_ok=True)
            try:
                self._tmp.rmdir()
            except OSError:
                pass
            self._tmp = None

    # 작업 ------------------------------------------------------------
    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed, timeout_s=None):
        """작업 하나. face_input 은 작업 크기 ({"image": HxWx3 uint8, "landmarks": (478,2), ["view"]}).

        face_input 의 장면("view", 없으면 "front")도 worker 로 보낸다: 측면이면 방법이 측면 부위 마스크를 쓴다.

        성공: {"ok": True, "job_id", "image": HxWx3 uint8, "gen_seconds", "gpu_mem_peak_mb", "peak_rss_mb", "notes"}
        실패: error_result(...) 모양. reason:
          "error" (generate 예외, worker 는 계속 삶), "not_supported",
          "worker_exit" (worker 가 끝났거나 시작 안 됨; 시간 초과면 detail "timeout" 이고 worker 를 죽인다).
        worker_exit 뒤에는 start() 로 새 worker 를 시작할 수 있다.
        """
        if not self.alive():
            code = self.proc.poll() if self.proc is not None else None
            return error_result(WORKER_EXIT, "worker is not running", detail="not_running", exit_code=code)
        job_id = uuid.uuid4().hex
        image_path = self._tmp / (job_id + "-in.npy")
        output_path = self._tmp / (job_id + "-out.npy")
        np.save(image_path, np.ascontiguousarray(np.asarray(face_input["image"], dtype=np.uint8)))
        msg = {"type": "generate", "job_id": job_id, "image_path": str(image_path),
               "landmarks": np.asarray(face_input["landmarks"], dtype=np.float64).tolist(),
               "view": face_input.get("view") or "front",   # 장면 이름 (정면/측면)
               "visible_change_id": visible_change_id, "visible_change": visible_change,
               "edit_prompt": edit_prompt, "seed": seed, "output_path": str(output_path)}
        try:
            try:
                self.proc.stdin.write(json.dumps(msg) + "\n")
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                return self._exited(job_id, "write failed")
            timeout = self.job_timeout_s if timeout_s is None else float(timeout_s)
            deadline = time.monotonic() + timeout
            while True:
                reply = self._next_message(max(0.0, deadline - time.monotonic()))
                if reply == "timeout":
                    code = self._kill()
                    self._cleanup()
                    return error_result(WORKER_EXIT, "no result within %.0f s; worker killed" % timeout,
                                        detail="timeout", exit_code=code, job_id=job_id)
                if reply is None:
                    return self._exited(job_id, "worker exited during the job")
                if reply.get("type") == "result" and reply.get("job_id") == job_id:
                    break
            if not reply.get("ok"):
                return error_result(reply.get("reason", "error"), reply.get("message", ""),
                                    error_type=reply.get("error_type"), gen_seconds=reply.get("gen_seconds"),
                                    peak_rss_mb=reply.get("peak_rss_mb"), notes=reply.get("notes"), job_id=job_id)
            image = np.load(reply["output_path"], allow_pickle=False)
            return {"ok": True, "job_id": job_id, "image": image, "gen_seconds": reply.get("gen_seconds"),
                    "gpu_mem_peak_mb": reply.get("gpu_mem_peak_mb"), "peak_rss_mb": reply.get("peak_rss_mb"),
                    "notes": reply.get("notes") or {}}
        finally:
            image_path.unlink(missing_ok=True)
            output_path.unlink(missing_ok=True)

    def _exited(self, job_id, text):
        code = self._kill()
        self._cleanup()
        return error_result(WORKER_EXIT, text, detail="exited", exit_code=code, job_id=job_id)

    # 닫기 ------------------------------------------------------------
    def close(self):
        """quit 을 보내고 끝나기를 기다린다. 시간이 지나면 죽인다. -> 종료 코드 (시작 안 했으면 None)."""
        if self.proc is None:
            return None
        if self.proc.poll() is None:
            try:
                self.proc.stdin.write(json.dumps({"type": "quit"}) + "\n")
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                pass
            try:
                self.proc.wait(timeout=CLOSE_TIMEOUT_S)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        try:
            code = self.proc.wait(timeout=CLOSE_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            code = None
        self._cleanup()
        return code

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


# ---------------- worker 쪽 ----------------
def peak_rss_mb():
    """이 프로세스가 지금까지 쓴 최대 상주 메모리 (MB). macOS 는 바이트, Linux 는 KB 단위로 준다."""
    r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return r / (1024 * 1024) if sys.platform == "darwin" else r / 1024


USAGE = ("usage: python -m simulator.worker <method id> [--config-dir DIR] [--allow-fake] "
         "[--lora-folder F --lora-file X --lora-strength S --lora-change VC]")


def _parse_args(argv):
    if not argv:
        raise SystemExit(USAGE)
    method_id = argv[0]
    config_dir = None
    if "--config-dir" in argv:
        config_dir = argv[argv.index("--config-dir") + 1]
    return method_id, config_dir, "--allow-fake" in argv


def _parse_lora(argv):
    """명령줄의 LoRA 옵션 -> {folder, file, strength(float), visible_change} 또는 None (하나도 없을 때)."""
    given = {key: argv[argv.index(flag) + 1] for flag, key in LORA_FLAGS
             if flag in argv and argv.index(flag) + 1 < len(argv)}
    if not given:
        return None
    if len(given) != len(LORA_FLAGS):
        raise ValueError("LoRA options must be given together: %s" % [f for f, _ in LORA_FLAGS])
    try:
        given["strength"] = float(given["strength"])
    except ValueError as e:
        raise ValueError("--lora-strength must be a number, got %r" % given["strength"]) from e
    return given


def worker_main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    method_id, config_dir, allow_fake = _parse_args(argv)
    # 오프라인 스위치는 클라이언트가 켜지만, 모델 코드를 import 하기 전에 여기서도 한 번 더 켠다
    os.environ.update(OFFLINE_ENV)
    os.environ[WORKER_FLAG] = "1"
    # stdout 은 프로토콜 전용으로 따로 잡아 두고, 나머지 print 는 stderr 로 보낸다
    proto = os.fdopen(os.dup(1), "w", buffering=1, encoding="utf-8")
    os.dup2(2, 1)
    ppid = os.getppid()

    def watchdog():   # 클라이언트가 죽으면 worker 도 끝낸다 (메모리를 붙잡고 남지 않게)
        while True:
            time.sleep(1.0)
            if os.getppid() != ppid:
                os._exit(3)
    threading.Thread(target=watchdog, daemon=True).start()

    def send(obj):
        proto.write(json.dumps(obj) + "\n")
        proto.flush()

    from . import config
    from .methods import base
    try:
        settings = config.load_settings(config.config_path("settings", config_dir))
        methods = config.load_methods(config.config_path("methods", config_dir))
        lora = _parse_lora(argv)
        if lora is not None and method_id in methods:
            # LoRA 설정을 방법 항목에 넣는다 (원래 dict 는 바꾸지 않고 복사본에 넣는다)
            methods = dict(methods)
            methods[method_id] = dict(methods[method_id], lora=lora)
        method = base.find_method(methods, method_id, settings, allow_fake=allow_fake)
        t0 = time.perf_counter()
        info = method.prepare() or {}
        prepare_s = time.perf_counter() - t0
    except Exception as e:
        # 오류가 strings.json 키(error_key)와 값(params)을 가지고 있으면 함께 보낸다
        params = getattr(e, "params", None)
        send({"type": "prepare_failed", "method_id": method_id, "error_type": type(e).__name__,
              "message": str(e)[:500], "error_key": getattr(e, "error_key", None),
              "params": params if isinstance(params, dict) else {}})
        return 2
    send({"type": "ready", "method_id": method_id, "pid": os.getpid(), "prepare_seconds": prepare_s,
          "info": info})

    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = msg.get("type")
        if kind == "quit":
            break
        if kind != "generate":
            send({"type": "result", "job_id": msg.get("job_id"), "ok": False, "reason": "error",
                  "error_type": "ProtocolError", "message": "unknown message type %r" % kind,
                  "gen_seconds": 0.0, "gpu_mem_peak_mb": None, "peak_rss_mb": peak_rss_mb(), "notes": {}})
            continue
        try:
            # 장면 이름을 얼굴 입력에 다시 넣는다 (없으면 정면). 방법은 이 값으로 장면별 부위를 고른다.
            face_input = {"image": np.load(msg["image_path"], allow_pickle=False),
                          "landmarks": np.asarray(msg["landmarks"], dtype=np.float64),
                          "view": msg.get("view") or "front"}
            r = base.run_generate(method, face_input, msg["visible_change_id"], msg["visible_change"],
                                  msg.get("edit_prompt"), msg.get("seed"))
            if r["ok"]:
                np.save(msg["output_path"], np.ascontiguousarray(r["image"]))   # 저장은 시간 재기 밖
        except Exception as e:   # 파일 읽기/쓰기 오류도 오류 결과로 바꾸고 계속 간다
            r = {"ok": False, "reason": "error", "error_type": type(e).__name__, "message": str(e)[:500],
                 "gen_seconds": 0.0, "gpu_mem_peak_mb": None, "notes": {}}
        out = {"type": "result", "job_id": msg.get("job_id"), "ok": r["ok"], "gen_seconds": r["gen_seconds"],
               "gpu_mem_peak_mb": r["gpu_mem_peak_mb"], "peak_rss_mb": peak_rss_mb(), "notes": r["notes"]}
        if r["ok"]:
            out["output_path"] = msg["output_path"]
        else:
            out.update(reason=r["reason"], error_type=r["error_type"], message=r["message"])
        send(out)
    method.close()
    return 0


if __name__ == "__main__":
    sys.exit(worker_main())

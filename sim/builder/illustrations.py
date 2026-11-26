"""만든 얼굴의 예시 그림 대기열 (ADR 0015, 스펙 "Illustrations on a built face").

후보를 고르면 (만든 얼굴이 생기면) 시술마다 상태를 정한다:
  - does_not_fit      : 만든 얼굴의 특징(traits)으로 맞음(fit)을 보면 맞지 않는다 (이유 키 = 그 변화의 fit.reason.*).
                        특징이 확인 전이면 이유 키 fit.reason.unconfirmed (만든 얼굴은 보통 이런 일이 없다).
  - no_chosen_method  : 맞지만 그 보이는 변화에 선택된 방법(chosen method)이 없다 (임시 예시 그림은 절대 쓰지 않는다).
  - making            : 맞고 선택된 방법이 있다 -> 작업(job) 하나. 기다림(pending) 또는 만드는 중(running).
  - ready             : 두 장면을 만들었고 자동 확인을 통과했다. 라벨 붙은 파일이 저장돼 있다.
  - failed_check      : 자동 확인을 두 번 통과하지 못했다. 파일은 하나도 남지 않는다 (절대 보이지 않는다).

작업 하나 (run_next):
  선택된 셀(고정된 설정 그대로: 두 편집 프롬프트, 시드 규칙, LoRA 와 강도)을 runner.run_cell_on_face 로
  두 장면에 돌린다 -> illustration_check.check_illustration (코드 랜드마크 + Haiku 판정 한 번).
  - 통과: 라벨 붙은 예시 그림과 라벨 붙은 원본을 장면마다 저장하고 ready.
  - 실패: 다른 시드로 한 번 더 (시드 규칙의 base_seed + RETRY_SEED_SHIFT). 두 번째도 실패면 failed_check.
    생성 자체가 실패해도 (드리프트, 오류) 한 번의 실패로 센다.
  - Haiku 상한(BudgetReached) 또는 기록을 읽을 수 없음: 실패로 치지 않는다. 그 작업은 기다림으로 돌아가고
    대기열이 멈춘다 (paused = "budget_reached", paused_key = error.E_BUDGET_REACHED). 시도 횟수는 쓰지 않는다.
    상한을 미리 확인해서, 확인할 수 없는 그림을 몇 분씩 만들지 않는다. resume() 이나 서버 재시작으로 다시 돈다.
  - worker 를 시작하지 못함 (swap 높음, 시작/준비 실패): 역시 실패로 치지 않고 멈춘다
    (paused = "worker_unavailable", paused_key = error.E_WORKER_UNAVAILABLE).
  한 번에 하나만 돈다. bump(treatment) 는 그 작업을 기다림 줄의 맨 앞으로 옮긴다.

저장 (만든 얼굴의 illustrations/ 폴더, 만든 얼굴을 지우면 같이 지워진다):
  illustrations/queue.json          대기열 상태 (시술마다 상태, 시도 기록 요약, 줄 순서)
  illustrations/check_log.jsonl     시도마다 한 줄 (시드, 생성 결과, 코드 확인, 판정, 통과 여부). 이미지 없음.
  illustrations/<시술>/<장면>/illustration.png   라벨(label.result) 붙은 예시 그림
  illustrations/<시술>/<장면>/original.png       라벨(label.original) 붙은 원본
새 IllustrationQueue 를 만들면 저장된 상태를 읽고 지금의 계획(특징 + 선택된 방법)과 맞춘다 (_load 설명 참고):
ready 와 failed_check 는 그대로 (ready 파일이 없거나 경로가 틀리면 다시 만든다), 같은 셀의 하다 만 작업은
시도 횟수를 이어 가고, 선택된 방법이 생기거나 없어지면 making / no_chosen_method 로 바뀐다.
저장 파일의 모양이 하나라도 틀리면 믿지 않고 새로 계획한다. 파일 경로는 언제나 illustrations/ 안의 정해진 경로만 쓴다.

동시에 부르기: 작업은 한 대기열에 하나만 돈다 (실행 잠금). 다른 스레드의 run_next / run 은 기다리지 않고 None / [].
stop(): 만든 얼굴을 지우기 전에 부른다. 그 뒤로는 어떤 파일도 쓰지 않고, 도는 작업이 끝나면 worker 를 닫는다.

계정 id 는 받지도, 저장하지도, 지시문에 넣지도 않는다. 화면 문장은 없고 키만 있다 (strings.json 은 T7 이 채운다).
"""
import json
import os
import re
import shutil
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from agent.model_client import BudgetReached
from builder import illustration_check as IC
from simulator import cells as cells_mod
from simulator import fit, runner

FORMAT_VERSION = 1
STATE_FILE = "queue.json"
LOG_FILE = "check_log.jsonl"
VIEWS = runner.VIEWS
FILE_KINDS = ("illustration", "original")

# 시술 상태 (API 키, 문장 아님)
MAKING = "making"
READY = "ready"
FAILED_CHECK = "failed_check"
DOES_NOT_FIT = fit.DOES_NOT_FIT
NO_CHOSEN_METHOD = "no_chosen_method"
STATES = (MAKING, READY, FAILED_CHECK, DOES_NOT_FIT, NO_CHOSEN_METHOD)
# 작업 상태 (making 안에서만)
PENDING = "pending"
RUNNING = "running"

# 이유 키 (strings.json 에 T7 이 넣는다) 와 배지 키
FAILED_CHECK_REASON_KEY = "fit.reason.failed_check"
NO_CHOSEN_METHOD_REASON_KEY = "fit.reason.no_chosen_method"
BADGE_KEY = "label.auto_checked"
BUDGET_PAUSE = "budget_reached"
WORKER_PAUSE = "worker_unavailable"
PAUSE_KEYS = {BUDGET_PAUSE: "error.E_BUDGET_REACHED", WORKER_PAUSE: "error.E_WORKER_UNAVAILABLE"}

MAX_ATTEMPTS = 2           # 처음 + 다시 한 번
RETRY_SEED_SHIFT = 2       # 다시 할 때 base_seed 에 더한다 (+1 은 드리프트 재시도 시드라서 피한다)
# 이 코드로 생성이 실패하면 worker 를 쓸 수 없는 것 (그림 탓이 아니다): 실패로 세지 않고 멈춘다
START_FAIL_CODES = ("swap_high", "worker_start", "prepare_failed")
# 시도 실패 이유 (기록용 코드)
R_NOT_MADE = "not_made"
R_SAVE_FAILED = "save_failed"
R_UNEXPECTED = "unexpected_error"

_SAFE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def chosen_from_summary(summary):
    """요약(simulator.summary.summarize) -> {vc id: {"cell", "version", "method"} 또는 None}."""
    out = {}
    for vc_id, v in summary["visible_changes"].items():
        c = v.get("chosen")
        out[vc_id] = {"cell": c["cell"], "version": c["version"], "method": c["method"]} if c else None
    return out


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _write_json(path, obj):
    """JSON 을 안전하게 쓴다 (임시 파일 -> os.replace)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _find_cell(cells, chosen):
    """선택된 셀 항목 (cells.json 의 그 셀, 그 버전). 없거나 버렸거나 고정 전이거나 LoRA 값이 비었으면 None."""
    if not chosen:
        return None
    for c in cells:
        if c.get("cell") == chosen.get("cell") and c.get("version") == chosen.get("version"):
            if cells_mod.is_dropped(c) or not c.get("frozen") or runner.lora_missing(c):
                return None
            return c
    return None


class IllustrationQueue:
    """만든 얼굴 하나의 예시 그림 대기열.

    built_face: store.load_built_face() 결과 (traits, face_input_root, illustrations_dir, built_face_id 를 쓴다).
    chosen: {vc id: {"cell", "version", ...} 또는 None} (chosen_from_summary 결과).
    cells: cells.json 의 셀 항목 목록 (모든 버전).
    model_client: agent.model_client.ModelClient (판정 호출, Haiku 사용량 기록과 상한).
    detector: 정사각형 RGB -> [478 x 2 랜드마크, ...] 함수 (예시 그림의 코드 확인).
    worker 주입: allow_fake / swap_reader / worker_options 는 runner.open_cell_runner 로 그대로 간다
                 (테스트는 allow_fake=True 와 methods/fake.py 방법). runner_factory(ctx, cell) 를 주면 그것을 쓴다.
    config_dir, methods, strings, font, font_path: runner.cell_context 로 간다 (기본: sim/ 의 설정).
    judge: illustration_check.judge_settings() 결과 (기본: builder_config.json).
    face_settings: 코드 확인용 simulator 설정 (기본: config_dir 의 simulator_config.json).
    저장된 상태가 있고 같은 만든 얼굴이면 그것을 읽고, 아니면 plan() 한다.
    """

    def __init__(self, built_face, *, chosen, cells, model_client, detector, config_dir=None, methods=None,
                 allow_fake=False, swap_reader=None, worker_options=None, strings=None, font=None, font_path=None,
                 judge=None, face_settings=None, post_composite=None, runner_factory=None):
        self.built_face_id = built_face["built_face_id"]
        self.traits = built_face.get("traits") or {}
        self.dir = Path(built_face["illustrations_dir"])
        self.chosen = dict(chosen or {})
        self.cells = list(cells)
        self.model_client = model_client
        self.detector = detector
        self.allow_fake = allow_fake
        self.swap_reader = swap_reader
        self.worker_options = worker_options
        self.post_composite = post_composite
        self.runner_factory = runner_factory
        self.ctx = runner.cell_context(root=built_face["face_input_root"], config_dir=config_dir, methods=methods,
                                       strings=strings, font=font, font_path=font_path)
        self.judge = judge if judge is not None else IC.judge_settings()
        self.face_settings = face_settings if face_settings is not None else self.ctx["settings"]
        self.lock = threading.RLock()       # 상태(treatments, order) 를 지키는 잠금. 짧게만 잡는다
        self._run_lock = threading.Lock()   # 작업 실행 잠금: 한 대기열에서 작업은 언제나 하나만 돈다
        self._stopped = False                # stop() 뒤에는 아무 파일도 쓰지 않는다
        self.paused = None
        self._runner = None       # 열어 둔 방법 실행기 (같은 방법/LoRA 설정이면 다음 작업도 같이 쓴다)
        self._runner_key = None
        self.treatments = {}      # 시술 id -> 상태 dict
        self.order = []           # 기다림 줄 (시술 id)
        if not self._load():
            self.plan()

    # ---------------- 계획 ----------------
    def plan(self):
        """맞음 + 선택된 방법으로 시술마다 상태를 새로 정하고 저장한다 (이미 만든 그림은 지우지 않는다).
        생성자가 저장된 상태가 없을 때만 부른다 (작업이 도는 중에 부르지 않는다)."""
        with self.lock:
            self.treatments, self.order = self._fresh_plan()
            self._save()
            return self.states()

    def _fresh_plan(self):
        """지금의 특징과 선택된 방법으로 계산한 (시술 상태 dict, 기다림 줄). 저장하지 않는다."""
        with self.lock:
            treatments, order, seen = {}, [], set()
            for vc_id, vc in self.ctx["visible_changes"].items():
                tid = vc["treatment"]
                if tid in seen:
                    continue   # 시술 하나 = 보이는 변화 하나 (먼저 나온 것)
                seen.add(tid)
                if not _SAFE_NAME.fullmatch(tid):
                    raise ValueError("treatment id %r is not safe for a folder name" % (tid,))
                # 맞음은 기존 fit 모듈 그대로 (만든 얼굴의 traits 는 확인된 값)
                f = fit.fit_one(self.traits, vc_id, vc)
                item = {"treatment": tid, "visible_change": vc_id, "cell": None, "job": None, "attempts": [],
                        "files": None, "reason_key": None, "check_reason": None}
                if f["state"] != fit.FITS:
                    item.update(state=DOES_NOT_FIT, reason_key=f["reason_key"])
                else:
                    cell = _find_cell(self.cells, self.chosen.get(vc_id))
                    if cell is None:
                        item.update(state=NO_CHOSEN_METHOD, reason_key=NO_CHOSEN_METHOD_REASON_KEY)
                    else:
                        item.update(state=MAKING, job=PENDING,
                                    cell={"cell": cell["cell"], "version": cell["version"], "method": cell["method"]})
                        order.append(tid)
                treatments[tid] = item
            return treatments, order

    # ---------------- 공개 상태 ----------------
    def states(self):
        """-> {시술 id: {"state", "reason_key", "visible_change", "job" (pending|running|None),
                        "position" (기다림 줄 0부터, 아니면 None), "attempts" (쓴 시도 수),
                        "paused_key" (making 이고 대기열이 멈췄으면 그 키, 아니면 None),
                        "badge_key" (ready 만 label.auto_checked), "files" (ready 만 {장면: {kind: 상대 경로}})}}"""
        with self.lock:
            out = {}
            for tid, t in self.treatments.items():
                making = t["state"] == MAKING
                out[tid] = {"state": t["state"], "reason_key": t["reason_key"], "visible_change": t["visible_change"],
                            "job": t["job"] if making else None,
                            "position": self.order.index(tid) if tid in self.order else None,
                            "attempts": len(t["attempts"]),
                            "paused_key": PAUSE_KEYS.get(self.paused) if making else None,
                            "badge_key": BADGE_KEY if t["state"] == READY else None,
                            "files": t["files"] if t["state"] == READY else None}
            return out

    def pending(self):
        """기다림 줄 (시술 id 목록, 맨 앞이 다음 작업)."""
        with self.lock:
            return list(self.order)

    def file_path(self, treatment, view, kind):
        """ready 인 시술의 파일 경로 (Path). ready 가 아니거나 파일이 없으면 None (화면은 404)."""
        with self.lock:
            t = self.treatments.get(treatment)
            if t is None or t["state"] != READY or view not in VIEWS or kind not in FILE_KINDS:
                return None
            p = self._inside(t["files"][view][kind])
            return p if p is not None and p.is_file() else None

    # ---------------- 줄 바꾸기 ----------------
    def bump(self, treatment):
        """그 시술의 작업을 기다림 줄 맨 앞으로 (사용자가 연 시술). 기다리는 작업이 아니면 아무것도 안 한다.
        -> 옮겼으면 True."""
        with self.lock:
            if treatment not in self.order:
                return False
            self.order.remove(treatment)
            self.order.insert(0, treatment)
            self._save()
            return True

    def resume(self):
        """멈춘 대기열을 다시 돌 수 있게 한다 (상한이 풀렸거나 worker 를 다시 쓸 수 있을 때)."""
        with self.lock:
            self.paused = None
            self._save()

    # ---------------- 실행 ----------------
    def run(self, stop_flag=None, max_jobs=None):
        """기다림 줄이 빌 때까지 (또는 멈춤 / stop_flag.is_set() / max_jobs 개) 작업을 하나씩 돈다.
        -> run_next 결과 목록."""
        done = []
        while stop_flag is None or not stop_flag.is_set():
            if max_jobs is not None and len(done) >= max_jobs:
                break
            r = self.run_next()
            if r is None:
                break
            done.append(r)
            if r["outcome"] in ("paused", "stopped"):
                break
        return done

    def run_next(self):
        """다음 작업 하나를 돈다 (두 장면, 자동 확인, 필요하면 다시 한 번).

        -> None (할 일 없음, 멈춤, stop() 뒤, 또는 다른 호출이 이미 작업을 돌리는 중) 또는
           {"treatment", "outcome": ready|failed_check|paused|stopped, "attempts": [...]}
        다른 스레드가 이미 작업을 돌리고 있으면 기다리지 않고 곧바로 None 을 돌려준다 (작업은 언제나 하나만).
        작업이 도는 동안에도 bump(), states(), file_path() 는 쓸 수 있다 (상태 잠금은 짧게만 잡는다)."""
        if not self._run_lock.acquire(blocking=False):
            return None   # 이미 다른 호출이 작업 중: 두 작업이 같은 worker 를 나눠 쓰거나 닫지 않게
        try:
            return self._run_next_locked()
        finally:
            self._run_lock.release()

    def _run_next_locked(self):
        with self.lock:
            if self._stopped or self.paused is not None or not self.order:
                return None
            tid = self.order.pop(0)
            t = self.treatments[tid]
            t["job"] = RUNNING
            self._save()
        try:
            outcome = self._run_job(tid)
        except BaseException:
            # 예상 못 한 중단 (KeyboardInterrupt 등): 작업을 줄 맨 앞으로 되돌리고 올려 보낸다 (_save 는 멈춘 뒤 아무것도 안 함)
            with self.lock:
                if self.treatments[tid]["state"] == MAKING:
                    self.treatments[tid]["job"] = PENDING
                    if tid not in self.order:
                        self.order.insert(0, tid)
                    self._save()
            raise
        with self.lock:
            return {"treatment": tid, "outcome": outcome, "attempts": list(self.treatments[tid]["attempts"])}

    def stop(self, timeout=None):
        """대기열을 멈춘다 (만든 얼굴을 지우기 전에 부른다).

        멈춤 표시를 먼저 세운다: 그 뒤로는 상태 파일, 기록, 그림 파일을 하나도 쓰지 않는다 (지운 폴더를 다시 만들지 않는다).
        그다음 도는 작업이 끝나기를 timeout 초까지 기다리고 (None = 끝까지), 끝났으면 worker 를 닫는다.
        -> 도는 작업이 없거나 끝났으면 True, 시간 안에 끝나지 않았으면 False (그 작업도 파일은 쓰지 않는다)."""
        with self.lock:
            self._stopped = True
        got = self._run_lock.acquire(timeout=-1 if timeout is None else timeout)
        if not got:
            return False
        try:
            self.close()
        finally:
            self._run_lock.release()
        return True

    @property
    def stopped(self):
        return self._stopped

    def close(self):
        """열어 둔 방법 실행기(worker)를 닫는다."""
        if self._runner is not None:
            try:
                self._runner.close()
            finally:
                self._runner, self._runner_key = None, None

    # ---------------- 작업 하나 ----------------
    def _pause(self, tid, why):
        """실패로 치지 않고 멈춘다: 작업은 기다림 줄 맨 앞으로."""
        with self.lock:
            self.paused = why
            t = self.treatments[tid]
            t["job"] = PENDING
            if tid not in self.order:
                self.order.insert(0, tid)
            self._save()
        return "paused"

    def _budget_ok(self):
        """Haiku 상한이 남았는지 미리 본다 (기록을 읽을 수 없어도 False: 모르면 쓰지 않는다)."""
        try:
            return self.model_client.spent_usd() < self.model_client.cap_usd
        except Exception:  # noqa: BLE001 (UsageLogError 등)
            return False

    def _method_runner(self, cell):
        """셀의 방법 실행기. 같은 (방법, LoRA 설정) 이면 열어 둔 것을 다시 쓰고, 다르면 앞의 것을 닫는다."""
        opt = runner.lora_option(cell)
        key = (cell["method"],) if opt is None else (cell["method"], opt["folder"], opt["file"], opt["strength"],
                                                    opt["visible_change"])
        if self._runner is not None and self._runner_key != key:
            self.close()
        if self._runner is None:
            if self.runner_factory is not None:
                self._runner = self.runner_factory(self.ctx, cell)
            else:
                self._runner = runner.open_cell_runner(self.ctx, cell, allow_fake=self.allow_fake,
                                                       swap_reader=self.swap_reader,
                                                       worker_options=self.worker_options,
                                                       tmp_root=self.dir / ".worker_tmp")
            self._runner_key = key
        return self._runner

    def _cell_of(self, t):
        for c in self.cells:
            if c.get("cell") == t["cell"]["cell"] and c.get("version") == t["cell"]["version"]:
                return c
        raise LookupError("chosen cell %s v%s is no longer in the cell list" % (t["cell"]["cell"],
                                                                                t["cell"]["version"]))

    def _run_job(self, tid):
        t = self.treatments[tid]
        vc_id = t["visible_change"]
        vc = self.ctx["visible_changes"][vc_id]
        self._remove_files(tid)   # 지난번에 멈춘 작업의 남은 파일이 있으면 지운다
        while len(t["attempts"]) < MAX_ATTEMPTS:
            if self._stopped:
                return "stopped"
            n = len(t["attempts"]) + 1
            shift = 0 if n == 1 else RETRY_SEED_SHIFT * (n - 1)
            # 확인할 수 없는 그림을 몇 분씩 만들지 않도록 상한을 먼저 본다
            if not self._budget_ok():
                return self._pause(tid, BUDGET_PAUSE)
            rec = {"attempt": n, "seed_shift": shift, "time": _now()}
            try:
                cell = self._cell_of(t)
                gen = runner.run_cell_on_face(self.ctx, cell, self.built_face_id, self._method_runner(cell),
                                              seed_shift=shift, post_composite=self.post_composite)
            except Exception as e:  # noqa: BLE001 (버그도 이 시도의 실패로 적고 다음으로 간다)
                gen = {"ok": False, "views": {}, "reason": "error", "detail": "exception",
                       "message": type(e).__name__}
            rec["seeds"] = {v: (gen["views"].get(v) or {}).get("seed") for v in VIEWS}
            rec["generation"] = {"ok": gen["ok"], "reason": gen.get("reason"), "detail": gen.get("detail")}
            if not gen["ok"]:
                code = str(gen.get("detail") or "").split(":")[-1]
                if code in START_FAIL_CODES:
                    # worker 를 쓸 수 없다: 그림 탓이 아니므로 시도로 세지 않고 멈춘다
                    self.close()
                    self._log(tid, t, dict(rec, outcome="paused", pause=WORKER_PAUSE))
                    return self._pause(tid, WORKER_PAUSE)
                rec.update(passed=False, reason=R_NOT_MADE, code=None, judge=None)
            else:
                originals = {v: gen["images"][v]["original"] for v in VIEWS}
                results = {v: gen["images"][v]["result"] for v in VIEWS}
                try:
                    chk = IC.check_illustration(model_client=self.model_client, detector=self.detector,
                                                visible_change_id=vc_id, visible_change=vc, originals=originals,
                                                results=results, judge=self.judge, face_settings=self.face_settings,
                                                strings=self.ctx["strings"])
                except BudgetReached:
                    # 상한: 실패가 아니다. 이 시도는 세지 않고 멈춘다 (다음에 같은 시드로 다시 만든다)
                    self._log(tid, t, dict(rec, outcome="paused", pause=BUDGET_PAUSE))
                    return self._pause(tid, BUDGET_PAUSE)
                except Exception as e:  # noqa: BLE001 (검출기 버그 등: 이 시도는 실패)
                    chk = {"passed": False, "reason": R_UNEXPECTED, "code": None, "judge": None,
                           "error": type(e).__name__}
                rec.update(passed=chk["passed"], reason=chk["reason"], code=chk.get("code"), judge=chk.get("judge"))
                if self._stopped:
                    return "stopped"   # 멈춘 뒤에는 결과를 저장하지 않는다
                if chk["passed"]:
                    try:
                        files = self._save_files(tid, gen["images"])
                    except _Stopped:
                        return "stopped"
                    except Exception as e:  # noqa: BLE001
                        self._remove_files(tid)
                        rec.update(passed=False, reason=R_SAVE_FAILED, error=type(e).__name__)
                    else:
                        rec["outcome"] = READY
                        with self.lock:
                            t["attempts"].append(_attempt_summary(rec))
                            t.update(state=READY, job=None, files=files, reason_key=None, check_reason=None)
                            self._save()
                        self._log(tid, t, rec)
                        return READY
            rec["outcome"] = "retry" if n < MAX_ATTEMPTS else FAILED_CHECK
            with self.lock:
                t["attempts"].append(_attempt_summary(rec))
                self._save()
            self._log(tid, t, rec)
        # 두 번 모두 실패: 절대 보이지 않는다. 파일을 남기지 않고 중립 이유 키를 단다
        if self._stopped:
            return "stopped"
        self._remove_files(tid)
        with self.lock:
            t.update(state=FAILED_CHECK, job=None, files=None, reason_key=FAILED_CHECK_REASON_KEY,
                     check_reason=t["attempts"][-1].get("reason") if t["attempts"] else None)
            self._save()
        return FAILED_CHECK

    # ---------------- 파일 ----------------
    def _treatment_dir(self, tid):
        if not _SAFE_NAME.fullmatch(tid):
            raise ValueError("unsafe treatment id")
        return self.dir / tid

    def _remove_files(self, tid):
        shutil.rmtree(self._treatment_dir(tid), ignore_errors=True)

    def _save_files(self, tid, images):
        """통과한 그림만 저장한다: 장면마다 라벨 붙은 예시 그림과 원본. -> {장면: {kind: illustrations/ 기준 경로}}"""
        out = {}
        for view in VIEWS:
            lab = runner.labelled_images(self.ctx, images[view]["result"], images[view]["original"])
            out[view] = {}
            for kind in FILE_KINDS:
                rel = _rel_path(tid, view, kind)
                # 쓰기와 멈춤 확인을 같은 잠금 안에서: stop() 뒤에는 한 장도 쓰지 않는다
                with self.lock:
                    if self._stopped:
                        raise _Stopped()
                    runner.write_png(lab[kind], self.dir / rel)
                out[view][kind] = rel
        return out

    # ---------------- 저장 / 읽기 ----------------
    def _state_doc(self):
        return {"format_version": FORMAT_VERSION, "built_face_id": self.built_face_id, "updated": _now(),
                "paused": self.paused, "order": list(self.order), "treatments": self.treatments}

    def _save(self):
        with self.lock:
            if self._stopped:
                return   # 멈춘 뒤에는 상태 파일을 쓰지 않는다 (지운 폴더를 다시 만들지 않게)
            _write_json(self.dir / STATE_FILE, self._state_doc())

    def _inside(self, rel):
        """illustrations/ 기준 상대 경로 -> 그 폴더 안의 Path. 문자열이 아니거나 폴더 밖이면 None."""
        if not isinstance(rel, str) or not rel or Path(rel).is_absolute():
            return None
        base = self.dir.resolve()
        p = (self.dir / rel).resolve()
        try:
            p.relative_to(base)
        except ValueError:
            return None
        return p

    def _ready_files_ok(self, tid, files):
        """저장된 ready 의 파일 목록이 정해진 모양(<시술>/<장면>/<종류>.png)이고 파일이 모두 있으면 True."""
        if not isinstance(files, dict):
            return False
        for v in VIEWS:
            fv = files.get(v)
            if not isinstance(fv, dict):
                return False
            for k in FILE_KINDS:
                # 정해진 경로만 믿는다: 저장 파일이 다른 경로(폴더 밖 포함)를 가리키면 쓰지 않는다
                if fv.get(k) != _rel_path(tid, v, k):
                    return False
                q = self._inside(fv[k])
                if q is None or not q.is_file():
                    return False
        return True

    def _load(self):
        """저장된 상태를 읽고 지금의 계획과 맞춘다. 없거나, 다른 만든 얼굴이거나, 모양이 하나라도 틀리면 False (그러면 plan).

        맞추기 (지금 계획 = 지금의 특징 + 선택된 방법):
        - 지금 계획에 없는 시술은 버린다.
        - 맞지 않음(does_not_fit) 은 언제나 지금 계획대로.
        - 저장된 ready (파일이 정해진 경로에 다 있을 때) 와 failed_check 는 그대로 둔다.
          ready 인데 파일이 없거나 경로가 틀리면 지금 계획대로 (making 이면 처음부터 다시).
        - 지금 선택된 셀이 있으면 (making): 저장된 것이 같은 셀의 making 이면 쓴 시도 수를 이어 간다,
          아니면 (no_chosen_method 였거나 셀이 바뀜) 새 작업. 만드는 중(running)이던 작업은 다시 기다림.
        - 지금 선택된 셀이 없으면 (no_chosen_method): 저장된 making 도 no_chosen_method 가 된다 (failed_check 아님).
        """
        p = self.dir / STATE_FILE
        if not p.is_file():
            return False
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not _doc_shape_ok(doc) or doc["built_face_id"] != self.built_face_id:
            return False
        saved = doc["treatments"]
        fresh, fresh_order = self._fresh_plan()
        merged = {}
        for tid, f in fresh.items():
            t = saved.get(tid)
            item = f
            if t is not None and f["state"] != DOES_NOT_FIT:
                if t["state"] == READY and self._ready_files_ok(tid, t.get("files")):
                    # 저장된 값은 정해진 칸만 골라 쓴다 (모르는 칸, 다른 경로는 버린다)
                    item = dict(f, state=READY, job=None, reason_key=None, check_reason=None,
                                cell=t.get("cell"), attempts=list(t["attempts"]),
                                files={v: {k: _rel_path(tid, v, k) for k in FILE_KINDS} for v in VIEWS})
                elif t["state"] == FAILED_CHECK:
                    item = dict(f, state=FAILED_CHECK, job=None, files=None, reason_key=FAILED_CHECK_REASON_KEY,
                                cell=t.get("cell"), attempts=list(t["attempts"]),
                                check_reason=t.get("check_reason") if isinstance(t.get("check_reason"), str)
                                else None)
                elif f["state"] == MAKING and t["state"] == MAKING and t["cell"] is not None \
                        and (t["cell"].get("cell"), t["cell"].get("version")) == \
                        (f["cell"]["cell"], f["cell"]["version"]):
                    # 같은 셀의 하다 만 작업: 쓴 시도 수를 이어 간다 (만드는 중이었으면 다시 기다림)
                    item = dict(f, attempts=list(t["attempts"]))
            merged[tid] = item
        # 기다림 줄: 저장된 순서를 먼저, 그다음 새로 생긴 작업 (지금 계획 순서)
        pending = [tid for tid in fresh_order if merged[tid]["state"] == MAKING]
        order = [x for x in dict.fromkeys(doc["order"]) if x in pending]
        order += [x for x in pending if x not in order]
        for tid in order:
            merged[tid]["job"] = PENDING
        with self.lock:
            self.treatments = merged
            self.order = order
            self.paused = None   # 새로 시작하면 멈춤을 푼다 (상한은 다음 작업 전에 다시 본다)
            self._save()
        return True

    def _log(self, tid, t, rec):
        """시도 하나를 check_log.jsonl 에 한 줄로 더한다 (이미지, 계정 id 없음)."""
        line = dict(rec, treatment=tid, visible_change=t["visible_change"], cell=t["cell"],
                    built_face_id=self.built_face_id)
        with self.lock:
            if self._stopped:
                return
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.dir / LOG_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")


def _attempt_summary(rec):
    """상태 파일에 남기는 시도 요약 (판정 이유는 기록 파일에)."""
    failed = None
    if rec.get("judge"):
        failed = [c["id"] for c in rec["judge"]["conditions"] if c["answer"] != "yes"]
    return {"attempt": rec["attempt"], "seed_shift": rec["seed_shift"], "seeds": rec.get("seeds"),
            "passed": bool(rec.get("passed")), "reason": rec.get("reason"), "failed_conditions": failed,
            "time": rec.get("time")}


class _Stopped(Exception):
    """stop() 뒤에 파일을 쓰려 했다 (쓰지 않고 작업을 끝낸다)."""


def _rel_path(tid, view, kind):
    """그림 파일의 정해진 상대 경로: <시술>/<장면>/<종류>.png"""
    return "%s/%s/%s.png" % (tid, view, kind)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _doc_shape_ok(doc):
    """저장된 상태 파일의 모양 검사. 하나라도 틀리면 False (그러면 대기열을 새로 계획한다)."""
    if not isinstance(doc, dict) or doc.get("format_version") != FORMAT_VERSION:
        return False
    if not isinstance(doc.get("built_face_id"), str):
        return False
    order, treatments = doc.get("order"), doc.get("treatments")
    if not isinstance(order, list) or not all(isinstance(x, str) for x in order):
        return False
    if not isinstance(treatments, dict):
        return False
    for tid, t in treatments.items():
        if not isinstance(tid, str) or not _SAFE_NAME.fullmatch(tid) or not isinstance(t, dict):
            return False
        if t.get("state") not in STATES or not isinstance(t.get("visible_change"), str):
            return False
        if t.get("job") not in (None, PENDING, RUNNING):
            return False
        if t.get("reason_key") is not None and not isinstance(t.get("reason_key"), str):
            return False
        att = t.get("attempts")
        if not isinstance(att, list) or not all(isinstance(a, dict) for a in att):
            return False
        cell = t.get("cell")
        if cell is not None and not (isinstance(cell, dict) and isinstance(cell.get("cell"), str)
                                     and _is_int(cell.get("version"))):
            return False
        if t["state"] == MAKING and cell is None:
            return False
        files = t.get("files")
        if files is not None and not isinstance(files, dict):
            return False
    return True

"""빌드를 서버의 백그라운드 스레드에서 돌린다 (스펙 "Background run", "Daily limit", ADR 0016).

BuildManager 하나가 로컬 서버 안에서 모든 계정의 빌드를 맡는다.
- 계정마다 한 번에 빌드 하나. 돌고 있으면 새 시작은 거절 (error.E_BUILD_RUNNING).
- 하루 한도: 계정마다 지역 달력 하루에 시작한 빌드 5개. 빌드 기록(build log)에서 센다 (error.E_BUILD_LIMIT).
  시작할 때 기록 파일을 먼저 하나 써 둔다 (status "running"). run_build 가 끝나면 같은 파일을 덮어쓴다.
  그래서 돌고 있는 빌드도, 서버가 죽어 끝나지 못한 빌드도 센다.
  기록의 meta 에 계정 키(account_key)와 시작한 날(start_day, 주입한 시계로 정한 지역 날짜)을 적는다.
  계정 id 원문은 기록에도 프롬프트에도 넣지 않는다.
- 이미지 상한에 이미 닿았으면 시작하지 않는다 (error.E_IMAGE_BUDGET).
- 취소: 표시(threading.Event)를 켠다. 빌드는 지금 호출이 끝난 뒤 멈추고, 받아들인 후보도 지운다.
- 결과(후보)는 고르기(pick), 취소(cancel), 떠나기(leave) 까지 남는다. 고르지 않은 후보는 그때 지운다.
  고르지 않고 남은 빌드는 다음 빌드 시작 때와 서버 시작 때 cleanup_abandoned 가 지운다.
- run_build 의 뜻밖의 예외는 스레드가 모두 잡아서 상태 failed 로 바꾼다 (예외 글은 상태에 넣지 않는다).

시계(clock)와 스레드 시작 함수(spawn)는 테스트가 바꿔 넣을 수 있다.

상태(status) 모양 (HTTP 를 모르는 dict, T6 이 그대로 응답에 쓴다):
  {"state": "idle" | "running" | "cancelling" | "done" | "none_passed" | "budget_reached" | "cancelled" | "failed",
   "build_id": str | None, "images_used": int, "max_images": int,
   "candidates_ready": int (돌고 있는 동안에도 받아들인 수만큼 늘어난다),
   "candidates": [{"candidate", "scene_id", "front_sha256", "profile_sha256"}] (끝난 뒤에만, 파일이 있을 때),
   "stop_reason": str | None, "error_key": str | None,
   "daily_limit": 5, "builds_today": int, "builds_left": int, "next_start": ISO 시각 | None}
"""
import json
import secrets
import threading
from datetime import datetime, time as dtime, timedelta
from pathlib import Path

from builder import build, build_log as BL, picks as P, store
from imagegen.client import ImageUsageLogError

DAILY_LIMIT = 5

# 오류 키 (strings.json 의 키는 T6 이 넣는다)
E_BUILD_RUNNING = "error.E_BUILD_RUNNING"
E_BUILD_LIMIT = "error.E_BUILD_LIMIT"
E_IMAGE_BUDGET = "error.E_IMAGE_BUDGET"
E_BUILD_FAILED = "error.E_BUILD_FAILED"
E_NOT_FOUND = "error.E_NOT_FOUND"

RUNNING, CANCELLING, IDLE, CANCELLED, FAILED = "running", "cancelling", "idle", "cancelled", "failed"
# 사용자가 후보를 고를 수 있는 끝난 상태 (후보가 하나 이상일 때)
PICKABLE = ("done", "budget_reached", "failed")


class BuildError(Exception):
    """시작/고르기 거절. error_key = strings 키, http_status = T6 이 쓸 상태 코드, extra = 응답에 더할 값."""

    def __init__(self, error_key, http_status, **extra):
        super().__init__(error_key)
        self.error_key, self.http_status, self.extra = error_key, http_status, extra


def _local_now():
    return datetime.now().astimezone()


def _spawn_thread(target):
    """기본 스레드 시작: 데몬 스레드 하나 (서버가 꺼지면 같이 끝난다)."""
    t = threading.Thread(target=target, name="face-build", daemon=True)
    t.start()
    return t


class _CountingImages:
    """이미지 클라이언트를 감싸서 만든 이미지 수를 센다 (진행 표시용). 나머지는 그대로 넘긴다."""

    def __init__(self, inner, on_image):
        self._inner, self._on_image = inner, on_image

    def generate(self, prompt):
        r = self._inner.generate(prompt)
        self._on_image()
        return r

    def edit(self, prompt, image_png):
        r = self._inner.edit(prompt, image_png)
        self._on_image()
        return r

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _Build:
    """계정 하나의 빌드 기록 (메모리)."""

    def __init__(self, account_id, build_id, picks, log_path):
        self.account_id = account_id
        self.build_id = build_id
        self.picks = picks
        self.log_path = log_path
        self.state = RUNNING
        self.cancel = threading.Event()
        self.images_used = 0
        self.candidates = []       # 후보 요약 (디스크에 쓴 것, 빌드가 끝난 뒤)
        self.accepted_live = []    # 돌고 있는 동안 받아들인 후보 요약 (진행 표시용, 파일은 아직 없음)
        self.stop_reason = None
        self.error_key = None
        self.thread = None
        self.done = threading.Event()   # 스레드가 끝나면 켜진다


class BuildManager:
    """계정별 백그라운드 빌드 관리 (모듈 설명 참고)."""

    def __init__(self, *, model_client, image_client, detector, accounts=None, data_root=None, config=None,
                 face_settings=None, log_dir=None, clock=None, spawn=None, seed_fn=None,
                 daily_limit=DAILY_LIMIT, cleanup_on_start=True):
        self.model_client = model_client
        self.image_client = image_client
        self.detector = detector
        self.accounts = accounts
        self.root = data_root
        self.table = config if config is not None else P.load_table()
        self.face_settings = face_settings
        self.log_dir = Path(log_dir) if log_dir is not None else BL.default_log_dir(data_root)
        self.clock = clock or _local_now
        self.spawn = spawn or _spawn_thread
        self.seed_fn = seed_fn
        self.daily_limit = int(daily_limit)
        self.max_images = int(self.table["agent"]["max_images"])
        self._lock = threading.RLock()
        self._builds = {}   # 계정 키 -> _Build
        # 서버 시작: 고르지 않고 남은 후보를 지운다
        if cleanup_on_start:
            self.cleanup_abandoned()
            # 저장하다 멈춰서 남은 임시/옛 만든 얼굴 폴더도 지운다
            store.cleanup_stale_built_folders(self.root)

    # ---------- 하루 한도 (빌드 기록에서 센다) ----------
    def _today(self):
        return self.clock().date()

    def builds_today(self, account_id):
        """오늘(지역 날짜) 그 계정이 시작한 빌드 수 (빌드 기록 파일에서 센다)."""
        key = store.account_key(account_id)
        day = self._today().isoformat()
        n = 0
        if not self.log_dir.is_dir():
            return 0
        for p in self.log_dir.glob("build-*.json"):
            try:
                log = BL.read_log(p)
            except (OSError, ValueError):
                continue
            # 우리가 쓴 기록만 있지만, 모양이 틀린 파일 하나 때문에 모든 계정의 상태가 깨지지 않게 건너뛴다
            if not isinstance(log, dict):
                continue
            meta = log.get("meta")
            if not isinstance(meta, dict):
                meta = {}
            if meta.get("account_key") != key:
                continue
            # start_day 가 없으면 기록의 시작 시각(지역 ISO)의 날짜로 본다
            started = meta.get("start_day") or str(log.get("started_at") or "")[:10]
            if started == day:
                n += 1
        return n

    def _next_start(self):
        """다음 지역 날짜의 0시 (그때 다시 만들 수 있다)."""
        now = self.clock()
        return datetime.combine(now.date() + timedelta(days=1), dtime(0, 0), tzinfo=now.tzinfo).isoformat()

    def limit_info(self, account_id):
        """남은 빌드 수 (이야기 17, 26). -> {"daily_limit", "builds_today", "builds_left", "next_start"}."""
        used = self.builds_today(account_id)
        left = max(0, self.daily_limit - used)
        return {"daily_limit": self.daily_limit, "builds_today": used, "builds_left": left,
                "next_start": self._next_start() if left == 0 else None}

    # ---------- 시작 ----------
    def start(self, account_id, picks):
        """빌드를 시작한다. -> status(account_id).

        거절 (BuildError): 이미 돌고 있음 E_BUILD_RUNNING(409), 하루 한도 E_BUILD_LIMIT(429, next_start 포함),
        이미지 상한 E_IMAGE_BUDGET(503). 잘못된 고른 값은 picks.PickError 그대로 (아무것도 시작하지 않는다).
        """
        key = store.account_key(account_id)
        full = P.normalise(picks, self.table)   # 잘못된 값이면 여기서 PickError
        with self._lock:
            old = self._builds.get(key)
            if old is not None and old.state in (RUNNING, CANCELLING):
                raise BuildError(E_BUILD_RUNNING, 409)
            # 하루 한도: 시작한 빌드 수 (기록에서)
            info = self.limit_info(account_id)
            if info["builds_left"] <= 0:
                raise BuildError(E_BUILD_LIMIT, 429, next_start=info["next_start"])
            # 이미지 상한: 이미 닿았으면 시작하지 않는다 (기록을 읽을 수 없어도 거절)
            try:
                spent = self.image_client.spent_usd()
            except ImageUsageLogError:
                raise BuildError(E_IMAGE_BUDGET, 503) from None
            if spent >= self.image_client.cap_usd:
                raise BuildError(E_IMAGE_BUDGET, 503)
            # 이 계정의 지난 결과(고르지 않은 후보)는 지운다 + 버려진 다른 빌드도 정리
            if old is not None:
                store.cleanup_candidates(old.build_id, self.root)
                del self._builds[key]
            self.cleanup_abandoned()

            now = self.clock()
            build_id = "%s-%s" % (now.strftime("%Y%m%d-%H%M%S"), secrets.token_hex(3))
            meta = {"account_key": key, "start_day": now.date().isoformat(),
                    "started_local": now.isoformat(timespec="seconds"), "source": "runner_bg"}
            # 시작 기록을 먼저 쓴다: 한도는 "시작한" 빌드를 센다 (run_build 가 끝나면 같은 파일을 덮어쓴다)
            log_path = self._write_start_log(build_id, full, meta, now)
            rec = _Build(account_id, build_id, full, log_path)
            self._builds[key] = rec
        seed = self.seed_fn() if self.seed_fn is not None else None
        rec.thread = self.spawn(lambda: self._run(rec, meta, seed))
        return self.status(account_id)

    def _write_start_log(self, build_id, full, meta, now):
        self.log_dir.mkdir(parents=True, exist_ok=True)
        path = self.log_dir / ("build-%s.json" % build_id)
        doc = {"format_version": BL.FORMAT_VERSION, "build_id": build_id,
               "started_at": now.isoformat(timespec="seconds"), "finished_at": None, "meta": meta,
               "picks": full, "status": RUNNING, "stop_reason": None}
        store._write_json(path, doc)
        return path

    def _mark_log_failed(self, rec, error_kind):
        """run_build 가 기록을 쓰기 전에 실패했으면 시작 기록을 failed 로 바꾼다 (한도 셈은 그대로)."""
        try:
            log = BL.read_log(rec.log_path)
            if log.get("status") == RUNNING:
                log.update({"status": FAILED, "stop_reason": "unexpected_error", "error": error_kind,
                            "finished_at": self.clock().isoformat(timespec="seconds")})
                store._write_json(rec.log_path, log)
        except (OSError, ValueError):
            pass

    # ---------- 스레드 안 ----------
    def _count_image(self, rec):
        with self._lock:
            rec.images_used += 1

    def _accepted(self, rec, summary):
        """run_build 가 후보를 받아들일 때 부른다: 진행 표시의 '준비된 후보 수' 를 늘린다."""
        with self._lock:
            rec.accepted_live.append(dict(summary))

    def _run(self, rec, meta, seed):
        """백그라운드 스레드 본문. 어떤 예외도 밖으로 내보내지 않는다."""
        try:
            images = _CountingImages(self.image_client, lambda: self._count_image(rec))
            try:
                result = build.run_build(rec.picks, model_client=self.model_client, image_client=images,
                                         detector=self.detector, config=self.table,
                                         face_settings=self.face_settings, seed=seed, cancel_flag=rec.cancel,
                                         log_dir=self.log_dir, log_meta=meta, build_id=rec.build_id,
                                         on_accept=lambda s: self._accepted(rec, s))
            except Exception as e:  # noqa: BLE001 (뜻밖의 오류: 상태 failed, 글은 남기지 않는다)
                self._mark_log_failed(rec, type(e).__name__)
                with self._lock:
                    rec.state, rec.stop_reason, rec.error_key = FAILED, "unexpected_error", E_BUILD_FAILED
                    rec.candidates = []
                return
            # 취소된 빌드는 후보를 디스크에 쓰지 않는다
            summaries = []
            if result.status != CANCELLED and not rec.cancel.is_set() and result.candidates:
                try:
                    summaries = store.write_candidates(rec.build_id, rec.account_id, result.candidates, self.root)
                except Exception:  # noqa: BLE001 (디스크 오류도 failed 로)
                    store.cleanup_candidates(rec.build_id, self.root)
                    with self._lock:
                        rec.state, rec.stop_reason, rec.error_key = FAILED, "unexpected_error", E_BUILD_FAILED
                        rec.candidates = []
                    return
            with self._lock:
                rec.images_used = result.images_used
                rec.stop_reason = result.stop_reason
                if rec.cancel.is_set() or result.status == CANCELLED:
                    # 끝난 뒤에 취소가 들어왔어도 후보를 지운다
                    store.cleanup_candidates(rec.build_id, self.root)
                    rec.state, rec.candidates = CANCELLED, []
                else:
                    rec.state, rec.candidates = result.status, summaries
                    rec.error_key = E_BUILD_FAILED if result.status == FAILED else None
        except Exception:  # noqa: BLE001 (마지막 안전망)
            with self._lock:
                store.cleanup_candidates(rec.build_id, self.root)
                rec.state, rec.stop_reason, rec.error_key, rec.candidates = (FAILED, "unexpected_error",
                                                                             E_BUILD_FAILED, [])
        finally:
            rec.done.set()

    # ---------- 상태, 취소, 떠나기 ----------
    def _record(self, account_id):
        return self._builds.get(store.account_key(account_id))

    def status(self, account_id):
        """그 계정의 빌드 상태 (모듈 설명의 모양). 다른 계정의 빌드는 보이지 않는다."""
        with self._lock:
            rec = self._record(account_id)
            out = {"state": IDLE, "build_id": None, "images_used": 0, "max_images": self.max_images,
                   "candidates_ready": 0, "candidates": [], "stop_reason": None, "error_key": None}
            if rec is not None:
                # 돌고 있으면 받아들인 수만 센다 (이미지 파일은 끝난 뒤에 쓰므로 candidates 목록은 비어 있다)
                live = rec.state in (RUNNING, CANCELLING)
                out.update({"state": rec.state, "build_id": rec.build_id, "images_used": rec.images_used,
                            "candidates_ready": len(rec.accepted_live) if live else len(rec.candidates),
                            "candidates": [dict(c) for c in rec.candidates],
                            "stop_reason": rec.stop_reason, "error_key": rec.error_key})
            out.update(self.limit_info(account_id))
            return out

    def cancel(self, account_id):
        """취소. 돌고 있으면 멈추게 하고 (지금 호출이 끝난 뒤, 상태 cancelling -> cancelled),
        끝난 결과가 있으면 고르지 않은 후보를 지운다 (상태 cancelled). -> status."""
        with self._lock:
            rec = self._record(account_id)
            if rec is not None:
                if rec.state in (RUNNING, CANCELLING):
                    rec.cancel.set()
                    rec.state = CANCELLING
                else:
                    store.cleanup_candidates(rec.build_id, self.root)
                    rec.state, rec.candidates = CANCELLED, []
        return self.status(account_id)

    def leave(self, account_id):
        """빌더를 떠난다: 취소와 같다 (고르지 않은 후보는 남기지 않는다)."""
        return self.cancel(account_id)

    def wait(self, account_id, timeout=None):
        """그 계정의 빌드 스레드가 끝날 때까지 기다린다 (테스트, 서버 종료용). 끝났으면 True."""
        rec = self._record(account_id)
        return True if rec is None else rec.done.wait(timeout)

    # ---------- 후보 ----------
    def candidate_image_path(self, account_id, build_id, candidate, view):
        """그 계정이 가진 빌드의 후보 이미지 경로 (원본, 띠 없음: API 가 라벨을 붙여 보낸다).
        다른 계정, 끝난 빌드, 없는 후보는 BuildError E_NOT_FOUND (404)."""
        with self._lock:
            rec = self._record(account_id)
            if (rec is None or rec.build_id != build_id or rec.state not in PICKABLE
                    or candidate not in [c["candidate"] for c in rec.candidates]):
                raise BuildError(E_NOT_FOUND, 404)
            try:
                return store.candidate_image_path(build_id, candidate, view, self.root)
            except store.UnknownCandidate:
                raise BuildError(E_NOT_FOUND, 404) from None

    def pick(self, account_id, candidate, replace=False):
        """후보 하나를 골라 만든 얼굴로 저장하고, 그 빌드의 후보 파일을 모두 지운다. -> store.load_built_face 결과.

        이미 만든 얼굴이 있고 replace 가 아니면 store.ReplaceNeedsConfirm (후보는 그대로 남는다).
        고를 결과가 없거나 그런 후보가 없으면 BuildError E_NOT_FOUND (404).
        """
        with self._lock:
            rec = self._record(account_id)
            if (rec is None or rec.state not in PICKABLE
                    or candidate not in [c["candidate"] for c in rec.candidates]):
                raise BuildError(E_NOT_FOUND, 404)
            try:
                cand = store.read_candidate(rec.build_id, candidate, self.root)
            except store.UnknownCandidate:
                raise BuildError(E_NOT_FOUND, 404) from None
            saved = store.save_built_face(account_id, cand, rec.picks, rec.log_path, detector=self.detector,
                                          face_settings=self.face_settings, table=self.table, root=self.root,
                                          accounts=self.accounts, replace=replace)
            # 고르지 않은 후보 지우기 (고른 것은 만든 얼굴 폴더에 사본이 있다)
            store.cleanup_candidates(rec.build_id, self.root)
            del self._builds[store.account_key(account_id)]
            return saved

    def cleanup_abandoned(self):
        """고르지 않고 남은 후보 폴더를 지운다. 돌고 있거나 결과를 보여 주는 빌드는 남긴다. -> 지운 빌드 id."""
        with self._lock:
            keep = [r.build_id for r in self._builds.values()
                    if r.state in (RUNNING, CANCELLING) or r.candidates]
            return store.cleanup_abandoned(self.root, keep=keep)


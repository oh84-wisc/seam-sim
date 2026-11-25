"""모델 등록부(model register)와 연습 얼굴 측정(measure).

1) 모델 등록부: sim/model_register.json
   sim/models/ 아래 폴더 하나 = 항목 하나 (키 = methods.json 의 model_folder).
   - status "on_disk": 주인의 승인으로 받은 모델. source, revision, size_bytes, license 와
     파일마다 크기와 SHA-256 이 있다 (가중치 .safetensors 는 반드시).
   - status "awaiting_approval": 아직 받지 않은 모델. files 는 빈 목록이다.
   코드는 절대 모델을 내려받지 않는다. 폴더가 없으면 ModelMissing 오류가 나고, 메시지에
   "내려받으려면 주인의 승인이 필요하다" 고 쓴다.

2) 측정: 방법 하나를 조율 얼굴(tuning face, simulator_config.json 의 tuning_face, 예: face-05)의
   두 장면(정면, 측면)에서 같은 worker 로 한 번씩 돌려서, 장면마다 초(seconds), 최대 메모리, swap 증가량을
   sim/measurements.json 에 적는다. 판정: 더 느린 장면의 초가 slow_s(600) 를 넘거나, 두 장면을 합친
   swap 증가량이 swap_growth_mb(2048) 를 넘으면 methods.json 의 run_locally 를 false 로, 아니면 true 로 바꾼다.
   실제 모델 측정은 주인이 하는 일이다 (python -m simulator.measure <방법 id>).
   예전(v1) 기록은 장면 하나짜리 모양이고, 파일 검사는 두 모양을 모두 받아 준다.

이 모듈은 torch / mflux / diffusers 를 import 하지 않는다.
"""
import datetime
import hashlib
import json
import os
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path

import numpy as np

from simulator import config, paths
from simulator.methods.base import Method, MethodError

# ---------------------------------------------------------------- 모델 등록부
REGISTER_FILE = "model_register.json"
DEFAULT_REGISTER_PATH = paths.SIM_DIR / REGISTER_FILE
ON_DISK = "on_disk"
AWAITING_APPROVAL = "awaiting_approval"
REGISTER_STATUSES = (ON_DISK, AWAITING_APPROVAL)
WEIGHT_SUFFIX = ".safetensors"
OFFLINE_ENV = {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_DATASETS_OFFLINE": "1"}
MODEL_MISSING_KEY = "error.E_MODEL_MISSING"
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_REV_RE = re.compile(r"^[0-9a-f]{40}$")


class ModelMissing(MethodError):
    """모델 폴더(또는 그 안의 등록된 파일)가 없다. 코드는 내려받지 않는다: 주인의 승인이 필요하다."""

    error_key = MODEL_MISSING_KEY

    def __init__(self, message, folder=None, register_key=None):
        super().__init__(message)
        self.folder = folder
        self.register_key = register_key


def _need(cond, field, problem, file=REGISTER_FILE):
    if not cond:
        raise config.ConfigError(file, field, problem)


def _nonempty_str(v):
    return isinstance(v, str) and v.strip() != ""


def validate_register(doc, file=REGISTER_FILE):
    """등록부 dict 를 검사한다 -> {키: 항목}. 틀리면 config.ConfigError.

    규칙: 모든 항목에 name, methods, model_folder(= 키), status, source, license.
    on_disk: revision(40자리 hex), size_bytes(= 파일 크기 합), files 가 비어 있지 않고,
             파일마다 path, size, sha256(64자리 hex), weight; 가중치(.safetensors)가 하나 이상.
    awaiting_approval: files 는 빈 목록 (해시 없음).
    """
    _need(isinstance(doc, dict), "(file)", "must be an object", file)
    models = doc.get("models")
    _need(isinstance(models, dict) and models, "models", "must be a non-empty object", file)
    for key, e in models.items():
        p = "models.%s" % key
        _need(isinstance(e, dict), p, "must be an object", file)
        for k in ("name", "source", "license"):
            _need(_nonempty_str(e.get(k)), "%s.%s" % (p, k), "must be a non-empty string", file)
        _need(e.get("model_folder") == key, p + ".model_folder", "must equal the entry key %r" % key, file)
        _need("/" not in key and ".." not in key, p, "key must be one folder name under sim/models/", file)
        ms = e.get("methods")
        _need(isinstance(ms, list) and ms and all(_nonempty_str(m) for m in ms), p + ".methods",
              "must be a non-empty list of method ids", file)
        status = e.get("status")
        _need(status in REGISTER_STATUSES, p + ".status", "must be one of %s" % list(REGISTER_STATUSES), file)
        files = e.get("files")
        _need(isinstance(files, list), p + ".files", "must be a list", file)
        if status == AWAITING_APPROVAL:
            # 아직 받지 않은 모델: 해시가 없어야 한다 (받은 뒤에 채운다)
            _need(files == [], p + ".files", "must be empty until the approved download", file)
            continue
        _need(isinstance(e.get("revision"), str) and _REV_RE.match(e["revision"]), p + ".revision",
              "must be a 40-character commit hash", file)
        _need(len(files) > 0, p + ".files", "an on_disk model must list its files", file)
        total, weights, seen = 0, 0, set()
        for i, f in enumerate(files):
            fp = "%s.files[%d]" % (p, i)
            _need(isinstance(f, dict), fp, "must be an object", file)
            path = f.get("path")
            _need(_nonempty_str(path) and not path.startswith("/") and ".." not in path.split("/"),
                  fp + ".path", "must be a relative path inside the model folder", file)
            _need(path not in seen, fp + ".path", "duplicate path %r" % path, file)
            seen.add(path)
            size = f.get("size")
            _need(isinstance(size, int) and not isinstance(size, bool) and size >= 0, fp + ".size",
                  "must be a byte count", file)
            sha = f.get("sha256")
            _need(isinstance(sha, str) and _SHA_RE.match(sha), fp + ".sha256", "must be a 64-character SHA-256", file)
            is_weight = path.endswith(WEIGHT_SUFFIX)
            _need(f.get("weight") is is_weight, fp + ".weight", "must be %s for %r" % (is_weight, path), file)
            weights += is_weight
            total += size
        _need(weights > 0, p + ".files", "an on_disk model must list at least one weight file", file)
        _need(e.get("size_bytes") == total, p + ".size_bytes", "must equal the sum of file sizes (%d)" % total, file)
    return models


def load_register(path=None):
    """등록부를 읽고 검사한다 -> {키: 항목}."""
    p = Path(path) if path is not None else DEFAULT_REGISTER_PATH
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise config.ConfigError(p.name, "(file)", "not valid JSON: %s" % e) from e
    return validate_register(doc, file=p.name)


def register_entry(register, model_folder):
    """model_folder 의 등록부 항목 (없으면 None)."""
    return register.get(model_folder)


def check_on_disk(entry, models_root=None):
    """등록된 파일이 디스크에 그 크기로 있는지 본다 (해시는 계산하지 않음, 빠름). -> 문제 목록 ([] = 괜찮음)."""
    folder = paths.model_dir(entry["model_folder"], models_root)
    problems = []
    for f in entry.get("files", []):
        p = folder / f["path"]
        if not p.is_file():
            problems.append("missing %s" % f["path"])
        elif p.stat().st_size != f["size"]:
            problems.append("size of %s is %d, register says %d" % (f["path"], p.stat().st_size, f["size"]))
    return problems


def verify_hashes(entry, models_root=None):
    """등록된 파일의 SHA-256 을 다시 계산해 비교한다 (읽기만 함, 느림: 몇 GB). -> 맞지 않는 경로 목록."""
    folder = paths.model_dir(entry["model_folder"], models_root)
    bad = []
    for f in entry.get("files", []):
        h = hashlib.sha256()
        try:
            with open(folder / f["path"], "rb") as fh:
                for chunk in iter(lambda: fh.read(8 << 20), b""):
                    h.update(chunk)
        except OSError:
            bad.append(f["path"])
            continue
        if h.hexdigest() != f["sha256"]:
            bad.append(f["path"])
    return bad


def go_offline():
    """모델 패키지를 import 하기 전에 오프라인 스위치 3개를 켠다 (아무것도 내려받지 못하게)."""
    os.environ.update(OFFLINE_ENV)


def require_model_folder(method_id, entry, models_root=None, register_path=None):
    """방법의 모델 폴더가 있는지 확인하고 그 경로(Path, 절대 경로)를 돌려준다.

    없으면 ModelMissing: 등록부 항목 이름을 대고, 내려받으려면 주인의 승인이 필요하다고 말한다.
    여기서는 아무것도 내려받지 않고, 네트워크도 쓰지 않는다.
    """
    folder_name = entry.get("model_folder")
    try:
        reg = load_register(register_path)
    except (OSError, config.ConfigError) as e:
        reg, reg_problem = {}, str(e)
    else:
        reg_problem = None
    e = register_entry(reg, folder_name) if folder_name else None
    if e is not None:
        label = "register entry %r (%s, %s)" % (folder_name, e["name"], e["source"])
    else:
        label = "no register entry for %r%s" % (folder_name, " (%s)" % reg_problem if reg_problem else "")
    folder = paths.model_dir(folder_name, models_root).resolve() if folder_name else None
    approval = ("The download needs the owner's approval (source, size and license) before anything is fetched; "
                "nothing was downloaded.")
    if folder is None or not folder.is_dir():
        raise ModelMissing("Model for method %s is missing: folder %s not found; %s. %s"
                           % (method_id, folder, label, approval), folder=folder, register_key=folder_name)
    if e is not None and e["status"] == ON_DISK:
        # 가중치 파일 문제를 먼저 보여 준다
        problems = sorted(check_on_disk(e, models_root), key=lambda s: WEIGHT_SUFFIX not in s)
        if problems:
            raise ModelMissing("Model for method %s is incomplete in %s (%s); %s. %s"
                               % (method_id, folder, "; ".join(problems[:5]), label, approval),
                               folder=folder, register_key=folder_name)
    return folder


class LocalModelMethod(Method):
    """로컬 모델 폴더를 쓰는 AI 방법의 공통 부분 (B2, QWEN21, FLUX3K, FLUX2K4).

    prepare(): 오프라인 스위치 켜기 -> 모델 폴더 확인(없으면 ModelMissing) -> load(폴더) 로 모델 읽기.
    무거운 패키지(torch, diffusers, mflux, mlx)는 하위 클래스의 load() 안에서만 import 한다.
    models_root / register_path 는 테스트가 객체에 직접 넣어 바꿀 수 있다 (기본: sim/models, sim/model_register.json).
    """

    models_root = None
    register_path = None

    def __init__(self, method_id, entry, settings):
        super().__init__(method_id, entry, settings)
        self.model_path = None

    def prepare(self):
        go_offline()   # 모델 패키지를 부르기 전에 켠다
        self.model_path = require_model_folder(self.method_id, self.entry, self.models_root, self.register_path)
        info = dict(self.load(self.model_path) or {})
        info.update(method_id=self.method_id, model_folder=self.entry.get("model_folder"),
                    model_path=str(self.model_path))
        self.prepared = True
        return info

    def load(self, model_path):
        """하위 클래스가 모델을 읽는다 (로컬 경로만, 내려받기 금지). -> 정보 dict."""
        raise NotImplementedError

    # 작은 공통 도우미 ------------------------------------------------
    def _check_ready(self):
        if not self.prepared:
            raise MethodError("method %s is not prepared" % self.method_id)

    def _prompt(self, edit_prompt):
        if not isinstance(edit_prompt, str) or not edit_prompt.strip():
            raise MethodError("method %s needs an edit prompt" % self.method_id)
        return edit_prompt

    def _seed(self, seed):
        """시드가 없으면 설정의 base_seed 를 쓴다."""
        return int(seed if seed is not None else self.settings.get("base_seed", 0))

    def _size(self):
        return int(self.entry.get("working_size") or 1024)

    # 부위 마스크는 base.Method.region_mask(self, face_input, vc) 를 그대로 물려받는다:
    # 얼굴 입력의 장면(view)을 보고 정면은 region, 측면은 넓힌 profile_region 을 쓴다 (예전 정면 전용 마스크는 지웠다).

    @staticmethod
    def to_input_shape(raw, face_input):
        """모델 출력(PIL 또는 배열)을 받은 이미지와 같은 크기의 HxWx3 uint8 로 맞춘다."""
        from simulator import compose
        arr = np.asarray(raw.convert("RGB") if hasattr(raw, "convert") else raw)
        if arr.ndim == 3 and arr.shape[2] == 4:
            arr = arr[..., :3]
        arr = np.ascontiguousarray(arr, dtype=np.uint8)
        shape = np.asarray(face_input["image"]).shape
        if arr.shape != shape:
            arr = compose.resize_image(arr, shape[:2])
        return arr


# ---------------------------------------------------------------- 측정 기록 파일
MEASUREMENTS_FILE = "measurements.json"
DEFAULT_MEASUREMENTS_PATH = paths.SIM_DIR / MEASUREMENTS_FILE
FORMAT_VERSION = 1
# 판정: 한도 안 = 이 Mac 에서 돌림 / 넘음 = 이 Mac 에서 안 돌림 / 판정 못 함 (오류 등)
RUNS_LOCALLY = "runs_locally"
NOT_RUN_LOCALLY = "not_run_locally"
UNDECIDED = "undecided"
# 넘은 한도 이름
EXCEEDED_SLOW = "slow"
EXCEEDED_SWAP = "swap"
EXCEEDED_WORKER_EXIT = "worker_exit"   # 작업 중 worker 가 죽음 (보통 메모리 부족)


class MeasureError(ValueError):
    """측정을 시작할 수 없다 (방법 A, 셀 없음, 조율 얼굴 없음, 측면 얼굴 입력 없음 등)."""


# 측정 장면 순서: 정면 먼저, 그다음 측면 (같은 worker 세션)
FRONT = "front"
PROFILE = "profile"
VIEWS = (FRONT, PROFILE)
# 장면마다 적는 칸 (record["views"][장면])
MEASURE_VIEW_FIELDS = ("status", "reason", "detail", "message", "gen_seconds", "wall_seconds", "peak_rss_mb",
                       "gpu_mem_peak_mb", "peak_memory_mb", "swap_before_mb", "swap_max_mb", "swap_after_mb",
                       "swap_growth_mb", "notes")
# 두 장면을 합친 칸 (record["totals"])
MEASURE_TOTAL_FIELDS = ("gen_seconds", "slowest_view", "slowest_view_seconds", "peak_rss_mb", "gpu_mem_peak_mb",
                        "peak_memory_mb", "swap_growth_mb")
# 옛 기록과 새 기록이 모두 가지는 칸
MEASURE_COMMON_FIELDS = ("id", "method", "status", "verdict", "run_locally")


def _atomic_write_text(path, text):
    """임시 파일에 먼저 쓰고 os.replace 로 바꾼다 (중간에 멈춰도 파일이 깨지지 않게)."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + "-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def empty_measurements():
    return {"format_version": FORMAT_VERSION, "measurements": []}


def validate_measurement(rec, i=0, file=MEASUREMENTS_FILE):
    """측정 기록 하나를 검사한다. 틀리면 config.ConfigError.

    두 모양을 받는다:
    - 옛 모양 (v1, 장면 하나): "views" 칸이 없다. 이미 저장된 기록이 그대로 유효하다.
    - 새 모양 (v2, 두 장면): "views" = {"front": {...}, "profile": {...}} (칸: MEASURE_VIEW_FIELDS)
      와 "totals" (칸: MEASURE_TOTAL_FIELDS).
    """
    p = "measurements[%d]" % i
    _need(isinstance(rec, dict), p, "must be an object", file)
    for k in MEASURE_COMMON_FIELDS:
        _need(k in rec, "%s.%s" % (p, k), "is missing", file)
    if "views" not in rec:
        return rec   # 옛 한 장면 기록
    views = rec["views"]
    _need(isinstance(views, dict) and set(views) == set(VIEWS), p + ".views",
          "must have exactly %s" % list(VIEWS), file)
    for v in VIEWS:
        _need(isinstance(views[v], dict), "%s.views.%s" % (p, v), "must be an object", file)
        for k in MEASURE_VIEW_FIELDS:
            _need(k in views[v], "%s.views.%s.%s" % (p, v, k), "is missing", file)
    totals = rec.get("totals")
    _need(isinstance(totals, dict), p + ".totals", "must be an object", file)
    for k in MEASURE_TOTAL_FIELDS:
        _need(k in totals, "%s.totals.%s" % (p, k), "is missing", file)
    return rec


def load_measurements(path=None):
    p = Path(path) if path is not None else DEFAULT_MEASUREMENTS_PATH
    if not p.is_file():
        return empty_measurements()
    doc = json.loads(p.read_text(encoding="utf-8"))
    if not (isinstance(doc, dict) and isinstance(doc.get("measurements"), list)):
        raise config.ConfigError(p.name, "measurements", "must be a list")
    for i, rec in enumerate(doc["measurements"]):
        validate_measurement(rec, i, p.name)
    return doc


def append_measurement(record, path=None):
    """측정 기록 하나를 파일 끝에 더한다 (안전한 쓰기). -> 파일 경로."""
    p = Path(path) if path is not None else DEFAULT_MEASUREMENTS_PATH
    doc = load_measurements(p)
    doc["measurements"].append(record)
    _atomic_write_text(p, json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    return p


_RUN_LOCALLY_RE = re.compile(r'("run_locally"\s*:\s*)(null|true|false)')


def set_run_locally(methods_path, method_id, value):
    """methods.json 의 한 방법의 run_locally 만 바꾼다. 파일 모양(줄바꿈, 들여쓰기)은 그대로 둔다.

    run_locally 값 글자만 바꾸고, 다시 읽어서 그 값 하나만 달라졌는지와 config.validate_methods 를 확인한 뒤
    안전하게 쓴다. -> 새 methods dict.
    """
    if value not in (True, False, None):
        raise ValueError("run_locally must be true, false or null")
    p = Path(methods_path)
    text = p.read_text(encoding="utf-8")
    doc = json.loads(text)
    ids = list(doc["methods"].keys())
    if method_id not in ids:
        raise MeasureError("unknown method id %r in %s" % (method_id, p))
    matches = list(_RUN_LOCALLY_RE.finditer(text))
    if len(matches) != len(ids):
        raise MeasureError("%s: expected one run_locally per method (%d), found %d"
                           % (p.name, len(ids), len(matches)))
    # JSON 은 순서를 지키므로 i 번째 run_locally = i 번째 방법
    m = matches[ids.index(method_id)]
    literal = "null" if value is None else ("true" if value else "false")
    new_text = text[:m.start(2)] + literal + text[m.end(2):]
    new_doc = json.loads(new_text)
    expected = json.loads(text)
    expected["methods"][method_id]["run_locally"] = value
    if new_doc != expected:
        raise MeasureError("%s: editing run_locally of %s would change other fields" % (p.name, method_id))
    vcs = None
    vc_path = p.parent / config.CONFIG_FILES["visible_changes"]
    if vc_path.is_file():
        vcs = config.load_visible_changes(vc_path)
    methods = config.validate_methods(new_doc, vcs, file=p.name)
    _atomic_write_text(p, new_text)
    return methods


# ---------------------------------------------------------------- swap 기록기
class SwapSampler:
    """측정하는 동안 swap 사용량을 interval 초마다 읽어 최댓값을 기억한다 (F0 h_sampler 의 생각)."""

    def __init__(self, reader, interval_s=1.0):
        self.reader = reader
        self.interval_s = float(interval_s)
        self.before = None
        self.max = None
        self.after = None
        self.samples = 0
        self._stop = threading.Event()
        self._thread = None
        self._lock = threading.Lock()
        self._seg = None   # 지금 재는 구간(장면 하나) {"before", "max"}

    def _read(self):
        try:
            v = float(self.reader())
        except Exception:   # 읽기 실패는 그 샘플만 건너뛴다
            return None
        with self._lock:
            self.samples += 1
            self.max = v if self.max is None else max(self.max, v)
            if self._seg is not None:
                seg = self._seg
                seg["max"] = v if seg["max"] is None else max(seg["max"], v)
        return v

    # 구간(장면 하나) 재기 -----------------------------------------------
    def segment_start(self):
        """장면 하나를 재기 시작한다: 지금 swap 을 읽어 그 장면의 기준값으로 둔다."""
        with self._lock:
            self._seg = {"before": None, "max": None}
        v = self._read()
        with self._lock:
            self._seg["before"] = v

    def segment_stop(self):
        """장면 하나 재기를 끝낸다. -> {"swap_before_mb", "swap_max_mb", "swap_after_mb", "swap_growth_mb"}.

        장면의 swap 증가 = 그 장면 동안의 최대 swap - 그 장면 시작 때 swap (읽지 못했으면 None).
        """
        after = self._read()
        with self._lock:
            seg, self._seg = self._seg or {"before": None, "max": None}, None
        before, mx = seg["before"], seg["max"]
        growth = None if before is None or mx is None else max(0.0, mx - before)
        return {"swap_before_mb": before, "swap_max_mb": mx, "swap_after_mb": after, "swap_growth_mb": growth}

    def start(self):
        self.before = self._read()      # 기준값 (실행 전)
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop.wait(self.interval_s):
            self._read()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        self.after = self._read()       # 마지막 값 (실행 뒤)

    def growth_mb(self):
        """실행 중 최대 swap - 실행 전 swap (MB). 읽지 못했으면 None."""
        if self.before is None or self.max is None:
            return None
        return max(0.0, self.max - self.before)


# ---------------------------------------------------------------- 판정
def judge(seconds, swap_growth_mb, limits, worker_died=False, timed_out=False):
    """한도와 비교한다 -> (넘은 한도 목록, run_locally 값 True/False).

    seconds > slow_s 또는 swap 증가 > swap_growth_mb 또는 worker 가 죽음/시간 초과 -> False.
    """
    exceeded = []
    if timed_out or (seconds is not None and seconds > float(limits["slow_s"])):
        exceeded.append(EXCEEDED_SLOW)
    if swap_growth_mb is not None and swap_growth_mb > float(limits["swap_growth_mb"]):
        exceeded.append(EXCEEDED_SWAP)
    if worker_died:
        exceeded.append(EXCEEDED_WORKER_EXIT)
    return exceeded, not exceeded


def _peak(*values):
    vals = [float(v) for v in values if v is not None]
    return max(vals) if vals else None


def _pick_cell(cells_list, method_id, visible_change_id):
    """측정에 쓸 셀 (현재 버전): 보이는 변화를 주면 그 셀, 아니면 이 방법의 첫 셀."""
    from simulator import cells as cells_mod
    cur = cells_mod.current_cells(cells_list)
    for c in cur.values():
        if c["method"] == method_id and (visible_change_id is None or c["visible_change"] == visible_change_id):
            return c
    return None


def lora_option_for(entry, cell, method_id):
    """LoRA 방법이면 셀의 worker lora 옵션 {folder, file, strength, visible_change}, 보통 방법이면 None.

    셀이 없거나 lora_checkpoint / lora_strength 가 null 이면 MeasureError (무엇이 비었는지 이름을 댄다)."""
    from simulator import cells as cells_mod
    if not config.is_lora_method(entry):
        return None
    if cell is None:
        raise MeasureError("method %s uses an edit LoRA but has no cell to take the LoRA checkpoint and strength "
                           "from" % method_id)
    missing = [k for k in cells_mod.LORA_FIELDS if cell.get(k) is None]
    if missing:
        raise MeasureError("cell %s has no LoRA %s yet (null); set the cell's LoRA checkpoint and strength before "
                           "measuring %s" % (cell["cell"], " and ".join(missing), method_id))
    ck = cell["lora_checkpoint"]
    return {"folder": ck["folder"], "file": ck["file"], "strength": cell["lora_strength"],
            "visible_change": cell["visible_change"]}


def slowest_view(views):
    """장면별 기록 {장면: {"gen_seconds", ...}} 에서 가장 느린 장면 -> (장면, 초). 잰 장면이 없으면 (None, None)."""
    best = (None, None)
    for v in VIEWS:
        sec = (views.get(v) or {}).get("gen_seconds")
        if sec is not None and (best[1] is None or float(sec) > best[1]):
            best = (v, float(sec))
    return best


def tuning_face_inputs(settings, root=None, registry_doc=None, registry_path=None):
    """설정의 조율 얼굴(tuning_face) 과 그 두 장면 얼굴 입력을 찾는다. -> (얼굴 id, {"front": .., "profile": ..}).

    조율 얼굴이 설정에 없거나, 등록부에 승인된 평가용 얼굴로 없거나, 장면의 얼굴 입력이 없거나,
    얼굴 입력이 등록부 해시와 다른 그림에서 만들어졌으면 MeasureError
    (무엇이 없는지 이름을 댄다). 얼굴 id 는 코드에 적지 않고 설정에서 읽는다.
    """
    from simulator import face_input, registry
    face_id = settings.get("tuning_face")
    if not face_id:
        raise MeasureError("simulator_config.json has no tuning_face; re-copy the template")
    # 등록부: 이미 검사된 것(faces 가 {id: 항목}, 러너와 같은 모양)이면 그대로, 파일 모양(faces 목록)이면 검사한다.
    # 옛 형식이면 여기서 분명한 오류가 난다.
    if registry_doc is None:
        reg = registry.load_registry(registry_path)
    elif isinstance(registry_doc.get("faces"), dict):
        reg = registry_doc
    else:
        reg = registry.validate_registry(registry_doc)
    entry = next((f for f in registry.approved_rated_faces(reg) if f["id"] == face_id), None)
    if entry is None:
        raise MeasureError("tuning face %r (simulator_config.json tuning_face) is not an approved rated face in the "
                           "face registry" % (face_id,))
    inputs = {}
    for view in VIEWS:
        if not face_input.face_input_exists(face_id, root, view=view):
            raise MeasureError("tuning face %s has no %s face input (%s); run intake first"
                               % (face_id, view, paths.face_input_dir(face_id, view, root)))
        # 얼굴 입력이 등록부의 지금 그림(해시)에서 만들어졌는지 본다: 다르면 옛 얼굴의 랜드마크다 (이야기 30)
        if not face_input.face_input_matches(face_id, view, entry["views"][view]["image_sha256"], root):
            raise MeasureError("face input for %s %s is from a different image; run intake again" % (face_id, view))
        inputs[view] = face_input.load_face_input(face_id, root, view=view)
    return face_id, inputs


def _empty_view():
    """장면 하나의 빈 측정 칸 (아직 안 돌림 = status "not_run")."""
    v = {k: None for k in MEASURE_VIEW_FIELDS}
    v.update(status="not_run", notes={})
    return v


def measure(method_id, *, visible_change_id=None, edit_prompt=None, config_dir=None, measurements_path=None,
            root=None, registry_doc=None, registry_path=None, face_inputs=None, swap_reader=None,
            sample_interval_s=1.0, allow_fake=False, worker_options=None, client_factory=None,
            write_methods=True, log=None):
    """방법 하나를 조율 얼굴의 두 장면(정면 -> 측면)에서 한 번씩 돌리고 숫자를 기록한다. -> 측정 기록 dict.

    - config_dir: 설정 폴더 (methods.json, simulator_config.json 을 여기서 읽고, 판정을 여기 methods.json 에 쓴다).
    - measurements_path: 기록 파일 (기본 sim/measurements.json).
    - root / registry_doc / registry_path: 조율 얼굴을 찾을 데이터 폴더와 등록부 (tuning_face_inputs).
    - face_inputs: {"front": 얼굴 입력, "profile": 얼굴 입력} 를 직접 주면 그것을 쓴다 (테스트). 둘 다 있어야 한다.
    - swap_reader: swap 사용량(MB) 읽기 함수 (기본 worker.read_swap_used_mb). 첫 읽기가 전체 기준값이다.
    - worker_options: WorkerClient 에 넘길 추가 인자 (swap_reader, stderr_path, tmp_root, 시간 제한 ...).
    - client_factory: WorkerClient 대신 쓸 함수 (테스트용). 같은 인자를 받는다.
    - write_methods: False 면 methods.json 을 바꾸지 않는다.

    worker 는 한 번만 시작한다 (모델을 한 번 읽음). 정면이 실패하면 측면은 돌리지 않는다 (status "not_run").

    기록 모양: {"id", "method", "model_folder", "face_id", "visible_change", "cell", "cell_version", "seed",
      "working_size", "steps", "guidance", "quantization", "measured_at",
      "status" ("ok"|"failed"|"not_started"), "reason" (None|"swap_high"|"start_failed"|"error"|"not_supported"|
      "worker_exit"), "detail", "message", "failed_view" (None|"front"|"profile"),
      "prepare_seconds", "wall_seconds",
      "gen_seconds" (= 더 느린 장면의 초, 판정에 쓰는 값), "peak_rss_mb", "gpu_mem_peak_mb", "peak_memory_mb"
      (= 두 장면 중 큰 값), "swap_before_mb", "swap_max_mb", "swap_after_mb",
      "swap_growth_mb" (= 세션 전체 swap 증가, 판정에 쓰는 값),
      "views": {"front": {MEASURE_VIEW_FIELDS}, "profile": {...}},
      "totals": {"gen_seconds" (두 장면 합), "slowest_view", "slowest_view_seconds", "peak_rss_mb",
                 "gpu_mem_peak_mb", "peak_memory_mb", "swap_growth_mb"},
      "limits", "exceeded" [..], "verdict" ("runs_locally"|"not_run_locally"|"undecided"),
      "run_locally" (True|False|None), "methods_updated" (bool), "notes" (= 정면 장면의 notes)}
    """
    from simulator import cells as cells_mod, compose, worker

    say = log or (lambda *_: None)
    vcs = config.load_visible_changes(config.config_path("visible_changes", config_dir))
    methods_path = config.config_path("methods", config_dir)
    methods = config.load_methods(methods_path, vcs)
    settings = config.load_settings(config.config_path("settings", config_dir))
    if method_id not in methods:
        raise MeasureError("unknown method id %r" % method_id)
    entry = methods[method_id]
    if entry["process"] != "worker":
        raise MeasureError("method %s runs in process and has no model to measure" % method_id)
    limits = dict(settings["measure_limits"])

    # 셀과 편집 프롬프트: 이 방법의 셀 (얼어 있지 않아도 된다). 장면마다 그 장면의 프롬프트를 쓴다.
    all_cells = cells_mod.load_cells(cells_mod.cells_path(None, config_dir), vcs, methods)
    cell = _pick_cell(all_cells, method_id, visible_change_id)
    if cell is None and (visible_change_id is None or edit_prompt is None):
        raise MeasureError("no cell for method %s%s" % (method_id, "" if visible_change_id is None
                                                         else " and visible change %s" % visible_change_id))
    vc_id = visible_change_id or cell["visible_change"]
    if vc_id not in vcs:
        raise MeasureError("unknown visible change %r" % vc_id)
    # 편집 LoRA 방법: 고른 셀의 체크포인트와 강도로 잰다. 아직 null 이면 재지 않는다 (어떤 LoRA 인지 모른다)
    lora = lora_option_for(entry, cell, method_id)
    prompts = {}
    for view in VIEWS:
        if edit_prompt is not None:
            prompts[view] = edit_prompt
        else:
            # 측면 프롬프트가 아직 없으면 (초안 전) 정면 프롬프트로 잰다: 시간과 메모리는 프롬프트와 거의 무관하다
            prompts[view] = cells_mod.prompt_for(cell, view) or cell["edit_prompt"]
    seed = settings["base_seed"] if entry["seeded"] else None

    # 두 장면의 얼굴 입력: 직접 받았거나, 설정의 조율 얼굴에서 읽는다
    if face_inputs is not None:
        missing = [v for v in VIEWS if face_inputs.get(v) is None]
        if missing:
            raise MeasureError("measure needs both face inputs; missing %s" % ", ".join(missing))
        fis = {v: face_inputs[v] for v in VIEWS}
        face_id = fis[FRONT].get("face_id")
    else:
        face_id, fis = tuning_face_inputs(settings, root, registry_doc, registry_path)

    # 얼굴 입력 -> 작업 크기 (러너와 같은 방법: 이미지와 랜드마크를 함께 바꾼다). 장면 이름도 같이 넘긴다.
    ws = int(entry["working_size"])
    works = {}
    for view in VIEWS:
        original = np.asarray(fis[view]["image"], dtype=np.uint8)
        lm = np.asarray(fis[view]["landmarks"], dtype=np.float64)
        h, w = original.shape[:2]
        works[view] = {"image": compose.to_working(original, ws), "landmarks": lm * np.array([ws / w, ws / h]),
                       "view": view}

    record = {
        "id": uuid.uuid4().hex[:16], "method": method_id, "model_folder": entry.get("model_folder"),
        "face_id": face_id, "visible_change": vc_id,
        "cell": cell["cell"] if cell else None, "cell_version": cell["version"] if cell else None,
        "seed": seed, "working_size": ws, "steps": entry.get("steps"), "guidance": entry.get("guidance"),
        "quantization": entry.get("quantization"),
        "measured_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": None, "reason": None, "detail": None, "message": None, "failed_view": None,
        "prepare_seconds": None, "gen_seconds": None, "wall_seconds": None,
        "peak_rss_mb": None, "gpu_mem_peak_mb": None, "peak_memory_mb": None,
        "swap_before_mb": None, "swap_max_mb": None, "swap_after_mb": None, "swap_growth_mb": None,
        "views": {v: _empty_view() for v in VIEWS}, "totals": {k: None for k in MEASURE_TOTAL_FIELDS},
        "limits": limits, "exceeded": [], "verdict": UNDECIDED, "run_locally": None,
        "methods_updated": False, "notes": {},
    }

    factory = client_factory or worker.WorkerClient
    sampler = SwapSampler(swap_reader or worker.read_swap_used_mb, sample_interval_s)
    opts = dict(worker_options or {})
    if lora is not None:
        opts["lora"] = lora   # worker 를 이 셀의 LoRA 설정으로 시작한다 (보통 방법은 넘기지 않는다)
    client = factory(method_id, settings, config_dir=config_dir, allow_fake=allow_fake, **opts)
    t0 = time.perf_counter()
    sampler.start()
    decided = None   # True / False / None (판정 못 함)
    try:
        try:
            ready = client.start()
        except worker.SwapTooHigh as e:
            # 시작 전 swap 이 이미 높다: 이 방법의 문제가 아니므로 판정하지 않는다
            record.update(status="not_started", reason="swap_high", message=str(e))
            ready = None
        except worker.WorkerStartError as e:
            record.update(status="failed", reason="start_failed", detail=e.reason, message=e.message)
            ready = None
            if getattr(e, "error_key", None):
                # 준비 오류의 strings 키와 값 (예: error.E_LORA_MISSING {file}) 을 정면 notes 에 남긴다
                record["views"][FRONT]["notes"] = {"error_key": e.error_key, "params": dict(e.params or {})}
            if e.reason in ("timeout", worker.WORKER_EXIT):
                # 모델을 읽다가 멈추거나 죽음 (보통 메모리 부족): 이 Mac 에 맞지 않는다
                decided = False
                record["exceeded"] = [EXCEEDED_SLOW if e.reason == "timeout" else EXCEEDED_WORKER_EXIT]
        if ready is not None:
            record["prepare_seconds"] = ready.get("prepare_seconds")
            say("measure %s: model ready in %.1f s" % (method_id, ready.get("prepare_seconds") or 0.0))
            record["status"] = "ok"
            # 같은 worker 세션에서 정면 -> 측면 순서로 한 번씩 돌린다
            for view in VIEWS:
                vr = record["views"][view]
                sampler.segment_start()
                tv = time.perf_counter()
                try:
                    r = client.generate(works[view], vc_id, vcs[vc_id], prompts[view], seed)
                finally:
                    vr.update(sampler.segment_stop())
                    vr["wall_seconds"] = time.perf_counter() - tv
                notes = dict(r.get("notes") or {})
                if lora is not None:
                    # 어떤 LoRA 를 어떤 강도로 썼는지 기록에 남긴다
                    notes.update(lora_folder=lora["folder"], lora_file=lora["file"], lora_strength=lora["strength"])
                vr.update(gen_seconds=r.get("gen_seconds"), peak_rss_mb=r.get("peak_rss_mb"),
                          gpu_mem_peak_mb=r.get("gpu_mem_peak_mb"), notes=notes)
                vr["peak_memory_mb"] = _peak(vr["peak_rss_mb"], vr["gpu_mem_peak_mb"])
                if r["ok"]:
                    vr["status"] = "ok"
                    image = np.asarray(r["image"])
                    if image.shape != works[view]["image"].shape or image.dtype != np.uint8:
                        vr.update(status="failed", reason="error", message="wrong image shape %s" % (image.shape,))
                else:
                    vr.update(status="failed", reason=r["reason"], detail=r.get("detail"), message=r.get("message"))
                say("measure %s: %s %s" % (method_id, view, vr["status"]))
                if vr["status"] != "ok":
                    # 한 장면이 실패하면 기록 전체가 실패이고, 남은 장면은 돌리지 않는다
                    record.update(status="failed", reason=vr["reason"], detail=vr["detail"], message=vr["message"],
                                  failed_view=view)
                    break
    finally:
        try:
            client.close()
        finally:
            sampler.stop()
    record["wall_seconds"] = time.perf_counter() - t0

    # 합계: 더 느린 장면의 초, 두 장면 중 큰 메모리, 세션 전체 swap 증가
    views = record["views"]
    slow_view, slow_s = slowest_view(views)
    gen_all = [views[v]["gen_seconds"] for v in VIEWS if views[v]["gen_seconds"] is not None]
    totals = {
        "gen_seconds": sum(float(x) for x in gen_all) if gen_all else None,
        "slowest_view": slow_view, "slowest_view_seconds": slow_s,
        "peak_rss_mb": _peak(*(views[v]["peak_rss_mb"] for v in VIEWS)),
        "gpu_mem_peak_mb": _peak(*(views[v]["gpu_mem_peak_mb"] for v in VIEWS)),
        "peak_memory_mb": _peak(*(views[v]["peak_memory_mb"] for v in VIEWS)),
        "swap_growth_mb": sampler.growth_mb(),
    }
    record["totals"] = totals
    record.update(gen_seconds=slow_s, peak_rss_mb=totals["peak_rss_mb"], gpu_mem_peak_mb=totals["gpu_mem_peak_mb"],
                  peak_memory_mb=totals["peak_memory_mb"], swap_before_mb=sampler.before, swap_max_mb=sampler.max,
                  swap_after_mb=sampler.after, swap_growth_mb=totals["swap_growth_mb"],
                  notes=views[FRONT]["notes"] or {})

    # 판정: 더 느린 장면의 초 vs slow_s, 두 장면 합친 swap 증가 vs swap_growth_mb
    if record["status"] == "ok" or (record["status"] == "failed" and record["reason"] == worker.WORKER_EXIT):
        died = record["reason"] == worker.WORKER_EXIT and record["detail"] != "timeout"
        timed_out = record["reason"] == worker.WORKER_EXIT and record["detail"] == "timeout"
        exceeded, ok = judge(record["gen_seconds"], record["swap_growth_mb"], limits, died, timed_out)
        record["exceeded"], decided = exceeded, ok
    elif record["status"] != "not_started" and record["swap_growth_mb"] is not None \
            and record["swap_growth_mb"] > float(limits["swap_growth_mb"]):
        # 오류였어도 swap 이 한도를 넘었으면 맞지 않는다고 본다
        record["exceeded"], decided = sorted(set(record["exceeded"]) | {EXCEEDED_SWAP}), False
    record["run_locally"] = decided
    record["verdict"] = UNDECIDED if decided is None else (RUNS_LOCALLY if decided else NOT_RUN_LOCALLY)

    if decided is not None and write_methods:
        set_run_locally(methods_path, method_id, decided)
        record["methods_updated"] = True
    append_measurement(record, measurements_path)
    say("measure %s: %s %s" % (method_id, record["status"], record["verdict"]))
    return record


def main(argv=None):
    """주인용: python -m simulator.measure <방법 id> [--visible-change P-03] [--no-write-methods]  (cwd = sim/)"""
    import argparse
    ap = argparse.ArgumentParser(description="Measure one AI method on the tuning face (front and profile).")
    ap.add_argument("method_id")
    ap.add_argument("--visible-change", default=None)
    ap.add_argument("--no-write-methods", action="store_true")
    args = ap.parse_args(argv)
    rec = measure(args.method_id, visible_change_id=args.visible_change, write_methods=not args.no_write_methods,
                  log=print)
    keys = ("status", "reason", "message", "prepare_seconds", "gen_seconds", "peak_memory_mb", "swap_growth_mb",
            "exceeded", "verdict")
    print(json.dumps({k: rec[k] for k in keys}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

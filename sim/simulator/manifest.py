"""예시 그림 기록(manifest): 만든 예시 그림 하나마다 기록 하나.

파일: <데이터 루트>/manifest.json (git 이 무시하는 폴더). 모양:
    {"format_version": 1, "records": [기록, ...]}

기록 하나의 필드 (RECORD_FIELDS):
- id: 무작위 16진수 (secrets.token_hex). 방법, 셀 버전, 시드를 담지 않는다 (가려진 평가용).
- face_id, visible_change, method, cell ("P-03.A" 같은 셀 이름), cell_version, edit_prompt, seed
- kind: "rated" | "practice"
- status: "ok" | "failed"
- reason: None (ok) | "drift" | "error" | "not_supported"
- detail: 실패의 짧은 코드 (None | "exception" | "worker_exit" | "timeout" | "not_running" | "swap_high"
          | "worker_start" | "prepare_failed" | "composite"), message: 실패 설명 (영어, 짧게)
- attempts: generate 를 부른 횟수 (1 또는 2)
- change_inside_mean, drift_outside_mean: 드리프트 숫자 (0..255 단위, 검사 전 실패면 None)
- gen_seconds: 마지막 시도의 생성 시간 (초)
- peak_rss_mb, gpu_mem_peak_mb: 잰 경우에만 숫자, 아니면 None
- created_at: 기록 시각 (UTC ISO 8601)
- files: {"illustration", "original", "overlay"}: 데이터 루트 기준 상대 경로 (실패면 모두 None)
- notes: 방법이 남긴 메모 (추적용)

쓰기는 항상 임시 파일 + os.replace (중간에 멈춰도 파일이 깨지지 않는다).
"""
import datetime
import json
import os
import secrets
import tempfile
from pathlib import Path

from simulator import paths

FORMAT_VERSION = 1
KINDS = ("rated", "practice")
STATUSES = ("ok", "failed")
OK = "ok"
FAILED = "failed"
FILE_KINDS = ("illustration", "original", "overlay")
RECORD_FIELDS = ("id", "face_id", "visible_change", "method", "cell", "cell_version", "edit_prompt", "seed",
                 "kind", "status", "reason", "detail", "message", "attempts",
                 "change_inside_mean", "drift_outside_mean", "gen_seconds", "peak_rss_mb", "gpu_mem_peak_mb",
                 "created_at", "files", "notes")
ID_BYTES = 8   # id = 16 자리 16진수


def empty_doc():
    return {"format_version": FORMAT_VERSION, "records": []}


def load(root=None):
    """기록 파일을 읽는다. 없으면 빈 기록."""
    p = paths.manifest_path(root)
    if not p.is_file():
        return empty_doc()
    doc = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("records"), list):
        raise ValueError("%s: must be an object with a records list" % p)
    return doc


def save(doc, root=None):
    """안전하게 저장한다 (임시 파일 -> os.replace). -> 경로."""
    p = paths.manifest_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".manifest-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return p


def new_id(doc=None):
    """무작위 id. 이미 있는 id 와 겹치지 않게 한다."""
    used = {r["id"] for r in doc["records"]} if doc else set()
    while True:
        i = secrets.token_hex(ID_BYTES)
        if i not in used:
            return i


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _json_safe(v):
    """메모를 JSON 으로 쓸 수 있게 바꾼다 (모르는 값은 글자로)."""
    return json.loads(json.dumps(v, default=str))


def make_record(doc, *, face_id, visible_change, method, cell, cell_version, edit_prompt, seed, kind, status,
                reason=None, detail=None, message=None, attempts=0, change_inside_mean=None,
                drift_outside_mean=None, gen_seconds=None, peak_rss_mb=None, gpu_mem_peak_mb=None,
                files=None, notes=None, record_id=None):
    """모든 필드를 가진 기록 dict 를 만든다 (아직 저장하지 않는다)."""
    if kind not in KINDS:
        raise ValueError("kind must be one of %s" % (KINDS,))
    if status not in STATUSES:
        raise ValueError("status must be one of %s" % (STATUSES,))
    fs = {k: None for k in FILE_KINDS}
    fs.update(files or {})
    return {"id": record_id or new_id(doc), "face_id": face_id, "visible_change": visible_change,
            "method": method, "cell": cell, "cell_version": cell_version, "edit_prompt": edit_prompt,
            "seed": seed, "kind": kind, "status": status, "reason": reason, "detail": detail,
            "message": message, "attempts": attempts, "change_inside_mean": change_inside_mean,
            "drift_outside_mean": drift_outside_mean, "gen_seconds": gen_seconds,
            "peak_rss_mb": peak_rss_mb, "gpu_mem_peak_mb": gpu_mem_peak_mb, "created_at": now_iso(),
            "files": fs, "notes": _json_safe(notes or {})}


def pair_key(record):
    """얼굴 x 셀 버전 x 종류 짝 하나를 가리키는 열쇠."""
    return (record["face_id"], record["visible_change"], record["method"], record["cell_version"], record["kind"])


def find_pair(doc, face_id, visible_change, method, cell_version, kind):
    """그 짝의 기록 (없으면 None). 러너는 짝 하나에 기록을 하나만 둔다."""
    key = (face_id, visible_change, method, cell_version, kind)
    for r in doc["records"]:
        if pair_key(r) == key:
            return r
    return None


def put(doc, record):
    """기록을 넣는다. 같은 짝의 기록이 있으면 그 자리를 바꾼다. -> 밀려난 옛 기록 (없으면 None)."""
    key = pair_key(record)
    for i, r in enumerate(doc["records"]):
        if pair_key(r) == key:
            doc["records"][i] = record
            return r
    doc["records"].append(record)
    return None


def get(doc, record_id):
    for r in doc["records"]:
        if r["id"] == record_id:
            return r
    return None


def query(doc, **where):
    """필드 값이 모두 같은 기록 목록. 예: query(doc, kind="rated", status="ok")."""
    return [r for r in doc["records"] if all(r.get(k) == v for k, v in where.items())]


def file_path(record, file_kind, root=None):
    """기록의 파일 하나의 절대 경로 (없으면 None)."""
    rel = (record.get("files") or {}).get(file_kind)
    return paths.data_root(root) / rel if rel else None


def relative(path, root=None):
    """데이터 루트 기준 상대 경로 글자 (슬래시)."""
    return Path(path).relative_to(paths.data_root(root)).as_posix()

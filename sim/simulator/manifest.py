"""예시 그림 기록(manifest), 형식 2 (simulator v2): 얼굴 x 셀 버전 x 종류마다 기록 하나, 두 장면을 함께 담는다.

파일: <데이터 루트>/manifest.json (git 이 무시하는 폴더). 모양:
    {"format_version": 2, "records": [기록, ...]}
형식 1 (simulator v1, 장면 하나, kind rated/practice) 파일은 읽지 않고 ManifestFormatError 를 낸다.
주인은 옛 파일을 옆으로 옮기고 다시 돌린다 (COMMANDS.md 0단계).

기록 하나 = 함께 쓰는 필드(RECORD_FIELDS) + 장면별 필드(views):
- id: 무작위 16진수 (secrets.token_hex). 방법, 셀 버전, 시드, 장면을 담지 않는다 (가려진 평가용).
- face_id, visible_change, method, cell ("P-03.A" 같은 셀 이름), cell_version
- kind: "tuning" (조율 얼굴에서 프롬프트 고르기) | "final" (고정된 셀, 모든 평가용 얼굴)
        | "real" (실제 인물 얼굴(role real)의 real-batch 기록, ADR 0017). real 기록은 tuning, final 과 절대 섞이지
        않는다: kind 로 거르는 곳은 모두 그 kind 만 본다 (요약의 통과 기준과 선택된 방법은 final 만 센다).
- status: "ok" | "failed"  (두 장면 모두 ok 일 때만 ok)
- reason: None (ok) | "drift" | "error" | "not_supported"  (실패한 장면의 이유)
- detail: 실패면 "<장면>:<짧은 코드>" (예: "profile:drift", "front:exception", "front:swap_high"), ok 면 None.
          장면 이름이 맨 앞에 와서 어느 장면이 실패했는지 보인다 (failed_view 로 읽는다).
- message: 실패 설명 (영어, 짧게, 장면 이름으로 시작), created_at: 기록 시각 (UTC ISO 8601)
- views: {"front": 장면 기록, "profile": 장면 기록}. 정면만 있는 얼굴(측면이 없는 얼굴, ADR 0017)의 기록은
    {"front": 장면 기록} 하나뿐이다. 이 모양은 그 기록의 얼굴에 측면이 없을 때만 맞다 (make_record 의 face_views,
    check_views). 장면 기록 (VIEW_FIELDS):
    edit_prompt: 그 장면에 쓴 편집 프롬프트 (정확히 그대로), seed: 마지막 시도의 시드 (안 쓰면/안 돌렸으면 None),
    attempts: generate 를 부른 횟수 (0, 1, 2), change_inside_mean, drift_outside_mean: 드리프트 숫자 (0..255),
    gen_seconds: 마지막 시도의 생성 시간 (초) (real 기록은 notes.wall_seconds 에 그 장면 그림 하나의 벽시계 시간도 적는다), peak_rss_mb, gpu_mem_peak_mb: 잰 경우에만 숫자,
    files: {"illustration", "original", "overlay"}: 데이터 루트 기준 상대 경로 (실패면 두 장면 모두 None),
    notes: 방법이 남긴 메모 (추적용)
- archived_face (선택, OPTIONAL_RECORD_FIELDS): 그 기록을 만든 얼굴이 보관(archive)된 경우의 보관 id
    (예: "face-05@2026-11-24"). 없으면 "현재 기록"이다 (ADR 0013).
    같은 얼굴 id 를 새 이미지로 다시 만들면 옛 얼굴로 만든 기록이 같은 id 아래 남는다. archive-face 명령만
    이 필드를 쓰고, 아무도 지우지 않는다. 기록을 고르는 곳(가려진 평가 항목, 조정 결과, 훑기와 batch 의
    "이미 했음" 건너뛰기, 임시 예시, freeze 의 조정 기록 보기)은 is_current / current_records 로
    보관된 얼굴의 기록을 뺀다. 형식 버전은 그대로 2 (필드가 없는 기록도, 있는 기록도 읽는다).

기록 넣기:
- final, real: 얼굴 x 셀 버전마다 하나 (put 이 같은 짝의 옛 기록 자리를 바꾼다).
- tuning: 언제나 새로 더한다 (append, 옛 조율 기록은 그대로 남는다).

쓰기는 항상 임시 파일 + os.replace (중간에 멈춰도 파일이 깨지지 않는다).
"""
import datetime
import json
import os
import secrets
import tempfile
from pathlib import Path

from simulator import paths

FORMAT_VERSION = 2
TUNING = "tuning"
FINAL = "final"
REAL = "real"     # 실제 인물 얼굴의 real-batch 기록 (ADR 0017)
KINDS = (TUNING, FINAL, REAL)
STATUSES = ("ok", "failed")
OK = "ok"
FAILED = "failed"
FRONT = "front"
PROFILE = "profile"
VIEWS = (FRONT, PROFILE)
FILE_KINDS = ("illustration", "original", "overlay")
RECORD_FIELDS = ("id", "face_id", "visible_change", "method", "cell", "cell_version", "kind", "status",
                 "reason", "detail", "message", "created_at", "views")
# 있어도 되고 없어도 되는 필드 (make_record 는 넣지 않는다; archive-face 만 쓴다)
ARCHIVED_FACE = "archived_face"
OPTIONAL_RECORD_FIELDS = (ARCHIVED_FACE,)
VIEW_FIELDS = ("edit_prompt", "seed", "attempts", "change_inside_mean", "drift_outside_mean", "gen_seconds",
               "peak_rss_mb", "gpu_mem_peak_mb", "files", "notes")
ID_BYTES = 8   # id = 16 자리 16진수

# 장면 상태 (view_status 가 기록에서 읽어 낸다; 따로 저장하지 않는다)
VIEW_OK = "ok"
VIEW_FAILED = "failed"
VIEW_NOT_RUN = "not_run"


class ManifestFormatError(ValueError):
    """manifest.json 이 이 코드가 읽는 형식(2)이 아니다."""


def empty_doc():
    return {"format_version": FORMAT_VERSION, "records": []}


def load(root=None):
    """기록 파일을 읽는다. 없으면 빈 기록. 형식 2 가 아니면 ManifestFormatError."""
    p = paths.manifest_path(root)
    if not p.is_file():
        return empty_doc()
    doc = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("records"), list):
        raise ValueError("%s: must be an object with a records list" % p)
    version = doc.get("format_version")
    if version != FORMAT_VERSION:
        # 옛 형식(1: 장면 하나, rated/practice)은 고쳐 읽지 않는다: 주인이 옆으로 옮긴다
        raise ManifestFormatError(
            "%s has format_version %r, but this simulator reads format %d (two views per record, kinds "
            "tuning/final). Move the old file aside (for example rename it to manifest-v1.json) and run "
            "again; see sim/COMMANDS.md step 0." % (p, version, FORMAT_VERSION))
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


def make_view(edit_prompt=None, seed=None, attempts=0, change_inside_mean=None, drift_outside_mean=None,
              gen_seconds=None, peak_rss_mb=None, gpu_mem_peak_mb=None, files=None, notes=None):
    """장면 기록 하나 (VIEW_FIELDS 모두). 빈 칸은 None, 파일은 세 종류 모두 키를 가진다."""
    fs = {k: None for k in FILE_KINDS}
    fs.update(files or {})
    return {"edit_prompt": edit_prompt, "seed": seed, "attempts": attempts,
            "change_inside_mean": change_inside_mean, "drift_outside_mean": drift_outside_mean,
            "gen_seconds": gen_seconds, "peak_rss_mb": peak_rss_mb, "gpu_mem_peak_mb": gpu_mem_peak_mb,
            "files": fs, "notes": _json_safe(notes or {})}


def _face_view_list(face_views):
    """얼굴에 있는 장면 목록을 검사해 (front, profile) 순서 튜플로. 정면은 꼭 있어야 한다."""
    fv = tuple(face_views)
    bad = [v for v in fv if v not in VIEWS]
    if bad:
        raise ValueError("unknown view(s): %s" % ", ".join(sorted(map(str, bad))))
    if FRONT not in fv:
        raise ValueError("a face always has a front view")
    return tuple(v for v in VIEWS if v in fv)


def make_record(doc, *, face_id, visible_change, method, cell, cell_version, kind, status, reason=None,
                detail=None, message=None, views=None, record_id=None, face_views=None):
    """모든 필드를 가진 기록 dict 를 만든다 (아직 저장하지 않는다).

    views: {"front": 장면 기록 또는 make_view 인자 dict, "profile": ...}. 빠진 장면은 빈 장면 기록.
    face_views: 기록의 얼굴에 있는 장면들 (registry.face_views). None 이면 두 장면 (예전 그대로).
        ("front",) 이면 기록의 views 에는 정면 하나만 들어간다 (측면 없는 얼굴). 얼굴에 없는 장면을
        views 에 주면 ValueError.
    """
    if kind not in KINDS:
        raise ValueError("kind must be one of %s" % (KINDS,))
    if status not in STATUSES:
        raise ValueError("status must be one of %s" % (STATUSES,))
    present = VIEWS if face_views is None else _face_view_list(face_views)
    views = views or {}
    unknown_views = set(views) - set(VIEWS)
    if unknown_views:
        raise ValueError("unknown view(s): %s" % ", ".join(sorted(unknown_views)))
    absent = set(views) - set(present)
    if absent:
        # 얼굴에 없는 장면의 기록은 만들지 않는다
        raise ValueError("view(s) %s not on this face (face views: %s)" % (", ".join(sorted(absent)),
                                                                           ", ".join(present)))
    out_views = {}
    for v in present:
        given = dict(views.get(v) or {})
        bad = set(given) - set(VIEW_FIELDS)
        if bad:
            raise TypeError("unknown %s view field(s): %s" % (v, ", ".join(sorted(bad))))
        out_views[v] = make_view(**given)
    return {"id": record_id or new_id(doc), "face_id": face_id, "visible_change": visible_change,
            "method": method, "cell": cell, "cell_version": cell_version, "kind": kind, "status": status,
            "reason": reason, "detail": detail, "message": message, "created_at": now_iso(),
            "views": out_views}


# ---------------- 장면 읽기 도우미 ----------------
def record_views(record):
    """기록에 있는 장면들 (front, profile 순서). 두 장면 기록은 ("front", "profile"), 정면만이면 ("front",)."""
    vs = record.get("views") or {}
    return tuple(v for v in VIEWS if v in vs)


def check_views(record, face_views):
    """기록의 장면 모양이 그 얼굴의 장면과 맞는지 본다. 틀리면 ValueError.

    정면만 있는 views 는 그 기록의 얼굴에 측면이 없을 때만 맞다. 얼굴에 측면이 있으면 기록에도 측면이 있어야 하고,
    얼굴에 없는 장면이 기록에 있으면 안 된다. face_views: registry.face_views(얼굴) 결과.
    """
    want = _face_view_list(face_views)
    have = record_views(record)
    extra = set(record.get("views") or {}) - set(VIEWS)
    if extra or have != want:
        raise ValueError("record %s views %s do not match face %s views %s"
                         % (record.get("id"), sorted(record.get("views") or {}), record.get("face_id"),
                            list(want)))
    return True


def view_record(record, view=FRONT):
    """기록의 장면 기록 하나. 기록에 없는 장면(정면만 있는 얼굴의 측면)이면 KeyError."""
    if view not in VIEWS:
        raise ValueError("unknown view %r; only %s" % (view, list(VIEWS)))
    vs = record["views"]
    if view not in vs:
        raise KeyError("record %s has no %s view (its face has views %s)"
                       % (record.get("id"), view, list(record_views(record))))
    return vs[view]


def failed_view(record):
    """실패한 장면 이름 (detail 맨 앞). ok 이거나 알 수 없으면 None."""
    if record.get("status") != FAILED or not record.get("detail"):
        return None
    head = str(record["detail"]).split(":", 1)[0]
    return head if head in VIEWS else None


def view_status(record, view):
    """장면 하나의 상태: "ok" (만들었고 드리프트 검사 통과), "failed" (이 장면이 실패), "not_run" (부르지 않음).

    기록이 failed 이면 실패한 장면만 "failed" 이고, 그 전에 끝난 장면은 "ok" (파일은 남기지 않았다)."""
    if record.get("status") == FAILED and failed_view(record) == view:
        return VIEW_FAILED
    if view not in record_views(record):
        return VIEW_NOT_RUN   # 얼굴에 없는 장면 (정면만 있는 얼굴의 측면): 돌린 적이 없다
    return VIEW_NOT_RUN if not view_record(record, view)["attempts"] else VIEW_OK


# ---------------- 현재 기록 (보관된 얼굴의 기록 빼기) ----------------
def is_current(record):
    """현재 기록이면 True: archived_face 가 없다 (또는 비어 있다).

    archived_face 가 있으면 옛(보관된) 얼굴로 만든 기록이다. 기록을 고르는 모든 곳이 이 한 규칙을 쓴다.
    """
    return not record.get(ARCHIVED_FACE)


def current_records(doc):
    """기록 파일 dict -> 현재 기록 목록 (파일 순서 그대로, 보관된 얼굴의 기록만 뺀다)."""
    return [r for r in doc["records"] if is_current(r)]


# ---------------- 기록 찾기, 넣기 ----------------
def pair_key(record):
    """얼굴 x 셀 버전 x 종류 짝 하나를 가리키는 열쇠."""
    return (record["face_id"], record["visible_change"], record["method"], record["cell_version"], record["kind"])


def find_pair(doc, face_id, visible_change, method, cell_version, kind=FINAL, current_only=False):
    """그 짝의 기록 (없으면 None). final, real 짝에는 (현재) 기록이 하나뿐이다. tuning 이면 가장 나중 기록.

    current_only=True 면 현재 기록만 본다 (보관된 얼굴의 기록은 없는 것처럼).
    """
    key = (face_id, visible_change, method, cell_version, kind)
    found = None
    for r in (current_records(doc) if current_only else doc["records"]):
        if pair_key(r) == key:
            if kind != TUNING:
                return r
            found = r
    return found


def append(doc, record):
    """기록을 언제나 새로 더한다 (조율 기록: 옛 기록은 그대로)."""
    doc["records"].append(record)
    return record


def put(doc, record):
    """기록을 넣는다. -> 밀려난 옛 기록 (없으면 None).

    final, real: 같은 짝(얼굴 x 셀 버전 x 종류)의 현재 기록이 있으면 그 자리를 바꾼다 (짝 하나에 현재 기록 하나).
           보관된 얼굴의 기록(archived_face)은 절대 바꾸지 않는다: 새 기록은 뒤에 더해지고 옛 기록과
           그 파일은 그대로 남는다.
    tuning: 언제나 더한다 (append 와 같다; 밀려나는 기록 없음).
    """
    if record["kind"] == TUNING:
        append(doc, record)
        return None
    key = pair_key(record)
    for i, r in enumerate(doc["records"]):
        if pair_key(r) == key and is_current(r):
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
    """함께 쓰는 필드 값이 모두 같은 기록 목록. 예: query(doc, kind="final", status="ok")."""
    return [r for r in doc["records"] if all(r.get(k) == v for k, v in where.items())]


# ---------------- 파일 ----------------
def file_path(record, file_kind, root=None, view=FRONT):
    """기록의 한 장면 파일 하나의 절대 경로 (없으면 None; 기록에 없는 장면도 None)."""
    if view in VIEWS and view not in record_views(record):
        return None
    rel = (view_record(record, view).get("files") or {}).get(file_kind)
    return paths.data_root(root) / rel if rel else None


def all_file_paths(record, root=None):
    """기록이 가리키는 모든 파일의 절대 경로 (기록에 있는 장면, 세 종류; 없는 것은 뺀다)."""
    out = []
    for v in record_views(record):
        for k in FILE_KINDS:
            p = file_path(record, k, root, v)
            if p is not None:
                out.append(p)
    return out


def relative(path, root=None):
    """데이터 루트 기준 상대 경로 글자 (슬래시)."""
    return Path(path).relative_to(paths.data_root(root)).as_posix()

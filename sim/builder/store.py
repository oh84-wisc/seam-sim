"""만든 얼굴(built face) 저장소와 후보 파일 (스펙 "Built face storage", ADR 0002, ADR 0010, ADR 0016).

== 폴더 (모두 <데이터 루트>/builder/ 아래, 기본 sim/data/builder/ 라서 git 이 무시한다) ==
  accounts/<계정 키>/built/                  계정당 만든 얼굴 하나
      built_face.json                        id, 시각, 빌드 id, 후보 번호, 장면, 고른 값(picks), 얼굴 특징(traits)
      front.png, profile.png                 고른 후보의 원본 이미지 (띠 없음. 화면에 보낼 때 API 가 라벨을 붙인다)
      build_log.json                         그 빌드의 기록 사본
      face_inputs/<built id>/<view>/         얼굴 입력 (샘플 얼굴과 같은 모양: image.png, landmarks.json, meta.json)
      illustrations/                         예시 그림과 확인 결과 자리 (T5/T6 이 채운다)
  candidates/<빌드 id>/                      아직 고르지 않은 후보 (고르기, 취소, 떠나기, 다음 빌드에 지운다)
      owner.json                             {account_key, build_id, created, candidates: [...요약]}
      <n>-front.png, <n>-profile.png, <n>.json (장면, 해시, 랜드마크, 코드 확인, 판정)

계정 키 = "a-" + sha256(계정 id) 앞 24자리. 파일 이름에 계정 id 원문을 쓰지 않는다.
만든 얼굴 id = "built-" + 16진수 12자리 (계정 키, 빌드 id, 후보 번호, 이미지 해시로 만든다).

== 계정 DB ==
accounts.AccountStore 의 built_faces 표에 가리키기(id, created, updated)만 둔다 (accounts 를 넘겼을 때).

오류는 StoreError(.error_key = strings.json 에 넣을 키, T6 이 응답에 쓴다):
  ReplaceNeedsConfirm  error.E_CONFIRM_REPLACE   이미 만든 얼굴이 있는데 replace=True 가 아니다
  FaceInputRejected    error.E_FACE_INPUT        얼굴 입력 단계가 거절했다 (.view, .reason)
  UnknownCandidate     error.E_NOT_FOUND         그런 후보 파일이 없다
  agent.accounts.UnknownAccount (error.E_LOGIN_REQUIRED)  accounts 를 줬는데 그 계정이 DB 에 없다 (아무것도 쓰지 않는다)
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from agent.accounts import UnknownAccount
from builder import build_log as BL
from builder import picks as P
from simulator import config as sim_config
from simulator import face_input
from simulator import paths as sim_paths

FORMAT_VERSION = 1
BUILDER_FOLDER = "builder"
ACCOUNTS_FOLDER = "accounts"
CANDIDATES_FOLDER = "candidates"
BUILT_FOLDER = "built"
META_FILE = "built_face.json"
LOG_FILE = "build_log.json"
OWNER_FILE = "owner.json"
ILLUSTRATIONS_FOLDER = "illustrations"
VIEWS = face_input.VIEWS

BUILT_ID_RE = re.compile(r"^built-[0-9a-f]{12}$")
# (둘 다 fullmatch 로 검사한다: 끝의 줄바꿈도 거절)
# 빌드 id: build.run_build 의 기본 모양 (예: 20261126-101500-a1b2c3) 과 runner 의 모양. 경로에 안전한 글자만
BUILD_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class StoreError(Exception):
    """저장소 오류. error_key 는 strings.json 의 키."""

    error_key = "error.E_BAD_REQUEST"


class ReplaceNeedsConfirm(StoreError):
    """이미 만든 얼굴이 있다: 바꾸려면 확인(replace=True) 이 필요하다."""

    error_key = "error.E_CONFIRM_REPLACE"


class FaceInputRejected(StoreError):
    """후보 이미지가 얼굴 입력 단계를 통과하지 못했다 (아무것도 쓰지 않았다)."""

    error_key = "error.E_FACE_INPUT"

    def __init__(self, view, reason):
        super().__init__("face input rejected: %s %s" % (view, reason))
        self.view, self.reason = view, reason


class UnknownCandidate(StoreError):
    """그런 빌드나 후보 파일이 없다."""

    error_key = "error.E_NOT_FOUND"


# ---------------- 경로 ----------------
def account_key(account_id):
    """계정 id -> 폴더 이름에 쓰는 키 (id 원문이 파일 이름에 남지 않게)."""
    if not isinstance(account_id, str) or not account_id:
        raise ValueError("account id must be a non-empty string")
    return "a-" + hashlib.sha256(account_id.encode("utf-8")).hexdigest()[:24]


def builder_root(root=None):
    """<데이터 루트>/builder (기본 sim/data/builder, git 무시)."""
    return sim_paths.data_root(root) / BUILDER_FOLDER


def account_dir(account_id, root=None):
    return builder_root(root) / ACCOUNTS_FOLDER / account_key(account_id)


def built_dir(account_id, root=None):
    """그 계정의 만든 얼굴 폴더 (없을 수도 있다)."""
    return account_dir(account_id, root) / BUILT_FOLDER


def candidates_root(root=None):
    return builder_root(root) / CANDIDATES_FOLDER


def _check_build_id(build_id):
    if not isinstance(build_id, str) or not BUILD_ID_RE.fullmatch(build_id):
        raise ValueError("bad build id")
    return build_id


def candidate_dir(build_id, root=None):
    return candidates_root(root) / _check_build_id(build_id)


def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _write_bytes(path, data):
    """임시 파일에 쓰고 바꿔 넣는다 (쓰다 만 파일이 남지 않게)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _write_json(path, obj):
    _write_bytes(path, json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8"))


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---------------- 후보 파일 (고르기 전) ----------------
def _candidate_summary(c):
    """후보 하나의 요약 (이미지 바이트 없음)."""
    return {"candidate": c["candidate"], "scene_id": c["scene_id"],
            "front_sha256": c["front"]["sha256"], "profile_sha256": c["profile"]["sha256"]}


def write_candidates(build_id, account_id, candidates, root=None):
    """run_build 가 돌려준 후보들을 candidates/<빌드 id>/ 에 쓴다. -> 후보 요약 목록.

    이미지는 띠 없는 원본 그대로 (얼굴 입력 단계가 원본을 써야 한다. 라벨은 API 가 보낼 때 붙인다).
    """
    folder = candidate_dir(build_id, root)
    folder.mkdir(parents=True, exist_ok=True)
    summaries = []
    for c in candidates:
        n = int(c["candidate"])
        for view in VIEWS:
            _write_bytes(folder / ("%d-%s.png" % (n, view)), c[view]["png"])
        info = {"candidate": n, "scene_id": c["scene_id"], "label_key": c.get("label_key"),
                "label_applied": bool(c.get("label_applied", False))}
        for view in VIEWS:
            v = c[view]
            info[view] = {k: v.get(k) for k in ("prompt", "attempt", "sha256", "landmarks", "code_check", "verdicts")}
        _write_json(folder / ("%d.json" % n), info)
        summaries.append(_candidate_summary(c))
    # 주인 표시: 계정 키만 (id 원문 없음). 다른 계정은 이 후보를 받을 수 없다
    _write_json(folder / OWNER_FILE, {"format_version": FORMAT_VERSION, "account_key": account_key(account_id),
                                      "build_id": build_id, "created": _now(), "candidates": summaries})
    return summaries


def candidate_owner(build_id, root=None):
    """후보 폴더의 주인 계정 키. 폴더나 owner.json 이 없으면 None."""
    p = candidate_dir(build_id, root) / OWNER_FILE
    try:
        return _read_json(p).get("account_key")
    except (OSError, ValueError):
        return None


def list_candidate_files(build_id, root=None):
    """그 빌드의 후보 폴더 안 파일 경로 목록 (정렬). 폴더가 없으면 []."""
    folder = candidate_dir(build_id, root)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.rglob("*") if p.is_file())


def candidate_image_path(build_id, candidate, view, root=None):
    """후보 이미지 파일 경로 (원본, 띠 없음). 없으면 UnknownCandidate."""
    if view not in VIEWS or isinstance(candidate, bool) or not isinstance(candidate, int):
        raise UnknownCandidate("no such candidate")
    p = candidate_dir(build_id, root) / ("%d-%s.png" % (candidate, view))
    if not p.is_file():
        raise UnknownCandidate("no such candidate")
    return p


def read_candidate(build_id, candidate, root=None):
    """디스크의 후보 하나 -> run_build 후보와 같은 모양 (front/profile 에 png 바이트). 없으면 UnknownCandidate."""
    if isinstance(candidate, bool) or not isinstance(candidate, int):
        raise UnknownCandidate("no such candidate")
    folder = candidate_dir(build_id, root)
    info_p = folder / ("%d.json" % candidate)
    if not info_p.is_file():
        raise UnknownCandidate("no such candidate")
    info = _read_json(info_p)
    out = {"candidate": info["candidate"], "scene_id": info["scene_id"], "label_key": info.get("label_key"),
           "label_applied": bool(info.get("label_applied", False))}
    for view in VIEWS:
        d = dict(info[view])
        d["png"] = candidate_image_path(build_id, candidate, view, root).read_bytes()
        out[view] = d
    return out


def cleanup_candidates(build_id, root=None):
    """그 빌드의 후보 파일을 모두 지운다. 지운 것이 있으면 True."""
    folder = candidate_dir(build_id, root)
    if not folder.exists():
        return False
    shutil.rmtree(folder, ignore_errors=True)
    return not folder.exists()


def cleanup_abandoned(root=None, keep=()):
    """고르지 않고 남은 빌드의 후보 폴더를 지운다 (서버 시작, 다음 빌드 시작 때).

    keep: 아직 지우면 안 되는 빌드 id (돌고 있거나, 결과를 사용자가 보고 있는 빌드). -> 지운 빌드 id 목록.
    """
    base = candidates_root(root)
    if not base.is_dir():
        return []
    keep = set(keep)
    removed = []
    for folder in sorted(base.iterdir()):
        if folder.is_dir() and folder.name not in keep:
            shutil.rmtree(folder, ignore_errors=True)
            removed.append(folder.name)
    return removed


def cleanup_stale_built_folders(root=None):
    """저장 중에 멈춰서 남은 built.tmp-* / built.old-* 폴더를 지운다 (서버 시작 때). -> 지운 폴더 경로 목록."""
    base = builder_root(root) / ACCOUNTS_FOLDER
    if not base.is_dir():
        return []
    removed = []
    for acc in sorted(base.iterdir()):
        if not acc.is_dir():
            continue
        for p in sorted(acc.iterdir()):
            if p.is_dir() and (p.name.startswith("built.tmp-") or p.name.startswith("built.old-")):
                shutil.rmtree(p, ignore_errors=True)
                removed.append(str(p))
    return removed


# ---------------- 만든 얼굴 ----------------
def make_built_face_id(account_id, build_id, candidate):
    """만든 얼굴 id: built-<12자리>. 같은 계정, 빌드, 후보, 이미지면 같은 id."""
    h = hashlib.sha256("|".join([account_key(account_id), str(build_id), str(candidate["candidate"]),
                                 candidate["front"]["sha256"], candidate["profile"]["sha256"]]).encode("utf-8"))
    return "built-" + h.hexdigest()[:12]


def has_built_face(account_id, root=None, accounts=None):
    """그 계정에 만든 얼굴이 있는지 (폴더 또는 DB 가리키기 둘 중 하나라도)."""
    if (built_dir(account_id, root) / META_FILE).is_file():
        return True
    return bool(accounts is not None and accounts.get_built_face(account_id))


def save_built_face(account_id, candidate, picks, build_log, *, detector, face_settings=None, table=None,
                    root=None, accounts=None, replace=False):
    """고른 후보를 그 계정의 만든 얼굴로 저장한다. -> load_built_face 결과.

    candidate: run_build 후보 모양 (front/profile 의 png 바이트, sha256). read_candidate 결과도 된다.
    picks: 그 빌드의 고른 값 (빠진 특징은 기본값으로 채운다).
    build_log: 빌드 기록 dict 또는 그 파일 경로 (build_log.json 으로 사본을 둔다).
    detector: 얼굴 검출기 (정면/측면을 얼굴 입력 단계에 다시 넣는다, ADR 0002).
    accounts: agent.accounts.AccountStore (주면 DB 가리키기를 적는다).
    replace: 이미 만든 얼굴이 있으면 True 일 때만 바꾼다. 아니면 ReplaceNeedsConfirm (아무것도 바꾸지 않는다).
    얼굴 입력 단계가 거절하면 FaceInputRejected (옛 만든 얼굴은 그대로 남는다).
    """
    # 0. 계정이 DB 에 있는지 먼저 본다 (가리키기를 못 적으면 파일만 남으니, 아무것도 쓰기 전에 거절)
    if accounts is not None and not accounts.has_account(account_id):
        raise UnknownAccount(account_id)
    # 1. 확인 먼저: 이미 있으면 replace=True 일 때만
    if has_built_face(account_id, root, accounts) and not replace:
        raise ReplaceNeedsConfirm("a built face already exists; confirm to replace it")
    face_settings = face_settings if face_settings is not None else sim_config.load_settings()
    full = P.normalise(picks, table)
    traits = P.traits_for(full, table)
    log = BL.read_log(build_log) if isinstance(build_log, (str, Path)) else dict(build_log)
    build_id = log.get("build_id")
    built_id = make_built_face_id(account_id, build_id, candidate)

    acc = account_dir(account_id, root)
    acc.mkdir(parents=True, exist_ok=True)
    # 2. 새 폴더를 임시 이름으로 다 만든 다음에 바꿔 넣는다 (중간에 실패해도 옛 얼굴은 그대로)
    tmp = Path(tempfile.mkdtemp(dir=str(acc), prefix="built.tmp-"))
    try:
        for view in VIEWS:
            png = candidate[view]["png"]
            _write_bytes(tmp / ("%s.png" % view), png)
            # 얼굴 입력 단계 (샘플 얼굴과 같은 검사, 같은 파일 모양)
            res = face_input.make_face_input_from_image(png, built_id, detector, face_settings, root=tmp,
                                                         view=view, source="%s.png" % view)
            if res["status"] != face_input.OK:
                raise FaceInputRejected(view, res["reason"])
        now = _now()
        meta = {"format_version": FORMAT_VERSION, "built_face_id": built_id, "kind": "built",
                "created": now, "updated": now, "build_id": build_id,
                "candidate": candidate["candidate"], "scene_id": candidate.get("scene_id"),
                "picks": full, "traits": traits,
                "images": {view: {"file": "%s.png" % view, "sha256": candidate[view]["sha256"]} for view in VIEWS},
                "label_key": candidate.get("label_key") or "label.original", "label_applied": False}
        _write_json(tmp / LOG_FILE, log)
        (tmp / ILLUSTRATIONS_FOLDER).mkdir(exist_ok=True)
        _write_json(tmp / META_FILE, meta)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    # 3. 바꿔 넣기 직전에 계정을 한 번 더 본다 (그 사이에 지워졌으면 새 폴더를 버린다)
    if accounts is not None and not accounts.has_account(account_id):
        shutil.rmtree(tmp, ignore_errors=True)
        raise UnknownAccount(account_id)
    # 3. 바꿔 넣기: 옛 폴더를 옆으로 옮기고, 새 폴더를 제 이름으로, 옛 폴더는 통째로 지운다
    target = built_dir(account_id, root)
    old = None
    if target.exists():
        old = acc / ("built.old-" + secrets.token_hex(4))
        os.replace(target, old)
    os.replace(tmp, target)
    if old is not None:
        shutil.rmtree(old, ignore_errors=True)
    # 4. DB 가리키기
    if accounts is not None:
        accounts.set_built_face(account_id, built_id)
    return load_built_face(account_id, root)


def load_built_face(account_id, root=None, accounts=None):
    """그 계정의 만든 얼굴. 없으면 None.

    accounts 를 주면 DB 가리키기도 맞아야 한다 (가리키기가 없거나 다른 id 면 None).
    -> {"built_face_id", "kind": "built", "created", "updated", "build_id", "candidate", "scene_id",
        "picks", "traits", "dir", "face_input_root", "images": {view: 경로}, "build_log_path",
        "illustrations_dir", "pointer": DB 가리키기 dict 또는 None}
    """
    folder = built_dir(account_id, root)
    meta_p = folder / META_FILE
    if not meta_p.is_file():
        return None
    try:
        meta = _read_json(meta_p)
    except (OSError, ValueError):
        return None
    if not BUILT_ID_RE.fullmatch(str(meta.get("built_face_id"))):
        return None
    pointer = None
    if accounts is not None:
        pointer = accounts.get_built_face(account_id)
        if not pointer or pointer.get("built_face_id") != meta["built_face_id"]:
            return None
    return {"built_face_id": meta["built_face_id"], "kind": "built", "created": meta.get("created"),
            "updated": meta.get("updated"), "build_id": meta.get("build_id"), "candidate": meta.get("candidate"),
            "scene_id": meta.get("scene_id"), "picks": meta.get("picks"), "traits": meta.get("traits"),
            "label_key": meta.get("label_key"), "dir": str(folder), "face_input_root": str(folder),
            "images": {view: str(folder / ("%s.png" % view)) for view in VIEWS},
            "build_log_path": str(folder / LOG_FILE),
            "illustrations_dir": str(folder / ILLUSTRATIONS_FOLDER), "pointer": pointer}


def load_built_face_input(account_id, view=face_input.FRONT, root=None):
    """만든 얼굴의 얼굴 입력 (장면 하나). face_input.load_face_input 과 같은 모양. 없으면 FileNotFoundError."""
    bf = load_built_face(account_id, root)
    if bf is None:
        raise FileNotFoundError("no built face")
    return face_input.load_face_input(bf["built_face_id"], root=bf["face_input_root"], view=view)


def delete_built_face(account_id, root=None, accounts=None):
    """만든 얼굴의 파일 전부(이미지, 얼굴 입력, 기록, 예시 그림)와 DB 가리키기를 지운다. 지운 것이 있으면 True."""
    acc = account_dir(account_id, root)
    had = acc.exists()
    if had:
        shutil.rmtree(acc, ignore_errors=True)
    cleared = bool(accounts.clear_built_face(account_id)) if accounts is not None else False
    return had or cleared

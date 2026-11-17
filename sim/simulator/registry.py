"""얼굴 등록부(sim/face_registry.json)를 읽고 검사한다.

등록부는 글자만 담는다. 샘플 얼굴 이미지는 git에 올리지 않는 얼굴 폴더에만 있다.
- 샘플 얼굴은 ChatGPT로 만든 가상의 성인 얼굴이다 (실제 사람 아님).
- 얼굴 특징(face trait)은 템플릿의 계획 값으로 시작하고 confirmed:false 이다.
  주인이 이미지를 보고 확인해야 confirmed:true 가 된다.
- status 가 approved 인 얼굴만 쓸 수 있다. practice 역할의 승인된 얼굴은 최대 한 개.

validate_registry 는 이미 읽은 dict를 받으므로 테스트는 파일 없이 검사할 수 있다.
오류는 config.ConfigError ("face_registry.json: <필드>: <문제>") 로 알린다.
"""
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from simulator import paths
from simulator.config import TRAIT_VALUES, ConfigError

REGISTRY_FILE = "face_registry.json"
DEFAULT_REGISTRY_PATH = paths.SIM_DIR / REGISTRY_FILE
ROLES = ("rated", "practice")
STATUSES = (None, "approved", "rejected")
OWNER_CHECKS = ("adult_looking", "not_real_person")
FACE_FIELDS = ("id", "file", "role", "source", "generated_on", "face_prompt", "follow_ups",
               "image_sha256", "owner_checks", "status", "note", "traits")
# 글자 하나의 최대 길이: 이미지 바이트(base64)가 섞여 들어오는 것을 막는다
MAX_TEXT_LEN = 4000
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_BASE64_RUN = re.compile(r"[A-Za-z0-9+/=]{200,}")


def _need(cond, field, problem, file=REGISTRY_FILE):
    if not cond:
        raise ConfigError(file, field, problem)


def _check_text(v, field, file, allow_empty=False):
    """글자 값 검사: 문자열이어야 하고, 너무 길거나 이미지 데이터처럼 보이면 거절."""
    _need(isinstance(v, str), field, "must be a string", file)
    if not allow_empty:
        _need(v.strip() != "", field, "must be a non-empty string", file)
    _need(len(v) <= MAX_TEXT_LEN, field, "text longer than %d characters (images are never stored here)" % MAX_TEXT_LEN, file)
    _need("data:image" not in v and "base64" not in v.lower() and not _BASE64_RUN.search(v),
          field, "looks like image data; the registry holds text only", file)


def _check_face(e, p, file):
    """얼굴 항목 하나를 검사한다."""
    _need(isinstance(e, dict), p, "must be an object", file)
    for k in FACE_FIELDS:
        _need(k in e, "%s.%s" % (p, k), "missing field", file)
    _check_text(e["id"], p + ".id", file)
    _check_text(e["file"], p + ".file", file)
    # 파일 이름은 얼굴 폴더 안의 이름이어야 한다 (경로 금지)
    _need("/" not in e["file"] and "\\" not in e["file"] and e["file"] not in (".", ".."),
          p + ".file", "must be a plain file name inside the faces folder", file)
    _need(e["role"] in ROLES, p + ".role", "must be one of %s, got %r" % (list(ROLES), e["role"]), file)
    _check_text(e["source"], p + ".source", file)
    g = e["generated_on"]
    _need(g is None or (isinstance(g, str) and _DATE_RE.match(g)), p + ".generated_on",
          "must be null or a date YYYY-MM-DD", file)
    _check_text(e["face_prompt"], p + ".face_prompt", file)
    _need(isinstance(e["follow_ups"], list), p + ".follow_ups", "must be a list of messages", file)
    for i, m in enumerate(e["follow_ups"]):
        _check_text(m, "%s.follow_ups[%d]" % (p, i), file)
    h = e["image_sha256"]
    _need(h is None or (isinstance(h, str) and _SHA_RE.match(h)), p + ".image_sha256",
          "must be null or 64 lowercase hex characters", file)
    oc = e["owner_checks"]
    _need(isinstance(oc, dict), p + ".owner_checks", "must be an object", file)
    for k in OWNER_CHECKS:
        _need(k in oc, "%s.owner_checks.%s" % (p, k), "missing field", file)
        _need(oc[k] is None or isinstance(oc[k], bool), "%s.owner_checks.%s" % (p, k),
              "must be true, false or null", file)
    _need(e["status"] in STATUSES, p + ".status", "must be approved, rejected or null, got %r" % (e["status"],), file)
    _check_text(e["note"], p + ".note", file, allow_empty=True)
    # 승인된 얼굴은 이미지 해시와 주인의 두 확인(성인으로 보임, 실제 사람 아님)이 모두 있어야 한다
    if e["status"] == "approved":
        _need(h is not None, p + ".image_sha256", "an approved face must have its image registered", file)
        for k in OWNER_CHECKS:
            _need(oc[k] is True, "%s.owner_checks.%s" % (p, k), "an approved face must have this check true", file)
    # 다섯 가지 얼굴 특징: 정해진 값만 허용
    tr = e["traits"]
    _need(isinstance(tr, dict), p + ".traits", "must be an object", file)
    _need(set(tr) == set(TRAIT_VALUES), p + ".traits",
          "must have exactly the traits %s, got %s" % (sorted(TRAIT_VALUES), sorted(tr)), file)
    for t, allowed in TRAIT_VALUES.items():
        f = "%s.traits.%s" % (p, t)
        _need(isinstance(tr[t], dict), f, "must be an object {value, confirmed}", file)
        _need(tr[t].get("value") in allowed, f + ".value",
              "unknown trait value %r; allowed: %s" % (tr[t].get("value"), list(allowed)), file)
        _need(isinstance(tr[t].get("confirmed"), bool), f + ".confirmed", "must be true or false", file)


def validate_registry(doc, file=REGISTRY_FILE):
    """등록부 dict를 검사한다.

    -> {"faces_folder": str, "faces": {face id: entry}} (순서는 파일 순서 그대로)
    """
    _need(isinstance(doc, dict), "(file)", "must be a JSON object", file)
    _need("faces_folder" in doc, "faces_folder", "missing field", file)
    _check_text(doc["faces_folder"], "faces_folder", file)
    _need("faces" in doc, "faces", "missing field", file)
    faces = doc["faces"]
    _need(isinstance(faces, list) and faces, "faces", "must be a non-empty list", file)
    out, files, hashes = {}, {}, {}
    approved_practice = []
    for i, e in enumerate(faces):
        p = "faces[%d]" % i
        _check_face(e, p, file)
        # id, 파일 이름, 이미지 해시는 서로 겹치면 안 된다
        _need(e["id"] not in out, p + ".id", "duplicate face id %r" % e["id"], file)
        _need(e["file"] not in files, p + ".file", "file %r already used by %s" % (e["file"], files.get(e["file"])), file)
        if e["image_sha256"] is not None:
            _need(e["image_sha256"] not in hashes, p + ".image_sha256",
                  "same image hash as %s" % hashes.get(e["image_sha256"]), file)
            hashes[e["image_sha256"]] = e["id"]
        files[e["file"]] = e["id"]
        out[e["id"]] = e
        if e["role"] == "practice" and e["status"] == "approved":
            approved_practice.append(e["id"])
    # 연습 얼굴은 승인된 것이 최대 한 개
    _need(len(approved_practice) <= 1, "faces",
          "at most one approved practice face is allowed, got %s" % approved_practice, file)
    return {"faces_folder": doc["faces_folder"], "faces": out}


def _read_json(path):
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ConfigError(path.name, "(file)", "not valid JSON: %s" % e) from e


def load_registry(path=None):
    """파일에서 등록부를 읽고 검사한다. 기본 경로는 sim/face_registry.json."""
    p = Path(path) if path is not None else DEFAULT_REGISTRY_PATH
    return validate_registry(_read_json(p), file=p.name)


def save_registry(doc, path=None):
    """원본 모양의 dict({"faces_folder", "faces": [..]})를 검사한 뒤 안전하게 저장한다.

    임시 파일에 먼저 쓰고 os.replace로 바꾼다 (중간에 멈춰도 파일이 깨지지 않게).
    """
    p = Path(path) if path is not None else DEFAULT_REGISTRY_PATH
    validate_registry(doc, file=p.name)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".registry-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return p


def faces_folder(registry):
    """샘플 얼굴 이미지 폴더 경로. 상대 경로는 저장소 루트 기준이다."""
    f = Path(registry["faces_folder"])
    return f if f.is_absolute() else paths.REPO_ROOT / f


def sha256_of_file(path):
    """파일의 SHA-256 (소문자 16진수 64자). 이미지를 열어 보지 않고 바이트만 읽는다."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def find_by_sha256(registry, sha256):
    """해시가 같은 항목을 상태와 상관없이 찾는다. 없으면 None."""
    for e in registry["faces"].values():
        if e["image_sha256"] is not None and e["image_sha256"] == sha256:
            return e
    return None


def registered_face(registry, sha256):
    """'등록된' 얼굴: 해시가 등록부에 있고 status가 approved 인 항목. 아니면 None (= not_registered)."""
    e = find_by_sha256(registry, sha256)
    if e is None or e["status"] != "approved":
        return None
    return e


def is_registered(registry, sha256):
    return registered_face(registry, sha256) is not None


def approved_rated_faces(registry):
    """평가용(rated)이면서 승인된 얼굴 목록 (파일 순서)."""
    return [e for e in registry["faces"].values() if e["role"] == "rated" and e["status"] == "approved"]


def practice_face(registry):
    """승인된 연습 얼굴 하나. 없으면 None."""
    for e in registry["faces"].values():
        if e["role"] == "practice" and e["status"] == "approved":
            return e
    return None


def get_face(registry, face_id):
    """id로 항목을 찾는다. 없으면 None."""
    return registry["faces"].get(face_id)

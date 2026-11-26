"""얼굴 등록부(sim/face_registry.json)를 읽고 검사한다 (simulator v2: 얼굴마다 정면, 측면은 있을 수도 없을 수도).

등록부는 글자만 담는다. 샘플 얼굴 이미지는 git에 올리지 않는 얼굴 폴더에만 있다.
- 샘플 얼굴은 ChatGPT로 만든 가상의 성인 얼굴이다 (실제 사람 아님).
- 얼굴 하나 = 장면(view) 하나 또는 둘: front(정면, <얼굴>.png) 는 꼭 있고,
  profile(측면 90도, <얼굴>-90.png) 은 없어도 된다 (ADR 0017). face_views(얼굴) 가
  '이 얼굴에 있는 장면'을 (front, profile) 순서로 돌려준다.
  장면마다 파일, 이미지 해시, 얼굴 프롬프트, 후속 메시지, 날짜를 따로 적는다.
  측면이 있으면 어떤 정면 파일에서 만들었는지(made_from)도 적는다.
- 특징(traits), 주인 확인(owner_checks), 상태(status)는 얼굴에 하나씩이다 (장면별이 아니다).
- 얼굴 특징은 템플릿의 계획 값으로 시작하고 confirmed:false 이다.
  주인이 이미지를 보고 확인해야 confirmed:true 가 된다.
- status 가 approved 인 얼굴만 쓸 수 있다. 승인하려면 '있는 장면 모두' 해시가 있어야 한다.
- 역할(role)은 rated(샘플 얼굴, id 는 real-NN 이 아니어야 함)와
  real(실제 인물 사진, 본인 동의, id 는 real-NN) 두 가지다. 연습(practice) 역할은 없어졌다.
  옛 등록부(연습 얼굴이 있거나, 장면 없이 파일 하나인 모양)는 분명한 메시지로 거절한다.
- real 얼굴 규칙 (ADR 0017):
  - 주인 확인은 adult_looking 하나뿐이다 (not_real_person 은 해당 없음, 있으면 거절).
  - 결정 (스펙이 열어 둔 기술적 선택, T2): real 얼굴의 face_prompt 는 빈 글자여도 되고
    follow_ups 는 빈 목록이어도 된다. 이미지가 만든 그림이 아니라 사진이라 프롬프트가 없기 때문이다.
    (값이 있으면 다른 얼굴과 같은 글자 검사를 한다.)
  - real 얼굴은 커밋되는 템플릿(sim/face_registry.json = DEFAULT_REGISTRY_PATH)에 들어갈 수 없다.
    load_registry 와 save_registry 가 그 경로일 때 거절한다. 작업용 등록부
    (<data root>/face_registry.json, git 에 안 올라감)에서만 받는다.
  - approved_rated_faces 는 rated 만 돌려준다 (batch/tune 은 real 얼굴을 보지 않는다).
    real 얼굴은 approved_real_faces 로 따로 꺼낸다.
- 보관(archived) 항목은 예전 그대로 두 장면을 모두 요구한다 (archive-face 는 바뀌지 않았다).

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
from simulator.config import TRAIT_VALUES, VIEWS, ConfigError

REGISTRY_FILE = "face_registry.json"
DEFAULT_REGISTRY_PATH = paths.SIM_DIR / REGISTRY_FILE
ROLES = ("rated", "real")
ROLE_RATED, ROLE_REAL = "rated", "real"
STATUSES = (None, "approved", "rejected")
OWNER_CHECKS = ("adult_looking", "not_real_person")
# real 얼굴의 주인 확인: 성인으로 보임 하나뿐 (실제 사람이므로 not_real_person 은 없다)
REAL_OWNER_CHECKS = ("adult_looking",)
# real 얼굴 id 모양: real-01, real-02 ... (rated 얼굴은 이 모양을 쓰면 안 된다)
_REAL_ID_RE = re.compile(r"^real-\d{2}$")
FRONT, PROFILE = "front", "profile"
# 장면 순서는 늘 정면 먼저, 측면 다음 (config.VIEWS 와 같은 순서)
VIEW_ORDER = (FRONT, PROFILE)
# 얼굴 한 개의 칸 (장면과 상관없는 것들 + views)
FACE_FIELDS = ("id", "role", "source", "views", "owner_checks", "status", "note", "traits")
# 장면 하나의 칸. 측면은 여기에 made_from (만든 정면 파일 이름) 이 더 있다.
VIEW_FIELDS = ("file", "image_sha256", "face_prompt", "follow_ups", "generated_on")
PROFILE_EXTRA_FIELDS = ("made_from",)
# 옛 한 장면 모양에서 얼굴 바로 아래에 있던 칸들 (이게 있고 views 가 없으면 옛 등록부)
OLD_FACE_FIELDS = ("file", "image_sha256", "face_prompt", "follow_ups", "generated_on")
# 파일 이름 규칙 (템플릿): 정면 <얼굴>.png, 측면 <얼굴>-90.png
VIEW_FILE_SUFFIX = {FRONT: ".png", PROFILE: "-90.png"}
# 옛 등록부를 만났을 때 주인에게 알려 줄 문장 (화면 글은 strings.json 의 error.E_OLD_REGISTRY)
OLD_REGISTRY_KEY = "error.E_OLD_REGISTRY"
RECOPY_HINT = ("this is the old registry format; move the old file aside and re-copy the template "
               "sim/face_registry.json (COMMANDS.md step 0)")
# 글자 하나의 최대 길이: 이미지 바이트(base64)가 섞여 들어오는 것을 막는다
MAX_TEXT_LEN = 4000
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_BASE64_RUN = re.compile(r"[A-Za-z0-9+/=]{200,}")
# 보관된 얼굴(archived_faces) 항목 하나의 칸. 정확히 이 다섯 개만 있어야 한다.
ARCHIVED_FIELDS = ("archive_id", "face_id", "archived_on", "folder", "entry")


class OldRegistryError(ConfigError):
    """옛 형식 등록부 (연습 역할, 또는 장면 없는 한 장면 모양). error_key 로 화면 글을 찾을 수 있다."""
    error_key = OLD_REGISTRY_KEY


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


def _check_file_name(v, field, file):
    """파일 이름은 얼굴 폴더 안의 이름이어야 한다 (경로 금지)."""
    _check_text(v, field, file)
    _need("/" not in v and "\\" not in v and v not in (".", ".."),
          field, "must be a plain file name inside the faces folder", file)


def _check_view(v, view, p, file, prompt_may_be_empty=False):
    """장면(front 또는 profile) 하나를 검사한다. p 는 'faces[i].views.<view>'.

    prompt_may_be_empty=True 는 real 얼굴용이다: 사진이라 face_prompt 가 빈 글자일 수 있다.
    """
    _need(isinstance(v, dict), p, "must be an object", file)
    fields = VIEW_FIELDS + (PROFILE_EXTRA_FIELDS if view == PROFILE else ())
    for k in fields:
        _need(k in v, "%s.%s" % (p, k), "missing field", file)
    _check_file_name(v["file"], p + ".file", file)
    h = v["image_sha256"]
    _need(h is None or (isinstance(h, str) and _SHA_RE.match(h)), p + ".image_sha256",
          "must be null or 64 lowercase hex characters", file)
    _check_text(v["face_prompt"], p + ".face_prompt", file, allow_empty=prompt_may_be_empty)
    _need(isinstance(v["follow_ups"], list), p + ".follow_ups", "must be a list of messages", file)
    for i, m in enumerate(v["follow_ups"]):
        _check_text(m, "%s.follow_ups[%d]" % (p, i), file)
    g = v["generated_on"]
    _need(g is None or (isinstance(g, str) and _DATE_RE.match(g)), p + ".generated_on",
          "must be null or a date YYYY-MM-DD", file)
    if view == PROFILE:
        _check_file_name(v["made_from"], p + ".made_from", file)


def _check_face(e, p, file, keep_role_status=False):
    """얼굴 항목 하나를 검사한다.

    keep_role_status=True 는 보관(archived) 항목용이다: 역할(role)과 상태(status)는
    적힌 그대로 두고 값을 검사하지 않는다 (옛 값도 받아들인다). 나머지 규칙은 살아 있는 얼굴과 같다.
    """
    _need(isinstance(e, dict), p, "must be an object", file)
    # 1. 옛 등록부부터 알아본다: 연습 역할, 또는 views 없이 파일 하나인 모양
    #    (보관 항목은 옛 값을 그대로 기록하므로 이 검사를 하지 않는다)
    if not keep_role_status and e.get("role") == "practice":
        raise OldRegistryError(file, p + ".role",
                               "the practice role was removed (tuning uses a rated face); " + RECOPY_HINT)
    if not keep_role_status and "views" not in e and any(k in e for k in OLD_FACE_FIELDS):
        raise OldRegistryError(file, p + ".views",
                               "missing: this face has one image and no front/profile views; " + RECOPY_HINT)
    for k in FACE_FIELDS:
        _need(k in e, "%s.%s" % (p, k), "missing field", file)
    _check_text(e["id"], p + ".id", file)
    if not keep_role_status:
        _need(e["role"] in ROLES, p + ".role", "must be one of %s, got %r" % (list(ROLES), e["role"]), file)
    is_real = e["role"] == ROLE_REAL
    # id 모양: real 얼굴은 real-NN, rated 얼굴은 real-NN 을 쓰면 안 된다
    if is_real:
        _need(bool(_REAL_ID_RE.match(e["id"])), p + ".id",
              "a real face id must look like real-NN (e.g. real-01), got %r" % e["id"], file)
    elif e["role"] == ROLE_RATED:
        _need(not _REAL_ID_RE.match(e["id"]), p + ".id",
              "id %r is reserved for real faces (role real); a rated face needs another id" % e["id"], file)
    _check_text(e["source"], p + ".source", file)
    # 2. 장면: front 는 꼭 있어야 하고, profile 은 있어도 되고 없어도 된다 (ADR 0017).
    #    보관 항목은 예전 규칙 그대로 두 장면 모두 있어야 한다.
    vs = e["views"]
    _need(isinstance(vs, dict), p + ".views", "must be an object {front[, profile]}", file)
    _need(FRONT in vs, "%s.views.%s" % (p, FRONT), "missing view (every face has a front view)", file)
    if keep_role_status:
        _need(PROFILE in vs, "%s.views.%s" % (p, PROFILE),
              "missing view (an archived entry keeps both its front and profile views)", file)
    extra = sorted(set(vs) - set(VIEWS))
    _need(not extra, p + ".views", "unknown view(s) %s; only %s" % (extra, list(VIEWS)), file)
    present = face_views(e)
    for view in present:
        _check_view(vs[view], view, "%s.views.%s" % (p, view), file, prompt_may_be_empty=is_real)
    # 측면이 있으면: 이 얼굴의 정면 파일에서 만든 것이어야 하고, 파일 이름이 정면과 달라야 한다
    if PROFILE in vs:
        _need(vs[PROFILE]["made_from"] == vs[FRONT]["file"], p + ".views.profile.made_from",
              "must name this face's front file %r, got %r" % (vs[FRONT]["file"], vs[PROFILE]["made_from"]), file)
        _need(vs[PROFILE]["file"] != vs[FRONT]["file"], p + ".views.profile.file",
              "the profile file must differ from the front file", file)
    # 3. 주인 확인: rated 는 두 개 (성인으로 보임, 실제 사람 아님), real 은 정확히 adult_looking 하나
    oc = e["owner_checks"]
    _need(isinstance(oc, dict), p + ".owner_checks", "must be an object", file)
    checks = REAL_OWNER_CHECKS if is_real else OWNER_CHECKS
    if is_real:
        extra = sorted(set(oc) - set(REAL_OWNER_CHECKS))
        _need(not extra, p + ".owner_checks",
              "a real face has only the check %s; remove %s" % (list(REAL_OWNER_CHECKS), extra), file)
    for k in checks:
        _need(k in oc, "%s.owner_checks.%s" % (p, k), "missing field", file)
        _need(oc[k] is None or isinstance(oc[k], bool), "%s.owner_checks.%s" % (p, k),
              "must be true, false or null", file)
    if not keep_role_status:
        _need(e["status"] in STATUSES, p + ".status", "must be approved, rejected or null, got %r" % (e["status"],), file)
    _check_text(e["note"], p + ".note", file, allow_empty=True)
    # 4. 승인된 얼굴은 '있는 장면 모두'의 이미지 해시와 주인 확인이 모두 true 여야 한다
    if e["status"] == "approved":
        for view in present:
            _need(vs[view]["image_sha256"] is not None, "%s.views.%s.image_sha256" % (p, view),
                  "an approved face must have every present view registered (front, and profile when it is "
                  "there); run register after saving the %s image" % view, file)
        for k in checks:
            _need(oc[k] is True, "%s.owner_checks.%s" % (p, k), "an approved face must have this check true", file)
    # 5. 다섯 가지 얼굴 특징: 정해진 값만 허용 (얼굴에 하나, 장면과 상관없다)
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


def _check_archive_folder(v, field, file):
    """보관 폴더는 데이터 루트 아래의 상대 경로여야 한다 ('/' 로 시작 금지, '..' 금지)."""
    _check_text(v, field, file)
    parts = re.split(r"[/\\]", v)
    _need(not v.startswith(("/", "\\")) and not re.match(r"^[A-Za-z]:", v), field,
          "must be a relative path under the data root, got %r" % v, file)
    _need(".." not in parts, field, "must not contain '..', got %r" % v, file)


def _check_archived(items, live_hashes, file):
    """top-level archived_faces 목록을 검사한다. -> 검사한 목록 (파일 순서 그대로).

    보관 항목의 파일 이름과 해시는 살아 있는 얼굴끼리의 '겹침 검사'에 들어가지 않는다
    (새 얼굴이 같은 파일 이름 face-05.png 를 다시 쓰기 때문). 다만 보관된 해시가
    살아 있는 장면에 다시 나오면 안 된다 (옛 이미지는 보관 폴더에만 있어야 한다).
    """
    _need(isinstance(items, list), "archived_faces", "must be a list (empty when nothing is archived)", file)
    seen = set()
    for i, a in enumerate(items):
        p = "archived_faces[%d]" % i
        _need(isinstance(a, dict), p, "must be an object", file)
        # 1. 칸은 정확히 다섯 개
        for k in ARCHIVED_FIELDS:
            _need(k in a, "%s.%s" % (p, k), "missing field", file)
        extra = sorted(set(a) - set(ARCHIVED_FIELDS))
        _need(not extra, p, "unknown field(s) %s; only %s" % (extra, list(ARCHIVED_FIELDS)), file)
        # 2. 얼굴 id, 날짜, 보관 id (<얼굴>@<날짜>, 목록 안에서 하나뿐)
        _check_text(a["face_id"], p + ".face_id", file)
        d = a["archived_on"]
        _need(isinstance(d, str) and _DATE_RE.match(d), p + ".archived_on", "must be a date YYYY-MM-DD", file)
        _check_text(a["archive_id"], p + ".archive_id", file)
        want = "%s@%s" % (a["face_id"], d)
        _need(a["archive_id"] == want, p + ".archive_id",
              "must be '<face_id>@<archived_on>' = %r, got %r" % (want, a["archive_id"]), file)
        _need(a["archive_id"] not in seen, p + ".archive_id", "duplicate archive id %r" % a["archive_id"], file)
        seen.add(a["archive_id"])
        # 3. 보관 폴더: 데이터 루트 기준 상대 경로
        _check_archive_folder(a["folder"], p + ".folder", file)
        # 4. 옛 얼굴 항목 사본: 살아 있는 얼굴과 같은 규칙 (역할/상태는 기록된 그대로)
        ep = p + ".entry"
        _check_face(a["entry"], ep, file, keep_role_status=True)
        _need(a["entry"]["id"] == a["face_id"], ep + ".id",
              "must equal face_id %r, got %r" % (a["face_id"], a["entry"]["id"]), file)
        for view in VIEWS:
            h = a["entry"]["views"][view]["image_sha256"]
            _need(h is None or h not in live_hashes, "%s.views.%s.image_sha256" % (ep, view),
                  "archived image hash is used again by live %s" % live_hashes.get(h), file)
    return list(items)


def validate_registry(doc, file=REGISTRY_FILE):
    """등록부 dict를 검사한다.

    -> {"faces_folder": str, "faces": {face id: entry}, "archived_faces": [보관 항목, ...]}
       (순서는 파일 순서 그대로). archived_faces 칸이 없으면 빈 목록으로 읽는다.
    """
    _need(isinstance(doc, dict), "(file)", "must be a JSON object", file)
    _need("faces_folder" in doc, "faces_folder", "missing field", file)
    _check_text(doc["faces_folder"], "faces_folder", file)
    _need("faces" in doc, "faces", "missing field", file)
    faces = doc["faces"]
    _need(isinstance(faces, list) and faces, "faces", "must be a non-empty list", file)
    out, files, hashes = {}, {}, {}
    for i, e in enumerate(faces):
        p = "faces[%d]" % i
        _check_face(e, p, file)
        # id 는 겹치면 안 된다. 파일 이름과 이미지 해시는 모든 얼굴의 모든 장면을 통틀어 겹치면 안 된다
        _need(e["id"] not in out, p + ".id", "duplicate face id %r" % e["id"], file)
        for view in face_views(e):    # 있는 장면만 본다 (정면만 있는 얼굴도 있다)
            v = e["views"][view]
            vp = "%s.views.%s" % (p, view)
            owner = "%s %s" % (e["id"], view)
            _need(v["file"] not in files, vp + ".file", "file %r already used by %s" % (v["file"], files.get(v["file"])), file)
            files[v["file"]] = owner
            if v["image_sha256"] is not None:
                _need(v["image_sha256"] not in hashes, vp + ".image_sha256",
                      "same image hash as %s" % hashes.get(v["image_sha256"]), file)
                hashes[v["image_sha256"]] = owner
        out[e["id"]] = e
    # 보관된 얼굴 목록 (없으면 빈 목록, 형식 버전은 그대로)
    archived = _check_archived(doc.get("archived_faces", []), hashes, file)
    return {"faces_folder": doc["faces_folder"], "faces": out, "archived_faces": archived}


def _read_json(path):
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ConfigError(path.name, "(file)", "not valid JSON: %s" % e) from e


def _is_template_path(p):
    """p 가 커밋되는 템플릿(DEFAULT_REGISTRY_PATH)과 같은 파일인지. 모듈 값을 부를 때마다 읽는다."""
    return Path(p).resolve() == Path(DEFAULT_REGISTRY_PATH).resolve()


def _refuse_real_in_template(doc, p):
    """템플릿 경로라면 real 얼굴(보관 항목 포함)이 하나라도 있으면 ConfigError 로 거절한다.

    실제 인물 얼굴은 git 에 안 올라가는 작업용 등록부에만 있어야 한다 (ADR 0017, 스펙 이야기 4, 5).
    """
    if not _is_template_path(p):
        return
    groups = (("faces", doc.get("faces") or []),
              ("archived_faces", [a.get("entry") for a in (doc.get("archived_faces") or []) if isinstance(a, dict)]))
    for name, items in groups:
        for i, e in enumerate(items):
            if isinstance(e, dict) and e.get("role") == ROLE_REAL:
                field = "%s[%d].role" % (name, i) if name == "faces" else "%s[%d].entry.role" % (name, i)
                raise ConfigError(Path(p).name, field,
                                  "a real face (role real) must never be in the committed template %s; "
                                  "keep it only in the working registry <data root>/%s (git-ignored)"
                                  % (DEFAULT_REGISTRY_PATH, REGISTRY_FILE))


def load_registry(path=None):
    """파일에서 등록부를 읽고 검사한다. 기본 경로는 sim/face_registry.json (템플릿).

    템플릿 경로에서 읽을 때는 real 얼굴이 있으면 거절한다.
    """
    p = Path(path) if path is not None else Path(DEFAULT_REGISTRY_PATH)
    doc = _read_json(p)
    reg = validate_registry(doc, file=p.name)
    _refuse_real_in_template(doc, p)
    return reg


def save_registry(doc, path=None):
    """원본 모양의 dict({"faces_folder", "faces": [..]})를 검사한 뒤 안전하게 저장한다.

    임시 파일에 먼저 쓰고 os.replace로 바꾼다 (중간에 멈춰도 파일이 깨지지 않게).
    """
    p = Path(path) if path is not None else Path(DEFAULT_REGISTRY_PATH)
    validate_registry(doc, file=p.name)
    # 템플릿에는 real 얼굴을 절대 쓰지 않는다 (쓰기 전에 거절해서 파일은 그대로 남는다)
    _refuse_real_in_template(doc, p)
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


# ---------------- 장면 도우미 ----------------
def face_views(face):
    """이 얼굴에 있는 장면들을 (front, profile) 순서로 돌려준다. 예: ('front',) 또는 ('front', 'profile')."""
    vs = face["views"]
    return tuple(v for v in VIEW_ORDER if v in vs)


def view_file_name(face_id, view=FRONT):
    """템플릿의 파일 이름 규칙: front -> '<얼굴>.png', profile -> '<얼굴>-90.png'."""
    if view not in VIEW_FILE_SUFFIX:
        raise ValueError("unknown view %r; only %s" % (view, list(VIEWS)))
    return face_id + VIEW_FILE_SUFFIX[view]


def view_entry(face, view=FRONT):
    """얼굴 항목의 장면 하나 dict ({file, image_sha256, face_prompt, follow_ups, generated_on[, made_from]})."""
    if view not in VIEWS:
        raise ValueError("unknown view %r; only %s" % (view, list(VIEWS)))
    return face["views"][view]


def view_file(face, view=FRONT):
    """얼굴 항목의 장면 하나의 파일 이름 (얼굴 폴더 안의 이름)."""
    return view_entry(face, view)["file"]


def find_view_by_sha256(registry, sha256):
    """해시가 같은 장면을 상태와 상관없이 찾는다. -> (얼굴 항목, 장면 이름) 또는 None."""
    for e in registry["faces"].values():
        for view in face_views(e):    # 있는 장면만 본다
            h = e["views"][view]["image_sha256"]
            if h is not None and h == sha256:
                return e, view
    return None


def registered_view(registry, sha256):
    """'등록된' 장면: 해시가 등록부의 어떤 장면과 같고, 그 얼굴이 approved 이면 (얼굴, 장면). 아니면 None."""
    hit = find_view_by_sha256(registry, sha256)
    if hit is None or hit[0]["status"] != "approved":
        return None
    return hit


def find_by_sha256(registry, sha256):
    """해시가 같은 얼굴 항목을 (어느 장면이든, 상태와 상관없이) 찾는다. 없으면 None."""
    hit = find_view_by_sha256(registry, sha256)
    return hit[0] if hit is not None else None


def registered_face(registry, sha256):
    """'등록된' 얼굴: 해시가 그 얼굴의 어떤 장면과 같고 status가 approved 인 항목. 아니면 None (= not_registered)."""
    hit = registered_view(registry, sha256)
    return hit[0] if hit is not None else None


def is_registered(registry, sha256):
    return registered_face(registry, sha256) is not None


def approved_rated_faces(registry):
    """평가용(rated)이면서 승인된 얼굴 목록 (파일 순서)."""
    return [e for e in registry["faces"].values() if e["role"] == ROLE_RATED and e["status"] == "approved"]


def approved_real_faces(registry):
    """실제 인물(real)이면서 승인된 얼굴 목록 (파일 순서). batch/tune 의 rated 목록과 절대 섞이지 않는다."""
    return [e for e in registry["faces"].values() if e["role"] == ROLE_REAL and e["status"] == "approved"]


def get_face(registry, face_id):
    """id로 항목을 찾는다. 없으면 None."""
    return registry["faces"].get(face_id)

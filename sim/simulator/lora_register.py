"""모델 등록부(sim/model_register.json)의 edit LoRA 항목과 Colab 전용 모델 항목.

등록부에는 세 부분이 있다.
- models: Mac 에 받아 둔 모델 (measure.py 가 검사한다, 여기서는 바꾸지 않는다).
- colab_only: Colab 에서만 쓰는 klein-base 4B / 9B. Mac 에는 받지 않으므로 files 는 빈 목록이다.
- edit_loras: 주인이 Colab 에서 학습해서 내려받은 LoRA 폴더 하나 = 항목 하나.
  키는 sim/models/ 아래 폴더 이름이고, 체크포인트 파일마다 크기와 SHA-256 이 적혀 있다.

주인이 하는 일 (sim/ 폴더에서 실행):
  ../.venv/bin/python -m simulator.lora_register add <폴더> --change P-01 --base FLUX2K9
  ../.venv/bin/python -m simulator.lora_register check
add 는 폴더 안의 *.safetensors 를 읽어서 해시를 계산하고 항목을 쓴다 (임시 파일에 쓰고 바꿔치기).
이 모듈은 아무것도 내려받지 않고, torch / mflux 를 import 하지 않는다.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

from simulator import config, lora_config, measure, paths

REGISTER_FILE = measure.REGISTER_FILE
EDIT_LORA_KIND = "edit_lora"
COLAB_ONLY = "colab_only"
LORA_SOURCE = "trained by the owner on Colab"
WEIGHT_SUFFIX = ".safetensors"
DEFAULT_RUN_SUMMARY = "run-summary.json"
METHODS_PATH = paths.SIM_DIR / "methods.json"
# 기본 방법 id -> 모델 이름 ("FLUX2K9" -> "9B")
BASE_METHOD_MODELS = {m: name for name, m in lora_config.MODEL_BASE_METHODS.items()}
# 화면/백엔드에서 쓰는 strings.json 키 (T1 이 넣은 키)
KEY_NOT_REGISTERED = "error.E_LORA_NOT_REGISTERED"
KEY_MISSING = "error.E_LORA_MISSING"
KEY_HASH = "error.E_LORA_HASH"
KEY_WRONG_CHANGE = "error.E_LORA_WRONG_CHANGE"

_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_REV_RE = re.compile(r"^[0-9a-f]{40}$")
# 폴더/파일 이름: 글자, 숫자, 점, 밑줄, 빼기만 (경로 구분자 없음)
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# 등록부에 이미지가 들어가면 안 된다: 이런 확장자나 data: 주소가 보이면 거부
_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic")
_MAX_TEXT = 4000

ENTRY_FIELDS = ("kind", "base_model_folder", "base_method", "visible_change", "source", "license",
                "run_summary", "checkpoints")


# ---------------------------------------------------------------- 오류
class LoraRegisterError(config.ConfigError):
    """등록부의 edit_loras / colab_only 부분이 규칙에 맞지 않는다 (file, field, problem)."""


class LoraCheckError(Exception):
    """LoRA 체크포인트를 쓸 수 없다. error_key 와 params 로 strings.json 문장을 고른다."""

    error_key = KEY_NOT_REGISTERED
    problem = "not_registered"

    def __init__(self, message, folder=None, file=None, params=None):
        super().__init__(message)
        self.folder = folder
        self.file = file
        self.params = dict(params or {})


class LoraNotRegistered(LoraCheckError):
    """그 보이는 변화와 기본 방법으로 등록된 체크포인트가 아니다."""
    error_key = KEY_NOT_REGISTERED
    problem = "not_registered"


class LoraWrongChange(LoraCheckError):
    """등록은 됐지만 다른 보이는 변화의 LoRA 다 (params: expected, vc)."""
    error_key = KEY_WRONG_CHANGE
    problem = "wrong_change"


class LoraMissing(LoraCheckError):
    """등록된 체크포인트 파일이 폴더에 없다 (params: file)."""
    error_key = KEY_MISSING
    problem = "missing"


class LoraHashMismatch(LoraCheckError):
    """파일 크기나 SHA-256 이 등록부와 다르다 (params: file)."""
    error_key = KEY_HASH
    problem = "hash"


class AddError(ValueError):
    """add 명령을 할 수 없다 (모르는 기본 방법, 모르는 보이는 변화, 빈 폴더 등)."""


# ---------------------------------------------------------------- 작은 도우미
def _need(cond, field, problem, file=REGISTER_FILE):
    if not cond:
        raise LoraRegisterError(file, field, problem)


def _str(v):
    return isinstance(v, str) and v.strip() != ""


def _plain_name(v):
    """경로가 아닌 이름 하나인지 본다 ('..', '/', '\\', 절대 경로는 안 됨)."""
    return (isinstance(v, str) and _NAME_RE.match(v) is not None and ".." not in v
            and "/" not in v and "\\" not in v and not os.path.isabs(v))


def _no_image_data(value, field, file):
    """항목 안 어디에도 이미지 데이터(data: 주소, 긴 base64, 이미지 파일 이름)가 없는지 본다."""
    if isinstance(value, dict):
        for k, v in value.items():
            _no_image_data(v, "%s.%s" % (field, k), file)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _no_image_data(v, "%s[%d]" % (field, i), file)
    elif isinstance(value, str):
        low = value.strip().lower()
        _need(not low.startswith("data:"), field, "must not hold image data", file)
        _need(len(value) <= _MAX_TEXT, field, "is too long (%d chars); no embedded data" % len(value), file)
        _need(not low.endswith(_IMAGE_EXTS), field, "must not name an image file", file)


def _entries(section):
    """'_' 로 시작하는 설명 키(_note)를 뺀 항목들."""
    return {k: v for k, v in section.items() if not k.startswith("_")}


def _load_methods(methods_path=None):
    """sim/methods.json 의 {방법 id: model_folder}."""
    doc = config._read_json(methods_path or METHODS_PATH)
    ms = doc.get("methods", {})
    items = ms.items() if isinstance(ms, dict) else ((m.get("id"), m) for m in ms)
    return {mid: m.get("model_folder") for mid, m in items}


def sha256_file(path):
    """파일의 SHA-256 (8 MB 씩 읽는다)."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(8 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- 검사
def validate_colab_only(doc, file=REGISTER_FILE, lora_cfg=None):
    """colab_only 부분을 검사한다 -> {키: 항목}.

    항목마다 name, repo, source(URL), revision(40자리), license, license_note, status 'colab_only', files [].
    lora_cfg(load_lora_config 결과)를 주면, 그 4B/9B 의 base_repo 가 모두 있고 revision 이 같아야 한다.
    """
    _need(isinstance(doc, dict), "(file)", "must be an object", file)
    sec = doc.get("colab_only")
    _need(isinstance(sec, dict), COLAB_ONLY, "must be an object", file)
    out = _entries(sec)
    for key, e in out.items():
        p = "%s.%s" % (COLAB_ONLY, key)
        _need(_plain_name(key), p, "key must be a plain name", file)
        _need(isinstance(e, dict), p, "must be an object", file)
        for k in ("name", "repo", "source", "license", "license_note"):
            _need(_str(e.get(k)), "%s.%s" % (p, k), "must be a non-empty string", file)
        _need(e["source"].startswith("https://"), p + ".source", "must be an https URL", file)
        _need(isinstance(e.get("revision"), str) and _REV_RE.match(e["revision"]), p + ".revision",
              "must be a 40-character commit hash", file)
        _need(e.get("status") == COLAB_ONLY, p + ".status", "must be %r" % COLAB_ONLY, file)
        # Mac 에는 받지 않는 모델이라 파일 목록이 비어 있어야 한다
        _need(e.get("files") == [], p + ".files", "must be empty (never downloaded to the Mac)", file)
        _no_image_data(e, p, file)
    if lora_cfg is not None:
        by_repo = {e["repo"]: (k, e) for k, e in out.items()}
        for model, m in lora_cfg["models"].items():
            _need(m["base_repo"] in by_repo, COLAB_ONLY, "has no entry for %s (%s)" % (m["base_repo"], model), file)
            k, e = by_repo[m["base_repo"]]
            _need(e["revision"] == m["base_revision"], "%s.%s.revision" % (COLAB_ONLY, k),
                  "must equal lora_config.json base_revision %s" % m["base_revision"], file)
    return out


def _base_license(doc, base_method, lora_cfg):
    """기본 방법에 맞는 klein-base 의 colab_only 라이선스 (찾지 못하면 None)."""
    if lora_cfg is None or not isinstance(doc.get(COLAB_ONLY), dict):
        return None
    model = BASE_METHOD_MODELS.get(base_method)
    repo = lora_cfg["models"].get(model, {}).get("base_repo") if model else None
    for e in _entries(doc[COLAB_ONLY]).values():
        if isinstance(e, dict) and e.get("repo") == repo:
            return e.get("license")
    return None


def validate_edit_loras(doc, file=REGISTER_FILE, methods=None, lora_cfg=None):
    """edit_loras 부분을 검사한다 -> {폴더 이름: 항목}. 틀리면 LoraRegisterError.

    methods: {방법 id: model_folder} (없으면 sim/methods.json 을 읽는다).
    lora_cfg: load_lora_config 결과 (없으면 sim/lora_config.json 을 읽는다). 라이선스 비교에 쓴다.
    """
    _need(isinstance(doc, dict), "(file)", "must be an object", file)
    sec = doc.get("edit_loras")
    _need(isinstance(sec, dict), "edit_loras", "must be an object", file)
    models = doc.get("models") if isinstance(doc.get("models"), dict) else {}
    out = _entries(sec)
    if not out:
        return out
    if methods is None:
        methods = _load_methods()
    if lora_cfg is None:
        lora_cfg = lora_config.load_lora_config()
    for key, e in out.items():
        p = "edit_loras.%s" % key
        # 키 = sim/models/ 아래 폴더 이름 하나 (밖으로 나가는 경로 금지)
        _need(_plain_name(key), p, "key must be one folder name under sim/models/ (no '..', '/', absolute path)", file)
        _need(key not in models, p, "key must not be a base model folder", file)
        _need(isinstance(e, dict), p, "must be an object", file)
        for k in ENTRY_FIELDS:
            _need(k in e and e[k] not in (None, "", []), "%s.%s" % (p, k), "is required", file)
        _need(e["kind"] == EDIT_LORA_KIND, p + ".kind", "must be %r" % EDIT_LORA_KIND, file)
        bmf = e["base_model_folder"]
        _need(isinstance(bmf, str) and bmf in models, p + ".base_model_folder", "must be a key of models", file)
        bm = e["base_method"]
        _need(bm in BASE_METHOD_MODELS, p + ".base_method", "must be one of %s" % sorted(BASE_METHOD_MODELS), file)
        # 기본 방법의 모델 폴더(methods.json)와 base_model_folder 가 같아야 한다
        _need(methods.get(bm) == bmf, p + ".base_model_folder",
              "must equal the model_folder of %s in methods.json (%r)" % (bm, methods.get(bm)), file)
        _need(e["visible_change"] in lora_config.LORA_CHANGES, p + ".visible_change",
              "must be one of %s" % list(lora_config.LORA_CHANGES), file)
        _need(e["source"] == LORA_SOURCE, p + ".source", "must be %r" % LORA_SOURCE, file)
        _need(_str(e["license"]), p + ".license", "must be a non-empty string", file)
        want = _base_license(doc, bm, lora_cfg)
        if want is not None:
            # LoRA 라이선스는 학습한 klein-base 의 라이선스를 따른다
            _need(e["license"] == want, p + ".license", "must follow the base model license %r" % want, file)
        _need(_plain_name(e["run_summary"]), p + ".run_summary", "must be a plain file name in the folder", file)
        cps = e["checkpoints"]
        _need(isinstance(cps, list) and cps, p + ".checkpoints", "must list at least one checkpoint", file)
        seen = set()
        for i, c in enumerate(cps):
            cp = "%s.checkpoints[%d]" % (p, i)
            _need(isinstance(c, dict), cp, "must be an object", file)
            f = c.get("file")
            _need(_plain_name(f) and f.endswith(WEIGHT_SUFFIX), cp + ".file",
                  "must be a plain *.safetensors file name (no '..', '/', absolute path)", file)
            _need(f not in seen, cp + ".file", "duplicate file %r" % f, file)
            seen.add(f)
            size = c.get("size")
            _need(isinstance(size, int) and not isinstance(size, bool) and size > 0, cp + ".size",
                  "must be a byte count", file)
            sha = c.get("sha256")
            _need(isinstance(sha, str) and _SHA_RE.match(sha) is not None, cp + ".sha256",
                  "must be a 64-character SHA-256", file)
        _no_image_data(e, p, file)
    return out


def load_lora_register(path=None, methods=None, lora_cfg=None):
    """등록부 전체(dict)를 읽고 models, colab_only, edit_loras 를 모두 검사해서 돌려준다."""
    p = Path(path) if path is not None else measure.DEFAULT_REGISTER_PATH
    doc = config._read_json(p)
    measure.validate_register(doc, file=p.name)
    validate_colab_only(doc, file=p.name, lora_cfg=lora_cfg)
    validate_edit_loras(doc, file=p.name, methods=methods, lora_cfg=lora_cfg)
    return doc


# ---------------------------------------------------------------- 체크포인트 찾기와 확인
def _lora_section(register):
    sec = register.get("edit_loras") if isinstance(register, dict) else None
    return _entries(sec) if isinstance(sec, dict) else {}


def find_checkpoint(register, vc, base_method, folder, file):
    """(항목, 체크포인트) 를 돌려준다. 그 변화와 기본 방법으로 등록되지 않았으면 오류.

    register: 등록부 전체 dict (load_lora_register 결과).
    - 폴더나 파일이 없거나 기본 방법이 다르면 LoraNotRegistered.
    - 다른 보이는 변화의 LoRA 면 LoraWrongChange (params expected, vc).
    """
    e = _lora_section(register).get(folder)
    if e is None:
        raise LoraNotRegistered("LoRA folder %r is not in the model register (edit_loras)" % folder,
                                folder=folder, file=file)
    if e.get("visible_change") != vc:
        raise LoraWrongChange("LoRA folder %r is for %s, not %s" % (folder, e.get("visible_change"), vc),
                              folder=folder, file=file,
                              params={"expected": e.get("visible_change"), "vc": vc})
    if e.get("base_method") != base_method:
        raise LoraNotRegistered("LoRA folder %r is registered for base method %s, not %s"
                                % (folder, e.get("base_method"), base_method), folder=folder, file=file)
    for c in e.get("checkpoints", []):
        if c.get("file") == file:
            return e, c
    raise LoraNotRegistered("checkpoint %r is not registered in LoRA folder %r" % (file, folder),
                            folder=folder, file=file)


def _problem(cls, message, folder, file, params=None):
    """문제 하나를 dict 로 (T7 이 error_key/params 로 화면 문장을 고를 수 있게)."""
    return {"problem": cls.problem, "folder": folder, "file": file, "message": message,
            "error_key": cls.error_key, "params": dict(params or {})}


def check_lora(register, folder, file, models_root=None):
    """등록된 체크포인트 파일 하나를 확인한다 -> 문제 목록 ([] = 괜찮음).

    문제 dict: {problem: not_registered|missing|hash, folder, file, message, error_key, params}.
    크기가 다르면 해시를 계산하지 않고 바로 hash 문제로 본다 (다른 파일이다).
    """
    e = _lora_section(register).get(folder)
    c = None if e is None else next((x for x in e.get("checkpoints", []) if x.get("file") == file), None)
    if c is None:
        return [_problem(LoraNotRegistered, "%s/%s is not registered" % (folder, file), folder, file)]
    path = paths.model_dir(folder, models_root) / file
    if not path.is_file():
        return [_problem(LoraMissing, "missing %s/%s" % (folder, file), folder, file, {"file": file})]
    size = path.stat().st_size
    if size != c["size"]:
        return [_problem(LoraHashMismatch, "size of %s/%s is %d, register says %d" % (folder, file, size, c["size"]),
                         folder, file, {"file": file})]
    if sha256_file(path) != c["sha256"]:
        return [_problem(LoraHashMismatch, "SHA-256 of %s/%s differs from the register" % (folder, file),
                         folder, file, {"file": file})]
    return []


_CLASSES = {cls.problem: cls for cls in (LoraNotRegistered, LoraWrongChange, LoraMissing, LoraHashMismatch)}


def require_lora(register, vc, base_method, folder, file, models_root=None):
    """쓰기 전에 확인한다: 등록됨 + 파일 있음 + 해시 같음. 괜찮으면 파일의 절대 경로(Path), 아니면 LoraCheckError."""
    find_checkpoint(register, vc, base_method, folder, file)
    problems = check_lora(register, folder, file, models_root)
    if problems:
        p = problems[0]
        raise _CLASSES[p["problem"]](p["message"], folder=folder, file=file, params=p["params"])
    return (paths.model_dir(folder, models_root) / file).resolve()


def check_register(register, models_root=None):
    """등록된 모든 LoRA 체크포인트를 확인한다 -> 문제 목록. run_summary 파일이 없어도 알린다."""
    out = []
    for folder, e in sorted(_lora_section(register).items()):
        for c in e.get("checkpoints", []):
            out.extend(check_lora(register, folder, c["file"], models_root))
        rs = e.get("run_summary")
        if rs and not (paths.model_dir(folder, models_root) / rs).is_file():
            out.append({"problem": "missing_run_summary", "folder": folder, "file": rs,
                        "message": "missing run summary %s/%s" % (folder, rs), "error_key": None, "params": {}})
    return out


# ---------------------------------------------------------------- add (주인이 실행)
def make_entry(doc, folder, vc, base_method, models_root=None, run_summary=DEFAULT_RUN_SUMMARY,
               methods=None, lora_cfg=None, today=None):
    """폴더의 *.safetensors 를 해시해서 edit_loras 항목(dict)을 만든다 (파일에 쓰지는 않음)."""
    if lora_cfg is None:
        lora_cfg = lora_config.load_lora_config()
    if methods is None:
        methods = _load_methods()
    if vc not in lora_config.LORA_CHANGES:
        raise AddError("unknown visible change %r; only %s" % (vc, list(lora_config.LORA_CHANGES)))
    if base_method not in BASE_METHOD_MODELS:
        raise AddError("unknown base method %r; only %s" % (base_method, sorted(BASE_METHOD_MODELS)))
    if not _plain_name(folder):
        raise AddError("folder must be one folder name under the models folder, got %r" % folder)
    d = paths.model_dir(folder, models_root)
    if not d.is_dir():
        raise AddError("folder %s not found" % d)
    if not _plain_name(run_summary) or not (d / run_summary).is_file():
        raise AddError("run summary %r not found in %s (use --run-summary NAME)" % (run_summary, d))
    files = sorted(p for p in d.iterdir() if p.is_file() and p.name.endswith(WEIGHT_SUFFIX))
    if not files:
        raise AddError("no *%s files in %s" % (WEIGHT_SUFFIX, d))
    license_ = _base_license(doc, base_method, lora_cfg)
    if not license_:
        raise AddError("no colab_only license for the klein-base of %s; record it first" % base_method)
    model = BASE_METHOD_MODELS[base_method]
    return {
        "kind": EDIT_LORA_KIND,
        "name": "Edit LoRA %s" % lora_config.lora_id(vc, model),
        "base_model_folder": methods.get(base_method),
        "base_method": base_method,
        "visible_change": vc,
        "trained_on": lora_cfg["models"][model]["base_repo"],
        "base_revision": lora_cfg["models"][model]["base_revision"],
        "source": LORA_SOURCE,
        "license": license_,
        "license_note": "Follows the klein-base %s license in colab_only. UNVERIFIED legal reading." % model,
        "run_summary": run_summary,
        "added": today or datetime.date.today().isoformat(),
        "checkpoints": [{"file": p.name, "size": p.stat().st_size, "sha256": sha256_file(p)} for p in files],
    }


def _atomic_write_json(path, doc):
    """임시 파일에 쓰고 os.replace 로 바꾼다 (중간에 멈춰도 등록부가 깨지지 않게)."""
    path = Path(path)
    text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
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


def add(folder, vc, base_method, register_path=None, models_root=None, run_summary=DEFAULT_RUN_SUMMARY,
        methods=None, lora_cfg=None, replace=False):
    """LoRA 폴더를 해시해서 등록부에 항목을 쓴다 -> 쓴 항목. 이미 있으면 replace=True 일 때만 덮어쓴다."""
    p = Path(register_path) if register_path is not None else measure.DEFAULT_REGISTER_PATH
    if lora_cfg is None:
        lora_cfg = lora_config.load_lora_config()
    if methods is None:
        methods = _load_methods()
    doc = config._read_json(p)
    doc.setdefault("edit_loras", {})
    if folder in doc["edit_loras"] and not replace:
        raise AddError("edit_loras already has %r; use --replace to hash it again" % folder)
    entry = make_entry(doc, folder, vc, base_method, models_root, run_summary, methods, lora_cfg)
    doc["edit_loras"][folder] = entry
    # 쓰기 전에 전체를 다시 검사한다 (틀린 등록부는 쓰지 않는다)
    measure.validate_register(doc, file=p.name)
    validate_colab_only(doc, file=p.name, lora_cfg=lora_cfg)
    validate_edit_loras(doc, file=p.name, methods=methods, lora_cfg=lora_cfg)
    _atomic_write_json(p, doc)
    return entry


# ---------------------------------------------------------------- 명령줄
def main(argv=None, say=print):
    """0 = 끝남, 1 = 거부/문제 있음, 2 = 사용법 오류."""
    ap = argparse.ArgumentParser(prog="python -m simulator.lora_register",
                                 description="Edit-LoRA entries of the model register (owner steps).")
    # --register / --models-root 는 명령 앞이나 뒤 어디에 써도 된다
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--register", default=argparse.SUPPRESS,
                        help="register file (default sim/model_register.json)")
    common.add_argument("--models-root", default=argparse.SUPPRESS, help="models folder (default sim/models)")
    ap.add_argument("--register", default=None, help="register file (default sim/model_register.json)")
    ap.add_argument("--models-root", default=None, help="models folder (default sim/models)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", parents=[common],
                       help="hash the *.safetensors files of a LoRA folder and write its entry")
    a.add_argument("folder")
    a.add_argument("--change", required=True, help="visible change: %s" % ", ".join(lora_config.LORA_CHANGES))
    a.add_argument("--base", required=True, help="base method: %s" % ", ".join(sorted(BASE_METHOD_MODELS)))
    a.add_argument("--run-summary", default=DEFAULT_RUN_SUMMARY, help="run summary file name in the folder")
    a.add_argument("--replace", action="store_true", help="hash an already registered folder again")
    sub.add_parser("check", parents=[common], help="validate edit_loras and colab_only and check every LoRA file")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        if args.cmd == "add":
            entry = add(args.folder, args.change, args.base, register_path=args.register,
                        models_root=args.models_root, run_summary=args.run_summary, replace=args.replace)
            say("registered %s: %d checkpoint(s)" % (args.folder, len(entry["checkpoints"])))
            for c in entry["checkpoints"]:
                say("  %s  %d bytes  %s" % (c["file"], c["size"], c["sha256"]))
            return 0
        doc = load_lora_register(args.register, lora_cfg=lora_config.load_lora_config())
        problems = check_register(doc, args.models_root)
        n = sum(len(e["checkpoints"]) for e in _lora_section(doc).values())
        for pr in problems:
            say("problem: %s" % pr["message"])
        say("%d edit LoRA(s), %d checkpoint(s), %d colab-only model(s), %d problem(s)"
            % (len(_lora_section(doc)), n, len(_entries(doc[COLAB_ONLY])), len(problems)))
        return 1 if problems else 0
    except (AddError, config.ConfigError, OSError) as e:
        say("refused: %s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())

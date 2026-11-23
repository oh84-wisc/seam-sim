"""edit LoRA 학습 기록 (sim/lora_training_runs.json): Colab 에서 돌린 학습 한 번 = 항목 하나.

스펙 "Training record", 이야기 15-16 과 20-22, ADR 0008. 기록에는 이미지가 없다
(base64, data:image/... 같은 data 주소, .png 같은 이미지 파일 이름 모두 거부). 체크포인트는 폴더 없이 파일 이름만 적는다.

주인이 하는 일 (sim/ 폴더에서 실행):
  ../.venv/bin/python -m simulator.lora_runs add run-summary.json --units-before 12.5 --units-after 20.1 [--kind full|retrain|pipeline_check] [--lora P-01x9B]
  ../.venv/bin/python -m simulator.lora_runs review-check --note "loaded in mflux, face-05 looks right" [--id run-01]
  ../.venv/bin/python -m simulator.lora_runs status
테스트용으로 --record FILE (기본 sim/lora_training_runs.json) 과 --lora-config FILE 을 바꿀 수 있다.
add / review-check 는 임시 파일에 쓰고 바꿔치기한다. 거부하면 기록 파일은 한 바이트도 바뀌지 않는다.

compute unit 숫자는 노트북이 알 수 없어서 주인이 Colab 화면에서 읽고 직접 적는다.
적는 숫자는 Colab 화면에 보이는 '남은 unit'(잔액)이다: 학습 전 잔액(units_before), 학습 뒤 잔액(units_after).
(주인 결정 2026-11-23.) 그래서 학습 한 번에 쓴 unit = units_before - units_after.
UNVERIFIED: Colab 이 노트북에 unit 을 알려 주는 API 가 없다는 것 (확인: https://research.google.com/colaboratory/faq.html).
units used = 모든 항목의 (units_before - units_after) 합. 상한은 lora_config.json 의 unit_cap (400).

---------------------------------------------------------------- 학습 요약 파일 (T5 노트북이 쓰는 형식)
노트북이 학습 한 번마다 쓰는 JSON 객체 하나 (스펙 이야기 15). 이 모듈이 읽는 필드:
  config_name        str   ai-toolkit 설정의 config.name. LoRA id ("P-01x9B") 또는
                           파이프라인 점검 "pipeline-check-<LoRA id>" (예 "pipeline-check-P-01x9B").
                           없으면 --lora 로 준다 (둘 다 있고 다르면 거부).
  config_sha256      str   돌린 설정 파일(.json)의 SHA-256, 64자리 소문자 16진수.
  ai_toolkit_commit  str   쓴 ai-toolkit 커밋, 40자리 소문자 16진수.
  base_repo          str   klein-base 저장소, 예 "black-forest-labs/FLUX.2-klein-base-9B" (lora_config 와 같아야 함).
  base_revision      str   klein-base 리비전, 40자리 소문자 16진수 (lora_config 와 같아야 함).
  steps              int   학습 단계 수 (양수).
  gpu                str   GPU 이름, 예 "NVIDIA A100-SXM4-40GB".
  started            str   시작 시각, ISO 8601 (예 "2026-11-24T10:00:00+00:00"; "Z" 도 됨).
  ended              str   끝 시각, ISO 8601, started 보다 늦거나 같음.
  checkpoints        list  [{"file": str, "sha256": str}] 파일 이름만 (경로 없음), 끝은 ".safetensors".
                           "size" 같은 다른 키는 있어도 읽지 않는다. 빈 목록도 된다 (중간에 멈춘 run).
다른 키는 무시한다. 이미지 데이터가 어디에든 있으면 거부한다.

---------------------------------------------------------------- 규칙 (add 가 거부하는 것)
- units_after > units_before (잔액이 늘 수는 없다), 또는 숫자가 아니거나, 음수거나, 무한/NaN.
- full / retrain 인데 아직 reviewed=true 인 pipeline_check 항목이 없다 (파이프라인 점검이 먼저).
- retrain 인데 같은 LoRA 의 full 항목이 없다 (이 단위의 결정: 다시 학습은 첫 학습 뒤에만 의미가 있다).
- 같은 LoRA 의 retrain 이 이미 max_retrains_per_lora(1) 개 있다.
- 같은 LoRA 의 full 이 이미 있다 (이 단위의 결정: 두 번째 학습은 retrain 으로 적어야 1번 제한이 지켜진다).
- kind 와 config_name 이 맞지 않는다 ("pipeline-check-..." 는 pipeline_check 만, LoRA id 는 full/retrain 만).
파이프라인 점검은 여러 번 적어도 된다 (예: 파일 변환을 한 번 더 시도).
"""
import argparse
import datetime
import json
import math
import os
import re
import sys
import tempfile
from pathlib import Path

from simulator import config, lora_config, paths

RUNS_PATH = paths.SIM_DIR / "lora_training_runs.json"
RUNS_FILE = RUNS_PATH.name
PIPELINE_LORA = "pipeline-check"
PIPELINE_PREFIX = "pipeline-check-"
KINDS = ("pipeline_check", "full", "retrain")
WEIGHT_SUFFIX = ".safetensors"
COLAB_FAQ = "https://research.google.com/colaboratory/faq.html"

# 기록 항목 하나의 필드 (파이프라인 점검은 reviewed 와 owner_note 가 더 있다)
RUN_FIELDS = ("id", "lora", "kind", "config_name", "config_sha256", "ai_toolkit_commit", "base_repo",
              "base_revision", "steps", "gpu", "started", "ended", "units_before", "units_after", "checkpoints")
CHECK_FIELDS = ("reviewed", "owner_note")
# 요약 파일에서 꼭 읽어야 하는 필드 (config_name 은 --lora 로 대신할 수 있다)
SUMMARY_FIELDS = ("config_sha256", "ai_toolkit_commit", "base_repo", "base_revision", "steps", "gpu",
                  "started", "ended", "checkpoints")

_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_ID_RE = re.compile(r"^run-[0-9]{2,}$")
# 파일 이름 하나: 글자, 숫자, 점, 밑줄, 빼기만 (폴더 구분자 없음)
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# 이미지가 기록에 들어가면 안 된다
_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic")
# 공백 없이 길게 이어진 base64 같은 글자 (이미지를 글자로 바꿔 넣은 것)
_BASE64_RE = re.compile(r"[A-Za-z0-9+/=_-]{200,}")
_MAX_TEXT = 2000
# data 주소: "data:" 바로 뒤에 "종류/세부종류" 가 붙는다 (예 data:image/png)
_DATA_URL_RE = re.compile(r"data:[a-z0-9.+-]+/")


# ---------------------------------------------------------------- 오류
class RunRecordError(config.ConfigError):
    """기록 파일이나 요약 파일이 형식에 맞지 않는다 (file, field, problem)."""


class RunRefused(Exception):
    """규칙 때문에 add / review-check 를 거부했다 (예: 두 번째 retrain). 기록은 그대로다."""


def _need(cond, field, problem, file=RUNS_FILE):
    if not cond:
        raise RunRecordError(file, field, problem)


def _str(v):
    return isinstance(v, str) and v.strip() != ""


def _plain_name(v):
    """폴더가 없는 파일 이름 하나인지 본다 ('..', '/', '\\', 절대 경로는 안 됨)."""
    return (isinstance(v, str) and _NAME_RE.match(v) is not None and ".." not in v
            and "/" not in v and "\\" not in v and not os.path.isabs(v))


def _no_image_data(value, field, file):
    """어디에도 이미지 데이터(data:image/... 같은 data 주소, base64 덩어리, 이미지 파일 이름)가 없는지 본다."""
    if isinstance(value, dict):
        for k, v in value.items():
            _no_image_data(k, "%s(key)" % field, file)
            _no_image_data(v, "%s.%s" % (field, k) if field else k, file)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _no_image_data(v, "%s[%d]" % (field, i), file)
    elif isinstance(value, str):
        low = value.lower()
        # "data:image/png;base64,..." 같은 data 주소만 잡는다 ("training data: fine" 은 괜찮다)
        _need(_DATA_URL_RE.search(low) is None, field, "must not hold image data (data: URL)", file)
        _need(len(value) <= _MAX_TEXT, field, "is too long (%d chars); no embedded data" % len(value), file)
        _need(_BASE64_RE.search(value) is None, field, "must not hold base64 data", file)
        for ext in _IMAGE_EXTS:
            _need(ext not in low, field, "must not name an image file (%s)" % ext, file)


def _parse_time(v):
    """ISO 8601 시각 글자를 datetime 으로. 틀리면 None."""
    if not _str(v):
        return None
    try:
        return datetime.datetime.fromisoformat(v)
    except ValueError:
        return None


def _units_ok(v):
    # 숫자이고, 유한하고(무한/NaN 안 됨), 0 이상
    return config._is_num(v) and math.isfinite(v) and v >= 0


def lora_from_config_name(name, lora_cfg):
    """config.name -> (기록의 lora, 이름이 가리키는 LoRA id).

    "P-01x9B" -> ("P-01x9B", "P-01x9B"); "pipeline-check-P-01x9B" -> ("pipeline-check", "P-01x9B").
    모르는 이름이면 (None, None).
    """
    if not isinstance(name, str):
        return None, None
    if name in lora_cfg["lora_ids"]:
        return name, name
    if name.startswith(PIPELINE_PREFIX) and name[len(PIPELINE_PREFIX):] in lora_cfg["lora_ids"]:
        return PIPELINE_LORA, name[len(PIPELINE_PREFIX):]
    return None, None


# ---------------------------------------------------------------- 검사
def _validate_checkpoints(cps, field, file):
    _need(isinstance(cps, list), field, "must be a list", file)
    seen = set()
    for i, c in enumerate(cps):
        f = "%s[%d]" % (field, i)
        _need(isinstance(c, dict), f, "must be an object", file)
        _need(_plain_name(c.get("file")), f + ".file", "must be a plain file name with no folder", file)
        _need(c["file"].endswith(WEIGHT_SUFFIX), f + ".file", "must end with %s" % WEIGHT_SUFFIX, file)
        # 체크포인트 항목은 file 과 sha256 두 키만 (path 같은 키는 안 됨)
        _need(sorted(c) == ["file", "sha256"], f, "must have exactly the keys file and sha256, got %s" % sorted(c), file)
        _need(c["file"] not in seen, f + ".file", "is listed twice", file)
        seen.add(c["file"])
        _need(isinstance(c.get("sha256"), str) and _SHA_RE.match(c["sha256"]) is not None,
              f + ".sha256", "must be 64 lowercase hex characters", file)


def _validate_run(run, field, file, lora_cfg):
    """항목 하나를 검사한다 (규칙 순서와는 따로, 모양만)."""
    _need(isinstance(run, dict), field, "must be an object", file)
    kind = run.get("kind")
    allowed = set(RUN_FIELDS) | (set(CHECK_FIELDS) if kind == "pipeline_check" else set())
    for key in RUN_FIELDS:
        _need(key in run, "%s.%s" % (field, key), "missing field", file)
    extra = sorted(set(run) - allowed)
    _need(not extra, field, "unknown fields %s" % extra, file)
    _need(isinstance(run["id"], str) and _ID_RE.match(run["id"]) is not None, field + ".id",
          "must look like run-01", file)
    _need(kind in KINDS, field + ".kind", "must be one of %s" % list(KINDS), file)
    lora = run["lora"]
    _need(lora == PIPELINE_LORA or lora in lora_cfg["lora_ids"], field + ".lora",
          "must be %r or one of %s" % (PIPELINE_LORA, lora_cfg["lora_ids"]), file)
    # 파이프라인 점검 항목만 lora 가 "pipeline-check" 이다
    _need((lora == PIPELINE_LORA) == (kind == "pipeline_check"), field + ".kind",
          "lora %r and kind %r do not match" % (lora, kind), file)
    rec_lora, target = lora_from_config_name(run["config_name"], lora_cfg)
    _need(rec_lora == lora, field + ".config_name",
          "%r does not name lora %r" % (run["config_name"], lora), file)
    _need(isinstance(run["config_sha256"], str) and _SHA_RE.match(run["config_sha256"]) is not None,
          field + ".config_sha256", "must be 64 lowercase hex characters", file)
    for key in ("ai_toolkit_commit", "base_revision"):
        _need(isinstance(run[key], str) and _HEX40.match(run[key]) is not None,
              "%s.%s" % (field, key), "must be 40 lowercase hex characters", file)
    # 베이스 모델은 lora_config 에 고정한 것과 같아야 한다
    pinned = lora_cfg["loras"][target]
    _need(run["base_repo"] == pinned["base_repo"], field + ".base_repo",
          "must be %r for %s" % (pinned["base_repo"], target), file)
    _need(run["base_revision"] == pinned["base_revision"], field + ".base_revision",
          "must be %r for %s" % (pinned["base_revision"], target), file)
    _need(config._is_int(run["steps"]) and run["steps"] > 0, field + ".steps", "must be a positive whole number", file)
    _need(_str(run["gpu"]), field + ".gpu", "must be a non-empty string", file)
    t0, t1 = _parse_time(run["started"]), _parse_time(run["ended"])
    _need(t0 is not None, field + ".started", "must be an ISO 8601 time", file)
    _need(t1 is not None, field + ".ended", "must be an ISO 8601 time", file)
    _need((t0.tzinfo is None) == (t1.tzinfo is None), field + ".ended",
          "started and ended must both have a time zone or both have none", file)
    _need(t1 >= t0, field + ".ended", "must not be before started", file)
    for key in ("units_before", "units_after"):
        _need(_units_ok(run[key]), "%s.%s" % (field, key), "must be a finite number 0 or more", file)
    # 잔액이므로 학습 뒤 잔액이 학습 전보다 클 수 없다
    _need(run["units_after"] <= run["units_before"], field + ".units_after",
          "must not be larger than units_before (both are the balance left on Colab)", file)
    _validate_checkpoints(run["checkpoints"], field + ".checkpoints", file)
    if kind == "pipeline_check":
        for key in CHECK_FIELDS:
            _need(key in run, "%s.%s" % (field, key), "missing field", file)
        _need(isinstance(run["reviewed"], bool), field + ".reviewed", "must be true or false", file)
        note = run["owner_note"]
        _need(note is None or isinstance(note, str), field + ".owner_note", "must be a string or null", file)
        # 확인했다고 적으려면 주인의 한 줄 메모가 있어야 한다
        if run["reviewed"]:
            _need(_str(note), field + ".owner_note", "a reviewed pipeline check needs the owner's note", file)


def validate(doc, file=RUNS_FILE, lora_cfg=None):
    """기록 dict 전체를 검사한다 -> 같은 doc. 형식 오류는 RunRecordError.

    모양: {"_note": str, "runs": [항목...]}. 항목 순서대로 규칙(파이프라인 점검 먼저,
    retrain 1번)도 지켜졌는지 본다. 손으로 고친 기록도 이렇게 잡힌다.
    """
    if lora_cfg is None:
        lora_cfg = lora_config.load_lora_config()
    _need(isinstance(doc, dict), "(file)", "must be a JSON object", file)
    _need(_str(doc.get("_note")), "_note", "must be a non-empty string", file)
    extra = sorted(set(doc) - {"_note", "runs"})
    _need(not extra, "(file)", "unknown fields %s" % extra, file)
    runs = doc.get("runs")
    _need(isinstance(runs, list), "runs", "must be a list", file)
    _no_image_data(doc, "", file)
    ids = set()
    for i, run in enumerate(runs):
        field = "runs[%d]" % i
        _validate_run(run, field, file, lora_cfg)
        _need(run["id"] not in ids, field + ".id", "is used twice", file)
        ids.add(run["id"])
        # 이 항목 앞의 기록만 보고 규칙을 다시 확인한다
        problem = rule_problem(runs[:i], run["lora"], run["kind"], lora_cfg)
        _need(problem is None, field, problem or "", file)
    return doc


def load_runs(path=None, lora_cfg=None):
    """기록 파일을 읽고 검사한다 -> doc."""
    p = Path(path) if path is not None else RUNS_PATH
    try:
        doc = config._read_json(p)
    except config.ConfigError as e:
        raise RunRecordError(e.file, e.field, e.problem) from e
    return validate(doc, file=p.name, lora_cfg=lora_cfg)


# ---------------------------------------------------------------- 규칙
def rule_problem(prior_runs, lora, kind, lora_cfg):
    """prior_runs 뒤에 (lora, kind) 항목을 더해도 되는지 -> 안 되면 이유 글자, 되면 None."""
    if kind == "pipeline_check":
        return None
    # 1) 파이프라인 점검을 주인이 확인하기 전에는 큰 학습을 적지 않는다
    if not any(r.get("kind") == "pipeline_check" and r.get("reviewed") is True for r in prior_runs):
        return ("a %s run needs a pipeline_check run marked reviewed first "
                "(python -m simulator.lora_runs review-check --note ...)" % kind)
    fulls = [r for r in prior_runs if r.get("lora") == lora and r.get("kind") == "full"]
    retrains = [r for r in prior_runs if r.get("lora") == lora and r.get("kind") == "retrain"]
    if kind == "full" and fulls:
        return "%s already has a full run (%s); record a second training as --kind retrain" % (lora, fulls[0]["id"])
    if kind == "retrain":
        if not fulls:
            return "%s has no full run yet; a retrain comes after a full run" % lora
        limit = lora_cfg["max_retrains_per_lora"]
        if len(retrains) >= limit:
            return ("%s already has %d retrain(s) (%s); at most %d retrain per LoRA"
                    % (lora, len(retrains), ", ".join(r["id"] for r in retrains), limit))
    return None


# ---------------------------------------------------------------- 요약 파일 -> 항목
def read_summary(summary, lora=None, file="run summary"):
    """노트북의 요약 dict 를 검사해서 필요한 필드만 꺼낸다 (모듈 설명의 형식).

    lora 는 요약에 config_name 이 없을 때 쓰는 --lora 값 ("P-01x9B" 또는 "pipeline-check-P-01x9B").
    """
    _need(isinstance(summary, dict), "(file)", "must be a JSON object", file)
    _no_image_data(summary, "", file)
    name = summary.get("config_name")
    if name is None:
        _need(lora is not None, "config_name", "missing field (or give --lora)", file)
        name = lora
    elif lora is not None:
        _need(lora == name, "config_name", "is %r but --lora is %r" % (name, lora), file)
    _need(_str(name), "config_name", "must be a non-empty string", file)
    for key in SUMMARY_FIELDS:
        _need(key in summary, key, "missing field", file)
    out = {"config_name": name}
    for key in SUMMARY_FIELDS:
        out[key] = summary[key]
    # 체크포인트는 file 과 sha256 만 남긴다 (size 같은 다른 키는 버린다)
    cps = summary["checkpoints"]
    _need(isinstance(cps, list), "checkpoints", "must be a list", file)
    out["checkpoints"] = []
    for i, c in enumerate(cps):
        _need(isinstance(c, dict), "checkpoints[%d]" % i, "must be an object", file)
        out["checkpoints"].append({"file": c.get("file"), "sha256": c.get("sha256")})
    return out


def _next_id(runs):
    n = 0
    for r in runs:
        m = re.match(r"^run-([0-9]+)$", str(r.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return "run-%02d" % (n + 1)


def make_run(doc, summary, units_before, units_after, kind=None, lora=None, lora_cfg=None,
             file="run summary"):
    """요약 dict + 주인이 적은 unit 숫자 -> 새 항목 (아직 쓰지 않음). 규칙에 걸리면 RunRefused."""
    if lora_cfg is None:
        lora_cfg = lora_config.load_lora_config()
    s = read_summary(summary, lora=lora, file=file)
    rec_lora, _target = lora_from_config_name(s["config_name"], lora_cfg)
    _need(rec_lora is not None, "config_name", "%r is not a LoRA id %s or %s<LoRA id>"
          % (s["config_name"], lora_cfg["lora_ids"], PIPELINE_PREFIX), file)
    # kind 를 안 주면 파이프라인 점검만 이름으로 알 수 있다
    if kind is None:
        if rec_lora != PIPELINE_LORA:
            raise RunRefused("give --kind full or --kind retrain for %s" % s["config_name"])
        kind = "pipeline_check"
    if kind not in KINDS:
        raise RunRefused("--kind must be one of %s" % ", ".join(KINDS))
    if (rec_lora == PIPELINE_LORA) != (kind == "pipeline_check"):
        raise RunRefused("config %r cannot be recorded as kind %r" % (s["config_name"], kind))
    if not (_units_ok(units_before) and _units_ok(units_after)):
        raise RunRefused("units must be finite numbers 0 or more")
    # 잔액: 학습 뒤가 학습 전보다 크면 잘못 적은 것
    if units_after > units_before:
        raise RunRefused("units after (%g) is larger than units before (%g); type the balance left on Colab's page"
                         % (units_after, units_before))
    problem = rule_problem(doc["runs"], rec_lora, kind, lora_cfg)
    if problem:
        raise RunRefused(problem)
    run = {"id": _next_id(doc["runs"]), "lora": rec_lora, "kind": kind}
    run.update(s)
    run["units_before"] = units_before
    run["units_after"] = units_after
    if kind == "pipeline_check":
        run["reviewed"] = False
        run["owner_note"] = None
    # 순서를 RUN_FIELDS 순서로 맞춘다 (읽기 쉽게)
    ordered = {k: run[k] for k in RUN_FIELDS}
    for k in CHECK_FIELDS:
        if k in run:
            ordered[k] = run[k]
    return ordered


def _atomic_write_json(path, doc):
    """임시 파일에 쓰고 os.replace 로 바꾼다 (중간에 멈춰도 기록이 깨지지 않게)."""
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


def add(summary_path, units_before, units_after, kind=None, lora=None, record_path=None, lora_cfg=None):
    """요약 파일을 읽어 항목 하나를 기록에 더한다 -> 더한 항목. 거부하면 파일은 그대로."""
    p = Path(record_path) if record_path is not None else RUNS_PATH
    if lora_cfg is None:
        lora_cfg = lora_config.load_lora_config()
    doc = load_runs(p, lora_cfg=lora_cfg)
    sp = Path(summary_path)
    try:
        summary = config._read_json(sp)
    except config.ConfigError as e:
        raise RunRecordError(e.file, e.field, e.problem) from e
    run = make_run(doc, summary, units_before, units_after, kind=kind, lora=lora, lora_cfg=lora_cfg, file=sp.name)
    doc["runs"].append(run)
    # 쓰기 전에 전체를 다시 검사한다 (틀린 기록은 쓰지 않는다)
    validate(doc, file=p.name, lora_cfg=lora_cfg)
    _atomic_write_json(p, doc)
    return run


def review_check(note, run_id=None, record_path=None, lora_cfg=None):
    """파이프라인 점검 항목을 '주인이 확인함'으로 바꾼다 -> 바꾼 항목.

    run_id 를 안 주면 가장 마지막 pipeline_check 항목을 고른다.
    """
    p = Path(record_path) if record_path is not None else RUNS_PATH
    if lora_cfg is None:
        lora_cfg = lora_config.load_lora_config()
    doc = load_runs(p, lora_cfg=lora_cfg)
    if not _str(note):
        raise RunRefused("--note must say what the owner checked")
    checks = [r for r in doc["runs"] if r["kind"] == "pipeline_check"]
    if run_id is not None:
        checks = [r for r in checks if r["id"] == run_id]
        if not checks:
            raise RunRefused("no pipeline_check run with id %r" % run_id)
    if not checks:
        raise RunRefused("no pipeline_check run recorded yet; add it first")
    run = checks[-1]
    if run["reviewed"]:
        raise RunRefused("%s is already marked reviewed" % run["id"])
    run["reviewed"] = True
    run["owner_note"] = note.strip()
    validate(doc, file=p.name, lora_cfg=lora_cfg)
    _atomic_write_json(p, doc)
    return run


# ---------------------------------------------------------------- 상태
def units_used(doc):
    """쓴 compute unit 합 = 모든 항목의 (units_before - units_after). 두 숫자는 Colab 잔액."""
    return sum(run_units(r) for r in doc["runs"])


def run_units(run):
    """학습 한 번에 쓴 unit = 학습 전 잔액 - 학습 뒤 잔액."""
    return run["units_before"] - run["units_after"]


def _num(v):
    # 12.0 -> "12", 12.5 -> "12.5" (소수 둘째 자리까지)
    return ("%.2f" % v).rstrip("0").rstrip(".")


def status_lines(doc, lora_cfg):
    """status 가 찍는 줄 목록. 첫 줄은 'units used: N / 400 units'."""
    cap = lora_cfg["unit_cap"]
    used = units_used(doc)
    lines = ["units used: %s / %s units" % (_num(used), _num(cap))]
    if used >= cap:
        lines.append("the %s-unit cap is reached: stop training (spec stop rule)" % _num(cap))
    else:
        lines.append("left before the cap: %s units" % _num(cap - used))
    limit = lora_cfg["max_retrains_per_lora"]
    for lora in [PIPELINE_LORA] + list(lora_cfg["lora_ids"]):
        runs = [r for r in doc["runs"] if r["lora"] == lora]
        if lora != PIPELINE_LORA:
            n = sum(1 for r in runs if r["kind"] == "retrain")
            lines.append("%s: %d run(s), retrains %d / %d" % (lora, len(runs), n, limit))
        else:
            lines.append("%s: %d run(s)" % (lora, len(runs)))
        for r in runs:
            extra = ""
            if r["kind"] == "pipeline_check":
                extra = ", reviewed" if r["reviewed"] else ", NOT reviewed yet"
            lines.append("  %s %s %s, %s steps, %s, %s -> %s, %s units%s"
                         % (r["id"], r["kind"], r["config_name"], r["steps"], r["gpu"], r["started"],
                            r["ended"], _num(run_units(r)), extra))
            for c in r["checkpoints"]:
                lines.append("    %s  %s" % (c["file"], c["sha256"]))
    return lines


# ---------------------------------------------------------------- 명령줄
def _number(text):
    """--units-before / --units-after 글자 -> 숫자 (정수면 int)."""
    v = float(text)
    if v != v or v in (float("inf"), float("-inf")):
        raise argparse.ArgumentTypeError("must be a number")
    return int(v) if v.is_integer() and "." not in text else v


def main(argv=None, say=print):
    """0 = 끝남, 1 = 거부/문제 있음, 2 = 사용법 오류."""
    ap = argparse.ArgumentParser(prog="python -m simulator.lora_runs",
                                 description="Training record of edit-LoRA Colab runs (owner steps).")
    # --record / --lora-config 는 명령 앞이나 뒤 어디에 써도 된다
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--record", default=argparse.SUPPRESS,
                        help="record file (default sim/lora_training_runs.json)")
    common.add_argument("--lora-config", default=argparse.SUPPRESS,
                        help="LoRA config (default sim/lora_config.json)")
    ap.add_argument("--record", default=None, help="record file (default sim/lora_training_runs.json)")
    ap.add_argument("--lora-config", default=None, help="LoRA config (default sim/lora_config.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", parents=[common], help="add one Colab run from the notebook's run summary")
    a.add_argument("summary", help="run summary JSON downloaded from the notebook")
    a.add_argument("--units-before", required=True, type=_number,
                   help="compute-unit balance left shown on Colab's page before the run")
    a.add_argument("--units-after", required=True, type=_number,
                   help="compute-unit balance left shown on Colab's page after the run")
    a.add_argument("--kind", choices=KINDS, default=None,
                   help="full or retrain (a pipeline-check config is found from its name)")
    a.add_argument("--lora", default=None, help="config name if the summary has none, e.g. P-01x9B")
    r = sub.add_parser("review-check", parents=[common],
                       help="mark the pipeline check reviewed after looking at it on the Mac")
    r.add_argument("--note", required=True, help="what the owner checked")
    r.add_argument("--id", default=None, help="pipeline_check run id (default: the latest one)")
    sub.add_parser("status", parents=[common], help="units used against the cap, runs and checkpoints per LoRA")
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        cfg = lora_config.load_lora_config(args.lora_config)
        if args.cmd == "add":
            run = add(args.summary, args.units_before, args.units_after, kind=args.kind, lora=args.lora,
                      record_path=args.record, lora_cfg=cfg)
            say("recorded %s: %s %s, %s units, %d checkpoint(s)"
                % (run["id"], run["kind"], run["config_name"], _num(run_units(run)),
                   len(run["checkpoints"])))
            if run["kind"] == "pipeline_check":
                say("after checking it on the Mac: python -m simulator.lora_runs review-check --note \"...\"")
        elif args.cmd == "review-check":
            run = review_check(args.note, run_id=args.id, record_path=args.record, lora_cfg=cfg)
            say("%s marked reviewed" % run["id"])
        doc = load_runs(args.record, lora_cfg=cfg)
        if args.cmd == "status":
            for line in status_lines(doc, cfg):
                say(line)
        else:
            say(status_lines(doc, cfg)[0])
        return 0
    except (RunRefused, config.ConfigError, OSError) as e:
        say("refused: %s" % e)
        return 1


if __name__ == "__main__":
    sys.exit(main())

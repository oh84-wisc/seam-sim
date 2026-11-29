"""edit LoRA 학습 설정(sim/lora_config.json)을 읽고 검사한다.

이 파일에는 보이는 변화(P-01, P-03)와 방향(front, profile)마다 학습 캡션이 있고,
klein-base 4B와 9B가 함께 쓰는 학습 설정 한 묶음이 있다 (스펙 "Training pack", ADR 0008).
잘못된 값이 있으면 LoraConfigError를 던진다. 오류 문장에는 파일 이름과 필드 경로가 들어간다.
validate_lora_config는 이미 읽은 dict를 받으므로, 테스트는 파일 없이 고친 사본을 넣어 볼 수 있다.
"""
import re
from pathlib import Path

from simulator import paths
from simulator.config import ConfigError, VIEWS, _get, _is_num, _need, _read_json, _str

LORA_CONFIG_PATH = paths.SIM_DIR / "lora_config.json"
# LoRA를 학습하는 보이는 변화 (학습용 얼굴이 이 둘에만 맞는다, ADR 0003)
LORA_CHANGES = ("P-01", "P-03")
# 모델 이름 -> 그 LoRA를 붙이는 Mac 기본 방법 (sim/methods.json의 id)
MODEL_BASE_METHODS = {"4B": "FLUX2K4", "9B": "FLUX2K9"}
# 두 모델이 함께 쓰는 설정. 모두 양수여야 한다.
REQUIRED_SETTINGS = ("rank", "learning_rate", "steps", "checkpoint_interval",
                     "resolution", "batch_size", "pipeline_check_steps")
# 정수여야 하는 설정 (학습률만 소수)
INT_SETTINGS = ("rank", "rank_alpha", "conv_rank", "conv_alpha", "steps",
                "checkpoint_interval", "resolution", "batch_size", "pipeline_check_steps")
# 캡션에 쓰면 안 되는 수술·시술 이름 (ADR 0007 5번, F0 D73)
FORBIDDEN_CAPTION_WORDS = ("수술", "시술", "필러", "쌍꺼풀", "보톡스", "surgery", "surgical",
                           "procedure", "filler", "blepharoplasty", "botox", "injection")
HEX40 = re.compile(r"^[0-9a-f]{40}$")
# 실험(experiment): 한 LoRA 의 다시 학습에서 설정 하나만 바꾼다. 바꿀 수 있는 설정은 이것뿐이다.
EXPERIMENT_SETTINGS = ("resolution",)
# 실험 이름은 폴더 이름에 들어가므로 글자, 숫자, 빼기표만 쓴다
EXPERIMENT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*$")


class LoraConfigError(ConfigError):
    """LoRA 설정 오류. ConfigError와 같이 file, field, problem을 가진다."""


def _check(cond, file, field, problem):
    # config.py의 _need와 같지만 LoraConfigError를 던진다
    if not cond:
        raise LoraConfigError(file, field, problem)


def _wrap(fn, *args):
    """config.py 도우미가 던진 ConfigError를 LoraConfigError로 바꿔 준다."""
    try:
        return fn(*args)
    except LoraConfigError:
        raise
    except ConfigError as e:
        raise LoraConfigError(e.file, e.field, e.problem) from e


def lora_id(vc, model):
    """LoRA 하나의 이름. 예: ("P-01", "9B") -> "P-01x9B"."""
    return "%sx%s" % (vc, model)


def _validate_captions(doc, file):
    caps, f = _wrap(_get, doc, "captions", file, "")
    _check(isinstance(caps, dict), file, f, "must be an object")
    _check(sorted(caps) == sorted(LORA_CHANGES), file, f,
           "must have exactly %s, got %s" % (list(LORA_CHANGES), sorted(caps)))
    for vc in LORA_CHANGES:
        for view in VIEWS:
            # 두 방향 캡션이 모두 있어야 한다
            text = _wrap(_str, caps[vc], view, file, "%s.%s" % (f, vc))
            field = "%s.%s.%s" % (f, vc, view)
            low = text.lower()
            for word in FORBIDDEN_CAPTION_WORDS:
                _check(word not in low, file, field, "must not name a surgery or procedure (%r)" % word)
            if view == "profile":
                _check("side view" in low, file, field, "profile caption must mention the side view")
        extra = sorted(set(caps[vc]) - set(VIEWS))
        _check(not extra, file, "%s.%s" % (f, vc), "unknown views %s" % extra)
    return caps


def _validate_models(doc, file):
    models, f = _wrap(_get, doc, "models", file, "")
    _check(isinstance(models, dict), file, f, "must be an object")
    _check(sorted(models) == sorted(MODEL_BASE_METHODS), file, f,
           "must have exactly %s, got %s" % (sorted(MODEL_BASE_METHODS), sorted(models)))
    for name, m in models.items():
        p = "%s.%s" % (f, name)
        _wrap(_str, m, "base_repo", file, p)
        _wrap(_str, m, "ai_toolkit_arch", file, p)
        rev = _wrap(_str, m, "base_revision", file, p)
        # 리비전은 고정된 40자리 16진수 (브랜치 이름 "main"은 안 됨)
        _check(bool(HEX40.match(rev)), file, p + ".base_revision", "must be a 40-character lowercase hex revision")
        base = _wrap(_str, m, "mac_base_method", file, p)
        _check(base == MODEL_BASE_METHODS[name], file, p + ".mac_base_method",
               "must be %r, got %r" % (MODEL_BASE_METHODS[name], base))
    return models


def _validate_settings(doc, file):
    settings, f = _wrap(_get, doc, "settings", file, "")
    _check(isinstance(settings, dict), file, f, "must be an object")
    for key in REQUIRED_SETTINGS:
        _check(key in settings, file, "%s.%s" % (f, key), "missing field")
    values = {}
    for key, s in settings.items():
        p = "%s.%s" % (f, key)
        v, vf = _wrap(_get, s, "value", file, p)
        _check(_is_num(v) and v > 0, file, vf, "must be a positive number")
        if key in INT_SETTINGS:
            _check(isinstance(v, int), file, vf, "must be a whole number")
        verified, bf = _wrap(_get, s, "verified", file, p)
        _check(isinstance(verified, bool), file, bf, "must be true or false")
        src = _wrap(_str, s, "settings_source", file, p)
        _check("https://" in src, file, p + ".settings_source", "must name the URL it was read at (or should be checked at)")
        # 출처에서 읽지 못한 값은 UNVERIFIED 표시가 있어야 한다
        if not verified:
            _check("UNVERIFIED" in src, file, p + ".settings_source", "an unverified setting must say UNVERIFIED")
        values[key] = v
    # 학습 중 저장 간격은 전체 단계 수보다 클 수 없다
    _check(values["checkpoint_interval"] <= values["steps"], file, f + ".checkpoint_interval",
           "must not be larger than steps")
    return values


def _validate_experiments(doc, file, lora_ids):
    """선택 항목 "experiments" 를 검사한다 -> {이름: {"lora": id, "settings": {설정: 값}}}.

    없으면 빈 dict. 각 실험은 있는 LoRA 하나를 가리키고, EXPERIMENT_SETTINGS 안의 설정만 바꾼다.
    값마다 출처 URL 이 있어야 하고, 출처에서 읽지 못한 값은 UNVERIFIED 표시가 있어야 한다 (settings 와 같은 규칙).
    """
    exps = doc.get("experiments")
    if exps is None:
        return {}
    _check(isinstance(exps, dict), file, "experiments", "must be an object")
    out = {}
    for name, e in exps.items():
        if name.startswith("_"):
            continue   # "_note" 같은 설명 칸은 건너뛴다
        p = "experiments.%s" % name
        _check(bool(EXPERIMENT_NAME.match(name)), file, p, "name may use only letters, digits and '-'")
        _check(isinstance(e, dict), file, p, "must be an object")
        lora = _wrap(_str, e, "lora", file, p)
        _check(lora in lora_ids, file, p + ".lora", "must be one of %s, got %r" % (lora_ids, lora))
        _wrap(_str, e, "purpose", file, p)
        settings, sf = _wrap(_get, e, "settings", file, p)
        _check(isinstance(settings, dict) and settings, file, sf, "must be a non-empty object")
        values = {}
        for key, s in settings.items():
            kp = "%s.%s" % (sf, key)
            _check(key in EXPERIMENT_SETTINGS, file, kp, "only %s may change in an experiment" % list(EXPERIMENT_SETTINGS))
            v, vf = _wrap(_get, s, "value", file, kp)
            # 지금 바꿀 수 있는 설정은 모두 양의 정수다
            _check(isinstance(v, int) and not isinstance(v, bool) and v > 0, file, vf, "must be a positive whole number")
            verified, bf = _wrap(_get, s, "verified", file, kp)
            _check(isinstance(verified, bool), file, bf, "must be true or false")
            src = _wrap(_str, s, "settings_source", file, kp)
            _check("https://" in src, file, kp + ".settings_source", "must name the URL it was read at (or should be checked at)")
            if not verified:
                _check("UNVERIFIED" in src, file, kp + ".settings_source", "an unverified setting must say UNVERIFIED")
            values[key] = v
        out[name] = {"lora": lora, "settings": values}
    return out


def validate_lora_config(doc, file="lora_config.json"):
    """설정 dict를 검사한다.

    -> {"captions": {vc: {"front": str, "profile": str}},
        "models": {"4B"|"9B": {"base_repo", "base_revision", "ai_toolkit_arch", "mac_base_method", ...}},
        "settings": {name: value}          (4B와 9B가 함께 쓰는 숫자 값만),
        "settings_detail": {name: {"value", "verified", "settings_source"}},
        "ai_toolkit_commit": str, "unit_cap": int, "max_retrains_per_lora": int,
        "lora_ids": ["P-01x4B", "P-01x9B", "P-03x4B", "P-03x9B"],
        "loras": {lora id: {"visible_change", "model", "base_repo", "base_revision",
                            "ai_toolkit_arch", "mac_base_method"}},
        "experiments": {name: {"lora": lora id, "settings": {name: value}}}   (없으면 {})}
    """
    _check(isinstance(doc, dict), file, "(file)", "must be a JSON object")
    caps = _validate_captions(doc, file)
    models = _validate_models(doc, file)
    values = _validate_settings(doc, file)
    commit = _wrap(_str, doc, "ai_toolkit_commit", file, "")
    _check(bool(HEX40.match(commit)), file, "ai_toolkit_commit", "must be a 40-character lowercase hex commit")
    cap, f = _wrap(_get, doc, "unit_cap", file, "")
    _check(_is_num(cap) and cap > 0, file, f, "must be a positive number")
    retrains, f = _wrap(_get, doc, "max_retrains_per_lora", file, "")
    _check(isinstance(retrains, int) and not isinstance(retrains, bool) and retrains >= 0, file, f,
           "must be a whole number 0 or more")

    # 보이는 변화 x 모델마다 LoRA 하나 (모두 4개)
    loras = {}
    for vc in LORA_CHANGES:
        for name in sorted(MODEL_BASE_METHODS):
            m = models[name]
            loras[lora_id(vc, name)] = {
                "visible_change": vc,
                "model": name,
                "base_repo": m["base_repo"],
                "base_revision": m["base_revision"],
                "ai_toolkit_arch": m["ai_toolkit_arch"],
                "mac_base_method": m["mac_base_method"],
            }
    experiments = _validate_experiments(doc, file, list(loras))
    return {
        "captions": {vc: {v: caps[vc][v] for v in VIEWS} for vc in LORA_CHANGES},
        "models": models,
        "settings": values,
        "settings_detail": doc["settings"],
        "ai_toolkit_commit": commit,
        "unit_cap": cap,
        "max_retrains_per_lora": retrains,
        "lora_ids": list(loras),
        "loras": loras,
        "experiments": experiments,
    }


def load_lora_config(path=None):
    """sim/lora_config.json(또는 주어진 경로)을 읽고 검사한 결과를 돌려준다."""
    p = Path(path) if path is not None else LORA_CONFIG_PATH
    return validate_lora_config(_wrap(_read_json, p), file=p.name)


def caption_for(vc, view, cfg=None):
    """보이는 변화와 방향의 학습 캡션. cfg를 안 주면 기본 파일을 읽는다."""
    if cfg is None:
        cfg = load_lora_config()
    _check(vc in cfg["captions"], "lora_config.json", "captions", "no caption for visible change %r" % (vc,))
    _check(view in VIEWS, "lora_config.json", "captions.%s" % vc, "unknown view %r" % (view,))
    return cfg["captions"][vc][view]

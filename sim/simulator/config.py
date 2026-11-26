"""설정 파일 4개(visible_changes, methods, cells, simulator_config)와 strings.json을 읽고 검사한다.

잘못된 값이 있으면 ConfigError를 던진다. 오류 문장에는 파일 이름과 잘못된 필드 경로가 들어간다.
예: "cells.json: cells[3].method: unknown method id 'ZZ'".
validate_* 함수는 이미 읽은 dict를 받으므로, 테스트는 파일 없이 고친 사본을 넣어 볼 수 있다.
"""
import json
import math
from pathlib import Path

from simulator import paths

# 스펙이 정한 얼굴 특징 값 (이 값만 허용)
TRAIT_VALUES = {
    "eyelid": ("monolid", "double"),
    "nose_bridge": ("low", "high"),
    "jaw": ("wide", "narrow"),
    "skin": ("lines", "smooth"),
    "lips": ("thin", "full"),
}
REGION_FORMS = ("polygons", "hull", "band", "minus")
# 얼굴 사진의 두 방향: 정면(front)과 90도 측면(profile, 오른쪽 가장자리를 바라봄). 기본은 언제나 "front".
VIEWS = ("front", "profile")
# v2 에서 더한 필드. 옛 모양의 설정(픽스처, 옛 작업 사본)은 이 필드가 아예 없어도 된다.
# 다만 한 파일 안에서 일부 항목에만 있으면 오류 (반쯤 고친 파일을 잡기 위해).
PROFILE_VC_FIELDS = ("profile_region", "profile_min_area_pct", "profile_max_area_pct", "profile_draft")
PROFILE_CELL_FIELDS = ("profile_edit_prompt", "profile_prompt_source", "dropped")
# 편집 LoRA 셀(ADR 0008)에만 있는 두 필드: 체크포인트 {folder, file} 와 강도(양수)
LORA_CELL_FIELDS = ("lora_checkpoint", "lora_strength")
LORA_CHECKPOINT_KEYS = ("folder", "file")
LORA_FILE_EXT = ".safetensors"
# LoRA 방법은 이 설정들이 바탕 방법(base_method)과 똑같아야 한다 (공정한 비교, ADR 0008)
LORA_SHARED_METHOD_KEYS = ("model_folder", "working_size", "steps", "guidance", "quantization",
                           "colour_match", "whole_photo")
LANDMARK_COUNT = 478
PROCESS_KINDS = ("in_process", "worker")

CONFIG_FILES = {
    "visible_changes": "visible_changes.json",
    "methods": "methods.json",
    "cells": "cells.json",
    "settings": "simulator_config.json",
}


class ConfigError(ValueError):
    """설정 오류. field에는 잘못된 필드 경로가 들어 있다."""

    def __init__(self, file, field, problem):
        self.file, self.field, self.problem = file, field, problem
        super().__init__("%s: %s: %s" % (file, field, problem))


# ---------- 작은 검사 도우미 ----------
def _is_int(v):
    # bool은 int의 한 종류라서 따로 뺀다
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return (isinstance(v, (int, float))) and not isinstance(v, bool)


def _need(cond, file, field, problem):
    if not cond:
        raise ConfigError(file, field, problem)


def _get(d, key, file, prefix):
    """필수 필드를 꺼낸다. 없으면 그 필드 이름으로 오류."""
    field = "%s.%s" % (prefix, key) if prefix else key
    _need(isinstance(d, dict) and key in d, file, field, "missing field")
    return d[key], field


def _str(d, key, file, prefix):
    v, field = _get(d, key, file, prefix)
    _need(isinstance(v, str) and v.strip() != "", file, field, "must be a non-empty string")
    return v


def _bool(d, key, file, prefix):
    v, field = _get(d, key, file, prefix)
    _need(isinstance(v, bool), file, field, "must be true or false")
    return v


def _read_json(path):
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ConfigError(path.name, "(file)", "not valid JSON: %s" % e) from e


def config_path(name, config_dir=None):
    """설정 파일 경로. config_dir가 없으면 sim/."""
    base = Path(config_dir) if config_dir is not None else paths.SIM_DIR
    return base / CONFIG_FILES[name]


# ---------- 부위(region) 검사 ----------
def _indices(v, file, field, min_len):
    _need(isinstance(v, list) and len(v) >= min_len, file, field, "must be a list of at least %d landmark indices" % min_len)
    for i, x in enumerate(v):
        _need(_is_int(x) and 0 <= x < LANDMARK_COUNT, file, "%s[%d]" % (field, i),
              "landmark index must be an integer 0..%d" % (LANDMARK_COUNT - 1))


def validate_region(region, file, field, allow_minus=True):
    """polygons / hull / band / minus 네 가지 모양만 허용한다. minus 안에는 minus를 넣을 수 없다."""
    _need(isinstance(region, dict), file, field, "must be an object")
    form = region.get("form")
    forms = REGION_FORMS if allow_minus else tuple(f for f in REGION_FORMS if f != "minus")
    _need(form in forms, file, field + ".form", "must be one of %s, got %r" % (list(forms), form))
    if form == "polygons":
        parts, f = _get(region, "parts", file, field)
        _need(isinstance(parts, list) and parts, file, f, "must be a non-empty list of polygons")
        for i, p in enumerate(parts):
            _indices(p, file, "%s[%d]" % (f, i), 3)
    elif form == "hull":
        idx, f = _get(region, "indices", file, field)
        _indices(idx, file, f, 3)
    elif form == "band":
        line, f = _get(region, "polyline", file, field)
        _indices(line, file, f, 2)
        w, f = _get(region, "width_frac_W", file, field)
        _need(_is_num(w) and 0 < w < 1, file, f, "must be a number between 0 and 1")
        side, f = _get(region, "side", file, field)
        _need(side == "inward", file, f, "only 'inward' is supported")
    else:  # minus: include 부분에서 exclude 부분을 뺀다
        inc, f = _get(region, "include", file, field)
        _need(isinstance(inc, list) and inc, file, f, "must be a non-empty list of regions")
        for i, r in enumerate(inc):
            validate_region(r, file, "%s[%d]" % (f, i), allow_minus=False)
        exc, f = _get(region, "exclude", file, field)
        _need(isinstance(exc, list), file, f, "must be a list of regions")
        for i, r in enumerate(exc):
            validate_region(r, file, "%s[%d]" % (f, i), allow_minus=False)


# ---------- visible_changes.json ----------
def validate_visible_changes(doc, file="visible_changes.json"):
    """-> {visible change id: entry}. 시작 특징 값, 부위 모양, 면적 범위를 검사한다."""
    vcs, _ = _get(doc, "visible_changes", file, "")
    _need(isinstance(vcs, dict) and vcs, file, "visible_changes", "must be a non-empty object")
    treatments = {}
    for vid, e in vcs.items():
        p = "visible_changes.%s" % vid
        _need(isinstance(e, dict), file, p, "must be an object")
        t = _str(e, "treatment", file, p)
        # 한 시술은 정확히 한 가지 보이는 변화로 보여준다
        _need(t not in treatments, file, p + ".treatment", "treatment %r already used by %s" % (t, treatments.get(t)))
        treatments[t] = vid
        for k in ("treatment_key", "name_key", "desc_key", "region_key", "reason_key"):
            _str(e, k, file, p)
        sf, f = _get(e, "starts_from", file, p)
        _need(isinstance(sf, dict), file, f, "must be an object {trait, value}")
        trait, ft = _get(sf, "trait", file, f)
        _need(trait in TRAIT_VALUES, file, ft, "unknown trait %r (allowed: %s)" % (trait, list(TRAIT_VALUES)))
        value, fv = _get(sf, "value", file, f)
        _need(value in TRAIT_VALUES[trait], file, fv,
              "bad trait value %r for %s (allowed: %s)" % (value, trait, list(TRAIT_VALUES[trait])))
        _bool(e, "trial", file, p)
        _bool(e, "draft", file, p)
        region, fr = _get(e, "region", file, p)
        validate_region(region, file, fr)
        lo, flo = _get(e, "min_area_pct", file, p)
        hi, fhi = _get(e, "max_area_pct", file, p)
        _need(_is_num(lo) and 0 < lo < 100, file, flo, "must be a number between 0 and 100")
        _need(_is_num(hi) and lo < hi <= 100, file, fhi, "must be a number above min_area_pct and at most 100")
    _validate_profile_fields(vcs, file)
    return vcs


def _validate_profile_fields(vcs, file):
    """측면 부위와 측면 면적 범위 (v2). 한 항목이라도 있으면 모든 보이는 변화에 다 있어야 한다."""
    has = [vid for vid, e in vcs.items() if any(k in e for k in PROFILE_VC_FIELDS)]
    if not has:
        return   # 옛 모양: 측면 필드가 하나도 없음
    for vid, e in vcs.items():
        p = "visible_changes.%s" % vid
        region, fr = _get(e, "profile_region", file, p)
        # 측면 부위도 정면과 같은 네 가지 모양만 허용
        validate_region(region, file, fr)
        lo, flo = _get(e, "profile_min_area_pct", file, p)
        hi, fhi = _get(e, "profile_max_area_pct", file, p)
        _need(_is_num(lo) and 0 < lo < 100, file, flo, "must be a number between 0 and 100")
        _need(_is_num(hi) and lo < hi <= 100, file, fhi,
              "must be a number above profile_min_area_pct and at most 100")
        _bool(e, "profile_draft", file, p)


# ---------- methods.json ----------
def validate_methods(doc, visible_changes=None, file="methods.json"):
    """-> {method id: entry}. visible_changes를 주면 warp 키도 알려진 보이는 변화인지 본다."""
    ms, _ = _get(doc, "methods", file, "")
    _need(isinstance(ms, dict) and ms, file, "methods", "must be a non-empty object")
    for mid, m in ms.items():
        p = "methods.%s" % mid
        _need(isinstance(m, dict), file, p, "must be an object")
        _str(m, "name_key", file, p)
        _str(m, "runner", file, p)
        proc, f = _get(m, "process", file, p)
        _need(proc in PROCESS_KINDS, file, f, "must be one of %s" % list(PROCESS_KINDS))
        folder, f = _get(m, "model_folder", file, p)
        if proc == "worker":
            # AI 방법은 sim/models/ 아래 로컬 폴더 이름이 꼭 있어야 한다 (경로 밖으로 나가면 안 됨)
            _need(isinstance(folder, str) and folder and "/" not in folder and ".." not in folder, file, f,
                  "a worker method must name one folder under sim/models/")
        else:
            _need(folder is None or isinstance(folder, str), file, f, "must be a folder name or null")
        ws, f = _get(m, "working_size", file, p)
        _need(_is_int(ws) and ws >= 64, file, f, "must be an integer of at least 64")
        steps, f = _get(m, "steps", file, p)
        _need(steps is None or (_is_int(steps) and steps > 0), file, f, "must be a positive integer or null")
        g, f = _get(m, "guidance", file, p)
        _need(g is None or _is_num(g), file, f, "must be a number or null")
        q, f = _get(m, "quantization", file, p)
        _need(q is None or isinstance(q, str), file, f, "must be a string or null")
        fe, f = _get(m, "feather_frac_of_W", file, p)
        if proc == "worker":
            _need(_is_num(fe) and 0 < fe <= 0.05, file, f, "a worker method requires a feather fraction in (0, 0.05]")
        else:
            _need(fe is None or (_is_num(fe) and 0 < fe <= 0.05), file, f, "must be in (0, 0.05] or null")
        for k in ("native_mask", "seeded", "deterministic", "uses_edit_prompt"):
            _bool(m, k, file, p)
        if "colour_match" in m:   # 선택: 합성 전에 모델 출력의 전체 색 이동을 없앤다 (2026-11-18)
            _need(isinstance(m["colour_match"], bool), file, p + ".colour_match", "must be true or false")
        if "whole_photo" in m:    # 선택 (ADR 0007): 사진 전체를 편집 결과로 쓴다 (부위 합성 없음, 드리프트는 기록만)
            _need(isinstance(m["whole_photo"], bool), file, p + ".whole_photo", "must be true or false")
        rl, f = _get(m, "run_locally", file, p)
        _need(rl is None or isinstance(rl, bool), file, f, "must be true, false or null (not measured yet)")
        if "warp" in m:
            warp = m["warp"]
            _need(isinstance(warp, dict) and warp, file, p + ".warp", "must be a non-empty object")
            for vid, w in warp.items():
                fw = "%s.warp.%s" % (p, vid)
                if visible_changes is not None:
                    _need(vid in visible_changes, file, fw, "unknown visible change id %r" % vid)
                _str(w, "kind", file, fw)
        if "profile_warp" in m:
            _validate_profile_warp(m, p, visible_changes, file)
    _validate_lora_methods(ms, file)
    return ms


def is_lora_method(m):
    """방법 항목이 편집 LoRA 방법(edit_lora: true)이면 True. 필드가 없으면 보통 방법."""
    return m.get("edit_lora") is True


def _validate_lora_methods(ms, file):
    """편집 LoRA 방법 (선택 필드 edit_lora, base_method).

    edit_lora 가 true 면 base_method 가 있어야 하고, 그 방법은 이미 있는 보통 방법(LoRA 아님)이어야 한다.
    모델 폴더, 크기, 단계 수, guidance, 양자화, 색 맞추기, 사진 전체 쓰기가 바탕 방법과 똑같아야 한다.
    edit_lora 가 없거나 false 면 base_method 를 쓰면 안 된다.
    """
    for mid, m in ms.items():
        p = "methods.%s" % mid
        if "edit_lora" in m:
            _need(isinstance(m["edit_lora"], bool), file, p + ".edit_lora", "must be true or false")
        if not is_lora_method(m):
            _need("base_method" not in m, file, p + ".base_method", "only an edit_lora method may name a base_method")
            continue
        base_id, f = _get(m, "base_method", file, p)
        _need(isinstance(base_id, str) and base_id in ms, file, f, "unknown method id %r" % (base_id,))
        _need(base_id != mid, file, f, "a method cannot be its own base_method")
        base = ms[base_id]
        _need(not is_lora_method(base), file, f, "base_method %s must not be an edit_lora method" % base_id)
        for k in LORA_SHARED_METHOD_KEYS:
            # 둘 다 없거나, 둘 다 같은 값이어야 한다 (bool 과 숫자가 섞이지 않게 타입도 본다)
            same = (k in m) == (k in base) and m.get(k) == base.get(k) \
                and isinstance(m.get(k), bool) == isinstance(base.get(k), bool)
            _need(same, file, "%s.%s" % (p, k), "must equal base_method %s (%r), got %r"
                  % (base_id, base.get(k), m.get(k)))


def _validate_profile_warp(m, p, visible_changes, file):
    """방법 A 의 측면 워프 (v2): 정면 워프가 있는 보이는 변화마다 하나씩, 각각 kind 가 있다."""
    pw = m["profile_warp"]
    f = p + ".profile_warp"
    _need(isinstance(pw, dict) and pw, file, f, "must be a non-empty object")
    for vid, w in pw.items():
        fw = "%s.%s" % (f, vid)
        if visible_changes is not None:
            _need(vid in visible_changes, file, fw, "unknown visible change id %r" % vid)
        _need(isinstance(w, dict), file, fw, "must be an object")
        _str(w, "kind", file, fw)
        if "draft" in w:
            _need(isinstance(w["draft"], bool), file, fw + ".draft", "must be true or false")
    if "warp" in m:
        # 정면 워프와 측면 워프는 같은 보이는 변화들을 다룬다
        _need(set(pw) == set(m["warp"]), file, f,
              "must list the same visible changes as warp (%s)" % sorted(m["warp"]))


# ---------- cells.json ----------
def validate_cells(doc, visible_changes, methods, file="cells.json"):
    """-> 셀 목록. 보이는 변화 id와 방법 id가 알려진 것인지, 버전과 고정 상태가 맞는지 본다."""
    cells, _ = _get(doc, "cells", file, "")
    _need(isinstance(cells, list) and cells, file, "cells", "must be a non-empty list")
    seen = set()
    for i, c in enumerate(cells):
        p = "cells[%d]" % i
        _need(isinstance(c, dict), file, p, "must be an object")
        vid, f = _get(c, "visible_change", file, p)
        _need(vid in visible_changes, file, f, "unknown visible change id %r" % vid)
        mid, f = _get(c, "method", file, p)
        _need(mid in methods, file, f, "unknown method id %r" % mid)
        cid, f = _get(c, "cell", file, p)
        _need(cid == "%s.%s" % (vid, mid), file, f, "must be '%s.%s'" % (vid, mid))
        ver, f = _get(c, "version", file, p)
        _need(_is_int(ver) and ver >= 1, file, f, "must be an integer of at least 1")
        key = (vid, mid, ver)
        _need(key not in seen, file, f, "duplicate cell %s version %d" % (cid, ver))
        seen.add(key)
        m = methods[mid]
        ep, f = _get(c, "edit_prompt", file, p)
        if m["uses_edit_prompt"]:
            _need(isinstance(ep, str) and ep.strip(), file, f, "method %s requires a non-empty edit prompt" % mid)
        else:
            _need(ep is None, file, f, "method %s uses no edit prompt; must be null" % mid)
        # 워프 방법(A)은 그 보이는 변화의 워프 설정이 있어야 한다
        if "warp" in m:
            _need(vid in m["warp"], file, p + ".method", "method %s has no warp for %s" % (mid, vid))
        frozen = _bool(c, "frozen", file, p)
        fa, f = _get(c, "frozen_at", file, p)
        if frozen:
            _need(isinstance(fa, str) and fa, file, f, "a frozen cell must record frozen_at")
        else:
            _need(fa is None, file, f, "must be null while the cell is not frozen")
        _validate_lora_cell(c, m, mid, frozen, file, p)
    _validate_profile_cells(cells, methods, file)
    return cells


def _plain_name(v):
    """폴더나 파일 이름 하나인지: 빈 값, 앞뒤 공백, 경로 구분자, '..', 절대 경로는 안 된다."""
    return (isinstance(v, str) and v != "" and v == v.strip() and "/" not in v and "\\" not in v
            and ".." not in v and v != "." and ":" not in v)


def lora_checkpoint_problem(v):
    """LoRA 체크포인트 값이 맞으면 None, 틀리면 무엇이 틀렸는지 문장. null(None)도 맞는 값이다."""
    if v is None:
        return None
    if not isinstance(v, dict) or set(v) != set(LORA_CHECKPOINT_KEYS):
        return "must be null or an object with exactly %s" % list(LORA_CHECKPOINT_KEYS)
    if not _plain_name(v["folder"]):
        return "folder must be one plain folder name under sim/models/"
    f = v["file"]
    if not (_plain_name(f) and f.endswith(LORA_FILE_EXT) and len(f) > len(LORA_FILE_EXT)):
        return "file must be a plain %s file name" % LORA_FILE_EXT
    return None


def lora_strength_problem(v):
    """LoRA 강도 값이 맞으면 None, 틀리면 문장. null 또는 유한한 양수만 된다 (true/false, 0, 음수, 글자 안 됨)."""
    if v is None:
        return None
    if not (_is_num(v) and math.isfinite(v) and v > 0):
        return "must be null or a positive number"
    return None


def _validate_lora_cell(c, m, mid, frozen, file, p):
    """LoRA 방법 셀: lora_checkpoint, lora_strength 가 꼭 있다 (고정 전에는 null 가능, 고정되면 둘 다 값).
    다른 방법 셀: 두 필드가 아예 없어야 한다."""
    if not is_lora_method(m):
        for k in LORA_CELL_FIELDS:
            _need(k not in c, file, "%s.%s" % (p, k), "method %s uses no edit LoRA; this field is not allowed" % mid)
        return
    ck, f = _get(c, "lora_checkpoint", file, p)
    problem = lora_checkpoint_problem(ck)
    _need(problem is None, file, f, problem)
    st, fs = _get(c, "lora_strength", file, p)
    problem = lora_strength_problem(st)
    _need(problem is None, file, fs, problem)
    if frozen:
        # 고정된 LoRA 셀은 체크포인트와 강도가 정해져 있어야 한다
        _need(ck is not None, file, f, "a frozen LoRA cell must name its checkpoint")
        _need(st is not None, file, fs, "a frozen LoRA cell must set its strength")


def _validate_profile_cells(cells, methods, file):
    """측면 편집 지시문과 dropped (v2). 한 셀이라도 있으면 모든 셀에 다 있어야 한다."""
    if not any(k in c for c in cells for k in PROFILE_CELL_FIELDS):
        return   # 옛 모양: v2 필드가 하나도 없음
    for i, c in enumerate(cells):
        p = "cells[%d]" % i
        m = methods[c["method"]]
        ep, f = _get(c, "profile_edit_prompt", file, p)
        src, fs = _get(c, "profile_prompt_source", file, p)
        if m["uses_edit_prompt"]:
            # AI 방법: 정면과 측면 지시문이 둘 다 있어야 한다 (정면은 위에서 이미 검사)
            _need(isinstance(ep, str) and ep.strip(), file, f,
                  "method %s requires a non-empty profile edit prompt" % c["method"])
            _need(isinstance(src, str) and src.strip(), file, fs, "must name where the profile prompt came from")
        else:
            # 방법 A 는 지시문을 쓰지 않는다
            _need(ep is None, file, f, "method %s uses no edit prompt; must be null" % c["method"])
            _need(src is None, file, fs, "method %s uses no edit prompt; must be null" % c["method"])
        dropped = _bool(c, "dropped", file, p)
        # 제외된 셀은 절대 고정될 수 없다 (실행도, 사용자에게 보이는 일도 없다)
        _need(not (dropped and c["frozen"]), file, p + ".dropped", "a dropped cell can never be frozen")


# ---------- simulator_config.json ----------
def validate_settings(doc, file="simulator_config.json"):
    """-> 공통 설정 dict."""
    def num(key, lo, hi, integer=False):
        v, f = _get(doc, key, file, "")
        ok = (_is_int(v) if integer else _is_num(v)) and lo <= v <= hi
        _need(ok, file, f, "must be a%s number in [%s, %s]" % ("n integer" if integer else "", lo, hi))
    num("face_input_size", 64, 8192, integer=True)
    num("detector_max_faces", 2, 10, integer=True)
    num("frontal_limit_frac_W", 0.0001, 0.5)
    num("D_frac_of_W", 0.0001, 0.5)
    num("drift_tolerance_mean_abs", 0, 255)
    num("swap_start_limit_mb", 1, 1e7)
    num("base_seed", 0, 2 ** 32 - 1, integer=True)
    num("shuffle_seed", 0, 2 ** 32 - 1, integer=True)
    if "colour_ring_frac_of_W" in doc:   # 선택: 색 맞추기 띠 폭 (없으면 compose 의 기본값 0.05)
        num("colour_ring_frac_of_W", 0.005, 0.5)
    _validate_profile_settings(doc, file, num)
    _validate_real_face_settings(doc, file)
    ml, f = _get(doc, "measure_limits", file, "")
    _need(isinstance(ml, dict), file, f, "must be an object")
    for k in ("slow_s", "swap_growth_mb"):
        v, fk = _get(ml, k, file, f)
        _need(_is_num(v) and v > 0, file, fk, "must be a positive number")
    return doc


def _validate_profile_settings(doc, file, num):
    """v2 설정: 조정 얼굴, 측면 검사 기준(초안), 측면 시드 차이, 측면 넓히기 비율(초안).
    옛 설정 파일에는 하나도 없을 수 있다. 하나라도 있으면 넷 다 있어야 한다."""
    keys = ("tuning_face", "profile_limit_frac", "profile_seed_offset", "profile_widen_frac_of_W")
    if not any(k in doc for k in keys):
        return
    tf, f = _get(doc, "tuning_face", file, "")
    _need(isinstance(tf, str) and tf.strip() != "" and "/" not in tf and ".." not in tf, file, f,
          "must be a face id such as 'face-05'")
    num("profile_limit_frac", 0.0001, 1.0)
    num("profile_widen_frac_of_W", 0.0001, 0.5)
    off, f = _get(doc, "profile_seed_offset", file, "")
    _need(_is_int(off) and off != 0, file, f, "must be a non-zero integer")
    # 측면 시드 = base_seed + 차이, 다시 시도 = 그 + 1. 둘 다 시드 범위 안이어야 한다
    seed = doc["base_seed"] + off
    _need(0 <= seed and seed + 1 <= 2 ** 32 - 1, file, f, "base_seed + profile_seed_offset (+1) must be a valid seed")
    # 앞면 시드(base_seed, base_seed + 1)와 겹치면 안 된다
    _need(off not in (-1, 1), file, f, "must keep the profile seeds apart from base_seed and its retry")


# 실제 인물 얼굴 설정 (ADR 0017). 셋 다 없어도 된다 (옛 설정 파일, 커밋된 템플릿).
SHOW_REAL_FACES = "show_real_faces"          # 켜면 시뮬레이터 얼굴 목록에 실제 인물 얼굴을 보인다 (기본 false)
REAL_RUN_MINUTES = "real_run_minutes"        # 얼굴 하나를 만드는 데 잰 분 (숫자, 아직 안 쟀으면 null)
REAL_OVERRIDE_CELLS = "real_override_cells"  # 작업 사본에만: {얼굴 id: {보이는 변화 id: 셀 id}}
REAL_SETTING_DEFAULTS = {SHOW_REAL_FACES: False, REAL_RUN_MINUTES: None, REAL_OVERRIDE_CELLS: {}}


def _validate_real_face_settings(doc, file):
    """실제 인물 얼굴 설정 검사. 있을 때만 본다 (없으면 기본값: 끔, null, 덮어쓰기 없음).

    real_override_cells 안에서 "_" 로 시작하는 키는 메모(_note)로 보고 건너뛴다.
    """
    if SHOW_REAL_FACES in doc:
        _bool(doc, SHOW_REAL_FACES, file, "")
    if REAL_RUN_MINUTES in doc:
        v = doc[REAL_RUN_MINUTES]
        _need(v is None or (_is_num(v) and 0 < v <= 24 * 60), file, REAL_RUN_MINUTES,
              "must be null or a number of minutes in (0, 1440]")
    if REAL_OVERRIDE_CELLS in doc:
        ov = doc[REAL_OVERRIDE_CELLS]
        _need(isinstance(ov, dict), file, REAL_OVERRIDE_CELLS,
              "must be an object {face id: {visible change id: cell id}}")
        for fid, per in ov.items():
            if fid.startswith("_"):
                continue
            f = "%s.%s" % (REAL_OVERRIDE_CELLS, fid)
            _need(isinstance(per, dict), file, f, "must be an object {visible change id: cell id}")
            for vc_id, cell_id in per.items():
                if vc_id.startswith("_"):
                    continue
                _need(isinstance(cell_id, str) and cell_id.strip() != "", file, "%s.%s" % (f, vc_id),
                      "must be a cell id such as 'P-03.FLUX3K'")


def show_real_faces(settings):
    """실제 인물 얼굴을 보일지 (설정에 없으면 False). 정확히 true 일 때만 켜진다."""
    return settings.get(SHOW_REAL_FACES) is True


def real_run_minutes(settings):
    """얼굴 하나에 걸리는 분 (설정에 없거나 null 이면 None)."""
    return settings.get(REAL_RUN_MINUTES)


def real_override_cells(settings, face_id):
    """그 실제 인물 얼굴의 덮어쓰기 셀 {보이는 변화 id: 셀 id} (없으면 빈 dict). 메모 키("_...")는 뺀다."""
    per = (settings.get(REAL_OVERRIDE_CELLS) or {}).get(face_id) or {}
    return {k: v for k, v in per.items() if not k.startswith("_")}


# ---------- strings.json ----------
def load_strings(path=None):
    """-> {"ko": {...}, "en": {...}} (sim/strings.json)."""
    return _read_json(path if path is not None else paths.SIM_DIR / "strings.json")


def referenced_string_keys(visible_changes, methods):
    """설정 파일이 가리키는 문자열 키 목록 (중복 없이, 정렬)."""
    keys = set()
    for e in visible_changes.values():
        keys.update(e[k] for k in ("treatment_key", "name_key", "desc_key", "region_key", "reason_key"))
    keys.update(m["name_key"] for m in methods.values())
    return sorted(keys)


def check_string_keys(keys, strings, file="strings.json"):
    """모든 키가 ko와 en에 비어 있지 않은 값으로 있어야 한다."""
    for lang in ("ko", "en"):
        table = strings.get(lang, {})
        for k in keys:
            v = table.get(k)
            _need(isinstance(v, (str, list)) and len(v) > 0, file, "%s.%s" % (lang, k), "missing or empty string")


# ---------- 파일에서 읽기 ----------
def load_visible_changes(path=None):
    p = Path(path) if path is not None else config_path("visible_changes")
    return validate_visible_changes(_read_json(p), file=p.name)


def load_methods(path=None, visible_changes=None):
    p = Path(path) if path is not None else config_path("methods")
    return validate_methods(_read_json(p), visible_changes, file=p.name)


def load_cells(path=None, visible_changes=None, methods=None):
    """visible_changes, methods를 안 주면 기본 파일에서 읽는다."""
    if visible_changes is None:
        visible_changes = load_visible_changes()
    if methods is None:
        methods = load_methods(visible_changes=visible_changes)
    p = Path(path) if path is not None else config_path("cells")
    return validate_cells(_read_json(p), visible_changes, methods, file=p.name)


def load_settings(path=None):
    """설정 파일을 읽고 검사한다. 실제 인물 얼굴 설정이 없으면 기본값을 채운다
    (show_real_faces false, real_run_minutes null, real_override_cells {})."""
    p = Path(path) if path is not None else config_path("settings")
    doc = validate_settings(_read_json(p), file=p.name)
    for k, v in REAL_SETTING_DEFAULTS.items():
        doc.setdefault(k, dict(v) if isinstance(v, dict) else v)
    return doc


def load_all(config_dir=None, strings_path=None):
    """네 설정 파일과 strings.json을 함께 읽고, 서로의 참조와 문자열 키까지 검사한다.

    -> {"visible_changes": {id: entry}, "methods": {id: entry}, "cells": [cell...],
        "settings": dict, "strings": {"ko":..., "en":...}}
    """
    vcs = load_visible_changes(config_path("visible_changes", config_dir))
    ms = load_methods(config_path("methods", config_dir), vcs)
    cells = load_cells(config_path("cells", config_dir), vcs, ms)
    settings = load_settings(config_path("settings", config_dir))
    strings = load_strings(strings_path)
    check_string_keys(referenced_string_keys(vcs, ms), strings)
    return {"visible_changes": vcs, "methods": ms, "cells": cells, "settings": settings, "strings": strings}

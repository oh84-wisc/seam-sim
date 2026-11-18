"""설정 파일 4개(visible_changes, methods, cells, simulator_config)와 strings.json을 읽고 검사한다.

잘못된 값이 있으면 ConfigError를 던진다. 오류 문장에는 파일 이름과 잘못된 필드 경로가 들어간다.
예: "cells.json: cells[3].method: unknown method id 'ZZ'".
validate_* 함수는 이미 읽은 dict를 받으므로, 테스트는 파일 없이 고친 사본을 넣어 볼 수 있다.
"""
import json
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
    return vcs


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
    return ms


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
    return cells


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
    ml, f = _get(doc, "measure_limits", file, "")
    _need(isinstance(ml, dict), file, f, "must be an object")
    for k in ("slow_s", "swap_growth_mb"):
        v, fk = _get(ml, k, file, f)
        _need(_is_num(v) and v > 0, file, fk, "must be a positive number")
    return doc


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
    p = Path(path) if path is not None else config_path("settings")
    return validate_settings(_read_json(p), file=p.name)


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

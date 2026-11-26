"""특징 고르기 표(pick table)를 읽고 검사하고, 고른 값(trait picks)을 다룬다.

표는 sim/builder_config.json 하나에 있다 (주인이 읽고 승인하는 파일, 승인 전에는 status DRAFT).
- load_table(): 파일을 읽고 검사한다. 잘못된 곳이 있으면 BuilderConfigError (필드 경로를 알려 준다).
- defaults(): 특징마다 기본값 하나.
- normalise(picks): 빠진 특징은 기본값으로 채우고, 모르는 특징/값은 오류.
- traits_for(picks): 등록부 얼굴과 같은 모양의 traits dict (고른 값이 정한 특징만, confirmed: true).
- fit_preview(picks, visible_changes): 기존 fit 모듈(fit.py, 바꾸지 않음)의 결과 그대로.

고른 값 모양: {"gender": "woman", "nose": "aquiline", ...} (특징 id -> 값 id).
맞음(fit)은 '보여 줄 차이가 있는지'만 뜻한다. 누군가에게 시술이 필요하다는 뜻이 아니다.
"""
import json
from pathlib import Path

from simulator import config as sim_config
from simulator import fit as sim_fit
from simulator import paths

CONFIG_FILE = "builder_config.json"
# 표에 있어야 하는 특징과 그 순서 (스펙이 정한 순서)
TRAIT_ORDER = ("gender", "age_band", "hairstyle", "body_build", "eyelid", "nose", "jaw", "skin", "lips",
               "face_shape")
SLOTS = ("person", "face")
FIX_LINE_IDS = ("not_90_degrees", "wrong_direction", "trait_wrong", "different_person", "more_than_one_face",
                "face_too_small")
# 맞음 규칙이 읽는 다섯 특징과 그 값 (등록부와 같은 이름, simulator/config.py 에서 가져온다)
FIT_TRAITS = sim_config.TRAIT_VALUES


class BuilderConfigError(ValueError):
    """표가 잘못되었을 때. field 에 잘못된 필드 경로가 들어 있다 (예: traits.nose.values[2].front)."""

    def __init__(self, field, message, file=CONFIG_FILE):
        self.field = field
        super().__init__("%s: %s: %s" % (file, field, message))


class PickError(ValueError):
    """고른 값이 표에 없을 때 (모르는 특징, 모르는 값)."""


def config_path():
    return paths.SIM_DIR / CONFIG_FILE


def _need(ok, field, message):
    if not ok:
        raise BuilderConfigError(field, message)


def _text(v):
    return isinstance(v, str) and v.strip() != ""


def validate_table(doc):
    """이미 읽은 표(dict)를 검사하고 그대로 돌려준다. 테스트는 고친 사본을 넣어 볼 수 있다."""
    _need(isinstance(doc, dict), "", "must be a JSON object")
    _need(doc.get("status") in ("DRAFT", "APPROVED"), "status", "must be DRAFT or APPROVED")
    traits = doc.get("traits")
    _need(isinstance(traits, dict), "traits", "must be an object")
    # 특징 목록과 순서가 스펙과 똑같아야 한다
    _need(tuple(traits) == TRAIT_ORDER, "traits", "traits must be exactly %s in this order" % ", ".join(TRAIT_ORDER))
    for tid, t in traits.items():
        base = "traits.%s" % tid
        _need(isinstance(t, dict), base, "must be an object")
        _need(_text(t.get("name_key")), base + ".name_key", "missing or empty")
        _need(t.get("slot") in SLOTS, base + ".slot", "must be person or face")
        values = t.get("values")
        _need(isinstance(values, list) and len(values) >= 2, base + ".values", "must list at least two values")
        seen = set()
        n_default = 0
        for i, v in enumerate(values):
            f = "%s.values[%d]" % (base, i)
            _need(isinstance(v, dict), f, "must be an object")
            _need(_text(v.get("id")), f + ".id", "missing or empty")
            _need(v["id"] not in seen, f + ".id", "duplicate value id %r" % v["id"])
            seen.add(v["id"])
            for k in ("name_key", "front", "profile"):
                _need(_text(v.get(k)), "%s.%s" % (f, k), "missing or empty")
            # 측면 문구는 언제나 "same ..." 모양
            _need(v["profile"].startswith("same "), f + ".profile", "must start with 'same '")
            for k in ("icon_key", "warning_key"):
                if k in v:
                    _need(_text(v[k]), "%s.%s" % (f, k), "must be a non-empty string when given")
            _need(isinstance(v.get("default"), bool), f + ".default", "must be true or false")
            n_default += 1 if v["default"] else 0
            _check_fit_effect(v.get("fit", "missing"), f + ".fit")
            if tid == "gender":
                _need(_text(v.get("possessive")), f + ".possessive", "missing or empty")
        # 특징마다 기본값은 정확히 하나
        _need(n_default == 1, base + ".values", "must have exactly one default (found %d)" % n_default)
    _check_person_rule(doc, traits)
    face_order = doc.get("face_order")
    face_traits = [tid for tid, t in traits.items() if t["slot"] == "face"]
    _need(isinstance(face_order, list) and sorted(face_order) == sorted(face_traits) and
          len(set(face_order)) == len(face_order), "face_order", "must list every face-slot trait once")
    scenes = doc.get("scenes")
    _need(isinstance(scenes, list) and len(scenes) >= 3, "scenes", "must list at least three scenes")
    ids = set()
    for i, s in enumerate(scenes):
        f = "scenes[%d]" % i
        _need(isinstance(s, dict) and _text(s.get("id")) and _text(s.get("text")), f, "needs id and text")
        _need(s["id"] not in ids, f + ".id", "duplicate scene id %r" % s["id"])
        ids.add(s["id"])
    _need(_text(doc.get("framing_phrase")), "framing_phrase", "missing or empty")
    fix = doc.get("fix_lines")
    _need(isinstance(fix, dict) and set(fix) == set(FIX_LINE_IDS), "fix_lines",
          "must have exactly these ids: %s" % ", ".join(FIX_LINE_IDS))
    for k, line in fix.items():
        _need(_text(line), "fix_lines.%s" % k, "missing or empty")
    return doc


def _check_fit_effect(eff, field):
    # 맞음 효과: null(효과 없음) 이거나 {trait: 다섯 특징 중 하나, value: 그 특징의 등록부 값}
    if eff is None:
        return
    _need(isinstance(eff, dict) and set(eff) == {"trait", "value"}, field,
          "must be null or {trait, value}")
    _need(eff["trait"] in FIT_TRAITS, field + ".trait", "must be one of %s" % ", ".join(FIT_TRAITS))
    _need(eff["value"] in FIT_TRAITS[eff["trait"]], field + ".value",
          "must be one of %s" % ", ".join(FIT_TRAITS[eff["trait"]]))


def _check_person_rule(doc, traits):
    rule = doc.get("person_rule")
    _need(isinstance(rule, dict), "person_rule", "must be an object")
    order = rule.get("order")
    person_traits = [tid for tid, t in traits.items() if t["slot"] == "person"]
    _need(isinstance(order, list) and sorted(order) == sorted(person_traits) and len(set(order)) == len(order),
          "person_rule.order", "must list every person-slot trait once")
    _need(_text(rule.get("possessive_placeholder")), "person_rule.possessive_placeholder", "missing or empty")


def load_table(path=None):
    """표 파일을 읽고 검사해서 돌려준다."""
    p = Path(path) if path is not None else config_path()
    return validate_table(json.loads(p.read_text(encoding="utf-8")))


def _table(table):
    return table if table is not None else load_table()


def value_entry(table, trait_id, value_id):
    """표에서 한 값의 항목을 찾는다. 없으면 PickError."""
    t = table["traits"].get(trait_id)
    if t is None:
        raise PickError("unknown trait %r" % trait_id)
    for v in t["values"]:
        if v["id"] == value_id:
            return v
    raise PickError("unknown value %r for trait %r" % (value_id, trait_id))


def defaults(table=None):
    """특징마다 기본값: {특징 id: 값 id}, 표의 특징 순서대로."""
    table = _table(table)
    return {tid: next(v["id"] for v in t["values"] if v["default"]) for tid, t in table["traits"].items()}


def normalise(picks, table=None):
    """고른 값을 확인하고 빠진 특징은 기본값으로 채운다.

    -> {특징 id: 값 id} (모든 특징, 표의 순서). 모르는 특징이나 값이면 PickError.
    """
    table = _table(table)
    picks = {} if picks is None else picks
    if not isinstance(picks, dict):
        raise PickError("picks must be an object of trait id -> value id")
    for tid, vid in picks.items():
        value_entry(table, tid, vid)          # 없는 특징/값이면 여기서 오류
    out = defaults(table)
    out.update(picks)
    return {tid: out[tid] for tid in table["traits"]}


def traits_for(picks, table=None):
    """고른 값 -> 등록부 얼굴과 같은 모양의 traits.

    -> {"eyelid": {"value": "monolid", "confirmed": True}, "nose_bridge": {...}, ...}
    맞음 효과가 있는 값이 정한 특징만 들어가고, 모두 confirmed: True (사용자가 고르고 얼굴 확인이 확인한 값).
    """
    table = _table(table)
    full = normalise(picks, table)
    out = {}
    for tid, vid in full.items():
        eff = value_entry(table, tid, vid)["fit"]
        if eff is not None:
            out[eff["trait"]] = {"value": eff["value"], "confirmed": True}
    return out


def fit_preview(picks, visible_changes, table=None):
    """만들기 전에 보여 줄 맞음 미리보기: 기존 fit.fit() 결과 그대로 ({treatment id: {...}})."""
    return sim_fit.fit({"traits": traits_for(picks, table)}, visible_changes)


def warnings_for(picks, table=None):
    """고른 값 가운데 주의 문구가 있는 것: [{"trait", "value", "warning_key"}] (표의 순서)."""
    table = _table(table)
    out = []
    for tid, vid in normalise(picks, table).items():
        key = value_entry(table, tid, vid).get("warning_key")
        if key:
            out.append({"trait": tid, "value": vid, "warning_key": key})
    return out

"""채팅 에이전트 설정 파일들을 읽고 검사한다 (네트워크 없음).

파일 (모두 sim/ 아래, git에 올라간다):
- agent_config.json         모델, 요금, 상한, 도구 호출 수, 경로 라벨 등
- prompts.json              모델 호출마다 쓰는 지시문 (코드 안에 두지 않는다)
- source_list.json          승인된 출처 목록 (원문은 <데이터 루트>/agent/sources/ 에, git 무시)
- placeholders.json         보이는 변화 id -> 임시 예시 그림 id (주인이 채운다)
- demo_accounts.example.json  가상의 예시 계정 2-3개

잘못된 값이 있으면 시뮬레이터와 같은 ConfigError를 던진다. 오류 문장에는 파일 이름과 필드 경로가 들어간다.
예: "agent_config.json: rates_usd_per_million.input: missing field".
validate_* 함수는 이미 읽은 dict를 받으므로, 테스트는 파일 없이 고친 사본을 넣어 볼 수 있다.
"""
import json
import re
from datetime import date
from pathlib import Path

from simulator import paths as sim_paths
from simulator.config import ConfigError, load_strings, load_visible_changes

from agent import paths as agent_paths

AGENT_FILES = {
    "config": "agent_config.json",
    "prompts": "prompts.json",
    "sources": "source_list.json",
    "placeholders": "placeholders.json",
    "demo_accounts": "demo_accounts.example.json",
}

# 스펙이 정한 고정 값 (설정 파일은 이 값들만 쓸 수 있다)
ROUTE_LABELS = ("answer", "idk", "refuse", "safety", "crisis", "offer_illustration", "suggest_handoff",
                "consult_notes", "profile_check", "error")
SAFETY_CLASSES = ("none", "possible_minor", "appearance_distress", "possible_self_harm")
# face_check: 얼굴 만들기 에이전트 반복(얼굴 확인), illustration_check: 만든 얼굴 예시 그림 자동 확인 (ADR 0016)
CALL_TYPES = ("safety_check", "agent_turn", "citation_check", "profile_check", "handoff_summary",
              "consult_notes", "count_tokens", "face_check", "illustration_check")
PROFILE_FIELDS = ("surgeries", "allergies", "illnesses", "medicines", "smoking", "pregnancy", "note")
CLINICIAN_TOPICS = ("cost", "recovery", "side_effects", "booking", "other")
PROFILE_FINDINGS = ("none_with_text", "not_answered", "contradiction", "check_unavailable")
PROMPT_NAMES = ("safety_check", "agent_system", "safety_path", "citation_check", "citation_retry_note",
                "cutoff_retry_note", "profile_check", "handoff_summary", "consult_notes")
# 지시문 안에 반드시 있어야 하는 자리표시 (코드가 채운다)
PROMPT_SLOTS = {"citation_retry_note": ("{sentences}",)}
EFFORT_VALUES = ("low", "medium", "high", "xhigh", "max")
# 계정 id와 예시 그림 id 모양 (안전한 글자만)
ACCOUNT_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
ILLUSTRATION_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
MIN_PASSWORD = 8
ADULT_AGE = 19
EXAMPLE_LABEL = "(예시)"


# ---------- 작은 검사 도우미 ----------
def _need(cond, file, field, problem):
    if not cond:
        raise ConfigError(file, field, problem)


def _is_int(v):
    # bool은 int의 한 종류라서 따로 뺀다
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _get(d, key, file, prefix=""):
    """필수 필드를 꺼낸다. 없으면 그 필드 이름으로 오류."""
    field = "%s.%s" % (prefix, key) if prefix else key
    _need(isinstance(d, dict) and key in d, file, field, "missing field")
    return d[key], field


def _str(d, key, file, prefix=""):
    v, field = _get(d, key, file, prefix)
    _need(isinstance(v, str) and v.strip() != "", file, field, "must be a non-empty string")
    return v


def _num(d, key, file, lo, hi, integer=False, prefix=""):
    """lo 초과(lo는 포함하지 않음) hi 이하 숫자."""
    v, field = _get(d, key, file, prefix)
    ok = (_is_int(v) if integer else _is_num(v)) and lo < v <= hi
    _need(ok, file, field, "must be a%s number above %s and at most %s" % ("n integer" if integer else "", lo, hi))
    return v


def _str_list(d, key, file, prefix="", allow_empty=False):
    v, field = _get(d, key, file, prefix)
    _need(isinstance(v, list) and (allow_empty or v), file, field,
          "must be a%s list of strings" % ("" if allow_empty else " non-empty"))
    for i, x in enumerate(v):
        _need(isinstance(x, str) and x.strip(), file, "%s[%d]" % (field, i), "must be a non-empty string")
    _need(len(set(v)) == len(v), file, field, "has duplicate values")
    return v


def _read_json(path):
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ConfigError(path.name, "(file)", "not valid JSON: %s" % e) from e


def _iso_date(v, file, field):
    _need(isinstance(v, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", v), file, field, "must be a date YYYY-MM-DD")
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise ConfigError(file, field, "must be a real date YYYY-MM-DD") from None


def age_on(birth, today):
    """만 나이: 올해 생일이 아직 안 지났으면 한 살 뺀다."""
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def config_path(name, config_dir=None):
    """에이전트 설정 파일 경로. config_dir가 없으면 sim/."""
    base = Path(config_dir) if config_dir is not None else sim_paths.SIM_DIR
    return base / AGENT_FILES[name]


# ---------- agent_config.json ----------
def validate_agent_config(doc, file="agent_config.json"):
    """-> 설정 dict (그대로). 요금, 상한, 라벨, 주제 키워드 등을 검사한다."""
    _need(isinstance(doc, dict), file, "(file)", "must be a JSON object")
    _str(doc, "model", file)

    # 호출 종류: 스펙이 정한 이름만
    calls = _str_list(doc, "call_types", file)
    for i, c in enumerate(calls):
        _need(c in CALL_TYPES, file, "call_types[%d]" % i, "unknown call type %r (allowed: %s)" % (c, list(CALL_TYPES)))

    # 노력(effort): 호출 종류마다 low/medium/... 또는 null(모델 기본값)
    eff, f = _get(doc, "effort", file)
    _need(isinstance(eff, dict), file, f, "must be an object {call type: effort or null}")
    for k, v in eff.items():
        _need(k in calls, file, "%s.%s" % (f, k), "unknown call type")
        _need(v is None or v in EFFORT_VALUES, file, "%s.%s" % (f, k),
              "must be null or one of %s" % list(EFFORT_VALUES))
    for k in ("safety_check", "agent_turn", "citation_check", "profile_check"):
        _get(eff, k, file, f)

    mt, f = _get(doc, "max_tokens", file)
    _need(isinstance(mt, dict) and mt, file, f, "must be an object {call type: max tokens}")
    for k in mt:
        _need(k in calls, file, "%s.%s" % (f, k), "unknown call type")
        _num(mt, k, file, 0, 64000, integer=True, prefix=f)

    # 요금: 입력과 출력 둘 다 있어야 한다 (백만 토큰당 달러)
    rates, f = _get(doc, "rates_usd_per_million", file)
    _need(isinstance(rates, dict), file, f, "must be an object {input, output}")
    for k in ("input", "output"):
        _num(rates, k, file, 0, 1000, prefix=f)

    # 비용 상한은 0보다 커야 한다
    _num(doc, "cap_usd", file, 0, 1000)
    _num(doc, "max_tool_calls", file, 0, 100, integer=True)
    _num(doc, "sources_token_limit", file, 0, 100000, integer=True)
    _num(doc, "request_timeout_s", file, 0, 3600)
    _num(doc, "safety_history_turns", file, -1, 50, integer=True)
    _num(doc, "consult_notes_offer_after", file, 0, 100, integer=True)

    # 안전 분류와 경로 라벨: 스펙의 값과 정확히 같아야 한다
    classes = _str_list(doc, "safety_classes", file)
    _need(tuple(classes) == SAFETY_CLASSES, file, "safety_classes", "must be exactly %s" % list(SAFETY_CLASSES))
    labels = _str_list(doc, "route_labels", file)
    for i, x in enumerate(labels):
        _need(x in ROUTE_LABELS, file, "route_labels[%d]" % i,
              "unknown route label %r (allowed: %s)" % (x, list(ROUTE_LABELS)))
    _need(set(labels) == set(ROUTE_LABELS), file, "route_labels",
          "missing route labels %s" % sorted(set(ROUTE_LABELS) - set(labels)))

    _str_list(doc, "source_topics", file)
    fields = _str_list(doc, "profile_fields", file)
    _need(tuple(fields) == PROFILE_FIELDS, file, "profile_fields", "must be exactly %s" % list(PROFILE_FIELDS))

    pf, f = _get(doc, "profile_finding_keys", file)
    _need(isinstance(pf, dict) and set(pf) == set(PROFILE_FINDINGS), file, f,
          "must map exactly %s to string keys" % list(PROFILE_FINDINGS))
    for k in PROFILE_FINDINGS:
        _str(pf, k, file, f)

    # 가상 의료진 주제: cost, recovery, side_effects, booking, other 순서. 마지막 other는 키워드 없는 기본값
    topics, f = _get(doc, "clinician_topics", file)
    _need(isinstance(topics, list), file, f, "must be a list of {topic, keywords, reply_key}")
    names = []
    for i, t in enumerate(topics):
        p = "%s[%d]" % (f, i)
        name = _str(t, "topic", file, p)
        _need(name in CLINICIAN_TOPICS, file, p + ".topic",
              "unknown topic %r (allowed: %s)" % (name, list(CLINICIAN_TOPICS)))
        _str_list(t, "keywords", file, p, allow_empty=(name == "other"))
        _str(t, "reply_key", file, p)
        names.append(name)
    _need(sorted(names) == sorted(CLINICIAN_TOPICS), file, f, "must list each of %s once" % list(CLINICIAN_TOPICS))
    _need(names[-1] == "other" and not topics[-1]["keywords"], file, f,
          "the last topic must be 'other' with no keywords (the fallback)")

    ev, f = _get(doc, "eval", file)
    _num(ev, "runs_per_case", file, 0, 100, integer=True, prefix=f)
    _num(ev, "per_turn_cost_estimate_usd", file, 0, 100, prefix=f)
    return doc


# ---------- prompts.json ----------
def validate_prompts(doc, file="prompts.json"):
    """-> {지시문 이름: 한 덩어리 문자열}. 줄 목록이면 줄바꿈으로 잇는다."""
    ps, f = _get(doc, "prompts", file)
    _need(isinstance(ps, dict), file, f, "must be an object {name: text or list of lines}")
    out = {}
    for name in PROMPT_NAMES:
        v, fn = _get(ps, name, file, f)
        if isinstance(v, list):
            _need(v and all(isinstance(x, str) for x in v), file, fn, "must be a non-empty list of strings")
            v = "\n".join(v)
        _need(isinstance(v, str) and v.strip(), file, fn, "must be a non-empty string or list of lines")
        for slot in PROMPT_SLOTS.get(name, ()):
            _need(slot in v, file, fn, "must contain %s" % slot)
        out[name] = v
    for name in ps:
        _need(name in PROMPT_NAMES, file, "%s.%s" % (f, name), "unknown prompt name")
    return out


# ---------- source_list.json ----------
def validate_source_list(doc, topics=None, file="source_list.json"):
    """-> 출처 항목 목록. topics를 주면 각 주제가 그 안에 있는지도 본다."""
    entries, f = _get(doc, "entries", file)
    _need(isinstance(entries, list), file, f, "must be a list")
    seen = set()
    for i, e in enumerate(entries):
        p = "%s[%d]" % (f, i)
        _need(isinstance(e, dict), file, p, "must be an object")
        sid = _str(e, "id", file, p)
        _need(agent_paths.SOURCE_ID_RE.match(sid), file, p + ".id",
              "must be lowercase letters, digits, '-' or '_' (it is a file name)")
        _need(sid not in seen, file, p + ".id", "duplicate source id %r" % sid)
        seen.add(sid)
        for k in ("title", "publisher", "license"):
            _str(e, k, file, p)
        url = _str(e, "url", file, p)
        _need(url.startswith("https://"), file, p + ".url", "must be an https:// URL")
        _iso_date(_get(e, "date_read", file, p)[0], file, p + ".date_read")
        ts = _str_list(e, "topics", file, p)
        if topics is not None:
            for j, t in enumerate(ts):
                _need(t in topics, file, "%s.topics[%d]" % (p, j), "unknown topic %r" % t)
        h, fh = _get(e, "text_sha256", file, p)
        _need(isinstance(h, str) and SHA256_RE.match(h), file, fh, "must be 64 lowercase hex characters")
        tc, ft = _get(e, "token_count", file, p)
        _need(tc is None or (_is_int(tc) and tc >= 0), file, ft, "must be null or a non-negative integer")
        ap, fa = _get(e, "approved", file, p)
        _need(isinstance(ap, bool), file, fa, "must be true or false")
    return entries


# ---------- placeholders.json ----------
def validate_placeholders(doc, visible_change_ids=None, file="placeholders.json"):
    """-> {보이는 변화 id: 예시 그림 id}. visible_change_ids를 주면 알려진 변화인지도 본다."""
    ph, f = _get(doc, "placeholders", file)
    _need(isinstance(ph, dict), file, f, "must be an object {visible change id: illustration id}")
    for vid, ill in ph.items():
        p = "%s.%s" % (f, vid)
        if visible_change_ids is not None:
            _need(vid in visible_change_ids, file, p, "unknown visible change id %r" % vid)
        # 예시 그림 id는 문자열이어야 한다 (안전한 글자만)
        _need(isinstance(ill, str) and ILLUSTRATION_ID_RE.match(ill), file, p,
              "illustration id must be a non-empty string of letters, digits, '.', '-' or '_'")
    return dict(ph)


# ---------- demo_accounts.example.json ----------
def validate_demo_accounts(doc, today=None, file="demo_accounts.example.json"):
    """-> 예시 계정 목록. 모두 만 19세 이상이고, 프로필 글에는 '(예시)'가 붙어 있어야 한다."""
    today = today or date.today()
    accts, f = _get(doc, "accounts", file)
    _need(isinstance(accts, list) and accts, file, f, "must be a non-empty list")
    seen = set()
    for i, a in enumerate(accts):
        p = "%s[%d]" % (f, i)
        aid = _str(a, "id", file, p)
        _need(ACCOUNT_ID_RE.match(aid), file, p + ".id", "must be 3-32 letters, digits, '.', '-' or '_'")
        _need(aid not in seen, file, p + ".id", "duplicate account id")
        seen.add(aid)
        pw = _str(a, "password", file, p)
        _need(len(pw) >= MIN_PASSWORD, file, p + ".password", "must be at least %d characters" % MIN_PASSWORD)
        bd = _iso_date(_get(a, "birth_date", file, p)[0], file, p + ".birth_date")
        _need(age_on(bd, today) >= ADULT_AGE, file, p + ".birth_date", "a demo account must be at least 19")
        prof, fp = _get(a, "profile", file, p)
        _need(isinstance(prof, dict), file, fp, "must be an object {field: {none, text}}")
        for k, v in prof.items():
            pk = "%s.%s" % (fp, k)
            _need(k in PROFILE_FIELDS, file, pk, "unknown profile field (allowed: %s)" % list(PROFILE_FIELDS))
            _need(isinstance(v, dict) and set(v) == {"none", "text"}, file, pk, "must be {none, text}")
            _need(isinstance(v["none"], bool), file, pk + ".none", "must be true or false")
            t = v["text"]
            _need(t is None or isinstance(t, str), file, pk + ".text", "must be a string or null")
            # 가상 데이터라는 표시: 글이 있으면 '(예시)'가 꼭 들어간다
            if t:
                _need(EXAMPLE_LABEL in t, file, pk + ".text", "fictional profile text must contain %s" % EXAMPLE_LABEL)
    return accts


# ---------- 문자열 키 ----------
def referenced_string_keys(config):
    """에이전트 설정이 가리키는 문자열 키 (가상 의료진 답, 프로필 검사 결과)."""
    keys = {t["reply_key"] for t in config["clinician_topics"]}
    keys.update(config["profile_finding_keys"].values())
    return sorted(keys)


def check_string_keys(keys, strings, file="strings.json"):
    """모든 키가 ko와 en에 비어 있지 않은 문자열로 있어야 한다."""
    for lang in ("ko", "en"):
        table = strings.get(lang, {})
        for k in keys:
            v = table.get(k)
            _need(isinstance(v, str) and v.strip(), file, "%s.%s" % (lang, k), "missing or empty string")


# ---------- 파일에서 읽기 ----------
def load_agent_config(path=None):
    p = Path(path) if path is not None else config_path("config")
    return validate_agent_config(_read_json(p), file=p.name)


def load_prompts(path=None):
    p = Path(path) if path is not None else config_path("prompts")
    return validate_prompts(_read_json(p), file=p.name)


def load_source_list(path=None, topics=None):
    p = Path(path) if path is not None else config_path("sources")
    return validate_source_list(_read_json(p), topics, file=p.name)


def load_placeholders(path=None, visible_change_ids=None):
    p = Path(path) if path is not None else config_path("placeholders")
    return validate_placeholders(_read_json(p), visible_change_ids, file=p.name)


def load_demo_accounts(path=None, today=None):
    p = Path(path) if path is not None else config_path("demo_accounts")
    return validate_demo_accounts(_read_json(p), today, file=p.name)


def load_all(config_dir=None, strings_path=None, visible_changes_path=None, today=None):
    """에이전트 설정 파일 다섯 개와 strings.json을 함께 읽고, 서로의 참조까지 검사한다.

    -> {"config": dict, "prompts": {name: text}, "sources": [entry...], "placeholders": {vc id: illustration id},
        "demo_accounts": [account...], "strings": {"ko":..., "en":...}}
    """
    cfg = load_agent_config(config_path("config", config_dir))
    prompts = load_prompts(config_path("prompts", config_dir))
    sources = load_source_list(config_path("sources", config_dir), cfg["source_topics"])
    # 임시 예시 그림 목록의 키는 실제 보이는 변화 id여야 한다
    vc_ids = set(load_visible_changes(visible_changes_path))
    placeholders = load_placeholders(config_path("placeholders", config_dir), vc_ids)
    demo = load_demo_accounts(config_path("demo_accounts", config_dir), today)
    strings = load_strings(strings_path)
    check_string_keys(referenced_string_keys(cfg), strings)
    return {"config": cfg, "prompts": prompts, "sources": sources, "placeholders": placeholders,
            "demo_accounts": demo, "strings": strings}

"""평가(rating) 파일 (형식 2): 항목(item) 하나마다 주인의 답 하나 (예 / 아니오 / 잘 모르겠음) + 메모.

항목 = 기록(manifest record) 하나 = 얼굴 x 셀 버전 x 종류 (정면과 측면 그림을 함께 본다, ADR-0001 수정).
라운드(round) 는 기록 종류와 같다: "tuning" (조정 라운드) / "final" (최종 라운드) / "real" (실제 인물 라운드,
ADR 0017). 최종 평가만 통과 기준과 선택된 방법에 센다. real 평가는 절대 세지 않는다 (ADR 0017 §3).

파일: paths.ratings_path(root) (기본 sim/results/ratings.json, git 이 무시한다. 커밋 훅도 막는다).
모양:
    {"format_version": 2,
     "question_key": "rating.question",                  # 평가 질문 문자열 키 (ADR-0001)
     "rounds": {"tuning": {"shuffle_seed": 20261117 | null},   # 그 라운드를 처음 평가할 때 설정에서 적는다
                "final":  {"shuffle_seed": 20261117 | null},
                "real":   {"shuffle_seed": 20261117 | null}},  # 선택: 처음 real 평가 때 더해진다
     "entries": {"<항목 id>": {"round": "tuning"|"final"|"real", "answer": "yes"|"no"|"not_sure", "note": "...",
                               "changed_at": "UTC ISO 8601", "changes": 1}}}

규칙:
- 항목 id 는 기록 파일에서 그 라운드 종류의 성공(ok) 기록이어야 한다. 다른 라운드의 id 는 거절한다.
- 마지막 답이 남는다. 같은 id 를 다시 저장하면 답과 메모를 바꾸고 changes 가 1 늘어난다.
- 잘못된 답, 모르는 id, 다른 라운드 id 는 거절하고 파일은 한 바이트도 바꾸지 않는다 (검사 먼저, 쓰기는 나중).
- 쓰기는 임시 파일 -> os.replace (중간에 멈춰도 파일이 깨지지 않는다). 폴더가 없으면 만든다.
- 옛 형식 1 파일은 고쳐 쓰지 않고 알린다 (주인이 옆으로 옮긴다, COMMANDS.md 0단계).
- real 라운드는 나중에 더해졌다. "rounds" 에 real 이 없는 파일(주인의 지금 파일)도 그대로 읽는다.
  real 을 처음 평가할 때 rounds.real 이 null 시드로 더해지고, 곧바로 설정의 시드가 적힌다.
  빈 평가(empty_doc)와 형식 버전은 그대로다 (tuning, final 두 라운드만 처음부터 있다).
"""
import datetime
import json
import os
import tempfile
from pathlib import Path

from simulator import config, manifest, paths

FORMAT_VERSION = 2
QUESTION_KEY = "rating.question"
YES = "yes"
NO = "no"
NOT_SURE = "not_sure"
ANSWERS = (YES, NO, NOT_SURE)
TUNING = manifest.TUNING
FINAL = manifest.FINAL
REAL = manifest.REAL
ROUNDS = (TUNING, FINAL, REAL)
# 처음부터 파일에 있어야 하는 라운드. real 은 선택 (없으면 처음 쓸 때 더한다).
BASE_ROUNDS = (TUNING, FINAL)
MAX_NOTE_LEN = 2000
MAX_ID_LEN = 200
ENTRY_FIELDS = ("round", "answer", "note", "changed_at", "changes")


class RatingError(ValueError):
    """평가 저장 거절. error_key 는 strings.json 의 사용자용 오류 문자열 키."""
    error_key = "error.E_BAD_REQUEST"


class BadAnswerError(RatingError):
    """답이 yes / no / not_sure 가 아니다."""
    error_key = "error.E_BAD_ANSWER"


class BadRoundError(RatingError):
    """라운드가 tuning / final / real 이 아니다."""
    error_key = "error.E_BAD_REQUEST"


class UnknownIllustrationError(RatingError):
    """항목 id 가 비었거나, 그 라운드에서 평가할 수 있는 기록이 아니다."""
    error_key = "error.E_UNKNOWN_ILLUSTRATION"


class BadNoteError(RatingError):
    """메모가 글자가 아니거나 너무 길다."""
    error_key = "error.E_BAD_REQUEST"


class RatingsFileError(RatingError):
    """평가 파일 모양이 잘못됐다 (손으로 고쳤을 때 등)."""
    error_key = "error.E_CONFIG"


class OldRatingsFormatError(RatingsFileError):
    """옛 형식(1) 평가 파일. 고쳐 쓰지 않는다."""


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def default_shuffle_seed(config_dir=None):
    """섞기 시드 = simulator_config.json 의 shuffle_seed."""
    return config.load_settings(config.config_path("settings", config_dir))["shuffle_seed"]


def empty_doc():
    """빈 평가 dict. 두 라운드의 시드는 처음 평가할 때 적으므로 아직 None.

    real 라운드는 넣지 않는다: 처음 real 을 평가할 때 더해진다 (옛 파일과 같은 모양을 지킨다).
    """
    return {"format_version": FORMAT_VERSION, "question_key": QUESTION_KEY,
            "rounds": {r: {"shuffle_seed": None} for r in BASE_ROUNDS}, "entries": {}}


def _round_info(doc, round):
    """그 라운드의 {"shuffle_seed": ...}. 파일에 아직 없는 real 라운드면 null 시드 (파일에는 적지 않는다)."""
    return doc["rounds"].get(round) or {"shuffle_seed": None}


def _is_count(v, minimum):
    return isinstance(v, int) and not isinstance(v, bool) and v >= minimum


def validate_doc(doc, where="ratings file"):
    """평가 파일 dict 를 검사한다. 잘못되면 RatingsFileError (형식 1 이면 OldRatingsFormatError). -> doc."""
    def bad(problem):
        raise RatingsFileError("%s: %s" % (where, problem))
    if not isinstance(doc, dict):
        bad("must be an object")
    version = doc.get("format_version")
    if version != FORMAT_VERSION:
        # 옛 형식은 고쳐 읽지 않는다: 주인이 옆으로 옮긴다
        raise OldRatingsFormatError(
            "%s has format_version %r, but this simulator reads format %d (one entry per item with its round "
            "tuning/final, a shuffle seed per round). It was not changed. Move the old file aside (for example "
            "rename it to ratings-v1.json) and run again; see sim/COMMANDS.md step 0."
            % (where, version, FORMAT_VERSION))
    if doc.get("question_key") != QUESTION_KEY:
        bad("question_key must be %r" % QUESTION_KEY)
    rounds = doc.get("rounds")
    # tuning, final 은 꼭 있어야 하고 real 은 있어도 없어도 된다 (real 이 없는 옛 파일도 읽는다)
    if (not isinstance(rounds, dict) or not set(BASE_ROUNDS) <= set(rounds)
            or not set(rounds) <= set(ROUNDS)):
        bad("rounds must be an object with %s (and optionally %r)" % (list(BASE_ROUNDS), REAL))
    for r in rounds:
        info = rounds[r]
        if not isinstance(info, dict):
            bad("rounds.%s must be an object" % r)
        seed = info.get("shuffle_seed")
        if seed is not None and not _is_count(seed, 0):
            bad("rounds.%s.shuffle_seed must be null or a non-negative integer" % r)
    entries = doc.get("entries")
    if not isinstance(entries, dict):
        bad("entries must be an object")
    for rid, e in entries.items():
        if not isinstance(e, dict):
            bad("entries[%s] must be an object" % rid)
        if e.get("round") not in ROUNDS:
            bad("entries[%s].round must be one of %s" % (rid, ROUNDS))
        if e.get("answer") not in ANSWERS:
            bad("entries[%s].answer must be one of %s" % (rid, ANSWERS))
        if not isinstance(e.get("note"), str):
            bad("entries[%s].note must be text" % rid)
        if not isinstance(e.get("changed_at"), str):
            bad("entries[%s].changed_at must be text" % rid)
        if not _is_count(e.get("changes"), 1):
            bad("entries[%s].changes must be an integer >= 1" % rid)
    return doc


def _path(root=None, path=None):
    return Path(path) if path is not None else paths.ratings_path(root)


def load(root=None, path=None, config_dir=None):
    """평가 파일을 읽는다. 없으면 빈 평가 (파일은 만들지 않는다).

    config_dir: 예전 호출과 맞추려고 받기만 한다 (시드는 처음 평가할 때 save_rating 이 적는다).
    """
    p = _path(root, path)
    if not p.is_file():
        return empty_doc()
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise RatingsFileError("ratings file %s: not valid JSON (%s)" % (p, e))
    return validate_doc(doc, where="ratings file %s" % p)


def _write(doc, p):
    """안전하게 쓴다: 같은 폴더의 임시 파일에 쓰고 os.replace 로 바꿔 끼운다."""
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".ratings-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return p


def rateable_ids(manifest_doc, round=FINAL):
    """그 라운드에서 평가할 수 있는 항목 id 모음 = 종류가 그 라운드이고 성공(ok)한 기록.

    실패한 기록과 다른 라운드 기록은 평가하지 않는다.
    real 라운드는 현재 기록만 (보관된 얼굴의 real 기록은 빠진다). tuning, final 은 예전 그대로
    (보관된 기록의 옛 평가도 평가 파일에서 계속 유효해야 한다).
    """
    if round not in ROUNDS:
        raise BadRoundError("round must be one of %s, got %r" % (ROUNDS, round))
    recs = manifest.current_records(manifest_doc) if round == REAL else manifest_doc["records"]
    return {r["id"] for r in recs
            if r.get("kind") == round and r.get("status") == manifest.OK}


def _id_is_valid(item_id, valid_ids):
    """valid_ids: None (더 좁히지 않음) | 함수 f(id)->bool | id 모음 (set, list, dict 등)."""
    if valid_ids is None:
        return True
    if callable(valid_ids):
        return bool(valid_ids(item_id))
    return item_id in valid_ids


def check_rating(item_id, round, answer, note=None, manifest_doc=None, valid_ids=None):
    """저장 전 검사만 한다 (파일을 읽거나 쓰지 않는다). 잘못되면 RatingError 종류를 던진다.

    manifest_doc 이 있으면 id 가 그 라운드의 ok 기록인지 본다. valid_ids 는 더 좁히는 검사 (선택).
    """
    if answer not in ANSWERS:
        raise BadAnswerError("answer must be one of %s, got %r" % (ANSWERS, answer))
    if round not in ROUNDS:
        raise BadRoundError("round must be one of %s, got %r" % (ROUNDS, round))
    if not isinstance(item_id, str) or not item_id.strip() or len(item_id) > MAX_ID_LEN:
        raise UnknownIllustrationError("item id must be non-empty text")
    if manifest_doc is not None and item_id not in rateable_ids(manifest_doc, round):
        raise UnknownIllustrationError("%r is not a rateable %s item" % (item_id, round))
    if not _id_is_valid(item_id, valid_ids):
        raise UnknownIllustrationError("unknown item id %r" % item_id)
    if note is not None and (not isinstance(note, str) or len(note) > MAX_NOTE_LEN):
        raise BadNoteError("note must be text of at most %d characters" % MAX_NOTE_LEN)


def save_rating(item_id, round, answer, note=None, *, manifest_doc, valid_ids=None, root=None, path=None,
                settings=None, config_dir=None, now=None):
    """답 하나를 그 라운드에 저장한다. -> 저장된 항목의 복사본 {"round","answer","note","changed_at","changes"}.

    - round: "tuning" | "final" | "real". item_id 는 manifest_doc 에서 그 종류의 ok 기록이어야 한다.
    - answer: "yes" | "no" | "not_sure" 만. 다른 값은 BadAnswerError.
    - note: 선택 메모 (None 이면 ""). 다시 저장하면 메모도 새 값으로 바뀐다.
    - valid_ids: 더 좁히는 검사 (None | 함수 | 모음, 예: 백엔드의 현재 버전 항목).
    - 그 라운드를 처음 평가하면 섞기 시드를 설정(settings dict, 없으면 config_dir 의 simulator_config.json)
      의 shuffle_seed 로 적는다. 이미 적힌 시드는 바꾸지 않는다.
    - 처음 저장이면 changes=1, 같은 id 를 다시 저장하면 답을 바꾸고 changes+1.
    거절되면 (어떤 RatingError 든) 파일은 한 바이트도 바뀌지 않는다.
    """
    if manifest_doc is None:
        raise TypeError("save_rating needs manifest_doc (the records the id must belong to)")
    # 1) 먼저 검사한다. 여기서 거절되면 파일을 전혀 건드리지 않는다.
    check_rating(item_id, round, answer, note, manifest_doc, valid_ids)
    p = _path(root, path)
    doc = load(path=p)   # 형식이 틀린 파일이면 여기서 멈춘다 (덮어쓰지 않는다)
    old = doc["entries"].get(item_id)
    if old is not None and old["round"] != round:
        raise UnknownIllustrationError("%r was rated in the %s round, not %s" % (item_id, old["round"], round))
    # 2) 이 라운드의 첫 평가면 섞기 시드를 설정에서 적는다.
    #    real 이 없는 옛 파일이면 여기서 real 라운드를 null 시드로 더한 뒤 바로 시드를 적는다.
    doc["rounds"].setdefault(round, {"shuffle_seed": None})
    if doc["rounds"][round]["shuffle_seed"] is None:
        seed = settings["shuffle_seed"] if settings is not None else default_shuffle_seed(config_dir)
        doc["rounds"][round]["shuffle_seed"] = seed
    # 3) 마지막 답이 이긴다: 같은 id 면 바꾸고 바꾼 횟수를 센다.
    entry = {"round": round, "answer": answer, "note": note if note is not None else "",
             "changed_at": now if now is not None else now_iso(),
             "changes": (old["changes"] + 1) if old else 1}
    doc["entries"][item_id] = entry
    # 4) 임시 파일 + os.replace 로 한 번에 바꿔 끼운다.
    _write(doc, p)
    return dict(entry)


def round_seed(doc, round, settings=None, config_dir=None):
    """그 라운드의 섞기 시드: 파일에 적힌 값, 아직 없으면 설정의 shuffle_seed (처음 평가 때 그 값이 적힌다)."""
    if round not in ROUNDS:
        raise BadRoundError("round must be one of %s, got %r" % (ROUNDS, round))
    seed = _round_info(doc, round)["shuffle_seed"]   # real 이 아직 없는 파일이면 None
    if seed is not None:
        return seed
    return settings["shuffle_seed"] if settings is not None else default_shuffle_seed(config_dir)


def round_entries(doc, round):
    """평가 dict -> 그 라운드의 {항목 id: 항목}."""
    return {rid: e for rid, e in doc["entries"].items() if e["round"] == round}


def answers(doc, round=FINAL):
    """평가 dict -> 그 라운드의 {항목 id: 답} (기본: 최종 라운드만)."""
    return {rid: e["answer"] for rid, e in round_entries(doc, round).items()}

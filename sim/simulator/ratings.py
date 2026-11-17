"""평가(rating) 파일: 예시 그림 하나마다 주인의 답 하나 (예 / 아니오 / 잘 모르겠음) + 메모.

파일: paths.ratings_path(root) (기본 sim/results/ratings.json, git 이 무시한다. 커밋 훅도 막는다).
모양:
    {"format_version": 1,
     "shuffle_seed": 20261117,              # 처음 만들 때 simulator_config.json 의 shuffle_seed
     "question_key": "rating.question",     # 평가 질문 문자열 키 (ADR-0001)
     "entries": {"<예시 그림 id>": {"answer": "yes"|"no"|"not_sure", "note": "...",
                                   "changed_at": "UTC ISO 8601", "changes": 1}}}

규칙:
- 마지막 답이 남는다. 같은 id 를 다시 저장하면 답과 메모를 바꾸고 changes 가 1 늘어난다.
- 다른 답이나 잘못된 id 는 거절하고 파일은 한 바이트도 바꾸지 않는다 (검사를 먼저, 쓰기는 나중에).
- 쓰기는 임시 파일 -> os.replace (중간에 멈춰도 파일이 깨지지 않는다). 폴더가 없으면 만든다.
"""
import datetime
import json
import os
import tempfile
from pathlib import Path

from simulator import config, manifest, paths

FORMAT_VERSION = 1
QUESTION_KEY = "rating.question"
YES = "yes"
NO = "no"
NOT_SURE = "not_sure"
ANSWERS = (YES, NO, NOT_SURE)
MAX_NOTE_LEN = 2000
MAX_ID_LEN = 200


class RatingError(ValueError):
    """평가 저장 거절. error_key 는 strings.json 의 사용자용 오류 문자열 키."""
    error_key = "error.E_BAD_REQUEST"


class BadAnswerError(RatingError):
    """답이 yes / no / not_sure 가 아니다."""
    error_key = "error.E_BAD_ANSWER"


class UnknownIllustrationError(RatingError):
    """예시 그림 id 가 비었거나, 평가할 수 있는 예시 그림이 아니다."""
    error_key = "error.E_UNKNOWN_ILLUSTRATION"


class BadNoteError(RatingError):
    """메모가 글자가 아니거나 너무 길다."""
    error_key = "error.E_BAD_REQUEST"


class RatingsFileError(RatingError):
    """평가 파일 모양이 잘못됐다 (손으로 고쳤을 때 등)."""
    error_key = "error.E_CONFIG"


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def default_shuffle_seed(config_dir=None):
    """새 평가 파일의 섞기 시드 = simulator_config.json 의 shuffle_seed."""
    return config.load_settings(config.config_path("settings", config_dir))["shuffle_seed"]


def empty_doc(shuffle_seed):
    return {"format_version": FORMAT_VERSION, "shuffle_seed": shuffle_seed,
            "question_key": QUESTION_KEY, "entries": {}}


def validate_doc(doc):
    """평가 파일 dict 를 검사한다. 잘못되면 RatingsFileError. -> doc."""
    def bad(problem):
        raise RatingsFileError("ratings file: %s" % problem)
    if not isinstance(doc, dict):
        bad("must be an object")
    if doc.get("format_version") != FORMAT_VERSION:
        bad("format_version must be %d" % FORMAT_VERSION)
    seed = doc.get("shuffle_seed")
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        bad("shuffle_seed must be a non-negative integer")
    if doc.get("question_key") != QUESTION_KEY:
        bad("question_key must be %r" % QUESTION_KEY)
    entries = doc.get("entries")
    if not isinstance(entries, dict):
        bad("entries must be an object")
    for rid, e in entries.items():
        if not isinstance(e, dict) or e.get("answer") not in ANSWERS:
            bad("entries[%s].answer must be one of %s" % (rid, ANSWERS))
        if not isinstance(e.get("note"), str):
            bad("entries[%s].note must be text" % rid)
        if not isinstance(e.get("changed_at"), str):
            bad("entries[%s].changed_at must be text" % rid)
        ch = e.get("changes")
        if not isinstance(ch, int) or isinstance(ch, bool) or ch < 1:
            bad("entries[%s].changes must be an integer >= 1" % rid)
    return doc


def _path(root=None, path=None):
    return Path(path) if path is not None else paths.ratings_path(root)


def load(root=None, path=None, shuffle_seed=None, config_dir=None):
    """평가 파일을 읽는다. 없으면 빈 평가 (파일은 만들지 않는다).

    shuffle_seed: 파일이 없을 때 쓸 시드. None 이면 simulator_config.json 에서 읽는다.
    """
    p = _path(root, path)
    if not p.is_file():
        seed = shuffle_seed if shuffle_seed is not None else default_shuffle_seed(config_dir)
        return empty_doc(seed)
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise RatingsFileError("ratings file: not valid JSON (%s)" % e)
    return validate_doc(doc)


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


def _id_is_valid(illustration_id, valid_ids):
    """valid_ids: None (검사 안 함) | 함수 f(id)->bool | id 모음 (set, list, dict 등)."""
    if valid_ids is None:
        return True
    if callable(valid_ids):
        return bool(valid_ids(illustration_id))
    return illustration_id in valid_ids


def rateable_ids(manifest_doc):
    """평가할 수 있는 예시 그림 id 모음 = 평가용(rated)이면서 성공(ok)한 기록.

    실패한 생성과 연습 기록은 평가하지 않는다. save_rating(valid_ids=...) 에 넘길 수 있다.
    """
    return {r["id"] for r in manifest_doc["records"]
            if r.get("kind") == "rated" and r.get("status") == manifest.OK}


def check_rating(illustration_id, answer, note=None, valid_ids=None):
    """저장 전 검사만 한다 (파일을 읽거나 쓰지 않는다). 잘못되면 RatingError 종류를 던진다."""
    if answer not in ANSWERS:
        raise BadAnswerError("answer must be one of %s, got %r" % (ANSWERS, answer))
    if not isinstance(illustration_id, str) or not illustration_id.strip() or len(illustration_id) > MAX_ID_LEN:
        raise UnknownIllustrationError("illustration id must be non-empty text")
    if not _id_is_valid(illustration_id, valid_ids):
        raise UnknownIllustrationError("unknown illustration id %r" % illustration_id)
    if note is not None and (not isinstance(note, str) or len(note) > MAX_NOTE_LEN):
        raise BadNoteError("note must be text of at most %d characters" % MAX_NOTE_LEN)


def save_rating(illustration_id, answer, note=None, *, root=None, path=None, valid_ids=None,
                shuffle_seed=None, config_dir=None, now=None):
    """답 하나를 저장한다. -> 저장된 항목의 복사본 {"answer","note","changed_at","changes"}.

    - answer: "yes" | "no" | "not_sure" 만. 다른 값은 BadAnswerError, 파일은 그대로.
    - note: 선택 메모 (None 이면 ""). 다시 저장하면 메모도 새 값으로 바뀐다.
    - valid_ids: 평가할 수 있는 id 검사 (None | 함수 | 모음, 예: rateable_ids(manifest)). 아니면
      UnknownIllustrationError, 파일은 그대로.
    - 처음 저장이면 changes=1, 같은 id 를 다시 저장하면 답을 바꾸고 changes+1.
    """
    # 1) 먼저 검사한다. 여기서 거절되면 파일을 전혀 건드리지 않는다.
    check_rating(illustration_id, answer, note, valid_ids)
    p = _path(root, path)
    doc = load(path=p, shuffle_seed=shuffle_seed, config_dir=config_dir)
    # 2) 마지막 답이 이긴다: 같은 id 면 바꾸고 바꾼 횟수를 센다.
    old = doc["entries"].get(illustration_id)
    entry = {"answer": answer, "note": note if note is not None else "",
             "changed_at": now if now is not None else now_iso(),
             "changes": (old["changes"] + 1) if old else 1}
    doc["entries"][illustration_id] = entry
    # 3) 임시 파일 + os.replace 로 한 번에 바꿔 끼운다.
    _write(doc, p)
    return dict(entry)


def answers(doc):
    """평가 dict -> {예시 그림 id: 답}."""
    return {rid: e["answer"] for rid, e in doc["entries"].items()}

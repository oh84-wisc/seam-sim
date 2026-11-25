"""v2 얼굴 프롬프트 문서(docs/sample-face-prompts-v2.md)를 읽고, 얼굴 하나의 프롬프트를 채운다.

문서가 정답이다 (ADR 0013). 여기서는 문서의 글을 그대로 꺼내 쓰고, 글을 새로 지어내지 않는다.
- read(): 정면/측면 프롬프트 틀, 특징 문구 표, 얼굴 줄(face-05, face-06)을 꺼낸다.
- fill(): 얼굴 하나의 정면 프롬프트, 측면 프롬프트, 계획 특징 값을 만든다.
  v2 줄이 없는 얼굴(face-02)은 NoV2RowError 로 거절한다.

특징 값 이름은 registry.TRAIT_VALUES 를 그대로 쓴다 (두 번째 사본을 만들지 않는다).
각 특징의 값 두 개 중 첫째가 'fits'(시술 질문이 맞는 쪽), 둘째가 'already has'(이미 가진 쪽)다.
"""
import re
from pathlib import Path

from simulator import paths
from simulator.config import ConfigError
from simulator.registry import TRAIT_VALUES

DEFAULT_DOC_PATH = paths.REPO_ROOT / "docs" / "sample-face-prompts-v2.md"
# 문서 표의 특징 이름 -> 등록부의 특징 이름. 순서도 문서 규칙 그대로 (eyelid, nose, jaw, skin, lips).
DOC_TRAIT_NAMES = {"eyelid": "eyelid", "nose": "nose_bridge", "jaw": "jaw", "skin": "skin", "lips": "lips"}
FITS, HAS = "fits", "has"


class NoV2RowError(ConfigError):
    """v2 문서에 그 얼굴의 줄이 없다 (예: face-02). 메시지에 얼굴 id 와 문서 이름이 들어간다."""

    def __init__(self, face_id, doc_name):
        self.face_id = face_id
        super().__init__(doc_name, face_id,
                         "no v2 face row for %r in %s; add a row to that doc first" % (face_id, doc_name))


def _doc_name(path):
    """오류 메시지용 문서 이름: 저장소 안이면 저장소 기준 경로, 아니면 그대로."""
    path = Path(path)
    try:
        return str(path.resolve().relative_to(paths.REPO_ROOT.resolve()))
    except ValueError:
        return str(path)


def _section(md, heading, name):
    """'## 제목' 부터 다음 '## ' 제목 전까지의 글을 꺼낸다."""
    m = re.search(r"^## %s\s*$(.*?)(?=^## |\Z)" % re.escape(heading), md, re.M | re.S)
    if not m:
        raise ConfigError(name, heading, "section missing")
    return m.group(1)


def _code_block(sec, heading, name):
    """구역 안의 첫 ```text 블록 (프롬프트 틀)."""
    m = re.search(r"```text\n(.*?)\n```", sec, re.S)
    if not m:
        raise ConfigError(name, heading, "no ```text block")
    return m.group(1)


def _table(sec):
    """구역 안의 첫 마크다운 표 -> 줄 목록 (머리줄과 '---' 줄 제외, 칸은 앞뒤 공백 제거)."""
    rows = []
    for line in sec.splitlines():
        if not line.startswith("|"):
            if rows:
                break
            continue
        if line.startswith("|---"):
            continue
        rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows[1:]


def _traits_in(cell):
    """얼굴 줄의 칸('smooth skin', 'eyelid, nose, jaw, lips', 'all five ...', '—')을 특징 이름 목록으로."""
    c = cell.lower()
    if c.startswith("all five"):
        return list(TRAIT_VALUES)
    return [key for word, key in DOC_TRAIT_NAMES.items() if re.search(r"\b%s\b" % word, c)]


def read(path=DEFAULT_DOC_PATH):
    """v2 문서를 읽는다.

    -> {"path": 문서 이름(str),
        "front_template": str, "profile_template": str,
        "trait_phrases": {특징: {"fits": {"front", "profile"}, "has": {"front", "profile"}}},
        "faces": {얼굴 id: {"person", "scene", "already_has": [특징], "fits": [특징]}}}
    """
    name = _doc_name(path)
    md = Path(path).read_text(encoding="utf-8")
    front = _code_block(_section(md, "Front prompt", name), "Front prompt", name)
    profile = _code_block(_section(md, "Profile prompt", name), "Profile prompt", name)
    # 특징 문구 표: Trait | Fits front | Fits profile | Already has front | Already has profile
    phrases = {}
    for r in _table(_section(md, "Trait phrases", name)):
        word = r[0].lower()
        if word not in DOC_TRAIT_NAMES or len(r) != 5:
            raise ConfigError(name, "Trait phrases", "unexpected row %r" % r[0])
        phrases[DOC_TRAIT_NAMES[word]] = {FITS: {"front": r[1], "profile": r[2]},
                                          HAS: {"front": r[3], "profile": r[4]}}
    if set(phrases) != set(TRAIT_VALUES):
        raise ConfigError(name, "Trait phrases", "must have exactly the five traits, got %s" % sorted(phrases))
    # 얼굴 줄 표: File | {PERSON} | {SCENE} | Already has | Fits
    faces = {}
    for r in _table(_section(md, "The two faces", name)):
        fid = r[0].strip("`")
        has, fits = _traits_in(r[3]), _traits_in(r[4])
        # 다섯 특징이 'fits' 또는 'already has' 중 꼭 한쪽에만 있어야 한다
        if sorted(has + fits) != sorted(TRAIT_VALUES):
            raise ConfigError(name, fid, "already-has %s and fits %s must split the five traits" % (has, fits))
        faces[fid] = {"person": r[1], "scene": r[2], "already_has": has, "fits": fits}
    return {"path": name, "front_template": front, "profile_template": profile,
            "trait_phrases": phrases, "faces": faces}


def _join_front(items):
    """정면 규칙: 쉼표로 잇고 마지막 앞에 'and', 첫 글자는 대문자."""
    s = ", ".join(items[:-1]) + ", and " + items[-1]
    return s[0].upper() + s[1:]


def _join_profile(items):
    """측면 규칙: 하나하나 앞에 'same', 쉼표로만 잇는다 ('and' 없음)."""
    return ", ".join("same " + x for x in items)


def fill(face_id, doc=None):
    """얼굴 하나의 v2 프롬프트를 채운다. doc 이 없으면 기본 문서를 읽는다.

    -> {"front_prompt": str, "profile_prompt": str,
        "planned_traits": {특징: TRAIT_VALUES 의 값 이름}}
    v2 줄이 없는 얼굴이면 NoV2RowError.
    """
    if doc is None:
        doc = read()
    row = doc["faces"].get(face_id)
    if row is None:
        raise NoV2RowError(face_id, doc.get("path", _doc_name(DEFAULT_DOC_PATH)))
    front_items, profile_items, planned = [], [], {}
    # 문서 순서(eyelid, nose, jaw, skin, lips) = TRAIT_VALUES 순서
    for trait in DOC_TRAIT_NAMES.values():
        side = HAS if trait in row["already_has"] else FITS
        front_items.append(doc["trait_phrases"][trait][side]["front"])
        profile_items.append(doc["trait_phrases"][trait][side]["profile"])
        planned[trait] = TRAIT_VALUES[trait][1 if side == HAS else 0]
    front = (doc["front_template"].replace("{PERSON}", row["person"]).replace("{SCENE}", row["scene"])
             .replace("{TRAITS}", _join_front(front_items)))
    profile = doc["profile_template"].replace("{P_TRAITS}", _join_profile(profile_items))
    # 빈칸이 남았으면 문서와 코드가 어긋난 것이다
    for kind, text in (("front", front), ("profile", profile)):
        if "{" in text:
            raise ConfigError(doc.get("path", "v2 doc"), face_id, "unfilled placeholder in the %s prompt" % kind)
    return {"front_prompt": front, "profile_prompt": profile, "planned_traits": planned}

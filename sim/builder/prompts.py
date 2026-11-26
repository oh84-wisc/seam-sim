"""얼굴 프롬프트를 코드로 채운다 (LLM 없음, ADR 0016).

같은 고른 값 + 같은 장면 -> 언제나 같은 프롬프트 (테스트할 수 있게).
틀은 승인된 문서에서 글자 그대로 복사했다. 테스트가 문서와 아직 똑같은지 확인한다.
- FRONT_TEMPLATE: docs/sample-face-prompts-v2.md 의 정면 틀 = 훈련 얼굴 정면 틀
  (docs/training-face-prompts.md) 에서 특징 문장만 {TRAITS} 로 바꾼 것.
- PROFILE_TEMPLATE: 같은 방식으로 훈련 얼굴 측면 틀에서 특징 부분만 {P_TRAITS} 로 바꾼 것.
문구(특징 문구, 장면, 틀 잡는 문장, 고침 문장)는 모두 sim/builder_config.json 에서 온다.
"""
import random

from builder import picks as P

FRONT_TEMPLATE = (
    "Create image: A realistic everyday photo of a fictional Korean-appearing {PERSON}, facing the camera, "
    "{SCENE}. {TRAITS}. Eyes open, mouth closed, nothing covering the eyes or lips, no glasses, no lipstick. "
    "Square image. Fictional person, not based on any real individual."
)
PROFILE_TEMPLATE = (
    "Create image: The same person as in the uploaded photo, in the same place, now photographed from the side: "
    "a true 90-degree side profile, like a standard clinical lateral (profile) photograph, facing the right edge "
    "of the image. Only the right eye is visible, and the nose, lips and chin are outlined against the background. "
    "Same face, {P_TRAITS}, mouth closed, eye open, nothing covering the eye or lips. Square image. "
    "Fictional person, not based on any real individual."
)
# 틀 잡는 문장(framing phrase)은 이 표시 바로 앞에 한 문장으로 들어간다
FRAMING_BEFORE = "Square image."


class PromptError(ValueError):
    """모르는 장면이나 고침 문장 id 등."""


def _phrase(table, trait_id, value_id, kind):
    return P.value_entry(table, trait_id, value_id)[kind]


def person_phrase(picks, table=None):
    """{PERSON}: 성별 + 나이대 + 체형 문구를 한 칸 띄워 잇는다. 예: 'woman in her 30s with an average build'."""
    table = P._table(table)
    full = P.normalise(picks, table)
    rule = table["person_rule"]
    poss = P.value_entry(table, "gender", full["gender"])["possessive"]
    parts = [_phrase(table, tid, full[tid], "front") for tid in rule["order"]]
    # 나이 문구 안의 {POSS} 를 her/his 로 바꾼다
    return " ".join(parts).replace(rule["possessive_placeholder"], poss)


def front_traits(picks, table=None):
    """{TRAITS}: 얼굴 특징과 머리 문구를 정한 순서로, 쉼표로 잇고 마지막 앞에 'and', 첫 글자는 대문자."""
    table = P._table(table)
    full = P.normalise(picks, table)
    parts = [_phrase(table, tid, full[tid], "front") for tid in table["face_order"]]
    text = ", ".join(parts[:-1]) + ", and " + parts[-1] if len(parts) > 1 else parts[0]
    return text[0].upper() + text[1:]


def profile_traits(picks, table=None):
    """{P_TRAITS}: 측면 문구('same ...')를 같은 순서로 쉼표로 잇는다 ('and' 없음)."""
    table = P._table(table)
    full = P.normalise(picks, table)
    return ", ".join(_phrase(table, tid, full[tid], "profile") for tid in table["face_order"])


def scene_text(scene_id, table=None):
    table = P._table(table)
    for s in table["scenes"]:
        if s["id"] == scene_id:
            return s["text"]
    raise PromptError("unknown scene %r" % scene_id)


def front_prompt(picks, scene_id, table=None):
    """정면 프롬프트: 틀에 {PERSON}, {SCENE}, {TRAITS} 를 채우고, 'Square image.' 앞에 틀 잡는 문장을 넣는다."""
    table = P._table(table)
    text = (FRONT_TEMPLATE.replace("{PERSON}", person_phrase(picks, table))
            .replace("{SCENE}", scene_text(scene_id, table))
            .replace("{TRAITS}", front_traits(picks, table)))
    # 'Square image.' 는 틀에 꼭 한 번만 있다 (상수이므로 늘 참)
    return text.replace(FRAMING_BEFORE, table["framing_phrase"] + " " + FRAMING_BEFORE, 1)


def profile_prompt(picks, table=None):
    """측면 프롬프트: 측면 틀에 {P_TRAITS} 만 채운다 (정면 이미지와 함께 편집 호출로 보낸다)."""
    table = P._table(table)
    return PROFILE_TEMPLATE.replace("{P_TRAITS}", profile_traits(picks, table))


def with_fix_line(prompt, fix_line_id, table=None):
    """다시 시도할 때: 프롬프트 끝에 승인된 고침 문장 하나만 한 칸 띄워 붙인다."""
    table = P._table(table)
    line = table["fix_lines"].get(fix_line_id)
    if line is None:
        raise PromptError("unknown fix line %r" % fix_line_id)
    return prompt + " " + line


def pick_scenes(n, seed, table=None):
    """서로 다른 장면 id n개. 같은 seed 면 언제나 같은 결과 (빌드 기록에 seed 를 남겨 다시 만들 수 있게)."""
    table = P._table(table)
    ids = [s["id"] for s in table["scenes"]]
    if not isinstance(n, int) or n < 1 or n > len(ids):
        raise PromptError("n must be between 1 and %d" % len(ids))
    # 파이썬 random.Random(seed) 는 같은 seed 면 같은 순서를 준다
    return random.Random(seed).sample(ids, n)

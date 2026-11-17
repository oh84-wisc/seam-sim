"""맞음(fit) 규칙: 얼굴의 '확인된' 특징만 보고, 시술마다 예시 그림을 만들 수 있는지 정한다.

규칙은 visible_changes.json 의 starts_from 에서 온다.
- 확인된 특징 값 == starts_from.value  -> fits (그 변화를 보여 줄 수 있다)
- 확인된 특징 값 != starts_from.value  -> does_not_fit (이미 그 모습이라 차이를 보여 줄 수 없다)
- 특징이 아직 확인 전                  -> unconfirmed (예시 그림을 만들지 않는다)

맞음은 '보여 줄 차이가 있는지'만 뜻한다. 누군가에게 시술이 필요하다는 뜻이 절대 아니다.
결과에는 문장 없이 키와 id만 담는다. 화면 문장은 strings.json 에 있다.
"""

FITS = "fits"
DOES_NOT_FIT = "does_not_fit"
UNCONFIRMED = "unconfirmed"
STATES = (FITS, DOES_NOT_FIT, UNCONFIRMED)
UNCONFIRMED_REASON_KEY = "fit.reason.unconfirmed"


def _traits_of(face):
    """등록부 항목({.., "traits": {..}}) 또는 특징 dict 자체를 받는다."""
    if isinstance(face, dict) and "traits" in face:
        return face["traits"]
    return face


def fit_one(face, visible_change_id, visible_change):
    """한 보이는 변화(= 한 시술)에 대한 맞음 판정.

    -> {"state": fits|does_not_fit|unconfirmed, "visible_change": id, "trait": 특징 이름,
        "value": 확인된 값 (확인 전이면 None), "reason_key": 문자열 키 (fits면 None)}
    """
    trait = visible_change["starts_from"]["trait"]
    start_value = visible_change["starts_from"]["value"]
    t = (_traits_of(face) or {}).get(trait)
    out = {"visible_change": visible_change_id, "trait": trait}
    # 확인되지 않은 특징은 절대 fits가 되지 않는다
    if not isinstance(t, dict) or t.get("confirmed") is not True:
        out.update(state=UNCONFIRMED, value=None, reason_key=UNCONFIRMED_REASON_KEY)
    elif t.get("value") == start_value:
        out.update(state=FITS, value=t["value"], reason_key=None)
    else:
        # 막는 특징(blocking trait)과 그 값, 중립적인 이유 키를 함께 돌려준다
        out.update(state=DOES_NOT_FIT, value=t.get("value"), reason_key=visible_change["reason_key"])
    return out


def fit(face, visible_changes):
    """얼굴 하나 x 모든 보이는 변화.

    visible_changes: config.load_visible_changes() 결과 {id: entry}
    -> {treatment id: fit_one(...) 결과}  (예: "double_eyelid": {"state": "fits", ...})
    """
    return {vc["treatment"]: fit_one(face, vid, vc) for vid, vc in visible_changes.items()}


def fit_registry(registry, visible_changes, faces=None):
    """여러 얼굴을 한꺼번에. faces를 안 주면 등록부의 모든 얼굴.

    -> {face id: fit(face, visible_changes)}
    """
    items = faces if faces is not None else list(registry["faces"].values())
    return {e["id"]: fit(e, visible_changes) for e in items}

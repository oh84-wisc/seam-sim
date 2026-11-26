"""얼굴 확인(face check) 한 장: 코드 부분 + 에이전트 판정 부분 (ADR 0016, ADR 0002, ADR 0006).

코드 부분 (code_check):
  기존 얼굴 입력 단계(simulator.face_input)와 같은 방법을 그대로 쓴다 (face_input.py 는 바꾸지 않는다).
  1. PNG 를 풀어 가운데 정사각형으로 자르고 face_input_size(1024)로 맞춘다 (face_input.square_image).
  2. 주입된 검출기(detector)로 얼굴을 찾는다. 0개 -> no_face, 2개 이상 -> multiple_faces.
  3. 장면 검사 (face_input.view_check): 정면이면 정면인지 (not_frontal),
     측면이면 코가 오른쪽 가장자리를 향한 90도 측면인지 (not_profile, 왼쪽을 향하면 wrong_direction).
  검출기는 "정사각형 RGB 이미지 -> [478 x 2 좌표 배열, ...]" 함수다. 테스트는 가짜 함수를 넣는다
  (mediapipe 를 읽지 않는다). 진짜 검출기는 face_input.make_mediapipe_detector(settings) 로 만든다.

에이전트 부분 (check_report):
  모델이 report_check 도구로 보낸 판정(verdicts)을 검사한다.
  - 장면마다 확인 항목 (FRONT_ITEMS / PROFILE_ITEMS) 과 고른 특징마다 하나씩 판정이 있어야 한다.
  - 값은 "yes" / "no". 몸(body_build)과 머리(hairstyle)만 "not_in_frame" (사진에 안 보임) 도 된다.
  - 빠진 항목, 모르는 항목, 같은 항목 두 번, 잘못된 값 -> 오류 문장 (예외가 아니다: 도구 거절로 돌려준다).
  판정이 모두 통과(yes, 또는 허용된 not_in_frame)이면 그 장면의 보고는 "통과".

장면 하나가 통과하려면 코드 확인과 에이전트 보고가 둘 다 통과해야 한다 (view_passes).
코드 확인이 실패하면 모델이 yes 라고 해도 통과가 아니다 (AC-6).
"""
import io

import numpy as np
from PIL import Image

from simulator import face_input
from simulator.config import LANDMARK_COUNT

FRONT = face_input.FRONT
PROFILE = face_input.PROFILE
VIEWS = face_input.VIEWS

# 코드 확인 결과 이유 (face_input 과 같은 코드) + 이미지를 풀 수 없을 때
BAD_IMAGE = "bad_image"
BAD_LANDMARKS = "bad_landmarks"

# 에이전트가 판정하는 확인 항목 (특징 판정은 특징 id 를 항목 이름으로 쓴다)
FRONT_ITEMS = ("adult_look", "one_person")
PROFILE_ITEMS = ("adult_look", "true_90_degrees", "faces_right_edge", "same_person")
VERDICT_VALUES = ("yes", "no", "not_in_frame")
NOT_IN_FRAME = "not_in_frame"
# 사진 틀 밖에 있을 수 있는 특징 (몸, 머리): 이 둘만 not_in_frame 을 쓸 수 있다
MAY_BE_OUT_OF_FRAME = ("body_build", "hairstyle")
MAX_REASON = 200


def items_for(view):
    """장면의 확인 항목 id (특징 판정은 빼고)."""
    if view == FRONT:
        return FRONT_ITEMS
    if view == PROFILE:
        return PROFILE_ITEMS
    raise ValueError("unknown view %r" % (view,))


# ---------------- 코드 부분 ----------------
def _decode_png(png):
    """PNG 바이트 -> 높이 x 너비 x 3 uint8 RGB. 풀 수 없으면 None."""
    try:
        with Image.open(io.BytesIO(bytes(png))) as im:
            return np.array(im.convert("RGB"), dtype=np.uint8)
    except Exception:  # noqa: BLE001 (깨진 이미지는 확인 실패로 친다)
        return None


def _landmarks(a):
    """검출기 결과 하나 -> (478, 2) 실수 배열, 모양이 틀리면 None."""
    try:
        arr = np.asarray(a, dtype=np.float64)
    except (TypeError, ValueError):
        return None
    if arr.shape != (LANDMARK_COUNT, 2) or not np.all(np.isfinite(arr)):
        return None
    return arr


def code_check(png, view, detector, settings):
    """이미지 한 장의 코드 확인.

    settings: simulator.config.load_settings() 결과 (face_input_size, frontal_limit_frac_W, profile_limit_frac).
    -> {"view", "ok": bool, "reason": None | no_face | multiple_faces | not_frontal | not_profile |
        wrong_direction | bad_image | bad_landmarks,
        "faces_found": int | None, "landmarks_found": bool, "offset_frac": float | None,
        "landmarks": (478, 2) 배열 | None}
    landmarks_found 는 얼굴이 정확히 하나이고 랜드마크 모양이 맞을 때 True (장면 검사와 따로).
    """
    if view not in VIEWS:
        raise ValueError("unknown view %r" % (view,))

    def result(ok, reason, faces=None, lm=None, off=None):
        return {"view": view, "ok": ok, "reason": reason, "faces_found": faces,
                "landmarks_found": lm is not None, "offset_frac": off, "landmarks": lm}

    img = _decode_png(png)
    if img is None:
        return result(False, BAD_IMAGE)
    # 얼굴 입력 단계와 같은 정사각형 이미지에서 찾는다
    sq = face_input.square_image(img, int(settings["face_input_size"]))
    found = list(detector(sq) or [])
    if len(found) == 0:
        return result(False, face_input.NO_FACE, 0)
    if len(found) > 1:
        # 얼굴이 둘 이상이면 모델이 뭐라 하든 실패 (AC-6)
        return result(False, face_input.MULTIPLE_FACES, len(found))
    lm = _landmarks(found[0])
    if lm is None:
        return result(False, BAD_LANDMARKS, 1)
    # 장면 검사: 측면은 부호 있는 값이라 왼쪽을 향한 측면은 wrong_direction 으로 실패한다
    reason, off = face_input.view_check(lm, view, settings)
    return result(reason is None, reason, 1, lm, float(off))


def public_code_check(chk):
    """모델과 빌드 기록에 보낼 코드 확인 요약 (랜드마크 배열은 빼고 찾았는지만)."""
    off = chk.get("offset_frac")
    return {"view": chk["view"], "ok": chk["ok"], "reason": chk["reason"], "faces_found": chk["faces_found"],
            "landmarks_found": chk["landmarks_found"],
            "offset_frac": round(off, 4) if isinstance(off, float) else None}


# ---------------- 에이전트 부분 ----------------
def check_report(view, verdicts, trait_ids):
    """report_check 의 verdicts 를 검사한다.

    verdicts: [{"item": str, "result": "yes"|"no"|"not_in_frame", "reason": str}, ...]
    trait_ids: 판정해야 하는 특징 id (고른 값 전체, 표의 순서).
    -> (오류 문장 또는 None, 정리한 판정 목록, 통과 여부)
    오류가 있으면 판정 목록은 [] 이고 통과는 False (부르는 쪽이 도구 거절로 돌려준다).
    """
    if view not in VIEWS:
        return "view must be 'front' or 'profile'", [], False
    needed = list(items_for(view)) + list(trait_ids)
    if not isinstance(verdicts, list):
        return "verdicts must be a list of {item, result, reason}", [], False
    seen = {}
    for i, v in enumerate(verdicts):
        if not isinstance(v, dict):
            return "verdicts[%d] must be an object" % i, [], False
        item, res, reason = v.get("item"), v.get("result"), v.get("reason", "")
        if not isinstance(item, str) or item not in needed:
            return "verdicts[%d].item is not a check item or trait id for this view" % i, [], False
        if item in seen:
            return "verdicts[%d].item %s is given twice" % (i, item), [], False
        if res not in VERDICT_VALUES:
            return "verdicts[%d].result must be yes, no or not_in_frame" % i, [], False
        if res == NOT_IN_FRAME and item not in MAY_BE_OUT_OF_FRAME:
            return "verdicts[%d]: not_in_frame is only for %s" % (i, ", ".join(MAY_BE_OUT_OF_FRAME)), [], False
        if not isinstance(reason, str):
            return "verdicts[%d].reason must be a string" % i, [], False
        seen[item] = {"item": item, "result": res, "reason": reason[:MAX_REASON]}
    missing = [x for x in needed if x not in seen]
    if missing:
        return "verdicts are missing items: %s" % ", ".join(missing), [], False
    ordered = [seen[x] for x in needed]
    # 모든 항목이 yes 이거나 (몸, 머리만) not_in_frame 이면 통과
    passed = all(v["result"] in ("yes", NOT_IN_FRAME) for v in ordered)
    return None, ordered, passed


def view_passes(code, report_passed):
    """장면 하나 통과 = 코드 확인 통과 + 랜드마크 찾음 + 에이전트 보고 통과."""
    return bool(code and code["ok"] and code["landmarks_found"] and report_passed)

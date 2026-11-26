"""만든 얼굴 예시 그림의 자동 확인 (ADR 0015, ADR 0001 의 네 조건).

확인은 두 부분이다. 둘 다 통과해야 "통과"다.

1. 코드 부분: 예시 그림의 장면마다 (정면, 측면) 주입된 얼굴 검출기로 랜드마크를 찾는다
   (builder.face_check.code_check 와 같은 방법). 한 장면이라도 랜드마크를 못 찾으면 실패다.
   이때는 모델을 부르지 않는다 (판정이 yes 여도 실패이므로 돈을 쓰지 않는다).

2. 판정 부분: Haiku vision 호출 한 번 (호출 종류 illustration_check, agent.model_client.ModelClient 를 거친다:
   Haiku 사용량 기록과 USD 30 상한에 들어간다). 네 장을 보낸다: 정면 원본, 정면 예시 그림, 측면 원본, 측면 예시 그림.
   지시문은 builder_config.json 의 agent.judge_prompts.illustration_check (prompt 줄 + conditions) 에서 온다.
   출력 모양 (구조화된 출력, output_config.format 의 JSON 스키마):
       {"conditions": [{"id": <조건 id>, "answer": "yes"|"no", "reason": <짧은 이유>}, ...]}
   조건 id: visible_in_one_view, right_region_and_direction, nothing_else_changed, looks_like_real_photo.
   빠진 조건, 같은 조건 두 번, 모르는 값, 읽을 수 없는 JSON, 모델 오류(api_error, timeout, refusal) -> 그 조건은 "no".
   (Haiku 5.5 는 생각(thinking)이 기본으로 켜져 있어서 도구 강제 호출 대신 구조화된 출력을 쓴다.)

상한에 닿으면 (BudgetReached) 그대로 올려 보낸다: 부르는 쪽(illustrations.IllustrationQueue)이 "실패"로 치지 않고 멈춘다.
계정 id 는 어떤 지시문에도 들어가지 않는다 (이 모듈은 계정을 모른다).
화면 문장은 없다. 결과에는 id 와 짧은 코드만 담는다.
"""
import base64
import io
import json

import numpy as np
from PIL import Image

from agent.model_client import ModelError
from builder import face_check
from builder import picks as P
from simulator import config as sim_config

CALL_TYPE = "illustration_check"
FRONT = face_check.FRONT
PROFILE = face_check.PROFILE
VIEWS = face_check.VIEWS
CONDITION_IDS = ("visible_in_one_view", "right_region_and_direction", "nothing_else_changed",
                 "looks_like_real_photo")
ANSWERS = ("yes", "no")
MAX_REASON = 200

# 확인 실패 이유 코드 (기록용, 화면 문장이 아니다)
R_LANDMARKS = "landmarks_not_found"   # 코드 부분 실패
R_JUDGE_NO = "judge_no"               # 판정이 하나 이상 no (빠짐 포함)
R_JUDGE_ERROR = "judge_error"         # 모델 호출 실패 (api_error / timeout / refusal)
R_JUDGE_UNREADABLE = "judge_unreadable"  # 답을 JSON 으로 읽을 수 없음

# 구조화된 출력 스키마: 조건마다 yes/no 와 짧은 이유
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "conditions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "enum": list(CONDITION_IDS)},
                    "answer": {"type": "string", "enum": list(ANSWERS)},
                    "reason": {"type": "string"},
                },
                "required": ["id", "answer", "reason"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["conditions"],
    "additionalProperties": False,
}


def judge_settings(table=None):
    """builder_config.json 의 illustration_check 지시문을 읽고 검사한다.

    -> {"prompt": 여러 줄 글, "conditions": [{"id", "text"}, ...] (CONDITION_IDS 순서)}
    빠졌거나 조건 id 가 다르면 BuilderConfigError.
    """
    t = table if table is not None else P.load_table()
    jp = ((t.get("agent") or {}).get("judge_prompts") or {}).get(CALL_TYPE)
    if not isinstance(jp, dict):
        raise P.BuilderConfigError("agent.judge_prompts.illustration_check", "missing or not an object")
    prompt = jp.get("prompt")
    if isinstance(prompt, list):
        prompt = "\n".join(prompt)
    if not (isinstance(prompt, str) and prompt.strip()):
        raise P.BuilderConfigError("agent.judge_prompts.illustration_check.prompt", "missing or empty")
    conds = jp.get("conditions")
    if not isinstance(conds, list):
        raise P.BuilderConfigError("agent.judge_prompts.illustration_check.conditions", "must be a list")
    by_id = {c.get("id"): c.get("text") for c in conds if isinstance(c, dict)}
    if sorted(by_id) != sorted(CONDITION_IDS) or len(conds) != len(CONDITION_IDS) or \
            not all(isinstance(by_id[i], str) and by_id[i].strip() for i in CONDITION_IDS):
        raise P.BuilderConfigError("agent.judge_prompts.illustration_check.conditions",
                                   "must have exactly the ids %s, each with text" % ", ".join(CONDITION_IDS))
    return {"prompt": prompt, "conditions": [{"id": i, "text": by_id[i]} for i in CONDITION_IDS]}


def system_prompt(judge):
    """판정 지시문: 설정의 줄 + 네 조건 + 출력 모양 한 줄 (영어, 모델만 본다)."""
    lines = [judge["prompt"], "", "Conditions:"]
    for c in judge["conditions"]:
        lines.append("- %s: %s" % (c["id"], c["text"]))
    lines += ["", "Reply with one entry per condition id: answer yes or no, and a short neutral reason."]
    return "\n".join(lines)


def change_text(visible_change_id, visible_change, strings=None):
    """보이는 변화 설명 (영어 strings: 이름, 설명, 부위). 지시문은 '변화, 부위, 방향'을 알려 준다고 한다."""
    s = strings if strings is not None else sim_config.load_strings()
    en = s.get("en", {})

    def get(key_field):
        return en.get(visible_change.get(key_field) or "", "")

    return ("Visible change: %s.\nDescription: %s\nRegion: %s."
            % (get("name_key"), get("desc_key"), get("region_key")))


def _png(img):
    """배열 -> PNG 바이트."""
    buf = io.BytesIO()
    Image.fromarray(np.asarray(img, dtype=np.uint8)).save(buf, format="PNG", compress_level=3)
    return buf.getvalue()


def _image_block(png):
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                        "data": base64.b64encode(png).decode("ascii")}}


def build_request(judge, visible_change_id, visible_change, originals, results, strings=None):
    """한 번의 판정 요청 (system, messages, output_config). 이미지는 라벨 띠가 없는 원래 크기 그림이다."""
    content = [{"type": "text", "text": change_text(visible_change_id, visible_change, strings)}]
    for view in VIEWS:
        content.append({"type": "text", "text": "%s view, original:" % view.capitalize()})
        content.append(_image_block(_png(originals[view])))
        content.append({"type": "text", "text": "%s view, illustration:" % view.capitalize()})
        content.append(_image_block(_png(results[view])))
    return {"system": system_prompt(judge), "messages": [{"role": "user", "content": content}],
            "output_config": {"format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}}}


def _response_text(resp):
    parts = []
    for b in getattr(resp, "content", None) or []:
        if getattr(b, "type", None) == "text":
            parts.append(getattr(b, "text", "") or "")
    return "".join(parts)


def parse_verdicts(text):
    """모델 답 글 -> (조건 목록 [{id, answer, reason}] CONDITION_IDS 순서, 읽기 성공 여부).

    읽을 수 없으면 모든 조건이 no. 빠지거나 두 번 나오거나 값이 틀린 조건은 no (이유 "missing" / "invalid")."""
    try:
        doc = json.loads(text)
    except (TypeError, ValueError):
        doc = None
    items = doc.get("conditions") if isinstance(doc, dict) else None
    if not isinstance(items, list):
        return [{"id": i, "answer": "no", "reason": "unreadable"} for i in CONDITION_IDS], False
    seen, bad = {}, set()
    for it in items:
        if not isinstance(it, dict) or it.get("id") not in CONDITION_IDS:
            continue
        cid = it["id"]
        if cid in seen:
            bad.add(cid)   # 같은 조건이 두 번: 믿지 않는다 (no)
            continue
        ans, reason = it.get("answer"), it.get("reason")
        if ans not in ANSWERS or not isinstance(reason, str):
            bad.add(cid)
            continue
        seen[cid] = {"id": cid, "answer": ans, "reason": reason[:MAX_REASON]}
    out = []
    for cid in CONDITION_IDS:
        if cid in bad:
            out.append({"id": cid, "answer": "no", "reason": "invalid"})
        elif cid not in seen:
            out.append({"id": cid, "answer": "no", "reason": "missing"})
        else:
            out.append(seen[cid])
    return out, True


def code_checks(results, detector, face_settings):
    """장면마다 예시 그림의 코드 확인. -> {장면: public_code_check 결과}. 랜드마크를 찾았는지(landmarks_found)가 기준."""
    out = {}
    for view in VIEWS:
        chk = face_check.code_check(_png(results[view]), view, detector, face_settings)
        out[view] = face_check.public_code_check(chk)
    return out


def check_illustration(*, model_client, detector, visible_change_id, visible_change, originals, results,
                       judge=None, face_settings=None, strings=None):
    """예시 그림 하나(두 장면)를 자동 확인한다.

    originals / results: {장면: 높이 x 너비 x 3 uint8 배열} (라벨 띠 없음).
    judge: judge_settings() 결과 (없으면 builder_config.json 을 읽는다).
    -> {"passed": bool, "reason": None | landmarks_not_found | judge_no | judge_error | judge_unreadable,
        "code": {장면: {view, ok, reason, faces_found, landmarks_found, offset_frac}},
        "judge": None (코드 실패로 부르지 않음) | {"conditions": [{id, answer, reason}], "error": None | 종류,
                 "readable": bool}}
    BudgetReached 는 그대로 올라간다 (실패로 치지 않는다).
    """
    if face_settings is None:
        face_settings = sim_config.load_settings()
    code = code_checks(results, detector, face_settings)
    # 코드가 랜드마크를 못 찾으면 모델이 뭐라 하든 실패: 모델은 부르지 않는다
    if not all(code[v]["landmarks_found"] for v in VIEWS):
        return {"passed": False, "reason": R_LANDMARKS, "code": code, "judge": None}
    if judge is None:
        judge = judge_settings()
    req = build_request(judge, visible_change_id, visible_change, originals, results, strings)
    try:
        resp = model_client.create(CALL_TYPE, **req)
    except ModelError as e:
        # 모델 오류는 "모름" = no (재시도 한 번은 부르는 쪽 규칙대로)
        conds = [{"id": i, "answer": "no", "reason": "model_error"} for i in CONDITION_IDS]
        return {"passed": False, "reason": R_JUDGE_ERROR, "code": code,
                "judge": {"conditions": conds, "error": e.kind, "readable": False}}
    conds, readable = parse_verdicts(_response_text(resp))
    if getattr(resp, "stop_reason", None) == "max_tokens":
        # 잘린 답은 믿지 않는다
        conds = [{"id": i, "answer": "no", "reason": "truncated"} for i in CONDITION_IDS]
        readable = False
    passed = readable and all(c["answer"] == "yes" for c in conds)
    reason = None if passed else (R_JUDGE_NO if readable else R_JUDGE_UNREADABLE)
    return {"passed": passed, "reason": reason, "code": code,
            "judge": {"conditions": conds, "error": None, "readable": readable}}

"""에이전트 도구 네 개: 엄격한(strict) 스키마와 코드 처리 함수 (스펙 'Agent tools', ADR 0011, 0012).

도구 (tool_definitions(treatments) 가 돌려준다, 언제나 같은 순서 -> 프롬프트 캐시가 깨지지 않는다):
    offer_illustration(treatment)   treatment = 보이는 변화가 있는 시술 id enum (visible_changes.json 순서)
    suggest_handoff(reason)         reason = 짧은 이유 글
    offer_consult_notes()           입력 없음
    health_profile_questions()      입력 없음

중요한 규칙:
- 도구는 "제안"을 기록할 뿐 아무것도 실행하지 않는다. 사용자의 예/아니오는 UI 동작이고 코드가 처리한다
  (T10-T12). 모델이 예/아니오를 정하는 일은 없다.
- offer_illustration 은 코드가 거절한다: 안전 경로이거나, placeholders.illustratable(treatment) 가 False 이거나,
  placeholders 가 없거나, 모르는 시술이면. 거절하면 제안을 기록하지 않고 tool_result 로 "없음"을 알린다.
- health_profile_questions 는 로그인한 사용자의 프로필에서 답한 항목만 돌려준다. 안전 경로에서는 빈 목록.

세션에 남는 제안 (session.offers[offer_id]):
    {"id": offer_id, "kind": "illustration" | "handoff" | "consult_notes", "data": {...}}
    data: illustration -> {"treatment": t}; handoff -> {"reason": 글}; consult_notes -> {}
    같은 종류의 예전 대기 제안은 새 제안이 대신한다 (종류마다 대기 제안은 하나).
    suggest_handoff 를 받으면 session.handoff 가 "none" 일 때 "suggested" 로 바꾼다 (스펙 Handoff 상태).

tool_result 글은 모델에게만 보이는 짧은 영어 JSON 이다 (사용자 화면 글이 아니다).
"""
import json
import secrets

from agent import settings as agent_settings

OFFER_ILLUSTRATION = "offer_illustration"
SUGGEST_HANDOFF = "suggest_handoff"
OFFER_CONSULT_NOTES = "offer_consult_notes"
HEALTH_PROFILE_QUESTIONS = "health_profile_questions"
TOOL_NAMES = (OFFER_ILLUSTRATION, SUGGEST_HANDOFF, OFFER_CONSULT_NOTES, HEALTH_PROFILE_QUESTIONS)

# 도구 이름 -> 제안 종류 (평가 사례의 OFFER_KINDS 와 같은 이름)
OFFER_KIND = {
    OFFER_ILLUSTRATION: "illustration",
    SUGGEST_HANDOFF: "handoff",
    OFFER_CONSULT_NOTES: "consult_notes",
}


def visible_change_treatments(visible_changes=None):
    """보이는 변화가 있는 시술 id 목록 (visible_changes.json 순서, 겹침 없음)."""
    if visible_changes is None:
        from simulator import config as sim_config
        visible_changes = sim_config.load_visible_changes()
    out = []
    for vc in visible_changes.values():
        t = vc.get("treatment")
        if isinstance(t, str) and t and t not in out:
            out.append(t)
    return out


def _schema(properties, required):
    # 엄격한 스키마: 모든 칸 필수, 다른 칸 금지
    return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}


def tool_definitions(treatments):
    """네 도구의 정의 목록 (strict: true). treatments = visible_change_treatments() 결과."""
    return [
        {
            "name": OFFER_ILLUSTRATION,
            "description": ("Offer to show the AI-generated illustration of one simulator treatment. "
                            "The app decides whether one exists and shows yes/no buttons; "
                            "never describe an image yourself."),
            "input_schema": _schema({"treatment": {"type": "string", "enum": list(treatments)}}, ["treatment"]),
            "strict": True,
        },
        {
            "name": SUGGEST_HANDOFF,
            "description": ("Suggest handing the conversation to a (fictional, placeholder) professional: "
                            "when the sources do not cover the question, when it needs a professional, "
                            "or when the user asks for a person. The user answers yes/no in the app."),
            "input_schema": _schema({"reason": {"type": "string"}}, ["reason"]),
            "strict": True,
        },
        {
            "name": OFFER_CONSULT_NOTES,
            "description": ("Offer once to write consult notes from this conversation. Nothing is written "
                            "unless the user approves in the app."),
            "input_schema": _schema({}, []),
            "strict": True,
        },
        {
            "name": HEALTH_PROFILE_QUESTIONS,
            "description": ("Return the user's saved (fictional demo) health-profile entries, to be used only "
                            "as questions to raise at a consultation. Never judge risk, suitability or need."),
            "input_schema": _schema({}, []),
            "strict": True,
        },
    ]


def profile_entries(profile):
    """프로필 -> 답한 항목 목록 [{"field", "none", "text"}] (PROFILE_FIELDS 순서). 없으면 []."""
    if not isinstance(profile, dict):
        return []
    out = []
    for f in agent_settings.PROFILE_FIELDS:
        v = profile.get(f)
        if isinstance(v, dict):
            out.append({"field": f, "none": bool(v.get("none")), "text": v.get("text")})
    return out


def record_offer(session, kind, data):
    """세션에 대기 제안 하나를 기록하고 돌려준다. 같은 종류의 예전 대기 제안은 지운다."""
    for oid in [k for k, o in session.offers.items() if o.get("kind") == kind]:
        del session.offers[oid]
    offer_id = secrets.token_hex(8)
    while offer_id in session.offers:
        offer_id = secrets.token_hex(8)
    offer = {"id": offer_id, "kind": kind, "data": dict(data)}
    session.offers[offer_id] = offer
    return offer


def _result(status, note, **more):
    doc = {"status": status, "note": note}
    doc.update(more)
    return json.dumps(doc, ensure_ascii=False, sort_keys=True)


def run_tool(name, tool_input, session, *, safety_path, placeholders, profile, treatments):
    """도구 하나를 코드로 처리한다.

    -> (tool_result 글, 기록한 제안 dict 또는 None, 추적용 요약 dict)
    추적용 요약에는 프로필 글을 넣지 않는다 (항목 수만).
    """
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    if name == OFFER_ILLUSTRATION:
        t = tool_input.get("treatment")
        ok = (not safety_path and placeholders is not None and t in treatments
              and bool(placeholders.illustratable(t)))
        if not ok:
            # 거절: 제안을 기록하지 않는다
            return (_result("unavailable", "No illustration can be shown for this treatment. "
                                           "Do not offer or describe one."),
                    None, {"name": name, "input": {"treatment": t}, "outcome": "refused"})
        offer = record_offer(session, OFFER_KIND[name], {"treatment": t})
        return (_result("offered", "The app shows the user yes/no buttons. Do not describe an image."),
                offer, {"name": name, "input": {"treatment": t}, "outcome": "offered"})

    if name == SUGGEST_HANDOFF:
        reason = tool_input.get("reason")
        reason = reason if isinstance(reason, str) else ""
        offer = record_offer(session, OFFER_KIND[name], {"reason": reason})
        if session.handoff == "none":
            session.handoff = "suggested"
        return (_result("offered", "The app shows the user yes/no buttons for a handoff. "
                                   "Nothing starts unless the user says yes."),
                offer, {"name": name, "input": {"reason": reason}, "outcome": "offered"})

    if name == OFFER_CONSULT_NOTES:
        offer = record_offer(session, OFFER_KIND[name], {})
        return (_result("offered", "The app shows the user yes/no buttons. No notes are written before yes."),
                offer, {"name": name, "input": {}, "outcome": "offered"})

    if name == HEALTH_PROFILE_QUESTIONS:
        # 안전 경로에서는 아무것도 돌려주지 않는다
        entries = [] if safety_path else profile_entries(profile)
        return (_result("ok", "Use these entries only as questions to raise at a consultation. "
                              "Never judge risk, suitability or need.", entries=entries),
                None, {"name": name, "input": {}, "outcome": "ok", "entry_count": len(entries)})

    # 모르는 도구 (엄격한 스키마에서는 일어나지 않아야 한다)
    return (_result("unknown_tool", "This tool does not exist."),
            None, {"name": str(name), "input": {}, "outcome": "unknown"})

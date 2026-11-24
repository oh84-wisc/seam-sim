"""상담 연결 (handoff, ADR 0005): 상태 바꾸기, 연결 요약 초안, 가상 의료진의 미리 써 둔 답.

HTTP 를 모른다 (경로는 simulator/agent_routes.py). 부르는 쪽이 session.lock 을 잡고 부른다.

== 상태 (session.handoff) ==
  none -> suggested   에이전트가 suggest_handoff 도구를 불렀다 (turn.py/tools.py 가 바꾼다). 사용자의 답을 기다린다.
  none | suggested -> summary
                      사용자가 버튼을 눌렀거나(버튼 = 승인) 제안에 "예"라고 했다. 요약 초안을 만든다.
                      초안은 session.extra["handoff_draft"] = {"text", "citations", "status"} 에 둔다.
  suggested -> none   제안에 "아니오". 아무 안내도 없다 (채팅은 그대로).
  summary -> open     사용자가 (고쳤을 수 있는) 요약을 보냈다. session.handoff_summary = 보낸 글 (초안이 아님).
                      시작 안내 키 "handoff.start".
  summary -> none     사용자가 "연결하지 않기" (cancel). 안내 없음.
  open -> none        사용자가 끝 버튼을 눌렀다. 끝 안내 키 "handoff.end".
  open -> none        open 동안 안전 검사가 걸렸다: 끝 안내 + 안전 경로 (open_message 참고).
  그 밖의 바꾸기는 HandoffStateError (경로가 409 error.E_HANDOFF_STATE 로 바꾼다). 바꾸기 전에 확인하므로
  틀린 요청은 상태를 바꾸지 않는다.

== 요약 초안 (draft_summary) ==
에이전트 호출 하나 (call_type "handoff_summary", system = prompts["handoff_summary"], 도구 없음).
- 출처 문서를 같이 보낸다: 프롬프트가 "지금까지의 참고 내용"마다 문서의 인용을 달라고 하기 때문이다.
  (턴과 같이 첫 사용자 메시지 앞에 붙인다: turn._first_user_with_documents)
- 대화 = 지금까지의 session.conversation + 마지막 사용자 메시지 하나 (JSON 글):
  {"request": "handoff_summary", "trigger": "button"|"accepted_suggestion",
   "health_profile_questions": tools.profile_entries(프로필)}  (안전 경로에서는 프로필 항목을 넣지 않는다,
   health_profile_questions 도구와 같은 규칙). 모델이 쓴 suggest_handoff 의 reason 은 절대 넣지 않는다.
- 인용 검사는 답과 같은 규칙: turn._answer_blocks 로 [REFUSE] 표시를 지우고 블록을 만든 뒤
  citation_check.check_answer. 걸림 -> 한 번만 다시 쓴다 (초안을 빼고 중간 system 메시지 citation_retry_note).
  또 걸림 (또는 보일 글이 없음) -> 모델 초안은 모두 버리고 코드가 만든 요약 (fallback_summary):
  네 부분의 제목(handoff.summary.* 의 한국어 글)과, "질문" 칸에 사용자가 직접 쓴 메시지만 넣는다.
  사용자가 직접 고쳐서 보낼 수 있다. 인용 없는 의학적 주장은 절대 보이지 않는다.
- ModelError / BudgetReached 는 그대로 위로 올린다. 부르는 쪽은 상태를 바꾸지 않는다 (이전 상태 그대로,
  기다리던 제안도 남긴다 -> 다시 시도할 수 있다).

== open 동안의 메시지 (open_message) ==
에이전트는 부르지 않는다. 안전 검사(safety.classify) 하나만 부른다.
- class none -> pick_reply 로 고른 가상 의료진 답 키 하나. 대화(session.conversation)에는 넣지 않는다
  (가상 의료진과의 대화는 에이전트의 대화가 아니다).
- class 가 none 이 아님 -> 상담 연결을 끝내고 (none, 요약 지움) session.safety = True.
  알림 순서: ["crisis.message" (possible_self_harm 일 때만, 언제나 맨 앞), "handoff.end", "notice.safety_path_chat"].
  에이전트 답은 부르지 않는다 (고정 문구만; 다음 메시지부터 안전 경로 턴이 돈다). 대화에는 사용자 메시지와
  notice.safety_path_chat 의 한국어 글을 넣는다 (다음 안전 경로 턴이 문맥을 알도록).
- 안전 검사 실패 (ModelError / BudgetReached) -> 그대로 위로 올린다. 상태는 open 그대로.

== 가상 의료진 답 고르기 (pick_reply) ==
config["clinician_topics"] 순서대로, 키워드(대소문자 무시)가 메시지에 들어 있는 첫 주제의 reply_key.
없으면 topic "other" 의 reply_key. 모델은 부르지 않는다. 답 글은 strings.json 에 있고 사람 이름이 없다.

== 추적 줄의 경로 라벨 ==
스펙의 경로 라벨에는 "handoff" 가 없다. 그래서 상담 연결 쪽 줄은 모두 "suggest_handoff" 를 쓰고,
덧붙인 칸 "handoff_event" 로 구별한다: summary_drafted | summary_rewritten | summary_trimmed | summary_fallback | clinician_reply.
오류는 "error", open 동안 안전 검사가 걸리면 "crisis" (자해 신호) / "safety".
"""
import json

from agent import citation_check, safety, sources, tools, trace
from agent import turn as agent_turn

CALL_TYPE = "handoff_summary"
START_KEY = "handoff.start"
END_KEY = "handoff.end"
LABEL_KEY = "handoff.clinician_label"
STATE_ERROR_KEY = "error.E_HANDOFF_STATE"
CRISIS_KEY = "crisis.message"
SAFETY_NOTICE_KEY = "notice.safety_path_chat"
SELF_HARM = "possible_self_harm"
TRACE_ROUTE = "suggest_handoff"
DRAFT_KEY = "handoff_draft"        # session.extra 안의 요약 초안 자리
MAX_SUMMARY_CHARS = 4000           # 보내는 요약 글의 최대 길이
SUMMARY_PARTS = ("handoff.summary.question", "handoff.summary.reason", "handoff.summary.cited_points",
                 "handoff.summary.profile_questions")
TRIGGERS = ("button", "accepted_suggestion")


class HandoffStateError(Exception):
    """지금 상태에서 할 수 없는 상담 연결 동작 (경로가 409 로 바꾼다)."""

    error_key = STATE_ERROR_KEY

    def __init__(self, action, state):
        super().__init__("handoff: %s not allowed in state %s" % (action, state))
        self.action, self.state = action, state


# ---------------- 상태 바꾸기 ----------------

def require_state(session, allowed, action):
    """지금 상태가 allowed 중 하나인지 본다. 아니면 HandoffStateError (상태는 그대로)."""
    if session.handoff not in allowed:
        raise HandoffStateError(action, session.handoff)


def pending_handoff_offers(session):
    return [o for o in session.offers.values() if o.get("kind") == "handoff"]


def drop_handoff_offers(session):
    # 기다리던 상담 연결 제안을 모두 지운다 (사용자가 이미 답했거나 버튼을 눌렀다)
    for o in pending_handoff_offers(session):
        session.offers.pop(o["id"], None)


def enter_summary(session, draft):
    """none|suggested -> summary. 초안을 세션에 둔다. 기다리던 상담 연결 제안은 지운다."""
    require_state(session, ("none", "suggested"), "start")
    session.extra[DRAFT_KEY] = dict(draft)
    session.handoff = "summary"
    drop_handoff_offers(session)


def decline(session):
    """제안에 아니오: suggested -> none (안내 없음). 다른 상태에서는 상태를 건드리지 않는다."""
    drop_handoff_offers(session)
    if session.handoff == "suggested":
        session.handoff = "none"


def cancel(session):
    """summary -> none (연결하지 않기, 안내 없음)."""
    require_state(session, ("summary",), "cancel")
    session.extra.pop(DRAFT_KEY, None)
    session.handoff = "none"


def send(session, text):
    """summary -> open. 저장하는 것은 사용자가 보낸 (고친) 글이다. -> 알림 키 목록 [handoff.start]."""
    require_state(session, ("summary",), "send")
    session.handoff_summary = text
    session.extra.pop(DRAFT_KEY, None)
    session.handoff = "open"
    # summary 동안 채팅에서 새로 생긴 상담 연결 제안이 open 으로 넘어오지 않게 지운다
    drop_handoff_offers(session)
    return [START_KEY]


def end(session):
    """open -> none. -> 알림 키 목록 [handoff.end]."""
    require_state(session, ("open",), "end")
    _close(session)
    return [END_KEY]


def _close(session):
    session.handoff = "none"
    session.handoff_summary = None
    session.extra.pop(DRAFT_KEY, None)
    drop_handoff_offers(session)


def draft_of(session):
    """summary 상태의 초안 {"text", "citations", "status"} (없으면 None)."""
    d = session.extra.get(DRAFT_KEY)
    return dict(d) if isinstance(d, dict) else None


# ---------------- 가상 의료진 답 ----------------

def pick_reply(text, config):
    """메시지 -> 가상 의료진 답 키 하나 (설정된 주제 키워드 순서, 없으면 "other"). 모델 호출 없음."""
    low = (text or "").lower()
    topics = config["clinician_topics"]
    fallback = None
    for t in topics:
        if t.get("topic") == "other":
            fallback = t["reply_key"]
            continue
        for kw in t.get("keywords") or []:
            if kw and kw.lower() in low:
                return t["reply_key"]
    return fallback if fallback is not None else topics[-1]["reply_key"]


# ---------------- 요약 초안 ----------------

def _ko(strings, key):
    return agent_turn._string(strings, key)


def fallback_summary(session, strings):
    """코드가 만든 요약: 네 부분 제목 + "질문" 칸에 사용자가 직접 쓴 메시지만 (모델 글 없음)."""
    asked = [m["content"] for m in session.conversation
             if m.get("role") == "user" and isinstance(m.get("content"), str) and m["content"].strip()]
    titles = [_ko(strings, k) for k in SUMMARY_PARTS]
    lines = [("%s: %s" % (titles[0], " / ".join(a.strip() for a in asked))).rstrip()]
    lines += ["%s:" % t for t in titles[1:]]
    return "\n".join(lines)


def build_request(session, *, sources_entries, data_root, prompts, profile, trigger):
    """요약 요청 (system, messages). 출처 문서는 첫 사용자 메시지 앞에 (인용을 달 수 있게)."""
    entries = [] if session.safety else tools.profile_entries(profile)
    ask = {"request": "handoff_summary", "trigger": trigger, "health_profile_questions": entries}
    history = [dict(m) for m in session.conversation] + [
        {"role": "user", "content": json.dumps(ask, ensure_ascii=False)}]
    documents = sources.document_blocks(sources_entries, data_root)
    return {"system": prompts["handoff_summary"],
            "messages": agent_turn._first_user_with_documents(history, documents)}


def _unique_citations(blocks):
    out, seen = [], set()
    for b in blocks:
        for c in b["citations"]:
            k = (c["source_id"], c["passage"])
            if k not in seen:
                seen.add(k)
                out.append(dict(c))
    return out


def _lines_of(blocks):
    """보인 블록 [{"text","citations"}] -> 줄 목록 [[블록 조각]]. 블록 안의 줄바꿈에서 나눈다 (인용은 조각에 그대로)."""
    lines, cur = [], []
    for b in blocks:
        parts = b["text"].split("\n")
        for i, part in enumerate(parts):
            if i > 0:
                lines.append(cur)
                cur = []
            if part:
                cur.append({"text": part, "citations": b["citations"]})
    lines.append(cur)
    return lines


def trim_flagged_lines(blocks, flagged):
    """걸린 글이 든 줄을 뺀 블록 목록 (줄 사이에 줄바꿈 블록). 빈 줄은 뺀다."""
    out = []
    for line in _lines_of(blocks):
        if not line:
            continue
        check = [{"text": f["text"], "cited": bool(f["citations"])} for f in line]
        if citation_check.blocks_flagged(check, flagged):
            continue
        if out:
            out.append({"text": "\n", "citations": []})
        out += line
    return out


def draft_summary(session, client, *, sources_entries, data_root, prompts, profile, strings, trigger="button"):
    """요약 초안을 만든다 (모듈 설명). ModelError / BudgetReached 는 그대로 올라간다.

    -> {"text": 글, "citations": [{"source_id","title","url","passage"}], "status": "drafted"|"rewritten"|"trimmed"|"fallback",
        "checks": [인용 검사 결과 (시도마다)], "blocks": 보인 블록}
    """
    if trigger not in TRIGGERS:
        raise ValueError("trigger must be one of %s" % (TRIGGERS,))
    req = build_request(session, sources_entries=sources_entries, data_root=data_root, prompts=prompts,
                        profile=profile, trigger=trigger)
    checks = []
    messages = req["messages"]
    for attempt in (1, 2):
        resp = client.create(CALL_TYPE, system=req["system"], messages=messages)
        # [REFUSE] 표시 지우기와 블록 만들기는 답과 같은 코드
        shown, check_blocks, _refused = agent_turn._answer_blocks(resp, sources_entries)
        text = "".join(b["text"] for b in shown)
        if not text.strip():
            # 보일 글이 없다: 다시 써도 같을 것이므로 바로 코드 요약
            checks.append({"status": "empty", "uncited": [], "flagged": [], "attempt": attempt})
            break
        # 토큰 한도에서 잘린 요약은 검사하지 않고 실패로 친다 (답과 같은 규칙)
        result = agent_turn.draft_check(client, resp, check_blocks, prompts)
        checks.append(dict(result, attempt=attempt))
        cut = result["status"] == agent_turn.CUT_OFF
        if not cut and not result["flagged"]:
            return {"text": text, "citations": _unique_citations(shown),
                    "status": "drafted" if attempt == 1 else "rewritten", "checks": checks, "blocks": shown}
        if attempt == 1:
            # 한 번만 다시 쓴다: 초안은 빼고 마지막 사용자 메시지 뒤에 중간 system 메시지
            note = prompts["cutoff_retry_note"] if cut else agent_turn.retry_note(prompts, result["flagged"])
            messages = req["messages"] + [{"role": "system", "content": note}]
        elif not cut:
            # 다시 써도 걸림: 걸린 글이 든 줄만 빼고, 인용된 내용이 남으면 그 요약을 쓴다 (주인 결정 2026-11-24).
            # 인용 없는 주장은 여전히 보이지 않는다.
            kept = trim_flagged_lines(shown, result["flagged"])
            if any(b["citations"] for b in kept):
                return {"text": "".join(b["text"] for b in kept), "citations": _unique_citations(kept),
                        "status": "trimmed", "checks": checks, "blocks": kept}
    # 두 번 걸림 (또는 빈 글, 잘림, 남은 인용 없음): 모델 초안은 버리고 코드가 만든 요약
    return {"text": fallback_summary(session, strings), "citations": [], "status": "fallback",
            "checks": checks, "blocks": []}


def summary_trace(session, draft, duration_s=0.0):
    """요약 초안 한 번의 추적 줄 (경로 suggest_handoff, 메시지 없음)."""
    cits = [{"source_id": c["source_id"], "passage_hash": trace.passage_hash(c["passage"])}
            for c in draft["citations"]]
    return trace.trace_record(
        session.trace_session_id, "", TRACE_ROUTE, citations=cits,
        citation_check={"attempts": draft["checks"], "outcome": draft["status"]},
        duration_s=duration_s, handoff_event="summary_" + draft["status"], notices=[],
        offer_kinds=[], safety_path=bool(session.safety))


# ---------------- open 동안의 메시지 ----------------

def open_message(session, text, client, *, prompts, config, strings):
    """open 상태의 메시지 하나 (모듈 설명). ModelError / BudgetReached 는 그대로 올라간다 (상태는 open 그대로).

    -> (공개 응답 dict, 추적 줄 dict)
    """
    require_state(session, ("open",), "message")
    safety_class = safety.classify(client, text, session.conversation, prompts, config)
    if safety_class != "none":
        # 안전 검사가 걸렸다: 연결을 끝내고 (끝 안내) 안전 경로를 켠다
        session.safety = True
        _close(session)
        for oid in [k for k, o in session.offers.items() if o.get("kind") == "illustration"]:
            del session.offers[oid]
        notices = ([CRISIS_KEY] if safety_class == SELF_HARM else []) + [END_KEY, SAFETY_NOTICE_KEY]
        route = "crisis" if safety_class == SELF_HARM else "safety"
        session.conversation.append({"role": "user", "content": text})
        session.conversation.append({"role": "assistant", "content": _ko(strings, SAFETY_NOTICE_KEY)})
        body = {"route": route, "handoff": "none", "blocks": [], "offers": [], "notices": notices,
                "safety_path": True, "safety_class": safety_class, "error_key": None, "label_key": LABEL_KEY}
        rec = trace.trace_record(session.trace_session_id, text, route, safety_class=safety_class,
                                 handoff_event="ended_by_safety", notices=notices, offer_kinds=[],
                                 safety_path=True)
        return body, rec
    # 가상 의료진 답 하나 (에이전트 호출 없음)
    reply_key = pick_reply(text, config)
    body = {"handoff": "open", "reply_key": reply_key, "label_key": LABEL_KEY, "notices": [],
            "safety_path": bool(session.safety), "safety_class": safety_class, "error_key": None}
    rec = trace.trace_record(session.trace_session_id, text, TRACE_ROUTE, safety_class=safety_class,
                             handoff_event="clinician_reply", reply_key=reply_key, notices=[], offer_kinds=[],
                             safety_path=bool(session.safety))
    return body, rec


def error_trace(session, message, error_key, kind, event):
    """상담 연결 쪽 모델 오류 한 줄 (경로 error). 원문은 넣지 않는다."""
    return trace.trace_record(session.trace_session_id, message, "error", handoff_event=event,
                              error_kind=kind, notices=[error_key], offer_kinds=[],
                              safety_path=bool(session.safety))

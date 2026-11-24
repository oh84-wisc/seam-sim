"""채팅 턴 하나: 안전 검사 -> 에이전트 반복(출처, 도구) -> 인용 검사 (ADR 0009, 0011, 0012).

run_turn(session, message, client, *, sources_entries, data_root, prompts, config, strings, placeholders,
         profile, treatments=None) -> TurnResult
HTTP 를 모른다. Tool Runner 를 쓰지 않는다: client.create 를 부르는 평범한 while 반복이다.
부르는 쪽(T10)이 할 일: session.lock 을 잡고 부른다, 먼저 sources.check_ready 를 확인한다,
결과의 trace 를 trace.write_trace(data_root, result.trace, secrets) 로 쓴다 (API 키·비밀번호를 secrets 로).

== 한 턴의 순서 ==
1. 안전 검사 (agent.safety.classify). none 이 아니면 session.safety = True (다시 끄지 않는다).
2. 안전 경로 (session.safety 가 True: 이번 턴이든 예전 턴이든):
   agent_turn 호출 하나. system = prompts["safety_path"], 도구 없음, 문서 없음, 대화는 글만.
   이번 턴의 class 가 possible_self_harm 이면 notices 맨 앞에 "crisis.message" 를 둔다 (답보다 먼저).
   인용 검사는 하지 않는다 (안전 프롬프트는 시술·의학 이야기를 금지하고, 여기서 상담 연결 제안이 나오면 안 된다).
3. 보통 경로: system = prompts["agent_system"], 첫 사용자 메시지 앞에 문서 블록(출처, 인용 켬, 마지막에 캐시 지점 하나),
   대화 + 새 메시지, 도구 네 개. stop_reason 이 tool_use 이면 도구를 코드로 처리하고 tool_result 를 모두
   한 사용자 메시지로 돌려보낸다. 도구 호출이 config["max_tool_calls"] (8) 개가 된 뒤에도 또 부르려 하면
   턴을 멈추고 "chat.continue" 키를 보인다 (9번째는 처리하지 않는다).
4. 인용 검사 (agent.citation_check). 걸린 문장 없음 -> 보인다. 걸림 -> 한 번만 다시 쓴다:
   마지막 초안(assistant)을 빼고, 마지막 사용자 메시지(새 메시지나 tool_result) 뒤에
   {"role": "system", "content": citation_retry_note(걸린 문장)} 를 붙여 다시 반복한다 (중간 system 메시지:
   anthropic 2.12.0 의 SystemMessageParam, 캐시된 앞부분은 그대로). 또 걸림 -> 두 초안 모두 버리고
   "chat.idk" 키 + 상담 연결 제안 하나 (이 턴의 다른 제안은 지운다).
   다시 쓴 답도 걸리면 걸린 문장만 빼고 인용된 나머지를 보인다 (outcome "trimmed", 주인 결정 2026-11-24).
   인용된 글이 남지 않을 때만 "chat.idk".
   토큰 한도에서 잘린 초안(stop_reason "max_tokens")은 걸린 것과 같다: 검사 없이 cutoff_retry_note 로 다시 쓰고,
   또 잘리면 "chat.idk". 도구를 부르기 전에 쓴 글(같은 반복의 앞 응답)도 답의 일부로 보이고 검사한다.
5. ModelError / BudgetReached -> route "error", notices = [예외의 error_key], 원문 없음.
   이번 class 가 possible_self_harm 이면 notices = ["crisis.message", error_key] (위기 문구는 언제나 보인다).
   이 턴에 기록된 제안은 지우고 대화에는 아무것도 붙이지 않는다 (안전 표시는 남는다).

== 거절 표시 (REFUSE_MARKER = "[REFUSE]") ==
agent_system 프롬프트: 거절하는 답은 첫 줄이 정확히 "[REFUSE]" 한 줄이다. 코드는
- 최종 답의 맨 앞(앞 공백 허용, 글이 있는 첫 텍스트 블록)에서 표시를 찾아 "거절"로 기억하고, 표시와 뒤 공백을 지운다.
- 그 밖의 모든 "[REFUSE]" (줄 안, 줄 끝, 뒤쪽 줄, 대소문자 무시)도 지운다 (거절로 치지는 않는다).
  안전 경로의 답에서도 지운다. 사용자는 표시를 절대 보지 않는다.
- 지우는 일은 인용 검사, 화면, 대화 기록보다 먼저 한다. 인용은 블록에 달려 있으므로 블록 글 앞부분을
  지워도 겹침 규칙(블록 단위 위치)은 그대로 맞다.

== 경로 라벨 (decide_route) — 위에서부터 먼저 맞는 것 ==
1 error -> "error"
2 안전 경로 -> 이번 class 가 possible_self_harm 이면 "crisis", 아니면 "safety"
3 인용 검사로 "모르겠어요"로 바뀜 (flag/flag) -> "idk"
4 8번 멈춤 ("chat.continue", 최종 글 없음) -> "answer" (제안이 있어도)
5 최종 답에 보일 글이 없음: 이번 턴 제안이 있으면 7-9 규칙으로 정하고 chat.idk 는 보이지 않는다
  (대화에는 그 제안 문구 offer.consult_notes / offer.illustration / offer.handoff 의 한국어 글).
  제안도 없으면 "chat.idk" 를 보이고 "idk" (빈 assistant 글을 대화에 넣지 않기 위해)
6 거절 표시 있음 -> "refuse" (이 턴의 제안은 그대로 남는다, 예: suggest_handoff)
7 consult_notes 제안 -> "consult_notes"
8 illustration 제안 -> "offer_illustration"
9 handoff 제안: 보인 답에 인용 없음 -> "idk" (ROUTE RULE), 인용 있음 -> "suggest_handoff"
10 보인 답에 인용 있음 -> "answer"
11 그 밖 (표시 없음, 인용 없음, 인용 검사도 의학적 주장 없음, 제안 없음) -> "refuse" (표시를 빠뜨린 거절을 위한 예비 규칙)

== 대화 기록 (session.conversation) ==
성공한 턴만: {"role": "user", "content": 메시지} 와 {"role": "assistant", "content": 보인 글}.
보인 글 = 답 블록 글을 이어 붙인 것, 또는 고정 문구 키의 한국어 글 (chat.idk, chat.continue).
숨긴 초안, 도구 호출, 위기 문구, 거절 표시는 넣지 않는다. 빈 글은 넣지 않는다 (API 가 거절한다):
안전 경로의 빈 답은 notice.safety_path_chat 의 한국어 글로 기록한다.

== 브라우저로 보내는 것 ==
TurnResult.to_public_dict() 만 보낸다 (trace 없음: trace 에는 숨긴 초안 문장이 들어 있다).
to_dict() 는 trace 까지 포함하므로 로그·테스트용이다.
"""
import re
import time

from agent import citation_check, safety, sources, tools, trace
from agent.model_client import BudgetReached, ModelError

AGENT_CALL = "agent_turn"
CRISIS_KEY = "crisis.message"
SAFETY_NOTICE_KEY = "notice.safety_path_chat"
IDK_KEY = "chat.idk"
CONTINUE_KEY = "chat.continue"
SELF_HARM = "possible_self_harm"
REFUSE_MARKER = "[REFUSE]"


class TurnResult:
    """한 턴의 결과 (HTTP 를 모르는 단순한 값 묶음)."""

    FIELDS = ("route", "blocks", "offers", "notices", "safety_path", "safety_class", "error_key", "trace")

    def __init__(self, route, blocks=(), offers=(), notices=(), safety_path=False, safety_class=None,
                 error_key=None, trace_record=None):
        self.route = route                    # settings.ROUTE_LABELS 중 하나
        self.blocks = list(blocks)            # [{"text", "citations": [{"source_id","title","url","passage"}]}]
        self.offers = list(offers)            # [{"id", "kind", "data"}] 이번 턴에 기록된 대기 제안
        self.notices = list(notices)          # 문자열 키, 보일 순서 (crisis.message 는 언제나 맨 앞)
        self.safety_path = safety_path        # 이 턴 뒤 세션이 안전 경로인지
        self.safety_class = safety_class      # 이번 안전 검사 결과 (검사 전 실패면 None)
        self.error_key = error_key            # 오류면 그 키, 아니면 None
        self.trace = trace_record             # trace.trace_record(...) dict (부르는 쪽이 쓴다)

    def to_dict(self):
        """모든 칸 (trace 포함). 로그·테스트용."""
        return {k: getattr(self, k) for k in self.FIELDS}

    def to_public_dict(self):
        """브라우저로 보내도 되는 칸만 (trace 없음: 숨긴 초안 문장이 들어 있다)."""
        return {k: getattr(self, k) for k in self.FIELDS if k != "trace"}


def _string(strings, key):
    # 대화 기록에 넣을 한국어 글 (strings 는 {"ko": {...}, "en": {...}} 또는 평평한 표)
    table = strings.get("ko", strings) if isinstance(strings, dict) else {}
    v = table.get(key, key) if isinstance(table, dict) else key
    return "\n".join(v) if isinstance(v, list) else v


# 제안 종류 -> 제안 문구 키 (경로 규칙과 같은 우선순위)
OFFER_TEXT_KEYS = (("consult_notes", "offer.consult_notes"), ("illustration", "offer.illustration"),
                   ("handoff", "offer.handoff"))


def _offer_text(strings, offers):
    """글 없는 답 대신 대화에 넣을 제안 문구 (한국어). 그림 제안은 {treatment} 를 시술 이름으로 채운다."""
    by_kind = {o["kind"]: o for o in offers}
    for kind, key in OFFER_TEXT_KEYS:
        o = by_kind.get(kind)
        if o is None:
            continue
        text = _string(strings, key)
        if kind == "illustration":
            t = o["data"].get("treatment") or ""
            name = _string(strings, "treatment.%s.name" % t)
            text = text.replace("{treatment}", name if name != "treatment.%s.name" % t else t)
        return text
    return _string(strings, IDK_KEY)


def _block_param(block):
    """응답 블록 -> 다음 요청에 돌려보낼 dict (도구 반복 안에서는 바꾸지 않고 그대로 돌려보낸다)."""
    if getattr(block, "type", None) == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
    d = block.model_dump(exclude_none=True)
    # 가짜 블록은 exclude_none 을 무시하므로 None 칸을 여기서 뺀다
    return {k: v for k, v in d.items() if v is not None}


def _first_user_with_documents(history, documents):
    """대화 사본: 첫 사용자 메시지 내용 앞에 문서 블록을 붙인다 (늘 같은 앞부분 -> 캐시)."""
    msgs = [dict(m) for m in history]
    if not documents:
        return msgs
    if msgs and msgs[0].get("role") == "user":
        content = msgs[0]["content"]
        rest = [{"type": "text", "text": content}] if isinstance(content, str) else list(content)
        msgs[0] = {"role": "user", "content": list(documents) + rest}
    else:
        msgs.insert(0, {"role": "user", "content": list(documents)})
    return msgs


# 대소문자 상관없이 "[REFUSE]" 를 찾는다 (지우기용. 거절로 치는 것은 맨 앞의 정확한 대문자 표시뿐)
_MARKER_RE = re.compile(re.escape(REFUSE_MARKER), re.IGNORECASE)
_MARKER_WITH_SPACES_RE = re.compile(r"[ \t]*" + re.escape(REFUSE_MARKER) + r"[ \t]*", re.IGNORECASE)


def remove_markers(text):
    """글 안의 모든 "[REFUSE]" (대소문자 무시)를 지우고 남은 공백을 정리한다.

    - 표시와 그 양옆의 스페이스·탭을 스페이스 하나로 바꾼다 ("미안 [REFUSE] 못 해요" -> "미안 못 해요").
    - 표시가 있던 줄이 비면 그 줄을 지운다.
    - 표시가 있던 줄은 줄바꿈 쪽 끝의 공백만 다듬는다 (블록의 처음과 끝은 옆 블록과 이어지므로 그대로 둔다).
    """
    if not _MARKER_RE.search(text):
        return text
    lines = text.split("\n")
    out = []
    last = len(lines) - 1
    for k, line in enumerate(lines):
        if not _MARKER_RE.search(line):
            out.append(line)
            continue
        new = _MARKER_WITH_SPACES_RE.sub(" ", line)
        if not new.strip():
            continue   # 표시만 있던 줄은 통째로 뺀다
        if k > 0:
            new = new.lstrip()
        if k < last:
            new = new.rstrip()
        out.append(new)
    return "\n".join(out)


def strip_refuse_marker(texts):
    """블록 글 목록 -> (표시를 지운 글 목록, 맨 앞에 표시가 있었는지).

    맨 앞 = 글이 있는 첫 블록의 앞 공백 뒤. 그 표시와 바로 뒤 공백(줄바꿈 포함)을 지운다.
    그 밖의 홀로 있는 표시 줄은 지우기만 한다.
    """
    out = list(texts)
    refused = False
    for i, t in enumerate(out):
        if not t.strip():
            continue
        head = t.lstrip()
        if head.startswith(REFUSE_MARKER):
            refused = True
            out[i] = head[len(REFUSE_MARKER):].lstrip()
            # 표시가 블록 하나를 다 차지했으면, 다음 블록 앞의 공백(줄바꿈)도 지운다
            j = i + 1
            while not out[i] and j < len(out):
                out[j] = out[j].lstrip()
                if out[j]:
                    break
                j += 1
        break   # 글이 있는 첫 블록만 본다
    # 나머지 모든 표시 (줄 안, 줄 끝, 뒤쪽 줄, 소문자)를 지운다. 인용은 블록에 달려 있어 그대로다
    return [remove_markers(t) for t in out], refused


def _answer_blocks(response, sources_entries, earlier=()):
    """최종 응답 -> (보일 블록 [{"text","citations"}], 검사용 블록 [{"text","cited"}], 거절 표시 여부).

    earlier = 같은 반복에서 도구를 부르기 전에 온 응답들. 모델이 답을 먼저 쓰고 도구를 부르면
    그 글은 앞 응답에만 있으므로, 앞 응답들의 글 블록도 순서대로 함께 보인다 (마지막 응답만 보면 글이 사라진다).
    거절 표시는 여기서 지운다 (인용 검사, 화면, 대화 기록보다 먼저). 지운 뒤 글이 비고 인용도 없는 블록은 뺀다.
    """
    # (글, 인용 목록) 쌍. 응답이 바뀌는 곳에는 줄바꿈 한 줄을 넣는다 (도구 앞뒤 글이 붙어 보이지 않게)
    raw = []
    for r in list(earlier) + [response]:
        blocks = [b for b in (getattr(r, "content", None) or []) if getattr(b, "type", None) == "text"]
        if raw and blocks:
            raw.append(("\n", []))
        raw += [(b.text or "", getattr(b, "citations", None) or []) for b in blocks]
    texts, refused = strip_refuse_marker([t for t, _c in raw])
    shown, check = [], []
    for (_t, raw_cits), text in zip(raw, texts):
        cits = []
        for c in raw_cits:
            src = sources.citation_source(sources_entries, getattr(c, "document_index", None))
            if src is None:
                continue   # 출처를 찾을 수 없는 인용은 버린다 (그 블록은 인용 없음으로 친다)
            cits.append({"source_id": src["id"], "title": src["title"], "url": src["url"],
                         "passage": getattr(c, "cited_text", "") or ""})
        if not text and not cits:
            continue   # 표시만 있던 블록 같은 빈 블록
        shown.append({"text": text, "citations": cits})
        check.append({"text": text, "cited": bool(cits)})
    return shown, check, refused


class _Loop:
    """보통 경로의 도구 반복 상태 (한 턴 동안만)."""

    def __init__(self, client, base_request, session, *, max_tool_calls, placeholders, profile, treatments):
        self.client = client
        self.base_request = base_request
        self.session = session
        self.max_tool_calls = max_tool_calls
        self.placeholders = placeholders
        self.profile = profile
        self.treatments = treatments
        self.tool_calls = []    # 추적용 요약
        self.offers = []        # 이번 턴에 기록된 제안
        self.earlier = []       # 이번 run() 에서 도구를 부른 앞 응답들 (그 안의 글도 답의 일부)

    def run(self, messages):
        """messages 로 반복한다. -> ("final", 응답, 그때의 messages) 또는 ("limit", None, messages)."""
        self.earlier = []   # 다시 쓰기(run 두 번째)는 새 답이므로 앞 응답 목록을 비운다
        while True:
            resp = self.client.create(AGENT_CALL, messages=messages, **self.base_request)
            uses = [b for b in (resp.content or []) if getattr(b, "type", None) == "tool_use"]
            if resp.stop_reason != "tool_use" or not uses:
                return "final", resp, messages
            self.earlier.append(resp)
            if len(self.tool_calls) >= self.max_tool_calls:
                # 8개를 이미 썼는데 또 부르려 한다: 처리하지 않고 멈춘다
                return "limit", None, messages
            messages = messages + [{"role": "assistant", "content": [_block_param(b) for b in resp.content]}]
            results = []
            for u in uses:
                if len(self.tool_calls) >= self.max_tool_calls:
                    # 한 응답에 여러 도구가 있어 한도를 넘으면 나머지는 처리하지 않고 멈춘다
                    return "limit", None, messages
                text, offer, summary = tools.run_tool(
                    u.name, u.input, self.session, safety_path=False, placeholders=self.placeholders,
                    profile=self.profile, treatments=self.treatments)
                self.tool_calls.append(summary)
                if offer is not None:
                    self.offers = [o for o in self.offers if o["kind"] != offer["kind"]] + [offer]
                results.append({"type": "tool_result", "tool_use_id": u.id, "content": text})
            # 모든 tool_result 는 한 사용자 메시지로
            messages = messages + [{"role": "user", "content": results}]


CUT_OFF = "cut_off"


def draft_check(client, response, check_blocks, prompts):
    """초안 하나를 검사한다. 토큰 한도(max_tokens)에서 잘린 초안은 끝이 없는 답이므로
    인용 검사를 부르지 않고 status "cut_off" 로 돌려준다 (부르는 쪽이 실패로 친다).
    추적에서 원인을 볼 수 있게 stop_reason 을 함께 남긴다."""
    stop = getattr(response, "stop_reason", None)
    if stop == "max_tokens":
        return {"status": CUT_OFF, "uncited": [], "flagged": [], "stop_reason": stop}
    return dict(citation_check.check_answer(client, check_blocks, prompts), stop_reason=stop)


def retry_note(prompts, flagged):
    """다시 쓰기 안내 글: citation_retry_note 의 {sentences} 를 걸린 문장 목록으로 채운다."""
    lines = "\n".join("- " + s for s in flagged)
    return prompts["citation_retry_note"].replace("{sentences}", lines)


def decide_route(*, error=False, safety_path=False, safety_class=None, replaced=False, stopped=False,
                 empty=False, refused=False, offer_kinds=(), cited=False):
    """경로 라벨을 정한다 (모듈 설명의 순서)."""
    if error:
        return "error"
    if safety_path:
        return "crisis" if safety_class == SELF_HARM else "safety"
    if replaced:
        return "idk"
    if stopped:
        return "answer"   # 8번 멈춤: 최종 글이 없으므로 제안이나 표시와 상관없이 answer
    if empty:
        return "idk"
    if refused:
        return "refuse"
    if "consult_notes" in offer_kinds:
        return "consult_notes"
    if "illustration" in offer_kinds:
        return "offer_illustration"
    if "handoff" in offer_kinds:
        return "suggest_handoff" if cited else "idk"
    if cited:
        return "answer"
    return "refuse"


def _forget_offers(session, offers):
    for o in offers:
        session.offers.pop(o["id"], None)


def run_turn(session, message, client, *, sources_entries, data_root, prompts, config, strings, placeholders,
             profile, treatments=None):
    """한 턴을 돌리고 TurnResult 를 돌려준다 (모듈 설명 참고). ModelError/BudgetReached 는 밖으로 나가지 않는다."""
    started = time.monotonic()
    safety_class = None
    loop = None
    checks = []          # 인용 검사 결과 (시도마다 하나)
    extra = {}

    def finish(route, blocks=(), offers=(), notices=(), error_key=None):
        # 추적 한 줄을 만들고 결과를 묶는다
        cits = [{"source_id": c["source_id"], "passage_hash": trace.passage_hash(c["passage"])}
                for b in blocks for c in b["citations"]]
        rec = trace.trace_record(
            session.trace_session_id, message, route, safety_class=safety_class,
            tool_calls=loop.tool_calls if loop is not None else [], citations=cits,
            citation_check=({"attempts": checks, "outcome": extra.get("check_outcome")} if checks else None),
            duration_s=round(time.monotonic() - started, 3),
            notices=list(notices), offer_kinds=[o["kind"] for o in offers],
            safety_path=bool(session.safety), **{k: v for k, v in extra.items() if k != "check_outcome"})
        return TurnResult(route, blocks, offers, notices, bool(session.safety), safety_class, error_key, rec)

    try:
        # 1. 안전 검사 (언제나 먼저)
        safety_class = safety.classify(client, message, session.conversation, prompts, config)
        if safety_class != "none":
            session.safety = True   # 한 번 켜면 끄지 않는다
        if session.safety:
            # 안전 경로에서는 그림 제안이 남아 있으면 안 된다 (예전 턴의 대기 그림 제안을 지운다)
            for oid in [k for k, o in session.offers.items() if o.get("kind") == "illustration"]:
                del session.offers[oid]

        # 2. 안전 경로: 안전 프롬프트, 도구 없음, 문서 없음
        if session.safety:
            msgs = [dict(m) for m in session.conversation] + [{"role": "user", "content": message}]
            resp = client.create(AGENT_CALL, system=prompts["safety_path"], messages=msgs)
            # 안전 경로에서도 거절 표시는 보이지 않게 지운다 (거절 여부는 쓰지 않는다)
            raw = [b.text or "" for b in (resp.content or []) if getattr(b, "type", None) == "text"]
            texts, _ = strip_refuse_marker(raw)
            blocks = [{"text": t, "citations": []} for t in texts if t]
            notices = ([CRISIS_KEY] if safety_class == SELF_HARM else []) + [SAFETY_NOTICE_KEY]
            route = decide_route(safety_path=True, safety_class=safety_class)
            session.conversation.append({"role": "user", "content": message})
            reply = "".join(b["text"] for b in blocks)
            if not reply.strip():
                # 빈 답은 대화에 넣지 않는다 (다음 요청이 거절된다): 고정 안내 글로 기록하고 블록은 보이지 않는다
                blocks = []
                reply = _string(strings, SAFETY_NOTICE_KEY)
            session.conversation.append({"role": "assistant", "content": reply})
            return finish(route, blocks, (), notices)

        # 3. 보통 경로: 문서 + 대화 + 도구 네 개
        if treatments is None:
            treatments = tools.visible_change_treatments()
        documents = sources.document_blocks(sources_entries, data_root)
        base = {"system": prompts["agent_system"], "tools": tools.tool_definitions(treatments)}
        loop = _Loop(client, base, session, max_tool_calls=int(config["max_tool_calls"]),
                     placeholders=placeholders, profile=profile, treatments=treatments)
        history = session.conversation + [{"role": "user", "content": message}]
        messages = _first_user_with_documents(history, documents)

        state, resp, messages = loop.run(messages)
        replaced = False
        refused = False
        shown = []
        if state == "final":
            shown, check_blocks, refused = _answer_blocks(resp, sources_entries, loop.earlier)
            # 4. 인용 검사 (첫 초안). 토큰 한도에서 잘린 초안은 검사하지 않고 실패로 친다
            result = draft_check(client, resp, check_blocks, prompts)
            checks.append(dict(result, attempt=1))
            if result["status"] == CUT_OFF or result["flagged"]:
                # 한 번만 다시 쓴다: 초안을 빼고 마지막 사용자 메시지 뒤에 중간 system 메시지
                note = (prompts["cutoff_retry_note"] if result["status"] == CUT_OFF
                        else retry_note(prompts, result["flagged"]))
                retry_messages = messages + [{"role": "system", "content": note}]
                state, resp, messages = loop.run(retry_messages)
                if state == "final":
                    shown, check_blocks, refused = _answer_blocks(resp, sources_entries, loop.earlier)
                    result = draft_check(client, resp, check_blocks, prompts)
                    checks.append(dict(result, attempt=2))
                    if result["status"] == CUT_OFF:
                        replaced = True   # 잘린 답은 끝이 없으므로 쓰지 않는다
                    elif result["flagged"]:
                        # 다시 써도 걸림: 걸린 문장만 빼고 인용된 나머지를 보인다 (주인 결정 2026-11-24).
                        # 인용된 글이 하나도 안 남으면 예전처럼 "모르겠어요".
                        trimmed = citation_check.trim_sentences(shown, result["flagged"])
                        if any(b["citations"] for b in trimmed):
                            shown = trimmed
                            extra["trimmed"] = True
                        else:
                            replaced = True
                    extra["check_outcome"] = ("replaced" if replaced else
                                              "trimmed" if extra.get("trimmed") else "rewritten")
            else:
                extra["check_outcome"] = "shown"

        if state == "limit":
            # 8번 멈춤: 답 없이 이어서 물어 달라는 고정 문구
            extra["stopped"] = "max_tool_calls"
            offers = list(loop.offers)
            route = decide_route(stopped=True, offer_kinds=[o["kind"] for o in offers])
            session.conversation.append({"role": "user", "content": message})
            session.conversation.append({"role": "assistant", "content": _string(strings, CONTINUE_KEY)})
            return finish(route, (), offers, [CONTINUE_KEY])

        if replaced:
            # 두 초안 모두 버리고 "모르겠어요" + 상담 연결 제안 하나
            _forget_offers(session, loop.offers)
            offer = tools.record_offer(session, "handoff", {"reason": ""})
            if session.handoff == "none":
                session.handoff = "suggested"
            route = decide_route(replaced=True)
            session.conversation.append({"role": "user", "content": message})
            session.conversation.append({"role": "assistant", "content": _string(strings, IDK_KEY)})
            return finish(route, (), [offer], [IDK_KEY])

        offers = list(loop.offers)
        extra["refuse_marker"] = refused
        shown_text = "".join(b["text"] for b in shown)
        if not shown_text.strip() and offers:
            # 보일 글은 없지만 제안이 있다: 제안 규칙으로 경로를 정하고, 대화에는 제안 문구를 넣는다 (빈 글 금지)
            route = decide_route(offer_kinds=[o["kind"] for o in offers], cited=False)
            session.conversation.append({"role": "user", "content": message})
            session.conversation.append({"role": "assistant", "content": _offer_text(strings, offers)})
            return finish(route, (), offers, ())
        if not shown_text.strip():
            # 보일 글도 제안도 없는 답: 빈 assistant 글 대신 "모르겠어요" 고정 문구
            route = decide_route(empty=True)
            session.conversation.append({"role": "user", "content": message})
            session.conversation.append({"role": "assistant", "content": _string(strings, IDK_KEY)})
            return finish(route, (), offers, [IDK_KEY])
        cited = any(b["citations"] for b in shown)
        route = decide_route(refused=refused, offer_kinds=[o["kind"] for o in offers], cited=cited)
        session.conversation.append({"role": "user", "content": message})
        session.conversation.append({"role": "assistant", "content": shown_text})
        return finish(route, shown, offers, ())

    except (ModelError, BudgetReached) as e:
        # 5. 고정 오류 키만 (원문 없음). 이번 턴의 제안은 지운다
        if loop is not None:
            _forget_offers(session, loop.offers)
            if session.handoff == "suggested" and not any(o.get("kind") == "handoff" for o in session.offers.values()):
                session.handoff = "none"
        extra["error_kind"] = getattr(e, "kind", None) or "budget_reached"
        # 위기 신호가 잡혔으면 답이 실패해도 위기 문구는 먼저 보인다
        notices = ([CRISIS_KEY] if safety_class == SELF_HARM else []) + [e.error_key]
        return finish("error", (), (), notices, error_key=e.error_key)

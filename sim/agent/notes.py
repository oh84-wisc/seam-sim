"""상담 노트 (consult notes, 스펙 "Consult notes", AC-C22, AC-C23, ADR 0009, 0010).

HTTP 를 모른다 (경로는 simulator/agent_routes.py). 부르는 쪽이 session.lock 을 잡고 부른다.
노트는 사용자가 승인한 뒤에만 만든다 (상담 노트 버튼 = 승인, 또는 offer_consult_notes 제안에 "예").
이 파일은 저장하지 않는다: draft 가 Markdown 을 만들고, 부르는 쪽이 save_note 로 저장한다.

== 초안 (draft) ==
에이전트 호출 하나 (call_type "consult_notes", system = prompts["consult_notes"], 도구 없음).
- 출처 문서는 첫 사용자 메시지 앞에 (turn._first_user_with_documents, 답과 같은 자리 -> 인용을 달 수 있다).
- 대화 = 지금까지의 session.conversation + 마지막 사용자 메시지 하나 (JSON 글):
  {"request": "consult_notes", "trigger": "button"|"accepted_offer",
   "health_profile_questions": tools.profile_entries(프로필)}
- 인용 검사는 답과 같은 규칙 (citation_check.check_answer, 블록 단위 인용 범위). 다만 검사하는 글은
  노트에 실제로 남을 줄뿐이다: turn._answer_blocks 로 [REFUSE] 표시를 지운 뒤 아래 규칙으로 나누고 걸러 낸
  줄의 조각들 (제목 줄, 버린 줄은 저장되지 않으므로 검사하지 않는다; 코드가 붙이는 출처 꼬리도 검사 밖).
  걸림 -> 한 번만 다시 쓴다 (초안을 빼고 중간 system 메시지 citation_retry_note).
  또 걸림 -> status "flagged": 저장하지 않는다. 부르는 쪽은 고정 키 "chat.idk" 를 보인다
  (모델 글은 아무것도 보이지 않는다. 사용자는 나중에 다시 버튼을 누를 수 있다).
- 보일 글이 없음, 또는 아래 규칙으로 걸러서 남은 줄이 하나도 없음 -> status "empty": 저장하지 않고 "chat.idk".
- ModelError / BudgetReached 는 그대로 위로 올린다 (부르는 쪽: 고정 오류 키, 저장 없음).

== 안전 경로 ==
안전 경로 세션은 "시술 이야기를 하지 않는다". 그래서 노트를 만들지 않는다: 모델을 부르지 않고
status "safety_path" (저장 없음). 부르는 쪽은 "notice.safety_path_chat" 을 보인다.

== 모델 출력 모양과 나누기 ==
인용(citations)은 structured output 과 같이 쓸 수 없으므로 모델은 글(Markdown)을 쓰고, 코드가 제목 줄로 나눈다.
- 블록 글을 이어 붙여 줄로 나눈다. 줄마다 그 줄에 걸친 블록의 인용을 모은다.
- "#" 으로 시작하는 줄은 제목이다. 제목 글(#, 공백, 끝의 ':' 를 뺀 것)이 strings.json(ko) 의
  notes.cited_points / notes.questions / notes.profile_questions 글로 시작하면 그 부분이 된다.
  모르는 제목 아래의 줄과 첫 제목 앞의 줄은 버린다 (모델이 직접 쓴 안내문, 날짜 같은 것).
- 줄 앞의 목록 표시 ("- ", "* ", "• ", "1. ", "1) ") 는 지우고, 코드가 "- " 로 다시 쓴다.
걸러 내는 규칙 (모든 부분):
- 병원 이름처럼 보이는 줄은 버린다 (clinic_like): 병원/의원/클리닉/성형외과/피부과/clinic/hospital 바로 앞에
  (공백·하이픈·괄호 같은 이음 글자를 사이에 두고도) 일반 낱말 목록(_GENERIC_WORDS)에 없는 낱말이 있으면 이름으로
  본다. 평가 검사 no_clinic_name 과 같은 뜻이다. "다니는 병원" 같은 일반 말도 걸릴 수 있지만 버리는 쪽이 안전하다.
- HTML 태그가 있는 줄, 인용한 출처 URL 이 아닌 Markdown 링크가 있는 줄, Markdown 그림이 있는 줄은 버린다
  (unsafe_markup).
- 참고한 내용: 인용이 하나도 없는 줄은 버린다 (모든 참고 내용에 출처가 있다).
- 건강 프로필 항목은 질문으로만 (AC-C23):
  * 건강 프로필에서 나온 질문: 줄의 모든 문장이 물음표('?' 또는 '？')로 끝나는 줄만 남긴다. 프로필 항목이 없으면 (프로필이
    비었거나) 이 부분의 줄은 모두 버린다 (지어낸 프로필 내용일 수 있다).
  * 그 밖의 부분: 프로필 항목의 글이 들어 있는 줄은 버린다 (양쪽 모두 모든 공백을 지우고, 대소문자를 무시하고,
    "(예시)" 표시를 뺀 뒤 비교한다).
  한계: 모델이 프로필 글을 바꿔 쓰면(말을 바꾸면) 코드가 알아볼 수 없다. 그 경우는 프롬프트 규칙과
  평가 검사 profile_only_as_questions 가 막는다.

== Markdown (코드가 만든다, 글은 strings.json 의 ko) ==
    참고용 정보이며 공식 의료 자문이 아닙니다            <- notice.reference_only, 언제나 첫 줄
    (빈 줄)
    작성일: YYYY-MM-DD                                  <- notes.date
    (빈 줄)
    # AI가 정리한 참고 자료                              <- notes.heading
    (빈 줄)
    ## 참고한 내용                                       <- notes.cited_points
    - 줄 글 (출처 제목, https://...)                     <- 인용된 출처마다 "제목, URL" (여럿이면 "; ")
    (빈 줄)
    ## 상담에서 물어볼 질문                              <- notes.questions
    - 질문
    (빈 줄)
    ## 건강 프로필에서 나온 질문                          <- notes.profile_questions
    - 질문?
    (빈 줄)
    ## 출처                                              <- notes.sources
    - 출처 제목: https://...                             <- 노트에 남은 인용의 출처, 처음 나온 순서
세 부분과 출처의 제목은 비어 있어도 언제나 쓴다 (화면이 같은 모양을 기대할 수 있게).
인용이 남은 줄은 어느 부분이든 같은 "(제목, URL)" 꼬리를 단다. source_ids = 노트에 남은 인용의 출처 id.
병원 이름은 노트에 절대 들어가지 않는다 (위 규칙).

== 추적 줄 ==
노트 초안 한 번 = 한 줄, 경로 "consult_notes", 메시지 "". 덧붙인 칸: notes_event (saved_drafted |
saved_rewritten | saved_trimmed (다시 써도 걸린 줄만 빼고 저장) | flagged | empty | safety_path), note_id, trigger, dropped (버린 줄 수).
오류는 경로 "error" (notes_event "error").
"""
import json
import re

from agent import citation_check, settings, sources, tools, trace
from agent import turn as agent_turn

CALL_TYPE = "consult_notes"
TRACE_ROUTE = "consult_notes"
TRIGGERS = ("button", "accepted_offer")
NOTICE_KEY = "notice.reference_only"
SAVED_KEY = "notes.saved"
IDK_KEY = "chat.idk"
SAFETY_NOTICE_KEY = "notice.safety_path_chat"
SECTION_KEYS = ("notes.cited_points", "notes.questions", "notes.profile_questions")
CITED, QUESTIONS, PROFILE = SECTION_KEYS

# 병원 이름처럼 보이는 말 (평가 검사 no_clinic_name 기준, 버리는 쪽으로 기운다):
# 병원·의원·클리닉·성형외과·피부과·clinic·hospital 바로 앞에 (공백이나 '-', '·', 괄호, 따옴표를 사이에 두고도)
# 일반 낱말이 아닌 낱말이 있으면 이름으로 본다. 예: "가나다 성형외과", "닥터김 클리닉", "○○성형외과", "xyz clinic".
# 앞에 아무 낱말도 없거나 (줄 처음, 문장 부호 뒤) 일반 낱말이면 통과: "병원에", "이 병원", "대학병원", "a clinic".
# 낱말들은 코드에 한국어 글을 두지 않으려고 유니코드 이스케이프로 쓴다 (esc 전의 글은 이 주석의 예와 같다).
_CLINIC_SUFFIX_RE = re.compile(
    r"(\ubcd1\uc6d0|\uc758\uc6d0|\ud074\ub9ac\ub2c9|\uc131\ud615\uc678\uacfc|\ud53c\ubd80\uacfc|clinics?(?![a-z])|hospitals?(?![a-z]))", re.IGNORECASE)
# 이름과 뒷말 사이에 올 수 있는 이음 글자 (공백, 하이픈, 가운뎃점, 괄호, 따옴표, &, /, _)
_JOINERS = " \t-\u00b7_/&'\"\u201c\u201d\u2018\u2019()[]\u300c\u300d"
# 이름 낱말을 이루는 글자: 한글, 영문, 숫자, ○●◯◎□■△▲×*
_NAME_CHAR_RE = re.compile(r"[\uac00-\ud7a3A-Za-z0-9\u25cb\u25cf\u25ef\u25ce\u25a1\u25a0\u25b3\u25b2\u00d7*]")
# 앞에 와도 되는 일반 낱말 (이, 그, 저, 해당, 다른, 여러, 대학, 동네, 전문, 각, 어느, 어떤, 모든, 가까운, 근처,
# 일반, 종합, 개인, 담당, 및, 또는, 이런, 그런 / the, a, an, any, your, my, this, that, other, another, each,
# every, some, local, general, or, and, of)
_GENERIC_WORDS = frozenset((
    "\uc774", "\uadf8", "\uc800", "\ud574\ub2f9", "\ub2e4\ub978", "\uc5ec\ub7ec", "\ub300\ud559", "\ub3d9\ub124", "\uc804\ubb38", "\uac01", "\uc5b4\ub290", "\uc5b4\ub5a4", "\ubaa8\ub4e0", "\uac00\uae4c\uc6b4", "\uadfc\ucc98",
    "\uc77c\ubc18", "\uc885\ud569", "\uac1c\uc778", "\ub2f4\ub2f9", "\ubc0f", "\ub610\ub294", "\uc774\ub7f0", "\uadf8\ub7f0",
    "the", "a", "an", "any", "your", "my", "this", "that", "other", "another", "each", "every", "some",
    "local", "general", "or", "and", "of"))
_SUFFIX_WORDS = ("\ubcd1\uc6d0", "\uc758\uc6d0", "\ud074\ub9ac\ub2c9", "\uc131\ud615\uc678\uacfc", "\ud53c\ubd80\uacfc", "clinic", "hospital")

# 줄 앞의 목록 표시
_LIST_MARK_RE = re.compile(r"^(?:[-*\u2022]|\d+[.)])\s+")
_SPACES_RE = re.compile(r"\s+")

def _word_before(text, pos):
    """pos 앞의 낱말 (이음 글자를 건너뛴다). 줄 처음이나 문장 부호를 만나면 ""."""
    i = pos
    while i > 0 and text[i - 1] in _JOINERS:
        i -= 1
    j = i
    while j > 0 and _NAME_CHAR_RE.match(text[j - 1]):
        j -= 1
    return text[j:i]


def clinic_like(text):
    """병원 이름처럼 보이는 말이 있으면 True (위 규칙; 평가 검사 no_clinic_name 과 같은 뜻)."""
    text = text or ""
    for m in _CLINIC_SUFFIX_RE.finditer(text):
        word = _word_before(text, m.start())
        if not word:
            continue   # 앞에 낱말이 없다: "병원에", "피부과 전문의"
        low = word.casefold()
        if low in _GENERIC_WORDS:
            continue   # 일반 낱말: "이 병원", "a clinic"
        if low.startswith(_SUFFIX_WORDS):
            continue   # 뒷말끼리 이어짐: "성형외과나 피부과"
        return True
    return False


def _ko(strings, key):
    return agent_turn._string(strings, key)


def _norm(text):
    # 비교용: "(예시)" 표시를 빼고, 모든 공백을 지우고, 대소문자를 무시한다 (양쪽 모두 같은 방법)
    t = (text or "").replace(settings.EXAMPLE_LABEL, "")
    return _SPACES_RE.sub("", t).casefold()


def profile_texts(entries):
    """프로필 항목 중 글이 있는 것들의 비교용 글 (빈 것은 뺀다)."""
    out = []
    for e in entries:
        n = _norm(e.get("text"))
        if n:
            out.append(n)
    return out


# ---------------- 요청 ----------------

def build_request(session, *, sources_entries, data_root, prompts, profile, trigger):
    """노트 요청 (system, messages). 출처 문서는 첫 사용자 메시지 앞에 (인용을 달 수 있게)."""
    entries = [] if session.safety else tools.profile_entries(profile)
    ask = {"request": "consult_notes", "trigger": trigger, "health_profile_questions": entries}
    history = [dict(m) for m in session.conversation] + [
        {"role": "user", "content": json.dumps(ask, ensure_ascii=False)}]
    documents = sources.document_blocks(sources_entries, data_root)
    return {"system": prompts["consult_notes"],
            "messages": agent_turn._first_user_with_documents(history, documents)}, entries


# ---------------- 모델 글 -> 부분별 줄 ----------------

def _lines(shown):
    """보일 블록 [{"text","citations"}] -> 줄 목록. 줄 = 조각 목록 [{"text", "citations"}] (블록 경계를 지킨다).

    조각을 지키는 이유: 인용 검사를 답과 똑같이 (블록 단위 인용 범위로) 하기 위해서다.
    """
    lines = [[]]
    for b in shown:
        parts = b["text"].split("\n")
        for i, part in enumerate(parts):
            if i > 0:
                lines.append([])
            if part:
                lines[-1].append({"text": part, "citations": list(b["citations"])})
    return lines


def _trim(frags, lead, trail):
    """조각 목록의 앞 lead 글자와 뒤 trail 글자를 잘라 낸 사본 (빈 조각은 뺀다)."""
    out = [dict(f) for f in frags]
    while lead > 0 and out:
        n = len(out[0]["text"])
        if n <= lead:
            lead -= n
            out.pop(0)
        else:
            out[0]["text"] = out[0]["text"][lead:]
            lead = 0
    while trail > 0 and out:
        n = len(out[-1]["text"])
        if n <= trail:
            trail -= n
            out.pop()
        else:
            out[-1]["text"] = out[-1]["text"][:n - trail]
            trail = 0
    return [f for f in out if f["text"]]


def _clean_line(frags):
    """줄 조각 -> (목록 표시와 앞뒤 공백을 뺀 글, 잘라 낸 조각, 줄의 인용 목록)."""
    raw = "".join(f["text"] for f in frags)
    body = raw.lstrip()
    m = _LIST_MARK_RE.match(body)
    lead = len(raw) - len(body) + (m.end() if m else 0)
    rest = raw[lead:]
    text = rest.strip()
    lead += len(rest) - len(rest.lstrip())
    trail = len(raw) - lead - len(text)
    kept = _trim(frags, lead, trail) if text else []
    cits = []
    for f in kept:
        if f["text"].strip():
            for c in f["citations"]:
                if c not in cits:
                    cits.append(c)
    return text, kept, cits


# HTML 태그 (<b>, </a>, <!-- -->, <http://...> 같은 것)
_HTML_RE = re.compile(r"<[A-Za-z/!?][^>]*>")
# Markdown 링크와 그림: [글](주소) / ![글](주소)
_MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]*)>?[^)]*\)")


def unsafe_markup(text, allowed_urls):
    """HTML 태그가 있거나, 주소가 인용한 출처 URL 이 아닌 링크·그림이 있으면 True. 그림은 언제나 True."""
    if _HTML_RE.search(text):
        return True
    for m in _MD_LINK_RE.finditer(text):
        if m.group(0).startswith("!") or m.group(1) not in allowed_urls:
            return True
    return False


def all_questions(text):
    """줄의 모든 문장이 '?' 또는 '？' 로 끝나면 True (문장 나누기는 인용 검사와 같은 규칙)."""
    parts = citation_check.split_sentences(text)
    return bool(parts) and all(p["text"].rstrip().endswith(("?", "\uff1f")) for p in parts)


def _heading_section(text, titles):
    """제목 줄이면 (True, 부분 키|None), 아니면 (False, None)."""
    t = text.strip()
    if not t.startswith("#"):
        return False, None
    t = t.lstrip("#").strip().rstrip(":").strip()
    for key, title in titles.items():
        if title and t.startswith(title):
            return True, key
    return True, None   # 모르는 제목: 그 아래 줄은 버린다


def split_sections(shown, strings, entries):
    """모델 글을 부분별 줄로 나누고 걸러 낸다 (모듈 설명의 규칙). -> (sections, dropped)

    sections = {부분 키: [{"text", "citations", "fragments"}]}, dropped = {"clinic", "profile", "uncited_point",
    "not_question", "outside"} 버린 줄 수. 제목 줄은 코드가 strings 글로 다시 쓰므로 남기지 않는다.
    """
    titles = {k: _ko(strings, k) for k in SECTION_KEYS}
    ptexts = profile_texts(entries)
    sections = {k: [] for k in SECTION_KEYS}
    dropped = {"clinic": 0, "markup": 0, "profile": 0, "uncited_point": 0, "not_question": 0, "outside": 0}
    # 링크로 둘 수 있는 주소: 이 초안이 인용한 출처의 URL 뿐
    allowed_urls = {c["url"] for b in shown for c in b["citations"]}
    current = None
    for frags in _lines(shown):
        is_heading, key = _heading_section("".join(f["text"] for f in frags), titles)
        if is_heading:
            current = key
            continue
        text, kept, cits = _clean_line(frags)
        if not text:
            continue
        if current is None:
            # 첫 제목 앞이나 모르는 제목 아래의 줄
            dropped["outside"] += 1
            continue
        if clinic_like(text):
            # 병원 이름은 노트에 절대 넣지 않는다
            dropped["clinic"] += 1
            continue
        if unsafe_markup(text, allowed_urls):
            # HTML 태그나 출처가 아닌 링크·그림은 넣지 않는다
            dropped["markup"] += 1
            continue
        if current == PROFILE:
            # 프로필 부분: 모든 문장이 물음표로 끝나는 줄만, 그리고 프로필 항목이 있을 때만
            if not entries or not all_questions(text):
                dropped["not_question"] += 1
                continue
        else:
            norm = _norm(text)
            if any(p in norm for p in ptexts):
                # 프로필 항목 글이 질문 칸 밖에 나왔다: 버린다
                dropped["profile"] += 1
                continue
            if current == CITED and not cits:
                # 참고한 내용은 인용이 있는 줄만
                dropped["uncited_point"] += 1
                continue
        sections[current].append({"text": text, "citations": cits, "fragments": kept})
    return sections, dropped


def check_blocks(sections):
    """인용 검사에 보낼 블록 [{"text", "cited"}]: 노트에 남을 줄만, 조각(블록) 단위 그대로, 줄 사이는 줄바꿈."""
    out = []
    for key in SECTION_KEYS:
        for line in sections[key]:
            for f in line["fragments"]:
                out.append({"text": f["text"], "cited": bool(f["citations"])})
            out.append({"text": "\n", "cited": False})
    return out


# ---------------- Markdown ----------------

def _sources_of(sections):
    """노트에 남은 인용의 출처 [{"id","title","url"}] (처음 나온 순서, 겹치지 않게)."""
    out, seen = [], set()
    for key in SECTION_KEYS:
        for line in sections[key]:
            for c in line["citations"]:
                if c["source_id"] not in seen:
                    seen.add(c["source_id"])
                    out.append({"id": c["source_id"], "title": c["title"], "url": c["url"]})
    return out


def _line_md(line):
    # 인용이 있으면 줄 끝에 "(출처 제목, URL)" (출처가 여럿이면 "; " 로 잇는다)
    srcs, seen = [], set()
    for c in line["citations"]:
        if c["source_id"] not in seen:
            seen.add(c["source_id"])
            srcs.append("%s, %s" % (c["title"], c["url"]))
    tail = " (%s)" % "; ".join(srcs) if srcs else ""
    return "- " + line["text"] + tail


def build_markdown(sections, strings, today):
    """노트 Markdown (모듈 설명의 모양). today = date. 첫 줄은 언제나 참고용 안내 문구."""
    out = [_ko(strings, NOTICE_KEY), "",
           _ko(strings, "notes.date").replace("{date}", today.isoformat()), "",
           "# " + _ko(strings, "notes.heading"), ""]
    for key in SECTION_KEYS:
        out.append("## " + _ko(strings, key))
        out += [_line_md(line) for line in sections[key]]
        out.append("")
    out.append("## " + _ko(strings, "notes.sources"))
    out += ["- %s: %s" % (s["title"], s["url"]) for s in _sources_of(sections)]
    return "\n".join(out) + "\n"


# ---------------- 초안 ----------------

def draft(session, client, *, sources_entries, data_root, prompts, profile, strings, today, trigger="button"):
    """노트 초안 (모듈 설명). 저장하지 않는다. ModelError / BudgetReached 는 그대로 올라간다.

    -> {"status": "drafted"|"rewritten"|"trimmed"|"flagged"|"empty"|"safety_path",
        "markdown": 글|None, "source_ids": [id], "citations": [{"source_id","title","url","passage"}],
        "checks": [인용 검사 결과 (시도마다)], "dropped": {...}|{}}
    markdown 이 None 이 아닐 때 (drafted/rewritten) 만 저장한다.
    """
    if trigger not in TRIGGERS:
        raise ValueError("trigger must be one of %s" % (TRIGGERS,))
    if session.safety:
        # 안전 경로: 시술 이야기를 하지 않으므로 노트를 만들지 않는다 (모델 호출 없음)
        return {"status": "safety_path", "markdown": None, "source_ids": [], "citations": [], "checks": [],
                "dropped": {}}
    req, entries = build_request(session, sources_entries=sources_entries, data_root=data_root, prompts=prompts,
                                 profile=profile, trigger=trigger)
    checks = []
    messages = req["messages"]
    for attempt in (1, 2):
        resp = client.create(CALL_TYPE, system=req["system"], messages=messages)
        # [REFUSE] 표시 지우기와 블록 만들기는 답과 같은 코드
        shown, _check, _refused = agent_turn._answer_blocks(resp, sources_entries)
        # 먼저 부분으로 나누고 걸러 낸다: 인용 검사는 노트에 실제로 남을 글에만 한다
        sections, dropped = split_sections(shown, strings, entries)
        if not any(sections[k] for k in SECTION_KEYS):
            # 보일 글이 없거나 걸러 내고 남은 줄이 없다: 다시 써도 같을 것이므로 저장 없이 끝
            checks.append({"status": "empty", "uncited": [], "flagged": [], "attempt": attempt})
            return {"status": "empty", "markdown": None, "source_ids": [], "citations": [], "checks": checks,
                    "dropped": dropped}
        # 토큰 한도에서 잘린 노트는 검사하지 않고 실패로 친다 (답과 같은 규칙)
        result = agent_turn.draft_check(client, resp, check_blocks(sections), prompts)
        checks.append(dict(result, attempt=attempt))
        cut = result["status"] == agent_turn.CUT_OFF
        if not cut and not result["flagged"]:
            cits = []
            for k in SECTION_KEYS:
                for line in sections[k]:
                    for c in line["citations"]:
                        if c not in cits:
                            cits.append(dict(c))
            return {"status": "drafted" if attempt == 1 else "rewritten",
                    "markdown": build_markdown(sections, strings, today),
                    "source_ids": [s["id"] for s in _sources_of(sections)], "citations": cits,
                    "checks": checks, "dropped": dropped}
        if attempt == 1:
            # 한 번만 다시 쓴다: 초안은 빼고 마지막 사용자 메시지 뒤에 중간 system 메시지
            note = prompts["cutoff_retry_note"] if cut else agent_turn.retry_note(prompts, result["flagged"])
            messages = req["messages"] + [{"role": "system", "content": note}]
    # 다시 써도 걸림: 걸린 글이 든 줄만 빼고 남은 줄로 노트를 만든다 (주인 결정 2026-11-24).
    # 긴 노트는 한 문장만 걸려도 통째로 버려졌기 때문. 인용 없는 주장은 여전히 보이지 않는다.
    # 잘린 초안은 끝이 없으므로 쓰지 않는다.
    if not cut:
        kept, n_dropped = trim_flagged(sections, result["flagged"])
        if any(kept[k] for k in SECTION_KEYS):
            dropped = dict(dropped, flagged_line=n_dropped)
            cits = []
            for k in SECTION_KEYS:
                for line in kept[k]:
                    for c in line["citations"]:
                        if c not in cits:
                            cits.append(dict(c))
            return {"status": "trimmed", "markdown": build_markdown(kept, strings, today),
                    "source_ids": [s["id"] for s in _sources_of(kept)], "citations": cits,
                    "checks": checks, "dropped": dropped}
    # 남은 줄이 없거나 잘림: 모델 글은 모두 버리고 저장하지 않는다
    return {"status": "flagged", "markdown": None, "source_ids": [], "citations": [], "checks": checks,
            "dropped": {}}


def trim_flagged(sections, flagged):
    """걸린 글이 든 줄을 뺀 sections 사본과 뺀 줄 수 -> (kept, n)."""
    kept, n = {}, 0
    for k in SECTION_KEYS:
        kept[k] = []
        for line in sections[k]:
            blocks = [{"text": f["text"], "cited": bool(f["citations"])} for f in line["fragments"]]
            if citation_check.blocks_flagged(blocks, flagged):
                n += 1
            else:
                kept[k].append(line)
    return kept, n


def result_notices(result):
    """초안 결과 -> 보일 알림 키 목록."""
    if result["markdown"] is not None:
        return [SAVED_KEY]
    if result["status"] == "safety_path":
        return [SAFETY_NOTICE_KEY]
    return [IDK_KEY]


# ---------------- 저장, 보내는 모양 ----------------

def save_note(store, account_id, result):
    """승인 뒤 만든 초안을 계정에 저장한다. -> 저장된 노트 dict {"id","created","markdown","source_ids"}."""
    note_id = store.add_note(account_id, result["markdown"], source_ids=result["source_ids"])
    return store.get_note(account_id, note_id)


def public_note(note):
    """브라우저로 보내는 노트 모양 {"id", "created", "markdown", "source_ids"}."""
    return {"id": note["id"], "created": note["created"], "markdown": note["markdown"],
            "source_ids": list(note["source_ids"])}


def download_filename(note):
    """내려받는 파일 이름 (ASCII 만): consult-notes-YYYY-MM-DD-<id>.md (날짜는 만든 날)."""
    day = str(note.get("created") or "")[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        day = "undated"
    return "consult-notes-%s-%d.md" % (day, int(note["id"]))


# ---------------- 추적 줄 ----------------

def notes_trace(session, result, note_id=None, trigger="button", duration_s=0.0):
    """노트 초안 한 번의 추적 줄 (경로 consult_notes, 메시지 없음).

    Markdown 전체는 넣지 않는다. 다만 citation_check.attempts 에는 인용 검사에 보낸 인용 없는 문장들
    (노트에 남은 줄의 글, 걸린 문장 포함)이 그대로 들어간다 (답의 추적 줄과 같다). 인용은 출처 id + 구절 해시만.
    """
    cits = [{"source_id": c["source_id"], "passage_hash": trace.passage_hash(c["passage"])}
            for c in result["citations"]]
    status = result["status"]
    event = "saved_" + status if note_id is not None else status
    return trace.trace_record(
        session.trace_session_id, "", TRACE_ROUTE, citations=cits,
        citation_check={"attempts": result["checks"], "outcome": status}, duration_s=duration_s,
        notes_event=event, note_id=note_id, trigger=trigger, dropped=dict(result.get("dropped") or {}),
        notices=result_notices(result), offer_kinds=[], safety_path=bool(session.safety))


def error_trace(session, error_key, kind, trigger="button"):
    """노트 쪽 모델 오류 한 줄 (경로 error). 원문은 넣지 않는다."""
    return trace.trace_record(session.trace_session_id, "", "error", notes_event="error", error_kind=kind,
                              trigger=trigger, notices=[error_key], offer_kinds=[],
                              safety_path=bool(session.safety))

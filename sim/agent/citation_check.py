"""인용 검사 (citation check, ADR 0009): 답 안의 인용 없는 문장만 모아 의학적 주장인지 묻는다.

== 문장 나누기 규칙 (split_sentences) ==
답의 텍스트 블록들을 순서대로 이어 붙인 전체 글을 나눈다.
- 문장 끝: '.', '?', '!', '。', '…' 가 하나 이상 이어진 뒤 (닫는 따옴표·괄호 ' " ’ ” ) ] 」 』 가 붙어도 된다)
  바로 다음이 공백이거나 글의 끝일 때. 한국어 "~요." "~다." 도 '.' 로 끝나므로 같은 규칙에 들어간다.
  "1.5" 나 "v2.0" 처럼 점 뒤에 공백이 없으면 끝이 아니다.
- 줄바꿈('\n')은 언제나 문장 끝이다 (목록 줄, 문장 부호 없는 줄).
- 앞뒤 공백을 뺀다. 글자(한글·영문·숫자)가 하나도 없는 조각("-", "•")은 문장으로 치지 않는다.
각 문장은 전체 글 안의 위치 [start, end) 를 가진다 (공백을 뺀 뒤의 위치).

== "인용된 문장"의 정의 ==
API 는 인용이 달린 부분을 따로 텍스트 블록으로 나눠 준다 (블록의 citations 가 비어 있지 않음).
유효한 인용(출처를 찾을 수 있는 인용)이 하나 이상 달린 블록의 위치에서 앞뒤 공백을 뺀 범위를 "인용 범위"라 한다.
검사에 보내는 것 (uncited_sentences):
- 인용 범위와 하나도 겹치지 않는 문장은 문장 전체를 보낸다.
- 인용 범위와 겹치는 문장은 인용 범위가 덮지 않는 조각들을 따로 본다: 글자(한글·영문·숫자)가 하나라도 있는
  조각은 각각 한 항목으로 보낸다 (예: 인용 없는 "영구적이다" + 인용된 ". 필러는 A다." -> "영구적이다").
  인용이 문장 전체를 덮으면 (남은 조각이 공백·부호뿐이면) 그 문장은 보내지 않는다.
블록 경계 규칙: 인용 있음/없음이 바뀌는 블록 경계에서, 왼쪽 글(뒤 공백 제외)이 문장 끝 부호(닫는 따옴표·괄호
포함)로 끝나면 공백이 없어도 그 경계를 문장 끝으로 본다. 그래서 "인용된 문장.인용 없는 문장." 처럼 붙어 있어도
인용 없는 문장이 인용된 문장에 섞여 검사를 건너뛰지 않는다 (두 순서 모두).

== 호출 (call_type "citation_check", effort low 는 ModelClient 가 설정에서 채운다) ==
인용 없는 문장이 하나도 없으면 부르지 않는다. 항목이 BATCH_SIZE(10)개보다 많으면 10개씩 나눠 여러 번 부른다.
    system   = prompts["citation_check"]
    messages = [{"role": "user", "content": JSON 글 {"sentences": [{"index": i, "text": 문장}]}}]  (인용 없는 문장만)
               조각이면 그 항목에 "sentence": 조각이 든 문장 전체 (인용된 부분은 【 】 로 감쌈) 를 더한다
    output_config.format = {"results": [{"index": int, "medical_claim": bool}]} 엄격한 스키마
응답에서 빠진 문장, 읽을 수 없는 응답은 의학적 주장으로 친다 (모르면 보이지 않게 한다).
ModelError / BudgetReached 는 그대로 위로 올라간다.
"""
import json

CALL_TYPE = "citation_check"
BATCH_SIZE = 10   # 한 번의 검사 호출에 보내는 최대 항목 수

_ENDERS = ".?!。…"
_CLOSERS = "'\"’”)]」』"


def _has_word(s):
    return any(ch.isalnum() for ch in s)


def _strip_span(text, start, end):
    # [start, end) 에서 앞뒤 공백을 뺀 범위
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def split_sentences(text, breaks=()):
    """글 -> [{"text", "start", "end"}] (모듈 설명의 규칙). breaks = 꼭 끊을 위치들 (블록 경계)."""
    breaks = set(breaks)
    out = []
    n = len(text)
    i = 0
    seg_start = 0

    def close(seg_end):
        s, e = _strip_span(text, seg_start, seg_end)
        if s < e and _has_word(text[s:e]):
            out.append({"text": text[s:e], "start": s, "end": e})

    while i < n:
        if i in breaks and i > seg_start:
            # 블록 경계: 여기서 문장을 끊는다
            close(i)
            seg_start = i
        ch = text[i]
        if ch == "\n":
            close(i)
            i += 1
            seg_start = i
            continue
        if ch in _ENDERS:
            j = i
            while j < n and text[j] in _ENDERS:
                j += 1
            while j < n and text[j] in _CLOSERS and j not in breaks:
                j += 1
            # 끝 부호 다음이 공백이거나 글의 끝이면 문장이 끝난다
            if j >= n or text[j].isspace():
                close(j)
                seg_start = j
                i = j
                continue
            i = j
            continue
        i += 1
    close(n)
    return out


def _ends_sentence(text):
    # 뒤 공백을 뺀 글이 문장 끝 부호(닫는 따옴표·괄호 허용)로 끝나는지
    t = text.rstrip()
    while t and t[-1] in _CLOSERS:
        t = t[:-1]
    return bool(t) and t[-1] in _ENDERS


def join_blocks(blocks):
    """답 블록 [{"text", "cited": bool}] -> (전체 글, 인용 범위 목록 [(a, b)], 끊을 경계 위치 목록)."""
    parts = []
    spans = []
    breaks = []
    pos = 0
    prev_cited = None
    for b in blocks:
        t = b.get("text") or ""
        cited = bool(b.get("cited"))
        # 인용 상태가 바뀌는 경계이고 왼쪽이 문장 끝 부호로 끝나면 끊는다
        if prev_cited is not None and cited != prev_cited and _ends_sentence("".join(parts)):
            breaks.append(pos)
        if cited:
            a, e = _strip_span(t, 0, len(t))
            if a < e:
                spans.append((pos + a, pos + e))
        parts.append(t)
        pos += len(t)
        prev_cited = cited
    return "".join(parts), spans, breaks


def _uncited_with_spans(blocks):
    """uncited_items 와 같지만 각 항목에 그 문장의 위치 (start, end) 를 붙인다 -> [(item, start, end)]."""
    text, spans, breaks = join_blocks(blocks)
    out = []
    for s in split_sentences(text, breaks):
        cover = sorted((max(a, s["start"]), min(b, s["end"])) for a, b in spans if a < s["end"] and s["start"] < b)
        if not cover:
            out.append(({"text": s["text"], "sentence": None}, s["start"], s["end"]))
            continue
        marked = mark_cited(text, s["start"], s["end"], cover)
        pos = s["start"]
        for a, b in cover + [(s["end"], s["end"])]:
            if a > pos:
                fs, fe = _strip_span(text, pos, a)
                if fs < fe and _has_word(text[fs:fe]):
                    out.append(({"text": text[fs:fe], "sentence": marked}, s["start"], s["end"]))
            pos = max(pos, b)
    return out


def trim_sentences(shown, flagged):
    """보인 블록 [{"text","citations"}] 에서 걸린 글이 든 문장을 통째로 뺀 블록 목록.

    채팅 답을 다시 써도 걸렸을 때 쓴다 (주인 결정 2026-11-24): 답 전체를 "모르겠어요"로 바꾸는 대신
    걸린 문장만 빼고 인용된 나머지를 보인다. 조각만 빼면 문장이 깨지므로 문장 단위로 뺀다.
    같은 글이 여러 문장에 있으면 모두 뺀다 (덜 보이는 쪽).
    """
    flagged = set(flagged)
    check = [{"text": b["text"], "cited": bool(b["citations"])} for b in shown]
    drop = [(a, e) for item, a, e in _uncited_with_spans(check) if item["text"] in flagged]
    out, pos = [], 0
    for b in shown:
        start, end = pos, pos + len(b["text"])
        pos = end
        kept = "".join(ch for i, ch in zip(range(start, end), b["text"])
                       if not any(a <= i < e for a, e in drop))
        if not kept.strip():
            continue
        out.append({"text": kept, "citations": b["citations"]})
    return out


def uncited_items(blocks):
    """검사에 보낼 항목 목록 (순서대로): [{"text": 글, "sentence": 그 조각이 든 문장 전체 또는 None}].

    인용 없는 문장 전체는 sentence 가 None. 섞인 문장의 인용 없는 조각은 sentence 에 문장 전체를 함께 준다.
    한국어는 인용이 문장 가운데에 오는 일이 많아서 ("자료에도 [인용] 고 나와 있어요."),
    "자료에도" 같은 조각만 따로 보면 검사가 판단하지 못하고 의학적 주장으로 친다. 문장을 함께 주면
    조각이 인용된 내용을 소개하는 말일 뿐인지 알 수 있다.
    """
    text, spans, breaks = join_blocks(blocks)
    out = []
    for s in split_sentences(text, breaks):
        # 이 문장과 겹치는 인용 범위 (문장 안으로 잘라서, 앞에서부터)
        cover = sorted((max(a, s["start"]), min(b, s["end"])) for a, b in spans if a < s["end"] and s["start"] < b)
        if not cover:
            out.append({"text": s["text"], "sentence": None})   # 인용 없는 문장 전체
            continue
        # 인용이 덮지 않는 조각들: 글자가 있으면 따로 검사한다 (인용 부분을 표시한 문장 전체를 함께)
        marked = mark_cited(text, s["start"], s["end"], cover)
        pos = s["start"]
        for a, b in cover + [(s["end"], s["end"])]:
            if a > pos:
                fs, fe = _strip_span(text, pos, a)
                if fs < fe and _has_word(text[fs:fe]):
                    out.append({"text": text[fs:fe], "sentence": marked})
            pos = max(pos, b)
    return out


CITED_OPEN, CITED_CLOSE = "【", "】"


def mark_cited(text, start, end, cover):
    """문장 [start, end) 의 인용된 부분을 【 】 로 감싼 글. 검사가 어느 부분이 출처에서 온 것인지 알게 한다
    (표시가 없으면 "입술 필러는 [인용] 이에요." 의 "입술 필러는" 도 주장으로 친다)."""
    parts, pos = [], start
    for a, b in cover:
        if a > pos:
            parts.append(text[pos:a])
        a2, b2 = max(a, pos), b
        if b2 > a2:
            parts.append(CITED_OPEN + text[a2:b2] + CITED_CLOSE)
        pos = max(pos, b)
    parts.append(text[pos:end])
    return "".join(parts)


def uncited_sentences(blocks):
    """검사에 보낼 글 목록 (순서대로): 인용 없는 문장 전체, 그리고 섞인 문장의 인용 없는 조각 (모듈 설명)."""
    return [item["text"] for item in uncited_items(blocks)]


def response_schema():
    item = {
        "type": "object",
        "properties": {"index": {"type": "integer"}, "medical_claim": {"type": "boolean"}},
        "required": ["index", "medical_claim"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"results": {"type": "array", "items": item}},
        "required": ["results"],
        "additionalProperties": False,
    }


def _payload_item(i, item):
    # 글만 주면 문장 전체, {"text","sentence"} 면 조각: 조각일 때만 "sentence" 칸을 넣는다
    if isinstance(item, str):
        return {"index": i, "text": item}
    d = {"index": i, "text": item["text"]}
    if item.get("sentence"):
        d["sentence"] = item["sentence"]
    return d


def build_request(sentences, prompts):
    payload = {"sentences": [_payload_item(i, s) for i, s in enumerate(sentences)]}
    return {
        "system": prompts["citation_check"],
        "messages": [{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        "output_config": {"format": {"type": "json_schema", "schema": response_schema()}},
    }


def parse_results(response, count):
    """응답 -> [medical_claim bool] (길이 count). 읽을 수 없으면 (모두 True, "bad_response")."""
    flags, status, _missing = parse_results_counted(response, count)
    return flags, status


def parse_results_counted(response, count):
    """parse_results 와 같고, 응답에서 빠진 항목 수도 돌려준다 -> (flags, status, missing)."""
    flags = None
    seen = set()
    if getattr(response, "stop_reason", None) in ("end_turn", "stop_sequence"):
        texts = [b.text for b in (getattr(response, "content", None) or []) if getattr(b, "type", None) == "text"]
        try:
            data = json.loads(texts[0]) if texts else None
        except (TypeError, ValueError):
            data = None
        if isinstance(data, dict) and isinstance(data.get("results"), list):
            # 빠진 문장은 의학적 주장으로 친다
            flags = [True] * count
            for r in data["results"]:
                if not isinstance(r, dict):
                    continue
                i, m = r.get("index"), r.get("medical_claim")
                if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < count and isinstance(m, bool):
                    flags[i] = m
                    seen.add(i)
    if flags is None:
        return [True] * count, "bad_response", count
    return flags, "ok", count - len(seen)


def check_answer(client, blocks, prompts):
    """답 블록 [{"text", "cited"}] 을 검사한다.

    -> {"status": "skipped" | "ok" | "bad_response", "uncited": [문장], "flagged": [의학적 주장인 문장]}
    """
    items = uncited_items(blocks)
    sentences = [item["text"] for item in items]
    if not sentences:
        # 인용 없는 문장이 없으면 부르지 않는다
        return {"status": "skipped", "uncited": [], "flagged": []}
    # 긴 글(노트, 요약)은 항목이 30개가 넘는다. 한 번에 보내면 검사가 일부를 빼먹거나 흐려지므로
    # BATCH_SIZE 개씩 나눠 부른다 (번호는 묶음마다 0부터). 비용은 거의 같다.
    flags, status, missing = [], "ok", 0
    for start in range(0, len(items), BATCH_SIZE):
        chunk = items[start:start + BATCH_SIZE]
        resp = client.create(CALL_TYPE, **build_request(chunk, prompts))
        f, st, miss = parse_results_counted(resp, len(chunk))
        flags += f
        missing += miss
        if st != "ok":
            status = st
    result = {"status": status, "uncited": sentences,
              "flagged": [s for s, f in zip(sentences, flags) if f]}
    if missing:
        result["missing"] = missing   # 검사가 답하지 않아 의학적 주장으로 친 항목 수 (추적에서 원인을 보려고)
    return result


def blocks_flagged(blocks, flagged):
    """블록 [{"text","cited"}] (예: 노트의 한 줄) 안에 걸린 글이 하나라도 있는지.

    같은 글 조각(예: "이에요.")이 여러 줄에 있으면 그 줄들이 모두 걸린 것으로 친다 (덜 보이는 쪽으로 틀린다)."""
    flagged = set(flagged)
    return any(item["text"] in flagged for item in uncited_items(blocks))

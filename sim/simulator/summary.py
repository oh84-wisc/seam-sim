"""요약(summary): 셀 버전마다 최종 평가를 세고, 통과 기준(pass line)을 적용하고, 보이는 변화마다 방법 하나를 고른다.

ADR-0001 (2026-11-20 수정: 얼굴마다 통과) 과 스펙 "Summary, pass line and chosen method" 를 따른다. 요청할 때마다 기록(manifest)과
평가 파일에서 새로 계산하고, 아무것도 저장하지 않는다.

정의 (정확히):
- 시도한 얼굴(faces tried), 셀 버전마다:
  승인된 평가용 얼굴 중에서 (1) 그 시술에 맞고(fit 상태 "fits"), (2) 정면과 측면 얼굴 입력이 둘 다 있고,
  (3) 그 보이는 변화의 부위가 두 장면 모두에서 범위 안("ok", regions.check_face_views) 인 얼굴.
- 시도한 얼굴 하나마다, 그 셀 버전의 최종(final) 기록으로 상태 하나를 정한다:
    yes / no / not_sure : 성공(ok) 기록 + 최종 라운드 답
    unrated             : 성공(ok) 기록인데 아직 최종 답이 없다
    failed              : 실패(failed) 기록 (어느 장면이든 드리프트, 오류, 지원 안 함). "예 아님"이다.
    missing             : 아직 최종 기록이 없다 (일괄 실행 전)
  조정(tuning) 기록과 조정 라운드 답, 다른 셀 버전의 기록, 시도한 얼굴이 아닌 얼굴의 기록은 절대 세지 않는다.
- 통과 기준 (얼굴마다, ADR-0001 2026-11-20): 그림은 그 얼굴의 최종 답이 yes 일 때만 통과한다.
  not_sure, 실패, 평가 전은 통과가 아니다. 사용자에게는 선택된 방법의 yes 얼굴 그림만 보인다 (backend).
- 판정(state), 셀 한 줄의 증거 표시 (선택 규칙과는 따로):
    incomplete : unrated 나 missing 이 하나라도 있다, 또는 시도한 얼굴이 0 이다
    pass       : 그 밖에 모든 시도한 얼굴이 yes (meets_pass_line) -> proven
    fail       : 그 밖에 (no, not_sure, failed 가 하나라도 있다) -> 모든 얼굴이 예는 아님
- 선택된 방법(chosen method), 보이는 변화마다: 현재 버전 셀 중 후보 (평가가 끝났고(incomplete 아님),
  버리지 않았고, yes 얼굴이 1 개 이상) 에서
  (1) yes 얼굴이 많은 것, (2) 같으면 평균 생성 시간이 짧은 것 (기록마다 정면 + 측면 gen_seconds 의 합을
  최종 ok 기록들로 평균, 시간이 없으면 가장 느린 것으로 본다), (3) 그래도 같으면 cells 목록에서 먼저 나온 셀.
  후보가 없으면 선택된 방법이 없다. (예전 규칙 "모든 얼굴이 예인 셀만" 은 2026-11-20 에 바뀌었다.)
- 통과하지 못한 시술(not proven): 시술의 보이는 변화 중 선택된 방법이 하나도 없는 시술.
- skip_never_frozen: 한 번도 고정된 적 없는 셀과 버린(dropped) 셀을 요약 줄에서 뺀다 (요약 화면용).

출력에는 id, 키, 숫자, "3/3" 같은 숫자 표시, 방법 id 와 방법 이름 키(name_key)만 있다. 문장은 없다
(화면 글자는 strings.json: summary.faces_format, summary.tuning_face, summary.pass_line_all).
"""
from simulator import cells as cells_mod
from simulator import config, face_input, fit, manifest, paths, ratings, regions, registry

PASS = "pass"
FAIL = "fail"
INCOMPLETE = "incomplete"
STATES = (PASS, FAIL, INCOMPLETE)

# 시도한 얼굴 하나의 상태
F_YES = "yes"
F_NO = "no"
F_NOT_SURE = "not_sure"
F_UNRATED = "unrated"
F_FAILED = "failed"
F_MISSING = "missing"
FACE_STATES = (F_YES, F_NO, F_NOT_SURE, F_UNRATED, F_FAILED, F_MISSING)

# 통과 기준과 화면 문자열 키 (문장은 strings.json 에만 있다)
PASS_RULE = "per_face_yes"
PASS_LINE_KEY = "summary.pass_line_per_face"
FACES_FORMAT_KEY = "summary.faces_format"
TUNING_FACE_KEY = "summary.tuning_face"
TUNING_FACE_NOTE_KEY = "summary.tuning_face_note"
VIEWS = manifest.VIEWS


def meets_pass_line(yes, tried):
    """셀 한 줄이 모든 얼굴에서 yes 인가 (증거 표시용 proven). 선택된 방법은 이것을 요구하지 않는다."""
    return tried >= 1 and yes == tried


def faces_display(yes, tried):
    """화면용 숫자 표시 "yes/tried" (예: "3/3"). 문장이 아니라 숫자만."""
    return "%d/%d" % (yes, tried)


def rate_pct(yes, tried):
    """예 비율 % (반올림한 정수, 보기용). 시도한 얼굴이 0 이면 None. 통과 판정에는 쓰지 않는다."""
    if tried <= 0:
        return None
    return (200 * yes + tried) // (2 * tried)


def state_of(counts):
    """counts {"faces_tried","yes","unrated","missing"} -> "pass" | "fail" | "incomplete"."""
    if counts["faces_tried"] == 0 or counts["unrated"] > 0 or counts["missing"] > 0:
        return INCOMPLETE
    return PASS if meets_pass_line(counts["yes"], counts["faces_tried"]) else FAIL


# ---------------- 입력 정리 (모두 평범한 데이터) ----------------

def _answer_map(ratings_in):
    """평가 입력 -> 최종 라운드의 {id: 답}.

    평가 파일 dict ({"entries": ...}), {id: {"answer", "round"}} 또는 {id: 답} 을 받는다.
    dict 항목은 round 가 "final" 인 것만 센다 (round 가 없거나 조정 라운드 답은 절대 세지 않는다).
    """
    if ratings_in is None:
        return {}
    if isinstance(ratings_in, dict) and isinstance(ratings_in.get("entries"), dict):
        ratings_in = ratings_in["entries"]
    out = {}
    for rid, v in ratings_in.items():
        if isinstance(v, dict):
            if v.get("round") != ratings.FINAL:   # round 가 없거나 final 이 아니면 세지 않는다
                continue
            a = v.get("answer")
        else:
            a = v
        if a in ratings.ANSWERS:
            out[rid] = a
    return out


def _record_list(records):
    """기록 입력 -> 목록. manifest dict ({"records": [...]}) 또는 기록 목록을 받는다."""
    if records is None:
        return []
    if isinstance(records, dict):
        return list(records.get("records", []))
    return list(records)


def _current_record_list(records):
    """기록 입력 -> 현재 기록 목록 (파일 순서 그대로).

    보관된 얼굴(archived_face)의 기록은 뺀다: 요약은 옛 얼굴 결과를 새 얼굴 결과 옆에 보여 주지 않는다.
    manifest.current_records 와 같은 규칙 (manifest.is_current) 을 쓴다.
    """
    return manifest.current_records({"records": _record_list(records)})


def _has_input(face_inputs, face_id):
    """face_inputs: {얼굴 id: bool 또는 {장면: bool}} 또는 두 장면 입력이 다 있는 id 모음.

    {장면: bool} 이면 정면과 측면이 둘 다 True 일 때만 있는 것으로 본다.
    """
    if isinstance(face_inputs, dict):
        v = face_inputs.get(face_id)
        if isinstance(v, dict):
            return all(bool(v.get(view)) for view in VIEWS)
        return bool(v)
    return face_id in face_inputs


def _region_ok(region_status, face_id, vc_id):
    """region_status: {얼굴 id: {vc id: "ok" | "region_out_of_bounds" | check_face_views 결과 dict}}."""
    s = (region_status.get(face_id) or {}).get(vc_id)
    if isinstance(s, dict):
        s = s.get("status")
    return s == regions.OK


def faces_tried(vc_id, visible_changes, rated_faces, fits, face_inputs, region_status):
    """한 보이는 변화의 시도한 얼굴 id 목록 (등록부 순서)."""
    treatment = visible_changes[vc_id]["treatment"]
    out = []
    for face in rated_faces:
        fid = face["id"]
        f = (fits.get(fid) or {}).get(treatment)
        if not f or f["state"] != fit.FITS or f.get("visible_change", vc_id) != vc_id:
            continue
        if not _has_input(face_inputs, fid):
            continue
        if not _region_ok(region_status, fid, vc_id):
            continue
        out.append(fid)
    return out


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def record_seconds(rec):
    """기록 하나의 생성 시간 = 정면 + 측면 gen_seconds. 한 장면이라도 모르면 None."""
    views = rec.get("views") or {}
    total = 0.0
    for view in VIEWS:
        s = (views.get(view) or {}).get("gen_seconds")
        if not _number(s):
            return None
        total += float(s)
    return total


def is_candidate(row):
    """선택된 방법 후보인가: 평가가 끝났고 (incomplete 아님), 버리지 않았고, yes 얼굴이 1 개 이상."""
    if "state" in row:
        state = row["state"]
    else:
        # 숫자만 있는 줄: 평가 전/기록 없음 수가 없으면 0 으로 본다
        state = state_of({"faces_tried": row["faces_tried"], "yes": row["yes"],
                          "unrated": row.get("unrated", 0), "missing": row.get("missing", 0)})
    return state != INCOMPLETE and not row.get("dropped") and row["yes"] >= 1


def _better(a, b):
    """선택된 방법 비교: a 가 b 보다 나으면 True. (a, b 는 후보 셀 줄)"""
    # (1) yes 얼굴이 많은 쪽 (얼굴마다 통과: 사용자에게 보여 줄 그림이 많은 셀)
    if a["yes"] != b["yes"]:
        return a["yes"] > b["yes"]
    # (2) 평균 생성 시간(정면 + 측면)이 짧은 쪽 (모르면 가장 느린 것으로 본다)
    sa, sb = a["mean_gen_seconds"], b["mean_gen_seconds"]
    if sa != sb:
        if sa is None:
            return False
        if sb is None:
            return True
        return sa < sb
    # (3) 그래도 같으면 먼저 나온 셀 (b 를 그대로 둔다)
    return False


def pick_chosen(rows):
    """셀 줄 목록에서 선택된 방법의 줄 하나를 고른다 (없으면 None).

    줄에는 "yes", "faces_tried", "mean_gen_seconds" 가 있어야 한다. 후보가 아닌 줄 (is_candidate) 은 무시한다
    ("state" 키가 없으면 줄의 숫자로 직접 판정한다).
    """
    best = None
    for r in rows:
        if not is_candidate(r):
            continue
        if best is None or _better(r, best):
            best = r
    return best


# ---------------- 본 계산 ----------------

def summarize(*, registry_doc, visible_changes, methods, cells, records, ratings_doc, face_inputs,
              region_status, fits=None, settings=None, skip_never_frozen=False):
    """요약을 계산한다. 파일을 쓰지 않는다 (settings 가 None 이면 simulator_config.json 만 읽는다).

    registry_doc: registry.validate_registry 결과 {"faces_folder", "faces": {id: entry}}
    visible_changes: {vc id: entry}; methods: {method id: entry}; cells: 셀 항목 목록 (모든 버전)
    records: manifest dict 또는 기록 목록 (형식 2); ratings_doc: 평가 파일 dict 또는 {id: 답}
    face_inputs: {얼굴 id: bool 또는 {"front": bool, "profile": bool}} 또는 id 모음
    region_status: {얼굴 id: {vc id: "ok"|"region_out_of_bounds" 또는 check_face_views 결과 dict}}
    fits: {얼굴 id: {시술 id: fit_one 결과}} (None 이면 fit.fit_registry 로 계산)
    settings: 설정 dict (tuning_face 를 읽는다)

    -> {"pass_line": {"rule": "per_face_yes", "key": "summary.pass_line_per_face"},
        "faces_format_key": "summary.faces_format",
        "tuning_face": "face-05", "tuning_face_key": "summary.tuning_face",
        "tuning_face_note_key": "summary.tuning_face_note",
        "cells": [줄...],                       # 셀 버전마다 한 줄 (cells 목록 순서, 옛 버전 포함)
        "visible_changes": {vc id: {...}},      # 선택된 방법
        "not_proven": [시술 id...],
        "lora_comparison": {...}}             # P-01/P-03 비교 블록 (lora_comparison 설명)
    셀 줄: {"cell","version","current","frozen","dropped","trial","visible_change","treatment","treatment_key",
           "method","method_name_key","faces_tried","tried","yes","no","not_sure","failed","unrated","missing",
           "rated","not_yes","yes_rate": [yes, tried],"display": "yes/tried","pct","state","proven",
           "mean_gen_seconds","faces": [{"face_id","status","item_id","illustration_id"}]}
    """
    if settings is None:
        settings = config.load_settings()
    rated_faces = registry.approved_rated_faces(registry_doc)
    if fits is None:
        fits = fit.fit_registry(registry_doc, visible_changes, faces=rated_faces)
    answer_of = _answer_map(ratings_doc)

    # 최종(final) 기록만 센다 (조정 기록은 절대 세지 않는다). 열쇠 = (얼굴, 셀, 셀 버전)
    # 보관된 얼굴의 기록은 통과 기준에 세지 않는다 (현재 기록만)
    by_key = {}
    for r in _current_record_list(records):
        if r.get("kind") != manifest.FINAL:
            continue
        by_key[(r.get("face_id"), r.get("cell"), r.get("cell_version"))] = r

    current = cells_mod.current_cells(cells)
    # 한 번도 고정된 적 없는 셀과 버린 셀은 skip_never_frozen 일 때 요약에 넣지 않는다 (요약 화면용).
    # 기본값은 모든 셀을 넣는다.
    ever_frozen = {c["cell"] for c in cells if c.get("frozen")}
    tried_cache = {}
    rows = []
    all_rows = []   # 빼는 셀 없이 모든 셀 버전의 줄 (P-01/P-03 비교 블록용)
    for c in cells:
        skipped = skip_never_frozen and (c["cell"] not in ever_frozen or cells_mod.is_dropped(c))
        vc_id = c["visible_change"]
        vc = visible_changes[vc_id]
        if vc_id not in tried_cache:
            tried_cache[vc_id] = faces_tried(vc_id, visible_changes, rated_faces, fits, face_inputs,
                                             region_status)
        tried = tried_cache[vc_id]
        counts = {k: 0 for k in FACE_STATES}
        faces = []
        seconds = []
        for fid in tried:
            # 이 셀 버전의 최종 기록만 본다 (옛 버전 평가는 새 버전에 세지 않는다)
            r = by_key.get((fid, c["cell"], c["version"]))
            if r is None:
                status, rid = F_MISSING, None
            elif r.get("status") != manifest.OK:
                status, rid = F_FAILED, r["id"]
            else:
                rid = r["id"]
                status = answer_of.get(rid, F_UNRATED)
                s = record_seconds(r)
                if s is not None:
                    seconds.append(s)
            counts[status] += 1
            faces.append({"face_id": fid, "status": status, "item_id": rid, "illustration_id": rid})
        n = len(tried)
        row = {"cell": c["cell"], "version": c["version"], "current": current[c["cell"]] is c,
               "frozen": c.get("frozen"), "dropped": cells_mod.is_dropped(c), "trial": bool(vc.get("trial")),
               "visible_change": vc_id, "treatment": vc["treatment"],
               "treatment_key": vc.get("treatment_key"), "method": c["method"],
               "method_name_key": (methods.get(c["method"]) or {}).get("name_key"),
               "faces_tried": n, "tried": n, "yes": counts[F_YES], "no": counts[F_NO],
               "not_sure": counts[F_NOT_SURE], "failed": counts[F_FAILED], "unrated": counts[F_UNRATED],
               "missing": counts[F_MISSING],
               "rated": counts[F_YES] + counts[F_NO] + counts[F_NOT_SURE],
               "not_yes": counts[F_NO] + counts[F_NOT_SURE] + counts[F_FAILED],
               "yes_rate": [counts[F_YES], n], "display": faces_display(counts[F_YES], n),
               "pct": rate_pct(counts[F_YES], n),
               "mean_gen_seconds": (sum(seconds) / len(seconds)) if seconds else None,
               "faces": faces}
        row["state"] = state_of(row)
        row["proven"] = row["state"] == PASS
        all_rows.append(row)
        if not skipped:
            rows.append(row)

    # 보이는 변화마다 선택된 방법 (현재 버전의 통과한 셀 중에서)
    vc_out = {}
    for vc_id, vc in visible_changes.items():
        if vc_id not in tried_cache:
            tried_cache[vc_id] = faces_tried(vc_id, visible_changes, rated_faces, fits, face_inputs,
                                             region_status)
        mine = [r for r in rows if r["visible_change"] == vc_id and r["current"]]
        proven = [r for r in mine if r["proven"]]
        # 얼굴마다 통과: 모든 얼굴이 예가 아니어도 yes 얼굴이 가장 많은 셀을 고른다
        best = pick_chosen(mine)
        chosen = None
        if best is not None:
            chosen = {"cell": best["cell"], "version": best["version"], "method": best["method"],
                      "method_name_key": best["method_name_key"], "yes": best["yes"],
                      "faces_tried": best["faces_tried"], "tried": best["tried"], "display": best["display"],
                      "pct": best["pct"],
                      "mean_gen_seconds": best["mean_gen_seconds"]}
        vc_out[vc_id] = {"visible_change": vc_id, "treatment": vc["treatment"],
                         "treatment_key": vc.get("treatment_key"), "name_key": vc.get("name_key"),
                         "trial": bool(vc.get("trial")),
                         "face_ids": list(tried_cache[vc_id]),
                         "cells": [r["cell"] for r in mine], "proven_cells": [r["cell"] for r in proven],
                         "chosen": chosen}

    # 통과하지 못한 시술: 보이는 변화 중 선택된 방법이 하나도 없다
    by_treatment = {}
    for vc_id, v in vc_out.items():
        by_treatment.setdefault(v["treatment"], []).append(v["chosen"] is not None)
    not_proven = [t for t, flags in by_treatment.items() if not any(flags)]

    return {"pass_line": {"rule": PASS_RULE, "key": PASS_LINE_KEY}, "faces_format_key": FACES_FORMAT_KEY,
            "tuning_face": settings.get("tuning_face"), "tuning_face_key": TUNING_FACE_KEY,
            "tuning_face_note_key": TUNING_FACE_NOTE_KEY,
            "cells": rows, "visible_changes": vc_out, "not_proven": not_proven,
            "lora_comparison": lora_comparison(all_rows, cells, methods, visible_changes, records, ratings_doc,
                                               vc_out)}


# ---------------- P-01 / P-03 비교 블록 (편집 LoRA, 스펙 이야기 42, 45) ----------------
# 요약은 가려진 평가가 아니므로 방법 이름과 고정된 LoRA 설정(체크포인트 + 강도)을 보여 준다.

LORA_COMPARISON_KEY = "summary.lora_comparison"
NOT_FROZEN_KEY = "summary.not_frozen"
COMPARISON_CHANGES = ("P-01", "P-03")
# 그대로 쓴 klein 4B, 9B 와 편집 LoRA 를 더한 4B, 9B (이 순서로 줄을 만든다)
COMPARISON_METHODS = ("FLUX2K4", "FLUX2K9", "FLUX2K4L", "FLUX2K9L")
LORA_NOTE_FIELDS = ("lora_folder", "lora_file", "lora_strength")
# 비교 줄의 고정 상태
C_FROZEN = "frozen"
C_NOT_FROZEN = "not_frozen"
C_NO_CELL = "no_cell"


def _tuning_answers(ratings_in):
    """평가 입력 -> 조정(tuning) 라운드의 {id: {"answer", "note"}}. _answer_map 과 같은 입력을 받는다.

    round 가 "tuning" 인 dict 항목만 센다 ({id: 답} 처럼 라운드를 모르는 입력은 아무것도 세지 않는다).
    """
    if ratings_in is None:
        return {}
    if isinstance(ratings_in, dict) and isinstance(ratings_in.get("entries"), dict):
        ratings_in = ratings_in["entries"]
    out = {}
    for rid, v in ratings_in.items():
        if isinstance(v, dict) and v.get("round") == ratings.TUNING and v.get("answer") in ratings.ANSWERS:
            out[rid] = {"answer": v["answer"], "note": v.get("note") or ""}
    return out


def _lora_of_record(rec):
    """기록의 장면 메모에서 LoRA 설정 {lora_folder, lora_file, lora_strength} 을 꺼낸다 (없으면 값이 None)."""
    out = {k: None for k in LORA_NOTE_FIELDS}
    for view in VIEWS:
        notes = (manifest.view_record(rec, view) or {}).get("notes") or {}
        for k in LORA_NOTE_FIELDS:
            if out[k] is None and notes.get(k) is not None:
                out[k] = notes[k]
    return out


def _tuning_results(cell_id, records, tuning_answer):
    """한 셀의 현재 조정 기록 목록 (기록 파일 순서, 모든 버전, 보관된 얼굴 기록 제외). 요약용이라 LoRA 설정을 그대로 보여 준다.

    기록 id 와 이미지 주소는 넣지 않는다 (조정 라운드의 가려진 항목 id 와 설정을 잇지 못하게, 이야기 37)."""
    out = []
    # 보관된 얼굴의 조정 기록은 빼고 현재 기록만 보여 준다
    for r in _current_record_list(records):
        if r.get("kind") != manifest.TUNING or r.get("cell") != cell_id:
            continue
        e = tuning_answer.get(r.get("id"))
        # 기록 id 는 넣지 않는다: 가려진 평가 항목 id 와 같아서, 평가 중에 요약을 보면 항목과 설정이 이어진다
        item = {"version": r.get("cell_version"), "face_id": r.get("face_id"),
                "status": r.get("status"), "status_key": "status." + str(r.get("status")),
                "answer": e["answer"] if e else None,
                "answer_key": ("rating.answer." + e["answer"]) if e else "tuning.no_answer",
                "note": e["note"] if e else ""}
        item.update(_lora_of_record(r))
        out.append(item)
    return out


def lora_comparison(all_rows, cells, methods, visible_changes, records, ratings_doc, vc_out):
    """P-01 과 P-03 마다 네 방법(FLUX2K4, FLUX2K9, FLUX2K4L, FLUX2K9L)의 비교 줄을 만든다.

    셀 버전 고르기: 그 셀의 고정된 버전 중 가장 새 것, 고정된 버전이 없으면 현재 버전 (-> 고정 전).
    통과한 얼굴 수(yes/tried)는 위 요약 줄과 똑같이 최종 라운드만 센다. 선택된 방법 규칙은 바꾸지 않고
    vc_out 의 결과를 그대로 읽기만 한다.
    -> {"title_key": "summary.lora_comparison", "not_frozen_key": "summary.not_frozen",
        "faces_format_key", "visible_changes": ["P-01","P-03"], "methods": [...],
        "rows": [{"visible_change","change_key","method","method_name_key","edit_lora","cell","version",
                  "frozen","frozen_state": "frozen"|"not_frozen"|"no_cell","not_frozen_key",
                  "yes","tried","faces_tried","display","state","proven","chosen",
                  "lora_setting": {"folder","file","strength"} | None,   # 고정된 LoRA 셀에서만
                  "tuning": [{"version","face_id","status","status_key","answer","answer_key","note",
                              "lora_folder","lora_file","lora_strength"}]}]}   # 고정 전 줄에서만
    """
    row_of = {(r["cell"], r["version"]): r for r in all_rows}
    current = cells_mod.current_cells(cells)
    tuning_answer = _tuning_answers(ratings_doc)
    out_rows = []
    for vc_id in COMPARISON_CHANGES:
        vc = visible_changes.get(vc_id) or {}
        chosen = (vc_out.get(vc_id) or {}).get("chosen")
        for method_id in COMPARISON_METHODS:
            m = methods.get(method_id) or {}
            cell_id = "%s.%s" % (vc_id, method_id)
            # 버린(dropped) 버전은 위 요약처럼 뺀다
            versions = [c for c in cells if c["cell"] == cell_id and not cells_mod.is_dropped(c)]
            frozen_versions = [c for c in versions if c.get("frozen")]
            if frozen_versions:
                # 목록 순서가 아니라 버전 번호가 가장 큰 고정 버전
                entry = max(frozen_versions, key=lambda c: c["version"])
            else:
                entry = current.get(cell_id)
                if entry is not None and cells_mod.is_dropped(entry):
                    entry = None
            row = {"visible_change": vc_id, "change_key": vc.get("name_key"), "method": method_id,
                   "method_name_key": m.get("name_key"), "edit_lora": bool(m.get("edit_lora")),
                   "cell": None, "version": None, "frozen": False, "frozen_state": C_NO_CELL,
                   "not_frozen_key": NOT_FROZEN_KEY,
                   "yes": 0, "tried": 0, "faces_tried": 0, "display": None, "state": None, "proven": False,
                   "chosen": False, "lora_setting": None, "tuning": []}
            if entry is not None:
                base = row_of.get((cell_id, entry["version"])) or {}
                frozen = bool(entry.get("frozen"))
                row.update(cell=cell_id, version=entry["version"], frozen=frozen,
                           frozen_state=C_FROZEN if frozen else C_NOT_FROZEN,
                           yes=base.get("yes", 0), tried=base.get("tried", 0),
                           faces_tried=base.get("faces_tried", 0), display=base.get("display"),
                           state=base.get("state"), proven=bool(base.get("proven")),
                           chosen=bool(chosen and chosen["cell"] == cell_id
                                       and chosen["version"] == entry["version"]))
                if frozen and cells_mod.is_lora_cell(entry):
                    # 고정된 LoRA 셀만 설정을 보여 준다 (요약은 가려진 평가가 아니다)
                    ck = entry.get("lora_checkpoint") or {}
                    row["lora_setting"] = {"folder": ck.get("folder"), "file": ck.get("file"),
                                           "strength": entry.get("lora_strength")}
                if not frozen:
                    # 고정을 놓친 셀: 조정 결과를 남겨서 보여 준다 (이야기 45)
                    row["tuning"] = _tuning_results(cell_id, records, tuning_answer)
            out_rows.append(row)
    return {"title_key": LORA_COMPARISON_KEY, "not_frozen_key": NOT_FROZEN_KEY,
            "faces_format_key": FACES_FORMAT_KEY, "visible_changes": list(COMPARISON_CHANGES),
            "methods": list(COMPARISON_METHODS), "rows": out_rows}


def chosen_methods(summary):
    """요약 -> {vc id: 선택된 방법 id 또는 None}."""
    return {vc_id: (v["chosen"]["method"] if v["chosen"] else None)
            for vc_id, v in summary["visible_changes"].items()}


# ---------------- 파일에서 읽는 편의 함수 (백엔드용) ----------------

def face_status(registry_doc, visible_changes, root=None, settings=None):
    """승인된 평가용 얼굴마다 두 장면 얼굴 입력이 다 있는지, 보이는 변화마다 부위가 두 장면 모두 범위 안인지 본다.

    읽기만 한다. 러너와 같은 방법(regions.check_face_views, 얼굴 입력 이미지 크기,
    settings["profile_widen_frac_of_W"])으로 검사한다. settings 가 None 이면 simulator_config.json 을 읽는다.
    -> (face_inputs {얼굴 id: bool (정면과 측면 둘 다 있을 때만 True)},
        region_status {얼굴 id: {vc id: "ok" | "region_out_of_bounds"}})
    """
    if settings is None:
        settings = config.load_settings()
    has, reg_status = {}, {}
    for face in registry.approved_rated_faces(registry_doc):
        fid = face["id"]
        has[fid] = all(face_input.face_input_exists(fid, root, view=view) for view in VIEWS)
        if not has[fid]:
            continue
        lms, sizes = {}, {}
        for view in VIEWS:
            fi = face_input.load_face_input(fid, root, view=view)
            lms[view] = fi["landmarks"]
            sizes[view] = fi["image"].shape[:2]
        checks = regions.check_face_views(visible_changes, lms, sizes,
                                          widen_frac_of_W=settings["profile_widen_frac_of_W"])
        reg_status[fid] = {vc_id: chk["status"] for vc_id, chk in checks.items()}
    return has, reg_status


def summarize_from_root(root=None, *, config_dir=None, cells_path=None, registry_doc=None, registry_path=None,
                        ratings_path=None, skip_never_frozen=False):
    """데이터 루트와 설정 폴더에서 모두 읽어 요약을 계산한다 (아무것도 쓰지 않는다).

    root: 데이터 루트 (기본 sim/data). 평가 파일은 ratings_path 또는 paths.ratings_path(root).
    """
    vcs = config.load_visible_changes(config.config_path("visible_changes", config_dir))
    methods = config.load_methods(config.config_path("methods", config_dir), vcs)
    settings = config.load_settings(config.config_path("settings", config_dir))
    all_cells = cells_mod.load_cells(cells_mod.cells_path(cells_path, config_dir), vcs, methods)
    reg = registry_doc if registry_doc is not None else registry.load_registry(registry_path)
    records = manifest.load(root)
    rp = ratings_path if ratings_path is not None else paths.ratings_path(root)
    rdoc = ratings.load(path=rp)
    has, reg_status = face_status(reg, vcs, root, settings)
    return summarize(registry_doc=reg, visible_changes=vcs, methods=methods, cells=all_cells, records=records,
                     ratings_doc=rdoc, face_inputs=has, region_status=reg_status, settings=settings,
                     skip_never_frozen=skip_never_frozen)

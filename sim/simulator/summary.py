"""요약(summary): 셀 버전마다 평가를 세고, 통과 기준(pass line)을 적용하고, 보이는 변화마다 방법 하나를 고른다.

ADR-0001 과 스펙 "Summary, pass line and chosen method" 를 따른다. 요청할 때마다 기록(manifest)과
평가 파일에서 새로 계산하고, 아무것도 저장하지 않는다.

정의 (정확히):
- 시도한 얼굴(faces tried), 셀 버전마다:
  승인된 평가용 얼굴 중에서 (1) 그 시술에 맞고(fit 상태 "fits": 특징이 확인되고 막는 값이 아님),
  (2) 얼굴 입력이 있고, (3) 그 보이는 변화의 부위 면적이 범위 안("ok")인 얼굴.
- 시도한 얼굴 하나마다, 그 셀 버전의 평가용(rated) 기록으로 상태 하나를 정한다:
    yes / no / not_sure : 성공(ok) 기록 + 그 답
    unrated             : 성공(ok) 기록인데 아직 답이 없다
    failed              : 실패(failed) 기록 (드리프트, 오류, 지원 안 함). 영구적이고 "예 아님"이다.
    missing             : 아직 기록이 없다 (일괄 실행 전)
  연습(practice) 기록과 다른 셀 버전의 기록은 절대 세지 않는다. 시도한 얼굴이 아닌 얼굴의 기록도 세지 않는다.
- 예 아님(not yes) = no + not_sure + failed. 분모는 언제나 시도한 얼굴 수다.
- 통과 기준: 시도한 얼굴 >= 1 이고 yes / 시도한 얼굴 >= 0.80. 소수 오차를 피하려고 정수로
  5 x yes >= 4 x 시도한 얼굴 을 비교한다. (meets_pass_line)
- 판정(state):
    incomplete : unrated 나 missing 이 하나라도 있다, 또는 시도한 얼굴이 0 이다 (아직 판단할 것이 없다)
    pass       : 그 밖에 통과 기준을 넘는다 -> 통과한 셀(proven cell)
    fail       : 그 밖에 통과 기준을 못 넘는다
  즉 "아직 평가 중"인 셀은 이미 80% 를 넘었어도, 다 "예"가 돼도 80% 가 못 되어도 incomplete 다
  (스펙: 평가 전 그림이 있으면 실패가 아니라 incomplete). proven 은 state == "pass" 일 때만 참이다.
- 선택된 방법(chosen method), 보이는 변화마다: 현재 버전 셀 중 통과한 셀에서
  (1) 예 비율이 가장 높은 것 (정수 곱으로 정확히 비교), (2) 같으면 시도한 얼굴이 많은 것,
  (3) 같으면 평균 생성 시간(그 셀 버전의 시도한 얼굴의 ok 기록)이 짧은 것 (시간이 없으면 가장 느린 것으로 본다),
  (4) 그래도 같으면 cells 목록에서 먼저 나온 셀. 통과한 셀이 없으면 선택된 방법이 없다.
- 통과하지 못한 시술(not proven): 시술의 보이는 변화 중 선택된 방법이 하나도 없는 시술.

출력에는 id, 키, 숫자, 방법 id 와 방법 이름 키(name_key)만 있다. 문장은 없다 (화면 글자는 strings.json).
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

# 통과 기준 80% = 4/5 (정수로 비교한다)
PASS_NUM = 4
PASS_DEN = 5


def meets_pass_line(yes, tried):
    """통과 기준: tried >= 1 이고 yes / tried >= 0.80 (정수 비교 5*yes >= 4*tried)."""
    return tried >= 1 and PASS_DEN * yes >= PASS_NUM * tried


def rate_pct(yes, tried):
    """예 비율 % (반올림한 정수). 시도한 얼굴이 0 이면 None."""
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
    """평가 입력 -> {id: 답}. 평가 파일 dict ({"entries":...}), {id: 답} 또는 {id: {"answer":..}} 을 받는다."""
    if ratings_in is None:
        return {}
    if isinstance(ratings_in, dict) and isinstance(ratings_in.get("entries"), dict):
        ratings_in = ratings_in["entries"]
    out = {}
    for rid, v in ratings_in.items():
        a = v.get("answer") if isinstance(v, dict) else v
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


def _has_input(face_inputs, face_id):
    """face_inputs: {얼굴 id: bool} 또는 얼굴 입력이 있는 id 모음."""
    if isinstance(face_inputs, dict):
        return bool(face_inputs.get(face_id))
    return face_id in face_inputs


def _region_ok(region_status, face_id, vc_id):
    """region_status: {얼굴 id: {vc id: "ok" | "region_out_of_bounds" | check_region dict}}."""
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


def _better(a, b):
    """선택된 방법 비교: a 가 b 보다 나으면 True. (a, b 는 통과한 셀 줄)"""
    # (1) 예 비율: a.yes/a.tried > b.yes/b.tried  <=>  a.yes*b.tried > b.yes*a.tried (정수)
    left = a["yes"] * b["faces_tried"]
    right = b["yes"] * a["faces_tried"]
    if left != right:
        return left > right
    # (2) 시도한 얼굴이 많은 쪽
    if a["faces_tried"] != b["faces_tried"]:
        return a["faces_tried"] > b["faces_tried"]
    # (3) 평균 생성 시간이 짧은 쪽 (모르면 가장 느린 것으로 본다)
    sa, sb = a["mean_gen_seconds"], b["mean_gen_seconds"]
    if sa != sb:
        if sa is None:
            return False
        if sb is None:
            return True
        return sa < sb
    # (4) 그래도 같으면 먼저 나온 셀 (b 를 그대로 둔다)
    return False


def pick_chosen(rows):
    """통과한 셀 줄 목록에서 선택된 방법의 줄 하나를 고른다 (없으면 None).

    줄에는 "yes", "faces_tried", "mean_gen_seconds" 가 있어야 한다. proven 이 아닌 줄은 무시한다
    ("proven" 키가 없으면 통과 기준으로 직접 본다).
    """
    best = None
    for r in rows:
        ok = r["proven"] if "proven" in r else meets_pass_line(r["yes"], r["faces_tried"])
        if not ok:
            continue
        if best is None or _better(r, best):
            best = r
    return best


# ---------------- 본 계산 ----------------

def summarize(*, registry_doc, visible_changes, methods, cells, records, ratings_doc, face_inputs,
              region_status, fits=None, skip_never_frozen=False):
    """요약을 계산한다. 파일을 읽거나 쓰지 않는다 (테스트는 평범한 dict 만 넘긴다).

    registry_doc: registry.validate_registry 결과 {"faces_folder", "faces": {id: entry}}
    visible_changes: {vc id: entry}; methods: {method id: entry}; cells: 셀 항목 목록 (모든 버전)
    records: manifest dict 또는 기록 목록; ratings_doc: 평가 파일 dict 또는 {id: 답}
    face_inputs: {얼굴 id: bool} 또는 id 모음; region_status: {얼굴 id: {vc id: "ok"|... 또는 check_region dict}}
    fits: {얼굴 id: {시술 id: fit_one 결과}} (None 이면 fit.fit_registry 로 계산)

    -> {"pass_line": {"num": 4, "den": 5},
        "cells": [줄...],                       # 셀 버전마다 한 줄 (cells 목록 순서, 옛 버전 포함)
        "visible_changes": {vc id: {...}},      # 선택된 방법
        "not_proven": [시술 id...]}
    셀 줄: {"cell","version","current","frozen","visible_change","treatment","treatment_key","method",
           "method_name_key","faces_tried","yes","no","not_sure","failed","unrated","missing","rated",
           "not_yes","yes_rate": [yes, faces_tried],"pct","state","proven","mean_gen_seconds",
           "faces": [{"face_id","status","illustration_id"}]}
    """
    rated_faces = registry.approved_rated_faces(registry_doc)
    if fits is None:
        fits = fit.fit_registry(registry_doc, visible_changes, faces=rated_faces)
    answer_of = _answer_map(ratings_doc)

    # 평가용 기록만 (연습 기록은 절대 세지 않는다). 열쇠 = (얼굴, 셀, 셀 버전)
    by_key = {}
    for r in _record_list(records):
        if r.get("kind") != "rated":
            continue
        by_key[(r.get("face_id"), r.get("cell"), r.get("cell_version"))] = r

    current = cells_mod.current_cells(cells)
    # 한 번도 고정된 적 없는 셀은 요약에 넣지 않는다: 배치에 들어간 적이 없어 평가가 있을 수 없다
    # (2026-11-18: 버린 방법 B2 와 연습에서 탈락한 셀이 "평가 전 0/5" 줄로 요약을 채우지 않게)
    # skip_never_frozen 일 때만 (요약 화면용). 기본값은 예전처럼 모든 셀을 넣는다
    ever_frozen = {c["cell"] for c in cells if c.get("frozen")}
    tried_cache = {}
    rows = []
    for c in cells:
        if skip_never_frozen and c["cell"] not in ever_frozen:
            continue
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
            # 이 셀 버전의 기록만 본다 (옛 버전 평가는 새 버전에 세지 않는다)
            r = by_key.get((fid, c["cell"], c["version"]))
            if r is None:
                status, rid = F_MISSING, None
            elif r.get("status") != manifest.OK:
                status, rid = F_FAILED, r["id"]
            else:
                rid = r["id"]
                status = answer_of.get(rid, F_UNRATED)
                if isinstance(r.get("gen_seconds"), (int, float)) and not isinstance(r["gen_seconds"], bool):
                    seconds.append(float(r["gen_seconds"]))
            counts[status] += 1
            faces.append({"face_id": fid, "status": status, "illustration_id": rid})
        n = len(tried)
        row = {"cell": c["cell"], "version": c["version"], "current": current[c["cell"]] is c,
               "frozen": c.get("frozen"), "visible_change": vc_id, "treatment": vc["treatment"],
               "treatment_key": vc.get("treatment_key"), "method": c["method"],
               "method_name_key": (methods.get(c["method"]) or {}).get("name_key"),
               "faces_tried": n, "yes": counts[F_YES], "no": counts[F_NO], "not_sure": counts[F_NOT_SURE],
               "failed": counts[F_FAILED], "unrated": counts[F_UNRATED], "missing": counts[F_MISSING],
               "rated": counts[F_YES] + counts[F_NO] + counts[F_NOT_SURE],
               "not_yes": counts[F_NO] + counts[F_NOT_SURE] + counts[F_FAILED],
               "yes_rate": [counts[F_YES], n], "pct": rate_pct(counts[F_YES], n),
               "mean_gen_seconds": (sum(seconds) / len(seconds)) if seconds else None,
               "faces": faces}
        row["state"] = state_of(row)
        row["proven"] = row["state"] == PASS
        rows.append(row)

    # 보이는 변화마다 선택된 방법 (현재 버전의 통과한 셀 중에서)
    vc_out = {}
    for vc_id, vc in visible_changes.items():
        if vc_id not in tried_cache:
            tried_cache[vc_id] = faces_tried(vc_id, visible_changes, rated_faces, fits, face_inputs,
                                             region_status)
        mine = [r for r in rows if r["visible_change"] == vc_id and r["current"]]
        proven = [r for r in mine if r["proven"]]
        best = pick_chosen(proven)
        chosen = None
        if best is not None:
            chosen = {"cell": best["cell"], "version": best["version"], "method": best["method"],
                      "method_name_key": best["method_name_key"], "yes": best["yes"],
                      "faces_tried": best["faces_tried"], "pct": best["pct"],
                      "mean_gen_seconds": best["mean_gen_seconds"]}
        vc_out[vc_id] = {"visible_change": vc_id, "treatment": vc["treatment"],
                         "treatment_key": vc.get("treatment_key"), "name_key": vc.get("name_key"),
                         "face_ids": list(tried_cache[vc_id]),
                         "cells": [r["cell"] for r in mine], "proven_cells": [r["cell"] for r in proven],
                         "chosen": chosen}

    # 통과하지 못한 시술: 보이는 변화 중 선택된 방법이 하나도 없다
    by_treatment = {}
    for vc_id, v in vc_out.items():
        by_treatment.setdefault(v["treatment"], []).append(v["chosen"] is not None)
    not_proven = [t for t, flags in by_treatment.items() if not any(flags)]

    return {"pass_line": {"num": PASS_NUM, "den": PASS_DEN}, "cells": rows,
            "visible_changes": vc_out, "not_proven": not_proven}


def chosen_methods(summary):
    """요약 -> {vc id: 선택된 방법 id 또는 None}."""
    return {vc_id: (v["chosen"]["method"] if v["chosen"] else None)
            for vc_id, v in summary["visible_changes"].items()}


# ---------------- 파일에서 읽는 편의 함수 (백엔드용) ----------------

def face_status(registry_doc, visible_changes, root=None):
    """승인된 평가용 얼굴마다 얼굴 입력이 있는지, 보이는 변화마다 부위가 범위 안인지 본다 (읽기만).

    -> (face_inputs {얼굴 id: bool}, region_status {얼굴 id: {vc id: "ok" | "region_out_of_bounds"}})
    러너와 같은 방법(regions.check_region, 얼굴 입력 이미지 크기)으로 검사한다.
    """
    has, reg_status = {}, {}
    for face in registry.approved_rated_faces(registry_doc):
        fid = face["id"]
        has[fid] = face_input.face_input_exists(fid, root)
        if not has[fid]:
            continue
        fi = face_input.load_face_input(fid, root)
        reg_status[fid] = {vc_id: regions.check_region(vc, fi["landmarks"], fi["image"].shape[:2])["status"]
                           for vc_id, vc in visible_changes.items()}
    return has, reg_status


def summarize_from_root(root=None, *, config_dir=None, cells_path=None, registry_doc=None, registry_path=None,
                        ratings_path=None, skip_never_frozen=False):
    """데이터 루트와 설정 폴더에서 모두 읽어 요약을 계산한다 (아무것도 쓰지 않는다).

    root: 데이터 루트 (기본 sim/data). 평가 파일은 ratings_path 또는 paths.ratings_path(root).
    """
    vcs = config.load_visible_changes(config.config_path("visible_changes", config_dir))
    methods = config.load_methods(config.config_path("methods", config_dir), vcs)
    all_cells = cells_mod.load_cells(cells_mod.cells_path(cells_path, config_dir), vcs, methods)
    reg = registry_doc if registry_doc is not None else registry.load_registry(registry_path)
    records = manifest.load(root)
    rp = ratings_path if ratings_path is not None else paths.ratings_path(root)
    rdoc = ratings.load(path=rp, config_dir=config_dir)
    has, reg_status = face_status(reg, vcs, root)
    return summarize(registry_doc=reg, visible_changes=vcs, methods=methods, cells=all_cells, records=records,
                     ratings_doc=rdoc, face_inputs=has, region_status=reg_status,
                     skip_never_frozen=skip_never_frozen)

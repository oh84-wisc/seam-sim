"""얼굴 만들기 평가(eval)와 스모크 빌드(smoke) (스펙 "Eval and owner marking", "Live runs need the owner",
이야기 54, 55, 58, AC-23, AC-24, ADR 0015, ADR 0016).

명령은 builder/__main__.py 에 있다 (cd sim && ../.venv/bin/python -m builder smoke|eval|report ...).
여기에는 명령이 부르는 함수만 있다. 진짜 클라이언트는 여기서 만들지 않는다: 부르는 쪽(__main__)이 --live 일 때만
serve 와 같은 방법으로 만들어 넘긴다. --dry-run 은 dry_run_setup() 의 가짜(테스트 대역)만 쓴다.

== 평가 한 번 (run_eval) ==
sim/builder_eval.json 의 고정된 특징 조합(mix, 가상 FICTIONAL)마다 빌드 하나 -> 첫 후보를 고른다 ->
그 얼굴의 예시 그림 줄(T5 IllustrationQueue)을 끝까지 돌린다. 결과와 보고서는 아래 폴더에 쓴다.

== 폴더 (모두 <데이터 루트>/builder/ 아래. 기본 sim/data/builder/ 라서 git 이 무시한다) ==
  eval/<run id>/
      run.json                     실행 정보 (mode dry_run|live, 조합 파일과 sha256, 시작/끝 시각, 표 상태, 가상 여부)
      report.json, report.md       보고서 (compute_report). judge_owner_agreement 칸은 T11 표시 페이지가 채운다
      fixture/                     (dry-run 만) 가상 데이터 루트 (도형 얼굴, 설정, 평가 파일: simulator.fixture)
      fake_clients/                (dry-run 만) 가짜 클라이언트의 사용량 기록 (진짜 $20 / $30 기록과 따로)
      builds/<NN>-<mix id>/        빌드 하나 (NN = 01, 02, ...)
          build.json               조합, 고른 값, 빌드 결과 요약, 후보 목록, 고른 후보, 예시 그림 결과 (아래 모양)
          build-<build id>.json    빌드 기록 (builder.build_log 모양: 프롬프트, 도구 호출, 판정, 비용, 시간)
          candidates/<n>.json      후보 n: 장면, 고른 값, 장면마다 프롬프트, 시도, 코드 확인, 판정 전체와
                                   특징별 판정(trait_verdicts {특징: yes|no|not_in_frame})
          candidates/<n>-front.png, <n>-profile.png
                                   후보 원본 이미지 (띠 없음: 화면에 보일 때 label.original 띠를 붙여야 한다)
          store/                   고른 후보의 만든 얼굴 (builder.store 모양, 이 폴더가 그 저장소의 데이터 루트.
                                   진짜 계정 DB 에는 아무것도 적지 않는다):
                                   store/builder/accounts/<계정 키>/built/{front.png, profile.png, built_face.json,
                                   build_log.json, face_inputs/, illustrations/}
                                   illustrations/<시술>/<장면>/{illustration.png, original.png} (라벨 붙음, 통과한 것만),
                                   illustrations/queue.json (시술마다 시도 요약), illustrations/check_log.jsonl (시도마다 판정)
  smoke/<run id>/                  스모크 빌드 하나: smoke.json (요약), build-<build id>.json, candidates/ (위와 같은 모양)

build.json 모양:
  {format_version, index, mix_id, fictional, mode, pattern (dry-run 만), picks,
   build: {status, stop_reason, build_id, images_used, usd, usd_image, usd_haiku, seconds, turns, seed,
           log_file (이 폴더 기준), error_kind},
   candidates: [{candidate, scene_id, json, views: {front: 경로, profile: 경로}}],   (경로는 이 폴더 기준)
   picked: null | {candidate, built_face_id, store_root, illustrations_dir},
   pick_error: null | {kind, view, reason},
   illustrations: null | {seconds, usd, paused, queue_file, check_log, treatments: [
       {treatment, visible_change, state, reason_key, attempts: [{attempt, passed, reason, failed_conditions}],
        files: null | {장면: {illustration|original: 경로}}}]}}

== 보고서 숫자 (스펙 "Eval and owner marking") ==
  얼굴 확인 통과율: 자리(slot) = 빌드 기록에서 이미지 호출이 한 번 이상 있었던 (후보, 장면).
    first_try = 그 자리의 첫 판정이 시도 1 이고 통과. after_retry = 그 자리의 판정 중 하나라도 통과 (다시 만들기 포함).
  후보가 하나 이상인 빌드 수, 빌드당 후보 수, 빌드당 이미지, 빌드당 USD 와 분 (빌드만. 예시 그림은 따로).
  예시 그림 자동 확인 통과율: 작업(job) = 실제로 돈 시술 (ready 또는 failed_check).
    first_try = 시도 1 이 통과, after_retry = ready (다시 한 번 포함).

계정 id 는 가상 ("eval-<run id>-<NN>")이고 파일 이름에는 계정 키(해시)만 남는다. 키 값은 어디에도 쓰지 않는다.

== 주인 표시와 판정-주인 일치 (T11, 이야기 56-58) ==
표시 페이지(sim/viewer/marking.html, 경로는 simulator/marking_routes.py, 검토 모드만)가 주인의 답을
  eval/<run id>/marking/marks.json 에 쓴다 (실행 폴더 안이라 git 이 무시한다). 모양:
  {"format_version": 1, "shuffle_seed": int | null (예시 그림 목록을 섞는 시드, 처음 목록을 열 때 적는다),
   "traits": {"<후보 id>": {"marks": {특징: "yes"|"no"}, "changed_at", "changes"}},
   "illustrations": {"<예시 그림 id>": {"answer": "yes"|"no"|"not_sure", "note", "changed_at", "changes"}}}
  후보 id = "<빌드 폴더>_c<n>" (예: "05-mix-05_c1"). 예시 그림 id = "i-" + sha256(run id/폴더/시술)[:12]
  (어느 빌드인지, 어떤 방법인지 id 에서 알 수 없다).
- 특징 표시: 후보마다 고른 값 하나하나가 사진(정면과 측면을 함께 보고)에서 보이는지 예/아니오.
  판정 에이전트의 답(특징별) = 두 장면의 trait_verdicts 중 하나라도 "yes" 면 "yes", 아니면 "no"
  (not_in_frame 은 "보이지 않음" = no 로 센다).
- 예시 그림 평가: 자동 확인을 통과한(ready) 예시 그림마다 ADR 0001 의 한 질문, 예 / 아니오 / 잘 모르겠음.
  판정 에이전트의 답 = 자동 확인 결과 (통과 = yes).
- 일치(agreement_counts): 짝 (판정, 주인) 마다 주인이 not_sure 면 not_sure 로 따로 센다 (일치도 다름도 아님).
  나머지는 같으면 agree, 다르면 disagree. agreement_rate = agree / (agree + disagree).
  report.json 의 judge_owner_agreement 는 marks.json 이 있으면 거기서 계산하고, 없으면 예전 값을 그대로 둔다.
"""
import hashlib
import json
import os
import random
import secrets
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from builder import build as B
from builder import build_log as BL
from builder import face_check as FC
from builder import illustrations as IL
from builder import picks as P
from builder import store
from simulator import paths as sim_paths

FORMAT_VERSION = 1
APPROVED = "APPROVED"
MIXES_PATH = sim_paths.SIM_DIR / "builder_eval.json"
EVAL_FOLDER = ("builder", "eval")
SMOKE_FOLDER = ("builder", "smoke")
SMOKE_MAX_IMAGES = 12
MIN_MIXES, MAX_MIXES = 8, 12
DRY_RUN = "dry_run"
LIVE = "live"
# dry-run 빌드 대본 (가상): 조합 순서대로 돌아가며 쓴다
PATTERNS = ("pass", "retry", "none")
# dry-run 가짜 판정 규칙 (가상): 보이는 변화 id -> 시도마다 통과 여부. 없는 변화는 언제나 통과
DRY_JUDGE_RULES = {"P-03": (False, True), "P-07": (False, False)}
JUDGE_SLOT = {"traits": None, "illustrations": None, "filled_by": "T11 marking page",
              "note": "owner marks each pick and each auto-checked illustration blind; not sure is counted on its own"}
# 주인 표시 파일 (실행 폴더 안, git 무시)
MARKING_DIR = "marking"
MARKS_FILE = "marks.json"
MARKS_FORMAT = 1
TRAIT_ANSWERS = ("yes", "no")                  # 특징 표시: 보임 / 안 보임
RATING_ANSWERS = ("yes", "no", "not_sure")      # 예시 그림 평가 (ADR 0001)
MAX_NOTE_LEN = 2000
_MARKS_LOCK = threading.Lock()                  # 같은 서버의 두 요청이 marks.json 을 동시에 고치지 않게


class EvalError(ValueError):
    """조합 파일이나 실행 폴더가 잘못됐다 (명령은 시작하지 않는다)."""


# ---------------- 작은 도우미 ----------------
def _now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _write_json(path, obj):
    """JSON 을 안전하게 쓴다 (임시 파일 -> 바꿔 넣기)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _rate(num, den):
    """비율 (분모가 0 이면 None: 잴 것이 없었다)."""
    return round(num / float(den), 4) if den else None


def _mean(total, n):
    return round(total / float(n), 6) if n else None


def new_run_id():
    return "%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), secrets.token_hex(3))


def eval_root(data_root=None):
    """평가 실행 폴더들의 자리: <데이터 루트>/builder/eval (git 무시)."""
    return sim_paths.data_root(data_root).joinpath(*EVAL_FOLDER)


def smoke_root(data_root=None):
    """스모크 실행 폴더들의 자리: <데이터 루트>/builder/smoke (git 무시)."""
    return sim_paths.data_root(data_root).joinpath(*SMOKE_FOLDER)


# ---------------- 조합 파일 (sim/builder_eval.json) ----------------
def load_mixes(path=None, table=None):
    """고정된 특징 조합 목록을 읽고 검사한다. -> (문서, [{"id", "picks" (모든 특징, 정리됨), "seed"}]).

    가상 표시(fictional true)가 없거나, id 가 겹치거나, 값이 표에 없으면 EvalError."""
    path = Path(path) if path is not None else MIXES_PATH
    table = table if table is not None else P.load_table()
    try:
        doc = _read_json(path)
    except (OSError, ValueError) as e:
        raise EvalError("cannot read the mixes file %s (%s)" % (path, type(e).__name__))
    if not isinstance(doc, dict) or doc.get("fictional") is not True:
        raise EvalError("the mixes file must say \"fictional\": true")
    raw = doc.get("mixes")
    if not isinstance(raw, list) or not raw:
        raise EvalError("the mixes file needs a non-empty \"mixes\" list")
    out, seen = [], set()
    for i, m in enumerate(raw):
        if not isinstance(m, dict) or not isinstance(m.get("id"), str) or not m["id"]:
            raise EvalError("mixes[%d] needs an id" % i)
        if not store.BUILD_ID_RE.fullmatch(m["id"]):
            raise EvalError("mixes[%d].id may use only letters, digits, - and _" % i)
        if m["id"] in seen:
            raise EvalError("mix id %r appears twice" % m["id"])
        seen.add(m["id"])
        try:
            picks = P.normalise(m.get("picks") or {}, table)
        except P.PickError as e:
            raise EvalError("mix %s: %s" % (m["id"], e))
        seed = m.get("seed")
        if seed is not None and not (isinstance(seed, int) and not isinstance(seed, bool) and seed >= 0):
            raise EvalError("mix %s: seed must be a whole number" % m["id"])
        out.append({"id": m["id"], "picks": picks, "seed": 1000 + i if seed is None else seed})
    return doc, out


def missing_values(mixes, table=None):
    """조합들이 한 번도 쓰지 않은 값. -> {특징: [값 id]} (모두 쓰면 빈 dict)."""
    table = table if table is not None else P.load_table()
    used = {}
    for m in mixes:
        for tid, vid in m["picks"].items():
            used.setdefault(tid, set()).add(vid)
    out = {}
    for tid, t in table["traits"].items():
        miss = [v["id"] for v in t["values"] if v["id"] not in used.get(tid, set())]
        if miss:
            out[tid] = miss
    return out


# ---------------- 진짜 실행 전 확인 ----------------
def live_blockers(table, image_config):
    """진짜(--live) 실행을 막는 것들 (주인이 아직 승인하지 않은 것). -> [문장] (빈 목록이면 실행해도 된다)."""
    out = []
    if (table or {}).get("status") != APPROVED:
        out.append("sim/builder_config.json status is %r; the owner sets it to \"APPROVED\" after reading the pick "
                   "table (the live smoke test needs the approved table)" % (table or {}).get("status"))
    if (image_config or {}).get("status") != APPROVED:
        out.append("sim/image_config.json status is %r; the owner confirms the image model id (%s) and sets it to "
                   "\"APPROVED\"" % ((image_config or {}).get("status"), (image_config or {}).get("model")))
    max_images = ((table or {}).get("agent") or {}).get("max_images")
    if not (isinstance(max_images, int) and 1 <= max_images <= SMOKE_MAX_IMAGES):
        out.append("builder_config.json agent.max_images must be 1..%d (it is %r)" % (SMOKE_MAX_IMAGES, max_images))
    return out


# ---------------- 얼굴 확인 세기 (빌드 기록에서) ----------------
def face_check_counts(log):
    """빌드 기록 하나 -> {"slots", "first_try_passed", "after_retry_passed"} (모듈 설명의 정의)."""
    slots = []
    for p in log.get("prompts") or []:
        key = (p.get("candidate"), p.get("view"))
        if key not in slots:
            slots.append(key)
    first, passed = {}, set()
    for v in log.get("verdicts") or []:
        key = (v.get("candidate"), v.get("view"))
        if key not in first:
            # 그 자리의 첫 판정: 시도 1 이고 통과해야 "처음에 통과"
            first[key] = v.get("attempt") == 1 and bool(v.get("passed"))
        if v.get("passed"):
            passed.add(key)
    return {"slots": len(slots), "first_try_passed": sum(1 for k in slots if first.get(k)),
            "after_retry_passed": sum(1 for k in slots if k in passed)}


# ---------------- dry-run 가짜 (테스트 대역, 유료 호출 없음) ----------------
def _verdicts(view, traits, no=()):
    """모든 확인 항목과 모든 특징에 대한 가상 판정 (no 에 든 것만 no)."""
    return [{"item": i, "result": "no" if i in no else "yes", "reason": "FICTIONAL dry-run verdict"}
            for i in list(FC.items_for(view)) + list(traits)]


def dry_build_script(pattern, picks):
    """dry-run 빌드 Haiku 의 대본 (가상 응답 목록).

    pass : 후보 1 이 처음에 통과 -> 받아들임 -> finish. (이미지 2, 모델 호출 6)
    retry: 후보 1 정면이 한 번 실패(nose no) 뒤 통과, 측면 통과 -> 받아들임;
           후보 2 정면 통과, 측면이 한 번 실패(true_90_degrees no) 뒤 통과 -> 받아들임 -> finish. (이미지 6, 호출 15)
    none : 후보 1 정면이 세 번 모두 실패 -> 버림 -> finish. (이미지 3, 호출 8)
    """
    from agent import fake_client as F   # 테스트 대역은 dry-run 에서만 읽는다
    traits = list(picks)

    def T(name, **inp):
        return F.tool_use_response(name, inp)

    def report(c, view, no=()):
        return T("report_check", candidate=c, view=view, verdicts=_verdicts(view, traits, no))

    if pattern == "pass":
        return [T("generate_front", candidate=1), report(1, "front"), T("make_profile", candidate=1),
                report(1, "profile"), T("accept_candidate", candidate=1), T("finish")]
    if pattern == "retry":
        return [T("generate_front", candidate=1), report(1, "front", ("nose",)),
                T("generate_front", candidate=1, fix_line_id="trait_wrong"), report(1, "front"),
                T("make_profile", candidate=1), report(1, "profile"), T("accept_candidate", candidate=1),
                T("generate_front", candidate=2), report(2, "front"), T("make_profile", candidate=2),
                report(2, "profile", ("true_90_degrees",)),
                T("make_profile", candidate=2, fix_line_id="not_90_degrees"), report(2, "profile"),
                T("accept_candidate", candidate=2), T("finish")]
    if pattern == "none":
        return [T("generate_front", candidate=1), report(1, "front", ("nose",)),
                T("generate_front", candidate=1, fix_line_id="trait_wrong"), report(1, "front", ("nose",)),
                T("generate_front", candidate=1, fix_line_id="trait_wrong"), report(1, "front", ("nose",)),
                T("drop_candidate", candidate=1, reason_id="retries_used"), T("finish")]
    raise ValueError("unknown dry-run pattern %r" % (pattern,))


class DryRunJudge:
    """dry-run 의 가짜 예시 그림 판정 전송 (테스트 대역). 네트워크도 키도 쓰지 않는다.

    요청의 첫 글(보이는 변화 설명)로 어떤 변화인지 알아내고, DRY_JUDGE_RULES 의 시도 순서대로 답한다
    (P-03: 처음 no, 다시 하면 yes / P-07: 두 번 모두 no / 나머지: 언제나 yes). reset() 은 빌드마다 부른다."""

    IS_TEST_DOUBLE = True

    def __init__(self, change_texts, rules=None):
        self.change_texts = dict(change_texts)    # 설명 글 -> 보이는 변화 id
        self.rules = dict(DRY_JUDGE_RULES if rules is None else rules)
        self.seen = {}
        self.calls = 0

    def reset(self):
        self.seen = {}

    def create(self, **request):
        from agent import fake_client as F
        from builder import illustration_check as IC
        self.calls += 1
        try:
            text = request["messages"][0]["content"][0]["text"]
        except (KeyError, IndexError, TypeError):
            text = ""
        vc = self.change_texts.get(text)
        n = self.seen.get(vc, 0)
        self.seen[vc] = n + 1
        rule = self.rules.get(vc)
        ok = True if rule is None else bool(rule[min(n, len(rule) - 1)])
        return F.json_response({"conditions": [
            {"id": cid, "answer": "yes" if ok or i > 0 else "no", "reason": "FICTIONAL dry-run judge"}
            for i, cid in enumerate(IC.CONDITION_IDS)]})

    def count_tokens(self, **request):
        from agent import fake_client as F
        return F.token_count(100)


def dry_run_setup(run_dir):
    """dry-run 의 가짜 클라이언트 묶음 (유료 호출 없음, 키를 읽지 않음).

    run_dir/fixture 에 가상 데이터 루트(도형 얼굴, 설정, 평가 파일)를 만들고 그 샘플 얼굴 입력을 가짜 후보 이미지로 쓴다.
    - 빌드 Haiku: 빌드마다 새 FakeTransport(dry_build_script(...)) 를 넣은 기존 ModelClient.
    - 이미지: 빌드마다 새 commands.sample_face_image_transport (FakeImageTransport 하위) 를 넣은 ImageClient.
    - 검출기: commands.nearest_face_detector (저장된 가상 랜드마크, 모델 없음).
    - 예시 그림: 가짜 방법 methods/fake.py (allow_fake), 판정은 DryRunJudge.
    사용량 기록은 run_dir/fake_clients/ 에 따로 둔다 (진짜 상한 기록을 건드리지 않는다)."""
    from agent import fake_client as F
    from agent import model_client, settings as agent_settings
    from builder import illustration_check as IC
    from imagegen import client as image_mod
    from simulator import cells as cells_mod
    from simulator import commands, config, fixture, summary

    run_dir = Path(run_dir)
    info = fixture.build(run_dir / "fixture", "full")
    root, config_dir = Path(info["root"]), Path(info["config_dir"])
    faces = commands.fake_sample_faces(root, info["registry_path"])
    detector = commands.nearest_face_detector(faces)
    fake_root = run_dir / "fake_clients"
    agent_cfg = agent_settings.load_agent_config()
    image_cfg = image_mod.load_image_config()
    vcs = config.load_visible_changes(config.config_path("visible_changes", config_dir))
    real_methods = config.load_methods(config.config_path("methods", config_dir), vcs)
    fake_methods = {mid: dict(commands.FAKE_METHOD_ENTRY, name_key=e.get("name_key"))
                    for mid, e in real_methods.items()}
    strings = config.load_strings()
    judge_transport = DryRunJudge({IC.change_text(vid, vc, strings): vid for vid, vc in vcs.items()})
    summ = summary.summarize_from_root(root, config_dir=config_dir, registry_path=info["registry_path"],
                                       ratings_path=info["ratings_path"], skip_never_frozen=True)

    def clients_for(index, mix):
        # 빌드마다 새 대본과 새 이미지 전송 (빌드끼리 섞이지 않게: 같은 조합이면 언제나 같은 결과)
        pattern = PATTERNS[(index - 1) % len(PATTERNS)]
        mc = model_client.ModelClient(F.FakeTransport(dry_build_script(pattern, mix["picks"])),
                                      data_root=fake_root, config=agent_cfg)
        ic = image_mod.ImageClient(commands.sample_face_image_transport(faces), data_root=fake_root,
                                   config=image_cfg)
        return mc, ic, pattern

    return {
        "mode": DRY_RUN,
        "fictional": True,
        "clients_for": clients_for,
        "judge_client": model_client.ModelClient(judge_transport, data_root=fake_root, config=agent_cfg),
        "judge_reset": judge_transport.reset,
        "detector": detector,
        "face_settings": config.load_settings(config.config_path("settings", config_dir)),
        "chosen": IL.chosen_from_summary(summ),
        "cells": cells_mod.load_cells(cells_mod.cells_path(None, config_dir), vcs, real_methods),
        "queue_options": {"config_dir": config_dir, "methods": fake_methods, "allow_fake": True},
    }


def live_setup(chat_client, image_client, detector, data_root=None):
    """--live 의 클라이언트 묶음. 클라이언트는 부르는 쪽(__main__)이 serve 와 같은 방법으로 만들어 넘긴다.
    선택된 방법과 셀은 그 데이터 루트의 진짜 설정과 평가 파일에서 (서버의 예시 그림 줄과 같다)."""
    from simulator import backend, config
    from simulator import cells as cells_mod
    from simulator import summary
    rp = backend.resolve_paths(data_root)
    config_dir = rp["config_dir"]
    vcs = config.load_visible_changes(config.config_path("visible_changes", config_dir))
    methods = config.load_methods(config.config_path("methods", config_dir), vcs)
    summ = summary.summarize_from_root(rp["data_root"], config_dir=config_dir, cells_path=rp["cells_path"],
                                       registry_path=rp["registry_path"], ratings_path=rp["ratings_path"],
                                       skip_never_frozen=True)
    return {
        "mode": LIVE,
        "fictional": False,
        "clients_for": lambda index, mix: (chat_client, image_client, None),
        "judge_client": chat_client,
        "judge_reset": None,
        "detector": detector,
        "face_settings": config.load_settings(config.config_path("settings", config_dir)),
        "chosen": IL.chosen_from_summary(summ),
        "cells": cells_mod.load_cells(cells_mod.cells_path(rp["cells_path"], config_dir), vcs, methods),
        "queue_options": {"config_dir": config_dir},
    }


# ---------------- 빌드 하나 ----------------
def _trait_verdicts(verdicts, traits):
    return {v["item"]: v["result"] for v in verdicts or [] if v.get("item") in traits}


def write_candidates(folder, result, picks):
    """받아들인 후보마다 원본 PNG 두 장과 JSON 하나 (표시 페이지 T11 이 읽는다). -> build.json 의 후보 목록."""
    folder = Path(folder) / "candidates"
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for c in result.candidates:
        n = c["candidate"]
        views, doc_views = {}, {}
        for view in store.VIEWS:
            v = c[view]
            name = "%d-%s.png" % (n, view)
            (folder / name).write_bytes(v["png"])
            views[view] = "candidates/" + name
            doc_views[view] = {"file": name, "sha256": v["sha256"], "prompt": v["prompt"], "attempt": v["attempt"],
                               "code_check": v["code_check"], "verdicts": v["verdicts"],
                               "trait_verdicts": _trait_verdicts(v["verdicts"], picks)}
        _write_json(folder / ("%d.json" % n), {
            "candidate": n, "scene_id": c["scene_id"], "picks": dict(picks), "views": doc_views,
            "label_key": c.get("label_key"), "label_applied": False,
            "note": "raw images without the label strip; add label.original before showing them"})
        out.append({"candidate": n, "scene_id": c["scene_id"], "json": "candidates/%d.json" % n, "views": views})
    return out


def _illustration_summary(bf, build_dir, seconds, usd):
    """줄을 다 돈 뒤 queue.json 에서 시술마다 결과를 모은다 (경로는 빌드 폴더 기준)."""
    ill_dir = Path(bf["illustrations_dir"])
    doc = _read_json(ill_dir / IL.STATE_FILE)
    rel = os.path.relpath(ill_dir, build_dir)
    items = []
    for tid, t in doc["treatments"].items():
        files = None
        if t.get("state") == IL.READY and t.get("files"):
            files = {view: {kind: "%s/%s" % (rel, p) for kind, p in kinds.items()}
                     for view, kinds in t["files"].items()}
        items.append({"treatment": tid, "visible_change": t.get("visible_change"), "state": t.get("state"),
                      "reason_key": t.get("reason_key"),
                      "attempts": [{"attempt": a.get("attempt"), "passed": bool(a.get("passed")),
                                    "reason": a.get("reason"), "failed_conditions": a.get("failed_conditions")}
                                   for a in t.get("attempts") or []],
                      "files": files})
    return {"seconds": round(seconds, 3), "usd": round(usd, 6), "paused": doc.get("paused"),
            "queue_file": "%s/%s" % (rel, IL.STATE_FILE), "check_log": "%s/%s" % (rel, IL.LOG_FILE),
            "treatments": items}


def _spent(client):
    try:
        return float(client.spent_usd())
    except Exception:  # noqa: BLE001 (기록을 읽을 수 없으면 0 으로 센다: 보고서 숫자만)
        return 0.0


def run_one(index, mix, setup, build_dir, table, run_id, illustrations=True):
    """조합 하나 = 빌드 하나 -> (첫 후보를 고르고) 예시 그림 줄을 끝까지. build.json 을 쓰고 그 dict 를 돌려준다."""
    build_dir = Path(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    mc, ic, pattern = setup["clients_for"](index, mix)
    doc = {"format_version": FORMAT_VERSION, "index": index, "mix_id": mix["id"], "fictional": setup["fictional"],
           "mode": setup["mode"], "pattern": pattern, "picks": mix["picks"], "build": None, "candidates": [],
           "picked": None, "pick_error": None, "illustrations": None}
    try:
        result = B.run_build(mix["picks"], model_client=mc, image_client=ic, detector=setup["detector"],
                             config=table, face_settings=setup["face_settings"], seed=mix["seed"],
                             log_dir=build_dir, log_meta={"eval_run": run_id, "mix_id": mix["id"]})
    except Exception as e:  # noqa: BLE001 (뜻밖의 오류: 기록은 run_build 가 이미 썼다. 다음 조합으로 간다)
        logs = sorted(build_dir.glob("build-*.json"))
        doc["build"] = {"status": "failed", "stop_reason": "unexpected_error", "error_kind": type(e).__name__,
                        "log_file": logs[-1].name if logs else None, "images_used": None, "usd": None,
                        "usd_image": None, "usd_haiku": None, "seconds": None, "turns": None, "build_id": None,
                        "seed": mix["seed"]}
        _write_json(build_dir / "build.json", doc)
        return doc
    doc["build"] = {"status": result.status, "stop_reason": result.stop_reason, "build_id": result.build_id,
                    "images_used": result.images_used, "usd": result.usd, "usd_image": result.usd_image,
                    "usd_haiku": result.usd_haiku, "seconds": result.seconds, "turns": result.turns,
                    "seed": result.seed, "log_file": Path(result.log_path).name, "error_kind": result.error_kind}
    doc["candidates"] = write_candidates(build_dir, result, mix["picks"])
    if illustrations and result.candidates:
        first = result.candidates[0]
        account = "eval-%s-%02d" % (run_id, index)   # 가상 계정 id (계정 DB 에는 넣지 않는다)
        try:
            bf = store.save_built_face(account, first, mix["picks"], result.log_path, detector=setup["detector"],
                                       face_settings=setup["face_settings"], table=table,
                                       root=build_dir / "store")
        except store.FaceInputRejected as e:
            doc["pick_error"] = {"kind": "face_input", "view": e.view, "reason": e.reason}
        else:
            doc["picked"] = {"candidate": first["candidate"], "built_face_id": bf["built_face_id"],
                             "store_root": "store",
                             "illustrations_dir": os.path.relpath(bf["illustrations_dir"], build_dir)}
            if setup.get("judge_reset"):
                setup["judge_reset"]()
            q = IL.IllustrationQueue(bf, chosen=setup["chosen"], cells=setup["cells"],
                                     model_client=setup["judge_client"], detector=setup["detector"],
                                     **setup["queue_options"])
            spent0, t0 = _spent(setup["judge_client"]), time.monotonic()
            try:
                # 대기열을 이 스레드에서 끝까지 돈다 (멈춤 = 상한이나 worker 없음이면 거기서 끝)
                q.run()
            finally:
                q.close()
            doc["illustrations"] = _illustration_summary(bf, build_dir, time.monotonic() - t0,
                                                         _spent(setup["judge_client"]) - spent0)
    _write_json(build_dir / "build.json", doc)
    return doc


# ---------------- 평가 실행 ----------------
def _sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_eval(setup, *, data_root=None, mixes_path=None, only=None, table=None, run_dir=None, run_id=None,
             say=print):
    """평가 한 번. setup = dry_run_setup() 또는 live_setup() 결과. -> (run_dir, report).

    setup 이 dry-run 이면 run_dir 은 dry_run_setup 에 준 그 폴더여야 한다 (fixture/ 가 그 안에 있다)."""
    table = table if table is not None else P.load_table()
    mixes_path = Path(mixes_path) if mixes_path is not None else MIXES_PATH
    _, mixes = load_mixes(mixes_path, table)
    if only:
        unknown = [m for m in only if m not in {x["id"] for x in mixes}]
        if unknown:
            raise EvalError("unknown mix id(s): %s" % ", ".join(unknown))
        mixes = [m for m in mixes if m["id"] in only]
    run_id = run_id or new_run_id()
    run_dir = Path(run_dir) if run_dir is not None else eval_root(data_root) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    run = {"format_version": FORMAT_VERSION, "kind": "eval", "run_id": run_id, "mode": setup["mode"],
           "fictional": setup["fictional"], "started_at": _now(), "finished_at": None,
           "mixes_file": str(mixes_path), "mixes_sha256": _sha256_file(mixes_path),
           "mix_ids": [m["id"] for m in mixes], "table_status": table.get("status"), "stopped_early": None}
    _write_json(run_dir / "run.json", run)
    for i, mix in enumerate(mixes, start=1):
        say("build %d/%d: mix %s ..." % (i, len(mixes), mix["id"]))
        doc = run_one(i, mix, setup, run_dir / "builds" / ("%02d-%s" % (i, mix["id"])), table, run_id)
        b = doc["build"]
        ill = doc["illustrations"]
        say("  %s (%s), images %s, usd %s, %s s; illustrations: %s" % (
            b["status"], b["stop_reason"], b["images_used"], b["usd"], b["seconds"],
            "none" if ill is None else ", ".join("%s %s" % (t["treatment"], t["state"]) for t in ill["treatments"])))
        if b["status"] == "budget_reached":
            # 상한에 닿았다: 남은 빌드는 돌리지 않는다 (상한이 풀리면 다시 실행)
            run["stopped_early"] = "budget_reached"
            say("stopped: a cost cap was reached; the remaining mixes were not built")
            break
    run["finished_at"] = _now()
    _write_json(run_dir / "run.json", run)
    report = write_report(run_dir)
    return run_dir, report


# ---------------- 보고서 ----------------
def build_dirs(run_dir):
    folder = Path(run_dir) / "builds"
    return sorted(p for p in folder.iterdir() if (p / "build.json").is_file()) if folder.is_dir() else []


def compute_report(run_dir):
    """실행 폴더의 파일(build.json, 빌드 기록, queue.json 요약)만 읽어서 보고서 숫자를 계산한다 (호출 없음)."""
    run_dir = Path(run_dir)
    run = _read_json(run_dir / "run.json") if (run_dir / "run.json").is_file() else {}
    per, fc_tot = [], {"slots": 0, "first_try_passed": 0, "after_retry_passed": 0}
    n = with_cand = cands = images = 0
    usd = usd_img = usd_hai = secs = 0.0
    ill_builds = jobs = ill_first = ill_ready = ill_failed = ill_unfinished = 0
    ill_usd = ill_secs = 0.0
    for d in build_dirs(run_dir):
        doc = _read_json(d / "build.json")
        b = doc["build"] or {}
        n += 1
        log = None
        if b.get("log_file") and (d / b["log_file"]).is_file():
            log = BL.read_log(d / b["log_file"])
        fc = face_check_counts(log) if log else {"slots": 0, "first_try_passed": 0, "after_retry_passed": 0}
        for k in fc_tot:
            fc_tot[k] += fc[k]
        nc = len(doc.get("candidates") or [])
        cands += nc
        with_cand += 1 if nc else 0
        images += int(b.get("images_used") or 0)
        usd += float(b.get("usd") or 0.0)
        usd_img += float(b.get("usd_image") or 0.0)
        usd_hai += float(b.get("usd_haiku") or 0.0)
        secs += float(b.get("seconds") or 0.0)
        row_ill = None
        ill = doc.get("illustrations")
        if ill is not None:
            ill_builds += 1
            ill_usd += float(ill.get("usd") or 0.0)
            ill_secs += float(ill.get("seconds") or 0.0)
            r = {"jobs": 0, "first_try_passed": 0, "ready": 0, "failed_check": 0, "unfinished": 0}
            for t in ill["treatments"]:
                if t["state"] in (IL.READY, IL.FAILED_CHECK):
                    r["jobs"] += 1
                    r["first_try_passed"] += 1 if t["attempts"] and t["attempts"][0]["passed"] else 0
                    r["ready" if t["state"] == IL.READY else "failed_check"] += 1
                elif t["state"] == IL.MAKING:
                    r["unfinished"] += 1   # 멈춘 줄에 남은 작업 (통과율에 넣지 않는다)
            jobs += r["jobs"]
            ill_first += r["first_try_passed"]
            ill_ready += r["ready"]
            ill_failed += r["failed_check"]
            ill_unfinished += r["unfinished"]
            row_ill = dict(r, paused=ill.get("paused"), seconds=ill.get("seconds"), usd=ill.get("usd"))
        per.append({"index": doc.get("index"), "mix_id": doc.get("mix_id"), "folder": d.name,
                    "pattern": doc.get("pattern"), "status": b.get("status"), "stop_reason": b.get("stop_reason"),
                    "candidates": nc, "images": b.get("images_used"), "usd": b.get("usd"),
                    "minutes": round(float(b.get("seconds") or 0.0) / 60.0, 4), "face_check": fc,
                    "picked_candidate": (doc.get("picked") or {}).get("candidate"),
                    "pick_error": doc.get("pick_error"), "illustrations": row_ill})
    old = {}
    if (run_dir / "report.json").is_file():
        try:
            old = _read_json(run_dir / "report.json")
        except (OSError, ValueError):
            old = {}
    return {
        "format_version": FORMAT_VERSION,
        "run_id": run.get("run_id", run_dir.name),
        "mode": run.get("mode"),
        "fictional": run.get("fictional"),
        "computed_at": _now(),
        "stopped_early": run.get("stopped_early"),
        "builds": n,
        "face_check": dict(fc_tot, first_try_pass_rate=_rate(fc_tot["first_try_passed"], fc_tot["slots"]),
                           after_retry_pass_rate=_rate(fc_tot["after_retry_passed"], fc_tot["slots"])),
        "builds_with_candidate": {"count": with_cand, "rate": _rate(with_cand, n)},
        "candidates": {"total": cands, "per_build": _mean(cands, n)},
        "images": {"total": images, "per_build": _mean(images, n)},
        "usd": {"total": round(usd, 6), "per_build": _mean(usd, n), "image_per_build": _mean(usd_img, n),
                "haiku_per_build": _mean(usd_hai, n)},
        "minutes": {"total": round(secs / 60.0, 4), "per_build": _mean(secs / 60.0, n)},
        "illustrations": {"builds": ill_builds, "jobs": jobs, "first_try_passed": ill_first,
                          "after_retry_passed": ill_ready, "failed_check": ill_failed, "unfinished": ill_unfinished,
                          "first_try_pass_rate": _rate(ill_first, jobs), "after_retry_pass_rate": _rate(ill_ready, jobs),
                          "usd_total": round(ill_usd, 6), "usd_per_build": _mean(ill_usd, ill_builds),
                          "minutes_total": round(ill_secs / 60.0, 4),
                          "minutes_per_build": _mean(ill_secs / 60.0, ill_builds)},
        # T11 표시 페이지가 채우는 칸: marks.json 이 있으면 거기서 계산, 없으면 예전 값을 그대로 둔다
        "judge_owner_agreement": (judge_owner_agreement(run_dir) or old.get("judge_owner_agreement")
                                  or dict(JUDGE_SLOT)),
        "per_build": per,
    }


def _pct(v):
    return "-" if v is None else "%.1f%%" % (100.0 * v)


def report_markdown(r):
    """보고서 숫자를 짧은 Markdown 으로 (주인이 읽는다)."""
    fc, ill = r["face_check"], r["illustrations"]
    lines = [
        "# Face builder eval %s" % r["run_id"], "",
        "Mode: %s%s. Builds: %d.%s" % (r["mode"], " (FICTIONAL fakes, no paid call)" if r["fictional"] else "",
                                      r["builds"], " Stopped early: %s." % r["stopped_early"]
                                      if r["stopped_early"] else ""), "",
        "| Number | Value |", "| --- | --- |",
        "| Face check first-try pass rate | %s (%d of %d views) |" % (_pct(fc["first_try_pass_rate"]),
                                                                    fc["first_try_passed"], fc["slots"]),
        "| Face check after-retry pass rate | %s (%d of %d views) |" % (_pct(fc["after_retry_pass_rate"]),
                                                                      fc["after_retry_passed"], fc["slots"]),
        "| Builds with at least one candidate | %d of %d |" % (r["builds_with_candidate"]["count"], r["builds"]),
        "| Candidates per build | %s |" % r["candidates"]["per_build"],
        "| Images per build | %s |" % r["images"]["per_build"],
        "| USD per build (build only) | %s |" % r["usd"]["per_build"],
        "| Minutes per build (build only) | %s |" % r["minutes"]["per_build"],
        "| Illustration auto-check first-try pass rate | %s (%d of %d) |" % (_pct(ill["first_try_pass_rate"]),
                                                                            ill["first_try_passed"], ill["jobs"]),
        "| Illustration auto-check after-retry pass rate | %s (%d of %d) |" % (
            _pct(ill["after_retry_pass_rate"]), ill["after_retry_passed"], ill["jobs"]),
        "| Illustration USD / minutes per picked face | %s / %s |" % (ill["usd_per_build"],
                                                                     ill["minutes_per_build"]),
    ] + _agreement_lines(r.get("judge_owner_agreement")) + [
        "",
        "| # | Mix | Status | Candidates | Images | USD | Min | Illustrations (ready / jobs) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for p in r["per_build"]:
        i = p["illustrations"]
        lines.append("| %s | %s | %s | %d | %s | %s | %s | %s |" % (
            p["index"], p["mix_id"], p["status"], p["candidates"], p["images"], p["usd"], p["minutes"],
            "-" if i is None else "%d / %d" % (i["ready"], i["jobs"])))
    return "\n".join(lines) + "\n"


def write_report(run_dir):
    """report.json 과 report.md 를 (다시) 쓴다. -> 보고서 dict."""
    r = compute_report(run_dir)
    _write_json(Path(run_dir) / "report.json", r)
    (Path(run_dir) / "report.md").write_text(report_markdown(r), encoding="utf-8")
    return r


# ---------------- 주인 표시 (T11) ----------------
def _agreement_lines(a):
    """보고서 Markdown 의 판정-주인 일치 줄 (아직 표시가 없으면 한 줄 안내)."""
    if not a or (a.get("traits") is None and a.get("illustrations") is None):
        return ["| Judge-owner agreement | not marked yet (marking page, review mode) |"]
    out = []
    for name, key in (("traits (picks visible)", "traits"), ("illustrations (ADR 0001)", "illustrations")):
        x = a.get(key)
        if not isinstance(x, dict):
            out.append("| Judge-owner agreement, %s | not marked yet |" % name)
            continue
        out.append("| Judge-owner agreement, %s | %s (agree %d, disagree %d, not sure %d, %d of %d marked) |" % (
            name, _pct(x.get("agreement_rate")), x.get("agree", 0), x.get("disagree", 0), x.get("not_sure", 0),
            x.get("marked", 0), x.get("total", 0)))
    return out


def marks_path(run_dir):
    """주인 표시 파일: <실행 폴더>/marking/marks.json (git 무시)."""
    return Path(run_dir) / MARKING_DIR / MARKS_FILE


def empty_marks():
    return {"format_version": MARKS_FORMAT, "shuffle_seed": None, "traits": {}, "illustrations": {}}


def load_marks(run_dir):
    """marks.json 을 읽는다 (없으면 빈 모양). 모양이 틀리면 EvalError (파일은 고치지 않는다)."""
    p = marks_path(run_dir)
    if not p.is_file():
        return empty_marks()
    try:
        doc = _read_json(p)
    except (OSError, ValueError) as e:
        raise EvalError("cannot read the marks file %s (%s)" % (p, type(e).__name__))
    if (not isinstance(doc, dict) or doc.get("format_version") != MARKS_FORMAT
            or not isinstance(doc.get("traits"), dict) or not isinstance(doc.get("illustrations"), dict)):
        raise EvalError("the marks file %s has the wrong shape" % p)
    return doc


def _build_docs(run_dir):
    """(빌드 폴더, build.json) 목록, 폴더 순서대로."""
    return [(d, _read_json(d / "build.json")) for d in build_dirs(run_dir)]


def _inside(path, base):
    """path 가 base 안의 파일이면 그 Path, 아니면 None (build.json 의 경로를 그대로 믿지 않는다)."""
    p = Path(path).resolve()
    b = Path(base).resolve()
    return p if b in p.parents and p.is_file() else None


def _judge_trait(front, profile):
    """두 장면의 특징 판정 -> 보이는지 (하나라도 yes 면 yes, 아니면 no. not_in_frame 은 보이지 않음)."""
    return "yes" if "yes" in (front, profile) else "no"


def marking_candidates(run_dir, table=None):
    """표시할 후보 전부 (빌드 순서, 후보 순서). 판정 에이전트의 답(judge)도 들어 있다: 밖으로 보낼 때
    표시하지 않은 후보에서는 부르는 쪽(marking_routes)이 judge 를 빼야 한다.

    -> [{"id", "folder", "index", "mix_id", "candidate", "scene_id", "picks": [{"trait", "value", "trait_key",
         "value_key"}], "images": {장면: Path}, "judge": {특징: {"front", "profile", "visible"}}}]"""
    table = table if table is not None else P.load_table()
    out = []
    for d, doc in _build_docs(run_dir):
        for c in doc.get("candidates") or []:
            cj_path = _inside(d / c["json"], d)
            if cj_path is None:
                continue
            cj = _read_json(cj_path)
            images = {}
            for view in store.VIEWS:
                rel = (c.get("views") or {}).get(view)
                images[view] = _inside(d / rel, d) if rel else None
            if any(v is None for v in images.values()):
                continue   # 그림이 빠진 후보는 표시할 수 없다
            picks, judge = [], {}
            views = cj.get("views") or {}
            for tid, vid in (cj.get("picks") or {}).items():
                trait = table["traits"].get(tid) or {}
                try:
                    value_key = P.value_entry(table, tid, vid).get("name_key")
                except Exception:  # noqa: BLE001 (표가 바뀌어 값이 없으면 기본 키 모양)
                    value_key = None
                picks.append({"trait": tid, "value": vid,
                              "trait_key": trait.get("name_key") or "builder.trait.%s" % tid,
                              "value_key": value_key or "builder.value.%s.%s" % (tid, vid)})
                f = (views.get("front") or {}).get("trait_verdicts", {}).get(tid)
                p = (views.get("profile") or {}).get("trait_verdicts", {}).get(tid)
                judge[tid] = {"front": f, "profile": p, "visible": _judge_trait(f, p)}
            out.append({"id": "%s_c%d" % (d.name, int(c["candidate"])), "folder": d.name,
                        "index": doc.get("index"), "mix_id": doc.get("mix_id"), "candidate": int(c["candidate"]),
                        "scene_id": c.get("scene_id"), "picks": picks, "images": images, "judge": judge})
    return out


def illustration_id(run_id, folder, treatment):
    """예시 그림 id: 빌드도 방법도 알 수 없는 짧은 해시."""
    return "i-" + hashlib.sha256(("%s/%s/%s" % (run_id, folder, treatment)).encode("utf-8")).hexdigest()[:12]


def _run_id(run_dir):
    p = Path(run_dir) / "run.json"
    try:
        return _read_json(p).get("run_id") or Path(run_dir).name
    except (OSError, ValueError):
        return Path(run_dir).name


def marking_illustrations(run_dir):
    """평가할 예시 그림 전부 = 자동 확인을 통과한(ready) 것 (폴더 순서, 섞기 전). judge 는 자동 확인 결과:
    밖으로 보낼 때 평가하지 않은 항목에서는 부르는 쪽이 빼야 한다.

    -> [{"id", "folder", "treatment", "visible_change", "images": {장면: {"original"|"illustration": Path}},
         "judge": {"passed", "answer" yes|no, "attempts": [{attempt, passed, failed_conditions}]}}]"""
    run_dir = Path(run_dir)
    run_id = _run_id(run_dir)
    out = []
    for d, doc in _build_docs(run_dir):
        ill = doc.get("illustrations") or {}
        for t in ill.get("treatments") or []:
            if t.get("state") != IL.READY or not t.get("files"):
                continue
            images = {}
            for view, kinds in t["files"].items():
                images[view] = {k: _inside(d / rel, d) for k, rel in kinds.items() if k in ("original", "illustration")}
            if not images or any(len(v) != 2 or None in v.values() for v in images.values()):
                continue
            attempts = [{"attempt": a.get("attempt"), "passed": bool(a.get("passed")),
                         "failed_conditions": a.get("failed_conditions") or []} for a in t.get("attempts") or []]
            passed = True   # ready = 자동 확인 통과
            out.append({"id": illustration_id(run_id, d.name, t["treatment"]), "folder": d.name,
                        "treatment": t["treatment"], "visible_change": t.get("visible_change"), "images": images,
                        "judge": {"passed": passed, "answer": "yes" if passed else "no", "attempts": attempts}})
    return out


def shuffle_seed(run_dir):
    """예시 그림 목록을 섞는 시드. 처음 부를 때 새로 만들어 marks.json 에 적고, 그 뒤로는 언제나 그 값."""
    with _MARKS_LOCK:
        doc = load_marks(run_dir)
        if doc.get("shuffle_seed") is None:
            doc["shuffle_seed"] = secrets.randbelow(2 ** 31)
            _write_json(marks_path(run_dir), doc)
        return doc["shuffle_seed"]


def shuffled_illustrations(run_dir):
    """평가할 예시 그림을 저장된 시드로 섞은 순서 (같은 실행 폴더 -> 언제나 같은 순서)."""
    items = marking_illustrations(run_dir)
    random.Random(shuffle_seed(run_dir)).shuffle(items)
    return items


def _entry(old, fields):
    """새 표시 항목 (바꿀 때마다 changes 가 1 늘어난다)."""
    return dict(fields, changed_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                changes=(old or {}).get("changes", 0) + 1)


def save_trait_marks(run_dir, candidate_id, marks, table=None):
    """후보 하나의 특징 표시를 저장한다. marks = {특징: yes|no}, 그 후보의 고른 값 전부 (하나도 빠지면 안 된다).
    -> 저장한 항목. 모르는 후보 -> KeyError, 잘못된 표시 -> ValueError (파일은 그대로). 저장 뒤 보고서를 다시 쓴다."""
    items = {c["id"]: c for c in marking_candidates(run_dir, table)}
    if candidate_id not in items:
        raise KeyError(candidate_id)
    traits = [p["trait"] for p in items[candidate_id]["picks"]]
    if (not isinstance(marks, dict) or sorted(marks) != sorted(traits)
            or any(marks[t] not in TRAIT_ANSWERS for t in traits)):
        raise ValueError("marks must give yes or no for every pick")
    with _MARKS_LOCK:
        doc = load_marks(run_dir)
        doc["traits"][candidate_id] = _entry(doc["traits"].get(candidate_id),
                                             {"marks": {t: marks[t] for t in traits}})
        _write_json(marks_path(run_dir), doc)
        write_report(run_dir)
        return doc["traits"][candidate_id]


def save_illustration_rating(run_dir, item_id, answer, note=""):
    """예시 그림 하나의 평가를 저장한다 (yes / no / not_sure + 메모). -> 저장한 항목.
    모르는 id -> KeyError, 잘못된 답이나 메모 -> ValueError (파일은 그대로). 저장 뒤 보고서를 다시 쓴다."""
    ids = {i["id"] for i in marking_illustrations(run_dir)}
    if item_id not in ids:
        raise KeyError(item_id)
    if answer not in RATING_ANSWERS:
        raise ValueError("answer must be one of %s" % (RATING_ANSWERS,))
    note = "" if note is None else note
    if not isinstance(note, str) or len(note) > MAX_NOTE_LEN:
        raise ValueError("note must be text of at most %d characters" % MAX_NOTE_LEN)
    with _MARKS_LOCK:
        doc = load_marks(run_dir)
        doc["illustrations"][item_id] = _entry(doc["illustrations"].get(item_id), {"answer": answer, "note": note})
        _write_json(marks_path(run_dir), doc)
        write_report(run_dir)
        return doc["illustrations"][item_id]


def agreement_counts(pairs, total):
    """짝 [(판정 yes|no, 주인 yes|no|not_sure)] -> 일치 숫자. 주인의 not_sure 는 따로 센다.

    -> {"total" (표시할 수 있는 수), "marked", "unmarked", "agree", "disagree", "not_sure",
        "agreement_rate" (= agree / (agree + disagree), 없으면 None), "not_sure_rate" (= not_sure / marked),
        "matrix": {"judge_yes"|"judge_no": {"owner_yes", "owner_no", "owner_not_sure"}}}"""
    matrix = {j: {"owner_yes": 0, "owner_no": 0, "owner_not_sure": 0} for j in ("judge_yes", "judge_no")}
    agree = disagree = not_sure = 0
    for judge, owner in pairs:
        matrix["judge_" + judge]["owner_" + owner] += 1
        if owner == "not_sure":
            not_sure += 1
        elif owner == judge:
            agree += 1
        else:
            disagree += 1
    marked = len(pairs)
    return {"total": total, "marked": marked, "unmarked": total - marked, "agree": agree, "disagree": disagree,
            "not_sure": not_sure, "agreement_rate": _rate(agree, agree + disagree),
            "not_sure_rate": _rate(not_sure, marked), "matrix": matrix}


def judge_owner_agreement(run_dir, table=None):
    """marks.json 이 있으면 판정-주인 일치를 계산한다 (없으면 None: 보고서는 예전 값을 둔다).

    traits: 짝 = (표시한 후보, 고른 특징). illustrations: 짝 = 평가한 예시 그림. 아무것도 표시하지 않았으면 그 칸은 None."""
    run_dir = Path(run_dir)
    if not marks_path(run_dir).is_file():
        return None
    doc = load_marks(run_dir)
    cands = marking_candidates(run_dir, table)
    t_pairs, per_trait, marked_c = [], {}, 0
    t_total = sum(len(c["picks"]) for c in cands)
    for c in cands:
        e = doc["traits"].get(c["id"])
        if not e:
            continue
        marked_c += 1
        for p in c["picks"]:
            owner = e["marks"].get(p["trait"])
            if owner is None:
                continue
            pair = (c["judge"][p["trait"]]["visible"], owner)
            t_pairs.append(pair)
            per_trait.setdefault(p["trait"], []).append(pair)
    ills = marking_illustrations(run_dir)
    i_pairs = [(i["judge"]["answer"], doc["illustrations"][i["id"]]["answer"])
               for i in ills if i["id"] in doc["illustrations"]]
    traits = None
    if t_pairs:
        traits = agreement_counts(t_pairs, t_total)
        traits["candidates_marked"] = marked_c
        traits["candidates_total"] = len(cands)
        traits["per_trait"] = {tid: {k: v for k, v in agreement_counts(pp, len(pp)).items()
                                     if k in ("agree", "disagree", "not_sure", "agreement_rate")}
                               for tid, pp in per_trait.items()}
    return {"traits": traits,
            "illustrations": agreement_counts(i_pairs, len(ills)) if i_pairs else None,
            "filled_by": "T11 marking page",
            "marks_file": "%s/%s" % (MARKING_DIR, MARKS_FILE),
            "note": ("judge answer for a pick = yes if either view's trait verdict is yes (not_in_frame counts as not "
                     "visible); for an illustration = the auto-check result (passed = yes). Owner not sure is "
                     "counted on its own, never as agree or disagree; agreement_rate = agree / (agree + disagree).")}


# ---------------- 스모크 빌드 ----------------
def run_smoke(setup, *, data_root=None, mixes_path=None, mix_id=None, table=None, run_dir=None, run_id=None):
    """빌드 하나 (예시 그림 없음). 조합은 mix_id 또는 조합 파일의 첫 조합. -> 요약 dict (smoke.json 에도 쓴다)."""
    table = table if table is not None else P.load_table()
    _, mixes = load_mixes(mixes_path, table)
    if mix_id is not None:
        mixes = [m for m in mixes if m["id"] == mix_id]
        if not mixes:
            raise EvalError("unknown mix id %r" % mix_id)
    mix = mixes[0]
    run_id = run_id or new_run_id()
    run_dir = Path(run_dir) if run_dir is not None else smoke_root(data_root) / run_id
    doc = run_one(1, mix, setup, run_dir, table, run_id, illustrations=False)
    b = doc["build"]
    out = {"format_version": FORMAT_VERSION, "kind": "smoke", "run_id": run_id, "mode": setup["mode"],
           "fictional": setup["fictional"], "mix_id": mix["id"], "status": b["status"],
           "stop_reason": b["stop_reason"], "images": b["images_used"], "usd": b["usd"], "seconds": b["seconds"],
           "candidates": len(doc["candidates"]),
           "log_path": str(run_dir / b["log_file"]) if b.get("log_file") else None, "folder": str(run_dir)}
    _write_json(run_dir / "smoke.json", out)
    return out

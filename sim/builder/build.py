"""빌드 하나: Claude Haiku 5.5 (vision) 와 손으로 쓴 반복 (ADR 0012 방식, ADR 0016).

run_build(picks, *, model_client, image_client, detector, config=None, face_settings=None, seed=None,
          cancel_flag=None, log_dir=None, log_meta=None, build_id=None, on_accept=None) -> BuildResult

- model_client: agent.model_client.ModelClient (기존 Haiku 클라이언트, 사용량 기록과 USD 30 상한을 그대로 쓴다).
  호출 종류는 언제나 "face_check". 새 Anthropic 클라이언트를 만들지 않는다.
- image_client: imagegen.client.ImageClient (이미지 사용량 기록과 USD 20 상한).
- detector: 얼굴 검출기 함수 (정사각형 RGB -> [478 x 2 배열, ...]). 테스트는 가짜를 넣는다.
- config: builder_config.json 표 (picks.load_table()). 한도와 판정 지시문은 config["agent"].
- face_settings: simulator.config.load_settings() (face_input_size, 장면 검사 기준값).
- seed: 장면 고르기 seed (빌드 기록에 남는다, 같은 seed 면 같은 장면). None 이면 새로 고른다.
- cancel_flag: is_set() 이 있는 객체 (threading.Event). 켜지면 지금 호출이 끝난 뒤 멈춘다.
- log_dir: 빌드 기록 폴더 (git 무시 폴더). None 이면 build_log.default_log_dir().
- log_meta: 빌드 기록에 그대로 넣을 dict (예: 계정 id. 프롬프트에는 절대 들어가지 않는다).

== 반복 (Tool Runner 없이, messages.create 를 부르는 평범한 while) ==
매번 모델에게: 고른 값과 그 문구, 남은 예산, 바로 앞 도구 결과 (이미지 + 코드 확인 결과).
모델은 도구 하나를 부른다 (tool_choice any + 병렬 도구 끔). 코드가 그 도구를 실행한다 (builder.tools).
한 응답에 도구가 여러 개 오면 첫 도구만 실행하고 나머지는 거절 결과로 돌려준다.
멈추는 때 (stop_reason):
  finish             모델이 finish 를 불렀다
  three_accepted     후보 3개를 받아들였다 (target_candidates)
  images_used_up     이미지 12장을 다 썼고, 더 받아들일 수 있는 후보가 없다
  turn_cap           모델 호출 수가 max_model_turns 에 닿았다 (끝없는 반복 방지, AC-7)
  model_stopped      모델이 도구 없이 답했다
  cancelled          취소 표시가 켜졌다
  budget_reached     Haiku 상한(BudgetReached) 또는 이미지 상한(ImageBudgetReached, ImageUsageLogError)
  model_error        Haiku 호출 실패 (ModelError)
  unexpected_error   그 밖의 뜻밖의 예외 (검출기 오류, ImageError 가 아닌 클라이언트 오류 등).
                     빌드 기록을 status failed, error = 예외 클래스 이름(메시지 없음)으로 쓴 뒤
                     그 예외를 다시 올려 보낸다 (BuildResult 는 없다). 백그라운드 스레드(T4)가 잡는다.

== 결과 상태 (status) ==
  done            받아들인 후보가 하나 이상 (멈춘 이유: finish, three_accepted, images_used_up, turn_cap, model_stopped)
  none_passed     받아들인 후보가 없다 (같은 멈춘 이유들)
  budget_reached  상한에 닿았다. 그때까지 받아들인 후보는 그대로 돌려준다 (이야기 25)
  cancelled       취소됨. 받아들인 후보도 돌려주지만 부르는 쪽이 지운다
  failed          Haiku 호출 실패. 받아들인 후보는 그대로 돌려준다
                  (unexpected_error 도 기록에는 failed 로 남지만, 결과 대신 예외가 올라간다)

== AI 생성 라벨 ==
후보 이미지는 띠 없는 원본 PNG 그대로 둔다 (얼굴 입력 단계는 띠 없는 정사각형 이미지가 있어야 한다).
대신 결과와 후보마다 label_key = "label.original", label_applied = False 를 적는다:
후보 이미지를 화면에 보내는 API (T6) 가 simulator.labels.add_label(..., "original") 로 띠를 붙여야 한다.
"""
import base64
import json
import secrets
import time

from agent import usage as agent_usage
from agent.model_client import BudgetReached, ModelError
from builder import build_log, picks as P, prompts as PR, tools
from imagegen.client import ImageBudgetReached, ImageUsageLogError
from simulator import config as sim_config

CALL_TYPE = "face_check"
LABEL_KEY = "label.original"
STATUSES = ("done", "none_passed", "budget_reached", "cancelled", "failed")
STOP_REASONS = ("finish", "three_accepted", "images_used_up", "turn_cap", "model_stopped", "cancelled",
                "budget_reached", "model_error", "unexpected_error")
LIMIT_KEYS = ("max_images", "max_retries_per_image", "target_candidates", "max_candidates", "max_model_turns",
              "drop_reasons")


class BuildResult:
    """빌드 하나의 결과 (HTTP 를 모르는 단순한 값 묶음)."""

    FIELDS = ("status", "stop_reason", "candidates", "images_used", "usd", "usd_image", "usd_haiku", "seconds",
              "turns", "build_id", "seed", "log_path", "label_key", "label_applied", "error_kind")

    def __init__(self, **kw):
        for k in self.FIELDS:
            setattr(self, k, kw.get(k))

    def to_dict(self):
        return {k: getattr(self, k) for k in self.FIELDS}

    def summary(self):
        """이미지 바이트와 랜드마크를 뺀 요약 (기록, 상태 화면용)."""
        d = self.to_dict()
        d["candidates"] = [{"candidate": c["candidate"], "scene_id": c["scene_id"],
                            "front_sha256": c["front"]["sha256"], "profile_sha256": c["profile"]["sha256"]}
                           for c in self.candidates]
        d["log_path"] = str(self.log_path) if self.log_path else None
        return d


def agent_settings(config):
    """config["agent"] 에서 한도와 지시문을 꺼내고 검사한다. -> (한도 dict, 얼굴 확인 지시문 글)."""
    a = config.get("agent")
    if not isinstance(a, dict):
        raise P.BuilderConfigError("agent", "missing or not an object")
    limits = {}
    for k in LIMIT_KEYS[:-1]:
        v = a.get(k)
        if not (isinstance(v, int) and not isinstance(v, bool) and v >= (0 if k == "max_retries_per_image" else 1)):
            raise P.BuilderConfigError("agent.%s" % k, "must be a positive integer")
        limits[k] = v
    if limits["max_candidates"] > len(config["scenes"]):
        raise P.BuilderConfigError("agent.max_candidates", "must not be more than the number of scenes")
    reasons = a.get("drop_reasons")
    if not (isinstance(reasons, list) and reasons and all(isinstance(x, str) and x for x in reasons)):
        raise P.BuilderConfigError("agent.drop_reasons", "must be a non-empty list of ids")
    limits["drop_reasons"] = list(reasons)
    prompt = (a.get("judge_prompts") or {}).get(CALL_TYPE)
    if isinstance(prompt, list):
        prompt = "\n".join(prompt)
    if not (isinstance(prompt, str) and prompt.strip()):
        raise P.BuilderConfigError("agent.judge_prompts.face_check", "missing or empty")
    return limits, prompt


def _intro(picks, table, limits):
    """첫 사용자 메시지: 고른 값(특징 id, 값 id, 문구)과 한도 (JSON). 계정 같은 사용자 정보는 넣지 않는다."""
    lines = []
    for tid, vid in picks.items():
        e = P.value_entry(table, tid, vid)
        lines.append({"trait": tid, "value": vid, "looks_like": e["front"].replace(
            table["person_rule"]["possessive_placeholder"], P.value_entry(table, "gender", picks["gender"])["possessive"])})
    doc = {"trait_picks": lines,
           "limits": {k: limits[k] for k in ("max_images", "max_retries_per_image", "target_candidates",
                                             "max_candidates")},
           "fix_line_ids": list(P.FIX_LINE_IDS), "drop_reasons": limits["drop_reasons"]}
    # 지시 글은 모두 설정(judge_prompts.face_check)에 있다: 여기서는 자료(JSON)만 보낸다
    return json.dumps(doc, ensure_ascii=False)


def _block_param(block):
    """응답 블록 -> 다음 요청에 돌려보낼 dict (turn.py 와 같은 방법)."""
    if getattr(block, "type", None) == "tool_use":
        return {"type": "tool_use", "id": block.id, "name": block.name, "input": block.input}
    d = block.model_dump(exclude_none=True)
    return {k: v for k, v in d.items() if v is not None}


def _tool_result(tool_use_id, result, png):
    """tool_result 블록: 결과 JSON 글 + (이미지 도구면) PNG 이미지 블록."""
    content = [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]
    if png is not None:
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                    "data": base64.b64encode(png).decode("ascii")}})
    return {"type": "tool_result", "tool_use_id": tool_use_id, "content": content,
            "is_error": bool(result.get("refused"))}


def _haiku_usd(resp, rates):
    """응답의 토큰 -> 예상 비용 (사용량 기록과 같은 계산)."""
    u = getattr(resp, "usage", None)
    return agent_usage.estimate_usd(getattr(u, "input_tokens", 0), getattr(u, "cache_read_input_tokens", 0),
                                    getattr(u, "cache_creation_input_tokens", 0), getattr(u, "output_tokens", 0),
                                    rates)


def _cancelled(flag):
    return flag is not None and bool(flag.is_set())


def run_build(picks, *, model_client, image_client, detector, config=None, face_settings=None, seed=None,
              cancel_flag=None, log_dir=None, log_meta=None, build_id=None, on_accept=None):
    """빌드 하나를 돌리고 BuildResult 를 돌려준다 (모듈 설명 참고).

    잘못된 고른 값(PickError)은 바로 올라간다 (아무 호출도 하기 전). 상한과 모델 실패는 결과 상태로 바뀐다.
    on_accept: (선택) 후보를 받아들일 때마다 부르는 함수. 요약 dict 하나를 받는다
               {"candidate", "scene_id", "front_sha256", "profile_sha256"} (이미지 바이트 없음, 진행 표시용).
               None 이면 아무것도 하지 않는다 (예전과 같다).
    """
    started = time.monotonic()
    table = config if config is not None else P.load_table()
    face_settings = face_settings if face_settings is not None else sim_config.load_settings()
    full = P.normalise(picks, table)
    limits, system_prompt = agent_settings(table)
    if seed is None:
        seed = secrets.randbelow(2 ** 31)
    # 후보마다 다른 장면 (seed 로 정해서 기록에 남긴다)
    scenes = PR.pick_scenes(limits["max_candidates"], seed, table)
    build_id = build_id or "%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), secrets.token_hex(3))
    log = build_log.BuildLog(build_id, full, seed, {str(i + 1): s for i, s in enumerate(scenes)}, limits, log_meta)
    state = tools.BuildState(full, table, limits, scenes, image_client, detector, face_settings, log)

    usd_haiku = 0.0
    turns = 0
    stop = None
    error_kind = None
    unexpected = None
    tool_defs = tools.tool_definitions(limits)
    messages = [{"role": "user", "content": [{"type": "text", "text": _intro(full, table, limits)}]}]

    try:
        # 시작 전에 이미지 상한을 본다: 이미 닿았으면 Haiku 도 부르지 않는다
        if image_client.spent_usd() >= image_client.cap_usd:
            raise ImageBudgetReached(None, image_client.cap_usd)
        while True:
            # 멈출 때인지 먼저 본다 (코드가 정한다, 모델이 아니다)
            if _cancelled(cancel_flag):
                stop = "cancelled"
                break
            if len(state.accepted) >= limits["target_candidates"]:
                stop = "three_accepted"
                break
            if state.images_left() == 0 and not state.can_progress_without_images():
                stop = "images_used_up"
                break
            if turns >= limits["max_model_turns"]:
                stop = "turn_cap"
                break
            turns += 1
            resp = model_client.create(CALL_TYPE, system=system_prompt, tools=tool_defs,
                                       tool_choice={"type": "any", "disable_parallel_tool_use": True},
                                       messages=messages)
            usd_haiku += _haiku_usd(resp, model_client.rates)
            blocks = list(getattr(resp, "content", None) or [])
            text = "".join(getattr(b, "text", "") or "" for b in blocks if getattr(b, "type", None) == "text")
            uses = [b for b in blocks if getattr(b, "type", None) == "tool_use"]
            if not uses:
                log.add_turn(turns, text, None, None, None, False)
                stop = "model_stopped"
                break
            # 취소는 지금 호출(모델 호출)이 끝난 뒤 멈춘다: 이미지 도구는 실행하지 않는다
            if _cancelled(cancel_flag):
                log.add_turn(turns, text, uses[0].name, uses[0].input, None, False)
                stop = "cancelled"
                break
            messages = messages + [{"role": "assistant", "content": [_block_param(b) for b in blocks]}]
            results = []
            for i, u in enumerate(uses):
                if i == 0:
                    try:
                        result, png = state.run_tool(u.name, u.input)
                    except (ImageBudgetReached, ImageUsageLogError):
                        # 이미지 상한: 호출은 나가지 않았다. 이 도구 호출도 기록에 남기고 멈춘다
                        log.add_turn(turns, text, u.name, u.input,
                                     {"ok": False, "error": "image_budget_reached"}, False)
                        raise
                    except Exception as e:  # noqa: BLE001 (기록만 남기고 그대로 올려 보낸다)
                        log.add_turn(turns, text, u.name, u.input,
                                     {"ok": False, "error": "unexpected_error", "kind": type(e).__name__}, False)
                        raise
                else:
                    # 한 번에 도구 하나: 나머지는 실행하지 않는다 (모든 tool_use 에 결과가 있어야 한다)
                    result, png = tools.refusal("call one tool per reply; only the first tool was run"), None
                log.add_turn(turns, text if i == 0 else "", u.name, u.input, result, bool(result.get("refused")))
                if i == 0 and on_accept is not None and u.name == "accept_candidate" and result.get("accepted"):
                    # 진행 표시: 방금 받아들인 후보의 요약만 알린다 (이미지 바이트 없음)
                    c = state.accepted_candidates(LABEL_KEY)[-1]
                    on_accept({"candidate": c["candidate"], "scene_id": c["scene_id"],
                               "front_sha256": c["front"]["sha256"], "profile_sha256": c["profile"]["sha256"]})
                results.append(_tool_result(u.id, result, png))
            messages = messages + [{"role": "user", "content": results}]
            if state.finished:
                stop = "finish"
                break
    except (BudgetReached, ImageBudgetReached, ImageUsageLogError):
        # Haiku 상한 또는 이미지 상한 (기록을 읽을 수 없을 때도): 지금까지 받아들인 후보로 끝낸다
        stop = "budget_reached"
    except ModelError as e:
        stop = "model_error"
        error_kind = e.kind
    except Exception as e:  # noqa: BLE001 (뜻밖의 오류: 기록을 쓴 뒤 다시 올려 보낸다)
        # 검출기나 클라이언트의 뜻밖의 오류. 기록에는 예외 클래스 이름만 남긴다 (메시지 원문은 남기지 않는다)
        stop = "unexpected_error"
        error_kind = type(e).__name__
        unexpected = e

    status = _status(stop, len(state.accepted))
    candidates = state.accepted_candidates(LABEL_KEY)
    seconds = time.monotonic() - started
    log.finish(status=status, stop_reason=stop, images_used=state.images_used, usd_image=state.usd_image,
               usd_haiku=usd_haiku, seconds=seconds,
               candidates=[{"candidate": c["candidate"], "scene_id": c["scene_id"],
                            "front_sha256": c["front"]["sha256"], "profile_sha256": c["profile"]["sha256"]}
                           for c in candidates],
               label={"key": LABEL_KEY, "applied": False, "added_by": "api"},
               error=error_kind)
    path = log.write(log_dir if log_dir is not None else build_log.default_log_dir())
    if unexpected is not None:
        # 기록(status failed)은 이미 썼다. 버그가 숨지 않도록 예외는 그대로 올려 보낸다 (T4 의 스레드가 잡는다)
        raise unexpected
    return BuildResult(status=status, stop_reason=stop, candidates=candidates, images_used=state.images_used,
                       usd=round(state.usd_image + usd_haiku, 6), usd_image=round(state.usd_image, 6),
                       usd_haiku=round(usd_haiku, 6), seconds=round(seconds, 3), turns=turns, build_id=build_id,
                       seed=seed, log_path=path, label_key=LABEL_KEY, label_applied=False, error_kind=error_kind)


def _status(stop, n_accepted):
    """멈춘 이유 + 받아들인 수 -> 결과 상태."""
    if stop == "cancelled":
        return "cancelled"
    if stop == "budget_reached":
        return "budget_reached"
    if stop in ("model_error", "unexpected_error"):
        return "failed"
    return "done" if n_accepted > 0 else "none_passed"

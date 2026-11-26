"""빌드 에이전트의 도구 여섯 개와, 규칙을 지키는 빌드 상태 (ADR 0016, 스펙 "The build agent").

도구 (모델은 한 번에 하나만 부른다):
  generate_front(candidate, fix_line_id?)   정면 이미지 만들기 (다시 만들 때는 고침 문장 id 필수)
  make_profile(candidate, fix_line_id?)     통과한 정면을 고쳐서(edit) 측면 만들기
  report_check(candidate, view, verdicts)   그 장면의 최신 이미지에 대한 판정 보고
  drop_candidate(candidate, reason_id)      후보 버리기
  accept_candidate(candidate)               후보 받아들이기
  finish()                                  빌드 끝내기
모델은 프롬프트 글을 쓰지 않는다: 프롬프트는 언제나 builder.prompts 가 표에서 만든다.
모델이 고르는 것은 승인된 고침 문장 id 하나뿐이다.

코드가 지키는 규칙 (어기면 예외가 아니라 "거절" 도구 결과를 돌려준다. 모델이 그것을 본다):
  - 빌드 하나에 이미지 최대 max_images (12) 장. 실패한 이미지 호출도 한 장으로 센다.
  - 후보 하나의 장면(정면, 측면)마다 다시 만들기 최대 max_retries_per_image (2) 번 (= 시도 3번).
  - 후보 번호는 1..max_candidates, 새 후보는 다음 번호로만 시작한다. 후보마다 장면(scene)이 다르다.
  - 측면은 정면이 통과(코드 확인 + 보고)한 뒤에만 만든다. 정면을 다시 만들면 측면은 지워지고
    측면 시도 수도 0 으로 돌아간다 (새 정면의 새 측면이므로). 결과의 profile_reset 이 모델에게 알린다.
  - accept_candidate 는 두 장면 모두 코드 확인 통과(얼굴 하나, 랜드마크 찾음, 장면 검사) +
    통과한 보고가 있을 때만 받아들인다 (AC-5).
  - 모든 입력(종류, id, 번호)을 코드로 검사한다. 잘못된 입력은 거절 결과다.
이미지 예산 오류(ImageBudgetReached, ImageUsageLogError)는 여기서 잡지 않는다: 빌드가 budget_reached 로 끝낸다.
"""
from builder import build_log, face_check, picks as P, prompts as PR
from imagegen.client import ImageError

GENERATE_FRONT = "generate_front"
MAKE_PROFILE = "make_profile"
REPORT_CHECK = "report_check"
DROP_CANDIDATE = "drop_candidate"
ACCEPT_CANDIDATE = "accept_candidate"
FINISH = "finish"
TOOL_NAMES = (GENERATE_FRONT, MAKE_PROFILE, REPORT_CHECK, DROP_CANDIDATE, ACCEPT_CANDIDATE, FINISH)

OPEN, ACCEPTED, DROPPED = "open", "accepted", "dropped"
FRONT, PROFILE = face_check.FRONT, face_check.PROFILE


def tool_definitions(limits):
    """messages.create 에 넣을 도구 정의 (코드 안에 둔다)."""
    cand = {"type": "integer", "minimum": 1, "maximum": int(limits["max_candidates"]),
            "description": "Candidate number. Start a new candidate only with the next unused number."}
    fix = {"type": "string", "enum": list(P.FIX_LINE_IDS),
           "description": "Only on a retry: the approved fix line that matches the failure."}
    return [
        {"name": GENERATE_FRONT,
         "description": "Make the front photo of a candidate from the approved prompt. A retry needs fix_line_id.",
         "input_schema": {"type": "object", "properties": {"candidate": cand, "fix_line_id": fix},
                          "required": ["candidate"]}},
        {"name": MAKE_PROFILE,
         "description": "Make the 90-degree profile photo of a candidate by editing its passing front photo. "
                        "A retry needs fix_line_id.",
         "input_schema": {"type": "object", "properties": {"candidate": cand, "fix_line_id": fix},
                          "required": ["candidate"]}},
        {"name": REPORT_CHECK,
         "description": "Report the face check of the latest image of one view: one verdict per check item "
                        "and per trait pick.",
         "input_schema": {"type": "object", "properties": {
             "candidate": cand,
             "view": {"type": "string", "enum": [FRONT, PROFILE]},
             "verdicts": {"type": "array", "items": {"type": "object", "properties": {
                 "item": {"type": "string"},
                 "result": {"type": "string", "enum": list(face_check.VERDICT_VALUES)},
                 "reason": {"type": "string"}}, "required": ["item", "result", "reason"]}}},
             "required": ["candidate", "view", "verdicts"]}},
        {"name": DROP_CANDIDATE,
         "description": "Drop a candidate that cannot pass.",
         "input_schema": {"type": "object", "properties": {
             "candidate": cand, "reason_id": {"type": "string", "enum": list(limits["drop_reasons"])}},
             "required": ["candidate", "reason_id"]}},
        {"name": ACCEPT_CANDIDATE,
         "description": "Accept a candidate whose front and profile both passed the face check.",
         "input_schema": {"type": "object", "properties": {"candidate": cand}, "required": ["candidate"]}},
        {"name": FINISH,
         "description": "End the build.",
         "input_schema": {"type": "object", "properties": {}}},
    ]


def refusal(message):
    """거절 도구 결과 (모델이 본다)."""
    return {"ok": False, "refused": True, "message": message}


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


class _View:
    """후보 하나의 장면 하나 (정면 또는 측면)."""

    def __init__(self):
        self.attempts = 0      # 이미지 호출 횟수 (실패한 호출 포함)
        self.image = None      # 최신 이미지: {"png", "prompt", "attempt", "fix_line_id", "code", "report"}

    def passed(self):
        img = self.image
        return bool(img and img["report"] is not None and
                    face_check.view_passes(img["code"], img["report"]["passed"]))


class _Candidate:
    def __init__(self, number, scene_id):
        self.number = number
        self.scene_id = scene_id
        self.state = OPEN
        self.views = {FRONT: _View(), PROFILE: _View()}


class BuildState:
    """빌드 하나의 상태. run_tool(name, input) -> (결과 dict, 모델에게 보일 PNG 또는 None)."""

    def __init__(self, picks, table, limits, scenes, image_client, detector, face_settings, log):
        self.picks = picks                  # normalise 된 고른 값 (모든 특징)
        self.table = table
        self.limits = limits
        self.scenes = scenes                # [scene id] 후보 번호 순서 (1번 = scenes[0])
        self.image_client = image_client
        self.detector = detector
        self.face_settings = face_settings
        self.log = log
        self.candidates = {}                # 번호 -> _Candidate
        self.accepted = []                  # 받아들인 순서의 번호
        self.images_used = 0
        self.usd_image = 0.0
        self.finished = False
        self.max_images = int(limits["max_images"])
        self.max_attempts = 1 + int(limits["max_retries_per_image"])

    # ---------- 남은 예산 ----------
    def images_left(self):
        return max(0, self.max_images - self.images_used)

    def status(self):
        """모델에게 매번 보이는 남은 예산과 후보 상태."""
        return {"images_used": self.images_used, "images_left": self.images_left(),
                "accepted": len(self.accepted), "target": int(self.limits["target_candidates"]),
                "candidates": {str(n): c.state for n, c in sorted(self.candidates.items())}}

    def can_progress_without_images(self):
        """이미지를 더 만들지 않고 받아들일 수 있는 열린 후보가 있는지 (이미지를 다 쓴 뒤 멈출지 정할 때)."""
        for c in self.candidates.values():
            if c.state != OPEN:
                continue
            ok = True
            for v in c.views.values():
                img = v.image
                if img is None or not face_check.view_passes(img["code"], True):
                    ok = False   # 이미지가 없거나 코드 확인이 실패
                elif img["report"] is not None and not img["report"]["passed"]:
                    ok = False   # 이미 실패로 보고됨
            if ok:
                return True
        return False

    # ---------- 도구 실행 ----------
    def run_tool(self, name, tool_input):
        if name not in TOOL_NAMES:
            return refusal("unknown tool %r" % (name,)), None
        if not isinstance(tool_input, dict):
            return refusal("tool input must be an object"), None
        if name == FINISH:
            self.finished = True
            return {"ok": True, "finished": True}, None
        if name in (GENERATE_FRONT, MAKE_PROFILE):
            return self._make_image(FRONT if name == GENERATE_FRONT else PROFILE, tool_input)
        if name == REPORT_CHECK:
            return self._report(tool_input), None
        if name == DROP_CANDIDATE:
            return self._drop(tool_input), None
        return self._accept(tool_input), None

    def _candidate(self, tool_input, allow_new=False):
        """입력의 후보 번호 -> (_Candidate 또는 None, 거절 결과 또는 None)."""
        n = tool_input.get("candidate")
        top = int(self.limits["max_candidates"])
        if not _is_int(n) or not 1 <= n <= top:
            return None, refusal("candidate must be an integer from 1 to %d" % top)
        c = self.candidates.get(n)
        if c is None:
            nxt = len(self.candidates) + 1
            if not allow_new:
                return None, refusal("candidate %d has not been started" % n)
            if n != nxt:
                return None, refusal("start a new candidate with the next number, %d" % nxt)
            # 새 후보: 장면은 seed 로 미리 고른 목록에서 번호 순서대로 (후보마다 다른 장면)
            c = _Candidate(n, self.scenes[n - 1])
            return c, None
        if c.state != OPEN:
            return None, refusal("candidate %d is already %s" % (n, c.state))
        return c, None

    def _make_image(self, view, tool_input):
        c, bad = self._candidate(tool_input, allow_new=(view == FRONT))
        if bad:
            return bad, None
        v = c.views[view]
        fix = tool_input.get("fix_line_id")
        # 고침 문장 id 는 코드가 검사한다 (모델이 프롬프트 글을 쓰지 못하게, 승인된 id 만)
        if v.attempts == 0 and fix is not None:
            return refusal("fix_line_id is only for a retry; the first %s has none" % view), None
        if v.attempts > 0:
            if fix is None:
                return refusal("a retry needs a fix_line_id from %s" % list(P.FIX_LINE_IDS)), None
            if not isinstance(fix, str) or fix not in P.FIX_LINE_IDS:
                return refusal("fix_line_id must be one of %s" % list(P.FIX_LINE_IDS)), None
        if v.attempts >= self.max_attempts:
            return refusal("no retries left for the %s of candidate %d" % (view, c.number)), None
        if self.images_used >= self.max_images:
            return refusal("the image budget of this build is used up (%d images)" % self.max_images), None
        if view == PROFILE:
            front = c.views[FRONT]
            if not front.passed():
                return refusal("make the profile only after the front of candidate %d passed" % c.number), None
            base = PR.profile_prompt(self.picks, self.table)
        else:
            base = PR.front_prompt(self.picks, c.scene_id, self.table)
        prompt = PR.with_fix_line(base, fix, self.table) if fix is not None else base

        attempt = v.attempts + 1
        # 이미지 호출을 먼저 한다. 예산 오류(ImageBudgetReached, ImageUsageLogError)는 호출이 나가기 전에
        # 던져지므로, 그때는 아무 것도 세거나 기록하지 않고 그대로 올려 보낸다 (빌드가 budget_reached 로 끝낸다).
        failure = None
        try:
            if view == FRONT:
                res = self.image_client.generate(prompt)
            else:
                res = self.image_client.edit(prompt, c.views[FRONT].image["png"])
        except ImageError as e:
            failure = e
        # 여기부터는 호출이 실제로 나갔다 (성공 또는 ImageError): 한 장으로 세고 프롬프트를 기록한다
        self.candidates.setdefault(c.number, c)   # 새 후보는 첫 호출이 나간 뒤 등록한다
        v.attempts = attempt
        self.images_used += 1
        self.log.add_prompt(c.number, view, attempt, c.scene_id, fix, prompt)
        profile_reset = False
        if view == FRONT and (c.views[PROFILE].image is not None or c.views[PROFILE].attempts):
            # 정면을 다시 만들면 예전 측면은 이 정면에서 나온 것이 아니므로 지우고, 측면 시도 수도 새로 센다
            c.views[PROFILE].image = None
            c.views[PROFILE].attempts = 0
            profile_reset = True
        if failure is not None:
            # 이미지 호출 실패: 모델에게 알린다 (원문 없음, 종류만)
            v.image = None
            return {"ok": False, "candidate": c.number, "view": view, "attempt": attempt,
                    "error": "image_call_failed", "kind": failure.kind, "profile_reset": profile_reset,
                    "retries_left": self.max_attempts - attempt, "status": self.status()}, None
        self.usd_image += float(res.usage.get("usd", 0.0) or 0.0)
        code = face_check.code_check(res.png, view, self.detector, self.face_settings)
        v.image = {"png": res.png, "prompt": prompt, "attempt": attempt, "fix_line_id": fix, "code": code,
                   "report": None}
        return {"ok": True, "candidate": c.number, "view": view, "attempt": attempt,
                "retries_left": self.max_attempts - attempt, "profile_reset": profile_reset,
                "code_check": face_check.public_code_check(code),
                "next": "Look at the image and call report_check for this view.",
                "status": self.status()}, res.png

    def _report(self, tool_input):
        c, bad = self._candidate(tool_input)
        if bad:
            return bad
        view = tool_input.get("view")
        if view not in (FRONT, PROFILE):
            return refusal("view must be 'front' or 'profile'")
        img = c.views[view].image
        if img is None:
            return refusal("candidate %d has no %s image to check" % (c.number, view))
        if img["report"] is not None:
            return refusal("the latest %s image of candidate %d was already reported" % (view, c.number))
        err, verdicts, passed = face_check.check_report(view, tool_input.get("verdicts"), list(self.picks))
        if err:
            return refusal(err)
        img["report"] = {"passed": passed, "verdicts": verdicts}
        view_ok = face_check.view_passes(img["code"], passed)
        self.log.add_verdict({"candidate": c.number, "view": view, "attempt": img["attempt"],
                              "code_check": face_check.public_code_check(img["code"]),
                              "verdicts": verdicts, "report_passed": passed, "passed": view_ok})
        return {"ok": True, "candidate": c.number, "view": view, "report_passed": passed,
                "code_check_ok": bool(img["code"]["ok"]), "view_passed": view_ok, "status": self.status()}

    def _drop(self, tool_input):
        c, bad = self._candidate(tool_input)
        if bad:
            return bad
        reason = tool_input.get("reason_id")
        if not isinstance(reason, str) or reason not in self.limits["drop_reasons"]:
            return refusal("reason_id must be one of %s" % list(self.limits["drop_reasons"]))
        c.state = DROPPED
        return {"ok": True, "candidate": c.number, "dropped": True, "status": self.status()}

    def _accept(self, tool_input):
        c, bad = self._candidate(tool_input)
        if bad:
            return bad
        # 두 장면 모두: 이미지 있음, 코드 확인 통과(얼굴 하나, 랜드마크, 장면), 통과한 보고 (AC-5)
        for view in (FRONT, PROFILE):
            img = c.views[view].image
            if img is None:
                return refusal("candidate %d has no %s image" % (c.number, view))
            if not img["code"]["landmarks_found"]:
                return refusal("landmarks were not found in the %s of candidate %d" % (view, c.number))
            if not img["code"]["ok"]:
                return refusal("the %s of candidate %d failed the code check (%s)"
                               % (view, c.number, img["code"]["reason"]))
            if img["report"] is None:
                return refusal("report_check for the %s of candidate %d is missing" % (view, c.number))
            if not img["report"]["passed"]:
                return refusal("the %s of candidate %d did not pass the check report" % (view, c.number))
        c.state = ACCEPTED
        self.accepted.append(c.number)
        return {"ok": True, "candidate": c.number, "accepted": True, "status": self.status()}

    # ---------- 결과 ----------
    def accepted_candidates(self, label_key):
        """받아들인 후보 (받아들인 순서). 이미지에는 아직 라벨 띠가 없다: API 가 label_key 띠를 붙인다."""
        out = []
        for n in self.accepted:
            c = self.candidates[n]
            views = {}
            for view in (FRONT, PROFILE):
                img = c.views[view].image
                views[view] = {"png": img["png"], "prompt": img["prompt"], "attempt": img["attempt"],
                               "sha256": build_log.sha256(img["png"]),
                               "landmarks": img["code"]["landmarks"].tolist(),
                               "code_check": face_check.public_code_check(img["code"]),
                               "verdicts": img["report"]["verdicts"]}
            out.append({"candidate": n, "scene_id": c.scene_id, "front": views[FRONT],
                        "profile": views[PROFILE], "label_key": label_key, "label_applied": False})
        return out

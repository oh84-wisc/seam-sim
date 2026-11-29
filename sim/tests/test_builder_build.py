"""얼굴 만들기 T3 테스트: 빌드 반복 (seam 1: AC-1, AC-3 ~ AC-9, 취소, 라벨).

- Haiku 는 가짜 전송(agent.fake_client.FakeTransport)을 기존 ModelClient 에 넣어 쓴다 (사용량 기록, 상한 그대로).
- 이미지는 가짜 전송(imagegen.fake.FakeImageTransport)을 ImageClient 에 넣어 쓴다.
- 얼굴 검출기는 가짜 함수: 단색 PNG 의 색을 보고 가짜 랜드마크(sim_support)를 돌려준다.
네트워크도 진짜 API 키도 쓰지 않는다. 데이터 루트와 빌드 기록은 임시 폴더에만 쓴다.
모든 이미지, 랜드마크, 판정은 가상(FICTIONAL)이다.
"""
import copy
import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

import sim_support as S

from agent import fake_client as F
from agent import model_client, settings
from agent import usage as agent_usage
from builder import build, build_log, face_check as FC, picks as P, prompts as PR, tools
from imagegen import usage as image_usage
from imagegen.client import ImageClient, load_image_config
from imagegen.fake import FakeImageTransport, api_error as image_api_error, fake_png
from simulator import config

AGENT_CFG = settings.load_agent_config()
IMAGE_CFG = load_image_config()
TABLE = P.load_table()
SETTINGS = config.load_settings()
SEED = 7
# 고른 값: 특징마다 두 번째 값 (기본값이 아닌 값도 섞이게)
PICKS = {tid: t["values"][1]["id"] for tid, t in TABLE["traits"].items()}
FULL = P.normalise(PICKS, TABLE)
SCENES = PR.pick_scenes(TABLE["agent"]["max_candidates"], SEED, TABLE)
FIX = TABLE["fix_lines"]

# 색 -> 가짜 검출 결과 (색이 곧 "이 이미지에 무엇이 보이는지")
FRONT_OK = fake_png(64, (10, 200, 10))
PROFILE_OK = fake_png(64, (10, 10, 200))
PROFILE_LEFT = fake_png(64, (200, 10, 10))
TWO_FACES = fake_png(64, (200, 200, 10))
NO_FACE = fake_png(64, (10, 200, 200))
_FACES = {
    (10, 200, 10): [S.stub_profile_landmarks(turn=0.0)],
    (10, 10, 200): [S.stub_profile_landmarks(turn=1.0)],
    (200, 10, 10): [S.stub_profile_landmarks(turn=1.0, mirrored=True)],
    (200, 200, 10): [S.stub_profile_landmarks(turn=0.0), S.stub_profile_landmarks(turn=0.0)],
    (10, 200, 200): [],
}


def fake_detector(img):
    """가운데 픽셀 색으로 가짜 얼굴 목록을 고른다 (mediapipe 없음)."""
    h, w = img.shape[:2]
    return list(_FACES[tuple(int(x) for x in img[h // 2, w // 2])])


def T(name, **inp):
    """모델이 도구 하나를 부르는 가짜 응답."""
    return F.tool_use_response(name, inp)


def V(view, **override):
    """모든 확인 항목과 모든 특징에 대한 판정 (기본 yes)."""
    out = [{"item": i, "result": "yes", "reason": "FICTIONAL ok"} for i in FC.items_for(view)]
    out += [{"item": t, "result": "yes", "reason": "FICTIONAL ok"} for t in FULL]
    for v in out:
        if v["item"] in override:
            v["result"] = override[v["item"]]
    return out


def happy(c):
    """후보 하나가 통과하는 다섯 번의 모델 응답."""
    return [T("generate_front", candidate=c), T("report_check", candidate=c, view="front", verdicts=V("front")),
            T("make_profile", candidate=c), T("report_check", candidate=c, view="profile", verdicts=V("profile")),
            T("accept_candidate", candidate=c)]


def fail_front(c, fix=None):
    """정면 한 장 만들고 실패로 보고 (특징 하나가 안 보임)."""
    g = T("generate_front", candidate=c, fix_line_id=fix) if fix else T("generate_front", candidate=c)
    return [g, T("report_check", candidate=c, view="front", verdicts=V("front", nose="no"))]


class Harness(unittest.TestCase):
    """임시 데이터 루트 + 가짜 전송 두 개 + 빌드 하나."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="builder-t3-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.logs = self.root / "build_logs"

    def make(self, model_script, image_script, agent_cfg=None, image_cfg=None):
        self.mt = F.FakeTransport(model_script)
        self.mc = model_client.ModelClient(self.mt, data_root=self.root, config=agent_cfg or AGENT_CFG)
        self.it = FakeImageTransport(image_script)
        self.ic = ImageClient(self.it, data_root=self.root, config=image_cfg or IMAGE_CFG)

    def run_build(self, model_script, image_script, table=None, agent_cfg=None, image_cfg=None, **kw):
        self.make(model_script, image_script, agent_cfg, image_cfg)
        return build.run_build(PICKS, model_client=self.mc, image_client=self.ic, detector=fake_detector,
                               config=table or TABLE, face_settings=SETTINGS, seed=SEED, log_dir=self.logs, **kw)

    def log(self, result):
        return build_log.read_log(result.log_path)

    def refusals(self, result):
        return [t for t in self.log(result)["turns"] if t["refused"]]

    def image_prompts(self):
        return [(kind, req["prompt"]) for kind, req in self.it.calls]


class HappyPath(Harness):
    def test_three_candidates_with_six_images(self):
        """AC-3: 모두 통과하면 후보 3개, 이미지 정확히 6장."""
        script = happy(1) + happy(2) + happy(3)
        images = [FRONT_OK, PROFILE_OK] * 3
        r = self.run_build(script, images)
        self.assertEqual(r.status, "done")
        self.assertEqual(r.stop_reason, "three_accepted")
        self.assertEqual(r.images_used, 6)
        self.assertEqual(len(self.it.calls), 6)
        self.assertEqual([c["candidate"] for c in r.candidates], [1, 2, 3])
        self.assertEqual(r.turns, 15)
        for c in r.candidates:
            self.assertEqual(c["front"]["png"], FRONT_OK)
            self.assertEqual(c["profile"]["png"], PROFILE_OK)
            self.assertEqual(len(c["front"]["landmarks"]), 478)
            self.assertTrue(c["front"]["code_check"]["ok"] and c["profile"]["code_check"]["ok"])
        # 후보마다 다른 장면 (seed 로 고른 순서)
        self.assertEqual([c["scene_id"] for c in r.candidates], SCENES[:3])
        self.assertEqual(len(set(c["scene_id"] for c in r.candidates)), 3)

    def test_prompts_equal_t1_prompts(self):
        """AC-1 (seam): 보낸 프롬프트 = T1 의 front_prompt / profile_prompt, 측면은 정면 PNG 를 고친다."""
        self.run_build(happy(1) + happy(2) + happy(3), [FRONT_OK, PROFILE_OK] * 3)
        want = []
        for i in range(3):
            want += [("generate", PR.front_prompt(PICKS, SCENES[i], TABLE)), ("edit", PR.profile_prompt(PICKS, TABLE))]
        self.assertEqual(self.image_prompts(), want)
        for kind, req in self.it.calls:
            if kind == "edit":
                self.assertEqual(req["image"], FRONT_OK)

    def test_label_choice_is_stated(self):
        """라벨: 이미지는 띠 없는 원본이고, API 가 label.original 띠를 붙여야 한다고 결과에 적는다."""
        r = self.run_build(happy(1) + happy(2) + happy(3), [FRONT_OK, PROFILE_OK] * 3)
        self.assertEqual((r.label_key, r.label_applied), ("label.original", False))
        for c in r.candidates:
            self.assertEqual((c["label_key"], c["label_applied"]), ("label.original", False))
        strings = json.loads((S.SIM_DIR / "strings.json").read_text(encoding="utf-8"))
        self.assertIn("label.original", strings["ko"])
        self.assertEqual(self.log(r)["label"], {"key": "label.original", "applied": False, "added_by": "api"})

    def test_request_shape(self):
        """모델 요청: 설정의 Haiku 모델, face_check 의 max_tokens, 도구 여섯 개, 도구 하나씩, 이미지 블록."""
        self.run_build(happy(1) + happy(2) + happy(3), [FRONT_OK, PROFILE_OK] * 3)
        r0 = self.mt.requests[0]
        self.assertEqual(r0["model"], AGENT_CFG["model"])
        self.assertEqual(r0["max_tokens"], AGENT_CFG["max_tokens"]["face_check"])
        self.assertEqual([t["name"] for t in r0["tools"]], list(tools.TOOL_NAMES))
        self.assertEqual(r0["tool_choice"], {"type": "any", "disable_parallel_tool_use": True})
        self.assertEqual(r0["system"], "\n".join(TABLE["agent"]["judge_prompts"]["face_check"]))
        # 둘째 요청의 마지막 메시지 = 정면 이미지와 코드 확인 결과가 담긴 tool_result
        last = self.mt.requests[1]["messages"][-1]
        tr = last["content"][0]
        self.assertEqual(tr["type"], "tool_result")
        self.assertEqual([b["type"] for b in tr["content"]], ["text", "image"])
        body = json.loads(tr["content"][0]["text"])
        self.assertTrue(body["code_check"]["landmarks_found"])
        self.assertEqual(body["status"]["images_left"], 11)
        # 첫 메시지에 고른 값이 들어 있다 (계정 정보 없음)
        intro = self.mt.requests[0]["messages"][0]["content"][0]["text"]
        for tid, vid in FULL.items():
            self.assertIn('"trait": "%s", "value": "%s"' % (tid, vid), intro)


class RetriesAndBudget(Harness):
    def test_nothing_passes_none_passed_within_12_images(self):
        """AC-4: 모두 실패하면 이미지 12장 이하, 장면마다 다시 만들기 2번 이하, 결과 none_passed."""
        script = []
        for c in (1, 2, 3):
            script += fail_front(c) + fail_front(c, "trait_wrong") + fail_front(c, "trait_wrong")
            script += [T("generate_front", candidate=c, fix_line_id="trait_wrong"),   # 3번 다 썼다: 거절
                       T("drop_candidate", candidate=c, reason_id="retries_used")]
        script += fail_front(4) + fail_front(4, "trait_wrong") + [T("generate_front", candidate=4, fix_line_id="trait_wrong")]
        r = self.run_build(script, [FRONT_OK] * 12)
        self.assertEqual(r.status, "none_passed")
        self.assertEqual(r.stop_reason, "images_used_up")
        self.assertEqual(r.candidates, [])
        self.assertEqual(r.images_used, 12)
        self.assertEqual(len(self.it.calls), 12)
        log = self.log(r)
        per = {}
        for p in log["prompts"]:
            per[(p["candidate"], p["view"])] = per.get((p["candidate"], p["view"]), 0) + 1
        self.assertTrue(all(n <= 3 for n in per.values()), per)
        self.assertEqual(sum("no retries left" in t["result"]["message"] for t in self.refusals(r)), 3)

    def test_retry_prompt_has_exactly_one_fix_line(self):
        """AC-1: 다시 만들기 = 같은 프롬프트 + 승인된 고침 문장 정확히 하나."""
        script = fail_front(1) + fail_front(1, "trait_wrong") + [T("finish")]
        self.run_build(script, [FRONT_OK] * 2)
        base = PR.front_prompt(PICKS, SCENES[0], TABLE)
        (k1, p1), (k2, p2) = self.image_prompts()
        self.assertEqual(p1, base)
        self.assertEqual(p2, base + " " + FIX["trait_wrong"])
        for fid, line in FIX.items():
            self.assertEqual(p2.count(line), 1 if fid == "trait_wrong" else 0)

    def test_retry_needs_a_valid_fix_line_id(self):
        """고침 문장 id 는 코드가 검사한다: 없음, 숫자, 목록, 지어낸 글은 거절 (이미지 호출 없음)."""
        script = fail_front(1) + [T("generate_front", candidate=1), T("generate_front", candidate=1, fix_line_id=5),
                                  T("generate_front", candidate=1, fix_line_id=["trait_wrong"]),
                                  T("generate_front", candidate=1, fix_line_id="Make the face look nicer."),
                                  T("finish")]
        r = self.run_build(script, [FRONT_OK])
        self.assertEqual(len(self.it.calls), 1)
        self.assertEqual(len(self.refusals(r)), 4)
        self.assertEqual(r.status, "none_passed")

    def test_budget_out_keeps_what_passed(self):
        """AC-4 / 이야기 25: 12장을 다 쓰면 넘는 호출은 거절되고, 통과한 후보만 돌려준다."""
        script = happy(1)                                                          # 이미지 2장
        script += fail_front(2) + fail_front(2, "trait_wrong") + fail_front(2, "trait_wrong")   # 3장
        script += [T("drop_candidate", candidate=2, reason_id="retries_used")]
        script += fail_front(3) + fail_front(3, "trait_wrong")                                  # 2장
        script += [T("drop_candidate", candidate=3, reason_id="front_failed")]
        script += fail_front(4) + [T("generate_front", candidate=4, fix_line_id="trait_wrong"),
                                   T("report_check", candidate=4, view="front", verdicts=V("front"))]
        bad_profile = [T("report_check", candidate=4, view="profile", verdicts=V("profile", same_person="no"))]
        script += [T("make_profile", candidate=4)] + bad_profile
        script += [T("make_profile", candidate=4, fix_line_id="different_person")] + bad_profile
        script += [T("make_profile", candidate=4, fix_line_id="different_person"),   # 12번째 이미지
                   T("generate_front", candidate=5),                                   # 예산 초과: 거절
                   T("make_profile", candidate=4, fix_line_id="different_person"),   # 다시 만들기 다 씀: 거절
                   T("report_check", candidate=4, view="profile", verdicts=V("profile")),
                   T("accept_candidate", candidate=4)]
        images = [FRONT_OK, PROFILE_OK] + [FRONT_OK] * 5 + [FRONT_OK, FRONT_OK] + [PROFILE_OK] * 3
        r = self.run_build(script, images)
        self.assertEqual((r.status, r.stop_reason), ("done", "images_used_up"))
        self.assertEqual([c["candidate"] for c in r.candidates], [1, 4])
        self.assertEqual((r.images_used, len(self.it.calls)), (12, 12))
        msgs = [t["result"]["message"] for t in self.refusals(r)]
        self.assertEqual(sum("image budget of this build is used up" in m for m in msgs), 1)
        self.assertEqual(sum("no retries left for the profile of candidate 4" in m for m in msgs), 1)
        # 측면은 언제나 통과한 정면을 고친다
        self.assertEqual(r.candidates[1]["profile"]["attempt"], 3)

    def test_image_call_failure_counts_and_is_reported(self):
        script = [T("generate_front", candidate=1), T("generate_front", candidate=1, fix_line_id="face_too_small"),
                  T("finish")]
        r = self.run_build(script, [image_api_error(), FRONT_OK])
        first = self.log(r)["turns"][0]["result"]
        self.assertEqual((first["ok"], first["error"], first["kind"]), (False, "image_call_failed", "api_error"))
        self.assertEqual(r.images_used, 2)


class AcceptRules(Harness):
    def test_accept_refused_without_landmarks_or_passing_reports(self):
        """AC-5: 랜드마크 없음, 보고 없음, 실패한 보고면 accept_candidate 는 거절되고 후보는 받아들여지지 않는다."""
        script = [
            T("accept_candidate", candidate=1),                                          # 시작 안 한 후보
            T("generate_front", candidate=1),
            T("accept_candidate", candidate=1),                                          # 정면 보고 없음
            T("report_check", candidate=1, view="front", verdicts=V("front")),
            T("accept_candidate", candidate=1),                                          # 측면 없음
            T("make_profile", candidate=1),                                              # 얼굴 못 찾음
            T("report_check", candidate=1, view="profile", verdicts=V("profile")),       # 모델은 yes
            T("accept_candidate", candidate=1),                                          # 랜드마크 없음
            T("make_profile", candidate=1, fix_line_id="face_too_small"),
            T("accept_candidate", candidate=1),                                          # 측면 보고 없음
            T("report_check", candidate=1, view="profile", verdicts=V("profile", nose="no")),
            T("accept_candidate", candidate=1),                                          # 실패한 보고
            T("finish"),
        ]
        r = self.run_build(script, [FRONT_OK, NO_FACE, PROFILE_OK])
        self.assertEqual(r.status, "none_passed")
        self.assertEqual(r.candidates, [])
        msgs = [t["result"]["message"] for t in self.refusals(r)]
        self.assertEqual(len(msgs), 6, msgs)
        self.assertIn("has not been started", msgs[0])
        self.assertIn("report_check for the front of candidate 1 is missing", msgs[1])
        self.assertIn("has no profile image", msgs[2])
        self.assertIn("landmarks were not found in the profile", msgs[3])
        self.assertIn("report_check for the profile of candidate 1 is missing", msgs[4])
        self.assertIn("did not pass the check report", msgs[5])

    def test_two_faces_or_left_profile_fail_even_when_judge_says_yes(self):
        """AC-6: 얼굴 둘, 왼쪽을 향한 측면은 판정이 모두 yes 여도 코드에서 실패한다."""
        script = [
            T("generate_front", candidate=1),                                            # 얼굴 둘
            T("report_check", candidate=1, view="front", verdicts=V("front")),
            T("make_profile", candidate=1),                                              # 정면 미통과: 거절
            T("accept_candidate", candidate=1),                                          # 거절
            T("generate_front", candidate=1, fix_line_id="more_than_one_face"),
            T("report_check", candidate=1, view="front", verdicts=V("front")),
            T("make_profile", candidate=1),                                              # 왼쪽을 향함
            T("report_check", candidate=1, view="profile", verdicts=V("profile")),
            T("accept_candidate", candidate=1),                                          # 거절
            T("finish"),
        ]
        r = self.run_build(script, [TWO_FACES, FRONT_OK, PROFILE_LEFT])
        self.assertEqual((r.status, r.candidates), ("none_passed", []))
        log = self.log(r)
        self.assertEqual([(v["view"], v["report_passed"], v["passed"], v["code_check"]["reason"]) for v in log["verdicts"]],
                         [("front", True, False, "multiple_faces"), ("front", True, True, None),
                          ("profile", True, False, "wrong_direction")])
        msgs = [t["result"]["message"] for t in self.refusals(r)]
        self.assertIn("only after the front of candidate 1 passed", msgs[0])
        self.assertIn("landmarks were not found in the front", msgs[1])
        self.assertIn("failed the code check (wrong_direction)", msgs[2])


class BadInputs(Harness):
    def test_bad_tool_inputs_are_refusals_not_exceptions(self):
        two = F.tool_uses_response(F.tool_use_block("generate_front", {"candidate": 1}),
                                   F.tool_use_block("finish", {}))
        script = [
            T("generate_front", candidate=True), T("generate_front", candidate="1"), T("generate_front", candidate=0),
            T("generate_front", candidate=7), T("generate_front", candidate=2), T("make_profile", candidate=1),
            T("report_check", candidate=1, view="front", verdicts=[]), T("drop_candidate", candidate=1, reason_id="other"),
            T("write_prompt", text="anything"), F.tool_use_response("generate_front", "1"),
            T("generate_front", candidate=1, fix_line_id="trait_wrong"),   # 첫 시도에는 고침 문장 없음
            two,                                                            # 첫 도구만 실행, 둘째는 거절
            T("report_check", candidate=1, view="side", verdicts=V("front")),
            T("report_check", candidate=1, view="front", verdicts=V("front")[:-1]),
            T("report_check", candidate=1, view="front", verdicts=V("front")),
            T("report_check", candidate=1, view="front", verdicts=V("front")),   # 같은 이미지 두 번
            T("drop_candidate", candidate=1, reason_id="bored"),
            T("drop_candidate", candidate=1, reason_id="other"),
            T("generate_front", candidate=1, fix_line_id="trait_wrong"),         # 이미 버린 후보
            T("finish"),
        ]
        r = self.run_build(script, [FRONT_OK])
        self.assertEqual(r.status, "none_passed")
        self.assertEqual(r.stop_reason, "finish")
        self.assertEqual(len(self.it.calls), 1)
        turns = self.log(r)["turns"]
        refused = [t["refused"] for t in turns]
        self.assertEqual(refused.count(False), 4)   # 정면 하나, 보고 하나, 버리기 하나, finish
        # 두 도구 응답: 다음 요청에 tool_result 두 개, 둘째는 오류 표시
        two_results = [m for m in self.mt.requests[12]["messages"] if m["role"] == "user"][-1]["content"]
        self.assertEqual(len(two_results), 2)
        self.assertEqual([b["is_error"] for b in two_results], [False, True])


class Stops(Harness):
    def test_turn_cap_stops_a_model_that_never_finishes(self):
        """AC-7: finish 를 부르지 않는 모델은 모델 호출 수 상한에서 멈추고, 예외가 아니라 결과가 나온다."""
        table = copy.deepcopy(TABLE)
        table["agent"]["max_model_turns"] = 5
        r = self.run_build([T("drop_candidate", candidate=1, reason_id="other")] * 5, [], table=table)
        self.assertEqual((r.status, r.stop_reason, r.turns), ("none_passed", "turn_cap", 5))
        self.assertEqual(len(self.mt.calls), 5)

    def test_turn_cap_from_config(self):
        """설정의 상한 (40) 으로도 멈춘다."""
        cap = TABLE["agent"]["max_model_turns"]
        r = self.run_build([T("drop_candidate", candidate=1, reason_id="other")] * cap, [])
        self.assertEqual((r.stop_reason, r.turns, len(self.mt.calls)), ("turn_cap", cap, cap))

    def test_model_without_tool_stops(self):
        r = self.run_build([F.text_response("FICTIONAL done")], [])
        self.assertEqual((r.status, r.stop_reason), ("none_passed", "model_stopped"))

    def test_cancel_stops_after_the_current_call(self):
        """취소: 지금 모델 호출이 끝난 뒤 멈춘다 (그 응답의 이미지 도구는 실행하지 않는다)."""
        flag = threading.Event()

        def cancel_then_profile(_req):
            flag.set()
            return T("make_profile", candidate=1)
        script = [T("generate_front", candidate=1), T("report_check", candidate=1, view="front", verdicts=V("front")),
                  cancel_then_profile]
        r = self.run_build(script, [FRONT_OK], cancel_flag=flag)
        self.assertEqual((r.status, r.stop_reason, r.turns), ("cancelled", "cancelled", 3))
        self.assertEqual(len(self.it.calls), 1)

    def test_cancel_before_start_makes_no_call(self):
        flag = threading.Event()
        flag.set()
        r = self.run_build([], [], cancel_flag=flag)
        self.assertEqual(r.status, "cancelled")
        self.assertEqual((len(self.mt.calls), len(self.it.calls)), (0, 0))

    def test_unexpected_error_writes_failed_log_then_raises(self):
        """뜻밖의 예외(검출기 오류): 빌드 기록을 failed 로 쓰고 (클래스 이름만, 메시지 없음) 예외를 다시 올린다."""
        def broken_detector(_img):
            raise RuntimeError("FICTIONAL secret detail")
        self.make([T("generate_front", candidate=1)], [FRONT_OK])
        with self.assertRaises(RuntimeError):
            build.run_build(PICKS, model_client=self.mc, image_client=self.ic, detector=broken_detector,
                            config=TABLE, face_settings=SETTINGS, seed=SEED, log_dir=self.logs)
        files = list(self.logs.glob("build-*.json"))
        self.assertEqual(len(files), 1)
        log = build_log.read_log(files[0])
        self.assertEqual((log["status"], log["stop_reason"], log["error"]), ("failed", "unexpected_error", "RuntimeError"))
        self.assertEqual(log["turns"][-1]["result"], {"ok": False, "error": "unexpected_error", "kind": "RuntimeError"})
        self.assertEqual(log["images_used"], 1)
        self.assertNotIn("secret detail", files[0].read_text(encoding="utf-8"))

    def test_new_front_resets_the_profile(self):
        """정면을 다시 만들면 측면 이미지와 측면 시도 수가 새로 시작하고, 결과가 모델에게 알린다."""
        script = [T("generate_front", candidate=1), T("report_check", candidate=1, view="front", verdicts=V("front")),
                  T("make_profile", candidate=1),
                  T("report_check", candidate=1, view="profile", verdicts=V("profile", same_person="no")),
                  T("generate_front", candidate=1, fix_line_id="different_person"),
                  T("report_check", candidate=1, view="front", verdicts=V("front")),
                  T("make_profile", candidate=1),                 # 새 정면의 첫 측면: 고침 문장 없이 된다
                  T("finish")]
        r = self.run_build(script, [FRONT_OK, PROFILE_OK, FRONT_OK, PROFILE_OK])
        turns = self.log(r)["turns"]
        self.assertTrue(turns[4]["result"]["profile_reset"])
        self.assertTrue(turns[6]["result"]["ok"])
        self.assertEqual(turns[6]["result"]["attempt"], 1)
        self.assertEqual(self.image_prompts()[-1], ("edit", PR.profile_prompt(PICKS, TABLE)))

    def test_model_error_gives_failed(self):
        r = self.run_build([F.api_error()], [])
        self.assertEqual((r.status, r.stop_reason, r.error_kind), ("failed", "model_error", "api_error"))


class Caps(Harness):
    def test_image_log_at_cap_gives_budget_reached_with_no_call(self):
        """AC-8: 이미지 사용량 기록이 상한이면 budget_reached, 이미지 호출도 Haiku 호출도 없다."""
        image_usage.append_usage(self.root, image_usage.usage_line(
            "generate", IMAGE_CFG["model"], 0, 0, 0, IMAGE_CFG["rates_usd_per_million"], usd=IMAGE_CFG["cap_usd"]))
        r = self.run_build(happy(1), [FRONT_OK, PROFILE_OK])
        self.assertEqual((r.status, r.stop_reason), ("budget_reached", "budget_reached"))
        self.assertEqual((len(self.it.calls), len(self.mt.calls)), (0, 0))

    def test_unreadable_image_log_gives_budget_reached(self):
        path = image_usage.usage_path(self.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not json\n", encoding="utf-8")
        r = self.run_build(happy(1), [FRONT_OK, PROFILE_OK])
        self.assertEqual(r.status, "budget_reached")
        self.assertEqual(len(self.it.calls), 0)

    def test_image_cap_mid_build_keeps_accepted(self):
        """이미지 상한에 빌드 중간에 닿으면: 그 호출은 나가지 않고, 받아들인 후보는 남는다."""
        cfg = dict(IMAGE_CFG, cap_usd=0.1)
        script = happy(1) + [T("generate_front", candidate=2),
                             T("report_check", candidate=2, view="front", verdicts=V("front")),
                             T("make_profile", candidate=2)]
        r = self.run_build(script, [FRONT_OK, PROFILE_OK, FRONT_OK, PROFILE_OK], image_cfg=cfg)
        self.assertEqual(r.status, "budget_reached")
        self.assertEqual([c["candidate"] for c in r.candidates], [1])
        self.assertEqual(len(self.it.calls), 3)
        self.assert_counts_match(r)

    def test_image_cap_on_a_new_candidate(self):
        """상한에 닿은 호출은 세지도 기록하지도 않는다: 이미지 수 = 전송 호출 수, 기록 줄 = 모델 호출 수."""
        cfg = dict(IMAGE_CFG, cap_usd=0.09)
        r = self.run_build(happy(1) + happy(2), [FRONT_OK, PROFILE_OK] * 2, image_cfg=cfg)
        self.assertEqual((r.status, [c["candidate"] for c in r.candidates]), ("budget_reached", [1]))
        self.assertEqual((r.images_used, len(self.it.calls)), (2, 2))
        self.assert_counts_match(r)
        # 나가지 않은 2번 후보 정면은 기록되지 않는다
        self.assertEqual([p["candidate"] for p in self.log(r)["prompts"]], [1, 1])

    def assert_counts_match(self, r):
        log = self.log(r)
        self.assertEqual(r.images_used, len(self.it.calls))
        self.assertEqual(log["images_used"], len(self.it.calls))
        self.assertEqual([p["prompt"] for p in log["prompts"]], [p for _k, p in self.image_prompts()])
        self.assertEqual(len(log["turns"]), len(self.mt.calls))
        self.assertEqual(log["turns"][-1]["result"], {"ok": False, "error": "image_budget_reached"})

    def test_haiku_log_at_cap_gives_budget_reached(self):
        """AC-8: Haiku 사용량 기록이 상한(USD 30)이면 budget_reached, 아무 호출도 없다."""
        agent_usage.append_usage(self.root, agent_usage.usage_line(
            "agent_turn", AGENT_CFG["model"], 0, 0, 0, 0, AGENT_CFG["rates_usd_per_million"], usd=AGENT_CFG["cap_usd"]))
        r = self.run_build(happy(1), [FRONT_OK, PROFILE_OK])
        self.assertEqual(r.status, "budget_reached")
        self.assertEqual((len(self.mt.calls), len(self.it.calls)), (0, 0))

    def test_haiku_cap_mid_build(self):
        cfg = dict(AGENT_CFG, cap_usd=0.00005)   # 가짜 응답 하나 = USD 0.00002
        r = self.run_build(happy(1), [FRONT_OK, PROFILE_OK], agent_cfg=cfg)
        self.assertEqual(r.status, "budget_reached")
        self.assertEqual(len(self.mt.calls), 3)

    def test_judge_calls_are_in_the_haiku_usage_log(self):
        """AC-8: 모든 판정 호출은 기존 Haiku 사용량 기록에 call_type face_check 로 남는다."""
        r = self.run_build(happy(1) + happy(2) + happy(3), [FRONT_OK, PROFILE_OK] * 3)
        lines = agent_usage.read_usage(self.root)
        self.assertEqual([x["call_type"] for x in lines], ["face_check"] * r.turns)
        self.assertAlmostEqual(r.usd_haiku, agent_usage.total_usd(self.root), places=6)
        self.assertAlmostEqual(r.usd_image, image_usage.total_usd(self.root), places=6)


class BuildLogFile(Harness):
    def test_log_has_everything(self):
        """AC-9: 고른 값, 프롬프트, 장면과 seed, 모든 도구 호출과 결과, 모든 판정, 이미지 수, 비용, 시간."""
        r = self.run_build(happy(1) + happy(2) + happy(3), [FRONT_OK, PROFILE_OK] * 3, log_meta={"account": "fict-1"})
        self.assertEqual(Path(r.log_path).parent, self.logs)
        log = self.log(r)
        self.assertEqual(log["picks"], FULL)
        self.assertEqual(log["seed"], SEED)
        self.assertEqual(log["scenes"], {str(i + 1): s for i, s in enumerate(SCENES)})
        self.assertEqual([p["prompt"] for p in log["prompts"]], [p for _k, p in self.image_prompts()])
        self.assertEqual([p["scene_id"] for p in log["prompts"] if p["view"] == "front"], SCENES[:3])
        self.assertEqual(len(log["turns"]), 15)
        for t in log["turns"]:
            self.assertIn(t["tool"], tools.TOOL_NAMES)
            self.assertIsInstance(t["input"], dict)
            self.assertIsInstance(t["result"], dict)
        self.assertEqual(len(log["verdicts"]), 6)
        self.assertTrue(all(len(v["verdicts"]) > len(FULL) for v in log["verdicts"]))
        self.assertEqual(log["images_used"], 6)
        self.assertAlmostEqual(log["usd"]["total"], r.usd, places=6)
        self.assertGreater(log["usd"]["image"], 0)
        self.assertGreater(log["usd"]["haiku"], 0)
        self.assertIsInstance(log["seconds"], float)
        self.assertEqual((log["status"], log["stop_reason"]), ("done", "three_accepted"))
        self.assertEqual(log["meta"], {"account": "fict-1"})
        self.assertEqual(len(log["candidates"]), 3)
        # 이미지 바이트(base64)는 기록에 없다
        self.assertNotIn("iVBOR", Path(r.log_path).read_text(encoding="utf-8"))

    def test_log_written_on_budget_stop_too(self):
        agent_usage.append_usage(self.root, agent_usage.usage_line(
            "agent_turn", AGENT_CFG["model"], 0, 0, 0, 0, AGENT_CFG["rates_usd_per_million"], usd=AGENT_CFG["cap_usd"]))
        r = self.run_build([], [])
        self.assertEqual(self.log(r)["status"], "budget_reached")

    def test_default_log_dir_is_git_ignored(self):
        path = build_log.default_log_dir() / "build-x.json"
        rel = path.relative_to(S.REPO_ROOT)
        out = subprocess.run(["git", "check-ignore", "-q", str(rel)], cwd=str(S.REPO_ROOT))
        self.assertEqual(out.returncode, 0, rel)


class ConfigAndSafety(unittest.TestCase):
    def test_new_call_types(self):
        for ct in ("face_check", "illustration_check"):
            self.assertIn(ct, settings.CALL_TYPES)
            self.assertIn(ct, AGENT_CFG["call_types"])
            self.assertIn(ct, AGENT_CFG["max_tokens"])
            self.assertIn(ct, AGENT_CFG["effort"])

    def test_builder_config_agent_section(self):
        # 주인이 2026-11-27 에 승인했다 (커밋 1304c6b)
        self.assertEqual(TABLE["status"], "APPROVED")
        limits, prompt = build.agent_settings(TABLE)
        self.assertEqual((limits["max_images"], limits["max_retries_per_image"], limits["target_candidates"]),
                         (12, 2, 3))
        for word in list(tools.TOOL_NAMES) + list(FC.FRONT_ITEMS) + list(FC.PROFILE_ITEMS) + ["not_in_frame"]:
            self.assertIn(word, prompt)
        ill = TABLE["agent"]["judge_prompts"]["illustration_check"]
        self.assertTrue(ill["prompt"] and all(isinstance(x, str) and x for x in ill["prompt"]))
        # ADR 0001 의 네 조건 (ADR 0015 가 만든 얼굴에 쓴다), 순서와 id 고정
        self.assertEqual([c["id"] for c in ill["conditions"]],
                         ["visible_in_one_view", "right_region_and_direction", "nothing_else_changed",
                          "looks_like_real_photo"])
        self.assertTrue(all(isinstance(c["text"], str) and c["text"] for c in ill["conditions"]))
        texts = " ".join(TABLE["agent"]["judge_prompts"]["face_check"] + ill["prompt"]
                         + [c["text"] for c in ill["conditions"]]).lower()
        for w in ("need", "flaw", "problem", "ideal", "필요", "추천", "적합", "결점", "문제", "surgery"):
            self.assertNotIn(w, texts)

    def test_bad_agent_config_is_an_error(self):
        for k, v in (("max_images", 0), ("max_retries_per_image", "2"), ("max_candidates", 99),
                     ("drop_reasons", []), ("judge_prompts", {})):
            t = copy.deepcopy(TABLE)
            t["agent"][k] = v
            with self.assertRaises(P.BuilderConfigError):
                build.agent_settings(t)

    def test_new_modules_use_no_real_api(self):
        """이 단위의 모듈은 진짜 전송을 만들지 않고, .env 를 읽지 않는다 (호출은 넘겨받은 클라이언트로만)."""
        for name in ("build.py", "tools.py", "face_check.py", "build_log.py"):
            src = (S.SIM_DIR / "builder" / name).read_text(encoding="utf-8")
            for w in ("import anthropic", "import openai", "real_transport", "read_api_key", ".env",
                      "Anthropic(", "OpenAI("):
                self.assertNotIn(w, src, (name, w))


if __name__ == "__main__":
    unittest.main()

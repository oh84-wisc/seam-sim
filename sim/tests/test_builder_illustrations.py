"""얼굴 만들기 T5 테스트: 만든 얼굴의 예시 그림 대기열과 자동 확인 (ADR 0015, AC-14, AC-15, AC-18).

- 모든 얼굴, 이미지, 랜드마크, 설정은 가상(FICTIONAL)이다. 실제 얼굴도 샘플 얼굴도 아니다.
- 방법은 테스트 대역(methods/fake.py, allow_fake=True)만 쓴다. 모델을 읽지 않는다.
- Haiku 판정은 가짜 전송(agent.fake_client.FakeTransport)을 기존 ModelClient 에 넣어 쓴다 (사용량 기록, 상한 그대로).
- 얼굴 검출기는 가짜 함수다 (mediapipe 없음). 모든 파일은 임시 폴더에만 쓴다. 네트워크도 유료 API 도 없다.
"""
import json
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

import sim_support as S
from sim_support import FICTIONAL, copy_config_dir, synthetic_image

import numpy as np
from PIL import Image

from agent import fake_client as F
from agent import model_client, settings as agent_settings
from agent import usage as agent_usage
from builder import illustration_check as IC
from builder import illustrations as IL
from builder import picks as P
from builder import store
from imagegen.fake import fake_png
from simulator import config, face_input, fixture, labels, paths, runner

AGENT_CFG = agent_settings.load_agent_config()
VCS = config.load_visible_changes()
BASE_SEED = 987654321
OFFSET = config.load_settings()["profile_seed_offset"]
FRONT_LM = fixture.fixture_landmarks(VCS)            # 가상 정면 랜드마크 (FICTIONAL)
PROFILE_LM = fixture.fixture_profile_landmarks(VCS)  # 가상 측면 랜드마크 (FICTIONAL)
BUILT_ID = "built-0123456789ab"
ACCOUNT = "demo_alice_t5"   # 가상 계정 id: 어떤 요청에도 나오면 안 된다

FAKE = {
    "name_key": "method.A.name", "runner": "simulator.methods.fake:FakeWholeChange", "process": "in_process",
    "model_folder": None, "working_size": 256, "steps": None, "guidance": None, "quantization": None,
    "feather_frac_of_W": 0.03, "native_mask": False, "seeded": True, "deterministic": False,
    "uses_edit_prompt": True, "run_locally": None, "settings_source": FICTIONAL,
}
METHODS = {"FW": FAKE, "FW2": dict(FAKE)}


def cell(vc, method="FW", version=1, frozen=True, dropped=False, **extra):
    c = {"cell": "%s.%s" % (vc, method), "visible_change": vc, "method": method, "version": version,
         "edit_prompt": "FICTIONAL front edit prompt %s v%d" % (vc, version), "prompt_source": "FICTIONAL",
         "profile_edit_prompt": "FICTIONAL profile edit prompt %s v%d" % (vc, version),
         "profile_prompt_source": "FICTIONAL", "dropped": dropped, "frozen": frozen,
         "frozen_at": "2026-11-20" if frozen else None}
    c.update(extra)
    return c


# P-03 은 LoRA 셀 (고정된 체크포인트와 강도가 worker 로 가는지 본다)
CELLS = [cell("P-01"), cell("P-03", "FW2", lora_checkpoint={"folder": "fict-lora", "file": "p03.safetensors"},
                            lora_strength=0.85),
         cell("P-06"), cell("P-07", frozen=False), cell("P-08", dropped=True)]


def chosen_for(*vcs):
    out = {vc: None for vc in VCS}
    for vc in vcs:
        c = next(x for x in CELLS if x["visible_change"] == vc)
        out[vc] = {"cell": c["cell"], "version": c["version"], "method": c["method"]}
    return out


def traits(**over):
    base = {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"}
    base.update(over)
    return {t: {"value": v, "confirmed": True} for t, v in base.items()}


# ---------------- 가짜 판정 ----------------
def verdict(*no_ids, drop=()):
    """가짜 판정 응답: no_ids 는 no, drop 은 빠진 조건, 나머지는 yes."""
    conds = [{"id": i, "answer": "no" if i in no_ids else "yes", "reason": "FICTIONAL reason"}
             for i in IC.CONDITION_IDS if i not in drop]
    return F.json_response({"conditions": conds})


PASS = verdict
FAIL = lambda: verdict("visible_in_one_view")  # noqa: E731


class FakeDetector:
    """가짜 검출기: 언제나 정면 가짜 랜드마크 하나. no_face_calls 번째(1부터) 호출에서는 얼굴 없음."""

    def __init__(self, no_face_calls=()):
        self.calls = 0
        self.no_face_calls = set(no_face_calls)

    def __call__(self, img):
        self.calls += 1
        if self.calls in self.no_face_calls:
            return []
        return [S.stub_profile_landmarks(turn=0.0)]


class Recorder:
    """기본 방법 실행기를 감싸서 worker 에 넘어간 (프롬프트, 시드) 와 LoRA 옵션을 적는다."""

    def __init__(self):
        self.calls = []
        self.loras = []
        self.opened = 0

    def factory(self, ctx, c):
        self.opened += 1
        inner = runner.open_cell_runner(ctx, c, allow_fake=True)
        self.loras.append(inner.method.entry.get("lora"))
        rec = self

        class Wrapped:
            starts = 0

            def ensure(self):
                inner.ensure()

            def generate(self, face_in, vc_id, vc, edit_prompt, seed):
                rec.calls.append({"vc": vc_id, "view": face_in["view"], "prompt": edit_prompt, "seed": seed})
                return inner.generate(face_in, vc_id, vc, edit_prompt, seed)

            def close(self):
                inner.close()

        return Wrapped()


class GatedRecorder(Recorder):
    """generate 첫 호출에서 멈춰 서는 기록기 (다른 스레드에서 동시에 부르는 상황을 만든다)."""

    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()

    def factory(self, ctx, c):
        w = super().factory(ctx, c)
        gen = w.generate
        rec = self

        def generate(*a, **k):
            rec.started.set()
            assert rec.release.wait(30), "test gate never released"
            return gen(*a, **k)
        w.generate = generate
        return w


def write_face_input(root, fid, view, lm, seed):
    """만든 얼굴의 얼굴 입력 한 장면 (face_input 모듈과 같은 모양, 가상 이미지 + 가상 랜드마크)."""
    d = paths.face_input_dir(fid, view, root)
    d.mkdir(parents=True, exist_ok=True)
    Image.fromarray(synthetic_image(1024, 1024, seed=seed)).save(d / face_input.IMAGE_FILE, compress_level=1)
    (d / face_input.LANDMARKS_FILE).write_text(json.dumps({"count": 478, "size": 1024,
                                                           "landmarks": np.asarray(lm).tolist()}))
    (d / face_input.META_FILE).write_text(json.dumps({"face_id": fid, "view": view, "image_sha256": "0" * 64,
                                                      "source": "built", "note": FICTIONAL}))


class Harness(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="builder-t5-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "FICTIONAL.txt").write_text(FICTIONAL)
        self.config_dir = copy_config_dir(self.tmp / "config")
        (self.config_dir / "methods.json").write_text(json.dumps({"methods": METHODS}), encoding="utf-8")
        s = json.loads((self.config_dir / "simulator_config.json").read_text(encoding="utf-8"))
        s["base_seed"] = BASE_SEED
        (self.config_dir / "simulator_config.json").write_text(json.dumps(s), encoding="utf-8")
        self.built = self.tmp / "built"
        write_face_input(self.built, BUILT_ID, "front", FRONT_LM, 11)
        write_face_input(self.built, BUILT_ID, "profile", PROFILE_LM, 12)
        (self.built / "illustrations").mkdir()
        self.data = self.tmp / "data"   # Haiku 사용량 기록 자리
        self.font = labels.load_font()

    def built_face(self, **trait_over):
        return {"built_face_id": BUILT_ID, "kind": "built", "traits": traits(**trait_over),
                "face_input_root": str(self.built), "illustrations_dir": str(self.built / "illustrations")}

    def queue(self, script=(), chosen=None, detector=None, recorder=None, cap=None, **trait_over):
        self.mt = F.FakeTransport(list(script))
        cfg = AGENT_CFG if cap is None else dict(AGENT_CFG, cap_usd=cap)
        self.mc = model_client.ModelClient(self.mt, data_root=self.data, config=cfg)
        self.detector = detector or FakeDetector()
        self.rec = recorder or Recorder()
        return IL.IllustrationQueue(self.built_face(**trait_over), chosen=chosen or chosen_for("P-01"), cells=CELLS,
                                    model_client=self.mc, detector=self.detector, config_dir=self.config_dir,
                                    allow_fake=True, font=self.font, runner_factory=self.rec.factory)

    def ill_files(self):
        d = self.built / "illustrations"
        return sorted(str(p.relative_to(d)) for p in d.rglob("*.png"))

    def log_lines(self):
        p = self.built / "illustrations" / IL.LOG_FILE
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


class Plan(Harness):
    def test_ac14_only_fitting_with_chosen_method_is_queued(self):
        """AC-14: P-01, P-03 맞음, P-06 맞지 않음 (콧대 높음), 선택된 방법은 P-01 만."""
        q = self.queue(chosen=chosen_for("P-01"), nose_bridge="high")
        st = q.states()
        self.assertEqual(q.pending(), ["double_eyelid"])
        self.assertEqual((st["double_eyelid"]["state"], st["double_eyelid"]["job"]), ("making", "pending"))
        self.assertEqual(st["lip_filler"]["state"], "no_chosen_method")
        self.assertEqual(st["lip_filler"]["reason_key"], IL.NO_CHOSEN_METHOD_REASON_KEY)
        self.assertEqual(st["rhinoplasty"]["state"], "does_not_fit")
        self.assertEqual(st["rhinoplasty"]["reason_key"], VCS["P-06"]["reason_key"])   # 늘 쓰는 이유 키
        self.assertEqual(set(st), {v["treatment"] for v in VCS.values()})
        for t in st.values():
            self.assertIn(t["state"], IL.STATES)
            self.assertIsNone(t["files"])
            self.assertIsNone(t["badge_key"])

    def test_does_not_fit_wins_over_chosen_method(self):
        q = self.queue(chosen=chosen_for("P-01", "P-06"), nose_bridge="high")
        self.assertEqual(q.states()["rhinoplasty"]["state"], "does_not_fit")
        self.assertEqual(q.pending(), ["double_eyelid"])

    def test_unfrozen_or_dropped_chosen_cell_is_no_chosen_method(self):
        """고정 전이나 버린 셀은 선택된 방법으로 쓰지 않는다 (임시 예시 그림도 절대 쓰지 않는다)."""
        q = self.queue(chosen=chosen_for("P-07", "P-08"))
        st = q.states()
        self.assertEqual(st["contouring"]["state"], "no_chosen_method")
        self.assertEqual(st["ultherapy_thermage"]["state"], "no_chosen_method")
        self.assertEqual(q.pending(), [])
        self.assertIsNone(q.run_next())
        self.assertEqual(self.mt.calls, [])

    def test_bump_moves_job_to_front(self):
        q = self.queue(chosen=chosen_for("P-01", "P-03", "P-06"))
        self.assertEqual(q.pending(), ["double_eyelid", "lip_filler", "rhinoplasty"])
        self.assertTrue(q.bump("rhinoplasty"))
        self.assertEqual(q.pending(), ["rhinoplasty", "double_eyelid", "lip_filler"])
        self.assertEqual(q.states()["rhinoplasty"]["position"], 0)
        self.assertFalse(q.bump("contouring"))   # 작업이 없는 시술은 그대로
        # 다음 작업은 맨 앞으로 옮긴 것
        r = q.run_next()
        self.assertEqual(r["treatment"], "rhinoplasty")
        # 줄 순서는 저장된다
        saved = json.loads((self.built / "illustrations" / IL.STATE_FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved["order"], ["double_eyelid", "lip_filler"])


class RunJobs(Harness):
    def test_pass_first_time_gives_ready_with_labelled_files(self):
        q = self.queue([PASS()])
        r = q.run_next()
        self.assertEqual(r["outcome"], "ready")
        st = q.states()["double_eyelid"]
        self.assertEqual((st["state"], st["badge_key"], st["attempts"]), ("ready", IL.BADGE_KEY, 1))
        self.assertEqual(self.ill_files(), ["double_eyelid/front/illustration.png", "double_eyelid/front/original.png",
                                            "double_eyelid/profile/illustration.png",
                                            "double_eyelid/profile/original.png"])
        for view in ("front", "profile"):
            for kind in ("illustration", "original"):
                p = q.file_path("double_eyelid", view, kind)
                self.assertTrue(p.is_file())
                # 라벨 띠가 붙어 있다 (1024 + 띠)
                self.assertEqual(np.asarray(Image.open(p)).shape[0], 1024 + labels.STRIP_H)
        self.assertIsNone(q.run_next())   # 할 일 없음
        self.assertEqual(len(self.mt.calls), 1)

    def test_judge_request_shape_and_no_account_id(self):
        """판정은 기존 ModelClient 로 한 번: 네 장 (두 장면의 원본 + 예시 그림), 구조화된 출력, 계정 id 없음."""
        q = self.queue([PASS()])
        q.run_next()
        (method, req), = self.mt.calls
        self.assertEqual(method, "create")
        self.assertEqual(req["model"], AGENT_CFG["model"])
        self.assertEqual(req["output_config"]["effort"], "low")
        self.assertEqual(req["max_tokens"], AGENT_CFG["max_tokens"]["illustration_check"])
        self.assertEqual(req["output_config"]["format"]["type"], "json_schema")
        blocks = req["messages"][0]["content"]
        self.assertEqual(sum(b["type"] == "image" for b in blocks), 4)
        for c in IC.CONDITION_IDS:
            self.assertIn(c, req["system"])
        text = json.dumps(req, ensure_ascii=False)
        self.assertNotIn(ACCOUNT, text)
        self.assertNotIn(store.account_key(ACCOUNT), text)
        self.assertIn("Upper-eyelid crease appears", text)   # 보이는 변화 이름 (영어)

    def test_judge_calls_go_to_the_haiku_usage_log(self):
        q = self.queue([FAIL(), PASS()])
        q.run_next()
        lines = agent_usage.read_usage(self.data)
        self.assertEqual([x["call_type"] for x in lines], ["illustration_check", "illustration_check"])

    def test_ac15_fail_once_retries_with_new_seed_then_ready(self):
        q = self.queue([FAIL(), PASS()])
        r = q.run_next()
        self.assertEqual(r["outcome"], "ready")
        self.assertEqual([a["passed"] for a in r["attempts"]], [False, True])
        self.assertEqual(r["attempts"][0]["failed_conditions"], ["visible_in_one_view"])
        seeds = [(c["view"], c["seed"]) for c in self.rec.calls]
        shift = IL.RETRY_SEED_SHIFT
        self.assertEqual(seeds, [("front", BASE_SEED), ("profile", BASE_SEED + OFFSET),
                                 ("front", BASE_SEED + shift), ("profile", BASE_SEED + OFFSET + shift)])
        self.assertEqual(q.states()["double_eyelid"]["state"], "ready")
        self.assertEqual(len(self.log_lines()), 2)

    def test_ac15_fail_twice_gives_failed_check_and_no_files(self):
        q = self.queue([FAIL(), verdict(drop=("looks_like_real_photo",))])
        r = q.run_next()
        self.assertEqual(r["outcome"], "failed_check")
        st = q.states()["double_eyelid"]
        self.assertEqual((st["state"], st["reason_key"], st["files"], st["badge_key"]),
                         ("failed_check", IL.FAILED_CHECK_REASON_KEY, None, None))
        self.assertEqual(self.ill_files(), [])
        self.assertIsNone(q.file_path("double_eyelid", "front", "illustration"))
        self.assertEqual(len(self.rec.calls), 4)   # 두 번, 두 장면
        lines = self.log_lines()
        self.assertEqual([x["outcome"] for x in lines], ["retry", "failed_check"])
        # 빠진 조건은 no
        self.assertIn({"id": "looks_like_real_photo", "answer": "no", "reason": "missing"},
                      lines[1]["judge"]["conditions"])
        self.assertIsNone(q.run_next())

    def test_missing_landmark_fails_in_code_even_when_judge_says_yes(self):
        """출력 장면에서 랜드마크를 못 찾으면 판정이 yes 여도 실패 (그 시도는 판정을 부르지 않는다)."""
        det = FakeDetector(no_face_calls=(2,))   # 첫 시도의 측면 예시 그림
        q = self.queue([PASS(), PASS()], detector=det)
        r = q.run_next()
        self.assertEqual([a["reason"] for a in r["attempts"]], [IC.R_LANDMARKS, None])
        self.assertEqual(len(self.mt.calls), 1)   # 실패한 시도는 판정을 부르지 않았다
        self.assertEqual(r["outcome"], "ready")
        # 두 번 다 랜드마크를 못 찾으면 판정이 yes 라도 failed_check
        det2 = FakeDetector(no_face_calls=(1, 3))
        shutil.rmtree(self.built / "illustrations")   # 새 만든 얼굴처럼 (저장된 대기열 없음)
        q2 = self.queue([PASS(), PASS()], detector=det2, chosen=chosen_for("P-06"))
        self.assertEqual(q2.run_next()["outcome"], "failed_check")
        self.assertEqual(self.mt.calls, [])

    def test_unreadable_or_model_error_judge_counts_as_no(self):
        q = self.queue([F.text_response(F.text_block("not json")), F.api_error()])
        r = q.run_next()
        self.assertEqual(r["outcome"], "failed_check")
        self.assertEqual([a["reason"] for a in r["attempts"]], [IC.R_JUDGE_UNREADABLE, IC.R_JUDGE_ERROR])

    def test_frozen_cell_settings_go_to_the_worker(self):
        """worker 에 넘어간 프롬프트, 시드, LoRA 강도 = 선택된 셀의 고정된 값."""
        q = self.queue([PASS(), PASS()], chosen=chosen_for("P-01", "P-03"))
        q.run()
        p01, p03 = CELLS[0], CELLS[1]
        by_vc = {}
        for c in self.rec.calls:
            by_vc.setdefault(c["vc"], []).append((c["view"], c["prompt"], c["seed"]))
        self.assertEqual(by_vc["P-01"], [("front", p01["edit_prompt"], BASE_SEED),
                                         ("profile", p01["profile_edit_prompt"], BASE_SEED + OFFSET)])
        self.assertEqual(by_vc["P-03"], [("front", p03["edit_prompt"], BASE_SEED),
                                         ("profile", p03["profile_edit_prompt"], BASE_SEED + OFFSET)])
        # 셀마다 실행기를 따로 열었고, LoRA 셀에는 고정된 체크포인트와 강도가 갔다
        self.assertEqual(self.rec.loras, [None, {"folder": "fict-lora", "file": "p03.safetensors",
                                                 "strength": 0.85, "visible_change": "P-03"}])
        st = q.states()
        self.assertEqual((st["double_eyelid"]["state"], st["lip_filler"]["state"]), ("ready", "ready"))

    def test_default_worker_path_with_fake_method(self):
        """runner_factory 없이 기본 경로 (runner.open_cell_runner, allow_fake) 로도 돈다."""
        mt = F.FakeTransport([PASS()])
        mc = model_client.ModelClient(mt, data_root=self.data, config=AGENT_CFG)
        q = IL.IllustrationQueue(self.built_face(), chosen=chosen_for("P-01"), cells=CELLS, model_client=mc,
                                 detector=FakeDetector(), config_dir=self.config_dir, allow_fake=True, font=self.font)
        try:
            self.assertEqual(q.run_next()["outcome"], "ready")
        finally:
            q.close()


class Budget(Harness):
    def test_budget_reached_pauses_without_failing(self):
        """상한: 그림을 만들지도, 판정을 부르지도 않고 멈춘다. 시도는 세지 않고 making 그대로."""
        agent_usage.append_usage(self.data, agent_usage.usage_line(
            "agent_turn", AGENT_CFG["model"], 0, 0, 0, 0, AGENT_CFG["rates_usd_per_million"],
            usd=AGENT_CFG["cap_usd"]))
        q = self.queue([PASS()])
        r = q.run_next()
        self.assertEqual(r["outcome"], "paused")
        st = q.states()["double_eyelid"]
        self.assertEqual((st["state"], st["job"], st["attempts"]), ("making", "pending", 0))
        self.assertEqual(st["paused_key"], "error.E_BUDGET_REACHED")
        self.assertEqual((self.rec.calls, self.mt.calls), ([], []))
        self.assertIsNone(q.run_next())   # 멈춘 동안은 아무것도 안 한다
        self.assertEqual(q.pending(), ["double_eyelid"])

    def test_budget_reached_during_check_is_not_a_failed_attempt(self):
        """판정 호출 직전에 상한에 닿아도 (BudgetReached) 실패로 치지 않는다."""
        q = self.queue([PASS()])
        q.model_client.create = lambda *a, **k: (_ for _ in ()).throw(model_client.BudgetReached(30.0, 30.0))
        r = q.run_next()
        self.assertEqual(r["outcome"], "paused")
        self.assertEqual(q.states()["double_eyelid"]["attempts"], 0)
        self.assertEqual(self.ill_files(), [])


class Restart(Harness):
    def test_ac18_ready_stays_and_unfinished_job_runs_again(self):
        q = self.queue([PASS()], chosen=chosen_for("P-01", "P-03"))
        self.assertEqual(q.run_next()["outcome"], "ready")
        # 서버가 두 번째 작업 도중에 멈춘 것처럼: 저장된 상태에서 그 작업이 running
        p = self.built / "illustrations" / IL.STATE_FILE
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["treatments"]["lip_filler"]["job"] = "running"
        doc["order"] = []
        p.write_text(json.dumps(doc), encoding="utf-8")
        (self.built / "illustrations" / "lip_filler" / "front").mkdir(parents=True)   # 반쯤 남은 폴더
        before = q.file_path("double_eyelid", "front", "illustration").read_bytes()

        q2 = self.queue([PASS()], chosen=chosen_for("P-01", "P-03"))
        st = q2.states()
        self.assertEqual(st["double_eyelid"]["state"], "ready")
        self.assertEqual((st["lip_filler"]["state"], st["lip_filler"]["job"]), ("making", "pending"))
        self.assertEqual(q2.pending(), ["lip_filler"])
        r = q2.run_next()
        self.assertEqual((r["treatment"], r["outcome"]), ("lip_filler", "ready"))
        self.assertEqual([c["vc"] for c in self.rec.calls], ["P-03", "P-03"])   # ready 는 다시 만들지 않았다
        self.assertEqual(q2.file_path("double_eyelid", "front", "illustration").read_bytes(), before)

    def test_saved_attempts_are_kept_on_restart(self):
        """첫 시도가 실패한 뒤 멈췄으면, 다시 시작해도 남은 시도는 한 번 (새 시드)."""
        q = self.queue([FAIL()])
        # 첫 시도만 돌리고 두 번째 시도 전에 멈춘 상태를 만든다
        orig = q._budget_ok
        calls = {"n": 0}

        def budget_once():
            calls["n"] += 1
            return calls["n"] == 1 and orig()
        q._budget_ok = budget_once
        self.assertEqual(q.run_next()["outcome"], "paused")
        self.assertEqual(q.states()["double_eyelid"]["attempts"], 1)
        q2 = self.queue([FAIL()])
        self.assertEqual(q2.run_next()["outcome"], "failed_check")
        self.assertEqual([c["seed"] for c in self.rec.calls],
                         [BASE_SEED + IL.RETRY_SEED_SHIFT, BASE_SEED + OFFSET + IL.RETRY_SEED_SHIFT])

    def test_ready_with_missing_files_is_made_again(self):
        q = self.queue([PASS()])
        q.run_next()
        shutil.rmtree(self.built / "illustrations" / "double_eyelid")
        q2 = self.queue([PASS()])
        self.assertEqual(q2.states()["double_eyelid"]["state"], "making")
        self.assertEqual(q2.run_next()["outcome"], "ready")

    def test_state_of_another_built_face_is_ignored(self):
        q = self.queue([PASS()])
        q.run_next()
        p = self.built / "illustrations" / IL.STATE_FILE
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["built_face_id"] = "built-ffffffffffff"
        p.write_text(json.dumps(doc), encoding="utf-8")
        q2 = self.queue()
        self.assertEqual(q2.states()["double_eyelid"]["state"], "making")


class Concurrency(Harness):
    def start_job(self, q):
        box = {}
        th = threading.Thread(target=lambda: box.setdefault("r", q.run_next()))
        th.start()
        self.assertTrue(self.rec.started.wait(30))
        return th, box

    def test_second_caller_returns_none_while_a_job_runs(self):
        """작업은 한 대기열에 하나만: 두 번째 run_next/run 은 기다리지 않고 None, bump/states/file_path 는 그대로 쓸 수 있다."""
        q = self.queue([PASS(), PASS()], chosen=chosen_for("P-01", "P-03"), recorder=GatedRecorder())
        th, box = self.start_job(q)
        try:
            self.assertIsNone(q.run_next())
            self.assertEqual(q.run(), [])
            st = q.states()
            self.assertEqual(st["double_eyelid"]["job"], "running")
            self.assertFalse(q.bump("double_eyelid"))     # 도는 작업은 줄에 없다
            self.assertTrue(q.bump("lip_filler"))
            self.assertIsNone(q.file_path("double_eyelid", "front", "illustration"))
        finally:
            self.rec.release.set()
            th.join(30)
        self.assertEqual(box["r"]["outcome"], "ready")
        self.assertEqual(self.rec.opened, 1)              # 다른 호출이 worker 를 열거나 닫지 않았다
        self.assertEqual(q.run_next()["treatment"], "lip_filler")
        self.assertEqual([c["vc"] for c in self.rec.calls], ["P-01", "P-01", "P-03", "P-03"])


class Stop(Harness):
    def test_stop_mid_job_writes_nothing_after_delete(self):
        """stop() 뒤에는 상태 파일, 기록, 그림을 하나도 쓰지 않는다: 지운 폴더가 다시 생기지 않는다."""
        q = self.queue([PASS()], recorder=GatedRecorder())
        th, box = Concurrency.start_job(self, q)
        self.assertFalse(q.stop(timeout=0.05))   # 작업이 아직 돈다
        shutil.rmtree(self.built / "illustrations")
        self.rec.release.set()
        th.join(30)
        self.assertEqual(box["r"]["outcome"], "stopped")
        self.assertFalse((self.built / "illustrations").exists())
        self.assertTrue(q.stop())
        self.assertIsNone(q.run_next())
        self.assertFalse((self.built / "illustrations").exists())

    def test_stop_when_idle(self):
        q = self.queue([PASS()])
        self.assertTrue(q.stop())
        self.assertTrue(q.stopped)
        self.assertIsNone(q.run_next())
        self.assertEqual(self.rec.calls, [])


class LoadShapes(Harness):
    def saved(self):
        return self.built / "illustrations" / IL.STATE_FILE

    def ready_then(self, mutate):
        q = self.queue([PASS()], chosen=chosen_for("P-01", "P-03"))
        q.run_next()
        doc = json.loads(self.saved().read_text(encoding="utf-8"))
        mutate(doc)
        self.saved().write_text(json.dumps(doc), encoding="utf-8")

    def test_bad_shapes_replan_instead_of_crashing(self):
        """모양이 틀린 저장 파일은 무시하고 새로 계획한다 (생성자가 죽지 않는다)."""
        def tset(tid, **kv):
            return lambda d: d["treatments"][tid].update(kv)
        cases = {
            "treatment not a dict": lambda d: d["treatments"].update(double_eyelid="x"),
            "order int": lambda d: d.update(order=5),
            "order dicts": lambda d: d.update(order=[{}]),
            "missing attempts": lambda d: d["treatments"]["lip_filler"].pop("attempts"),
            "attempts string": tset("double_eyelid", attempts="xx"),
            "files string": tset("double_eyelid", files="double_eyelid/front/illustration.png"),
            "bad state": tset("lip_filler", state="bogus"),
            "bad job": tset("lip_filler", job=[1]),
            "making without cell": tset("lip_filler", cell=None),
            "treatments list": lambda d: d.update(treatments=[]),
            "unsafe id": lambda d: d["treatments"].update({"../x": d["treatments"]["lip_filler"]}),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.built / "illustrations", ignore_errors=True)
                self.ready_then(mutate)
                q = self.queue(chosen=chosen_for("P-01", "P-03"))
                st = q.states()
                # 새 계획: 두 작업 모두 기다림 (ready 도 다시 만든다)
                self.assertEqual(q.pending(), ["double_eyelid", "lip_filler"])
                self.assertEqual(st["double_eyelid"]["state"], "making")

    def test_paths_outside_and_unknown_treatments_are_dropped(self):
        """저장 파일을 믿지 않는다: 폴더 밖 경로의 ready 는 다시 만들고, 계획에 없는 시술은 버린다."""
        outside = self.tmp / "secret.png"
        outside.write_bytes(b"x")

        def mutate(d):
            d["treatments"]["double_eyelid"]["files"]["front"]["illustration"] = "../../secret.png"
            d["treatments"]["zz_unknown"] = dict(d["treatments"]["lip_filler"])
            d["order"].append("zz_unknown")
        self.ready_then(mutate)
        q = self.queue(chosen=chosen_for("P-01", "P-03"))
        st = q.states()
        self.assertNotIn("zz_unknown", st)
        self.assertEqual(st["double_eyelid"]["state"], "making")
        self.assertEqual(q.pending(), ["lip_filler", "double_eyelid"])
        for view in ("front", "profile"):
            for kind in ("illustration", "original"):
                self.assertIsNone(q.file_path("double_eyelid", view, kind))
        base = (self.built / "illustrations").resolve()
        self.assertNotIn(str(outside.resolve()), json.dumps(st))
        self.assertTrue(base.is_dir())

    def test_absolute_path_is_never_returned(self):
        q = self.queue([PASS()])
        q.run_next()
        q.treatments["double_eyelid"]["files"]["front"]["illustration"] = str(self.tmp / "FICTIONAL.txt")
        self.assertIsNone(q.file_path("double_eyelid", "front", "illustration"))


class Reconcile(Harness):
    def test_saved_states_follow_current_chosen_methods(self):
        """다시 읽을 때 지금의 선택된 방법과 맞춘다. ready 와 failed_check 는 그대로."""
        # 처음: P-01 ready, P-06 failed_check, P-03 기다림, P-07 은 선택된 방법 없음
        q = self.queue([PASS(), FAIL(), FAIL()], chosen=chosen_for("P-01", "P-06", "P-03"))
        q.run_next()
        q.bump("rhinoplasty")
        q.run_next()
        st = q.states()
        self.assertEqual((st["double_eyelid"]["state"], st["rhinoplasty"]["state"], st["lip_filler"]["state"],
                          st["contouring"]["state"]), ("ready", "failed_check", "making", "no_chosen_method"))
        # 지금: P-01, P-06, P-03 의 선택된 방법이 없어지고, P-07 에 쓸 수 있는 셀이 생겼다
        global CELLS
        old = CELLS
        CELLS = old + [cell("P-07", "FW2", version=2)]
        try:
            now = chosen_for()
            now["P-07"] = {"cell": "P-07.FW2", "version": 2, "method": "FW2"}
            q2 = self.queue(chosen=now)
        finally:
            CELLS = old
        st2 = q2.states()
        self.assertEqual(st2["double_eyelid"]["state"], "ready")
        self.assertIsNotNone(q2.file_path("double_eyelid", "front", "illustration"))
        self.assertEqual((st2["rhinoplasty"]["state"], st2["rhinoplasty"]["reason_key"]),
                         ("failed_check", IL.FAILED_CHECK_REASON_KEY))
        self.assertEqual((st2["lip_filler"]["state"], st2["lip_filler"]["reason_key"]),
                         ("no_chosen_method", IL.NO_CHOSEN_METHOD_REASON_KEY))
        self.assertEqual((st2["contouring"]["state"], st2["contouring"]["job"]), ("making", "pending"))
        self.assertEqual(q2.pending(), ["contouring"])

    def test_changed_cell_starts_a_new_job(self):
        """같은 변화라도 셀 버전이 바뀌면 하다 만 시도 수를 잇지 않는다."""
        q = self.queue([FAIL()])
        orig = q._budget_ok
        calls = {"n": 0}

        def budget_once():
            calls["n"] += 1
            return calls["n"] == 1 and orig()
        q._budget_ok = budget_once
        q.run_next()
        self.assertEqual(q.states()["double_eyelid"]["attempts"], 1)
        # 같은 셀이면 이어 간다
        self.assertEqual(self.queue().states()["double_eyelid"]["attempts"], 1)
        global CELLS
        old = CELLS
        CELLS = old + [cell("P-01", version=2)]
        try:
            now = chosen_for()
            now["P-01"] = {"cell": "P-01.FW", "version": 2, "method": "FW"}
            q2 = self.queue(chosen=now)
        finally:
            CELLS = old
        self.assertEqual(q2.states()["double_eyelid"]["attempts"], 0)


class WithStore(Harness):
    def test_runs_on_a_built_face_saved_by_the_store(self):
        """T4 저장소가 만든 만든 얼굴 (가짜 검출기) 에서 그대로 돈다. 계정 id 는 파일에 남지 않는다."""
        front, profile = fake_png(64, (10, 200, 10)), fake_png(64, (10, 10, 200))
        faces = {(10, 200, 10): [S.stub_profile_landmarks(turn=0.0)],
                 (10, 10, 200): [S.stub_profile_landmarks(turn=1.0)]}

        def det(img):
            h, w = img.shape[:2]
            return list(faces.get(tuple(int(x) for x in img[h // 2, w // 2]), [S.stub_profile_landmarks(0.0)]))

        table = P.load_table()
        picks = {tid: t["values"][0]["id"] for tid, t in table["traits"].items()}

        def view(png):
            return {"png": png, "prompt": FICTIONAL, "attempt": 1, "sha256": "0" * 64,
                    "landmarks": [[0.0, 0.0]] * 478, "code_check": {"ok": True}, "verdicts": []}
        cand = {"candidate": 1, "scene_id": "scene-x", "front": view(front), "profile": view(profile),
                "label_key": "label.original", "label_applied": False}
        root = self.tmp / "storeroot"
        bf = store.save_built_face(ACCOUNT, cand, picks, {"build_id": "20261126-100000-abc123", "picks": picks},
                                   detector=det, table=table, root=root)
        fits = [vc for vc, v in VCS.items()
                if bf["traits"].get(v["starts_from"]["trait"], {}).get("value") == v["starts_from"]["value"]]
        self.assertTrue(fits)
        mt = F.FakeTransport([PASS()])
        mc = model_client.ModelClient(mt, data_root=self.data, config=AGENT_CFG)
        q = IL.IllustrationQueue(bf, chosen=chosen_for(fits[0]), cells=CELLS, model_client=mc, detector=det,
                                 config_dir=self.config_dir, allow_fake=True, font=self.font)
        try:
            r = q.run_next()
        finally:
            q.close()
        self.assertEqual(r["outcome"], "ready")
        ill = Path(bf["illustrations_dir"])
        self.assertTrue((ill / IL.STATE_FILE).is_file())
        for p in ill.rglob("*"):
            if p.suffix in (".json", ".jsonl"):
                self.assertNotIn(ACCOUNT, p.read_text(encoding="utf-8"))
        self.assertNotIn(ACCOUNT, json.dumps(mt.requests))
        # 만든 얼굴을 지우면 예시 그림도 같이 지워진다
        self.assertTrue(store.delete_built_face(ACCOUNT, root))
        self.assertFalse(ill.exists())


class CheckParsing(unittest.TestCase):
    def test_parse_variants(self):
        ok = json.dumps({"conditions": [{"id": i, "answer": "yes", "reason": "r"} for i in IC.CONDITION_IDS]})
        conds, readable = IC.parse_verdicts(ok)
        self.assertTrue(readable and all(c["answer"] == "yes" for c in conds))
        dup = json.loads(ok)
        dup["conditions"].append({"id": "nothing_else_changed", "answer": "yes", "reason": "r"})
        conds, _ = IC.parse_verdicts(json.dumps(dup))
        self.assertEqual(next(c for c in conds if c["id"] == "nothing_else_changed")["answer"], "no")
        bad = json.loads(ok)
        bad["conditions"][0]["answer"] = "maybe"
        conds, _ = IC.parse_verdicts(json.dumps(bad))
        self.assertEqual(conds[0]["answer"], "no")
        conds, readable = IC.parse_verdicts("{")
        self.assertFalse(readable)
        self.assertTrue(all(c["answer"] == "no" for c in conds))

    def test_judge_settings_come_from_builder_config(self):
        j = IC.judge_settings()
        self.assertEqual([c["id"] for c in j["conditions"]], list(IC.CONDITION_IDS))
        self.assertTrue(j["prompt"].strip())


if __name__ == "__main__":
    unittest.main()

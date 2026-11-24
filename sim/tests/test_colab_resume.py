"""Colab 노트북의 '이어서 학습(RESUME_FOLDER)' 검사.

끊긴 학습을 같은 Drive 실행 폴더에서 이어 가게 하는 부분이다 (ai-toolkit 은 그 폴더의 마지막 체크포인트와
optimizer.pt 에서 이어 학습한다). Colab, GPU, 인터넷은 쓰지 않는다. 폴더와 체크포인트는 임시 폴더의
지어낸(fictional) 바이트다. 학습 칸은 가짜 run_ai_toolkit 으로 실행한다.
"""
import shutil
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/을 sys.path에 넣는다)

from test_colab_notebook import _code_cells, _exec, _load, _pure_ns

RUN = "P-01x9B"


class ResumeFixture(unittest.TestCase):
    def setUp(self):
        self.ns = _pure_ns()
        self.cells = _code_cells(_load())
        self.tmp = Path(tempfile.mkdtemp(prefix="nb-resume-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # Drive 의 lora-runs 대신 임시 폴더를 쓴다
        self.runs = self.tmp / "lora-runs"
        self.runs.mkdir()
        self.ns["DRIVE_RUNS"] = str(self.runs)

    def run_folder(self, files=(), name=RUN + "-20261124-010203"):
        """가짜 실행 폴더: <runs>/<name>/<RUN>/ 안에 주어진 파일들 (FICTIONAL 바이트)."""
        folder = self.runs / name
        save = folder / RUN
        save.mkdir(parents=True)
        for f in files:
            (save / f).write_bytes(b"fictional")
        return folder


class ResumeProblemTest(ResumeFixture):
    def test_saved_steps_reads_step_numbers(self):
        names = ["P-01x9B_000000250.safetensors", "P-01x9B_000001000.safetensors", "optimizer.pt",
                 "P-03x9B_000000500.safetensors", "config.yaml"]
        self.assertEqual(self.ns["saved_steps"](names, RUN), [250, 1000])

    def test_interrupted_run_can_resume(self):
        folder = self.run_folder(["P-01x9B_000000250.safetensors", "P-01x9B_000000500.safetensors", "optimizer.pt"])
        self.assertIsNone(self.ns["resume_problem"](str(folder), RUN))

    def test_refusals(self):
        rp = self.ns["resume_problem"]
        # 이미 끝난 실행
        done = self.run_folder(["P-01x9B_000000250.safetensors", "optimizer.pt", "P-01x9B.safetensors"],
                               name=RUN + "-done")
        self.assertIn("8번", rp(str(done), RUN))
        # 중간 체크포인트가 아직 없다
        empty = self.run_folder(["optimizer.pt"], name=RUN + "-empty")
        self.assertIsNotNone(rp(str(empty), RUN))
        # optimizer.pt 가 없다
        noopt = self.run_folder(["P-01x9B_000000250.safetensors"], name=RUN + "-noopt")
        self.assertIn("optimizer.pt", rp(str(noopt), RUN))
        # 다른 설정의 폴더
        other = self.runs / "P-03x9B-20261124-010203"
        (other / "P-03x9B").mkdir(parents=True)
        self.assertIsNotNone(rp(str(other), RUN))
        # lora-runs 바로 아래가 아님
        outside = self.tmp / (RUN + "-x")
        (outside / RUN).mkdir(parents=True)
        self.assertIsNotNone(rp(str(outside), RUN))
        # 없는 폴더
        self.assertIsNotNone(rp(str(self.runs / (RUN + "-missing")), RUN))


class ResumeCellsTest(ResumeFixture):
    def test_resume_folder_defaults_to_empty(self):
        src = self.cells["base_download"][1]
        self.assertRegex(src, r'(?m)^RESUME_FOLDER = ""')
        self.assertIn("resume_problem(RESUME_FOLDER, RUN_NAME)", src)
        # 새로 시작할 때만 새 폴더를 만든다
        self.assertIn("os.makedirs(RUN_FOLDER, exist_ok=False)", src)

    def _train(self, save_root, resuming):
        calls = []
        ns = dict(self.ns)
        # 관문은 열린 상태로 둔다 (관문 검사는 test_colab_notebook 이 한다)
        ns.update({"RUN_NAME": RUN, "SAVE_ROOT": str(save_root), "RESUMING": resuming,
                   "train_gate_problem": lambda *a: None, "RUN_CONFIG_PATH": "x", "CONFIG_NAME": "P-01-9B",
                   "PIPELINE_CHECK_REVIEWED": True, "PACK_DIR": "y",
                   "run_ai_toolkit": lambda *a, **k: calls.append(a)})
        _exec(self.cells["train"][1], "train", ns)
        return calls

    def test_train_cell_continues_in_resume_folder(self):
        folder = self.run_folder(["P-01x9B_000000250.safetensors", "optimizer.pt"])
        self.assertEqual(len(self._train(folder / RUN, True)), 1)

    def test_train_cell_still_refuses_old_checkpoints_without_resume(self):
        folder = self.run_folder(["P-01x9B_000000250.safetensors", "optimizer.pt"])
        with self.assertRaises(self.ns["StopRun"]):
            self._train(folder / RUN, False)

    def test_train_cell_refuses_resume_of_finished_run(self):
        folder = self.run_folder(["P-01x9B_000000250.safetensors", "optimizer.pt", "P-01x9B.safetensors"])
        with self.assertRaises(self.ns["StopRun"]):
            self._train(folder / RUN, True)


if __name__ == "__main__":
    unittest.main()

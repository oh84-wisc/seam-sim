"""Colab 학습 노트북 정적 검사 (T5, 스펙 "Colab notebook", 이야기 11-17, ADR 0003, 0008).

노트북(sim/colab/train_lora.ipynb)을 JSON 으로 읽기만 한다. Colab, GPU, 인터넷은 쓰지 않는다.
계산만 하는 칸(고정 값, 도우미 함수)과 학습 칸은 가짜 이름을 넣어 이 프로세스 안에서 실행해 본다.
가짜 묶음, 가짜 체크포인트, 가짜 요약은 모두 임시 폴더의 지어낸(fictional) 글자다.
커밋된 sim/lora_config.json 과 sim/lora_training_runs.json 은 읽기만 한다.
"""
import hashlib
import io
import json
import re
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from urllib.parse import urlparse

import sim_support  # noqa: F401  (sim/을 sys.path에 넣는다)
from simulator import lora_config, lora_pack, lora_runs as lr

NOTEBOOK = Path(__file__).resolve().parents[1] / "colab" / "train_lora.ipynb"
CFG = lora_config.load_lora_config()

# 노트북이 연결해도 되는 곳 (스펙: Colab, Drive, Hugging Face, ai-toolkit 과 pip 서버)
ALLOWED_HOSTS = ("colab.research.google.com", "drive.google.com", "huggingface.co", "pypi.org",
                 "files.pythonhosted.org")
ALLOWED_SUFFIXES = (".googleapis.com",)
# 순서를 확인할 칸 (각 코드 칸 첫 줄의 '# STEP <이름>:')
STEPS = ("pins", "helpers", "gpu_check", "units_before", "install", "pack_check", "choose_config",
         "base_download", "train", "run_summary", "after_run")


def _load():
    return json.loads(NOTEBOOK.read_text(encoding="utf-8"))


def _src(cell):
    s = cell["source"]
    return "".join(s) if isinstance(s, list) else s


def _code_cells(nb):
    """{STEP 이름: (칸 번호, 글자)}"""
    out = {}
    for i, c in enumerate(nb["cells"]):
        if c["cell_type"] != "code":
            continue
        m = re.match(r"#\s*STEP\s+([a-z_]+):", _src(c))
        if m:
            out[m.group(1)] = (i, _src(c))
    return out


def _all_text(nb):
    return "\n".join(_src(c) for c in nb["cells"])


def _exec(src, name, ns):
    """노트북 칸 하나를 이 이름 공간에서 실행한다 (칸이 찍는 글은 숨긴다)."""
    with redirect_stdout(io.StringIO()):
        exec(compile(src, name, "exec"), ns)


def _pure_ns():
    """고정 값 칸과 도우미 칸만 실행한 이름 공간 (아무 데도 연결하지 않는다)."""
    cells = _code_cells(_load())
    ns = {"__name__": "notebook_under_test"}
    _exec(cells["pins"][1], "pins", ns)
    _exec(cells["helpers"][1], "helpers", ns)
    return ns


def _sha(b):
    return hashlib.sha256(b).hexdigest()


class NotebookShapeTest(unittest.TestCase):
    def setUp(self):
        self.nb = _load()
        self.cells = _code_cells(self.nb)

    def test_nbformat_4(self):
        self.assertEqual(self.nb["nbformat"], 4)

    def test_saved_without_outputs(self):
        for i, c in enumerate(self.nb["cells"]):
            if c["cell_type"] == "code":
                self.assertEqual(c.get("outputs"), [], "cell %d has outputs" % i)
                self.assertIn("execution_count", c)
                self.assertIsNone(c["execution_count"], "cell %d has an execution count" % i)
            else:
                self.assertNotIn("outputs", c)

    def test_every_step_cell_exists_once_in_order(self):
        found = [m for m in (re.match(r"#\s*STEP\s+([a-z_]+):", _src(c)) for c in self.nb["cells"]
                             if c["cell_type"] == "code") if m]
        names = [m.group(1) for m in found]
        self.assertEqual(names, list(STEPS))
        # 모든 코드 칸에 STEP 표시가 있다
        n_code = sum(1 for c in self.nb["cells"] if c["cell_type"] == "code")
        self.assertEqual(len(names), n_code)

    def test_order_gpu_install_pack_train(self):
        idx = {k: v[0] for k, v in self.cells.items()}
        self.assertLess(idx["gpu_check"], idx["install"])
        self.assertLess(idx["install"], idx["train"])
        self.assertLess(idx["pack_check"], idx["train"])
        self.assertLess(idx["pack_check"], idx["base_download"])
        self.assertLess(idx["base_download"], idx["train"])
        self.assertLess(idx["train"], idx["run_summary"])
        # 연결하는 칸들은 GPU 확인 뒤에 있다
        for name in ("install", "pack_check", "base_download"):
            self.assertLess(idx["gpu_check"], idx[name])

    def test_gpu_cell_uses_nvidia_smi_and_stops(self):
        src = self.cells["gpu_check"][1]
        self.assertIn("nvidia-smi", src)
        self.assertIn("raise StopRun", src)
        self.assertIn("GPU_FALLBACK_ORDER", src)

    def test_install_cell_pins_commit(self):
        src = self.cells["install"][1]
        self.assertIn("git", src)
        self.assertIn('"checkout"', src)
        self.assertIn("AI_TOOLKIT_COMMIT", src)
        self.assertIn("rev-parse", src)
        self.assertIn("requirements.txt", src)

    def test_pack_cell_checks_manifest_and_stops(self):
        src = self.cells["pack_check"][1]
        self.assertIn("check_pack(PACK_DIR)", src)
        self.assertIn("raise StopRun", src)

    def test_korean_comments_in_every_code_cell(self):
        hangul = re.compile(r"#[^\n]*[가-힣]")
        for name, (_i, src) in self.cells.items():
            self.assertRegex(src, hangul, "cell %s has no Korean comment" % name)


class PinnedValuesTest(unittest.TestCase):
    def setUp(self):
        self.ns = _pure_ns()
        self.text = _all_text(_load())

    def test_commit_matches_lora_config(self):
        self.assertEqual(self.ns["AI_TOOLKIT_COMMIT"], CFG["ai_toolkit_commit"])

    def test_base_revisions_match_lora_config(self):
        want = {m["base_repo"]: m["base_revision"] for m in CFG["models"].values()}
        self.assertEqual(self.ns["PINNED_BASE"], want)

    def test_no_other_40_hex_in_notebook(self):
        # 노트북에 적힌 40자리 해시는 모두 고정 값 중 하나다
        pinned = {CFG["ai_toolkit_commit"]} | {m["base_revision"] for m in CFG["models"].values()}
        for h in re.findall(r"(?<![0-9a-f])[0-9a-f]{40}(?![0-9a-f])", self.text):
            self.assertIn(h, pinned)

    def test_config_names_match_pack(self):
        want = {lora_pack.config_name(vc, m) for vc in lora_config.LORA_CHANGES
                for m in lora_config.MODEL_BASE_METHODS} | {lora_pack.PIPELINE_CHECK}
        self.assertEqual(set(self.ns["CONFIG_NAMES"]), want)
        self.assertEqual(self.ns["PACK_DIR_VAR"], lora_pack.PACK_DIR_VAR)
        self.assertEqual(self.ns["MANIFEST"], lora_pack.MANIFEST)
        self.assertEqual(self.ns["MODEL_BASE_METHODS"], lora_config.MODEL_BASE_METHODS)

    def test_ai_toolkit_repo_is_ostris(self):
        # load_lora_config 는 저장소 주소를 돌려주지 않아서 커밋된 파일을 직접 읽는다
        raw = json.loads(lora_config.LORA_CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(self.ns["AI_TOOLKIT_REPO"], raw["ai_toolkit_repo"])


class NoLeakTest(unittest.TestCase):
    def setUp(self):
        self.nb = _load()
        self.text = _all_text(self.nb)
        self.cells = _code_cells(self.nb)

    def test_no_literal_hf_token(self):
        self.assertIsNone(re.search(r"hf_[A-Za-z0-9]{20,}", self.text))

    def test_token_from_colab_secret_box_only(self):
        src = self.cells["base_download"][1]
        self.assertIn('userdata.get("HF_TOKEN")', src)
        # userdata.get 은 비밀이 없으면 None 이 아니라 오류를 낸다: try 로 감싸고 친절한 StopRun 을 보여 준다
        self.assertRegex(src, r"try:\s*\n\s*hf_token = userdata\.get\(\"HF_TOKEN\"\)")
        self.assertIn("except Exception", src)
        for line in self.text.splitlines():
            if "print(" in line:
                self.assertNotIn("hf_token", line)
        # 토큰을 환경 변수나 파일에 쓰지 않는다
        self.assertNotRegex(self.text, r"os\.environ\[[\"']HF_TOKEN[\"']\]\s*=")
        self.assertNotIn("login(", self.text)

    def test_no_hub_upload(self):
        self.assertNotRegex(self.text, r"push_to_hub[\"']?\s*[:=]\s*True")
        self.assertNotRegex(self.text, r"push_to_hub\s*\(")
        for bad in ("upload_file", "upload_folder", "upload_large_folder", "create_repo", "create_commit",
                    "HfApi", "upload_to_hub"):
            self.assertNotIn(bad, self.text)

    def test_url_hosts_allow_listed(self):
        urls = re.findall(r"https?://[^\s\"'<>)\]]+", self.text)
        self.assertTrue(urls)
        for u in urls:
            p = urlparse(u)
            host = p.hostname or ""
            if host == "github.com":
                self.assertTrue(p.path.startswith("/ostris/"), u)
            else:
                self.assertTrue(host in ALLOWED_HOSTS or host.endswith(ALLOWED_SUFFIXES), u)

    def test_pip_sources_named(self):
        md = [_src(c) for c in self.nb["cells"] if c["cell_type"] == "markdown"]
        for cell in (md[0], md[-1]):
            self.assertIn("github.com/huggingface/diffusers", cell)
            self.assertIn("PyTorch 패키지 서버", cell)
            self.assertIn("허락", cell)

    def test_download_uses_pinned_revision(self):
        src = self.cells["base_download"][1]
        self.assertIn("snapshot_download(", src)
        self.assertIn("revision=BASE_REVISION", src)

    def test_sampling_stays_off(self):
        # 노트북 안에서 샘플 그림을 켜는 곳이 없다
        self.assertNotRegex(self.text, r"disable_sampling[\"']?\]?\s*=\s*False")


class GateTest(unittest.TestCase):
    def setUp(self):
        self.ns = _pure_ns()
        self.cells = _code_cells(_load())

    def test_gate_default_is_false(self):
        src = self.cells["choose_config"][1]
        self.assertRegex(src, r"(?m)^PIPELINE_CHECK_REVIEWED\s*=\s*False\b")
        self.assertRegex(src, r"(?m)^CONFIG_NAME\s*=\s*\"pipeline-check\"")

    def test_gate_problem(self):
        g = self.ns["gate_problem"]
        self.assertIsNone(g("pipeline-check", False))
        self.assertIsNone(g("P-01-9B", True))
        for name in ("P-01-4B", "P-01-9B", "P-03-4B", "P-03-9B"):
            self.assertIsNotNone(g(name, False))
            # True 말고 다른 값은 열지 않는다
            self.assertIsNotNone(g(name, "True"))
            self.assertIsNotNone(g(name, 1))
        self.assertIsNotNone(g("P-07-9B", True))

    def _prepare(self, tmp, config_name):
        """6번 칸처럼 학습용 설정 사본을 쓴다 (T2 의 실제 설정 dict, 그림 없음) -> (경로, RUN_NAME)."""
        if config_name == "pipeline-check":
            cfg = lora_pack.training_config(
                CFG, lora_pack.PIPELINE_CHECK_CHANGE, lora_pack.PIPELINE_CHECK_MODEL,
                steps=CFG["settings"]["pipeline_check_steps"], name="pipeline-check-P-01x9B")
        else:
            vc, model = config_name.rsplit("-", 1)
            cfg = lora_pack.training_config(CFG, vc, model)
        run = self.ns["make_run_config"](cfg, str(tmp / "base"), str(tmp / "runs"))
        path = tmp / "run-config.json"
        path.write_text(json.dumps(run), encoding="utf-8")
        return str(path), run["config"]["name"]

    def _train(self, prepared, config_name, reviewed, save_root=None, tmp=None):
        """학습 칸을 가짜 run_ai_toolkit 으로 실행한다 -> (호출 목록, 이름 공간). 거부하면 StopRun."""
        tmp = tmp or self._tmp()
        path, run_name = self._prepare(tmp, prepared)
        calls = []
        ns = dict(self.ns)
        ns.update({"CONFIG_NAME": config_name, "PIPELINE_CHECK_REVIEWED": reviewed, "RUN_NAME": run_name,
                   "SAVE_ROOT": save_root or str(tmp / "save"), "RUN_CONFIG_PATH": path,
                   "PACK_DIR": str(tmp / "pack"), "run_ai_toolkit": lambda *a, **k: calls.append(a)})
        try:
            _exec(self.cells["train"][1], "train", ns)
        finally:
            ns["_calls"] = calls
            self._last_calls = calls
        return calls, ns

    def _tmp(self):
        tmp = Path(tempfile.mkdtemp(prefix="nb-train-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        return tmp

    def test_train_cell_refuses_full_config_while_gate_closed(self):
        for name in ("P-01-4B", "P-01-9B", "P-03-4B", "P-03-9B"):
            with self.assertRaises(self.ns["StopRun"]):
                self._train(name, name, False)
            # 학습은 시작하지 않았다
            self.assertEqual(self._last_calls, [])

    def test_train_cell_runs_pipeline_check(self):
        calls, ns = self._train("pipeline-check", "pipeline-check", False)
        self.assertEqual(len(calls), 1)
        self.assertTrue(ns["STARTED"] <= ns["ENDED"])

    def test_train_cell_runs_full_config_once_reviewed(self):
        calls, _ns = self._train("P-01-9B", "P-01-9B", True)
        self.assertEqual(len(calls), 1)

    def test_stale_state_full_config_prepared_then_names_switched(self):
        # 재현: P-01-9B 를 관문 True 로 6번 칸까지 준비한 뒤, 6번 칸을 다시 돌리지 않고
        # CONFIG_NAME 만 pipeline-check, PIPELINE_CHECK_REVIEWED 만 False 로 바꾼다 -> 학습하면 안 된다
        with self.assertRaises(self.ns["StopRun"]):
            self._train("P-01-9B", "pipeline-check", False)
        self.assertEqual(self._last_calls, [])

    def test_prepared_file_decides_gate_even_if_names_agree(self):
        # 준비된 파일이 full 설정이면 CONFIG_NAME 과 맞아도 관문이 닫혀 있을 때 거부한다
        with self.assertRaises(self.ns["StopRun"]):
            self._train("P-03-4B", "P-03-4B", False)
        self.assertEqual(self._last_calls, [])

    def test_train_cell_refuses_other_mismatches(self):
        stop = self.ns["StopRun"]
        tg = self.ns["train_gate_problem"]
        tmp = self._tmp()
        path, run_name = self._prepare(tmp, "P-01-9B")
        self.assertIsNone(tg(path, "P-01-9B", True, run_name))
        # CONFIG_NAME 이 다른 full 설정
        self.assertIsNotNone(tg(path, "P-03-9B", True, run_name))
        # RUN_NAME 이 파일 이름과 다르다
        self.assertIsNotNone(tg(path, "P-01-9B", True, "pipeline-check-P-01x9B"))
        # 파일이 없다
        self.assertIsNotNone(tg(str(tmp / "missing.json"), "pipeline-check", False, "pipeline-check-P-01x9B"))
        # 이름을 알 수 없는 파일
        (tmp / "odd.json").write_text(json.dumps({"config": {"name": "odd"}}))
        self.assertIsNotNone(tg(str(tmp / "odd.json"), "pipeline-check", True, "odd"))
        # 학습 칸도 RUN_NAME 이 다르면 거부한다
        calls = []
        ns = dict(self.ns)
        ns.update({"CONFIG_NAME": "P-01-9B", "PIPELINE_CHECK_REVIEWED": True, "RUN_NAME": "P-03x9B",
                   "SAVE_ROOT": str(tmp / "save"), "RUN_CONFIG_PATH": path, "PACK_DIR": "y",
                   "run_ai_toolkit": lambda *a: calls.append(a)})
        with self.assertRaises(stop):
            _exec(self.cells["train"][1], "train", ns)
        self.assertEqual(calls, [])

    def test_train_cell_gate_reads_run_config_file(self):
        src = self.cells["train"][1]
        self.assertIn("train_gate_problem(RUN_CONFIG_PATH, CONFIG_NAME, PIPELINE_CHECK_REVIEWED, RUN_NAME)", src)
        # 관문 확인이 학습 호출보다 먼저 온다
        self.assertLess(src.index("train_gate_problem("), src.index("run_ai_toolkit("))

    def test_train_cell_refuses_folder_with_checkpoints(self):
        tmp = self._tmp()
        save = tmp / "save"
        save.mkdir()
        (save / "old.safetensors").write_bytes(b"fictional")
        with self.assertRaises(self.ns["StopRun"]):
            self._train("pipeline-check", "pipeline-check", False, save_root=str(save), tmp=tmp)
        self.assertEqual(self._last_calls, [])


class PackCheckTest(unittest.TestCase):
    """가짜 묶음 (FICTIONAL 글자 파일) 으로 manifest 확인을 본다."""

    def setUp(self):
        self.ns = _pure_ns()
        self.dir = Path(tempfile.mkdtemp(prefix="nb-pack-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        files = {"P-01/target/tf-01-front.txt": b"fictional caption",
                 "P-01/control/tf-01-front.png": b"fictional bytes, not an image",
                 "configs/pipeline-check.json": b"{}"}
        entries = []
        for rel, b in files.items():
            p = self.dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b)
            entries.append({"path": rel, "size": len(b), "sha256": _sha(b)})
        manifest = {"_note": "FICTIONAL", "ai_toolkit_commit": CFG["ai_toolkit_commit"], "files": entries}
        (self.dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def test_good_pack(self):
        self.assertEqual(self.ns["check_pack"](str(self.dir)), [])

    def test_changed_file(self):
        (self.dir / "P-01/target/tf-01-front.txt").write_bytes(b"fictional captioX")
        self.assertTrue(any("SHA-256" in p for p in self.ns["check_pack"](str(self.dir))))

    def test_size_change(self):
        (self.dir / "configs/pipeline-check.json").write_bytes(b"{ }")
        self.assertTrue(self.ns["check_pack"](str(self.dir)))

    def test_missing_and_extra_file(self):
        (self.dir / "configs/pipeline-check.json").unlink()
        (self.dir / "extra.txt").write_bytes(b"x")
        problems = self.ns["check_pack"](str(self.dir))
        self.assertEqual(len(problems), 2)

    def test_no_manifest(self):
        (self.dir / "manifest.json").unlink()
        self.assertTrue(self.ns["check_pack"](str(self.dir)))

    def test_wrong_commit(self):
        m = json.loads((self.dir / "manifest.json").read_text())
        m["ai_toolkit_commit"] = "0" * 40
        (self.dir / "manifest.json").write_text(json.dumps(m))
        self.assertTrue(self.ns["check_pack"](str(self.dir)))

    def test_safe_member(self):
        s = self.ns["safe_member"]
        self.assertTrue(s("P-01/target/a.txt"))
        self.assertFalse(s("/etc/passwd"))
        self.assertFalse(s("../x"))
        self.assertFalse(s("a/../../x"))


class RunConfigTest(unittest.TestCase):
    """T2 가 만드는 실제 설정 dict (그림 없음) 를 노트북 함수에 넣어 본다."""

    def setUp(self):
        self.ns = _pure_ns()

    def _configs(self):
        out = {}
        for vc in lora_config.LORA_CHANGES:
            for m in lora_config.MODEL_BASE_METHODS:
                out[lora_pack.config_name(vc, m)] = lora_pack.training_config(CFG, vc, m)
        out["pipeline-check"] = lora_pack.training_config(
            CFG, lora_pack.PIPELINE_CHECK_CHANGE, lora_pack.PIPELINE_CHECK_MODEL,
            steps=CFG["settings"]["pipeline_check_steps"], name="pipeline-check-P-01x9B")
        return out

    def test_pack_configs_pass_check(self):
        for name, cfg in self._configs().items():
            self.assertEqual(self.ns["check_config"](cfg), [], name)
            arch = cfg["config"]["process"][0]["model"]["arch"]
            self.assertIn(arch, self.ns["KLEIN_TRANSFORMER_FILE"])

    def test_check_config_catches_wrong_revision_and_hub(self):
        cfg = self._configs()["P-01-9B"]
        cfg["meta"]["base_revision"] = "1" * 40
        cfg["config"]["process"][0]["save"]["push_to_hub"] = True
        cfg["config"]["process"][0]["train"]["disable_sampling"] = False
        self.assertEqual(len(self.ns["check_config"](cfg)), 3)

    def test_run_config_repoints_model_and_output(self):
        cfg = self._configs()["P-03-4B"]
        before = json.dumps(cfg, sort_keys=True)
        run = self.ns["make_run_config"](cfg, "/content/klein-base/x", "/content/drive/MyDrive/lora-runs/r1")
        self.assertEqual(json.dumps(cfg, sort_keys=True), before)  # 원래 설정은 그대로
        proc = run["config"]["process"][0]
        self.assertEqual(proc["model"]["name_or_path"], "/content/klein-base/x")
        self.assertEqual(proc["training_folder"], "/content/drive/MyDrive/lora-runs/r1")
        self.assertIs(proc["save"]["push_to_hub"], False)
        self.assertIs(proc["train"]["disable_sampling"], True)
        self.assertIn("${LORA_PACK_DIR}", proc["datasets"][0]["folder_path"])
        self.assertEqual(run["config"]["name"], cfg["config"]["name"])

    def test_expected_checkpoints(self):
        ec = self.ns["expected_checkpoints"]
        names = ec("P-01x9B", 2000, 250)
        self.assertEqual(names[0], "P-01x9B_000000250.safetensors")
        self.assertEqual(names[-2], "P-01x9B_000001750.safetensors")
        self.assertEqual(names[-1], "P-01x9B.safetensors")
        self.assertEqual(len(names), 8)
        self.assertEqual(ec("pipeline-check-P-01x9B", 100, 100), ["pipeline-check-P-01x9B.safetensors"])


class SummaryTest(unittest.TestCase):
    """노트북의 요약 함수 결과를 T4 (simulator.lora_runs) 에 그대로 넣어 본다. 모두 가짜 값이다."""

    def setUp(self):
        self.ns = _pure_ns()
        self.cells = _code_cells(_load())
        self.dir = Path(tempfile.mkdtemp(prefix="nb-sum-"))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def _summary(self, run_name="P-01x9B", steps=2000):
        save = self.dir / run_name
        save.mkdir()
        for n in self.ns["expected_checkpoints"](run_name, steps, min(250, steps)):
            (save / n).write_bytes(("fictional weights " + n).encode())
        (save / "optimizer.pt").write_bytes(b"fictional")
        (save / "config.yaml").write_text("fictional")
        target = run_name[len(lr.PIPELINE_PREFIX):] if run_name.startswith(lr.PIPELINE_PREFIX) else run_name
        lo = CFG["loras"][target]
        s = self.ns["make_summary"](
            config_name=run_name, config_sha256=_sha(b"fictional config"),
            ai_toolkit_commit=self.ns["AI_TOOLKIT_COMMIT"], base_repo=lo["base_repo"],
            base_revision=self.ns["PINNED_BASE"][lo["base_repo"]], steps=steps,
            gpu="NVIDIA A100-SXM4-40GB", started="2026-11-24T10:00:00+00:00",
            ended="2026-11-24T11:30:00+00:00", checkpoints=self.ns["list_checkpoints"](str(save)))
        return s, save

    def test_fields_are_exactly_t4_summary_fields(self):
        s, _ = self._summary()
        self.assertEqual(set(s), set(lr.SUMMARY_FIELDS) | {"config_name"})
        for c in s["checkpoints"]:
            self.assertEqual(set(c), {"file", "sha256"})
            self.assertNotIn("/", c["file"])
        self.assertEqual(len(s["checkpoints"]), 8)

    def test_summary_cell_writes_every_field(self):
        src = self.cells["run_summary"][1]
        self.assertIn("make_summary(", src)
        self.assertIn("RUN_SUMMARY_FILE", src)
        for key in set(lr.SUMMARY_FIELDS) | {"config_name"}:
            self.assertRegex(src, r"\b%s=" % key, key)
        # 요약 파일 이름 = Mac 쪽 lora_register 기본 이름
        from simulator import lora_register
        self.assertEqual(self.ns["RUN_SUMMARY_FILE"], lora_register.DEFAULT_RUN_SUMMARY)

    def test_t4_accepts_full_run_summary(self):
        s, save = self._summary()
        path = save / self.ns["RUN_SUMMARY_FILE"]
        path.write_text(json.dumps(s, indent=2) + "\n", encoding="utf-8")
        record = self.dir / "runs.json"
        # 진짜 기록의 runs 는 비운 사본을 쓴다 (진짜 학습 기록이 이미 들어 있어도 테스트가 흔들리지 않게)
        doc = json.loads(lr.RUNS_PATH.read_text(encoding="utf-8"))
        doc["runs"] = []
        record.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
        # 파이프라인 확인을 먼저 기록하고 reviewed 로 표시해야 full 을 받는다 (T4 규칙)
        pc, pc_save = self._summary("pipeline-check-P-01x9B", steps=100)
        pc_path = pc_save / "run-summary.json"
        pc_path.write_text(json.dumps(pc), encoding="utf-8")
        lr.add(pc_path, 500, 495.5, record_path=record, lora_cfg=CFG)
        lr.review_check("fictional note", record_path=record, lora_cfg=CFG)
        run = lr.add(path, 495.5, 470, kind="full", record_path=record, lora_cfg=CFG)
        self.assertEqual(run["lora"], "P-01x9B")
        self.assertEqual(run["config_name"], "P-01x9B")
        self.assertEqual(len(run["checkpoints"]), 8)
        lr.load_runs(record, lora_cfg=CFG)

    def test_read_summary_and_make_run(self):
        s, _ = self._summary("pipeline-check-P-01x9B", steps=100)
        self.assertEqual(lr.read_summary(s)["config_name"], "pipeline-check-P-01x9B")
        run = lr.make_run({"runs": []}, s, 10, 9, lora_cfg=CFG)
        self.assertEqual(run["kind"], "pipeline_check")

    def test_make_summary_refuses_bad_values(self):
        s, save = self._summary()
        base = dict(config_name="P-01x9B", config_sha256=s["config_sha256"], ai_toolkit_commit=s["ai_toolkit_commit"],
                    base_repo=s["base_repo"], base_revision=s["base_revision"], steps=2000, gpu="A100",
                    started=s["started"], ended=s["ended"], checkpoints=s["checkpoints"])
        stop = self.ns["StopRun"]
        bad = [dict(base_repo="/content/klein-base/FLUX.2-klein-base-9B"),
               dict(started="2026-11-24T10:00:00"),
               dict(ended="2026-11-24T09:00:00+00:00"),
               dict(steps=0),
               dict(gpu=""),
               dict(checkpoints=[]),
               dict(checkpoints=[{"file": "face.png", "sha256": "a" * 64}]),
               dict(checkpoints=[{"file": "x/P-01x9B.safetensors", "sha256": "a" * 64}]),
               dict(gpu="data:image/png;base64,AAAA"),
               dict(config_sha256="abc")]
        for over in bad:
            with self.assertRaises(stop, msg=str(over)):
                self.ns["make_summary"](**dict(base, **over))

    def test_mac_commands(self):
        lines = self.ns["mac_commands"]("P-03x4B", 480.5, 470)
        self.assertIn("simulator.lora_register add P-03x4B --change P-03 --base FLUX2K4", lines[1])
        self.assertIn("simulator.lora_runs add models/P-03x4B/run-summary.json --units-before 480.5 "
                      "--units-after 470 --kind full", lines[2])
        # 반올림하지 않는다
        exact = self.ns["mac_commands"]("P-01x9B", 512.3456789, 498.1234567)
        self.assertIn("--units-before 512.3456789 --units-after 498.1234567", exact[2])
        pc = self.ns["mac_commands"]("pipeline-check-P-01x9B", 500, None)
        self.assertIn("--change P-01 --base FLUX2K9", pc[1])
        self.assertIn("--kind pipeline_check", pc[2])

    def test_units_problem(self):
        u = self.ns["units_problem"]
        self.assertIsNone(u(512.3, "X"))
        self.assertIsNone(u(0, "X"))
        for bad in (None, -1, "512", True, float("nan")):
            self.assertIsNotNone(u(bad, "X"))

    def test_gpu_problem(self):
        g = self.ns["gpu_problem"]
        self.assertIsNotNone(g(""))
        self.assertIsNone(g("NVIDIA A100-SXM4-40GB"))
        self.assertIsNone(g("NVIDIA H100 80GB HBM3"))
        self.assertIsNone(g("NVIDIA L4"))
        self.assertIsNotNone(g("Tesla T4"))
        self.assertIsNone(g("Tesla T4", allow_other=True))


if __name__ == "__main__":
    unittest.main()

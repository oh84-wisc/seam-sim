"""얼굴 만들기 T11 테스트: 주인 표시 페이지와 판정-주인 일치 (이야기 56-58, AC-24 표시 절반).

- 평가 실행 폴더는 eval --dry-run 으로 한 번 만든다 (가짜만: 가짜 Haiku 대본, 가짜 이미지 전송, 가짜 검출기,
  가짜 판정). 진짜 전송을 만드는 함수는 그동안 부르면 실패하도록 바꿔 둔다. 진짜 .env 는 읽지 않는다.
- 테스트마다 그 실행 폴더를 새 임시 데이터 루트에 복사해서 쓴다 (sim/data 에는 아무것도 쓰지 않는다).
- 서버는 starlette TestClient (네트워크 없음). 앱에는 모델/이미지 클라이언트를 주지 않는다.
모든 얼굴, 고른 값, 판정, 표시는 가상(FICTIONAL)이다.
"""
import io
import json
import random
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image
from starlette.testclient import TestClient

from sim_support import REPO_ROOT, SIM_DIR, make_temp_root, remove_temp_root
from source_comments import strip_comments

from builder import __main__ as M
from builder import eval as E
from simulator import backend, labels

# 진짜 클라이언트/전송을 만드는 곳: 이 파일의 어떤 테스트도 부르면 안 된다
REAL_MAKERS = ("agent.model_client.real_transport", "agent.model_client.read_api_key",
               "imagegen.client.real_transport", "imagegen.client.real_transport_from_config",
               "imagegen.client.read_api_key")
API = "/api/review/marking"
BANNED = re.compile(r"need|flaw|problem|ideal|suitable|recommend|필요|추천|적합|결점|문제", re.IGNORECASE)
HANGUL = re.compile("[ᄀ-ᇿ㄰-㆏ꥠ-꥿가-힯ힰ-퟿]")
# 가려진 목록에 있으면 안 되는 이름 (판정, 방법, 확인 결과, 빌드 폴더)
HIDDEN_KEYS = {"trait_verdicts", "verdicts", "prompt", "method", "method_id", "cell", "cell_version", "attempts",
               "passed", "folder", "treatment", "code_check", "reason", "failed_conditions", "mix_id", "seed"}


def _patched_dry_run(root):
    ps = [mock.patch(n, side_effect=AssertionError("%s must not be called" % n)) for n in REAL_MAKERS]
    for p in ps:
        p.start()
    try:
        out, err = io.StringIO(), io.StringIO()
        rc = M.main(["eval", "--dry-run", "--data-root", str(root)], out=out, err=err)
    finally:
        for p in ps:
            p.stop()
    return rc


def _keys(obj):
    """JSON 안의 모든 키 (재귀)."""
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(k)
            out |= _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            out |= _keys(v)
    return out


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src_root = make_temp_root("builder-t11-src-")
        rc = _patched_dry_run(cls.src_root)
        assert rc == M.OK, rc
        cls.src_run = sorted((cls.src_root / "builder" / "eval").iterdir())[0]

    @classmethod
    def tearDownClass(cls):
        remove_temp_root(cls.src_root)

    def setUp(self):
        # 실행 폴더를 새 데이터 루트에 복사 (fixture/ 와 fake_clients/ 는 표시에 필요 없다)
        self.root = make_temp_root("builder-t11-")
        self.addCleanup(remove_temp_root, self.root)
        self.run_id = self.src_run.name
        self.run_dir = self.root / "builder" / "eval" / self.run_id
        shutil.copytree(self.src_run, self.run_dir, ignore=shutil.ignore_patterns("fixture", "fake_clients"))
        self.client = self.make_client(True)

    def make_client(self, review):
        app = backend.create_app(self.root, review)
        return TestClient(app, base_url="http://127.0.0.1")

    def url(self, rest):
        return "%s/runs/%s%s" % (API, self.run_id, rest)

    def candidates(self):
        r = self.client.get(self.url("/candidates"))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def illustrations(self):
        r = self.client.get(self.url("/illustrations"))
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def mark(self, item, overrides=None, expect=200):
        marks = {p["trait"]: "yes" for p in item["picks"]}
        marks.update(overrides or {})
        r = self.client.post(self.url("/candidates"), json={"id": item["id"], "marks": marks})
        self.assertEqual(r.status_code, expect, r.text)
        return r.json()

    def rate(self, item_id, answer, expect=200, note=""):
        r = self.client.post(self.url("/illustrations"), json={"id": item_id, "answer": answer, "note": note})
        self.assertEqual(r.status_code, expect, r.text)
        return r.json()


class BlindMarking(Base):
    """AC-24 (표시 절반): 표시 전에는 판정이 없고, 저장한 뒤에 보인다. 예시 그림 목록은 섞이고 가려져 있다."""

    def test_runs_listed(self):
        r = self.client.get(API + "/runs")
        self.assertEqual(r.status_code, 200)
        runs = r.json()["runs"]
        self.assertEqual([x["run_id"] for x in runs], [self.run_id])
        self.assertIs(runs[0]["fictional"], True)
        self.assertEqual(runs[0]["candidates_marked"], 0)
        self.assertGreater(runs[0]["candidates"], 0)
        self.assertGreater(runs[0]["illustrations"], 0)

    def test_unmarked_candidates_carry_no_verdict(self):
        data = self.candidates()
        self.assertEqual(data["done"], 0)
        self.assertEqual(data["total"], len(E.marking_candidates(self.run_dir)))
        for item in data["items"]:
            self.assertIsNone(item["judge"])
            self.assertIsNone(item["marks"])
            self.assertEqual(len(item["picks"]), 10)
        raw = json.dumps(data)
        self.assertFalse(_keys(data) & HIDDEN_KEYS, _keys(data) & HIDDEN_KEYS)
        self.assertNotIn("FICTIONAL dry-run verdict", raw)
        self.assertNotIn('"yes"', raw)   # 판정 값 자체가 하나도 없다

    def test_verdicts_appear_only_after_saving_marks(self):
        items = self.candidates()["items"]
        first, second = items[0], items[1]
        saved = self.mark(first, {"nose": "no"})
        # 저장 응답에 판정이 들어 있다 (두 장면과 합친 값)
        judge = saved["item"]["judge"]
        self.assertEqual(set(judge), {p["trait"] for p in first["picks"]})
        self.assertEqual(judge["nose"], {"front": "yes", "profile": "yes", "visible": "yes"})
        self.assertEqual(saved["entry"]["marks"]["nose"], "no")
        again = self.candidates()
        by_id = {i["id"]: i for i in again["items"]}
        self.assertIsNotNone(by_id[first["id"]]["judge"])
        self.assertEqual(by_id[first["id"]]["marks"]["nose"], "no")
        self.assertIsNone(by_id[second["id"]]["judge"])   # 다른 후보는 그대로 가려져 있다
        self.assertEqual(again["done"], 1)

    def test_partial_or_bad_marks_rejected_and_nothing_written(self):
        item = self.candidates()["items"][0]
        marks = {p["trait"]: "yes" for p in item["picks"]}
        partial = dict(marks)
        partial.pop("nose")
        for body, status in (({"id": item["id"], "marks": partial}, 400),
                             ({"id": item["id"], "marks": dict(marks, nose="not_sure")}, 400),
                             ({"id": item["id"], "marks": dict(marks, extra="yes")}, 400),
                             ({"id": "99-nope_c1", "marks": marks}, 404),
                             ({"id": "../x", "marks": marks}, 400),
                             ({"marks": marks}, 400)):
            r = self.client.post(self.url("/candidates"), json=body)
            self.assertEqual(r.status_code, status, (body, r.text))
        self.assertFalse(E.marks_path(self.run_dir).exists())
        self.assertIsNone(self.candidates()["items"][0]["judge"])

    def test_illustrations_shuffled_with_saved_seed_and_blind(self):
        # 시드를 미리 적어 두면 그 시드로 섞는다
        E.marks_path(self.run_dir).parent.mkdir(parents=True)
        E.marks_path(self.run_dir).write_text(json.dumps(dict(E.empty_marks(), shuffle_seed=12345)), encoding="utf-8")
        plain = [i["id"] for i in E.marking_illustrations(self.run_dir)]
        expected = list(plain)
        random.Random(12345).shuffle(expected)
        data = self.illustrations()
        got = [i["id"] for i in data["items"]]
        self.assertEqual(got, expected)
        self.assertNotEqual(got, plain)                 # 정말 섞였다
        self.assertEqual([i["id"] for i in self.illustrations()["items"]], got)   # 다시 열어도 같은 순서
        self.assertEqual(data["question_key"], "rating.question")
        self.assertEqual(data["hint_key"], "rating.hint_views")
        # 방법, 빌드, 자동 확인 결과는 없다
        self.assertFalse(_keys(data) & HIDDEN_KEYS, _keys(data) & HIDDEN_KEYS)
        for item in data["items"]:
            self.assertIsNone(item["judge"])
            self.assertIsNone(item["answer"])
            self.assertEqual(set(item), {"id", "change_key", "desc_key", "views", "answer", "note", "changes",
                                         "judge"})
            self.assertRegex(item["id"], r"^i-[0-9a-f]{12}$")
            self.assertEqual(set(item["views"]), {"front", "profile"})   # 만든 얼굴은 언제나 두 장면
        # 평가한 항목에만 자동 확인 결과가 붙는다
        saved = self.rate(got[0], "not_sure", note="FICTIONAL note")
        self.assertEqual(saved["judge"]["passed"], True)
        after = {i["id"]: i for i in self.illustrations()["items"]}
        self.assertEqual(after[got[0]]["answer"], "not_sure")
        self.assertEqual(after[got[0]]["note"], "FICTIONAL note")
        self.assertIsNotNone(after[got[0]]["judge"])
        self.assertTrue(all(after[i]["judge"] is None for i in got[1:]))

    def test_first_listing_saves_a_seed(self):
        self.assertFalse(E.marks_path(self.run_dir).exists())
        first = [i["id"] for i in self.illustrations()["items"]]
        seed = json.loads(E.marks_path(self.run_dir).read_text(encoding="utf-8"))["shuffle_seed"]
        self.assertIsInstance(seed, int)
        self.assertEqual([i["id"] for i in self.illustrations()["items"]], first)
        self.assertEqual(json.loads(E.marks_path(self.run_dir).read_text(encoding="utf-8"))["shuffle_seed"], seed)

    def test_bad_ratings_rejected(self):
        iid = self.illustrations()["items"][0]["id"]
        self.rate(iid, "maybe", expect=400)
        self.rate("i-000000000000", "yes", expect=404)
        r = self.client.post(self.url("/illustrations"), json={"id": iid, "answer": "yes", "note": "x" * 2001})
        self.assertEqual(r.status_code, 400)
        marks = json.loads(E.marks_path(self.run_dir).read_text(encoding="utf-8"))
        self.assertEqual(marks["illustrations"], {})

    def test_candidate_images_get_label_strip_and_illustrations_are_files(self):
        item = self.candidates()["items"][0]
        c = E.marking_candidates(self.run_dir)[0]
        for view in ("front", "profile"):
            r = self.client.get(item["views"][view])
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers["content-type"], "image/png")
            served = Image.open(io.BytesIO(r.content))
            with Image.open(c["images"][view]) as raw:
                # 원본은 띠가 없고, 보낸 그림은 그 아래에 label.original 띠가 붙었다
                self.assertEqual(served.size, (raw.size[0], raw.size[1] + labels.STRIP_H))
        ill = self.illustrations()["items"][0]
        src = {i["id"]: i for i in E.marking_illustrations(self.run_dir)}[ill["id"]]
        for view, kinds in ill["views"].items():
            for kind, u in kinds.items():
                r = self.client.get(u)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.content, src["images"][view][kind].read_bytes())   # 이미 라벨이 붙은 파일

    def test_unknown_ids_and_paths_404(self):
        for path in (self.url("/candidates/99-nope_c1/front"), self.url("/candidates/01-mix-01_c1/top"),
                     self.url("/illustrations/i-000000000000/front/original"),
                     self.url("/illustrations/%s/front/outline" % self.illustrations()["items"][0]["id"]),
                     API + "/runs/nope/candidates", API + "/runs/..%2F..%2Fdata/candidates"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 404, path)


class Agreement(Base):
    """판정-주인 일치: 고정된 가상 표시로 손으로 센 값과 같다 (not sure 는 따로)."""

    def setUp(self):
        super().setUp()
        # 첫 후보의 판정을 손으로 바꿔 판정 "no" 짝을 만든다 (가상)
        c1 = E.marking_candidates(self.run_dir)[0]
        build_dir = self.run_dir / "builds" / c1["folder"]
        cj_path = build_dir / "candidates" / ("%d.json" % c1["candidate"])
        cj = json.loads(cj_path.read_text(encoding="utf-8"))
        front, profile = cj["views"]["front"]["trait_verdicts"], cj["views"]["profile"]["trait_verdicts"]
        front["nose"], profile["nose"] = "no", "no"                               # 판정 no
        front["hairstyle"], profile["hairstyle"] = "not_in_frame", "not_in_frame"  # 판정 no (보이지 않음)
        front["skin"], profile["skin"] = "no", "yes"                              # 한쪽 yes -> 판정 yes
        cj_path.write_text(json.dumps(cj), encoding="utf-8")

    def test_fixed_marks_match_hand_count(self):
        items = self.candidates()["items"]
        c1, c2 = items[0], items[1]
        # 후보 1: nose no (일치), hairstyle yes (다름), lips no (다름), skin yes (일치), 나머지 yes (일치)
        saved = self.mark(c1, {"nose": "no", "hairstyle": "yes", "lips": "no"})
        self.assertEqual(saved["item"]["judge"]["skin"]["visible"], "yes")
        self.assertEqual(saved["item"]["judge"]["hairstyle"]["visible"], "no")
        # 후보 2: 모두 yes, 판정도 모두 yes (10 일치)
        self.mark(c2)
        ills = self.illustrations()["items"]
        # 예시 그림 4개: yes, yes, no, not_sure (판정은 모두 통과 = yes)
        for item, answer in zip(ills, ("yes", "yes", "no", "not_sure")):
            self.rate(item["id"], answer)
        # 바꿔도 마지막 답만 센다 (no -> no, changes 2)
        self.assertEqual(self.rate(ills[2]["id"], "no")["entry"]["changes"], 2)

        report = json.loads((self.run_dir / "report.json").read_text(encoding="utf-8"))
        a = report["judge_owner_agreement"]
        t = a["traits"]
        n_cands = len(E.marking_candidates(self.run_dir))
        self.assertEqual((t["total"], t["marked"], t["unmarked"]), (10 * n_cands, 20, 10 * n_cands - 20))
        self.assertEqual((t["agree"], t["disagree"], t["not_sure"]), (18, 2, 0))
        self.assertEqual(t["agreement_rate"], 0.9)
        self.assertEqual(t["matrix"], {"judge_yes": {"owner_yes": 17, "owner_no": 1, "owner_not_sure": 0},
                                       "judge_no": {"owner_yes": 1, "owner_no": 1, "owner_not_sure": 0}})
        self.assertEqual((t["candidates_marked"], t["candidates_total"]), (2, n_cands))
        self.assertEqual(t["per_trait"]["hairstyle"], {"agree": 1, "disagree": 1, "not_sure": 0,
                                                       "agreement_rate": 0.5})
        self.assertEqual(t["per_trait"]["nose"]["agree"], 2)
        i = a["illustrations"]
        ready = report["illustrations"]["after_retry_passed"]   # 자동 확인을 통과한 예시 그림 수
        self.assertEqual(i["total"], ready)
        self.assertEqual((i["marked"], i["agree"], i["disagree"], i["not_sure"]), (4, 2, 1, 1))
        self.assertEqual(i["agreement_rate"], 0.6667)
        self.assertEqual(i["not_sure_rate"], 0.25)
        self.assertEqual(i["matrix"]["judge_yes"], {"owner_yes": 2, "owner_no": 1, "owner_not_sure": 1})
        self.assertEqual(a["filled_by"], "T11 marking page")
        # 다른 보고서 숫자는 그대로, report.md 에도 일치 줄이 있다
        md = (self.run_dir / "report.md").read_text(encoding="utf-8")
        self.assertIn("Judge-owner agreement, traits (picks visible) | 90.0% (agree 18, disagree 2, not sure 0", md)
        self.assertIn("Judge-owner agreement, illustrations (ADR 0001) | 66.7% (agree 2, disagree 1, not sure 1", md)
        # report 명령으로 다시 계산해도 같은 값 (marks.json 에서)
        rc = M.main(["report", str(self.run_dir)], out=io.StringIO(), err=io.StringIO())
        self.assertEqual(rc, M.OK)
        again = json.loads((self.run_dir / "report.json").read_text(encoding="utf-8"))["judge_owner_agreement"]
        self.assertEqual(again["traits"], t)
        self.assertEqual(again["illustrations"], i)
        # 실행 목록에도 같은 숫자
        run = self.client.get(API + "/runs").json()["runs"][0]
        self.assertEqual((run["candidates_marked"], run["illustrations_rated"]), (2, 4))
        self.assertEqual(run["agreement"]["traits"]["agree"], 18)

    def test_agreement_counts_not_sure_on_its_own(self):
        pairs = [("yes", "yes"), ("yes", "no"), ("no", "no"), ("no", "not_sure"), ("yes", "not_sure")]
        c = E.agreement_counts(pairs, 8)
        self.assertEqual((c["total"], c["marked"], c["unmarked"]), (8, 5, 3))
        self.assertEqual((c["agree"], c["disagree"], c["not_sure"]), (2, 1, 2))
        self.assertEqual(c["agreement_rate"], 0.6667)
        self.assertEqual(c["not_sure_rate"], 0.4)
        self.assertIsNone(E.agreement_counts([("yes", "not_sure")], 1)["agreement_rate"])

    def test_no_marks_file_keeps_old_value(self):
        """표시가 없으면 report 는 예전 칸을 그대로 둔다 (T8 의 약속)."""
        self.assertIsNone(E.judge_owner_agreement(self.run_dir))
        r = E.write_report(self.run_dir)
        self.assertIsNone(r["judge_owner_agreement"]["traits"])
        self.assertIn("not marked yet", (self.run_dir / "report.md").read_text(encoding="utf-8"))


class ReviewModeOff(Base):
    """검토 모드가 꺼져 있으면 모든 표시 경로가 404 (다른 검토 경로와 같다). 파일도 쓰지 않는다."""

    def test_every_marking_route_404(self):
        cid = E.marking_candidates(self.run_dir)[0]["id"]
        iid = E.marking_illustrations(self.run_dir)[0]["id"]
        off = self.make_client(False)
        gets = [API + "/runs", self.url("/candidates"), self.url("/candidates/%s/front" % cid),
                self.url("/illustrations"), self.url("/illustrations/%s/front/original" % iid)]
        posts = [(self.url("/candidates"), {"id": cid, "marks": {}}),
                 (self.url("/illustrations"), {"id": iid, "answer": "yes"})]
        for path in gets:
            r = off.get(path)
            self.assertEqual((r.status_code, r.json()), (404, {"error": "error.E_REVIEW_MODE_OFF"}), path)
        for path, body in posts:
            r = off.post(path, json=body)
            self.assertEqual((r.status_code, r.json()), (404, {"error": "error.E_REVIEW_MODE_OFF"}), path)
        # 다른 검토 경로도 같은 답
        self.assertEqual(off.get("/api/review/items?round=final").status_code, 404)
        self.assertFalse(E.marks_path(self.run_dir).exists())


class Files(unittest.TestCase):
    """표시 파일은 git 이 무시하는 자리, 페이지 파일의 문자열과 규칙."""

    def test_marks_path_is_git_ignored(self):
        p = E.marks_path(E.eval_root(None) / "20260101-000000-abcdef")
        rel = p.relative_to(REPO_ROOT)
        r = subprocess.run(["git", "check-ignore", "-q", str(rel)], cwd=str(REPO_ROOT))
        self.assertEqual(r.returncode, 0, rel)

    def page_sources(self):
        d = SIM_DIR / "viewer"
        return {n: (d / n).read_text(encoding="utf-8") for n in ("marking.html", "marking.js")}

    def test_keys_exist_in_ko_and_en_without_banned_words(self):
        strings = json.loads((SIM_DIR / "strings.json").read_text(encoding="utf-8"))
        keys = set()
        for text in self.page_sources().values():
            keys |= set(re.findall(r'data-key="([^"]+)"', text))
            keys |= set(re.findall(r"""["']((?:view|rating|label|error)\.[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)*)["']""",
                                   text))
        # "view.marking_verdict_" 처럼 끝이 _ 인 것은 뒤를 붙여 쓰는 앞부분이다 (완성된 키는 KEYS 목록에 있다)
        keys = {k for k in keys if not k.endswith("_")}
        self.assertIn("view.marking_title", keys)
        self.assertIn("view.marking_verdict_not_in_frame", keys)
        for k in sorted(keys):
            for lang in ("ko", "en"):
                self.assertIn(k, strings[lang], (lang, k))
        marking = [k for k in strings["ko"] if k.startswith("view.marking_")]
        self.assertGreaterEqual(len(marking), 30)
        for k in marking:
            for lang in ("ko", "en"):
                self.assertIn(k, strings[lang])
                self.assertIsNone(BANNED.search(strings[lang][k]), (lang, k))

    def test_no_hangul_in_code_no_outside_urls_and_shared_css(self):
        src = self.page_sources()
        for name, text in src.items():
            code = strip_comments(text, Path(name).suffix)
            self.assertEqual(HANGUL.findall(code), [], name)
            self.assertIsNone(re.search(r"https?://", text), name)
        self.assertIn('href="viewer.css', src["marking.html"])
        self.assertIn('src="marking.js', src["marking.html"])
        self.assertNotIn("useEffect", src["marking.js"])

    def test_this_file_uses_no_real_client(self):
        """이 테스트 파일은 진짜 전송을 만드는 함수를 부르지 않는다 (부르면 실패하도록 바꿔 둔 이름만 적혀 있다)."""
        text = Path(__file__).read_text(encoding="utf-8")
        for name in ("real_transport", "Anthropic", "OpenAI"):
            self.assertNotIn(name + "(", text)   # 글자를 나눠 적어 이 줄 자체는 걸리지 않는다
        self.assertNotIn("--" + "live", text.replace('"--" + "live"', ""))


if __name__ == "__main__":
    unittest.main()

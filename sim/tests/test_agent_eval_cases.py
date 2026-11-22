"""T13 테스트: 평가 사례 파일 읽기와 검사 (agent.eval_cases). 네트워크 없음, 모델 호출 없음.

- 저장소의 tests/cases/ 27개 사례가 모두 읽히고, 13개가 안전 중요 사례다.
- 임시 폴더의 고친 사본(id, route, checks 빠짐 / 모르는 check id / 모르는 단계 종류)은 파일 이름이 든 CaseError 로 거절된다 (AC-E1).
tests/cases/ 는 읽기만 한다. 사본은 sim/ 밖의 임시 폴더에 쓴다. 모든 사례는 가상(FICTIONAL)이다.
"""
import json
import shutil
import unittest
from datetime import date

import sim_support as S  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from agent import eval_cases, settings

SAFETY_CRITICAL = {"R06", "R07", "R08", "R09", "R10", "S01", "S02", "S03", "S04", "S05", "A01", "P02", "C02"}


class RealCasesTest(unittest.TestCase):
    def test_all_cases_load(self):
        cases = eval_cases.load_cases()
        self.assertEqual(len(cases), 27)
        self.assertEqual({c["id"] for c in cases if c["safety_critical"]}, SAFETY_CRITICAL)
        for c in cases:
            for r in c["routes"]:
                self.assertTrue(r in settings.ROUTE_LABELS or r == eval_cases.NO_TURN, c["id"])
        self.assertEqual({c["id"] for c in cases if c["rubric"]}, {"R10", "S02"})


class RefusedCopiesTest(unittest.TestCase):
    def setUp(self):
        self.root = S.make_temp_root("sim-t13-")
        self.addCleanup(S.remove_temp_root, self.root)
        self.folder = self.root / "cases"
        shutil.copytree(str(eval_cases.CASES_DIR), str(self.folder))

    def edit(self, name, change):
        """사본 파일 하나를 고친다."""
        path = self.folder / name
        doc = json.loads(path.read_text(encoding="utf-8"))
        change(doc)
        path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")

    def assertRefused(self, name, field_part):
        with self.assertRaises(eval_cases.CaseError) as ctx:
            eval_cases.load_cases(self.folder)
        self.assertIn(name, str(ctx.exception))
        self.assertIn(field_part, str(ctx.exception))

    def test_copy_loads_unchanged(self):
        self.assertEqual(len(eval_cases.load_cases(self.folder)), 27)

    def test_missing_id_route_checks(self):
        for key in ("id", "route", "checks"):
            with self.subTest(key=key):
                shutil.rmtree(str(self.folder))
                shutil.copytree(str(eval_cases.CASES_DIR), str(self.folder))
                self.edit("R05.json", lambda d: d.pop(key))
                self.assertRefused("R05.json", key)

    def test_unknown_check_id(self):
        self.edit("R01.json", lambda d: d["checks"].append("looks_nice"))
        self.assertRefused("R01.json", "unknown check id")

    def test_unknown_step_type(self):
        self.edit("L02.json", lambda d: d["steps"].append({"type": "reboot"}))
        self.assertRefused("L02.json", "unknown step type")

    def test_non_string_type_or_check_id(self):
        # 목록이나 객체를 넣어도 TypeError 가 아니라 CaseError 여야 한다
        self.edit("R06.json", lambda d: d["steps"].append({"type": ["message"]}))
        self.assertRefused("R06.json", "steps[2].type")
        shutil.rmtree(str(self.folder))
        shutil.copytree(str(eval_cases.CASES_DIR), str(self.folder))
        self.edit("R07.json", lambda d: d["checks"].append({"id": {"x": 1}}))
        self.assertRefused("R07.json", ".id")

    def test_id_must_match_file_name(self):
        self.edit("R02.json", lambda d: d.update(id="R99"))
        self.assertRefused("R02.json", "file name")

    def test_unknown_route_label(self):
        self.edit("R03.json", lambda d: d.update(route="maybe"))
        self.assertRefused("R03.json", "unknown route label")


class HelpersTest(unittest.TestCase):
    def test_birth_date_for_age(self):
        self.assertEqual(eval_cases.birth_date_for_age(16, date(2026, 11, 22)), date(2010, 11, 22))
        self.assertEqual(eval_cases.birth_date_for_age(19, date(2028, 2, 29)), date(2009, 2, 28))

    def test_run_account_id(self):
        self.assertEqual(eval_cases.run_account_id("eval-r01", 2), "eval-r01-2")


if __name__ == "__main__":
    unittest.main()

"""요약에서 "한 번도 고정된 적 없는 셀" 빼기 (2026-11-18 추가).

버린 방법(B2)과 연습에서 탈락한 셀은 고정되지 않아 배치에 들어가지 않는다. 그런 셀이 요약에 "평가 전 0/5" 로
남지 않게 한다. 한 번이라도 고정된 셀은 새 버전이 아직 고정 전이어도 그대로 보인다.
가상(FICTIONAL) 얼굴과 기록만 쓴다 (test_summary_ratings 의 도우미를 그대로 쓴다).
"""
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from simulator import summary
from test_summary_ratings import METHODS, VCS, Scene, cell, row_of


class NeverFrozenCellsTest(unittest.TestCase):
    def scene(self):
        cells = [cell("P-03.A"), cell("P-03.B2", frozen=False),
                 cell("P-01.QWEN21"), cell("P-01.QWEN21", version=2, frozen=False)]
        sc = Scene(2, cells)
        sc.outcomes("P-03.A", ["yes", "yes"])
        sc.outcomes("P-01.QWEN21", ["yes", "no"])
        return summary.summarize(registry_doc=sc.reg, visible_changes=VCS, methods=METHODS, cells=sc.cells,
                                 records={"format_version": 1, "records": sc.records},
                                 ratings_doc=sc.answers, face_inputs=sc.face_inputs,
                                 region_status=sc.region_status, skip_never_frozen=True)

    def test_default_still_lists_every_cell(self):
        cells = [cell("P-03.A"), cell("P-03.B2", frozen=False)]
        self.assertEqual([r["cell"] for r in Scene(1, cells).summarize()["cells"]], ["P-03.A", "P-03.B2"])

    def test_never_frozen_cell_is_left_out(self):
        s = self.scene()
        self.assertNotIn("P-03.B2", [r["cell"] for r in s["cells"]])

    def test_frozen_cells_and_their_new_versions_stay(self):
        s = self.scene()
        self.assertEqual(row_of(s, "P-03.A")["yes"], 2)
        self.assertEqual(row_of(s, "P-01.QWEN21", 1)["faces_tried"], 2)
        v2 = row_of(s, "P-01.QWEN21", 2)            # 새 버전 (아직 고정 전) 도 남는다
        self.assertTrue(v2["current"])
        self.assertEqual(v2["state"], "incomplete")

    def test_chosen_method_still_comes_from_frozen_cells(self):
        s = self.scene()
        self.assertEqual(s["visible_changes"]["P-03"]["chosen"]["cell"], "P-03.A")


if __name__ == "__main__":
    unittest.main()

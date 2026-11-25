"""T3b 테스트: 요약(summary)은 보관된 얼굴(archived_face)의 기록을 빼고 현재 기록만 쓴다 (이야기 18, 43).

모든 등록부, 기록, 평가는 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
모델을 읽지 않고 네트워크도 쓰지 않으며 파일도 쓰지 않는다 (메모리 안의 가상 데이터만 쓴다).
"""
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from simulator import manifest, summary
from test_summary_ratings import Scene, cell, row_of

ARCHIVE_ID = "face-05@archived-fictional"
# 고정 전(not frozen) 비교 셀: 조정 결과가 비교 블록에 나온다
TUNE_CELL = "P-01.FLUX2K4"
FINAL_CELL = "P-01.B2"


def archive(sc, rid):
    """가상 기록 하나에 archived_face 를 붙인다 (보관된 얼굴의 기록으로 만든다)."""
    for r in sc.records:
        if r["id"] == rid:
            r[manifest.ARCHIVED_FACE] = ARCHIVE_ID
            return
    raise KeyError(rid)


def comparison_row(s, cell_id):
    for r in s["lora_comparison"]["rows"]:
        if r["cell"] == cell_id:
            return r
    raise KeyError(cell_id)


class TestTuningResultsLeaveOutArchived(unittest.TestCase):
    def scene(self):
        sc = Scene(2, [cell(FINAL_CELL), cell(TUNE_CELL, frozen=False)])
        return sc

    def test_only_current_tuning_entries_are_listed(self):
        sc = self.scene()
        old = sc.record("face-01", TUNE_CELL, kind="tuning", answer="no")
        sc.record("face-02", TUNE_CELL, kind="tuning", answer="yes")
        archive(sc, old)
        tuning = comparison_row(sc.summarize(), TUNE_CELL)["tuning"]
        # 현재 기록 하나만 남는다 (보관된 face-01 기록은 없다)
        self.assertEqual([(t["face_id"], t["answer"]) for t in tuning], [("face-02", "yes")])

    def test_cell_with_only_archived_tuning_records_shows_none(self):
        sc = self.scene()
        for fid in ("face-01", "face-02"):
            archive(sc, sc.record(fid, TUNE_CELL, kind="tuning", answer="yes"))
        row = comparison_row(sc.summarize(), TUNE_CELL)
        self.assertEqual(row["frozen_state"], summary.C_NOT_FROZEN)
        self.assertEqual(row["tuning"], [])

    def test_current_tuning_records_unchanged(self):
        # 보관 표시가 없으면 전과 같다: 모든 조정 기록이 파일 순서대로 나온다
        sc = self.scene()
        sc.record("face-01", TUNE_CELL, kind="tuning", answer="no")
        sc.record("face-02", TUNE_CELL, kind="tuning", answer="yes")
        tuning = comparison_row(sc.summarize(), TUNE_CELL)["tuning"]
        self.assertEqual([(t["face_id"], t["answer"]) for t in tuning], [("face-01", "no"), ("face-02", "yes")])

    def test_empty_archived_face_value_counts_as_current(self):
        sc = self.scene()
        rid = sc.record("face-01", TUNE_CELL, kind="tuning", answer="yes")
        for r in sc.records:
            if r["id"] == rid:
                r[manifest.ARCHIVED_FACE] = None
        tuning = comparison_row(sc.summarize(), TUNE_CELL)["tuning"]
        self.assertEqual([t["face_id"] for t in tuning], ["face-01"])


class TestPassLineLeavesOutArchived(unittest.TestCase):
    def test_archived_final_record_is_not_counted(self):
        sc = Scene(2, [cell(FINAL_CELL)])
        sc.outcomes(FINAL_CELL, ["yes", "yes"])
        archive(sc, sc.records[1]["id"])
        row = row_of(sc.summarize(), FINAL_CELL)
        # 보관된 face-02 최종 기록은 없는 것으로 본다 -> 빠짐(missing), 통과 아님
        self.assertEqual((row["yes"], row["missing"], row["tried"]), (1, 1, 2))
        self.assertNotEqual(row["state"], summary.PASS)
        self.assertEqual([f["item_id"] for f in row["faces"]], [sc.records[0]["id"], None])

    def test_current_final_records_unchanged(self):
        sc = Scene(2, [cell(FINAL_CELL)])
        sc.outcomes(FINAL_CELL, ["yes", "yes"])
        row = row_of(sc.summarize(), FINAL_CELL)
        self.assertEqual((row["yes"], row["missing"], row["tried"]), (2, 0, 2))
        self.assertEqual(row["state"], summary.PASS)


if __name__ == "__main__":
    unittest.main()

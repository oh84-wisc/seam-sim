"""T9 후속 테스트: `freeze` 명령이 LoRA 셀을 다룬다 (edit-LoRA 스펙 이야기 38, 40, AC-2.4).

- 체크포인트나 강도가 null 인 LoRA 셀: 묻지 않고 거절 (종료 코드 2, error.E_LORA_NOT_SET, 빈 필드 이름),
  cells.json 은 바이트 하나도 바뀌지 않는다.
- 둘 다 정한 LoRA 셀: 확인 화면에 체크포인트와 강도가 프롬프트와 함께 보이고, 셀 id 를 치면 고정된다.
- 보통 셀의 freeze 출력에는 LoRA 줄이 없다 (예전 그대로).

진짜 설정의 사본(임시 폴더)만 쓴다. 진짜 sim/cells.json 은 읽기만 한다. 체크포인트 이름은 가상(FICTIONAL)이다.
"""
import io
import shutil
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import SIM_DIR, copy_config_dir

from simulator import cells, commands

LORA_CELL = "P-01.FLUX2K9L"   # 진짜 설정에서 체크포인트와 강도가 null 인 LoRA 셀
CK = {"folder": "fictional-lora", "file": "fictional_000400.safetensors"}


class FreezeLoraCmdTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real_cells = (SIM_DIR / "cells.json").read_bytes()

    @classmethod
    def tearDownClass(cls):
        if (SIM_DIR / "cells.json").read_bytes() != cls.real_cells:
            raise AssertionError("test_lora_freeze_cmd changed the real sim/cells.json")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sim-t9-freeze-"))
        self.cfg = copy_config_dir(self.tmp / "config")
        self.root = self.tmp / "data"
        self.root.mkdir()
        self.cells_path = self.cfg / "cells.json"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def freeze(self, cell_id, typed):
        out, err = io.StringIO(), io.StringIO()
        stdin = io.StringIO(typed)
        rc = commands.main(["freeze", cell_id, "--data-root", str(self.root), "--config-dir", str(self.cfg)],
                           out=out, err=err, stdin=stdin)
        return rc, out.getvalue(), err.getvalue(), stdin

    def current(self, cell_id):
        return cells.current(cells.load_cells(self.cells_path), cell_id)

    def test_null_lora_cell_is_refused_without_asking(self):
        before = self.cells_path.read_bytes()
        rc, out, err, stdin = self.freeze(LORA_CELL, LORA_CELL + "\n")
        self.assertEqual(rc, commands.NOT_STARTED, err)
        self.assertIn("[error.E_LORA_NOT_SET]", err)
        self.assertIn("lora_checkpoint, lora_strength", err)
        self.assertNotIn("Traceback", err)
        self.assertNotIn("Type the cell id", out)   # 확인을 묻지 않는다
        self.assertEqual(stdin.read(), LORA_CELL + "\n")   # 입력을 읽지도 않았다
        self.assertEqual(self.cells_path.read_bytes(), before)

    def test_half_set_lora_cell_names_only_missing_field(self):
        cells.change_lora(LORA_CELL, checkpoint=CK, path=self.cells_path)
        before = self.cells_path.read_bytes()
        rc, out, err, _ = self.freeze(LORA_CELL, LORA_CELL + "\n")
        self.assertEqual(rc, commands.NOT_STARTED)
        self.assertIn("(null: lora_strength)", err)
        self.assertIn("LoRA checkpoint: %s/%s" % (CK["folder"], CK["file"]), out)
        self.assertIn("LoRA strength:   (null: not set)", out)
        self.assertEqual(self.cells_path.read_bytes(), before)

    def test_set_lora_cell_shows_setting_and_freezes(self):
        cells.change_lora(LORA_CELL, checkpoint=CK, strength=0.8, path=self.cells_path)
        rc, out, err, _ = self.freeze(LORA_CELL, LORA_CELL + "\n")
        self.assertEqual(rc, commands.OK, err)
        # 확인 화면: 프롬프트와 함께 체크포인트, 강도 (이야기 38)
        ask = out.index("Type the cell id")
        self.assertLess(out.index("front edit prompt:"), ask)
        self.assertLess(out.index("LoRA checkpoint: %s/%s" % (CK["folder"], CK["file"])), ask)
        self.assertLess(out.index("LoRA strength:   0.8"), ask)
        self.assertIn("frozen with LoRA %s/%s, strength 0.8" % (CK["folder"], CK["file"]), out)
        e = self.current(LORA_CELL)
        self.assertIs(e["frozen"], True)
        self.assertEqual((e["lora_checkpoint"], e["lora_strength"]), (CK, 0.8))

    def test_plain_cell_output_has_no_lora_lines(self):
        # 사본에서 고정 전이고 버리지 않은 보통 셀 하나 (설정이 바뀌어도 테스트가 버티게 고른다)
        cur = cells.current_cells(cells.load_cells(self.cells_path))
        plain = [cid for cid, c in cur.items() if not cells.is_lora_cell(c) and not c["frozen"]
                 and not cells.is_dropped(c)][0]
        rc, out, err, _ = self.freeze(plain, "no\n")
        self.assertEqual(rc, commands.DONE_WITH_PROBLEMS, err)
        self.assertNotIn("LoRA", out)
        self.assertIn("front edit prompt:", out)
        self.assertIn("profile edit prompt:", out)
        self.assertIn("not frozen: the typed text did not match", out)


if __name__ == "__main__":
    unittest.main()

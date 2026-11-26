"""real-batch 가 평가 파일을 백엔드와 같은 곳에서 읽는지 본다.

기본 데이터 루트(sim/data)에서는 평가 파일이 sim/results/ratings.json 이다 (backend.resolve_paths).
예전 runner 는 늘 <root>/ratings.json 을 읽어서, 기본 루트에서 선택된 방법이 하나도 없다고 보았다.
"""
import sys
import unittest
from pathlib import Path

SIM = Path(__file__).resolve().parents[1]
if str(SIM) not in sys.path:
    sys.path.insert(0, str(SIM))

from simulator import backend, paths, runner  # noqa: E402


class RatingsPathTest(unittest.TestCase):
    def test_default_root_uses_results_ratings(self):
        # 기본 루트 (None 이거나 sim/data) -> sim/results/ratings.json
        self.assertEqual(runner._ratings_path(None), paths.DEFAULT_RATINGS_PATH)
        self.assertEqual(runner._ratings_path(paths.DEFAULT_DATA_ROOT), paths.DEFAULT_RATINGS_PATH)

    def test_other_root_uses_root_ratings(self):
        # 다른 데이터 루트 -> <root>/ratings.json
        other = Path("/tmp/some-other-root")
        self.assertEqual(runner._ratings_path(other), paths.ratings_path(other))

    def test_same_rule_as_backend(self):
        # 백엔드의 경로 규칙과 같아야 한다 (두 곳이 다른 평가 파일을 보면 안 된다)
        for root in (None, paths.DEFAULT_DATA_ROOT, Path("/tmp/some-other-root")):
            want = backend.resolve_paths(data_root=root)["ratings_path"]
            self.assertEqual(Path(runner._ratings_path(root)), Path(want), root)


if __name__ == "__main__":
    unittest.main()

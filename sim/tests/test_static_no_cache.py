"""정적 파일(뷰어 /review/, 시뮬레이터 탭 /app/)에 Cache-Control: no-cache 가 붙는지 (2026-11-18 추가).

이 헤더가 없으면 브라우저가 옛 페이지를 그대로 써서 고친 화면이 보이지 않았다.
데이터는 simulator.fixture 가 임시 폴더에 만든 가상(FICTIONAL) 데이터, 페이지 파일도 임시 폴더의 가짜 파일이다.
"""
import tempfile
import unittest
from pathlib import Path

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)

from starlette.testclient import TestClient

from simulator import backend, fixture


class StaticNoCacheTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        root = fixture.build(base / "data", "empty")["root"]
        viewer = base / "viewer"
        app_dist = base / "dist"
        for folder in (viewer, app_dist):
            folder.mkdir()
            (folder / "index.html").write_text("<!doctype html><p>fictional test page</p>", encoding="utf-8")
        (viewer / "viewer.css").write_text("body {}", encoding="utf-8")
        app = backend.create_app(root, True, viewer_dir=viewer, app_dir=app_dist)
        # LocalHostOnly 가 Host 를 보므로 127.0.0.1 로 보낸다
        self.client = TestClient(app, base_url="http://127.0.0.1")

    def test_viewer_and_app_files_say_no_cache(self):
        for path in ("/review/index.html", "/review/viewer.css", "/app/", "/app/index.html"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertEqual(r.headers.get("cache-control"), "no-cache", path)

    def test_unchanged_file_still_answers_304(self):
        # no-cache 는 "매번 물어봐" 이지 "매번 다시 받아" 가 아니다: 바뀌지 않았으면 304
        first = self.client.get("/review/viewer.css")
        again = self.client.get("/review/viewer.css", headers={"If-None-Match": first.headers["etag"]})
        self.assertEqual(again.status_code, 304)


if __name__ == "__main__":
    unittest.main()

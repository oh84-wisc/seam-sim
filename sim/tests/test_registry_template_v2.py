"""sample-faces-v2 T2 테스트: 커밋되는 등록부 템플릿의 archived_faces 는 빈 목록이다.

등록부 파일(sim/face_registry.json)만 글자로 읽는다. 그림은 열지 않고, sim/data/ 는 건드리지 않는다.
"""
import json
import unittest

import sim_support as S

from simulator import registry

REGISTRY_PATH = S.SIM_DIR / "face_registry.json"


class ArchivedFacesTemplateTest(unittest.TestCase):
    """템플릿에는 보관된 얼굴이 없다 (ADR 0013: 보관은 주인 컴퓨터의 등록부에서만 생긴다)."""

    def test_archived_faces_is_an_empty_list(self):
        doc = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        # 키가 실제로 적혀 있고, 빈 목록이다 (빠진 키를 [] 로 읽는 것과 구별)
        self.assertIn("archived_faces", doc)
        self.assertEqual(doc["archived_faces"], [])
        # 검사 함수로 읽어도 빈 목록이다
        self.assertEqual(registry.load_registry(REGISTRY_PATH)["archived_faces"], [])

    def test_notes_describe_archived_faces(self):
        doc = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        self.assertIn("archived_faces", doc["_note"])
        self.assertIn("archived_faces", doc["_fields"])


if __name__ == "__main__":
    unittest.main()

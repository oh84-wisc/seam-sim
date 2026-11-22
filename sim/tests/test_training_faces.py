"""학습 얼굴 목록 (sim/training_faces.json) 과 파일 검사 (ADR 0003, 0008).

이미지는 모두 가상(FICTIONAL) 합성 그림이고, C2PA 청크도 가짜다. 얼굴 찾기는 하지 않는다 (2026-11-22).
그림은 임시 폴더에만 쓴다. 진짜 목록과 승인된 문서는 읽기만 한다.
"""
import io
import json
import re
import struct
import unittest
import zlib

from PIL import Image

import sim_support as S

from simulator import registry, training_faces as tf

DOC = (S.REPO_ROOT / "docs" / "training-face-prompts.md").read_text(encoding="utf-8")


def png_bytes(seed, c2pa=True):
    """가상 PNG 바이트. c2pa=True 면 IEND 앞에 가짜 caBX 청크 (안에 'c2pa' 글자) 를 넣는다."""
    buf = io.BytesIO()
    Image.fromarray(S.synthetic_image(64, 64, seed=seed)).save(buf, format="PNG")
    b = buf.getvalue()
    if not c2pa:
        return b
    data = b"FICTIONAL jumb c2pa manifest"
    chunk = struct.pack(">I", len(data)) + b"caBX" + data + struct.pack(">I", zlib.crc32(b"caBX" + data))
    end = b.rindex(b"IEND") - 4
    return b[:end] + chunk + b[end:]


class RealListTest(unittest.TestCase):
    def test_list_has_25_faces_from_the_approved_doc(self):
        doc = tf.load_list()
        self.assertEqual(len(doc["faces"]), 25)
        self.assertEqual(doc["folder"], "sim/data/training-faces")
        fronts = dict(re.findall(r"### (tf-\d\d)\n\n```text\n(.*?)\n```", DOC, re.S))
        for f in doc["faces"]:
            # 정면 프롬프트는 승인된 문서와 글자 하나까지 같다
            self.assertEqual(f["views"]["front"]["face_prompt"], fronts[f["id"]], f["id"])
            prof = f["views"]["profile"]["face_prompt"]
            self.assertNotIn("{", prof)
            self.assertIn("standard clinical lateral (profile) photograph", prof)
            self.assertEqual(f["views"]["profile"]["file"], f["id"] + "-90.png")

    def test_prompts_are_short_and_keep_the_two_traits(self):
        # 짧고 자유로운 방식 (2026-11-22): P-01, P-03 의 시작 특징만 고정한다
        for f in tf.load_list()["faces"]:
            for v in tf.VIEWS:
                pr = f["views"][v]["face_prompt"]
                self.assertLess(len(pr), 600, (f["id"], v))
                self.assertIn("monolid", pr)
                self.assertIn("thin lips", pr)
                self.assertIn("no lipstick" if v == "front" else "nothing covering the eye or lips", pr)
            self.assertTrue(f["picks"]["scene"].strip())

    def test_training_faces_never_in_the_rated_registry(self):
        reg = json.loads((S.SIM_DIR / "face_registry.json").read_text(encoding="utf-8"))
        ids = {e["id"] for e in reg["faces"]}
        self.assertFalse(any(i.startswith("tf-") for i in ids))

    def test_status_is_checked(self):
        doc = tf.load_list()
        doc["faces"][0]["status"] = "approved"
        p = S.make_temp_root("sim-tf-")
        self.addCleanup(S.remove_temp_root, p)
        (p / "l.json").write_text(json.dumps(doc), encoding="utf-8")
        with self.assertRaises(tf.TrainingListError):
            tf.load_list(p / "l.json")


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.root = S.make_temp_root("sim-tf-")
        self.addCleanup(S.remove_temp_root, self.root)
        (self.root / tf.AFTER_FOLDER).mkdir()
        self.doc = {"folder": "x", "faces": []}
        for fid in ("tf-01", "tf-02"):
            self.doc["faces"].append({"id": fid, "status": "made", "views": {
                v: {"file": fid + ("-90" if v == "profile" else "") + ".png", "face_prompt": S.FICTIONAL,
                    "follow_ups": [], "made_on": None, "image_sha256": None} for v in tf.VIEWS}})

    def put_face(self, fid, **odd):
        """얼굴 하나의 6개 파일을 만든다. odd = {상대 경로: 바이트} 로 일부를 바꿔 넣는다."""
        face = [f for f in self.doc["faces"] if f["id"] == fid][0]
        for i, (_, rel, _) in enumerate(tf.face_files(face)):
            (self.root / rel).write_bytes(odd.get(rel, png_bytes(i)))

    def run_check(self):
        lines = []
        n = tf.check_all(self.doc, self.root, say=lines.append)
        return n, "\n".join(lines)

    def test_six_files_per_face_with_names(self):
        face = self.doc["faces"][0]
        rels = [rel for _, rel, _ in tf.face_files(face)]
        self.assertEqual(rels, ["tf-01.png", "tf-01-90.png", "after/tf-01.P-01.png", "after/tf-01-90.P-01.png",
                                "after/tf-01.P-03.png", "after/tf-01-90.P-03.png"])

    def test_complete_faces_pass(self):
        self.put_face("tf-01")
        self.put_face("tf-02")
        n, text = self.run_check()
        self.assertEqual(n, 0, text)
        self.assertIn("checked 12 file(s), 0 not made yet, 0 problem(s)", text)

    def test_missing_converted_and_screenshot_files_are_problems(self):
        self.put_face("tf-01", **{"after/tf-01.P-03.png": png_bytes(9, c2pa=False),   # C2PA 없음
                                  "tf-01-90.png": b"RIFF....WEBP FICTIONAL"})          # PNG 아님
        n, text = self.run_check()                                                   # tf-02 는 6장 모두 없음
        self.assertEqual(n, 8, text)
        self.assertIn("no C2PA record", text)
        self.assertIn("not a PNG", text)
        self.assertIn("MISSING", text)

    def test_files_not_made_yet_and_rejected_faces_are_not_problems(self):
        self.doc["faces"][0]["status"] = "to_make"
        self.doc["faces"][1]["status"] = "rejected"
        n, text = self.run_check()
        self.assertEqual(n, 0, text)
        self.assertIn("checked 0 file(s), 6 not made yet", text)

    def test_hash_mismatch_is_a_problem(self):
        self.put_face("tf-01")
        self.doc["faces"] = self.doc["faces"][:1]
        self.doc["faces"][0]["views"]["front"]["image_sha256"] = "0" * 64
        n, text = self.run_check()
        self.assertEqual(n, 1, text)
        self.assertIn("HASH DIFFERS", text)
        self.assertNotEqual(registry.sha256_of_file(self.root / "tf-01.png"), "0" * 64)

    def test_check_does_not_use_face_detection(self):
        # 얼굴 찾기를 하지 않는다 (2026-11-22): 모듈이 검출기나 mediapipe 를 쓰지 않는다
        src = (S.SIM_DIR / "simulator" / "training_faces.py").read_text(encoding="utf-8")
        for word in ("mediapipe", "face_input", "detector"):
            self.assertNotIn(word, src)


class PageTest(unittest.TestCase):
    def test_page_holds_every_prompt_and_no_script_break(self):
        doc = tf.load_list()
        html = tf.build_page(doc)
        self.assertNotIn("__DATA__", html)
        self.assertNotIn("__FIXES__", html)
        data = json.loads(html.split("const DATA = ")[1].split(";\nconst FIXES")[0].replace("<\\/", "</"))
        self.assertEqual([f["id"] for f in data["faces"]], [f["id"] for f in doc["faces"]])
        for f, g in zip(doc["faces"], data["faces"]):
            for v in tf.VIEWS:
                self.assertEqual(g["views"][v]["face_prompt"], f["views"][v]["face_prompt"])
        script = html.split("<script>")[1]
        self.assertEqual(script.count("</script"), 1)   # 데이터 안에서 스크립트가 끊기지 않는다

    def test_page_has_the_approved_after_prompts(self):
        html = tf.build_page(tf.load_list())
        self.assertEqual(tf.AFTER_PROMPTS, {"P-01": "쌍꺼풀 수술", "P-03": "입술 필러 후 모습으로, 입술을 자연스럽게 조금 더 도톰하게"})
        self.assertNotIn("__AFTER__", html)
        self.assertIn('"P-01": "쌍꺼풀 수술"', html)
        self.assertIn('"P-03": "입술 필러 후 모습으로, 입술을 자연스럽게 조금 더 도톰하게"', html)
        self.assertIn("`쌍꺼풀 수술`", DOC)
        self.assertIn("`입술 필러 후 모습으로, 입술을 자연스럽게 조금 더 도톰하게`", DOC)

    def test_page_sends_nothing(self):
        html = tf.build_page(tf.load_list())
        for word in ("fetch(", "XMLHttpRequest", "http://", "https://", "<link", "src="):
            self.assertNotIn(word, html)


if __name__ == "__main__":
    unittest.main()

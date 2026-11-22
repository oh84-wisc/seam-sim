"""학습 얼굴 목록 (sim/training_faces.json) 과 검사 (ADR 0003, 0008).

이미지, 랜드마크는 모두 가상(FICTIONAL)이다. 검출기는 가짜 함수라 mediapipe 를 읽지 않는다.
그림은 임시 폴더에만 쓴다. 진짜 목록과 승인된 문서는 읽기만 한다.
"""
import hashlib
import json
import re
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

import sim_support as S

from simulator import config, face_input, registry, training_faces as tf

SETTINGS = config.load_settings()
SIZE = SETTINGS["face_input_size"]
VCS = config.load_visible_changes()
DOC = (S.REPO_ROOT / "docs" / "training-face-prompts.md").read_text(encoding="utf-8")


def detector_for(table):
    """가짜 검출기: 정사각형 이미지 바이트의 해시 -> 미리 정한 랜드마크 목록."""
    def detect(img):
        return table[hashlib.sha256(np.ascontiguousarray(img).tobytes()).hexdigest()]
    return detect


def square_key(path):
    sq = face_input.square_image(face_input.read_rgb(path), SIZE)
    return hashlib.sha256(np.ascontiguousarray(sq).tobytes()).hexdigest()


def slightly_turned_front():
    """정면 기준은 넘지만 측면은 아닌 가짜 정면 (학습 얼굴의 '몇 도' 드리프트 흉내)."""
    lim = float(SETTINGS["frontal_limit_frac_W"])
    for t in (0.05, 0.1, 0.15, 0.2, 0.3):
        lm = S.stub_profile_landmarks(turn=t)
        if face_input.frontal_offset_frac_W(lm) > lim:
            return lm
    raise AssertionError("no stub turn beyond the frontal limit")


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
        self.table = {}
        self.doc = {"folder": "x", "faces": []}
        for i, fid in enumerate(("tf-01", "tf-02")):
            self.doc["faces"].append({"id": fid, "status": "made", "views": {
                v: {"file": fid + ("-90" if v == "profile" else "") + ".png", "face_prompt": S.FICTIONAL,
                    "follow_ups": [], "made_on": None, "image_sha256": None} for v in tf.VIEWS}})

    def put(self, fid, view, landmarks, seed):
        name = fid + ("-90" if view == "profile" else "") + ".png"
        img = S.synthetic_image(SIZE, SIZE, seed=seed)
        Image.fromarray(img).save(self.root / name)
        self.table[square_key(self.root / name)] = landmarks
        return name

    def run_check(self):
        lines = []
        n = tf.check_all(self.doc, self.root, detector_for(self.table), SETTINGS, VCS, say=lines.append)
        return n, "\n".join(lines)

    def test_good_and_slightly_turned_faces_pass_with_a_note(self):
        self.put("tf-01", "front", [S.stub_profile_landmarks(turn=0.0)], 1)
        self.put("tf-01", "profile", [S.stub_profile_landmarks(turn=1.0)], 2)
        self.put("tf-02", "front", [slightly_turned_front()], 3)
        self.put("tf-02", "profile", [S.stub_profile_landmarks(turn=1.0)], 4)
        n, text = self.run_check()
        self.assertEqual(n, 0, text)
        self.assertIn("note: turned beyond the sample-face limit", text)
        self.assertIn("checked 4 image(s), 0 not made yet, 0 problem(s)", text)

    def test_missing_made_file_no_face_and_bad_profile_are_problems(self):
        self.put("tf-01", "front", [], 1)                                       # 얼굴 없음
        self.put("tf-01", "profile", [S.stub_profile_landmarks(turn=0.0)], 2)   # 정면을 측면으로 줌
        n, text = self.run_check()                                               # tf-02 는 둘 다 없음
        self.assertEqual(n, 4, text)
        self.assertIn("no_face", text)
        self.assertIn("MISSING", text)

    def test_files_not_made_yet_are_not_problems(self):
        for f in self.doc["faces"]:
            f["status"] = "to_make"
        n, text = self.run_check()
        self.assertEqual(n, 0)
        self.assertIn("checked 0 image(s), 4 not made yet", text)

    def test_hash_mismatch_is_a_problem(self):
        name = self.put("tf-01", "front", [S.stub_profile_landmarks(turn=0.0)], 1)
        self.doc["faces"][0]["views"]["front"]["image_sha256"] = "0" * 64
        self.doc["faces"] = self.doc["faces"][:1]
        self.doc["faces"][0]["status"] = "to_make"
        n, text = self.run_check()
        self.assertEqual(n, 1, text)
        self.assertIn("HASH DIFFERS", text)
        self.assertNotEqual(registry.sha256_of_file(self.root / name), "0" * 64)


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

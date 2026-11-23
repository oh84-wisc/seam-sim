"""학습 묶음 `training_faces.py pack` (스펙 Seam 1, AC-1.1 ~ AC-1.7, ADR 0003, 0008).

그림은 모두 가상(FICTIONAL) 합성 PNG 이고 C2PA 청크도 가짜다 (test_training_faces.py 와 같은 방식).
목록, 그림, 데이터 루트는 모두 임시 폴더에 둔다. 진짜 sim/lora_config.json 과 sim/face_registry.json 은 읽기만 한다.
"""
import hashlib
import json
import unittest
import zipfile

import sim_support as S
from test_training_faces import png_bytes

from simulator import lora_config, lora_pack, paths, registry, training_faces as tf

FACE_IDS = ("tf-01", "tf-02", "tf-03")


def fake_doc():
    """가상 학습 얼굴 목록 (3명 모두 made). 해시는 None (목록에 해시가 없으면 비교하지 않는다)."""
    faces = []
    for fid in FACE_IDS:
        faces.append({"id": fid, "status": "made", "person": S.FICTIONAL, "picks": {"scene": S.FICTIONAL},
                      "views": {v: {"file": fid + ("-90" if v == "profile" else "") + ".png", "face_prompt": S.FICTIONAL,
                                    "follow_ups": [], "made_on": None, "image_sha256": None} for v in tf.VIEWS}})
    return {"_note": S.FICTIONAL, "folder": "x", "faces": faces}


def snapshot(root):
    """폴더 안 모든 파일 -> 바이트 (쓰기 전후를 비교한다)."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


class PackTest(unittest.TestCase):
    def setUp(self):
        self.faces = S.make_temp_root("sim-tp-faces-")
        self.data = S.make_temp_root("sim-tp-data-")
        self.addCleanup(S.remove_temp_root, self.faces)
        self.addCleanup(S.remove_temp_root, self.data)
        (self.faces / tf.AFTER_FOLDER).mkdir()
        self.doc = fake_doc()
        for k, f in enumerate(self.doc["faces"]):
            for i, (_, rel, _) in enumerate(tf.face_files(f)):
                (self.faces / rel).write_bytes(png_bytes(10 * k + i))
        self.cfg = lora_config.load_lora_config()
        self.real_pack_existed = (paths.DEFAULT_DATA_ROOT / lora_pack.PACK_FOLDER).exists()

    def write_list(self):
        p = self.faces / "list.json"
        p.write_text(json.dumps(self.doc), encoding="utf-8")
        return p

    def run_pack(self):
        """CLI 처럼 실행한다. -> (종료 코드, 출력 글)"""
        lines = []
        code = tf.main(["pack", "--data-root", str(self.data)], say=lines.append,
                       list_path=self.write_list(), folder=self.faces)
        return code, "\n".join(lines)

    def archive(self):
        return self.data / lora_pack.PACK_FOLDER / lora_pack.PACK_FILE

    def read_zip(self):
        with zipfile.ZipFile(self.archive()) as z:
            return {n: z.read(n) for n in z.namelist()}

    def assert_wrote_nothing(self, before):
        self.assertEqual(snapshot(self.data), before)
        self.assertFalse((self.data / lora_pack.PACK_FOLDER).exists())

    # AC-1.1
    def test_pack_has_two_datasets_with_matched_pairs(self):
        code, text = self.run_pack()
        self.assertEqual(code, 0, text)
        files = self.read_zip()
        for vc in ("P-01", "P-03"):
            controls = sorted(n.split("/")[-1][:-4] for n in files if n.startswith(vc + "/control/"))
            targets = sorted(n.split("/")[-1][:-4] for n in files if n.startswith(vc + "/target/") and n.endswith(".png"))
            caps = sorted(n.split("/")[-1][:-4] for n in files if n.startswith(vc + "/target/") and n.endswith(".txt"))
            want = sorted(lora_pack.pair_base(f, v) for f in FACE_IDS for v in tf.VIEWS)
            self.assertEqual(len(want), 2 * len(FACE_IDS))
            self.assertEqual(controls, want)
            self.assertEqual(targets, want)
            self.assertEqual(caps, want)
        # control = 전 그림, target = 그 변화의 후 그림 (바이트가 같다)
        self.assertEqual(files["P-03/control/tf-02-profile.png"], (self.faces / "tf-02-90.png").read_bytes())
        self.assertEqual(files["P-03/target/tf-02-profile.png"],
                         (self.faces / tf.AFTER_FOLDER / "tf-02-90.P-03.png").read_bytes())
        self.assertEqual(files["P-01/target/tf-01-front.png"],
                         (self.faces / tf.AFTER_FOLDER / "tf-01.P-01.png").read_bytes())

    # AC-1.2
    def test_captions_are_the_committed_captions(self):
        self.run_pack()
        files = self.read_zip()
        committed = json.loads((S.SIM_DIR / "lora_config.json").read_text(encoding="utf-8"))["captions"]
        n = 0
        for name, b in files.items():
            if name.endswith(".txt"):
                vc, _, base = name.split("/")
                view = "front" if base.endswith("-front.txt") else "profile"
                self.assertTrue(base.endswith("-%s.txt" % view))
                self.assertEqual(b.decode("utf-8"), committed[vc][view], name)
                n += 1
        self.assertEqual(n, 2 * 2 * len(FACE_IDS))

    # AC-1.3
    def test_missing_file_refuses_and_writes_nothing(self):
        (self.faces / tf.AFTER_FOLDER / "tf-03-90.P-01.png").unlink()
        before = snapshot(self.data)
        code, text = self.run_pack()
        self.assertNotEqual(code, 0)
        self.assertIn("MISSING", text)
        self.assertIn("tf-03-90.P-01.png", text)
        self.assertIn("pack refused", text)
        self.assert_wrote_nothing(before)

    def test_hash_mismatch_refuses_and_writes_nothing(self):
        self.doc["faces"][1]["views"]["front"]["image_sha256"] = "0" * 64
        before = snapshot(self.data)
        code, text = self.run_pack()
        self.assertNotEqual(code, 0)
        self.assertIn("HASH DIFFERS", text)
        self.assertIn("tf-02 front", text)
        self.assert_wrote_nothing(before)

    def test_missing_c2pa_refuses_and_writes_nothing(self):
        (self.faces / tf.AFTER_FOLDER / "tf-01.P-03.png").write_bytes(png_bytes(99, c2pa=False))
        before = snapshot(self.data)
        code, text = self.run_pack()
        self.assertNotEqual(code, 0)
        self.assertIn("no C2PA record", text)
        self.assertIn("tf-01 front P-03", text)
        self.assert_wrote_nothing(before)

    def test_matching_hashes_pass(self):
        # 목록의 해시가 맞으면 통과한다 (해시 비교가 실제로 일어나는 경우)
        for f in self.doc["faces"]:
            for v in tf.VIEWS:
                f["views"][v]["image_sha256"] = registry.sha256_of_file(self.faces / f["views"][v]["file"])
        code, text = self.run_pack()
        self.assertEqual(code, 0, text)

    # AC-1.4
    def test_manifest_lists_every_file_with_its_hash(self):
        self.run_pack()
        files = self.read_zip()
        man = json.loads(files.pop(lora_pack.MANIFEST).decode("utf-8"))
        listed = {e["path"]: e for e in man["files"]}
        self.assertEqual(sorted(listed), sorted(files))
        for name, b in files.items():
            self.assertEqual(listed[name]["sha256"], hashlib.sha256(b).hexdigest(), name)
            self.assertEqual(listed[name]["size"], len(b), name)

    # AC-1.5
    def test_four_training_configs_and_one_pipeline_check(self):
        self.run_pack()
        files = self.read_zip()
        names = sorted(n for n in files if n.startswith(lora_pack.CONFIG_FOLDER + "/"))
        self.assertEqual(names, ["configs/P-01-4B.json", "configs/P-01-9B.json", "configs/P-03-4B.json",
                                 "configs/P-03-9B.json", "configs/pipeline-check.json"])
        confs = {n: json.loads(files[n].decode("utf-8")) for n in names}
        models = self.cfg["models"]

        def strip(c):
            """다를 수 있는 곳(모델, 데이터셋, 이름)을 지운 사본."""
            c = json.loads(json.dumps(c))
            proc = c["config"]["process"][0]
            for k in ("name_or_path", "arch"):
                proc["model"].pop(k)
            for k in ("folder_path", "control_path"):
                proc["datasets"][0].pop(k)
            c["config"].pop("name")
            c["meta"].pop("base_revision")
            return c

        four = [confs["configs/%s-%s.json" % (vc, m)] for vc in ("P-01", "P-03") for m in ("4B", "9B")]
        for c in four[1:]:
            self.assertEqual(strip(c), strip(four[0]))
        for vc in ("P-01", "P-03"):
            for m in ("4B", "9B"):
                c = confs["configs/%s-%s.json" % (vc, m)]
                proc = c["config"]["process"][0]
                self.assertEqual(proc["model"]["name_or_path"], models[m]["base_repo"])
                self.assertEqual(proc["model"]["arch"], models[m]["ai_toolkit_arch"])
                self.assertEqual(c["meta"]["base_revision"], models[m]["base_revision"])
                self.assertEqual(proc["datasets"][0]["folder_path"], "${LORA_PACK_DIR}/%s/target" % vc)
                self.assertEqual(proc["datasets"][0]["control_path"], "${LORA_PACK_DIR}/%s/control" % vc)
                self.assertEqual(c["config"]["name"], lora_config.lora_id(vc, m))
                self.assertEqual(proc["train"]["steps"], self.cfg["settings"]["steps"])
                self.assertEqual(proc["network"]["linear"], self.cfg["settings"]["rank"])
                self.assertEqual(proc["train"]["lr"], self.cfg["settings"]["learning_rate"])
                self.assertEqual(proc["save"]["save_every"], self.cfg["settings"]["checkpoint_interval"])
        pc = confs["configs/pipeline-check.json"]
        proc = pc["config"]["process"][0]
        self.assertEqual(proc["train"]["steps"], self.cfg["settings"]["pipeline_check_steps"])
        self.assertLess(proc["train"]["steps"], self.cfg["settings"]["steps"])
        self.assertEqual(proc["model"]["name_or_path"], models["9B"]["base_repo"])
        self.assertEqual(pc["meta"]["base_revision"], models["9B"]["base_revision"])
        self.assertEqual(proc["datasets"][0]["folder_path"], "${LORA_PACK_DIR}/P-01/target")
        self.assertLessEqual(proc["save"]["save_every"], proc["train"]["steps"])
        self.assertNotEqual(pc["config"]["name"], confs["configs/P-01-9B.json"]["config"]["name"])

    # AC-1.6
    def test_no_rated_sample_face_id_anywhere(self):
        self.run_pack()
        reg = json.loads((S.SIM_DIR / "face_registry.json").read_text(encoding="utf-8"))
        ids = [e["id"] for e in reg["faces"]]
        self.assertTrue({"face-02", "face-05", "face-06"} <= set(ids))
        raw = self.archive().read_bytes()
        files = self.read_zip()
        for i in ids:
            self.assertNotIn(i.encode("utf-8"), raw)
            for name, b in files.items():
                self.assertNotIn(i, name)
                self.assertNotIn(i.encode("utf-8"), b)

    def test_rated_face_id_is_refused(self):
        # 목록에 평가용 얼굴 id 가 들어오면 거절한다 (load_list 는 tf- 로 시작하는 id 만 받으므로 함수에 직접 넣는다)
        self.doc["faces"][0]["id"] = "face-05"
        before = snapshot(self.data)
        with self.assertRaises(lora_pack.PackError) as e:
            lora_pack.build_pack(self.doc, self.faces, data_root=self.data, cfg=self.cfg, say=lambda *_: None)
        self.assertIn("face-05", str(e.exception))
        self.assert_wrote_nothing(before)

    def test_file_naming_a_rated_face_is_refused(self):
        f = self.doc["faces"][0]["views"]["front"]
        (self.faces / "tf-01.png").rename(self.faces / "face-02.png")
        (self.faces / tf.AFTER_FOLDER / "tf-01.P-01.png").rename(self.faces / tf.AFTER_FOLDER / "face-02.P-01.png")
        (self.faces / tf.AFTER_FOLDER / "tf-01.P-03.png").rename(self.faces / tf.AFTER_FOLDER / "face-02.P-03.png")
        f["file"] = "face-02.png"
        before = snapshot(self.data)
        code, text = self.run_pack()
        self.assertNotEqual(code, 0)
        self.assertIn("face-02", text)
        self.assert_wrote_nothing(before)

    # AC-1.7
    def test_nothing_written_outside_the_data_root(self):
        faces_before = snapshot(self.faces)
        code, text = self.run_pack()
        self.assertEqual(code, 0, text)
        list_file = "list.json"   # 테스트 자신이 쓴 목록
        after = snapshot(self.faces)
        after.pop(list_file)
        self.assertEqual(after, faces_before)
        self.assertEqual(sorted(snapshot(self.data)), ["FICTIONAL.txt", "lora-pack/lora-pack.zip"])
        self.assertEqual((paths.DEFAULT_DATA_ROOT / lora_pack.PACK_FOLDER).exists(), self.real_pack_existed)

    def test_running_twice_replaces_the_archive(self):
        self.assertEqual(self.run_pack()[0], 0)
        self.assertEqual(self.run_pack()[0], 0)
        self.assertEqual(sorted(snapshot(self.data)), ["FICTIONAL.txt", "lora-pack/lora-pack.zip"])

    def test_to_make_faces_are_left_out_and_no_made_face_refuses(self):
        self.doc["faces"][2]["status"] = "to_make"
        for _, rel, _ in tf.face_files(self.doc["faces"][2]):
            (self.faces / rel).unlink()
        code, text = self.run_pack()
        self.assertEqual(code, 0, text)
        self.assertFalse(any("tf-03" in n for n in self.read_zip()))
        for f in self.doc["faces"]:
            f["status"] = "to_make"
        self.archive().unlink()
        code, text = self.run_pack()
        self.assertNotEqual(code, 0)
        self.assertIn("no made training faces", text)
        self.assertFalse(self.archive().exists())

    def test_usage_names_pack(self):
        lines = []
        self.assertEqual(tf.main(["nope"], say=lines.append), 2)
        self.assertIn("pack", "\n".join(lines))
        self.assertIn("--data-root", "\n".join(lines))


if __name__ == "__main__":
    unittest.main()

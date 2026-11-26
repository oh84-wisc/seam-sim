"""T3 테스트 (real faces, AC-1): 정면만 있는 얼굴의 register -> 승인(손으로) -> intake --check -> intake.

- register 는 얼굴에 있는 장면(정면)의 해시만 적는다.
- intake --check 는 없는 측면을 'not present' 로 알려 주고 문제로 세지 않으며, 정면은 검사한다.
- intake 는 정면 얼굴 입력 폴더와 정면 윤곽 그림 폴더만 만든다.
- 정면이 없는 얼굴은 여전히 거절된다.
- role rated 와 role real 둘 다 본다. 두 장면 얼굴은 예전 그대로 함께 돈다.

모든 그림, 랜드마크, 등록부는 가상(FICTIONAL)이다. 실제 사진은 열지 않는다.
가짜 검출기(fixture_detector)와 임시 데이터 루트만 쓴다. 모델도, 유료 API 도 쓰지 않는다.
"""
import io
import json
import unittest

import sim_support  # noqa: F401  (sim/ 을 sys.path 에 넣는다)
from sim_support import FICTIONAL, copy_config_dir, make_temp_root, remove_temp_root

from PIL import Image

from simulator import commands, config, fixture, paths, registry

VCS = config.load_visible_changes()
DETECTOR = fixture.fixture_detector(VCS)


def front_only(entry):
    """가상 항목에서 측면을 지운다 (정면만 있는 얼굴)."""
    entry["views"].pop(registry.PROFILE)
    return entry


def real_entry(face_id, n):
    """가상 real 항목: id real-NN, 주인 확인은 adult_looking 하나, 프롬프트 없음, 정면만."""
    e = front_only(fixture.fictional_face(face_id, n, fixture.TRAITS["face-02"], role=registry.ROLE_REAL,
                                          status=None))
    e["owner_checks"] = {"adult_looking": None}
    e["views"][registry.FRONT]["face_prompt"] = ""
    e["views"][registry.FRONT]["follow_ups"] = []
    return e


class Root:
    """임시 데이터 루트: 두 장면 얼굴 face-02, 정면만 있는 rated 얼굴 face-05, 정면만 있는 real 얼굴 real-01."""

    def __init__(self):
        self.root = make_temp_root("sim-t3-")
        self.faces = self.root / "faces"
        self.faces.mkdir()
        copy_config_dir(self.root / "config")
        faces = [
            fixture.fictional_face("face-02", 1, fixture.TRAITS["face-02"], status=None),
            front_only(fixture.fictional_face("face-05", 2, fixture.TRAITS["face-05"], status=None)),
            real_entry("real-01", 3),
        ]
        # 그림 쓰기: 얼굴에 있는 장면만 (정면만 있는 얼굴은 측면 파일이 없다)
        for i, e in enumerate(faces):
            imgs = {registry.FRONT: fixture.fixture_face_image(i + 1),
                    registry.PROFILE: fixture.fixture_profile_image(i + 1)}
            for view in registry.face_views(e):
                Image.fromarray(imgs[view]).save(self.faces / e["views"][view]["file"], format="PNG",
                                                 compress_level=1)
        self.reg_path = self.root / "face_registry.json"
        self.write_registry({"_note": FICTIONAL, "faces_folder": str(self.faces), "faces": faces})

    def registry_doc(self):
        return json.loads(self.reg_path.read_text(encoding="utf-8"))

    def write_registry(self, doc):
        self.reg_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def run(self, *argv, **kw):
        out, err = io.StringIO(), io.StringIO()
        rc = commands.main(list(argv) + ["--data-root", str(self.root)], out=out, err=err, detector=DETECTOR, **kw)
        return rc, out.getvalue(), err.getvalue()

    def approve_all(self):
        """주인이 손으로 하는 얼굴 확인 (가상 등록부를 직접 고친다). real 은 adult_looking 하나만."""
        doc = self.registry_doc()
        for f in doc["faces"]:
            f["status"] = "approved"
            if f["role"] == registry.ROLE_REAL:
                f["owner_checks"] = {"adult_looking": True}
            else:
                f["owner_checks"] = {"adult_looking": True, "not_real_person": True}
        self.write_registry(doc)

    def cleanup(self):
        remove_temp_root(self.root)


class FrontOnlyIntake(unittest.TestCase):
    def setUp(self):
        self.r = Root()

    def tearDown(self):
        self.r.cleanup()

    def faces_by_id(self):
        return {f["id"]: f for f in self.r.registry_doc()["faces"]}

    def test_register_writes_only_present_view_hashes(self):
        rc, out, err = self.r.run("register")
        self.assertEqual(rc, commands.OK, out + err)
        faces = self.faces_by_id()
        # 두 장면 얼굴: 두 해시 모두
        self.assertIsNotNone(faces["face-02"]["views"]["front"]["image_sha256"])
        self.assertIsNotNone(faces["face-02"]["views"]["profile"]["image_sha256"])
        # 정면만 있는 rated, real: 정면 해시만, 측면 칸은 생기지 않는다
        for fid in ("face-05", "real-01"):
            self.assertIsNotNone(faces[fid]["views"]["front"]["image_sha256"], fid)
            self.assertEqual(set(faces[fid]["views"]), {"front"}, fid)
        self.assertNotIn("missing", out)
        self.assertNotIn("face-05 profile", out)
        self.assertNotIn("real-01 profile", out)
        self.assertIn("recorded face-05 front", out.replace("  ", " ").replace("  ", " "))

    def test_approve_then_check_names_missing_profile_as_not_present(self):
        self.assertEqual(self.r.run("register")[0], commands.OK)
        self.r.approve_all()
        # 승인된 등록부가 검사를 통과한다 (정면 해시만으로 승인 가능)
        reg = registry.load_registry(self.r.reg_path)
        self.assertEqual([e["id"] for e in registry.approved_real_faces(reg)], ["real-01"])
        self.assertEqual([e["id"] for e in registry.approved_rated_faces(reg)], ["face-02", "face-05"])

        rc, out, err = self.r.run("intake", "--check", swap_reader=lambda: 100.0)
        self.assertEqual(rc, commands.OK, out + err)
        self.assertEqual(err, "")
        lines = out.splitlines()
        for fid in ("face-05", "real-01"):
            # 정면은 검사된다
            self.assertTrue(any(l.startswith(fid + " ") and "one face, frontal" in l for l in lines), fid)
            # 측면은 'not present' 로만 알린다 (MISSING 아님)
            prof = [l for l in lines if l.startswith("%s (profile)" % fid)]
            self.assertEqual(len(prof), 1, prof)
            self.assertIn("not present", prof[0])
            self.assertNotIn("MISSING", prof[0])
        # 두 장면 얼굴은 예전처럼 측면도 검사된다
        self.assertTrue(any(l.startswith("face-02 (profile)") and "one face, profile" in l for l in lines))
        self.assertNotIn("MISSING", out)
        # 요약: 4 파일 (face-02 두 장, face-05 정면, real-01 정면), 검사한 장면 이름
        self.assertIn("checked 4 file(s) (front and profile)", out)
        # 맞음 표에 정면만 있는 얼굴도 부위 결과가 나온다 ('no face input' 이 아님)
        fit_rows = [l for l in lines if l.startswith(("face-05 ", "real-01 ")) and "ok front" in l]
        self.assertTrue(fit_rows, out)

    def test_check_summary_front_only_registry(self):
        # 정면만 있는 얼굴만 있는 등록부: 요약이 'front' 만 말한다
        doc = self.r.registry_doc()
        doc["faces"] = [f for f in doc["faces"] if f["id"] != "face-02"]
        self.r.write_registry(doc)
        rc, out, err = self.r.run("intake", "--check", swap_reader=lambda: 100.0)
        self.assertEqual(rc, commands.OK, out + err)
        self.assertIn("checked 2 file(s) (front);", out)
        self.assertNotIn("front and profile", out)

    def test_intake_makes_only_front_for_front_only_faces(self):
        self.assertEqual(self.r.run("register")[0], commands.OK)
        self.r.approve_all()
        rc, out, err = self.r.run("intake")
        self.assertEqual(rc, commands.OK, out + err)
        root = self.r.root
        overlays = paths.overlays_dir(root) / commands.INTAKE_OVERLAY_FOLDER
        for fid in ("face-05", "real-01"):
            # 얼굴 입력: 정면 폴더만
            self.assertTrue((paths.face_inputs_dir(root) / fid / "front" / "image.png").is_file(), fid)
            self.assertEqual(sorted(p.name for p in (paths.face_inputs_dir(root) / fid).iterdir()), ["front"])
            # 윤곽 그림: 정면 폴더만, 보이는 변화마다 하나
            self.assertEqual(sorted(p.name for p in (overlays / fid).iterdir()), ["front"])
            self.assertEqual(len(list((overlays / fid / "front").glob("*.png"))), len(VCS))
        # 두 장면 얼굴은 예전 그대로 두 장면 모두
        self.assertEqual(sorted(p.name for p in (paths.face_inputs_dir(root) / "face-02").iterdir()),
                         ["front", "profile"])
        self.assertEqual(sorted(p.name for p in (overlays / "face-02").iterdir()), ["front", "profile"])
        self.assertNotIn("MISSING", out)
        self.assertNotIn("REJECTED", out)
        # 특징 시트는 정면만 있는 얼굴의 측면을 '빠졌다'고 하지 않는다
        self.assertNotIn("trait sheet is missing", out)
        self.assertIn("trait sheet:", out)

    def test_face_without_front_is_refused(self):
        for fid in ("face-05", "real-01"):
            with self.subTest(face=fid):
                doc = self.r.registry_doc()
                for f in doc["faces"]:
                    if f["id"] == fid:
                        f["views"] = {}
                self.r.write_registry(doc)
                for argv in (("register",), ("intake", "--check"), ("intake",)):
                    rc, out, err = self.r.run(*argv, swap_reader=lambda: 100.0)
                    self.assertEqual(rc, commands.NOT_STARTED, argv)
                    self.assertIn("views.front", err)
                    self.assertIn("every face has a front view", err)
                # 아무 얼굴 입력도 만들지 않았다
                self.assertFalse(paths.face_inputs_dir(self.r.root).exists()
                                 and any(paths.face_inputs_dir(self.r.root).iterdir()))
                self.tearDown()
                self.setUp()


if __name__ == "__main__":
    unittest.main()

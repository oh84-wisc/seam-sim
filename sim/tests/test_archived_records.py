"""sample-faces-v2 T3: 보관된 얼굴의 기록(archived_face)은 기록을 고르는 모든 곳에서 빠진다 (ADR 0013).

이야기 16-25, 43. "현재 기록" 규칙 하나(manifest.is_current / current_records)를 쓰는 곳:
- 가려진 평가 항목 (조정, 최종 두 라운드), 조정 결과 (가장 최근 기록, 실행 횟수)
- 평가 파일: 보관된 기록의 옛 평가는 그대로 남는다 (다른 항목을 저장해도 바이트 그대로)
- 임시 예시 (placeholder): 보관된 기록을 가리키면 무시하고 보관 id 를 적은 경고를 남긴다
- LoRA 훑기의 "같은 설정 이미 함" 건너뛰기, batch 의 "이미 함" 건너뛰기
- freeze 명령의 조정 기록 보여 주기

모든 데이터는 임시 폴더의 가상(FICTIONAL) 데이터다 (simulator.fixture 의 도형 얼굴, 가짜 방법).
진짜 sim/data/ 는 읽지도 쓰지도 않는다. 서버는 진짜 uvicorn 을 127.0.0.1 빈 포트에 띄운다.
"""
import io
import json
import logging
import shutil
import unittest
from unittest import mock

import agent_support
from agent_support import Server, make_temp_root, remove_temp_root

from simulator import commands, fixture, manifest, paths, runner, worker
from test_lora_live import CK_A, Env, FakeClient, lora_cell

VIEWS = ("front", "profile")
KINDS = ("original", "outline", "illustration")
ARCHIVE_ID = "face-05@2026-11-24"   # 가상 보관 id
TEMPS = []
ROOTS = {}


def new_temp():
    t = make_temp_root("sim-t3-arch-")
    TEMPS.append(t)
    return t


def setUpModule():
    base = new_temp()
    for scen in fixture.SCENARIOS:
        ROOTS[scen] = agent_support.fixture_root(base, scen)


def tearDownModule():
    for t in TEMPS:
        remove_temp_root(t)


def copy_root(scen):
    """가상 루트 사본 (쓰기 테스트용). -> (루트 경로, 기록 이름 -> id)."""
    dst = new_temp() / "copy"
    shutil.copytree(ROOTS[scen]["root"], dst)
    return dst, dict(ROOTS[scen]["records"])


def mark_archived(root, ids, archive_id=ARCHIVE_ID):
    """archive-face 가 하듯 기록에 archived_face 를 적는다 (테스트용 가상 표시)."""
    doc = manifest.load(root)
    for r in doc["records"]:
        if r["id"] in ids:
            r[manifest.ARCHIVED_FACE] = archive_id
    manifest.save(doc, root)


def add_archived_final(root, src_id, face_id, cell, version, new_id):
    """보관된 얼굴의 최종 기록 하나를 더한다 (src 기록의 파일을 그대로 가리킨다)."""
    doc = manifest.load(root)
    r = json.loads(json.dumps(manifest.get(doc, src_id)))
    r.update(id=new_id, face_id=face_id, cell=cell, cell_version=version, kind=manifest.FINAL)
    r[manifest.ARCHIVED_FACE] = ARCHIVE_ID
    doc["records"].append(r)
    manifest.save(doc, root)
    return r


def write_list(entries):
    p = new_temp() / "placeholders.json"
    p.write_text(json.dumps({"_note": "FICTIONAL test list", "placeholders": entries}), encoding="utf-8")
    return p


# ---------------- 도우미 자체 ----------------
class HelperTest(unittest.TestCase):
    def test_is_current_and_current_records(self):
        doc = {"format_version": 2, "records": [{"id": "a"}, {"id": "b", "archived_face": ARCHIVE_ID},
                                                {"id": "c", "archived_face": None}]}
        self.assertEqual([manifest.is_current(r) for r in doc["records"]], [True, False, True])
        self.assertEqual([r["id"] for r in manifest.current_records(doc)], ["a", "c"])
        self.assertEqual(manifest.FORMAT_VERSION, 2)
        self.assertNotIn("archived_face", manifest.RECORD_FIELDS)    # 선택 필드: 필수 목록에 없다
        self.assertIn("archived_face", manifest.OPTIONAL_RECORD_FIELDS)

    def test_loader_accepts_records_with_and_without_the_field(self):
        root, names = copy_root("empty")
        mark_archived(root, {names["tuning.1.P-03.FLUX3K.v1"]})
        doc = manifest.load(root)
        self.assertEqual(sum(1 for r in doc["records"] if "archived_face" in r), 1)

    def test_put_never_replaces_an_archived_final(self):
        root, names = copy_root("empty")
        old_id = names["P-06.QWEN21.v1.face-05"]
        mark_archived(root, {old_id})
        doc = manifest.load(root)
        new = json.loads(json.dumps(manifest.get(doc, old_id)))
        new.pop("archived_face")
        new["id"] = "fict-new-final"
        self.assertIsNone(manifest.put(doc, new))
        self.assertIsNotNone(manifest.get(doc, old_id))
        self.assertEqual(manifest.find_pair(doc, "face-05", "P-06", "QWEN21", 1, current_only=True)["id"],
                         "fict-new-final")


# ---------------- HTTP: 가려진 항목, 조정 결과, 평가 파일 ----------------
class ReviewTest(unittest.TestCase):
    """full 시나리오 사본. 보관: P-03.FLUX3K 의 조정 기록 둘 (그 셀은 보관 기록뿐), P-06.FLUX2K4 의 최근 ok 조정 기록,
    그리고 face-05 x P-06.FLUX2K4 v1 의 최종 기록 하나 (가상)."""

    @classmethod
    def setUpClass(cls):
        cls.root, n = copy_root("full")
        cls.names = n
        cls.archived_tuning = {n["tuning.1.P-03.FLUX3K.v1"], n["tuning.2.P-03.FLUX3K.v1"],
                               n["tuning.6.P-06.FLUX2K4.v1"]}
        mark_archived(cls.root, cls.archived_tuning)
        cls.archived_final = add_archived_final(cls.root, n["tuning.6.P-06.FLUX2K4.v1"], "face-05",
                                                "P-06.FLUX2K4", 1, "fict0archived0final")["id"]
        cls.archived = cls.archived_tuning | {cls.archived_final}
        cls.ratings_path = paths.ratings_path(cls.root)
        cls.ratings_before = json.loads(cls.ratings_path.read_text(encoding="utf-8"))
        cls.srv = Server(cls.root, review=True)
        cls.c = cls.srv.signed_in_client()

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()

    def items(self, rnd):
        st, d = self.c.json("/api/review/items?round=%s" % rnd)
        self.assertEqual(st, 200, d)
        return [i["id"] for i in d["items"]]

    def test_blind_items_leave_out_archived_records_in_both_rounds(self):
        tuning, final = self.items("tuning"), self.items("final")
        self.assertTrue(tuning and final)
        for rid in self.archived:
            self.assertNotIn(rid, tuning)
            self.assertNotIn(rid, final)
        # 보관되지 않은 기록은 그대로 나온다
        self.assertIn(self.names["tuning.4.P-07.QWEN21.v2"], tuning)
        self.assertIn(self.names["P-06.QWEN21.v1.face-05"], final)

    def test_tuning_results_show_latest_current_record_and_count_current_runs(self):
        st, d = self.c.json("/api/review/tuning")
        self.assertEqual(st, 200, d)
        cells = {c["cell"]: c for c in d["cells"]}
        # 보관 기록뿐인 셀은 아무것도 보여 주지 않는다
        self.assertNotIn("P-03.FLUX3K", cells)
        # 최근 ok 기록이 보관됨 -> 그 앞의 현재 기록(실패)이 최근, 실행 횟수는 현재 기록 1 개
        p06 = cells["P-06.FLUX2K4"]
        self.assertEqual((p06["id"], p06["status"], p06["runs"]),
                         (self.names["tuning.5.P-06.FLUX2K4.v1"], "failed", 1))
        # 다른 셀은 그대로
        self.assertEqual(cells["P-07.QWEN21"]["runs"], 2)
        text = json.dumps(d)
        for rid in self.archived:
            self.assertNotIn(rid, text)

    def test_archived_images_are_not_served_by_review(self):
        for rid in self.archived:
            for view in VIEWS:
                st = self.c.req("/api/review/images/%s/%s/illustration" % (rid, view))[0]
                self.assertEqual(st, 404, rid)

    def test_old_ratings_stay_byte_identical_and_cannot_be_rerated(self):
        rated_archived = [rid for rid in self.archived_tuning if rid in self.ratings_before["entries"]]
        self.assertEqual(len(rated_archived), 3)
        # 다른 (현재) 항목을 저장한다 -> 파일이 다시 써진다
        cur = self.names["tuning.4.P-07.QWEN21.v2"]
        st, d = self.c.json("/api/review/ratings", method="POST",
                            body={"id": cur, "round": "tuning", "answer": "no", "note": "FICTIONAL"})
        self.assertEqual(st, 200, d)
        # 보관 기록은 다시 평가할 수 없다 (가려진 항목이 아니다) -> 400, 파일은 그대로
        st, d = self.c.json("/api/review/ratings", method="POST",
                            body={"id": rated_archived[0], "round": "tuning", "answer": "no"})
        self.assertEqual(st, 400, d)
        text = self.ratings_path.read_text(encoding="utf-8")
        after = json.loads(text)
        self.assertEqual(after["entries"][cur]["answer"], "no")
        for rid in rated_archived:
            self.assertEqual(after["entries"][rid], self.ratings_before["entries"][rid])
            # 파일 안의 그 항목 글자가 저장 전과 똑같다 (indent=1 같은 모양으로 쓴다)
            before_text = json.dumps({rid: self.ratings_before["entries"][rid]}, ensure_ascii=False,
                                     indent=1)[2:-2]
            self.assertIn(before_text.replace("\n", "\n "), text)
        # 평가 파일을 다시 읽어도 오류가 없다 (조정 결과 화면이 평가를 읽는다)
        self.assertEqual(self.c.json("/api/review/tuning")[0], 200)


# ---------------- HTTP: 임시 예시와 시뮬레이터 ----------------
class PlaceholderTest(unittest.TestCase):
    """empty 시나리오 사본 (선택된 방법 없음). P-03 임시 예시가 보관된 face-05 조정 기록을 가리킨다."""

    @classmethod
    def setUpClass(cls):
        cls.root, n = copy_root("empty")
        cls.rid = n["tuning.2.P-03.FLUX3K.v1"]     # face-05, P-03, ok
        mark_archived(cls.root, {cls.rid})
        cls.rec = manifest.get(manifest.load(cls.root), cls.rid)

    def test_archived_placeholder_is_ignored_with_a_warning(self):
        with Server(self.root, placeholders_path=write_list({"P-03": self.rid})) as srv:
            c = srv.signed_in_client()
            with self.assertLogs("simulator.placeholders", level=logging.WARNING) as cm:
                faces = {}
                for fid in fixture.RATED:
                    st, d = c.json("/api/sim/faces/%s" % fid)
                    self.assertEqual(st, 200, d)
                    faces[fid] = d
            log = "\n".join(cm.output)
            self.assertIn("P-03: illustration %s is on archived face %s, entry ignored" % (self.rid, ARCHIVE_ID),
                          log)
            for fid, d in faces.items():
                self.assertNotIn("lip_filler", {t["treatment"] for t in d["treatments"]}, fid)
            ph = srv.ctx.placeholders
            self.assertIsNone(ph.open_target("lip_filler"))
            self.assertFalse(ph.illustratable("lip_filler"))
            # 시뮬레이터 응답 어디에도 그 기록의 id 나 파일 경로가 없다
            files = [manifest.relative(p, self.root) for p in manifest.all_file_paths(self.rec, self.root)]
            self.assertEqual(len(files), 6)
            bodies = [c.req("/api/sim/faces")[2].decode("utf-8")]
            for fid in fixture.RATED:
                bodies.append(c.req("/api/sim/faces/%s" % fid)[2].decode("utf-8"))
                path = "/api/sim/faces/%s/treatments/lip_filler" % fid
                st, _, b = c.req(path)
                self.assertEqual(st, 404, (fid, b))
                bodies.append(b.decode("utf-8"))
                for view in VIEWS:
                    for kind in KINDS:
                        st, _, b = c.req("%s/%s/%s" % (path, view, kind))
                        self.assertEqual(st, 404, (fid, view, kind))
                        bodies.append(b.decode("utf-8"))
            for body in bodies:
                self.assertNotIn(self.rid, body)
                for f in files:
                    self.assertNotIn(f, body)
                    self.assertNotIn(f.rsplit("/", 1)[-1], body)

    def test_same_record_unarchived_is_still_used(self):
        # 대조군: 보관 표시가 없으면 같은 임시 예시가 face-05 에서 보인다
        root, n = copy_root("empty")
        with Server(root, placeholders_path=write_list({"P-03": n["tuning.2.P-03.FLUX3K.v1"]})) as srv:
            c = srv.signed_in_client()
            st, d = c.json("/api/sim/faces/face-05")
            t = {x["treatment"]: x for x in d["treatments"]}["lip_filler"]
            self.assertEqual((t["state"], t["placeholder"]), ("available", True))


# ---------------- 러너: 훑기와 batch 의 건너뛰기 ----------------
class SweepSkipTest(unittest.TestCase):
    def setUp(self):
        self.env = Env([lora_cell("P-03", checkpoint=CK_A, strength=0.8)])

    def tearDown(self):
        self.env.close()

    def tune(self, sweep):
        with mock.patch.object(worker, "WorkerClient", FakeClient):
            return runner.run_tune(["P-03.WLORA"], lora_sweep=sweep, **self.env.kwargs())

    def test_archived_same_setting_runs_again_current_one_is_skipped(self):
        first = self.tune([(CK_A, 0.6)])
        self.assertEqual(first["ran"], 1)
        old_id = first["records"][0]
        mark_archived(self.env.root, {old_id}, "face-a@2026-11-24")
        # 같은 셀 버전, 프롬프트, 체크포인트, 강도의 보관 기록뿐 -> 다시 돈다
        second = self.tune([(CK_A, 0.6)])
        self.assertEqual((second["ran"], second["ok"]), (1, 1))
        self.assertEqual([x for x in second["skipped"] if x["reason"] == "done"], [])
        # 이제 현재 기록이 있다 -> 예전처럼 건너뛴다
        third = self.tune([(CK_A, 0.6)])
        self.assertEqual(third["ran"], 0)
        self.assertEqual(len([x for x in third["skipped"] if x["reason"] == "done"]), 1)
        recs = self.env.records()
        self.assertEqual(len(recs), 2)
        self.assertEqual(recs[0]["id"], old_id)
        self.assertEqual(recs[0]["archived_face"], "face-a@2026-11-24")
        self.assertNotIn("archived_face", recs[1])


class BatchSkipTest(unittest.TestCase):
    def setUp(self):
        self.env = Env([lora_cell("P-03", checkpoint=CK_A, strength=0.8, frozen=True)])

    def tearDown(self):
        self.env.close()

    def test_archived_final_does_not_block_a_new_final(self):
        s1 = self.env.run(runner.run_batch)
        self.assertEqual(s1["ran"], 2)
        old = next(r for r in self.env.records() if r["face_id"] == "face-a")
        mark_archived(self.env.root, {old["id"]}, "face-a@2026-11-24")
        s2 = self.env.run(runner.run_batch)
        # face-a 는 보관 기록뿐 -> 새 최종 기록, face-b 는 현재 기록이 있어서 건너뛴다
        self.assertEqual((s2["ran"], s2["ok"]), (1, 1))
        self.assertEqual([(x["face_id"], x["reason"]) for x in s2["skipped"] if x["reason"] == "done"],
                         [("face-b", "done")])
        recs = self.env.records()
        self.assertEqual(len(recs), 3)
        a = [r for r in recs if r["face_id"] == "face-a"]
        self.assertEqual(len(a), 2)
        new = next(r for r in a if manifest.is_current(r))
        self.assertNotEqual(new["id"], old["id"])
        # 보관 기록과 그 파일은 그대로 남는다 (이야기 24)
        kept = manifest.get(manifest.load(self.env.root), old["id"])
        self.assertEqual(kept, dict(old, archived_face="face-a@2026-11-24"))
        for p in manifest.all_file_paths(kept, self.env.root):
            self.assertTrue(p.is_file(), p)
        # 한 번 더 돌리면 모두 건너뛴다
        self.assertEqual(self.env.run(runner.run_batch)["ran"], 0)


# ---------------- freeze 명령의 조정 기록 보여 주기 ----------------
class FreezeDisplayTest(unittest.TestCase):
    def test_freeze_lists_current_tuning_records_only(self):
        root, n = copy_root("full")
        archived = n["tuning.6.P-06.FLUX2K4.v1"]
        mark_archived(root, {archived})
        cfg = root / "config"
        before = (cfg / "cells.json").read_bytes()
        out, err = io.StringIO(), io.StringIO()
        rc = commands.main(["freeze", "P-06.FLUX2K4", "--data-root", str(root), "--config-dir", str(cfg)],
                           out=out, err=err, stdin=io.StringIO("no\n"))
        text = out.getvalue()
        self.assertEqual(rc, commands.DONE_WITH_PROBLEMS, err.getvalue())
        self.assertIn("tuning record %s" % n["tuning.5.P-06.FLUX2K4.v1"], text)
        self.assertNotIn(archived, text)
        self.assertEqual((cfg / "cells.json").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

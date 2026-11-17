"""가상(FICTIONAL) 데이터 루트 만들기: 백엔드 테스트와 화면 스크린샷용.

명령: cd sim && ../.venv/bin/python -m simulator.fixture DIR --scenario full|empty

여기서 만드는 얼굴은 모두 도형으로 그린 가상 그림이다. 실제 사람도, 샘플 얼굴도 아니다.
이미지마다 "FICTIONAL" 글자를 그리고, 등록부와 기록에도 가상이라고 적는다.
진짜 sim/*.json 파일에는 절대 쓰지 않는다. 모든 것을 DIR 안에 만든다:

    DIR/FICTIONAL.txt              가상 데이터라는 안내
    DIR/config/                    설정 사본 (visible_changes, methods, simulator_config 는 진짜 파일 사본,
                                   cells.json 은 이 시나리오의 셀만, 모두 고정됨)
    DIR/face_registry.json         가상 등록부 (승인된 얼굴: 가짜 아닌 실제 파일 해시 + 주인 확인 true,
                                   특징은 모두 확인됨)
    DIR/faces/<face id>.png        가상 얼굴 그림 (등록부 해시의 원본)
    DIR/face_inputs/<face id>/     T4 face_input.make_face_input 이 쓴 얼굴 입력 (가짜 검출기)
    DIR/illustrations|originals|overlays/<id>.png   T5 labels.add_label 로 라벨을 붙인 파일
    DIR/manifest.json              예시 그림 기록 (manifest.make_record 모양)
    DIR/ratings.json               평가 파일 (full 만. empty 에는 없다)

시나리오 "full" (얼굴 face-01 기준):
- lip_filler (P-03): 선택된 셀 P-03.B2 (face-01..04 yes, face-05 no -> 4/5 통과) -> face-01 은 available.
  face-05 의 no 그림이 통과한 셀 안에 있다.
- double_eyelid (P-01): 선택된 셀 P-01.QWEN21 (face-01 no, face-02..05 yes -> 4/5 통과)
  -> face-01 은 맞지만 yes 그림이 없어 no_example.
- rhinoplasty (P-06): face-01 은 콧대가 high 라 does_not_fit. P-06.FLUX3K 와 P-06.B2 가 모두 4/4 통과,
  FLUX3K 가 더 빨라 선택된다.
- contouring (P-07): P-07.B2 버전 2 가 2/5 로 실패 (버전 1 기록은 옛 버전) -> 목록에 없다.
- ultherapy_thermage (P-08): 셀이 없다 -> 목록에 없다.
- P-03.A: face-01 yes, face-02 not_sure, face-03 실패(drift), face-04 yes, face-05 평가 전 -> incomplete.
- 연습 얼굴 face-practice: 연습 기록 3개 (ok 2개, 실패 1개). 평가, 요약, 시뮬레이터 탭에는 나오지 않는다.
시나리오 "empty": 같은 얼굴, 셀, 기록이지만 평가 파일이 없다 -> 통과한 셀이 없다.
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from simulator import cells as cells_mod
from simulator import config, face_input, labels, manifest, paths, ratings, regions, registry

FICTIONAL = "FICTIONAL fixture data: drawn shapes, not a real face, not a sample face"
SCENARIOS = ("full", "empty")
FROZEN_AT = "2026-11-17"
SIZE = 1024

# 가상 얼굴의 위치 (1024 x 1024 기준). 그림과 랜드마크가 같은 값을 쓴다.
CX, CY, RX, RY = 512.0, 520.0, 212.0, 300.0
EYE_Y = 450.0
EYES = ((420.0, 1), (604.0, -1))      # (눈 중심 x, 바깥쪽 방향)
LIPS = (512.0, 690.0, 70.0, 24.0)
NOSE = (512.0, 520.0, 26.0, 80.0)


# ---------------- 가상 랜드마크와 그림 ----------------

def _ellipse_points(indices, cx, cy, rx, ry, start=0.0):
    """인덱스들을 타원 위에 차례로 놓는다 -> {인덱스: (x, y)}."""
    n = len(indices)
    out = {}
    for i, idx in enumerate(indices):
        a = start + 2 * np.pi * i / n
        out[idx] = (cx + rx * np.cos(a), cy + ry * np.sin(a))
    return out


def fixture_landmarks(visible_changes):
    """가상 랜드마크 478 x 2. 쓰지 않는 점은 얼굴 가운데에 모은다.

    P-01, P-03, P-06, P-07 부위가 면적 범위 안에 들어오게 놓는다 (P-08 은 신경 쓰지 않는다).
    코끝(1번)은 234/454 가운데에 둔다 (정면 검사 통과).
    """
    lm = np.tile([CX, CY], (config.LANDMARK_COUNT, 1)).astype(np.float64)
    # 얼굴 윤곽: 10 번(이마 위)에서 시작해 시계 방향 (화면 기준 y 는 아래로)
    for idx, p in _ellipse_points(regions.FACE_OVAL, CX, CY, RX, RY, start=-np.pi / 2).items():
        lm[idx] = p
    lm[234], lm[454] = (CX - RX, CY), (CX + RX, CY)
    # 눈꺼풀 + 눈썹: 윗눈꺼풀 9 점 (바깥 -> 안쪽), 눈썹 5 점 (안쪽 -> 바깥)
    for part, (ex, side) in zip(visible_changes["P-01"]["region"]["parts"], EYES):
        lid, brow = part[:9], part[9:]
        for i, idx in enumerate(lid):
            t = i / (len(lid) - 1)
            lm[idx] = (ex - side * 50 + side * 100 * t, EYE_Y - 14 * np.sin(np.pi * t))
        for i, idx in enumerate(brow):
            t = i / (len(brow) - 1)
            lm[idx] = (ex + side * 50 - side * 100 * t, EYE_Y - 52 - 8 * np.sin(np.pi * t))
    # 입술, 콧대
    for idx, p in _ellipse_points(visible_changes["P-03"]["region"]["parts"][0], *LIPS).items():
        lm[idx] = p
    for idx, p in _ellipse_points(visible_changes["P-06"]["region"]["indices"], *NOSE).items():
        lm[idx] = p
    lm[1] = (CX, NOSE[1] + NOSE[3] + 10)
    return lm


def fixture_face_image(n):
    """가상 얼굴 그림 (도형만). n 마다 색이 조금 다르다. 'FICTIONAL' 글자를 그린다."""
    img = np.full((SIZE, SIZE, 3), (226, 228, 234), np.uint8)
    skin = (205 - 9 * (n % 5), 170 - 6 * (n % 4), 150 + 7 * (n % 3))
    cv2.ellipse(img, (int(CX), int(CY)), (int(RX), int(RY)), 0, 0, 360, skin, -1, cv2.LINE_AA)
    for ex, _ in EYES:
        cv2.ellipse(img, (int(ex), int(EYE_Y + 8)), (40, 14), 0, 0, 360, (250, 250, 250), -1, cv2.LINE_AA)
        cv2.circle(img, (int(ex), int(EYE_Y + 8)), 10, (60, 50, 45), -1, cv2.LINE_AA)
        cv2.ellipse(img, (int(ex), int(EYE_Y - 52)), (52, 10), 0, 200, 340, (90, 70, 60), 6, cv2.LINE_AA)
    cv2.line(img, (int(CX), int(NOSE[1] - 50)), (int(CX - 10), int(NOSE[1] + 80)), (150, 115, 100), 4, cv2.LINE_AA)
    cv2.ellipse(img, (int(LIPS[0]), int(LIPS[1])), (int(LIPS[2]), int(LIPS[3] * 0.6)), 0, 0, 360,
                (180, 95, 100), -1, cv2.LINE_AA)
    cv2.putText(img, "FICTIONAL", (30, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (120, 30, 30), 4, cv2.LINE_AA)
    cv2.putText(img, "drawn test shape %d - not a real face" % n, (30, 990), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                (120, 30, 30), 2, cv2.LINE_AA)
    return img


def fixture_illustration(image, region_mask, n=0):
    """가상 '예시 그림': 부위 안만 색을 바꾼다 (부위 밖은 그대로)."""
    out = image.copy()
    tint = np.array([(200, 60, 80), (60, 120, 200), (220, 160, 40)][n % 3], np.float32)
    px = out[region_mask].astype(np.float32)
    out[region_mask] = np.clip(px * 0.6 + tint * 0.4, 0, 255).astype(np.uint8)
    return out


# ---------------- 설정, 등록부 ----------------

def write_config(config_dir, cell_specs):
    """설정 폴더를 만든다. visible_changes / methods / simulator_config 는 진짜 파일의 사본이다.

    cell_specs: [(셀 id, 버전 수), ...]. 셀 항목은 진짜 cells.json 의 첫 항목에서 프롬프트를 가져오고,
    버전마다 모두 고정한다 (버전 2 이상은 프롬프트 끝에 ' (FICTIONAL vN)' 을 붙인다).
    -> config_dir (Path)
    """
    config_dir = Path(config_dir)
    config_dir.mkdir(parents=True, exist_ok=True)
    for name in ("visible_changes", "methods", "settings"):
        shutil.copy(config.config_path(name), config_dir / config.CONFIG_FILES[name])
    real = {c["cell"]: c for c in reversed(cells_mod.load_cells())}   # 셀마다 첫 항목
    out = []
    for cell_id, n_versions in cell_specs:
        base = real[cell_id]
        for v in range(1, n_versions + 1):
            prompt = base["edit_prompt"]
            if prompt is not None and v > 1:
                prompt = "%s (FICTIONAL v%d)" % (prompt, v)
            out.append({"cell": cell_id, "visible_change": base["visible_change"], "method": base["method"],
                        "version": v, "edit_prompt": prompt, "prompt_source": "FICTIONAL fixture",
                        "frozen": True, "frozen_at": FROZEN_AT})
    cells_mod.save_doc({"_note": FICTIONAL, "cells": out}, config_dir / config.CONFIG_FILES["cells"])
    return config_dir


def fictional_face(face_id, n, traits, role="rated", status="approved"):
    """가상 등록부 항목. traits: {특징: 값} (모두 확인됨). 해시는 그림을 쓴 뒤 채운다."""
    approved = status == "approved"
    return {"id": face_id, "file": face_id + ".png", "role": role, "source": FICTIONAL,
            "generated_on": None, "face_prompt": FICTIONAL, "follow_ups": [], "image_sha256": None,
            "owner_checks": {"adult_looking": True if approved else None,
                             "not_real_person": True if approved else None},
            "status": status, "note": "FICTIONAL fixture face #%d" % n,
            "traits": {t: {"value": v, "confirmed": True} for t, v in traits.items()}}


def write_faces(root, faces, settings, visible_changes, registry_path=None):
    """가상 얼굴 그림을 쓰고, 해시를 등록부에 넣어 저장하고, 얼굴 입력을 만든다 (진짜 T4 코드).

    faces: fictional_face 항목 목록. -> 검사된 등록부 dict ({"faces_folder", "faces": {id: entry}})
    """
    root = Path(root)
    folder = paths.faces_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    for i, f in enumerate(faces):
        p = folder / f["file"]
        Image.fromarray(fixture_face_image(i + 1)).save(p, format="PNG", compress_level=1)
        f["image_sha256"] = registry.sha256_of_file(p)
    doc = {"_note": FICTIONAL, "faces_folder": str(folder), "faces": faces}
    rp = Path(registry_path) if registry_path is not None else root / registry.REGISTRY_FILE
    registry.save_registry(doc, rp)
    reg = registry.validate_registry(doc)
    lm = fixture_landmarks(visible_changes)

    # 가짜 검출기: 언제나 같은 가상 랜드마크 한 벌 (모델을 읽지 않는다)
    def detector(_img):
        return [lm]

    for f in faces:
        if f["status"] != "approved":
            continue
        res = face_input.make_face_input(folder / f["file"], reg, detector, settings, root=root,
                                         visible_changes=visible_changes)
        if res["status"] != face_input.OK:
            raise RuntimeError("fixture face input failed for %s: %s" % (f["id"], res["reason"]))
    return reg


# ---------------- 기록과 파일 ----------------

def fixture_id(*parts):
    """결정적인 16 자리 16진수 id (방법, 버전, 시드 글자가 보이지 않는다)."""
    return hashlib.sha256(("fixture|" + "|".join(str(p) for p in parts)).encode("utf-8")).hexdigest()[:16]


def _write_png(img, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(img).save(path, format="PNG", compress_level=1)


class RecordMaker:
    """기록을 만들고 라벨 붙은 파일 3개를 쓴다 (러너와 같은 이름 규칙: <폴더>/<id>.png)."""

    def __init__(self, root, visible_changes, strings=None):
        self.root = Path(root)
        self.vcs = visible_changes
        self.strings = strings if strings is not None else config.load_strings()
        self.font = labels.load_font()
        self.doc = manifest.empty_doc()
        self._cache = {}

    def _labelled(self, face_id, vc_id, n, rid):
        """(라벨 붙은 예시 그림, 라벨 붙은 원본, 라벨 붙은 윤곽선).

        원본과 윤곽선은 얼굴 x 변화마다 한 번만 만든다. 예시 그림은 기록마다 조금씩 다르다
        (id 로 정한 작은 점을 부위 안에 찍는다) -> 파일 내용으로도 기록을 구별할 수 있다.
        """
        key = (face_id, vc_id)
        if key not in self._cache:
            fi = face_input.load_face_input(face_id, self.root)
            img, lm = fi["image"], fi["landmarks"]
            region = self.vcs[vc_id]["region"]
            mask = regions.region_mask(region, lm, img.shape[:2])
            self._cache[key] = (img, mask,
                                labels.add_label(img, "original", self.strings, font=self.font)[0],
                                labels.add_label(regions.draw_outline(img, region, lm), "overlay",
                                                 self.strings, font=self.font)[0])
        img, mask, orig, over = self._cache[key]
        ill = fixture_illustration(img, mask, n)
        ys, xs = np.nonzero(mask)
        k = int(rid[:6], 16) % len(ys)
        ill[ys[k], xs[k]] = (int(rid[6:8], 16), int(rid[8:10], 16), int(rid[10:12], 16))
        return labels.add_label(ill, "result", self.strings, font=self.font)[0], orig, over

    def add(self, face_id, cell, kind="rated", status=manifest.OK, reason=None, gen_seconds=10.0,
            with_files=True, n=0):
        """기록 하나. cell: 셀 항목 (cells.json 모양). 실패 기록에는 파일이 없다. -> 기록 dict."""
        rid = fixture_id(face_id, cell["cell"], cell["version"], kind)
        files = None
        if status == manifest.OK and with_files:
            ill, orig, over = self._labelled(face_id, cell["visible_change"], n, rid)
            files = {}
            for kind_name, img, folder in (("illustration", ill, paths.illustrations_dir(self.root)),
                                           ("original", orig, paths.originals_dir(self.root)),
                                           ("overlay", over, paths.overlays_dir(self.root))):
                p = folder / (rid + ".png")
                _write_png(img, p)
                files[kind_name] = manifest.relative(p, self.root)
        rec = manifest.make_record(
            self.doc, face_id=face_id, visible_change=cell["visible_change"], method=cell["method"],
            cell=cell["cell"], cell_version=cell["version"], edit_prompt=cell["edit_prompt"],
            seed=None if cell["method"] == "A" else 2101, kind=kind, status=status, reason=reason,
            detail=None if status == manifest.OK else "fixture",
            message=None if status == manifest.OK else "FICTIONAL fixture failure",
            attempts=1 if status == manifest.OK else 2,
            change_inside_mean=12.0 if status == manifest.OK else None,
            drift_outside_mean=0.0 if status == manifest.OK else None,
            gen_seconds=gen_seconds, files=files, notes={"fixture": FICTIONAL}, record_id=rid)
        manifest.put(self.doc, rec)
        return rec

    def save(self):
        return manifest.save(self.doc, self.root)


def write_ratings(root, answers, shuffle_seed, path=None):
    """평가 파일을 쓴다. answers: {예시 그림 id: (답, 메모)}. -> 경로."""
    doc = ratings.empty_doc(shuffle_seed)
    for rid, (answer, note) in answers.items():
        doc["entries"][rid] = {"answer": answer, "note": note, "changed_at": FROZEN_AT + "T00:00:00+00:00",
                               "changes": 1}
    ratings.validate_doc(doc)
    p = Path(path) if path is not None else paths.ratings_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return p


# ---------------- 시나리오 ----------------

RATED = ["face-01", "face-02", "face-03", "face-04", "face-05"]
PRACTICE = "face-practice"
FULL_CELLS = [("P-03.B2", 1), ("P-03.A", 1), ("P-01.QWEN21", 1), ("P-06.FLUX3K", 1), ("P-06.B2", 1),
              ("P-07.B2", 2)]
# 얼굴마다 특징 (모두 확인됨). face-01 만 콧대가 high (rhinoplasty does_not_fit).
TRAITS_01 = {"eyelid": "monolid", "nose_bridge": "high", "jaw": "wide", "skin": "smooth", "lips": "thin"}
TRAITS_OTHER = {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "smooth", "lips": "thin"}
# 셀 버전 -> 얼굴마다 (상태, 답). 답 None = 평가 전.
PLAN = {
    ("P-03.B2", 1): {"face-01": "yes", "face-02": "yes", "face-03": "yes", "face-04": "yes", "face-05": "no"},
    ("P-03.A", 1): {"face-01": "yes", "face-02": "not_sure", "face-03": "FAILED", "face-04": "yes",
                    "face-05": None},
    ("P-01.QWEN21", 1): {"face-01": "no", "face-02": "yes", "face-03": "yes", "face-04": "yes", "face-05": "yes"},
    ("P-06.FLUX3K", 1): {"face-02": "yes", "face-03": "yes", "face-04": "yes", "face-05": "yes"},
    ("P-06.B2", 1): {"face-02": "yes", "face-03": "yes", "face-04": "yes", "face-05": "yes"},
    ("P-07.B2", 1): {f: None for f in RATED},
    ("P-07.B2", 2): {"face-01": "yes", "face-02": "yes", "face-03": "no", "face-04": "no", "face-05": "no"},
}
GEN_SECONDS = {"P-03.B2": 30.0, "P-03.A": 0.5, "P-01.QWEN21": 50.0, "P-06.FLUX3K": 20.0, "P-06.B2": 40.0,
               "P-07.B2": 30.0}
PRACTICE_PLAN = [("P-03.B2", manifest.OK, None), ("P-01.QWEN21", manifest.OK, None),
                 ("P-06.B2", manifest.FAILED, "drift")]


def build(root, scenario="full"):
    """가상 데이터 루트를 만든다. root 는 비어 있거나 없는 폴더여야 한다.

    -> {"root", "config_dir", "registry_path", "ratings_path", "scenario", "records": {이름: id},
        "faces": [평가용 얼굴 id], "practice_face"}
    records 의 이름: "<셀>.v<버전>.<얼굴>" (평가용), "practice.<셀>" (연습).
    """
    if scenario not in SCENARIOS:
        raise ValueError("scenario must be one of %s" % (SCENARIOS,))
    root = Path(root)
    if root.exists() and any(root.iterdir()):
        raise ValueError("fixture folder must be empty: %s" % root)
    root.mkdir(parents=True, exist_ok=True)
    (root / "FICTIONAL.txt").write_text(FICTIONAL + "\n", encoding="utf-8")
    paths.ensure_data_dirs(root)

    config_dir = write_config(root / "config", FULL_CELLS)
    vcs = config.load_visible_changes(config.config_path("visible_changes", config_dir))
    settings = config.load_settings(config.config_path("settings", config_dir))
    faces = [fictional_face(fid, i + 1, TRAITS_01 if fid == "face-01" else TRAITS_OTHER)
             for i, fid in enumerate(RATED)]
    faces.append(fictional_face(PRACTICE, 99, TRAITS_OTHER, role="practice"))
    registry_path = root / registry.REGISTRY_FILE
    write_faces(root, faces, settings, vcs, registry_path)

    all_cells = cells_mod.load_cells(config.config_path("cells", config_dir))
    maker = RecordMaker(root, vcs)
    names, answers = {}, {}
    for (cell_id, version), plan in PLAN.items():
        cell = cells_mod.find_version(all_cells, cell_id, version)
        for i, (fid, answer) in enumerate(plan.items()):
            if answer == "FAILED":
                rec = maker.add(fid, cell, status=manifest.FAILED, reason="drift",
                                gen_seconds=GEN_SECONDS[cell_id])
            else:
                rec = maker.add(fid, cell, gen_seconds=GEN_SECONDS[cell_id], n=i)
                if answer is not None:
                    answers[rec["id"]] = (answer, "FICTIONAL note" if answer != "yes" else "")
            names["%s.v%d.%s" % (cell_id, version, fid)] = rec["id"]
    for cell_id, status, reason in PRACTICE_PLAN:
        cell = cells_mod.current(all_cells, cell_id)
        rec = maker.add(PRACTICE, cell, kind="practice", status=status, reason=reason,
                        gen_seconds=GEN_SECONDS[cell_id])
        names["practice.%s" % cell_id] = rec["id"]
    maker.save()

    rp = paths.ratings_path(root)
    if scenario == "full":
        write_ratings(root, answers, settings["shuffle_seed"], rp)
    return {"root": str(root), "config_dir": str(config_dir), "registry_path": str(registry_path),
            "ratings_path": str(rp), "scenario": scenario, "records": names, "faces": list(RATED),
            "practice_face": PRACTICE}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build a FICTIONAL data root for backend tests and screenshots.")
    ap.add_argument("dir", help="empty or new folder (never sim/data)")
    ap.add_argument("--scenario", choices=SCENARIOS, default="full")
    args = ap.parse_args(argv)
    target = Path(args.dir).resolve()
    if target == paths.DEFAULT_DATA_ROOT.resolve():
        ap.error("refusing to write fixture data into the real data root sim/data")
    info = build(target, args.scenario)
    print(json.dumps({k: v for k, v in info.items() if k != "records"}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

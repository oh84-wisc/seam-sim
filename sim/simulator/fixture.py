"""가상(FICTIONAL) 데이터 루트 만들기: 백엔드 테스트와 화면 스크린샷용.

명령: cd sim && ../.venv/bin/python -m simulator.fixture DIR --scenario full|empty

여기서 만드는 얼굴은 모두 도형으로 그린 가상 그림이다. 실제 사람도, 샘플 얼굴도 아니다.
이미지마다 "FICTIONAL" 글자를 그리고, 등록부와 기록에도 가상이라고 적는다.
진짜 sim/*.json 파일에는 절대 쓰지 않는다. 모든 것을 DIR 안에 만든다:

    DIR/FICTIONAL.txt              가상 데이터라는 안내
    DIR/config/                    설정 사본 (visible_changes, methods, simulator_config 는 진짜 파일 사본,
                                   cells.json 은 이 시나리오의 셀만, 정면 + 측면 프롬프트. 두 셀만 고정 전)
    DIR/face_registry.json         가상 등록부 (승인된 얼굴: 가짜 아닌 실제 파일 해시 + 주인 확인 true,
                                   특징은 모두 확인됨)
    DIR/faces/<face id>.png        가상 얼굴 그림, 정면 장면 (등록부 해시의 원본)
    DIR/faces/<face id>-90.png     가상 옆얼굴 그림, 측면 장면 (코가 오른쪽 가장자리를 향함. 등록부 해시의 원본)
    DIR/face_inputs/<face id>/front/    face_input.make_face_input 이 쓴 정면 얼굴 입력 (가짜 검출기)
    DIR/face_inputs/<face id>/profile/  같은 방법으로 쓴 측면 얼굴 입력 (가상 측면 랜드마크)
    DIR/illustrations|originals|overlays/<view>/<id>.png   labels.add_label 로 라벨을 붙인 파일 (장면마다, 러너와 같은 자리)
    DIR/manifest.json              예시 그림 기록 (형식 2, manifest.make_record(views=...) 모양, 최종 + 조정)
    DIR/ratings.json               평가 파일 (형식 2, 라운드마다. full 만. empty 에는 없다)

얼굴: face-02, face-05 (조정 얼굴, 다섯 시술 모두 맞음), face-06. 모두 정면 + 측면, 승인됨, 특징 확인됨.
- face-02 는 턱이 narrow -> contouring 은 does_not_fit (fit.reason.jaw.narrow).
- face-06 은 측면 입술 부위가 면적 범위보다 작다 -> 입술 시술(P-03)의 시도한 얼굴이 아니다.

시나리오 "full" (최종 라운드, 모두 고정된 현재 버전):
- lip_filler (P-03): P-03.FLUX3K 2/2 통과 (face-02, face-05 yes) -> 선택. face-06 은 시도한 얼굴이 아니라서
  2/2 에 들어가지 않는다 -> face-06 은 no_example (fit.reason.no_example), 그림 경로는 404.
  face-06 의 P-03 최종 기록 (FLUX3K 답 no, A 평가 전) 은 일부러 남긴다: 시도한 얼굴이 아닌 얼굴의 기록은
  요약에서 절대 세지 않는다는 것 (summary.py), 그리고 그 기록이 있어도 그림이 안 보인다는 것을 확인하려고.
  P-03.A: face-02 yes, face-05 실패(측면 드리프트) -> 통과 못 함.
- double_eyelid (P-01): P-01.QWEN21 3/3 통과 -> 선택. P-01.FLUX3K 는 face-06 not_sure -> 통과 못 함.
- rhinoplasty (P-06): P-06.FLUX3K 와 P-06.QWEN21 모두 3/3, FLUX3K 가 더 빨라 선택.
- contouring (P-07): P-07.QWEN21 버전 2 가 2/2 통과 (버전 1 기록은 옛 버전, no). face-02 는 does_not_fit.
- ultherapy_thermage (P-08): 셀이 없다 -> 목록에 없다 (통과하지 못한 시술).
- 고정되지 않은 셀 P-06.FLUX2K4, P-01.FLUX2K4 는 조정 기록만 있다 (요약에는 나오지 않는다).
조정 라운드 (조정 얼굴 face-05, TUNING_PLAN 순서):
  1 P-03.FLUX3K v1 옛 프롬프트 -> no + 메모, 2 P-03.FLUX3K v1 -> yes + 메모,
  3 P-07.QWEN21 v1 (옛 버전) -> no + 메모, 4 P-07.QWEN21 v2 -> yes + 메모,
  5 P-06.FLUX2K4 실패(측면 드리프트), 6 P-06.FLUX2K4 -> not_sure + 메모, 7 P-01.FLUX2K4 -> 평가 전.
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


# ---------------- 가상 측면 (profile) ----------------
# 가상 옆얼굴: 사람이 자기 왼쪽으로 고개를 돌려 코가 그림 오른쪽 가장자리를 향한다 (사람의 오른쪽 면이 보인다).
# 귀 쪽 선(234, 454)은 x = PX0, 얼굴 앞쪽은 PX0 + DEPTH, 코끝(1)이 가장 오른쪽 (PX0 + DEPTH + NOSE_OUT).
PX0, DEPTH, NOSE_OUT = 330.0, 250.0, 95.0
P_NOSE = (PX0 + DEPTH + 22.0, 520.0, 20.0, 70.0)    # 콧대 hull 점들의 타원 (중심 x, y, 반폭, 반높이)
P_LIPS = (PX0 + DEPTH + 8.0, 690.0, 28.0, 26.0)     # 입술 점들의 타원 (얼굴 앞선에서 조금 나옴)
P_EYE_X = PX0 + DEPTH - 60.0                        # 보이는 눈(사람의 오른눈)의 가운데 x
PROFILE_MARK = (7, 77, 7)                           # 측면 그림 왼쪽 위 8 x 8 표시 (가짜 검출기가 장면을 알아본다)


def fixture_profile_landmarks(visible_changes, lips_scale=1.0):
    """가상 측면 랜드마크 478 x 2 (FICTIONAL, 실제 얼굴 아님). tests 를 import 하지 않는 fixture 자체 도구.

    lips_scale: 측면 입술 타원 크기 배율 (기본 1.0). 0.3 이면 측면 P-03 부위가 면적 범위보다 작아진다
    (region_out_of_bounds) -> 그 얼굴은 입술 시술의 '시도한 얼굴'에서 빠진다 (full 시나리오의 face-06).

    정면 가상 랜드마크(fixture_landmarks)를 세로축으로 90도 돌린 모양: 얼굴 윤곽은 깊이 z 로 옮기고
    (z = DEPTH x sqrt(1 - (dx / RX)^2), 귀 쪽 234/454 는 z = 0), 콧대, 입술, 보이는 눈은 정해진 자리에 둔다.
    코끝(1)이 가장 오른쪽이고 234/454 가 가장 왼쪽이라 측면 검사 값 offset / span 은 1.0 (최대) 이다.
    P-01, P-03, P-06, P-07 측면 부위가 넓힌 뒤에도 측면 면적 범위 안에 들어오게 놓는다 (P-08 은 신경 쓰지 않는다).
    """
    front = fixture_landmarks(visible_changes)
    dx = front[:, 0] - CX
    z = DEPTH * np.sqrt(np.clip(1.0 - (dx / RX) ** 2, 0.0, 1.0))
    lm = np.stack([PX0 + z, front[:, 1]], axis=1)
    lm[234], lm[454] = (PX0, CY), (PX0, CY)
    # 보이는 눈 (P-01 앞면 첫 부분 = 사람의 오른눈): 정면 모양을 가로로 반만큼 줄여 옆에서 본 듯이
    parts = visible_changes["P-01"]["region"]["parts"]
    right_eye = parts[0]
    for idx in right_eye:
        lm[idx] = (P_EYE_X + (front[idx][0] - EYES[0][0]) * 0.5, front[idx][1])
    # 반대쪽 눈은 숨은 쪽이라 보이는 눈의 같은 순서 점과 같은 자리에 겹쳐 둔다
    for other in parts[1:]:
        for i, idx in enumerate(other):
            lm[idx] = lm[right_eye[min(i, len(right_eye) - 1)]]
    # 입술, 콧대: 옆에서 본 작은 타원 위 (측면 부위 profile_region 의 점들을 타원 한 바퀴에 놓는다)
    lips = (P_LIPS[0], P_LIPS[1], P_LIPS[2] * lips_scale, P_LIPS[3] * lips_scale)
    for idx, p in _ellipse_points(visible_changes["P-03"]["profile_region"]["parts"][0], *lips).items():
        lm[idx] = p
    for idx, p in _ellipse_points(visible_changes["P-06"]["profile_region"]["indices"], *P_NOSE).items():
        lm[idx] = p
    lm[1] = (PX0 + DEPTH + NOSE_OUT, NOSE[1] + NOSE[3] + 10)
    return lm


def fixture_profile_image(n):
    """가상 옆얼굴 그림 (도형만, FICTIONAL). 측면 랜드마크와 같은 자리에 머리, 눈, 코, 입술을 그린다.

    왼쪽 위 8 x 8 픽셀에 PROFILE_MARK 색을 칠한다 (fixture_detector 가 측면 그림을 알아보는 표시).
    """
    img = np.full((SIZE, SIZE, 3), (226, 228, 234), np.uint8)
    skin = (205 - 9 * (n % 5), 170 - 6 * (n % 4), 150 + 7 * (n % 3))
    # 머리 뒤쪽 (귀 뒤) + 얼굴 (돌린 얼굴 윤곽은 귀 쪽 꼭짓점에서 이마 끝과 턱 끝으로 가는 두 선)
    cv2.ellipse(img, (int(PX0), int(CY)), (190, int(RY)), 0, 0, 360, skin, -1, cv2.LINE_AA)
    face = np.array([[PX0 + DEPTH, CY - RY], [PX0 - 40, CY], [PX0 + DEPTH, CY + RY]], np.int32)
    cv2.fillPoly(img, [face], skin, cv2.LINE_AA)
    nose = np.array([[PX0 + DEPTH - 10, 440], [PX0 + DEPTH + NOSE_OUT, NOSE[1] + NOSE[3] + 10],
                     [PX0 + DEPTH - 10, 620]], np.int32)
    cv2.fillPoly(img, [nose], skin, cv2.LINE_AA)
    cv2.ellipse(img, (int(P_EYE_X), int(EYE_Y + 8)), (20, 12), 0, 0, 360, (250, 250, 250), -1, cv2.LINE_AA)
    cv2.circle(img, (int(P_EYE_X + 8), int(EYE_Y + 8)), 7, (60, 50, 45), -1, cv2.LINE_AA)
    cv2.ellipse(img, (int(P_EYE_X), int(EYE_Y - 52)), (28, 8), 0, 200, 340, (90, 70, 60), 6, cv2.LINE_AA)
    cv2.ellipse(img, (int(P_LIPS[0]), int(P_LIPS[1])), (int(P_LIPS[2] * 0.7), int(P_LIPS[3] * 0.6)), 0, 0, 360,
                (180, 95, 100), -1, cv2.LINE_AA)
    cv2.circle(img, (int(PX0 - 10), int(CY)), 30, (190, 150, 135), 4, cv2.LINE_AA)      # 귀
    cv2.putText(img, "FICTIONAL", (30, 70), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (120, 30, 30), 4, cv2.LINE_AA)
    cv2.putText(img, "drawn test shape %d, profile - not a real face" % n, (30, 990), cv2.FONT_HERSHEY_SIMPLEX,
                0.9, (120, 30, 30), 2, cv2.LINE_AA)
    img[:8, :8] = PROFILE_MARK
    return img


def is_fixture_profile_image(img):
    """정사각형 이미지가 fixture 측면 그림인지 (왼쪽 위 8 x 8 표시 색으로 본다)."""
    corner = np.asarray(img)[:8, :8].reshape(-1, 3)
    return bool(np.all(corner == np.array(PROFILE_MARK, np.uint8)))


def fixture_detector(visible_changes, profile_lips_scale=1.0):
    """가짜 검출기 (모델을 읽지 않는다): fixture 측면 그림이면 가상 측면 랜드마크, 아니면 가상 정면 랜드마크 한 벌.

    profile_lips_scale: 측면 입술 크기 배율 (fixture_profile_landmarks 의 lips_scale).
    """
    front = fixture_landmarks(visible_changes)
    profile = fixture_profile_landmarks(visible_changes, profile_lips_scale)

    def detect(img):
        return [(profile if is_fixture_profile_image(img) else front).copy()]
    return detect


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

    cell_specs: [(셀 id, 버전 수), ...] 또는 [(셀 id, 버전 수, 마지막 버전 고정 여부), ...].
    셀 항목은 진짜 cells.json 의 첫 항목에서 정면과 측면 프롬프트를 가져온다. 마지막 버전 고정 여부를
    주지 않으면 모든 버전을 고정한다 (버전 2 이상은 두 프롬프트 끝에 ' (FICTIONAL vN)' 을 붙인다).
    버린(dropped) 셀은 고정할 수 없으므로 여기서 쓰지 않는다 (dropped 는 언제나 false).
    -> config_dir (Path)
    """
    config_dir = Path(config_dir)
    config_dir.mkdir(parents=True, exist_ok=True)
    for name in ("visible_changes", "methods", "settings"):
        shutil.copy(config.config_path(name), config_dir / config.CONFIG_FILES[name])
    real = {c["cell"]: c for c in reversed(cells_mod.load_cells())}   # 셀마다 첫 항목
    out = []
    for spec in cell_specs:
        cell_id, n_versions = spec[0], spec[1]
        last_frozen = spec[2] if len(spec) > 2 else True
        base = real[cell_id]
        for v in range(1, n_versions + 1):
            prompts = {}
            for key in ("edit_prompt", "profile_edit_prompt"):
                prompt = base.get(key)
                if prompt is not None and v > 1:
                    prompt = "%s (FICTIONAL v%d)" % (prompt, v)
                prompts[key] = prompt
            frozen = last_frozen or v < n_versions
            out.append({"cell": cell_id, "visible_change": base["visible_change"], "method": base["method"],
                        "version": v, "edit_prompt": prompts["edit_prompt"],
                        "prompt_source": "FICTIONAL fixture",
                        "profile_edit_prompt": prompts["profile_edit_prompt"],
                        "profile_prompt_source": (None if prompts["profile_edit_prompt"] is None
                                                  else "FICTIONAL fixture"),
                        "dropped": False,
                        "frozen": frozen, "frozen_at": FROZEN_AT if frozen else None})
    cells_mod.save_doc({"_note": FICTIONAL, "cells": out}, config_dir / config.CONFIG_FILES["cells"])
    return config_dir


def fictional_face(face_id, n, traits, role="rated", status="approved"):
    """가상 등록부 항목 (두 장면: 정면 <id>.png, 측면 <id>-90.png). traits: {특징: 값} (모두 확인됨).

    해시는 그림을 쓴 뒤 write_faces 가 채운다.
    """
    approved = status == "approved"
    front = registry.view_file_name(face_id, registry.FRONT)
    views = {
        registry.FRONT: {"file": front, "image_sha256": None, "face_prompt": FICTIONAL, "follow_ups": [],
                         "generated_on": None},
        registry.PROFILE: {"file": registry.view_file_name(face_id, registry.PROFILE), "image_sha256": None,
                           "face_prompt": FICTIONAL, "follow_ups": [], "generated_on": None, "made_from": front},
    }
    return {"id": face_id, "role": role, "source": FICTIONAL, "views": views,
            "owner_checks": {"adult_looking": True if approved else None,
                             "not_real_person": True if approved else None},
            "status": status, "note": "FICTIONAL fixture face #%d" % n,
            "traits": {t: {"value": v, "confirmed": True} for t, v in traits.items()}}


def write_faces(root, faces, settings, visible_changes, registry_path=None, profile_lips_scale=None):
    """가상 얼굴 그림(정면, 측면)을 쓰고, 해시를 등록부에 넣어 저장하고, 장면마다 얼굴 입력을 만든다
    (진짜 face_input 코드, 가짜 검출기).

    faces: fictional_face 항목 목록. profile_lips_scale: {얼굴 id: 측면 입술 배율} (없으면 모두 1.0).
    -> 검사된 등록부 dict ({"faces_folder", "faces": {id: entry}})
    """
    root = Path(root)
    folder = paths.faces_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    # 얼굴마다 두 장면의 그림을 쓰고, 장면마다 해시를 등록부에 넣는다
    for i, f in enumerate(faces):
        for view, img in ((registry.FRONT, fixture_face_image(i + 1)), (registry.PROFILE, fixture_profile_image(i + 1))):
            v = f["views"][view]
            p = folder / v["file"]
            Image.fromarray(img).save(p, format="PNG", compress_level=1)
            v["image_sha256"] = registry.sha256_of_file(p)
    doc = {"_note": FICTIONAL, "faces_folder": str(folder), "faces": faces}
    rp = Path(registry_path) if registry_path is not None else root / registry.REGISTRY_FILE
    registry.save_registry(doc, rp)
    reg = registry.validate_registry(doc)
    scales = profile_lips_scale or {}

    for f in faces:
        if f["status"] != "approved":
            continue
        # 가짜 검출기: 측면 그림이면 가상 측면 랜드마크, 정면이면 가상 정면 랜드마크 (모델을 읽지 않는다)
        detector = fixture_detector(visible_changes, scales.get(f["id"], 1.0))
        # 장면마다 (정면, 측면) 얼굴 입력을 만든다: face_inputs/<face id>/<view>/
        for view in config.VIEWS:
            res = face_input.make_face_input(folder / registry.view_file(f, view), reg, detector, settings,
                                             root=root, visible_changes=visible_changes, view=view)
            if res["status"] != face_input.OK:
                raise RuntimeError("fixture %s face input failed for %s: %s" % (view, f["id"], res["reason"]))
    return reg


# ---------------- 기록과 파일 ----------------

def fixture_id(*parts):
    """결정적인 16 자리 16진수 id (방법, 버전, 시드 글자가 보이지 않는다)."""
    return hashlib.sha256(("fixture|" + "|".join(str(p) for p in parts)).encode("utf-8")).hexdigest()[:16]


def _write_png(img, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(img).save(path, format="PNG", compress_level=1)


def _file_path(file_kind, view, record_id, root):
    """러너와 같은 파일 자리: <데이터 루트>/<종류 폴더>/<장면>/<id>.png (runner.view_file_path 와 같은 규칙)."""
    folders = {"illustration": paths.illustrations_dir(root), "original": paths.originals_dir(root),
               "overlay": paths.overlays_dir(root)}
    return folders[file_kind] / view / (record_id + ".png")


class RecordMaker:
    """기록(형식 2, 두 장면)을 만들고 장면마다 라벨 붙은 파일 3개를 쓴다 (러너와 같은 자리, 같은 라벨)."""

    def __init__(self, root, visible_changes, strings=None, settings=None):
        self.root = Path(root)
        self.vcs = visible_changes
        self.strings = strings if strings is not None else config.load_strings()
        self.settings = settings if settings is not None else config.load_settings()
        self.font = labels.load_font()
        self.doc = manifest.empty_doc()
        self._cache = {}
        self._tuning_count = 0

    def _labelled(self, face_id, vc_id, view, n, rid):
        """장면 하나의 (라벨 붙은 예시 그림, 라벨 붙은 원본, 라벨 붙은 윤곽선).

        원본과 윤곽선은 얼굴 x 변화 x 장면마다 한 번만 만든다. 윤곽선은 러너처럼 regions.draw_shown_outline
        (측면도 넓히지 않은 부위). 예시 그림은 기록마다 조금씩 다르다
        (id 로 정한 작은 점을 부위 안에 찍는다) -> 파일 내용으로도 기록을 구별할 수 있다.
        """
        key = (face_id, vc_id, view)
        if key not in self._cache:
            fi = face_input.load_face_input(face_id, root=self.root, view=view)
            img, lm = fi["image"], fi["landmarks"]
            vc = self.vcs[vc_id]
            widen = self.settings["profile_widen_frac_of_W"] if view == manifest.PROFILE else None
            mask = regions.view_mask(vc, lm, img.shape[:2], view, widen)
            self._cache[key] = (img, mask,
                                labels.add_label(img, "original", self.strings, font=self.font)[0],
                                labels.add_label(regions.draw_shown_outline(img, vc, lm, view), "overlay",
                                                 self.strings, font=self.font)[0])
        img, mask, orig, over = self._cache[key]
        ill = fixture_illustration(img, mask, n)
        ys, xs = np.nonzero(mask)
        k = int(rid[:6], 16) % len(ys)
        ill[ys[k], xs[k]] = (int(rid[6:8], 16), int(rid[8:10], 16), int(rid[10:12], 16))
        return labels.add_label(ill, "result", self.strings, font=self.font)[0], orig, over

    def add(self, face_id, cell, kind=manifest.FINAL, status=manifest.OK, reason=None, gen_seconds=10.0,
            with_files=True, n=0, failed_view=manifest.PROFILE, prompts=None):
        """기록 하나 (두 장면). cell: 셀 항목 (cells.json 모양). -> 기록 dict.

        - kind: "final" (얼굴 x 셀 버전마다 하나, 같은 짝이면 자리를 바꾼다) | "tuning" (언제나 새로 더한다).
        - 실패 기록에는 파일이 없다. failed_view 가 실패한 장면 (detail "<장면>:fixture", 앞 장면은 끝났음).
          정면이 실패하면 측면은 돌리지 않은 것으로 적는다 (러너와 같다).
        - gen_seconds: 두 장면 합 (장면마다 반씩 적는다).
        - prompts: {"front": 글, "profile": 글} 로 이 기록에 쓴 프롬프트를 바꾼다 (조정 기록의 옛 시도용).
        """
        if kind == manifest.TUNING:
            # 조정 기록은 같은 셀에 여러 개일 수 있으므로 순번을 id 에 넣는다
            self._tuning_count += 1
            rid = fixture_id(face_id, cell["cell"], cell["version"], kind, self._tuning_count)
        else:
            rid = fixture_id(face_id, cell["cell"], cell["version"], kind)
        ok = status == manifest.OK
        prompts = prompts or {}
        base_seed = self.settings["base_seed"]
        views = {}
        for view in manifest.VIEWS:
            ran = ok or view == manifest.FRONT or failed_view == manifest.PROFILE
            failed_here = (not ok) and view == failed_view
            seeded = cell["method"] != "A" and ran
            seed = None
            if seeded:
                seed = base_seed + (self.settings["profile_seed_offset"] if view == manifest.PROFILE else 0)
                if failed_here:
                    seed += 1   # 드리프트 실패 뒤 한 번 다시 시도한 시드
            views[view] = {
                "edit_prompt": prompts.get(view, cells_mod.prompt_for(cell, view)),
                "seed": seed,
                "attempts": (2 if failed_here else 1) if ran else 0,
                "change_inside_mean": 12.0 if ran else None,
                "drift_outside_mean": (0.5 if failed_here else 0.0) if ran else None,
                "gen_seconds": gen_seconds / 2.0 if ran else None,
                "files": None,
                "notes": {"fixture": FICTIONAL},
            }
        if ok and with_files:
            for view in manifest.VIEWS:
                ill, orig, over = self._labelled(face_id, cell["visible_change"], view, n, rid)
                files = {}
                for kind_name, img in (("illustration", ill), ("original", orig), ("overlay", over)):
                    p = _file_path(kind_name, view, rid, self.root)
                    _write_png(img, p)
                    files[kind_name] = manifest.relative(p, self.root)
                views[view]["files"] = files
        rec = manifest.make_record(
            self.doc, face_id=face_id, visible_change=cell["visible_change"], method=cell["method"],
            cell=cell["cell"], cell_version=cell["version"], kind=kind, status=status,
            reason=None if ok else (reason or "drift"),
            detail=None if ok else "%s:fixture" % failed_view,
            message=None if ok else "%s: FICTIONAL fixture failure" % failed_view,
            views=views, record_id=rid)
        manifest.put(self.doc, rec)
        return rec

    def save(self):
        return manifest.save(self.doc, self.root)


def write_ratings(root, answers, shuffle_seed, path=None):
    """평가 파일(형식 2)을 쓴다. answers: {항목 id: (라운드, 답, 메모)}. -> 경로.

    답이 하나라도 있는 라운드에만 shuffle_seed 를 적는다 (save_rating 이 첫 평가 때 하는 것과 같다).
    """
    doc = ratings.empty_doc()
    for rid, (rnd, answer, note) in answers.items():
        doc["entries"][rid] = {"round": rnd, "answer": answer, "note": note,
                               "changed_at": FROZEN_AT + "T00:00:00+00:00", "changes": 1}
        doc["rounds"][rnd]["shuffle_seed"] = shuffle_seed
    ratings.validate_doc(doc)
    p = Path(path) if path is not None else paths.ratings_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return p


# ---------------- 시나리오 ----------------

# 평가용 얼굴 셋 (simulator v2 와 같은 id, 모두 가상 그림). 조정 얼굴은 설정의 tuning_face (face-05).
RATED = ["face-02", "face-05", "face-06"]
TRAITS = {
    "face-02": {"eyelid": "monolid", "nose_bridge": "low", "jaw": "narrow", "skin": "smooth", "lips": "thin"},
    "face-05": {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "lines", "lips": "thin"},
    "face-06": {"eyelid": "monolid", "nose_bridge": "low", "jaw": "wide", "skin": "smooth", "lips": "thin"},
}
# face-06 의 측면 입술 부위는 면적 범위보다 작다 -> 입술 시술의 시도한 얼굴에서 빠진다
PROFILE_LIPS_SCALE = {"face-06": 0.3}
# (셀, 버전 수, 마지막 버전 고정 여부)
FULL_CELLS = [("P-03.FLUX3K", 1, True), ("P-03.A", 1, True), ("P-01.QWEN21", 1, True), ("P-01.FLUX3K", 1, True),
              ("P-06.FLUX3K", 1, True), ("P-06.QWEN21", 1, True), ("P-07.QWEN21", 2, True),
              ("P-06.FLUX2K4", 1, False), ("P-01.FLUX2K4", 1, False)]
# 최종 기록: 셀 버전 -> 얼굴마다 답. None = 평가 전, "FAILED" = 실패 기록 (측면 드리프트).
PLAN = {
    # face-06 의 P-03 기록은 시도한 얼굴이 아닌 얼굴의 기록이다 (측면 입술이 범위 밖). 일부러 남긴다:
    # 요약이 이 기록을 세지 않고, 시뮬레이터가 이 그림을 보여 주지 않는지 확인하는 용도 (위 설명 참고).
    ("P-03.FLUX3K", 1): {"face-02": "yes", "face-05": "yes", "face-06": "no"},
    ("P-03.A", 1): {"face-02": "yes", "face-05": "FAILED", "face-06": None},
    ("P-01.QWEN21", 1): {"face-02": "yes", "face-05": "yes", "face-06": "yes"},
    ("P-01.FLUX3K", 1): {"face-02": "yes", "face-05": "yes", "face-06": "not_sure"},
    ("P-06.FLUX3K", 1): {"face-02": "yes", "face-05": "yes", "face-06": "yes"},
    ("P-06.QWEN21", 1): {"face-02": "yes", "face-05": "yes", "face-06": "yes"},
    ("P-07.QWEN21", 1): {"face-05": "no", "face-06": "no"},
    ("P-07.QWEN21", 2): {"face-05": "yes", "face-06": "yes"},
}
GEN_SECONDS = {"P-03.FLUX3K": 30.0, "P-03.A": 0.5, "P-01.QWEN21": 50.0, "P-01.FLUX3K": 30.0,
               "P-06.FLUX3K": 20.0, "P-06.QWEN21": 40.0, "P-07.QWEN21": 30.0, "P-06.FLUX2K4": 25.0,
               "P-01.FLUX2K4": 25.0}
EARLIER = " (FICTIONAL earlier try)"
# 조정 기록 (조정 얼굴, 이 순서로 더한다): (셀, 버전, 상태, 답, 메모, 옛 프롬프트인지)
TUNING_PLAN = [
    ("P-03.FLUX3K", 1, "ok", "no", "FICTIONAL tuning note: the mouth corners moved; keep them still.", True),
    ("P-03.FLUX3K", 1, "ok", "yes", "FICTIONAL tuning note: fuller lips, corners unchanged.", False),
    ("P-07.QWEN21", 1, "ok", "no", "FICTIONAL tuning note: the profile jaw line moved into the ear.", False),
    ("P-07.QWEN21", 2, "ok", "yes", "FICTIONAL tuning note: jaw angles narrower in both views.", False),
    ("P-06.FLUX2K4", 1, "failed", None, None, False),
    ("P-06.FLUX2K4", 1, "ok", "not_sure", "FICTIONAL tuning note: the bridge looks higher only in the profile.",
     False),
    ("P-01.FLUX2K4", 1, "ok", None, None, False),
]


def build(root, scenario="full"):
    """가상 데이터 루트를 만든다. root 는 비어 있거나 없는 폴더여야 한다.

    -> {"root", "config_dir", "registry_path", "ratings_path", "scenario", "records": {이름: id},
        "faces": [평가용 얼굴 id], "tuning_face": 조정 얼굴 id}
    records 의 이름: 최종 "<셀>.v<버전>.<얼굴>", 조정 "tuning.<순번>.<셀>.v<버전>" (순번은 1 부터, TUNING_PLAN 순서).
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
    faces = [fictional_face(fid, i + 1, TRAITS[fid]) for i, fid in enumerate(RATED)]
    registry_path = root / registry.REGISTRY_FILE
    write_faces(root, faces, settings, vcs, registry_path, profile_lips_scale=PROFILE_LIPS_SCALE)

    all_cells = cells_mod.load_cells(config.config_path("cells", config_dir))
    maker = RecordMaker(root, vcs, settings=settings)
    names, answers = {}, {}
    # 최종 기록 (얼굴 x 셀 버전마다 하나)
    for (cell_id, version), plan in PLAN.items():
        cell = cells_mod.find_version(all_cells, cell_id, version)
        for i, (fid, answer) in enumerate(plan.items()):
            if answer == "FAILED":
                rec = maker.add(fid, cell, status=manifest.FAILED, reason="drift",
                                gen_seconds=GEN_SECONDS[cell_id])
            else:
                rec = maker.add(fid, cell, gen_seconds=GEN_SECONDS[cell_id], n=i)
                if answer is not None:
                    answers[rec["id"]] = (ratings.FINAL, answer, "FICTIONAL note" if answer != "yes" else "")
            names["%s.v%d.%s" % (cell_id, version, fid)] = rec["id"]
    # 조정 기록 (조정 얼굴에서만, 언제나 새로 더한다)
    tuning_face = settings["tuning_face"]
    for i, (cell_id, version, status, answer, note, earlier) in enumerate(TUNING_PLAN):
        cell = cells_mod.find_version(all_cells, cell_id, version)
        prompts = None
        if earlier:
            prompts = {v: (cells_mod.prompt_for(cell, v) or "") + EARLIER for v in manifest.VIEWS}
        rec = maker.add(tuning_face, cell, kind=manifest.TUNING, status=status, reason="drift",
                        gen_seconds=GEN_SECONDS[cell_id], n=i, prompts=prompts)
        if answer is not None:
            answers[rec["id"]] = (ratings.TUNING, answer, note)
        names["tuning.%d.%s.v%d" % (i + 1, cell_id, version)] = rec["id"]
    maker.save()

    rp = paths.ratings_path(root)
    if scenario == "full":
        write_ratings(root, answers, settings["shuffle_seed"], rp)
    return {"root": str(root), "config_dir": str(config_dir), "registry_path": str(registry_path),
            "ratings_path": str(rp), "scenario": scenario, "records": names, "faces": list(RATED),
            "tuning_face": tuning_face}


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

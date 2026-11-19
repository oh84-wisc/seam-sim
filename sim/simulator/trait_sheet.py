"""얼굴 특징 비교 시트(trait sheet): 승인된 모든 얼굴의 눈, 코, 입술, 턱을 잘라 한 장에 나란히 놓는다.

주인이 다섯 가지 얼굴 특징을 같은 기준으로 판단하도록 돕는 도구다. 저장 위치는 git 이 무시하는
데이터 루트 (paths.trait_sheet_path). 줄 = 얼굴 x 장면 (등록부 순서, 얼굴마다 정면 줄 다음 측면 줄),
칸 = 눈, 코, 입술, 턱. 측면 줄이 있어서 코 높이를 옆에서도 비교할 수 있다.
각 줄 왼쪽에는 얼굴 id 와 장면 이름 (내부 식별자)만 적는다. 라벨 띠는 여기서 붙이지 않는다.
"""
import io
import os
import tempfile

import cv2
import numpy as np
from PIL import Image

from simulator import face_input, paths, regions

# 부위별 랜드마크 묶음 (MediaPipe 478 점). 이 점들을 감싸는 상자를 잘라 낸다.
PART_GROUPS = {
    # 두 눈 윤곽 + 눈썹
    "eyes": [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7,
             263, 466, 388, 387, 386, 385, 384, 398, 362, 382, 381, 380, 374, 373, 390, 249,
             70, 63, 105, 66, 107, 300, 293, 334, 296, 336],
    # 미간에서 코끝, 콧볼까지
    "nose": [168, 6, 197, 195, 5, 4, 1, 2, 98, 327, 48, 278, 64, 294, 129, 358, 102, 331],
    # 입술 바깥 윤곽 (P-03 과 같은 점)
    "lips": [61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84, 181, 91, 146],
    # 아래 얼굴 윤곽 (P-07 띠의 바깥 선과 같은 점)
    "jaw": [93, 132, 58, 172, 136, 150, 149, 176, 148, 152, 377, 400, 378, 379, 365, 397, 288, 361, 323],
}
PART_ORDER = ("eyes", "nose", "lips", "jaw")
MARGIN_FRAC_W = 0.06      # 상자 둘레 여백 = W 의 6%
CELL_W, CELL_H = 320, 200  # 칸 하나의 크기
ID_COL_W = 140             # 얼굴 id 칸 너비
GAP = 6
BG = (235, 235, 235)


def part_box(lm, part, size, margin_frac_W=MARGIN_FRAC_W, view="front"):
    """부위 상자 (x0, y0, x1, y1), 이미지 안으로 잘라 맞춘다. 최소 1 픽셀. 여백은 그 장면의 W 기준."""
    lm = np.asarray(lm, dtype=np.float64)
    pts = lm[PART_GROUPS[part]]
    m = margin_frac_W * regions.face_width(lm, view)
    x0 = int(np.floor(pts[:, 0].min() - m)); x1 = int(np.ceil(pts[:, 0].max() + m))
    y0 = int(np.floor(pts[:, 1].min() - m)); y1 = int(np.ceil(pts[:, 1].max() + m))
    x0 = min(max(x0, 0), size - 1); y0 = min(max(y0, 0), size - 1)
    x1 = min(max(x1, x0 + 1), size); y1 = min(max(y1, y0 + 1), size)
    return x0, y0, x1, y1


def _fit_cell(crop):
    """비율을 지키며 칸 크기에 맞추고, 남는 곳은 배경색으로 채운다."""
    h, w = crop.shape[:2]
    s = min(CELL_W / w, CELL_H / h)
    nw, nh = max(1, int(round(w * s))), max(1, int(round(h * s)))
    small = np.array(Image.fromarray(crop).resize((nw, nh), Image.LANCZOS), dtype=np.uint8)
    cell = np.full((CELL_H, CELL_W, 3), BG, np.uint8)
    oy, ox = (CELL_H - nh) // 2, (CELL_W - nw) // 2
    cell[oy:oy + nh, ox:ox + nw] = small
    return cell


def build_sheet(face_inputs):
    """[{face_id, image, landmarks[, view]}, ...] -> 비교 시트 이미지 (높이 x 너비 x 3 uint8). 한 항목 = 한 줄."""
    rows = len(face_inputs)
    H = GAP + rows * (CELL_H + GAP)
    Wd = ID_COL_W + GAP + len(PART_ORDER) * (CELL_W + GAP)
    sheet = np.full((H, Wd, 3), 255, np.uint8)
    for r, fi in enumerate(face_inputs):
        y = GAP + r * (CELL_H + GAP)
        view = fi.get("view", "front")
        # 왼쪽 칸에 얼굴 id 와 장면 이름 (ASCII 내부 식별자)
        cv2.putText(sheet, str(fi["face_id"]), (8, y + CELL_H // 2), cv2.FONT_HERSHEY_SIMPLEX,
                    0.6, (30, 30, 30), 1, cv2.LINE_AA)
        cv2.putText(sheet, str(view), (8, y + CELL_H // 2 + 26), cv2.FONT_HERSHEY_SIMPLEX,
                    0.55, (90, 90, 90), 1, cv2.LINE_AA)
        size = fi["image"].shape[0]
        for c, part in enumerate(PART_ORDER):
            x0, y0, x1, y1 = part_box(fi["landmarks"], part, size, view=view)
            x = ID_COL_W + GAP + c * (CELL_W + GAP)
            sheet[y:y + CELL_H, x:x + CELL_W] = _fit_cell(np.ascontiguousarray(fi["image"][y0:y1, x0:x1]))
    return sheet


def approved_faces(reg):
    """승인된 모든 얼굴, 등록부 순서."""
    return [e for e in reg["faces"].values() if e["status"] == "approved"]


def make_trait_sheet(reg, root=None):
    """승인된 얼굴의 얼굴 입력(정면, 측면)으로 시트를 만들어 paths.trait_sheet_path(root) 에 저장한다.

    -> {"path": str | None (얼굴 입력이 하나도 없으면 None, 파일도 쓰지 않음),
        "faces": [줄이 하나라도 있는 face id, 순서대로],
        "rows": [[face id, 장면], ...] (시트의 줄 순서),
        "missing": [장면 하나라도 얼굴 입력이 없는 승인된 face id],
        "missing_views": [[face id, 장면], ...]}
    """
    loaded, missing, missing_views = [], [], []
    for e in approved_faces(reg):
        # 얼굴마다 정면 줄, 그다음 측면 줄
        for view in face_input.VIEWS:
            if face_input.face_input_exists(e["id"], root, view):
                loaded.append(face_input.load_face_input(e["id"], root, view))
            else:
                missing_views.append([e["id"], view])
                if e["id"] not in missing:
                    missing.append(e["id"])
    rows = [[fi["face_id"], fi["view"]] for fi in loaded]
    faces = []
    for fid, _ in rows:
        if fid not in faces:
            faces.append(fid)
    if not loaded:
        return {"path": None, "faces": [], "rows": [], "missing": missing, "missing_views": missing_views}
    sheet = build_sheet(loaded)
    out = paths.trait_sheet_path(root)
    out.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    Image.fromarray(sheet).save(buf, format="PNG")
    # 반쯤 쓴 파일이 남지 않도록 임시 파일에 쓰고 바꿔 끼운다
    fd, tmp = tempfile.mkstemp(dir=str(out.parent), prefix=out.name + ".")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(buf.getvalue())
        os.replace(tmp, out)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return {"path": str(out), "faces": faces, "rows": rows, "missing": missing, "missing_views": missing_views}

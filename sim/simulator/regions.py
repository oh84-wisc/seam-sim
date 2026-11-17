"""부위(region) 마스크, 얼굴 너비 W, 면적 %, 면적 범위 검사, 윤곽선 그리기.

부위는 visible_changes.json 의 region 정의와 랜드마크(478 x 2, 픽셀 좌표)로 만든다.
F0 코드(sim/scripts/f0lib.py, t1_lib.py)의 규칙을 옮겨 왔다 (import 하지 않는다).

- 얼굴 너비 W = |x454 - x234| (F0 f0lib.face_width).
- 면적 % = 100 * (마스크 안 픽셀 수) / (이미지 전체 픽셀 수) (F0 t1_lib.area_pct, s2_masks.py 와 같은 규칙).
  visible_changes.json 의 min_area_pct / max_area_pct 는 1024 x 1024 얼굴 입력 기준의 이 값이다.
- 부위 형태: polygons, hull, band, minus (config.REGION_FORMS).
여기의 부위는 "이 시술에 대해 사람들이 흔히 묻는 부위"일 뿐, 바꿔야 할 곳이 아니다.
"""
import cv2
import numpy as np

OK = "ok"
REGION_OUT_OF_BOUNDS = "region_out_of_bounds"
BELOW_MIN = "below_min"
ABOVE_MAX = "above_max"

# 얼굴 윤곽 (F0 f0lib.FACE_OVAL). band 의 안쪽 방향(얼굴 중심)을 정할 때 쓴다.
FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378,
             400, 377, 152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]


def _hw(size):
    """size 는 정수(정사각형) 또는 (높이, 너비)."""
    if isinstance(size, (tuple, list)):
        return int(size[0]), int(size[1])
    return int(size), int(size)


def face_width(lm):
    """얼굴 너비 W: 랜드마크 234 와 454 의 가로 거리."""
    lm = np.asarray(lm, dtype=np.float64)
    return float(abs(lm[454][0] - lm[234][0]))


def region_polygons(region, lm):
    """polygons / hull / band 부위를 다각형 목록(각각 N x 2 실수 배열)으로 바꾼다. minus 는 region_mask 가 처리한다."""
    lm = np.asarray(lm, dtype=np.float64)
    form = region["form"]
    if form == "polygons":
        # 랜드마크 번호 목록을 그대로 다각형으로 쓴다
        return [lm[list(p)] for p in region["parts"]]
    if form == "hull":
        # 점들을 감싸는 가장 작은 볼록 다각형
        pts = lm[list(region["indices"])].astype(np.float32)
        return [cv2.convexHull(pts).reshape(-1, 2).astype(np.float64)]
    if form == "band":
        # 바깥 선(polyline)을 얼굴 중심 쪽으로 W 의 일정 비율만큼 밀어 안쪽 선을 만들고, 두 선 사이를 띠로 채운다
        if region.get("side", "inward") != "inward":
            raise ValueError("unknown band side " + str(region.get("side")))
        outer = lm[list(region["polyline"])]
        centre = lm[FACE_OVAL].mean(axis=0)
        bw = float(region["width_frac_W"]) * face_width(lm)
        v = centre - outer
        n = np.linalg.norm(v, axis=1, keepdims=True)
        n[n == 0] = 1.0  # 점이 중심과 겹치면 움직이지 않는다 (0 나누기 방지)
        inner = outer + v / n * bw
        return [np.vstack([outer, inner[::-1]])]
    raise ValueError("unknown region form " + str(form))


def _fill(polys, h, w):
    m = np.zeros((h, w), np.uint8)
    for poly in polys:
        cv2.fillPoly(m, [np.round(poly).astype(np.int32)], 255)
    return m > 0


def region_mask(region, lm, size=1024):
    """부위 마스크 (bool, 높이 x 너비). minus 는 include 합집합에서 exclude 합집합을 뺀다."""
    h, w = _hw(size)
    if region["form"] == "minus":
        inc = np.zeros((h, w), bool)
        for r in region["include"]:
            inc |= region_mask(r, lm, (h, w))
        exc = np.zeros((h, w), bool)
        for r in region["exclude"]:
            exc |= region_mask(r, lm, (h, w))
        # 빼는 부위(눈, 눈썹, 코, 입술 등) 안의 픽셀은 0 이 된다
        return inc & ~exc
    return _fill(region_polygons(region, lm), h, w)


def area_pct(mask):
    """면적 % = 100 * 마스크 픽셀 수 / 이미지 전체 픽셀 수 (F0 와 같은 규칙)."""
    m = np.asarray(mask) > 0
    return 100.0 * float(m.sum()) / m.size


def bound_check(area, vc):
    """면적을 범위와 비교 -> 'ok', 'below_min', 'above_max'."""
    if area < vc["min_area_pct"]:
        return BELOW_MIN
    if area > vc["max_area_pct"]:
        return ABOVE_MAX
    return OK


def check_region(vc, lm, size=1024):
    """얼굴 하나 x 보이는 변화 하나의 면적 검사.

    -> {"status": "ok" | "region_out_of_bounds", "bound": None | "below_min" | "above_max",
        "area_pct": float, "min_area_pct": float, "max_area_pct": float}
    """
    area = area_pct(region_mask(vc["region"], lm, size))
    b = bound_check(area, vc)
    return {"status": OK if b == OK else REGION_OUT_OF_BOUNDS,
            "bound": None if b == OK else b,
            "area_pct": area,
            "min_area_pct": float(vc["min_area_pct"]),
            "max_area_pct": float(vc["max_area_pct"])}


def check_face_regions(visible_changes, lm, size=1024):
    """얼굴 하나에 대해 모든 보이는 변화를 검사한다. 범위를 벗어난 변화만 region_out_of_bounds 가 된다.

    -> {visible change id: check_region(...) 결과}
    """
    return {vc_id: check_region(vc, lm, size) for vc_id, vc in visible_changes.items()}


def draw_outline(image, region, lm, color=(255, 255, 0), thickness=None):
    """부위 윤곽선을 그린 새 이미지 (원본은 그대로). minus 의 구멍(빼는 부위) 윤곽도 함께 그린다.

    image: 높이 x 너비 x 3 uint8 (RGB). color 는 RGB. thickness 기본값은 이미지 크기에 맞춘다.
    """
    img = np.ascontiguousarray(np.array(image, dtype=np.uint8, copy=True))
    h, w = img.shape[:2]
    mask = region_mask(region, lm, (h, w)).astype(np.uint8) * 255
    contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    if thickness is None:
        thickness = max(2, int(round(max(h, w) / 512.0)))
    cv2.drawContours(img, contours, -1, tuple(int(c) for c in color), int(thickness), lineType=cv2.LINE_AA)
    return img

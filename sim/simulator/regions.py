"""부위(region) 마스크, 얼굴 너비 W, 면적 %, 면적 범위 검사, 윤곽선 그리기.

부위는 visible_changes.json 의 region 정의와 랜드마크(478 x 2, 픽셀 좌표)로 만든다.
F0 코드(sim/scripts/f0lib.py, t1_lib.py)의 규칙을 옮겨 왔다 (import 하지 않는다).

- 얼굴 너비 W: 정면은 |x454 - x234| (F0 f0lib.face_width).
  측면(profile)은 랜드마크 478 개 전체의 가로 폭 (max x - min x). 측면에서는 234 와 454 가 거의 겹쳐서
  |x454 - x234| 가 안정된 너비가 아니기 때문이다 (UNVERIFIED: T12 가 진짜 측면 세 장으로 확인한다).
- 장면(view): "front" 는 visible change 의 region / min_area_pct / max_area_pct,
  "profile" 은 profile_region / profile_min_area_pct / profile_max_area_pct 를 쓴다.
  측면 부위는 보이는 쪽 랜드마크로 만든 다음, 얼굴이 향한 쪽(그림 오른쪽 가장자리)으로
  profile_widen_frac_of_W x W 픽셀만큼 넓힌다 (이미지 밖은 잘린다). 콧대가 높아지거나 입술이 도톰해져
  윤곽선이 배경 쪽으로 나가도 부위 안에 들도록.
- 면적 % = 100 * (마스크 안 픽셀 수) / (이미지 전체 픽셀 수) (F0 t1_lib.area_pct, s2_masks.py 와 같은 규칙).
  visible_changes.json 의 min_area_pct / max_area_pct 는 1024 x 1024 얼굴 입력 기준의 이 값이다.
- 부위 형태: polygons, hull, band, minus (config.REGION_FORMS).
여기의 부위는 "이 시술에 대해 사람들이 흔히 묻는 부위"일 뿐, 바꿔야 할 곳이 아니다.
"""
import cv2
import numpy as np

OK = "ok"
FRONT = "front"
PROFILE = "profile"
VIEWS = (FRONT, PROFILE)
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


def _check_view(view):
    if view not in VIEWS:
        raise ValueError("unknown view %r; only %s" % (view, list(VIEWS)))


def face_width(lm, view=FRONT):
    """얼굴 너비 W. 정면: 랜드마크 234 와 454 의 가로 거리. 측면: 478 점 전체의 가로 폭 (max x - min x)."""
    _check_view(view)
    lm = np.asarray(lm, dtype=np.float64)
    if view == PROFILE:
        # 측면은 234/454 가 거의 겹치므로 모든 점의 가로 폭을 너비로 쓴다 (UNVERIFIED, T12 에서 확인)
        return float(lm[:, 0].max() - lm[:, 0].min())
    return float(abs(lm[454][0] - lm[234][0]))


def region_for(vc, view=FRONT):
    """장면에 맞는 부위 정의: 정면은 region, 측면은 profile_region. 측면 부위가 없으면 ValueError."""
    _check_view(view)
    if view == PROFILE:
        if vc.get("profile_region") is None:
            raise ValueError("this visible change has no profile_region (old visible_changes.json?)")
        return vc["profile_region"]
    return vc["region"]


def area_bounds(vc, view=FRONT):
    """장면에 맞는 면적 범위 (min %, max %): 정면은 min/max_area_pct, 측면은 profile_min/max_area_pct."""
    _check_view(view)
    if view == PROFILE:
        return float(vc["profile_min_area_pct"]), float(vc["profile_max_area_pct"])
    return float(vc["min_area_pct"]), float(vc["max_area_pct"])


def region_polygons(region, lm, view=FRONT):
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
        bw = float(region["width_frac_W"]) * face_width(lm, view)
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


def region_mask(region, lm, size=1024, view=FRONT):
    """부위 마스크 (bool, 높이 x 너비). minus 는 include 합집합에서 exclude 합집합을 뺀다.

    view 는 band 너비에 쓰는 W 만 정한다. 측면 넓히기는 view_mask 가 한다.
    """
    h, w = _hw(size)
    if region["form"] == "minus":
        inc = np.zeros((h, w), bool)
        for r in region["include"]:
            inc |= region_mask(r, lm, (h, w), view)
        exc = np.zeros((h, w), bool)
        for r in region["exclude"]:
            exc |= region_mask(r, lm, (h, w), view)
        # 빼는 부위(눈, 눈썹, 코, 입술 등) 안의 픽셀은 0 이 된다
        return inc & ~exc
    return _fill(region_polygons(region, lm, view), h, w)


def widen_right(mask, px):
    """마스크를 오른쪽(그림 오른쪽 가장자리 쪽)으로 px 픽셀만큼 넓힌다. 이미지 밖으로 나가는 부분은 버린다."""
    m = np.asarray(mask, dtype=bool)
    out = m.copy()
    px = int(px)
    for k in range(1, min(px, m.shape[1] - 1) + 1):
        # k 픽셀 오른쪽으로 민 마스크를 더한다 (왼쪽 끝은 비고, 오른쪽 끝은 잘린다)
        out[:, k:] |= m[:, :-k]
    return out


def profile_widen_px(lm, widen_frac_of_W):
    """측면 부위를 넓힐 픽셀 수 = profile_widen_frac_of_W x 측면 W (반올림)."""
    return int(round(float(widen_frac_of_W) * face_width(lm, PROFILE)))


def view_mask(vc, lm, size=1024, view=FRONT, widen_frac_of_W=None):
    """보이는 변화 하나의 장면별 부위 마스크.

    정면: region 마스크 그대로. 측면: profile_region 마스크를 오른쪽으로 profile_widen_frac_of_W x W 만큼
    넓힌 것 (widen_frac_of_W 는 설정의 profile_widen_frac_of_W; 측면이면 꼭 줘야 한다).
    """
    region = region_for(vc, view)
    m = region_mask(region, lm, size, view)
    if view == PROFILE:
        if widen_frac_of_W is None:
            raise ValueError("a profile mask requires widen_frac_of_W (settings profile_widen_frac_of_W)")
        m = widen_right(m, profile_widen_px(lm, widen_frac_of_W))
    return m


def area_pct(mask):
    """면적 % = 100 * 마스크 픽셀 수 / 이미지 전체 픽셀 수 (F0 와 같은 규칙)."""
    m = np.asarray(mask) > 0
    return 100.0 * float(m.sum()) / m.size


def bound_check(area, vc, view=FRONT):
    """면적을 그 장면의 범위와 비교 -> 'ok', 'below_min', 'above_max'."""
    lo, hi = area_bounds(vc, view)
    if area < lo:
        return BELOW_MIN
    if area > hi:
        return ABOVE_MAX
    return OK


def check_region(vc, lm, size=1024, view=FRONT, widen_frac_of_W=None):
    """얼굴 하나 x 보이는 변화 하나 x 장면 하나의 면적 검사 (측면은 넓힌 마스크로 잰다).

    -> {"status": "ok" | "region_out_of_bounds", "bound": None | "below_min" | "above_max",
        "area_pct": float, "min_area_pct": float, "max_area_pct": float, "view": "front" | "profile"}
    """
    area = area_pct(view_mask(vc, lm, size, view, widen_frac_of_W))
    b = bound_check(area, vc, view)
    lo, hi = area_bounds(vc, view)
    return {"status": OK if b == OK else REGION_OUT_OF_BOUNDS,
            "bound": None if b == OK else b,
            "area_pct": area,
            "min_area_pct": lo,
            "max_area_pct": hi,
            "view": view}


def check_face_regions(visible_changes, lm, size=1024, view=FRONT, widen_frac_of_W=None):
    """얼굴 하나의 장면 하나에 대해 모든 보이는 변화를 검사한다. 범위를 벗어난 변화만 region_out_of_bounds.

    -> {visible change id: check_region(...) 결과}
    """
    return {vc_id: check_region(vc, lm, size, view, widen_frac_of_W) for vc_id, vc in visible_changes.items()}


def check_face_views(visible_changes, landmarks_by_view, size=1024, widen_frac_of_W=None):
    """얼굴 하나의 모든 장면을 함께 검사한다. 변화마다, 모든 장면이 자기 범위 안일 때만 ok.

    landmarks_by_view: {"front": 랜드마크, "profile": 랜드마크} (있는 장면만). size: 정수 또는 {장면: 크기}.
    widen_frac_of_W: 설정의 profile_widen_frac_of_W (측면이 있으면 꼭 준다).
    -> {visible change id: {"status": "ok" | "region_out_of_bounds",
                            "out_of_bounds_views": [범위를 벗어난 장면, ...],
                            "views": {장면: check_region(...) 결과}}}
    """
    out = {}
    for vc_id, vc in visible_changes.items():
        per_view = {}
        for view, lm in landmarks_by_view.items():
            sz = size[view] if isinstance(size, dict) else size
            per_view[view] = check_region(vc, lm, sz, view, widen_frac_of_W)
        # 한 장면이라도 범위를 벗어나면 이 얼굴 x 변화 전체가 region_out_of_bounds
        bad = [v for v, c in per_view.items() if c["status"] != OK]
        out[vc_id] = {"status": OK if not bad else REGION_OUT_OF_BOUNDS, "out_of_bounds_views": bad,
                      "views": per_view}
    return out


def draw_mask_outline(image, mask, color=(255, 255, 0), thickness=None):
    """마스크의 윤곽선(구멍 포함)을 그린 새 이미지 (원본은 그대로)."""
    img = np.ascontiguousarray(np.array(image, dtype=np.uint8, copy=True))
    h, w = img.shape[:2]
    m = np.asarray(mask, dtype=bool).astype(np.uint8) * 255
    contours, _ = cv2.findContours(m, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    if thickness is None:
        thickness = max(2, int(round(max(h, w) / 512.0)))
    cv2.drawContours(img, contours, -1, tuple(int(c) for c in color), int(thickness), lineType=cv2.LINE_AA)
    return img


def draw_outline(image, region, lm, color=(255, 255, 0), thickness=None, view=FRONT):
    """부위 윤곽선을 그린 새 이미지 (원본은 그대로). minus 의 구멍(빼는 부위) 윤곽도 함께 그린다.

    image: 높이 x 너비 x 3 uint8 (RGB). color 는 RGB. thickness 기본값은 이미지 크기에 맞춘다.
    region 마스크 그대로 그린다 (측면 넓히기는 draw_view_outline).
    """
    h, w = np.asarray(image).shape[:2]
    return draw_mask_outline(image, region_mask(region, lm, (h, w), view), color, thickness)


def draw_view_outline(image, vc, lm, view=FRONT, widen_frac_of_W=None, color=(255, 255, 0), thickness=None):
    """보이는 변화 하나의 장면별 부위 윤곽 (측면은 넓힌 마스크). 새 이미지를 돌려준다.

    방법 A 가 실제로 쓰는 넓힌 부위를 보여 준다 -> intake 확인 그림용.
    """
    h, w = np.asarray(image).shape[:2]
    return draw_mask_outline(image, view_mask(vc, lm, (h, w), view, widen_frac_of_W), color, thickness)


# 사용자 화면의 윤곽선 색: 눈이 덜 아픈 차분한 노랑 (주인 결정 2026-11-24, 예전 (255, 255, 0) 대신)
SHOWN_OUTLINE_COLOR = (235, 210, 85)


def draw_shown_outline(image, vc, lm, view=FRONT, color=SHOWN_OUTLINE_COLOR, thickness=None):
    """사용자 화면(시뮬레이터 탭)에 보이는 부위 윤곽. 새 이미지를 돌려준다.

    측면도 넓히지 않은 부위 그대로 그린다 (주인 결정 2026-11-24): 넓힌 부위는 배경까지 들어가서
    "사람들이 흔히 문의하는 부위"보다 커 보였다. 넓히기는 방법 A 와 검사에만 쓴다 (view_mask).
    색은 SHOWN_OUTLINE_COLOR (덜 밝은 노랑).
    """
    h, w = np.asarray(image).shape[:2]
    return draw_mask_outline(image, region_mask(region_for(vc, view), lm, (h, w), view), color, thickness)

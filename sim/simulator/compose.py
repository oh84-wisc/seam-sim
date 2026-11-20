"""합성과 드리프트 검사 (F0 h_drift.py, m_b2.composite 로직을 옮겨 옴; import 하지 않음).

- D = D_frac_of_W x W 가 유일한 확장 거리다 (기본 0.05 x W).
- 합성: 모델 출력은 영역 안에서만 쓰고, 경계에서 선형으로 옅어져 거리 D에서 정확히 0이 된다.
  거리 D 이상인 픽셀은 원본 픽셀을 그대로 복사한다.
- 드리프트 검사: D만큼 넓힌 영역 바깥의 평균 절대 차이가 허용치보다 크면 drift.
  단위는 0..255 픽셀 값 (uint8 채널 값의 평균 절대 차이), F0와 같다. 허용치 0.01도 같은 단위다.
"""
from dataclasses import dataclass

import cv2
import numpy as np

from . import config

OK = "ok"
DRIFT = "drift"


@dataclass
class Geometry:
    W: float               # 얼굴 폭 (픽셀)
    D: float               # 확장 거리 (픽셀) = D_frac x W
    region: np.ndarray     # bool HxW, 영역 자체 (확장 없음)
    dist: np.ndarray       # float32 HxW, 각 픽셀에서 영역까지의 거리 (영역 안은 0)
    dilated: np.ndarray    # bool HxW, dist <= D
    outside: np.ndarray    # bool HxW, ~dilated (dist > D)


def dist_to_region(region):
    """각 픽셀에서 가장 가까운 영역 픽셀까지의 유클리드 거리 (픽셀). 영역 안은 0."""
    region = np.asarray(region, dtype=bool)
    if region.ndim != 2:
        raise ValueError("region mask must be 2-D bool, got shape %s" % (region.shape,))
    if not region.any():
        raise ValueError("empty region")
    return cv2.distanceTransform((~region).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)


def build_geometry(region, W, d_frac=None):
    """영역 마스크와 얼굴 폭 W로 Geometry를 만든다. d_frac 없으면 simulator_config.json의 D_frac_of_W."""
    if d_frac is None:
        d_frac = config.load_settings()["D_frac_of_W"]
    W = float(W)
    if not W > 0:
        raise ValueError("face width W must be positive, got %r" % W)
    region = np.asarray(region, dtype=bool)
    dist = dist_to_region(region)
    D = float(d_frac) * W
    dilated = dist <= D
    return Geometry(W=W, D=D, region=region, dist=dist, dilated=dilated, outside=~dilated)


# ---------- 작업 크기로/에서 크기 바꾸기 ----------
def _size_hw(size):
    if isinstance(size, (int, np.integer)):
        return int(size), int(size)
    h, w = size
    return int(h), int(w)


def resize_image(image, size):
    """HxWx3 uint8 이미지를 size (정수 = 정사각형, 또는 (h, w))로 바꾼다.
    줄일 때는 INTER_AREA, 키울 때는 INTER_CUBIC."""
    h, w = _size_hw(size)
    if image.shape[:2] == (h, w):
        return image.copy()
    shrink = h * w < image.shape[0] * image.shape[1]
    interp = cv2.INTER_AREA if shrink else cv2.INTER_CUBIC
    return cv2.resize(image, (w, h), interpolation=interp)


def resize_mask(mask, size):
    """bool 마스크를 size로 바꾼다 (최근접 보간, 결과도 bool)."""
    h, w = _size_hw(size)
    m = np.asarray(mask, dtype=np.uint8)
    if m.shape == (h, w):
        return m.astype(bool)
    return cv2.resize(m, (w, h), interpolation=cv2.INTER_NEAREST).astype(bool)


def to_working(image, working_size):
    """얼굴 입력을 방법의 작업 크기(정사각형)로 바꾼다."""
    return resize_image(image, working_size)


def from_working(image, original_shape):
    """작업 크기 출력을 원래 크기 (original_shape의 앞 두 값 = h, w)로 되돌린다."""
    return resize_image(image, tuple(original_shape[:2]))


# ---------- 합성 ----------
def feather_alpha(dist, D, feather):
    """모델 출력 가중치: 거리 D - feather 까지 1, D까지 선형으로 0, D 이상은 정확히 0.
    feather None 이면 경계가 딱 잘린다 (dist < D 는 1, 나머지 0)."""
    if feather is None:
        return (dist < D).astype(np.float32)
    if not (0 < feather <= D):
        raise ValueError("feather %.3f must be in (0, D=%.3f]" % (feather, D))
    a = np.clip((D - dist) / feather, 0.0, 1.0).astype(np.float32)
    a[dist >= D] = 0.0  # 반올림 오차가 있어도 D 이상은 확실히 0
    return a


def composite(original, raw, geometry, feather_frac_of_W):
    """원본 위에 모델 출력(raw)을 영역 안에서만 합친다. 둘 다 같은 크기 HxWx3 uint8.

    feather 폭 = feather_frac_of_W x W (D를 넘으면 안 됨). None이면 깃털 없이 D에서 자른다.
    alpha가 0인 곳(거리 D 이상)은 원본 픽셀을 그대로 복사한다.
    """
    if original.shape != raw.shape or original.ndim != 3 or original.shape[:2] != geometry.region.shape:
        raise ValueError("shape mismatch: original %s, raw %s, region %s"
                         % (original.shape, raw.shape, geometry.region.shape))
    feather = None if feather_frac_of_W is None else float(feather_frac_of_W) * geometry.W
    a = feather_alpha(geometry.dist, geometry.D, feather)
    o = original.astype(np.float32)
    mixed = o + a[..., None] * (raw.astype(np.float32) - o)
    out = np.clip(np.rint(mixed), 0, 255).astype(np.uint8)
    out[a == 0.0] = original[a == 0.0]
    return out


# ---------- 색 맞추기 (2026-11-18 추가) ----------
# 왜: FLUX 같은 편집 모델은 사진 "전체"를 다시 그리면서 전체를 조금 밝고 따뜻하게 바꾼다 (연습 얼굴에서 밝기 +5~+11).
# 합성은 부위 안만 모델 출력을 쓰므로, 부위만 밝은 "얼룩"이 보였다.
# 방법: 부위 바로 바깥 띠(거리 D ~ D + 띠 폭)는 모델이 바꾸면 안 되는 곳이다. 거기서 "모델 색 -> 원본 색" 관계를
# 채널마다 직선(곱하기 + 더하기)으로 구해, 모델 출력 전체에 적용한 뒤 합성한다. 편집 내용(모양)은 그대로, 색 차이만 없앤다.
COLOUR_RING_FRAC_OF_W = 0.05     # 띠 폭 = 0.05 x 얼굴 폭 (기본값; simulator_config.json 에서 바꿀 수 있다)
COLOUR_MIN_RING_PX = 500         # 띠 픽셀이 이보다 적으면 맞추지 않는다 (믿을 만한 값이 안 나온다)
COLOUR_KEEP_FRAC = 0.8           # 두 번째 맞춤에서 오차가 작은 80% 픽셀만 쓴다 (모델이 실제로 바꾼 머리카락 등은 뺀다)
COLOUR_GAIN_LIMITS = (0.8, 1.25)  # 곱하기 값이 이 범위를 넘지 않게 한다 (이상한 결과 방지)


def _fit_channel(r, o):
    """o ≈ g * r + b 인 g, b 를 최소제곱으로 구한다 (r, o 는 1-D float)."""
    var = float(np.var(r))
    if var < 1e-6:
        return 1.0, float(np.mean(o) - np.mean(r))
    g = float(np.mean((r - r.mean()) * (o - o.mean())) / var)
    g = min(max(g, COLOUR_GAIN_LIMITS[0]), COLOUR_GAIN_LIMITS[1])
    return g, float(o.mean() - g * r.mean())


def match_colour(original, raw, geometry, ring_frac_of_W=None, all_outside=False):
    """모델 출력(raw)의 전체 색 이동을 부위 바깥 띠에서 재서 없앤다. -> (고친 raw, 기록용 dict).

    띠 = 거리 D 초과 ~ D + ring_frac_of_W x W 이하 (합성에서 원본이 그대로 남는 곳, 부위 바로 옆).
    all_outside=True 면 띠 대신 거리 D 바깥 전체에서 잰다 (ADR 0007: 사진 전체 편집 방법).
    채널(R, G, B)마다 직선을 한 번 맞추고, 오차가 큰 20% 를 뺀 뒤 다시 맞춘다.
    """
    if original.shape != raw.shape or original.ndim != 3 or original.shape[:2] != geometry.region.shape:
        raise ValueError("shape mismatch: original %s, raw %s, region %s"
                         % (original.shape, raw.shape, geometry.region.shape))
    frac = COLOUR_RING_FRAC_OF_W if ring_frac_of_W is None else float(ring_frac_of_W)
    if all_outside:
        ring = geometry.outside
    else:
        ring = (geometry.dist > geometry.D) & (geometry.dist <= geometry.D + frac * geometry.W)
    n = int(ring.sum())
    o_all = original[ring].astype(np.float32)
    r_all = raw[ring].astype(np.float32)
    info = {"ring_px": n, "ring": "all_outside" if all_outside else "near",
            "shift_before": [round(float(v), 2) for v in (r_all - o_all).mean(0)] if n else None}
    if n < COLOUR_MIN_RING_PX:
        info["applied"] = False
        return raw.copy(), info

    gains, offsets = [], []
    for c in range(3):
        r, o = r_all[:, c], o_all[:, c]
        g, b = _fit_channel(r, o)
        # 두 번째 맞춤: 첫 직선에서 많이 벗어난 픽셀(모델이 진짜로 내용을 바꾼 곳)을 뺀다
        err = np.abs(g * r + b - o)
        keep = err <= np.quantile(err, COLOUR_KEEP_FRAC)
        g, b = _fit_channel(r[keep], o[keep])
        gains.append(g)
        offsets.append(b)
    g = np.array(gains, np.float32)
    b = np.array(offsets, np.float32)
    fixed = np.clip(np.rint(raw.astype(np.float32) * g + b), 0, 255).astype(np.uint8)
    after = (fixed[ring].astype(np.float32) - o_all).mean(0)
    info.update(applied=True, gain=[round(float(v), 4) for v in g], offset=[round(float(v), 2) for v in b],
                shift_after=[round(float(v), 2) for v in after])
    return fixed, info


# ---------- 드리프트 검사 ----------
def mean_abs_diff(a, b, mask):
    """마스크 안 픽셀의 평균 절대 차이 (0..255 단위)."""
    if a.shape != b.shape or a.ndim != 3 or a.shape[:2] != mask.shape:
        raise ValueError("shape mismatch: %s vs %s vs mask %s" % (a.shape, b.shape, mask.shape))
    if not mask.any():
        raise ValueError("empty measurement area")
    d = np.abs(a[mask].astype(np.int16) - b[mask].astype(np.int16))
    return float(d.mean())


def drift_check(original, result, geometry, tolerance=None):
    """합성 뒤 결과를 원본과 비교한다.

    -> {"status": "ok"|"drift", "change_inside_mean": float, "drift_outside_mean": float, "tolerance": float}
       change_inside_mean: 영역 안 평균 절대 차이, drift_outside_mean: D 바깥 평균 절대 차이 (둘 다 0..255).
       drift_outside_mean > tolerance 이면 "drift".
    tolerance 없으면 simulator_config.json의 drift_tolerance_mean_abs (0.01).
    """
    if tolerance is None:
        tolerance = config.load_settings()["drift_tolerance_mean_abs"]
    tolerance = float(tolerance)
    inside = mean_abs_diff(original, result, geometry.region)
    outside = mean_abs_diff(original, result, geometry.outside)
    return {"status": DRIFT if outside > tolerance else OK,
            "change_inside_mean": inside,
            "drift_outside_mean": outside,
            "tolerance": tolerance}

"""Identity drift outside the edited area (spec 7.3), raw vs raw only.

D = 0.05 x W (W = |x454 - x234|) is THE dilation distance: drift zone here, warp falloff for method A and the
B2 feather limit use the same `dist_to_region` / D (spec 2, D34). Landmarks are injected, so tests need no face.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

import f0lib

D_FRAC = 0.05


def dist_to_region(region):
    """Euclidean distance (pixels) from every pixel to the nearest region pixel; 0 inside the region."""
    if not region.any():
        raise ValueError("empty region")
    return cv2.distanceTransform((~region).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)


@dataclass
class Geometry:
    W: float
    D: float
    region: np.ndarray          # bool HxW, no dilation of its own
    dilated: np.ndarray         # bool, region grown by D
    outside: np.ndarray         # ~dilated
    outside_face: np.ndarray    # outside & face-oval polygon
    dist: np.ndarray            # distance to region (for method A / B2 consistency checks)


def build_geometry(lm, proc, size=1024):
    """lm: (478,2) landmark array (real or a stub); proc: a procedures.json entry."""
    W = f0lib.face_width(lm)
    D = D_FRAC * W
    region = f0lib.region_mask(lm, proc, size) > 0
    dist = dist_to_region(region)
    dilated = dist <= D
    oval = f0lib.polygon_mask(f0lib.oval_polygon(lm), size) > 0
    outside = ~dilated
    return Geometry(W, D, region, dilated, outside, outside & oval, dist)


def mean_abs_diff(a, b, mask):
    if a.shape != b.shape or a.ndim != 3 or a.shape[:2] != mask.shape:
        raise ValueError("shape mismatch: %s vs %s vs mask %s (drift is raw vs raw at full size)" % (a.shape, b.shape, mask.shape))
    if not mask.any():
        raise ValueError("empty measurement area")
    d = np.abs(a[mask].astype(np.int16) - b[mask].astype(np.int16))
    return float(d.mean())


def drift_metrics(raw_original, raw_result, geom):
    """-> change_inside_mean, drift_outside_mean (metric 1), drift_outside_face_mean (metric 2). Arrays HxWx3 uint8."""
    return {
        "change_inside_mean": mean_abs_diff(raw_original, raw_result, geom.region),
        "drift_outside_mean": mean_abs_diff(raw_original, raw_result, geom.outside),
        "drift_outside_face_mean": mean_abs_diff(raw_original, raw_result, geom.outside_face),
    }


def raw_outside_drift(raw_original, raw_uncomposited, geom):
    """B2 only: what the SDXL VAE round trip does outside the dilated region on the uncomposited output."""
    return mean_abs_diff(raw_original, raw_uncomposited, geom.outside)


def auto_flags(metrics, cfg):
    """Informational flags from analysis_config.json (not frozen). The human flag is authoritative."""
    return (metrics["drift_outside_face_mean"] > cfg["drift_flag_threshold"],
            metrics["change_inside_mean"] < cfg["noop_threshold"])


def recompute_auto_flags(store, cfg):
    """Re-apply (tuned) analysis_config thresholds to every ok row; thresholds are not part of the freeze."""
    rows = store.read()
    n = 0
    for r in rows:
        if r["status"] == "ok":
            d, o = auto_flags(r, cfg)
            if (d, o) != (r["drift_flag_auto"], r["noop_flag_auto"]):
                r["drift_flag_auto"], r["noop_flag_auto"] = d, o
                n += 1
    if n:
        store.rewrite(rows)
    return n


def assert_zero_outside(raw_original, raw_result, geom, tol=0.01):
    """AC-M8: for A and composited B2 the Outside area must be identical to the original."""
    v = mean_abs_diff(raw_original, raw_result, geom.outside)
    if v > tol:
        raise AssertionError("pixels outside the dilated region changed (mean abs diff %.4f)" % v)
    return v

"""Method A: landmark-region warping with a thin-plate-spline (TPS) displacement field. No model, no network.

Throwaway spike code; faces are AI-generated. Everything variable (warp kind and amplitude, seed, region mask,
W, D) arrives in `job` from the harness (AC-R3); nothing is hard-coded here.

Displacement = TPS fit through control displacements placed inside the region (draft kind decides their
direction), multiplied by a falloff that is exactly 0 at distance >= D from the region (spec 6, D34).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cv2
import numpy as np
from PIL import Image

from h_worker import Method, worker_main


# ---------------- thin-plate spline (numpy only) ----------------
def tps_fit(pts, vals, reg=1e-3):
    """pts (n,2), vals (n,k) -> coefficients for tps_eval."""
    n = len(pts)
    d = np.linalg.norm(pts[:, None] - pts[None], axis=2)
    K = np.where(d > 0, d ** 2 * np.log(d + 1e-12), 0.0) + reg * np.eye(n)
    P = np.hstack([np.ones((n, 1)), pts])
    L = np.zeros((n + 3, n + 3))
    L[:n, :n], L[:n, n:], L[n:, :n] = K, P, P.T
    Y = np.vstack([vals, np.zeros((3, vals.shape[1]))])
    return np.linalg.solve(L, Y)


def tps_eval(pts, coef, q):
    n = len(pts)
    d = np.linalg.norm(q[:, None] - pts[None], axis=2)
    U = np.where(d > 0, d ** 2 * np.log(d + 1e-12), 0.0)
    return U @ coef[:n] + np.hstack([np.ones((len(q), 1)), q]) @ coef[n:]


def falloff(dist, D):
    """1 inside the region, smooth to 0, and EXACTLY 0 at dist >= D."""
    t = np.clip(1.0 - dist / D, 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ---------------- draft displacement kinds ----------------
def _components(region):
    n, lab = cv2.connectedComponents(region.astype(np.uint8))
    return [(lab == i) for i in range(1, n)]


def _bbox(m):
    ys, xs = np.nonzero(m)
    return xs.min(), xs.max(), ys.min(), ys.max()


def control_displacements(kind, region, warp, pts):
    """Sampling-map displacement (dx, dy) per point in pts (pixels). Output(p) = input(p - disp(p)).
    Returns (n,2). Direction is documented per kind; amplitudes come from `warp`."""
    out = np.zeros((len(pts), 2))
    if kind == "draft_none":
        return out
    comps = _components(region)
    for comp in comps:
        x0, x1, y0, y1 = _bbox(comp)
        w, h = float(x1 - x0 + 1), float(y1 - y0 + 1)
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        inside = comp[np.clip(pts[:, 1].round().astype(int), 0, comp.shape[0] - 1),
                      np.clip(pts[:, 0].round().astype(int), 0, comp.shape[1] - 1)]
        if not inside.any():
            continue
        p = pts[inside]
        if kind == "draft_crease":
            # upper half of each eyelid moves up (crease line rises), bump along x
            a = warp["amplitude_frac_of_region_width"] * w
            t = np.clip((p[:, 0] - x0) / w, 0, 1)
            up = np.clip((cy - p[:, 1]) / (h / 2.0), 0, 1)
            out[inside, 1] = a * np.sin(np.pi * t) * up        # sampling from lower => content shifts up
        elif kind == "draft_narrow_x":
            # content moves toward the vertical centre line of the region
            a = warp["amplitude_frac_of_region_width"] * w
            out[inside, 0] = a * np.clip((p[:, 0] - cx) / (w / 2.0), -1, 1)
        elif kind == "draft_scale_y":
            # vertical enlargement about the region centre
            a = warp["amplitude_frac_of_region_height"]
            out[inside, 1] = a * (p[:, 1] - cy)
        elif kind == "draft_jaw_inward":
            # content moves toward the face centre line (x of the region's bounding box centre)
            xs = np.nonzero(region)[1]
            gx = (xs.min() + xs.max()) / 2.0
            a = warp["amplitude_frac_of_region_width"] * (xs.max() - xs.min() + 1)
            out[inside, 0] = a * np.sign(p[:, 0] - gx) * np.clip(np.abs(p[:, 0] - gx) / (0.25 * (xs.max() - xs.min())), 0, 1)
        else:
            raise ValueError("unknown warp kind " + str(kind))
    return out


def displacement_field(region, dist, D, warp, grid_step=12):
    """Full (H,W,2) displacement field; exactly 0 where dist >= D. Also returns the control point count."""
    H, W = region.shape
    field = np.zeros((H, W, 2), np.float32)
    kind = warp["kind"]
    if kind == "draft_none":
        return field, 0
    ys, xs = np.nonzero(region)
    sel = (ys % grid_step == 0) & (xs % grid_step == 0)
    ctrl = np.stack([xs[sel], ys[sel]], 1).astype(np.float64)
    if len(ctrl) < 4:
        ctrl = np.stack([xs[::max(1, len(xs) // 40)], ys[::max(1, len(xs) // 40)]], 1).astype(np.float64)
    vals = control_displacements(kind, region, warp, ctrl)
    # zero-displacement anchors on the ring at distance D (keeps the spline from extrapolating wildly)
    ring = np.argwhere((dist >= D) & (dist < D + 1.5))
    ring = ring[::max(1, len(ring) // 150)][:, ::-1].astype(np.float64)
    pts = np.vstack([ctrl, ring])
    allv = np.vstack([vals, np.zeros((len(ring), 2))])
    coef = tps_fit(pts, allv)
    zone = dist < D
    zy, zx = np.nonzero(zone)
    q = np.stack([zx, zy], 1).astype(np.float64)
    d = tps_eval(pts, coef, q)
    wgt = falloff(dist[zy, zx], D)[:, None]
    field[zy, zx] = (d * wgt).astype(np.float32)
    field[dist >= D] = 0.0
    return field, len(ctrl)


def warp_image(img, field, dist, D):
    H, W = img.shape[:2]
    gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    out = cv2.remap(img, gx - field[..., 0], gy - field[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    out[dist >= D] = img[dist >= D]          # exact identity outside the dilated region
    return out


class MethodA(Method):
    def load(self, cfg):
        return {"model_id": "landmark_warp_tps", "model_sha256": "n/a", "quantization": "none", "revision": "n/a",
                "memory_options": cfg.get("memory_options", [])}

    def generate(self, job):
        img = np.asarray(Image.open(job["input_path"]).convert("RGB"))
        region = np.asarray(Image.open(job["mask_path"]).convert("L")) > 0
        dist = cv2.distanceTransform((~region).astype(np.uint8), cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
        field, _ = displacement_field(region, dist, float(job["D_px"]), job["procedure"]["warp"])
        out = warp_image(img, field, dist, float(job["D_px"]))
        return {"image": out, "steps": "n/a", "guidance": "n/a", "notes": "tps_warp " + job["procedure"]["warp"]["kind"]}


if __name__ == "__main__":
    worker_main(MethodA)

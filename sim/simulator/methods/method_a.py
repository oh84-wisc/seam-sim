"""방법 A: 랜드마크 부위 워프 (thin-plate spline, TPS). 모델 없음, 네트워크 없음, 시드 없음, 재시도 없음.

F0 sim/scripts/m_a.py 의 로직을 옮겨 왔다 (import 하지 않는다).

어떻게 움직이나:
- 부위 안에 격자 모양으로 조절점을 두고, 워프 종류(kind)가 정한 방향으로 조절점을 옮긴다.
- 거리 D 의 고리 위에는 "움직이지 않는" 닻 점을 둔다. TPS 가 이 점들을 지나는 매끄러운 변위장을 만든다.
- 변위에 falloff 를 곱한다: 부위 안 1, 거리 D 로 갈수록 부드럽게 0, 거리 D 이상은 정확히 0.
- 마지막으로 거리 D 이상의 픽셀은 원본을 그대로 복사한다 (AC-A8: 넓힌 부위 바깥은 한 픽셀도 안 바뀜).

변위의 뜻: 출력(p) = 입력(p - 변위(p)). 즉 변위 방향으로 내용이 움직인다.
(F0 의 draft_jaw_inward / draft_narrow_x 는 부호가 반대여서 내용이 바깥으로 움직였다. 여기서는 설명대로
 안쪽으로 움직이도록 부호를 고쳤다.)

워프 종류 (methods.json 의 "warp"[보이는 변화 id]):
- scale_y (P-03 입술): 부위 중심을 기준으로 위아래로 늘린다. amplitude_frac_of_region_height = 늘리는 비율.
- bridge_raise (P-06 콧대, 초안): 2-D 정면 사진에서는 콧대를 "높일" 수 없으므로, 콧대 부위의 내용을
  부위의 세로 중심선 쪽으로 조금 모은다. 콧대가 좁고 또렷해 보이게 하는 초안이다.
  amplitude_frac_of_region_width x 부위 너비 = 양 끝에서의 최대 이동(픽셀).
- jaw_inward (P-07 턱선, 초안): 턱선 띠의 내용을 얼굴 중심선(랜드마크 234 와 454 의 가운데) 쪽으로 옮긴다.
  amplitude_frac_of_region_width x 부위 너비 = 최대 이동(픽셀).
  top_taper_frac_of_region_height (선택): 띠 위쪽 끝에서 이 비율만큼 내려올 때까지 이동을 0 에서 부드럽게 키운다.

측면(profile) 워프 (methods.json 의 "profile_warp"[보이는 변화 id], 얼굴 입력의 "view" 가 "profile" 일 때).
측면 얼굴은 그림 오른쪽 가장자리를 향한다 (+x = 얼굴 앞쪽). 부위는 측면 부위를 오른쪽으로 넓힌 마스크다.
모두 초안이며, 자연스러워 보이는지는 튜닝(T12) 전까지 확인되지 않았다 (UNVERIFIED).
- bridge_outward (P-06 콧대): 콧대 내용을 +x(얼굴 앞, 배경 쪽)로 민다. 부위 세로 가운데에서 가장 많이,
  위아래 끝에서 0 (종 모양). amplitude_frac_of_region_width x 부위 너비 = 최대 이동(픽셀).
- lips_outward (P-03 입술): 입술 내용을 +x 로 민다. 모양과 크기 규칙은 bridge_outward 와 같다.
- jaw_angle_in (P-07 턱선): 턱선 띠의 내용을 얼굴 가운데(랜드마크 전체의 평균 위치) 쪽으로 옮긴다.
  띠의 뒤쪽(왼쪽, 턱 모서리 쪽)에서 많이, 앞쪽(오른쪽, 턱끝 쪽)으로 갈수록 0.
  top_taper_frac_of_region_height 는 정면 jaw_inward 와 같은 뜻 (귓불 쪽은 움직이지 않게).
"""
import cv2
import numpy as np

from .base import FRONT, PROFILE, Method, NotSupported, face_input_view

WARP_KINDS = ("scale_y", "bridge_raise", "jaw_inward")                    # 정면 워프
PROFILE_WARP_KINDS = ("bridge_outward", "lips_outward", "jaw_angle_in")    # 측면 워프 (초안)
ALL_WARP_KINDS = WARP_KINDS + PROFILE_WARP_KINDS
GRID_STEP = 12         # 조절점 격자 간격 (픽셀), F0 와 같음
RING_POINTS = 150      # 거리 D 고리 위 닻 점 수 (대략), F0 와 같음
EVAL_CHUNK = 8192      # TPS 계산을 이만큼씩 나눠서 해 메모리를 아낀다


# ---------------- thin-plate spline (numpy 만 씀) ----------------
def _tps_kernel(d):
    return np.where(d > 0, d ** 2 * np.log(d + 1e-12), 0.0)


def tps_fit(pts, vals, reg=1e-3):
    """pts (n,2), vals (n,k) -> tps_eval 용 계수."""
    n = len(pts)
    d = np.linalg.norm(pts[:, None] - pts[None], axis=2)
    K = _tps_kernel(d) + reg * np.eye(n)
    P = np.hstack([np.ones((n, 1)), pts])
    L = np.zeros((n + 3, n + 3))
    L[:n, :n], L[:n, n:], L[n:, :n] = K, P, P.T
    Y = np.vstack([vals, np.zeros((3, vals.shape[1]))])
    return np.linalg.solve(L, Y)


def tps_eval(pts, coef, q):
    """q (m,2) 위치에서 TPS 값을 계산한다. 큰 m 은 나눠서 계산한다."""
    n = len(pts)
    out = np.zeros((len(q), coef.shape[1]))
    for s in range(0, len(q), EVAL_CHUNK):
        qq = q[s:s + EVAL_CHUNK]
        d = np.linalg.norm(qq[:, None] - pts[None], axis=2)
        out[s:s + EVAL_CHUNK] = _tps_kernel(d) @ coef[:n] + np.hstack([np.ones((len(qq), 1)), qq]) @ coef[n:]
    return out


def falloff(dist, D):
    """부위 안 1, 부드럽게 줄어 거리 D 이상에서 정확히 0."""
    t = np.clip(1.0 - dist / D, 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ---------------- 워프 종류별 조절점 변위 ----------------
def _components(region):
    n, lab = cv2.connectedComponents(region.astype(np.uint8))
    return [(lab == i) for i in range(1, n)]


def _bbox(m):
    ys, xs = np.nonzero(m)
    return xs.min(), xs.max(), ys.min(), ys.max()


def _top_taper(region, warp, pts):
    """띠 위쪽 끝에서 0, top_taper_frac_of_region_height x 높이만큼 내려오면 1 (값이 없으면 모두 1)."""
    taper = float(warp.get("top_taper_frac_of_region_height") or 0.0)
    if taper <= 0:
        return np.ones(len(pts))
    ys = np.nonzero(region)[0]
    y_top, height = float(ys.min()), float(ys.max() - ys.min() + 1)
    t = np.clip((pts[:, 1] - y_top) / (taper * height), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def profile_displacements(kind, region, warp, pts, centre):
    """측면 워프의 조절점 변위 (n,2). centre = 측면 얼굴 가운데 (x, y) (jaw_angle_in 만 쓴다)."""
    out = np.zeros((len(pts), 2))
    ys, xs = np.nonzero(region)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    w, h = float(x1 - x0 + 1), float(y1 - y0 + 1)
    a = float(warp["amplitude_frac_of_region_width"]) * w
    if kind in ("bridge_outward", "lips_outward"):
        # 세로 위치 0..1 -> 종 모양 가중치 (가운데 1, 위아래 끝 0). 내용이 +x(얼굴 앞)로 움직인다
        t = np.clip((pts[:, 1] - y0) / h, 0.0, 1.0)
        out[:, 0] = a * np.sin(np.pi * t)
        return out
    # jaw_angle_in: 얼굴 가운데 쪽 방향(단위 벡터)으로, 턱 모서리(왼쪽) 많이, 턱끝(오른쪽) 0
    v = np.asarray(centre, dtype=np.float64)[None, :] - pts
    n = np.linalg.norm(v, axis=1, keepdims=True)
    n[n == 0] = 1.0
    back = np.clip((x1 - pts[:, 0]) / (0.5 * w), 0.0, 1.0)
    wgt = back * _top_taper(region, warp, pts)
    out[:] = a * wgt[:, None] * v / n
    return out


def control_displacements(kind, region, warp, pts, centre_x, centre=None):
    """조절점 pts (n,2) 마다 변위 (dx, dy) 픽셀. 변위 방향으로 내용이 움직인다. -> (n,2).

    centre: 측면 jaw_angle_in 에 쓰는 얼굴 가운데 (x, y). 정면 워프는 centre_x 만 쓴다.
    """
    out = np.zeros((len(pts), 2))
    if kind not in ALL_WARP_KINDS:
        raise ValueError("unknown warp kind " + str(kind))
    if kind in PROFILE_WARP_KINDS:
        return profile_displacements(kind, region, warp, pts, centre)
    if kind == "jaw_inward":
        # 띠 전체를 하나로 본다: 얼굴 중심선 쪽으로 (중심에서 멀수록 최대치까지)
        xs = np.nonzero(region)[1]
        span = float(xs.max() - xs.min() + 1)
        a = float(warp["amplitude_frac_of_region_width"]) * span
        off = pts[:, 0] - centre_x
        ramp = np.clip(np.abs(off) / (0.25 * span), 0.0, 1.0)
        # 띠 위쪽 끝(귀 높이)에서는 0 에서 시작해 아래로 갈수록 커진다: 귓불과 구레나룻 끝이 끌려가지 않게
        # (2026-11-18 연습 얼굴: 띠 위쪽까지 같은 양으로 옮기니 귓불과 구레나룻이 휘어 보였다)
        taper = float(warp.get("top_taper_frac_of_region_height") or 0.0)
        if taper > 0:
            ys = np.nonzero(region)[0]
            y_top, height = float(ys.min()), float(ys.max() - ys.min() + 1)
            t = np.clip((pts[:, 1] - y_top) / (taper * height), 0.0, 1.0)
            ramp = ramp * (t * t * (3 - 2 * t))
        out[:, 0] = -a * np.sign(off) * ramp
        return out
    for comp in _components(region):
        x0, x1, y0, y1 = _bbox(comp)
        w, h = float(x1 - x0 + 1), float(y1 - y0 + 1)
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        inside = comp[np.clip(pts[:, 1].round().astype(int), 0, comp.shape[0] - 1),
                      np.clip(pts[:, 0].round().astype(int), 0, comp.shape[1] - 1)]
        if not inside.any():
            continue
        p = pts[inside]
        if kind == "scale_y":
            # 부위 중심 기준 위아래로 늘리기 (아래쪽은 아래로, 위쪽은 위로)
            a = float(warp["amplitude_frac_of_region_height"])
            out[inside, 1] = a * (p[:, 1] - cy)
        else:  # bridge_raise
            # 부위의 세로 중심선 쪽으로 모으기 (콧대가 좁고 또렷해 보이게, 초안)
            a = float(warp["amplitude_frac_of_region_width"]) * w
            out[inside, 0] = -a * np.clip((p[:, 0] - cx) / (w / 2.0), -1.0, 1.0)
    return out


def displacement_field(region, dist, D, warp, centre_x, grid_step=GRID_STEP, centre=None):
    """(H,W,2) 변위장. 거리 D 이상은 정확히 0. -> (field, 조절점 수)."""
    H, W = region.shape
    field = np.zeros((H, W, 2), np.float32)
    ys, xs = np.nonzero(region)
    sel = (ys % grid_step == 0) & (xs % grid_step == 0)
    ctrl = np.stack([xs[sel], ys[sel]], 1).astype(np.float64)
    if len(ctrl) < 4:   # 부위가 아주 작으면 격자 대신 골고루 뽑는다
        step = max(1, len(xs) // 40)
        ctrl = np.stack([xs[::step], ys[::step]], 1).astype(np.float64)
    vals = control_displacements(warp["kind"], region, warp, ctrl, centre_x, centre)
    # 거리 D 고리 위의 "움직이지 않는" 닻 점 (스플라인이 멀리서 엉뚱하게 커지지 않게)
    ring = np.argwhere((dist >= D) & (dist < D + 1.5))
    ring = ring[::max(1, len(ring) // RING_POINTS)][:, ::-1].astype(np.float64)
    pts = np.vstack([ctrl, ring])
    allv = np.vstack([vals, np.zeros((len(ring), 2))])
    coef = tps_fit(pts, allv)
    zy, zx = np.nonzero(dist < D)
    q = np.stack([zx, zy], 1).astype(np.float64)
    d = tps_eval(pts, coef, q)
    wgt = falloff(dist[zy, zx], D)[:, None]
    field[zy, zx] = (d * wgt).astype(np.float32)
    field[dist >= D] = 0.0
    return field, len(ctrl)


def warp_image(img, field, dist, D):
    """변위장대로 이미지를 옮긴다. 거리 D 이상은 원본 픽셀을 그대로 복사한다."""
    H, W = img.shape[:2]
    gx, gy = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    out = cv2.remap(img, gx - field[..., 0], gy - field[..., 1], cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_REFLECT)
    keep = dist >= D
    out[keep] = img[keep]
    return out


class MethodA(Method):
    """방법 A. 같은 프로세스에서 돌고, 같은 입력이면 항상 같은 출력이다 (결정적)."""

    def prepare(self):
        self.prepared = True
        return {"model_id": "landmark_warp_tps", "quantization": None}

    def warp_for(self, visible_change_id, view=FRONT):
        """정면은 methods.json 의 "warp", 측면은 "profile_warp" 에서 이 보이는 변화의 워프를 찾는다."""
        key, kinds = ("profile_warp", PROFILE_WARP_KINDS) if view == PROFILE else ("warp", WARP_KINDS)
        warp = (self.entry.get(key) or {}).get(visible_change_id)
        if warp is None:
            raise NotSupported("method %s has no %s for %s" % (self.method_id, key, visible_change_id))
        if warp.get("kind") not in kinds:
            raise NotSupported("unknown warp kind %r for %s" % (warp.get("kind"), visible_change_id))
        return warp

    def generate(self, face_input, visible_change_id, visible_change, edit_prompt, seed):
        # 시드와 편집 프롬프트는 쓰지 않는다 (방법 A 는 결정적)
        view = face_input_view(face_input)
        warp = self.warp_for(visible_change_id, view)
        img = np.asarray(face_input["image"])
        lm = np.asarray(face_input["landmarks"], dtype=np.float64)
        # 부위 마스크와 거리 D 는 합성(compose)과 똑같은 규칙으로 만든다 (장면별 부위와 장면별 W)
        geo = self.geometry(face_input, visible_change)
        centre_x = (lm[234][0] + lm[454][0]) / 2.0
        centre = lm.mean(axis=0)   # 측면 얼굴 가운데 (jaw_angle_in 이 쓴다)
        field, n_ctrl = displacement_field(geo.region, geo.dist, geo.D, warp, centre_x, centre=centre)
        # 거리 D 이상의 픽셀은 원본 그대로 복사된다 (warp_image 안에서)
        out = warp_image(img, field, geo.dist, geo.D)
        self.last_notes = {"warp_kind": warp["kind"], "control_points": int(n_ctrl),
                           "draft": bool(warp.get("draft", False)), "view": view}
        return out


METHOD_CLASS = MethodA

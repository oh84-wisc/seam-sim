"""시뮬레이터 테스트 도우미. sim/을 sys.path에 넣어 `import simulator`가 되게 한다.

여기서 만드는 이미지와 데이터는 모두 가상(FICTIONAL)이다: 실제 얼굴도, 샘플 얼굴도 아니다.
모델을 읽지 않고, 네트워크도 쓰지 않는다. 테스트는 임시 폴더에만 쓴다.
"""
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIM_DIR = HERE.parent
REPO_ROOT = SIM_DIR.parent
if str(SIM_DIR) not in sys.path:
    sys.path.insert(0, str(SIM_DIR))

import numpy as np

FICTIONAL = "FICTIONAL synthetic test data: not a real face, not a sample face"


def synthetic_image(width=1024, height=1024, seed=0):
    """가상 테스트 이미지 (HxWx3 uint8): 부드러운 그라데이션 + 약한 잡음. 얼굴이 아니다."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:height, 0:width]
    base = np.stack([x * 255.0 / max(width - 1, 1),
                     y * 255.0 / max(height - 1, 1),
                     np.full((height, width), 128.0)], axis=2)
    noise = rng.integers(-8, 9, size=(height, width, 3))
    return np.clip(base + noise, 0, 255).astype(np.uint8)


def synthetic_face_shapes(size=1024, seed=0):
    """가상 '얼굴 모양' 그림: 회색 배경에 타원 하나 (실제 얼굴 아님). 라벨/합성 테스트용."""
    img = np.full((size, size, 3), 200, np.uint8)
    y, x = np.mgrid[0:size, 0:size]
    inside = ((x - size / 2) / (size * 0.21)) ** 2 + ((y - size / 2) / (size * 0.29)) ** 2 <= 1
    img[inside] = (170 + seed % 40, 140, 120)
    return img


def stub_landmarks():
    """478 x 2 가짜 랜드마크 (s3_support의 것을 그대로 쓴다). 쓸 때만 불러온다."""
    import s3_support
    return s3_support.stub_landmarks()


def make_temp_root(prefix="sim-test-"):
    """가상 데이터 루트로 쓸 임시 폴더를 만든다. 지우는 것은 호출한 쪽 책임 (remove_temp_root)."""
    root = Path(tempfile.mkdtemp(prefix=prefix))
    (root / "FICTIONAL.txt").write_text(FICTIONAL + "\n", encoding="utf-8")
    return root


def remove_temp_root(root):
    shutil.rmtree(root, ignore_errors=True)


@contextmanager
def temp_data_root(prefix="sim-test-"):
    """with temp_data_root() as root: ... 블록이 끝나면 폴더를 지운다."""
    root = make_temp_root(prefix)
    try:
        yield root
    finally:
        remove_temp_root(root)


def copy_config_dir(dst):
    """설정 파일 4개를 dst 폴더로 복사한다 (고친 사본 테스트용). dst를 돌려준다."""
    from simulator import config
    dst = Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for name in config.CONFIG_FILES.values():
        shutil.copy(SIM_DIR / name, dst / name)
    return dst


# ---------- 측면(profile) 가짜 랜드마크 (v2) ----------
# 정면 기준의 가짜 얼굴 점들 (가상 FICTIONAL, 실제 얼굴 아님). x 는 오른쪽이 +, y 는 아래가 +.
# 얼굴 중심 (512, 512), 반폭 212, 반높이 300. 깊이 z 는 카메라 쪽이 +.
_STUB_CX, _STUB_CY, _STUB_A, _STUB_B, _STUB_DEPTH = 512.0, 512.0, 212.0, 300.0, 150.0
# MediaPipe 얼굴 윤곽 순서 (10 = 이마 꼭대기, 시계 방향: 454 = 그림 오른쪽, 152 = 턱 끝, 234 = 그림 왼쪽)
_STUB_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377,
              152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
# 그림 왼쪽(= 사람의 오른쪽) 점의 정면 위치 (중심에서의 dx, dy). 거울 짝은 dx 부호만 바뀐다.
_STUB_RIGHT_SIDE = {
    # 오른눈 윗꺼풀(바깥 33 -> 안쪽 133)과 아랫꺼풀
    33: (-135, -60), 246: (-125, -70), 161: (-115, -76), 160: (-103, -79), 159: (-90, -80), 158: (-77, -79),
    157: (-65, -76), 173: (-55, -70), 133: (-45, -60),
    155: (-55, -52), 154: (-65, -48), 153: (-77, -46), 145: (-90, -45), 144: (-103, -46), 163: (-115, -48),
    7: (-125, -52),
    # 눈썹 아랫선(안쪽 55 -> 바깥 46)과 윗선(바깥 70 -> 안쪽 107)
    55: (-35, -100), 65: (-60, -105), 52: (-90, -108), 53: (-120, -105), 46: (-145, -100),
    70: (-150, -115), 63: (-120, -122), 105: (-90, -125), 66: (-60, -122), 107: (-35, -117),
    # 콧대 옆면과 콧볼
    122: (-18, -40), 196: (-18, -20), 3: (-18, 0), 51: (-20, 20),
    45: (-25, 50), 48: (-35, 62), 64: (-38, 70), 98: (-30, 78), 97: (-18, 82), 115: (-30, 45), 220: (-25, 30),
    # 입술 (입꼬리 61)
    61: (-70, 150), 185: (-58, 140), 40: (-45, 133), 39: (-30, 129), 37: (-15, 127),
    146: (-58, 160), 91: (-45, 168), 181: (-30, 174), 84: (-15, 178),
    # 볼
    116: (-170, -20), 117: (-150, -25), 118: (-125, -28), 119: (-100, -25), 120: (-75, -20), 47: (-30, 0),
    142: (-40, 30), 203: (-50, 70), 206: (-60, 90), 216: (-80, 110), 192: (-120, 120), 213: (-160, 100),
    147: (-170, 60), 123: (-180, 20),
}
_STUB_LEFT_OF = {   # 사람의 오른쪽 점 -> 왼쪽 거울 짝 (MediaPipe 짝 번호)
    33: 263, 246: 466, 161: 388, 160: 387, 159: 386, 158: 385, 157: 384, 173: 398, 133: 362,
    155: 382, 154: 381, 153: 380, 145: 374, 144: 373, 163: 390, 7: 249,
    55: 285, 65: 295, 52: 282, 53: 283, 46: 276, 70: 300, 63: 293, 105: 334, 66: 296, 107: 336,
    122: 351, 196: 419, 3: 248, 51: 281, 45: 275, 48: 278, 64: 294, 98: 327, 97: 326, 115: 344, 220: 440,
    61: 291, 185: 409, 40: 270, 39: 269, 37: 267, 146: 375, 91: 321, 181: 405, 84: 314,
    116: 345, 117: 346, 118: 347, 119: 348, 120: 349, 47: 277, 142: 371, 203: 423, 206: 426, 216: 436,
    192: 416, 213: 433, 147: 376, 123: 352,
}
# 가운데 선 점 (dy, 앞으로 더 나온 정도). 코끝(1)이 가장 앞으로 나와 있다.
_STUB_MIDLINE = {151: (-200, 0), 9: (-120, 0), 8: (-95, 2), 168: (-80, 10), 6: (-50, 20), 197: (-20, 30),
                 195: (10, 40), 5: (35, 50), 4: (50, 60), 1: (60, 70), 2: (75, 50), 19: (78, 42), 94: (80, 40),
                 0: (127, 25), 13: (140, 20), 14: (150, 20), 17: (178, 25)}


def _stub_front_3d():
    """정면 가짜 얼굴 점 478개의 (dx, dy, z). 깊이는 세로 원기둥 모양 + 코·입술 돌출."""
    rng = np.random.default_rng(478)
    pts = np.zeros((478, 3))
    # 나머지 점: 얼굴 안쪽 아무 곳 (고정 시드라 언제나 같다)
    pts[:, 0] = rng.uniform(-0.75, 0.75, 478) * _STUB_A
    pts[:, 1] = rng.uniform(-0.75, 0.75, 478) * _STUB_B
    n = len(_STUB_OVAL)
    for i, idx in enumerate(_STUB_OVAL):
        a = -np.pi / 2 + 2 * np.pi * i / n          # 10 이 맨 위에서 시작
        pts[idx, :2] = (_STUB_A * np.cos(a), _STUB_B * np.sin(a))
    pts[234, :2], pts[454, :2] = (-_STUB_A, 0.0), (_STUB_A, 0.0)
    pts[10, :2], pts[152, :2] = (0.0, -_STUB_B), (0.0, _STUB_B)
    for idx, (dx, dy) in _STUB_RIGHT_SIDE.items():
        pts[idx, :2] = (dx, dy)
        pts[_STUB_LEFT_OF[idx], :2] = (-dx, dy)
    bump = np.zeros(478)
    for idx, (dy, extra) in _STUB_MIDLINE.items():
        pts[idx, :2] = (0.0, dy)
        bump[idx] = extra
    for idx in (61, 185, 40, 39, 37, 146, 91, 181, 84):     # 입술은 조금 앞으로
        bump[idx] = bump[_STUB_LEFT_OF[idx]] = 15
    # 깊이: 가운데가 가장 앞(+), 양 옆 끝(234, 454)은 0
    pts[:, 2] = _STUB_DEPTH * np.sqrt(np.clip(1 - (pts[:, 0] / _STUB_A) ** 2, 0, 1)) + bump
    return pts


def stub_profile_landmarks(turn=1.0, mirrored=False):
    """478 x 2 가짜 측면 랜드마크 (가상 FICTIONAL: 실제 얼굴도 샘플 얼굴도 아니다).

    turn: 고개를 돌린 정도. 1.0 = 90도 측면, 0.0 = 정면, 0.1 = 아주 조금만 돌림.
          사람이 자기 왼쪽으로 돌아서 코가 그림 오른쪽 가장자리를 향한다 (사람의 오른쪽 면이 보인다).
    mirrored: True 면 좌우를 뒤집는다 (코가 왼쪽을 향함 = 방향이 틀린 측면).
    코끝(1)은 234 와 454 의 가운데보다 오른쪽 멀리 (mirrored 면 왼쪽 멀리) 있다.
    """
    pts = _stub_front_3d()
    th = float(turn) * np.pi / 2
    # 세로축으로 돌린 뒤 정면에서 본 모습: x' = dx cos + z sin (z 가 클수록 오른쪽으로 간다)
    x = _STUB_CX + pts[:, 0] * np.cos(th) + pts[:, 2] * np.sin(th)
    y = _STUB_CY + pts[:, 1]
    if mirrored:
        x = 2 * _STUB_CX - x
    return np.stack([x, y], axis=1)

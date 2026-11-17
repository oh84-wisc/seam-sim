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

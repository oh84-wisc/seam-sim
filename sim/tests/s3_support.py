"""테스트용 가짜 랜드마크 도우미 (실제 얼굴 이미지 없이 geometry 계산만 검사한다)."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import numpy as np

import f0lib

STUB_PROC = {"region": {"form": "polygons", "parts": [[1, 2, 3, 4]]}, "prompt": "stub prompt", "b2_feather_frac_of_W": 0.03}


def stub_landmarks():
    """478 x 2 가짜 랜드마크: 234, 454, 얼굴 윤곽 인덱스, 1~4번(영역 모서리)만 의미가 있다."""
    lm = np.zeros((478, 2))
    n = len(f0lib.FACE_OVAL)
    for i, idx in enumerate(f0lib.FACE_OVAL):
        a = 2 * np.pi * i / n
        lm[idx] = (512 + 212 * np.cos(a), 512 + 300 * np.sin(a))
    lm[234], lm[454] = (300, 512), (724, 512)
    lm[1], lm[2], lm[3], lm[4] = (450, 450), (560, 450), (560, 560), (450, 560)
    return lm

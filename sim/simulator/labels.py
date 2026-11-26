"""라벨 띠: 이미지 아래에 어두운 띠를 덧붙이고, strings.json의 두 줄(한국어, 영어)을 쓴다.

F0 f0lib.make_strip / add_label 로직을 옮겨 왔다 (import 하지 않음).
- 원래 이미지의 행(row)은 한 픽셀도 바꾸지 않는다. 띠는 그 아래에 붙는다.
- 띠 높이는 이미지 크기와 상관없이 항상 STRIP_H 이다. 그래서 같은 크기의
  예시 그림(result)과 원본(original)은 라벨을 붙인 뒤에도 크기가 같다.
- 문장은 코드에 쓰지 않고 strings.json의 label.<kind> 에서 읽는다.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import config, paths

# 라벨 종류 -> strings.json 키
LABEL_KINDS = ("result", "original", "overlay")
# 실제 사진(real 얼굴)의 원본 라벨 (ADR 0017). strings.json 에서 이 키만 모양이 다르다:
# ko 와 en 에 각각 글자 하나 ("label.real_original"). 띠의 두 줄은 (ko 글자, en 글자) 로 만든다.
REAL_ORIGINAL = "real_original"
PLAIN_LABEL_KINDS = (REAL_ORIGINAL,)

FONT_PATH = paths.MODELS_DIR / "fonts_dl" / "NotoSansKR[wght].ttf"
STRIP_H = 80              # 띠 높이 (픽셀), 모든 이미지에 같다
STRIP_BG = (24, 24, 28)   # 띠 배경색
STRIP_FG = (245, 245, 245)  # 글자색
FONT_PX = 22              # 글자 크기 (스펙: 20 px 이상)
FONT_WEIGHT = 500
MARGIN_X = 12             # 왼쪽 여백; 오른쪽도 같은 여백을 남겨야 한다
LINE_Y = (8, 42)          # 첫째 줄, 둘째 줄의 y 위치 (F0: 8 + i*34)


class LabelTooWide(ValueError):
    """한 줄이 띠 폭 안에 들어가지 않을 때."""


def label_key(kind):
    if kind not in LABEL_KINDS + PLAIN_LABEL_KINDS:
        raise ValueError("unknown label kind %r (expected one of %s)"
                         % (kind, ", ".join(LABEL_KINDS + PLAIN_LABEL_KINDS)))
    return "label." + kind


def label_lines(kind, strings=None):
    """kind -> (한국어 줄, 영어 줄).

    보통 라벨: strings.json 의 ko.label.<kind> 가 [ko, en] 두 요소 리스트다.
    실제 사진 원본 라벨(real_original): ko.label.real_original 과 en.label.real_original 이 각각 글자 하나라서,
    한국어 줄은 ko 쪽, 영어 줄은 en 쪽에서 가져온다.
    """
    if strings is None:
        strings = config.load_strings()
    key = label_key(kind)
    if kind in PLAIN_LABEL_KINDS:
        # 두 언어의 글자 하나씩을 모아 두 줄을 만든다
        ko = strings.get("ko", {}).get(key)
        en = strings.get("en", {}).get(key)
        if not (isinstance(ko, str) and ko and isinstance(en, str) and en):
            raise ValueError("strings.json: ko.%s and en.%s must both be non-empty strings" % (key, key))
        return ko, en
    v = strings.get("ko", {}).get(key)
    if not (isinstance(v, list) and len(v) == 2 and all(isinstance(s, str) and s for s in v)):
        raise ValueError("strings.json: ko.%s must be a two-element [ko line, en line] list" % key)
    return v[0], v[1]


def load_font(font_path=None):
    """Noto Sans KR 글꼴을 읽는다. 파일이 없으면 FileNotFoundError (조용히 넘어가지 않는다)."""
    p = Path(font_path) if font_path is not None else FONT_PATH
    if not p.is_file():
        raise FileNotFoundError("label font not found: %s" % p)
    f = ImageFont.truetype(str(p), FONT_PX)
    try:
        f.set_variation_by_axes([FONT_WEIGHT])
    except Exception:  # 가변 글꼴을 못 다루는 FreeType이면 기본 굵기로 둔다
        pass
    return f


def make_strip(width, lines, font=None, font_path=None):
    """폭 width의 띠 (STRIP_H x width x 3 uint8)에 두 줄을 쓴다. 줄이 너무 길면 LabelTooWide."""
    if font is None:
        font = load_font(font_path)
    strip = Image.new("RGB", (int(width), STRIP_H), STRIP_BG)
    d = ImageDraw.Draw(strip)
    for y, line in zip(LINE_Y, lines):
        w = d.textlength(line, font=font)
        if w > width - 2 * MARGIN_X:
            raise LabelTooWide("label line too wide for strip: %r (%.0f px of %d)" % (line, w, width))
        d.text((MARGIN_X, y), line, font=font, fill=STRIP_FG)
    return np.asarray(strip, dtype=np.uint8)


def add_label(image, kind, strings=None, font_path=None, font=None):
    """이미지 아래에 label.<kind> 띠를 붙인다.

    image: HxWx3 uint8 RGB 배열 (또는 PIL 이미지).
    -> (labelled, (ko_line, en_line))
       labelled: (H + STRIP_H) x W x 3 uint8. 위쪽 H행은 입력과 똑같다.
    """
    img = np.asarray(image.convert("RGB")) if isinstance(image, Image.Image) else np.asarray(image)
    if img.ndim != 3 or img.shape[2] != 3 or img.dtype != np.uint8:
        raise ValueError("image must be HxWx3 uint8, got %s %s" % (img.shape, img.dtype))
    lines = label_lines(kind, strings)
    strip = make_strip(img.shape[1], lines, font=font, font_path=font_path)
    # 원래 행은 그대로 두고, 띠를 아래에 이어 붙인다
    out = np.concatenate([img, strip], axis=0)
    return out, lines

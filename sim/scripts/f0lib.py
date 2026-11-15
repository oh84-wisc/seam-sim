"""Shared helpers for the F0 spike (throwaway). Faces used here are AI-generated.

Labeling rule (spec 8.1): a dark strip is APPENDED below the image; the top rows stay pixel-identical.
All visible label text comes from strings.json (no hard-coded sentences).
"""
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]          # .../f0
DATA = ROOT / "data"
RAW = DATA / "raw"
LABELED = DATA / "labeled"
MASKS = DATA / "masks"
OVERLAYS = DATA / "overlays"
FONT_PATH = ROOT / "models" / "fonts_dl" / "NotoSansKR[wght].ttf"
LANDMARKER_PATH = ROOT / "models" / "mediapipe" / "face_landmarker.task"

STRIP_H = 80
STRIP_BG = (24, 24, 28)
STRIP_FG = (245, 245, 245)
FONT_PX = 22            # spec: text height at least 20 px
FONT_WEIGHT = 500


def load_json(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def strings(lang="ko"):
    return load_json("strings.json")[lang]


# ---------- label strip ----------
def _font():
    f = ImageFont.truetype(str(FONT_PATH), FONT_PX)
    try:
        f.set_variation_by_axes([FONT_WEIGHT])
    except Exception:  # FreeType without variation support: default weight is fine
        pass
    return f


def label_lines(kind):
    """kind in {'original','result','overlay'} -> (korean_line, english_line) from strings.json."""
    return tuple(strings("ko")["label." + kind])


def make_strip(width, kind):
    strip = Image.new("RGB", (width, STRIP_H), STRIP_BG)
    d = ImageDraw.Draw(strip)
    f = _font()
    ko, en = label_lines(kind)
    for i, line in enumerate((ko, en)):
        w = d.textlength(line, font=f)
        if w > width - 24:
            raise ValueError("label line too wide for strip: %r (%.0f px of %d)" % (line, w, width))
        d.text((12, 8 + i * 34), line, font=f, fill=STRIP_FG)
    return strip


def add_label(img, kind):
    """Append the label strip below img (PIL RGB). The original rows are untouched."""
    img = img.convert("RGB")
    strip = make_strip(img.width, kind)
    out = Image.new("RGB", (img.width, img.height + STRIP_H))
    out.paste(img, (0, 0))
    out.paste(strip, (0, img.height))
    return out


def font_missing_glyphs(chars):
    from fontTools.ttLib import TTFont
    cmap = TTFont(str(FONT_PATH)).getBestCmap()
    return sorted({c for c in chars if not c.isspace() and ord(c) not in cmap})


# ---------- landmarks ----------
_LM = None


def landmarker():
    global _LM
    if _LM is None:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions
        opts = FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(LANDMARKER_PATH)),
            num_faces=1, min_face_detection_confidence=0.5)
        _LM = FaceLandmarker.create_from_options(opts)
    return _LM


def detect(img_rgb):
    """img_rgb: HxWx3 uint8. Returns (478,2) float pixel landmarks, or None if no face."""
    import mediapipe as mp
    h, w = img_rgb.shape[:2]
    res = landmarker().detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(img_rgb)))
    if not res.face_landmarks:
        return None
    lm = res.face_landmarks[0]
    return np.array([[p.x * w, p.y * h] for p in lm], dtype=np.float64)


def face_width(lm):
    """W = horizontal distance between landmarks 234 and 454 (spec 7.3)."""
    return float(abs(lm[454][0] - lm[234][0]))


FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378,
             400, 377, 152, 148, 176, 149, 150, 136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]


def oval_polygon(lm):
    return lm[FACE_OVAL]


# ---------- regions ----------
def region_polygons(lm, proc):
    """Return a list of float polygons (Nx2) forming the region of procedure dict `proc` (procedures.json entry)."""
    r = proc["region"]
    form = r["form"]
    if form == "polygons":
        return [lm[p] for p in r["parts"]]
    if form == "hull":
        pts = lm[r["indices"]].astype(np.float32)
        return [cv2.convexHull(pts).reshape(-1, 2).astype(np.float64)]
    if form == "band":
        outer = lm[r["polyline"]]
        centre = oval_polygon(lm).mean(axis=0)
        bw = r["width_frac_W"] * face_width(lm)
        v = centre - outer
        v = v / np.linalg.norm(v, axis=1, keepdims=True)
        inner = outer + v * bw
        return [np.vstack([outer, inner[::-1]])]
    raise ValueError("unknown region form " + form)


def region_mask(lm, proc, size=1024):
    m = np.zeros((size, size), np.uint8)
    for poly in region_polygons(lm, proc):
        cv2.fillPoly(m, [np.round(poly).astype(np.int32)], 255)
    return m


def polygon_mask(poly, size=1024):
    m = np.zeros((size, size), np.uint8)
    cv2.fillPoly(m, [np.round(poly).astype(np.int32)], 255)
    return m

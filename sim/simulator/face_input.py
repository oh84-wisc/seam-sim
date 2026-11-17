"""얼굴 입력(face input) 만들기 (ADR-0002): 정사각형 이미지 + 랜드마크 478개.

순서:
1. 원본 파일 바이트의 SHA-256 을 등록부에서 찾는다. 없거나 승인되지 않았으면 not_registered.
2. 가운데를 정사각형으로 자르고(centre crop) 설정 크기(face_input_size, 1024)로 줄이거나 늘린다.
3. 주입된 검출기(detector)로 얼굴을 찾는다. 0개 -> no_face, 2개 이상 -> multiple_faces.
4. 정면 검사: 코끝(1번) x 가 234 번과 454 번의 가운데에서 W 의 몇 % 떨어졌는지. 한계를 넘으면 not_frontal.
5. 통과하면 face_inputs/<face id>/ 에 이미지와 랜드마크를 저장한다.

검출기는 "정사각형 RGB 이미지 -> [478 x 2 픽셀 좌표 배열, ...]" 함수다.
테스트는 가짜 검출기를 넣으므로 mediapipe 를 읽지 않는다. 진짜 검출기는 make_mediapipe_detector() 가
함수 안에서만 mediapipe 를 import 한다.
결과의 reason 은 코드만 담는다 (문장은 strings.json 의 reason.* 키).
"""
import json
import os
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from simulator import paths, regions, registry
from simulator.config import LANDMARK_COUNT

OK = "ok"
REJECTED = "rejected"
NO_FACE = "no_face"
MULTIPLE_FACES = "multiple_faces"
NOT_FRONTAL = "not_frontal"
NOT_REGISTERED = "not_registered"

IMAGE_FILE = "image.png"
LANDMARKS_FILE = "landmarks.json"
META_FILE = "meta.json"
FORMAT_VERSION = 1

NOSE_TIP = 1
LEFT_CHEEK = 234
RIGHT_CHEEK = 454
MEDIAPIPE_FOLDER = "mediapipe"


# ---------------- 이미지 ----------------
def read_rgb(path):
    """이미지 파일 -> 높이 x 너비 x 3 uint8 (RGB)."""
    with Image.open(path) as im:
        return np.array(im.convert("RGB"), dtype=np.uint8)


def centre_crop_square(img):
    """가운데를 기준으로 짧은 변 길이의 정사각형으로 자른다."""
    h, w = img.shape[:2]
    side = min(h, w)
    top = (h - side) // 2
    left = (w - side) // 2
    return img[top:top + side, left:left + side]


def square_image(img, size):
    """가운데 정사각형 자르기 -> size x size 로 크기 바꾸기."""
    sq = centre_crop_square(np.asarray(img, dtype=np.uint8))
    if sq.shape[0] == size:
        return np.ascontiguousarray(sq)
    return np.array(Image.fromarray(sq).resize((size, size), Image.LANCZOS), dtype=np.uint8)


# ---------------- 정면 검사 ----------------
def frontal_offset_frac_W(lm):
    """코끝 x 가 234/454 가운데에서 떨어진 거리 / W. W 가 0 이면 무한대."""
    lm = np.asarray(lm, dtype=np.float64)
    W = regions.face_width(lm)
    if W <= 0:
        return float("inf")
    mid = (lm[LEFT_CHEEK][0] + lm[RIGHT_CHEEK][0]) / 2.0
    return float(abs(lm[NOSE_TIP][0] - mid) / W)


def _as_landmarks(a):
    """검출기 결과 하나를 (478, 2) 실수 배열로 바꾸고 모양을 확인한다."""
    arr = np.asarray(a, dtype=np.float64)
    if arr.shape != (LANDMARK_COUNT, 2) or not np.all(np.isfinite(arr)):
        raise ValueError("detector must return %d x 2 finite landmark arrays, got shape %s"
                         % (LANDMARK_COUNT, arr.shape))
    return arr


def _result(status, reason=None, face_id=None, sha=None, size=None, faces_found=None,
            offset=None, W=None, region_checks=None, written=False, folder=None):
    """얼굴 입력 결과의 모양 (모든 함수가 같은 모양을 돌려준다)."""
    return {"status": status, "reason": reason, "face_id": face_id, "image_sha256": sha,
            "size": size, "faces_found": faces_found, "frontal_offset_frac_W": offset, "W": W,
            "regions": region_checks, "written": written,
            "dir": str(folder) if folder is not None else None,
            "image_path": str(Path(folder) / IMAGE_FILE) if folder is not None else None,
            "landmarks_path": str(Path(folder) / LANDMARKS_FILE) if folder is not None else None}


def _prepare(image_path, reg, detector, config, visible_changes):
    """검사만 한다 (아무것도 쓰지 않는다). -> (결과 dict, 정사각형 이미지 또는 None, 랜드마크 또는 None)."""
    size = int(config["face_input_size"])
    # 1. 등록 확인: 원본 파일 바이트의 해시 (등록부가 파일 해시를 저장하므로)
    sha = registry.sha256_of_file(image_path)
    entry = registry.registered_face(reg, sha)
    if entry is None:
        return _result(REJECTED, NOT_REGISTERED, sha=sha, size=size), None, None
    face_id = entry["id"]
    # 2. 가운데 정사각형 + 크기 맞추기
    sq = square_image(read_rgb(image_path), size)
    # 3. 얼굴 찾기
    found = [_as_landmarks(a) for a in (detector(sq) or [])]
    if len(found) == 0:
        return _result(REJECTED, NO_FACE, face_id, sha, size, 0), sq, None
    if len(found) > 1:
        return _result(REJECTED, MULTIPLE_FACES, face_id, sha, size, len(found)), sq, None
    lm = found[0]
    # 4. 정면 검사
    off = frontal_offset_frac_W(lm)
    W = regions.face_width(lm)
    if off > float(config["frontal_limit_frac_W"]):
        return _result(REJECTED, NOT_FRONTAL, face_id, sha, size, 1, off, W), sq, lm
    # 5. 부위 면적 검사 (얼굴 전체를 거절하지 않고, 변화별로 표시만 한다)
    checks = regions.check_face_regions(visible_changes, lm, size) if visible_changes else None
    return _result(OK, None, face_id, sha, size, 1, off, W, checks), sq, lm


def check_face_input(image_path, reg, detector, config, visible_changes=None):
    """검사만 하는 경로 (intake --check 용): 등록, 검출, 정면, 부위 면적. 파일을 쓰지 않는다."""
    res, _, _ = _prepare(image_path, reg, detector, config, visible_changes)
    return res


def _atomic_write_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _png_bytes(img):
    import io
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, format="PNG")
    return buf.getvalue()


def make_face_input(image_path, reg, detector, config, root=None, visible_changes=None):
    """얼굴 입력을 만든다. 통과하면 face_inputs/<face id>/ 에 저장하고, 거절이면 아무것도 쓰지 않는다.

    reg: registry.validate_registry / load_registry 결과. config: config.load_settings 결과.
    -> _result 모양의 dict: status "ok" | "rejected", reason None | 코드, face_id, image_sha256, size,
       faces_found, frontal_offset_frac_W, W, regions ({vc id: regions.check_region 결과} 또는 None),
       written, dir, image_path, landmarks_path.
    """
    res, sq, lm = _prepare(image_path, reg, detector, config, visible_changes)
    if res["status"] != OK:
        return res
    folder = paths.face_input_dir(res["face_id"], root)
    folder.mkdir(parents=True, exist_ok=True)
    # 이미지 (PNG), 랜드마크 (JSON, 픽셀 좌표), 메타 정보를 저장한다
    _atomic_write_bytes(folder / IMAGE_FILE, _png_bytes(sq))
    _atomic_write_bytes(folder / LANDMARKS_FILE, json.dumps(
        {"count": LANDMARK_COUNT, "size": res["size"], "landmarks": lm.tolist()}).encode("utf-8"))
    meta = {"format_version": FORMAT_VERSION, "face_id": res["face_id"], "image_sha256": res["image_sha256"],
            "source_file": Path(image_path).name, "size": res["size"], "W": res["W"],
            "frontal_offset_frac_W": res["frontal_offset_frac_W"], "regions": res["regions"]}
    _atomic_write_bytes(folder / META_FILE, json.dumps(meta, indent=2).encode("utf-8"))
    out = _result(OK, None, res["face_id"], res["image_sha256"], res["size"], 1,
                  res["frontal_offset_frac_W"], res["W"], res["regions"], True, folder)
    return out


def face_input_exists(face_id, root=None):
    folder = paths.face_input_dir(face_id, root)
    return (folder / IMAGE_FILE).is_file() and (folder / LANDMARKS_FILE).is_file()


def load_face_input(face_id, root=None):
    """저장된 얼굴 입력을 읽는다. 없으면 FileNotFoundError.

    -> {"face_id", "image": 크기 x 크기 x 3 uint8 RGB, "landmarks": (478, 2) float64,
        "size": int, "meta": dict, "dir", "image_path", "landmarks_path"}
    """
    folder = paths.face_input_dir(face_id, root)
    img_p, lm_p, meta_p = folder / IMAGE_FILE, folder / LANDMARKS_FILE, folder / META_FILE
    if not img_p.is_file() or not lm_p.is_file():
        raise FileNotFoundError("no face input for %s in %s" % (face_id, folder))
    img = read_rgb(img_p)
    lm = _as_landmarks(json.loads(lm_p.read_text(encoding="utf-8"))["landmarks"])
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.is_file() else {}
    return {"face_id": face_id, "image": img, "landmarks": lm, "size": int(img.shape[0]), "meta": meta,
            "dir": str(folder), "image_path": str(img_p), "landmarks_path": str(lm_p)}


# ---------------- 진짜 검출기 (MediaPipe) ----------------
def find_landmarker_model(models_root=None):
    """sim/models/mediapipe 안의 .task 파일. 없으면 FileNotFoundError."""
    folder = paths.model_dir(MEDIAPIPE_FOLDER, models_root)
    tasks = sorted(folder.glob("*.task")) if folder.is_dir() else []
    if not tasks:
        raise FileNotFoundError("no .task file in %s" % folder)
    return tasks[0]


def make_mediapipe_detector(config, model_path=None):
    """MediaPipe Face Landmarker 로 검출기 함수를 만든다. 이 함수를 부를 때만 mediapipe 를 import 한다.

    num_faces = config["detector_max_faces"] (2): 두 얼굴을 찾아야 multiple_faces 로 거절할 수 있다.
    -> detector(정사각형 RGB 이미지) -> [(478, 2) 픽셀 좌표 배열, ...]
    """
    import mediapipe as mp  # 늦은 import: 테스트는 이 함수를 부르지 않는다
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions

    p = Path(model_path) if model_path is not None else find_landmarker_model()
    opts = FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(p)),
                                 num_faces=int(config["detector_max_faces"]),
                                 min_face_detection_confidence=0.5)
    lmk = FaceLandmarker.create_from_options(opts)

    def detect(img_rgb):
        h, w = img_rgb.shape[:2]
        res = lmk.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(img_rgb)))
        out = []
        for face in res.face_landmarks or []:
            # 0~1 비율 좌표를 픽셀 좌표로 바꾼다
            out.append(np.array([[q.x * w, q.y * h] for q in face], dtype=np.float64))
        return out

    return detect

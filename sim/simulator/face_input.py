"""얼굴 입력(face input) 만들기 (ADR-0002, ADR-0006): 장면(view)마다 정사각형 이미지 + 랜드마크 478개.

얼굴 하나에는 장면이 둘 있다: 정면(front)과 90도 측면(profile, 얼굴이 그림 오른쪽 가장자리를 향함).
장면마다 따로 얼굴 입력을 만든다: face_inputs/<face id>/<view>/{image.png, landmarks.json, meta.json}.

순서 (장면 하나):
1. 원본 파일 바이트의 SHA-256 을 등록부에서 찾는다. 승인된 얼굴의 "그 장면" 해시와 같아야 한다.
   없거나, 승인되지 않았거나, 다른 장면의 해시이면 (예: 정면 그림을 측면으로 줌) not_registered.
2. 가운데를 정사각형으로 자르고(centre crop) 설정 크기(face_input_size, 1024)로 줄이거나 늘린다.
3. 주입된 검출기(detector)로 얼굴을 찾는다. 0개 -> no_face, 2개 이상 -> multiple_faces.
4. 장면 검사 (offset = x(코끝 1) - (x234 + x454) / 2):
   - 정면: |offset| / W <= frontal_limit_frac_W 이면 통과, 아니면 not_frontal. W = |x454 - x234| (그대로).
   - 측면: 측면에서는 234 와 454 가 겹치지는 않지만 얼굴의 절반 정도만 덮고, 고개를 돌린 정도에 따라
     |x454 - x234| 가 달라진다 (진짜 측면 세 장에서 159~181 px, 전체 폭은 327~352 px). 그래서 안정된 너비가
     아니므로, 랜드마크 478 개 전체의 가로 폭 span = max x - min x 로 나눈다.
       offset / span >= profile_limit_frac             -> 통과 (코가 오른쪽 가장자리를 향한 측면)
       offset < 0 이고 |offset| / span >= profile_limit_frac -> wrong_direction (왼쪽을 향함, 좌우 뒤집힘)
       그 밖 (덜 돌아감, 정면, 3/4 측면)              -> not_profile
     이 정의와 profile_limit_frac 값은 2026-11-19 에 진짜 측면 세 장(face-02, -05, -06)으로 재서 정했다 (T12).
     (simulator_config.json 의 _profile_W_note, _profile_limit_note 가 여기를 가리킨다.)
5. 통과하면 face_inputs/<face id>/<view>/ 에 이미지와 랜드마크를 저장한다. 부위 면적 검사는 장면별 범위로 한다
   (측면은 넓힌 부위, regions.view_mask).

검출기는 "정사각형 RGB 이미지 -> [478 x 2 픽셀 좌표 배열, ...]" 함수다.
테스트는 가짜 검출기를 넣으므로 mediapipe 를 읽지 않는다. 진짜 검출기는 make_mediapipe_detector() 가
함수 안에서만 mediapipe 를 import 한다.
결과의 reason 은 코드만 담는다 (문장은 strings.json 의 reason.* 키).
"""
import json
import os
import re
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
NOT_PROFILE = "not_profile"
WRONG_DIRECTION = "wrong_direction"
FRONT = "front"
PROFILE = "profile"
VIEWS = (FRONT, PROFILE)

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


# ---------------- 측면 검사 ----------------
def profile_span(lm):
    """측면 너비: 랜드마크 478 개 전체의 가로 폭 (max x - min x). regions.face_width(lm, "profile") 와 같다."""
    return regions.face_width(lm, PROFILE)


def profile_offset_frac(lm):
    """부호 있는 값: (코끝 x - 234/454 가운데 x) / 전체 가로 폭. + 는 코가 오른쪽을 향함. 폭이 0 이면 0."""
    lm = np.asarray(lm, dtype=np.float64)
    span = profile_span(lm)
    if span <= 0:
        return 0.0
    mid = (lm[LEFT_CHEEK][0] + lm[RIGHT_CHEEK][0]) / 2.0
    return float((lm[NOSE_TIP][0] - mid) / span)


def profile_reason(offset_frac, limit):
    """측면 검사 결과: None (통과) | 'wrong_direction' | 'not_profile'."""
    if offset_frac >= limit:
        return None
    if offset_frac < 0 and -offset_frac >= limit:
        return WRONG_DIRECTION
    return NOT_PROFILE


def view_check(lm, view, config):
    """장면 검사. -> (reason 또는 None, 검사에 쓴 offset 값).

    정면: offset 은 |offset| / W (frontal_offset_frac_W). 측면: 부호 있는 offset / span (profile_offset_frac).
    """
    if view == PROFILE:
        off = profile_offset_frac(lm)
        return profile_reason(off, float(config["profile_limit_frac"])), off
    off = frontal_offset_frac_W(lm)
    return (NOT_FRONTAL if off > float(config["frontal_limit_frac_W"]) else None), off


def _check_view(view):
    if view not in VIEWS:
        raise ValueError("unknown view %r; only %s" % (view, list(VIEWS)))


def _as_landmarks(a):
    """검출기 결과 하나를 (478, 2) 실수 배열로 바꾸고 모양을 확인한다."""
    arr = np.asarray(a, dtype=np.float64)
    if arr.shape != (LANDMARK_COUNT, 2) or not np.all(np.isfinite(arr)):
        raise ValueError("detector must return %d x 2 finite landmark arrays, got shape %s"
                         % (LANDMARK_COUNT, arr.shape))
    return arr


def _result(status, reason=None, face_id=None, sha=None, size=None, faces_found=None,
            offset=None, W=None, region_checks=None, written=False, folder=None, view=FRONT):
    """얼굴 입력 결과의 모양 (모든 함수가 같은 모양을 돌려준다).

    offset_frac: 장면 검사 값 (정면 |offset|/W, 측면 부호 있는 offset/span). frontal_offset_frac_W 는
    정면일 때만 같은 값, 측면이면 None.
    """
    return {"status": status, "reason": reason, "view": view, "face_id": face_id, "image_sha256": sha,
            "size": size, "faces_found": faces_found,
            "frontal_offset_frac_W": offset if view == FRONT else None,
            "offset_frac": offset, "W": W,
            "regions": region_checks, "written": written,
            "dir": str(folder) if folder is not None else None,
            "image_path": str(Path(folder) / IMAGE_FILE) if folder is not None else None,
            "landmarks_path": str(Path(folder) / LANDMARKS_FILE) if folder is not None else None}


def check_landmarks(lm, view, config, visible_changes=None):
    """이미 찾은 랜드마크 한 벌의 장면 검사 + 부위 면적 검사 (intake --check 와 _prepare 가 같이 쓴다).

    -> {"reason": None | 'not_frontal' | 'not_profile' | 'wrong_direction', "offset_frac": float, "W": float,
        "regions": {vc id: regions.check_region 결과} | None (거절이거나 visible_changes 가 없으면 None)}
    """
    _check_view(view)
    lm = np.asarray(lm, dtype=np.float64)
    size = int(config["face_input_size"])
    reason, off = view_check(lm, view, config)
    W = regions.face_width(lm, view)
    checks = None
    if reason is None and visible_changes:
        # 부위 면적 검사 (얼굴 전체를 거절하지 않고, 변화별로 표시만 한다). 측면은 넓힌 부위로 잰다
        widen = config.get("profile_widen_frac_of_W") if view == PROFILE else None
        checks = regions.check_face_regions(visible_changes, lm, size, view, widen)
    return {"reason": reason, "offset_frac": off, "W": W, "regions": checks}


def _prepare(image_path, reg, detector, config, visible_changes, view=FRONT):
    """검사만 한다 (아무것도 쓰지 않는다). -> (결과 dict, 정사각형 이미지 또는 None, 랜드마크 또는 None)."""
    _check_view(view)
    size = int(config["face_input_size"])
    # 1. 등록 확인: 원본 파일 바이트의 해시가 승인된 얼굴의 "이 장면" 해시와 같아야 한다
    sha = registry.sha256_of_file(image_path)
    hit = registry.registered_view(reg, sha)
    if hit is None or hit[1] != view:
        # 다른 장면의 그림 (예: 정면 그림을 측면으로 줌) 도 이 장면에는 등록되지 않은 것으로 본다
        return _result(REJECTED, NOT_REGISTERED, sha=sha, size=size, view=view), None, None
    face_id = hit[0]["id"]
    # 2. 가운데 정사각형 + 크기 맞추기
    sq = square_image(read_rgb(image_path), size)
    # 3. 얼굴 찾기
    found = [_as_landmarks(a) for a in (detector(sq) or [])]
    if len(found) == 0:
        return _result(REJECTED, NO_FACE, face_id, sha, size, 0, view=view), sq, None
    if len(found) > 1:
        return _result(REJECTED, MULTIPLE_FACES, face_id, sha, size, len(found), view=view), sq, None
    lm = found[0]
    # 4. 장면 검사 (정면이면 정면인지, 측면이면 오른쪽을 향한 측면인지) + 5. 부위 면적
    chk = check_landmarks(lm, view, config, visible_changes)
    if chk["reason"] is not None:
        return _result(REJECTED, chk["reason"], face_id, sha, size, 1, chk["offset_frac"], chk["W"],
                       view=view), sq, lm
    return _result(OK, None, face_id, sha, size, 1, chk["offset_frac"], chk["W"], chk["regions"],
                   view=view), sq, lm


def check_face_input(image_path, reg, detector, config, visible_changes=None, view=FRONT):
    """검사만 하는 경로: 등록(이 장면), 검출, 장면 검사, 부위 면적. 파일을 쓰지 않는다."""
    res, _, _ = _prepare(image_path, reg, detector, config, visible_changes, view)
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


def make_face_input(image_path, reg, detector, config, root=None, visible_changes=None, view=FRONT):
    """장면 하나의 얼굴 입력을 만든다. 통과하면 face_inputs/<face id>/<view>/ 에 저장하고,
    거절이면 아무것도 쓰지 않는다.

    reg: registry.validate_registry / load_registry 결과. config: config.load_settings 결과.
    -> _result 모양의 dict: status "ok" | "rejected", reason None | 코드, view, face_id, image_sha256, size,
       faces_found, frontal_offset_frac_W (정면만), offset_frac, W,
       regions ({vc id: regions.check_region 결과} 또는 None), written, dir, image_path, landmarks_path.
    """
    res, sq, lm = _prepare(image_path, reg, detector, config, visible_changes, view)
    if res["status"] != OK:
        return res
    folder = paths.face_input_dir(res["face_id"], view, root)
    folder.mkdir(parents=True, exist_ok=True)
    # 이미지 (PNG), 랜드마크 (JSON, 픽셀 좌표), 메타 정보를 저장한다
    _atomic_write_bytes(folder / IMAGE_FILE, _png_bytes(sq))
    _atomic_write_bytes(folder / LANDMARKS_FILE, json.dumps(
        {"count": LANDMARK_COUNT, "size": res["size"], "landmarks": lm.tolist()}).encode("utf-8"))
    meta = {"format_version": FORMAT_VERSION, "face_id": res["face_id"], "view": view,
            "image_sha256": res["image_sha256"], "source_file": Path(image_path).name, "size": res["size"],
            "W": res["W"], "frontal_offset_frac_W": res["frontal_offset_frac_W"],
            "offset_frac": res["offset_frac"], "regions": res["regions"]}
    _atomic_write_bytes(folder / META_FILE, json.dumps(meta, indent=2).encode("utf-8"))
    out = _result(OK, None, res["face_id"], res["image_sha256"], res["size"], 1,
                  res["offset_frac"], res["W"], res["regions"], True, folder, view)
    return out


def face_input_exists(face_id, root=None, view=FRONT):
    """이 얼굴의 이 장면 얼굴 입력(이미지 + 랜드마크)이 있는지."""
    _check_view(view)
    folder = paths.face_input_dir(face_id, view, root)
    return (folder / IMAGE_FILE).is_file() and (folder / LANDMARKS_FILE).is_file()


def face_input_matches(face_id, view, expected_sha256, root=None):
    """저장된 얼굴 입력(장면 하나)이 등록부의 그 장면 그림에서 만들어졌는지 본다 (이야기 30).

    intake 가 meta.json 에 적어 둔 image_sha256 과 등록부 해시(expected_sha256)를 비교한다.
    -> True: 같다. False: 다르거나, 등록부 해시가 null 이거나, meta 가 없거나 해시가 없다
       (옛 얼굴 입력: 무엇으로 만들었는지 알 수 없으니 intake 를 다시 해야 한다).
    """
    _check_view(view)
    if not expected_sha256:
        return False   # 등록부에 해시가 없다 = 아직 등록 전: 쓸 수 없다
    meta_p = paths.face_input_dir(face_id, view, root) / META_FILE
    if not meta_p.is_file():
        return False
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False   # 깨진 meta 도 다른 그림으로 본다
    return isinstance(meta, dict) and meta.get("image_sha256") == expected_sha256


def load_face_input(face_id, root=None, view=FRONT):
    """저장된 얼굴 입력 (장면 하나) 을 읽는다. 없으면 FileNotFoundError.

    -> {"face_id", "view", "image": 크기 x 크기 x 3 uint8 RGB, "landmarks": (478, 2) float64,
        "size": int, "meta": dict, "dir", "image_path", "landmarks_path"}
    """
    _check_view(view)
    folder = paths.face_input_dir(face_id, view, root)
    img_p, lm_p, meta_p = folder / IMAGE_FILE, folder / LANDMARKS_FILE, folder / META_FILE
    if not img_p.is_file() or not lm_p.is_file():
        raise FileNotFoundError("no %s face input for %s in %s" % (view, face_id, folder))
    img = read_rgb(img_p)
    lm = _as_landmarks(json.loads(lm_p.read_text(encoding="utf-8"))["landmarks"])
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.is_file() else {}
    return {"face_id": face_id, "view": view, "image": img, "landmarks": lm, "size": int(img.shape[0]), "meta": meta,
            "dir": str(folder), "image_path": str(img_p), "landmarks_path": str(lm_p)}


# ---------------- 등록부 밖의 이미지 (얼굴 만들기, ADR 0016) ----------------
# 만든 얼굴(built face) 의 id 와 폴더 이름: 영문, 숫자, '-', '_' 만 (경로를 벗어나지 못하게).
# fullmatch 로 검사한다 (끝의 줄바꿈도 거절)
_SAFE_FACE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def make_face_input_from_image(image, face_id, detector, config, root, visible_changes=None, view=FRONT,
                               source=None):
    """등록부에 없는 이미지 (만든 얼굴의 정면/측면) 로 장면 하나의 얼굴 입력을 만든다.

    샘플 얼굴의 make_face_input 과 같은 검사를 한다 (등록 확인만 뺀다):
    가운데 정사각형 + 크기 맞추기 -> 검출기 (0개 no_face, 2개 이상 multiple_faces) -> 장면 검사 + 부위 면적.
    통과하면 <root>/face_inputs/<face id>/<view>/ 에 image.png, landmarks.json, meta.json 을 쓴다
    (샘플 얼굴과 같은 모양이라 load_face_input(face_id, root, view) 로 그대로 읽힌다).
    거절이면 아무것도 쓰지 않는다.

    image: PNG 등 이미지 파일 바이트, 또는 높이 x 너비 x 3 uint8 RGB 배열.
    root: 꼭 준다 (기본 데이터 폴더의 샘플 얼굴 입력과 섞이지 않게).
    source: meta.json 의 source_file 에 적을 짧은 이름 (선택).
    -> make_face_input 과 같은 _result 모양. image_sha256 은 바이트로 받았을 때 그 바이트의 해시, 배열이면 None.
    """
    import hashlib
    import io
    _check_view(view)
    if not isinstance(face_id, str) or not _SAFE_FACE_ID.fullmatch(face_id):
        raise ValueError("face id must be 1-64 letters, digits, '-' or '_'")
    if root is None:
        raise ValueError("root is required for a face input made from an unregistered image")
    size = int(config["face_input_size"])
    # 1. 이미지 풀기 (바이트면 해시도 남긴다)
    if isinstance(image, (bytes, bytearray)):
        sha = hashlib.sha256(bytes(image)).hexdigest()
        with Image.open(io.BytesIO(bytes(image))) as im:
            img = np.array(im.convert("RGB"), dtype=np.uint8)
    else:
        sha = None
        img = np.asarray(image, dtype=np.uint8)
        if img.ndim != 3 or img.shape[2] != 3:
            raise ValueError("image must be height x width x 3 RGB")
    # 2. 가운데 정사각형 + 크기 맞추기
    sq = square_image(img, size)
    # 3. 얼굴 찾기
    found = [_as_landmarks(a) for a in (detector(sq) or [])]
    if len(found) == 0:
        return _result(REJECTED, NO_FACE, face_id, sha, size, 0, view=view)
    if len(found) > 1:
        return _result(REJECTED, MULTIPLE_FACES, face_id, sha, size, len(found), view=view)
    lm = found[0]
    # 4. 장면 검사 + 5. 부위 면적 (샘플 얼굴과 같은 함수)
    chk = check_landmarks(lm, view, config, visible_changes)
    if chk["reason"] is not None:
        return _result(REJECTED, chk["reason"], face_id, sha, size, 1, chk["offset_frac"], chk["W"], view=view)
    folder = paths.face_input_dir(face_id, view, root)
    folder.mkdir(parents=True, exist_ok=True)
    # 샘플 얼굴과 같은 세 파일을 쓴다
    _atomic_write_bytes(folder / IMAGE_FILE, _png_bytes(sq))
    _atomic_write_bytes(folder / LANDMARKS_FILE, json.dumps(
        {"count": LANDMARK_COUNT, "size": size, "landmarks": lm.tolist()}).encode("utf-8"))
    meta = {"format_version": FORMAT_VERSION, "face_id": face_id, "view": view, "image_sha256": sha,
            "source_file": source, "source": "built", "size": size, "W": chk["W"],
            "frontal_offset_frac_W": chk["offset_frac"] if view == FRONT else None,
            "offset_frac": chk["offset_frac"], "regions": chk["regions"]}
    _atomic_write_bytes(folder / META_FILE, json.dumps(meta, indent=2).encode("utf-8"))
    return _result(OK, None, face_id, sha, size, 1, chk["offset_frac"], chk["W"], chk["regions"], True, folder, view)


# ---------------- 사진 확인 (업로드 자리, ADR 0017): 메모리 안에서만 ----------------
# 올린 사진을 이 Mac 의 메모리에서만 검사한다. 파일을 쓰지 않고, 등록부도 보지 않고, 기록도 남기지 않는다.
PHOTO_FORMATS = ("PNG", "JPEG")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
# 풀어 놓을 최대 픽셀 수 (가로 x 세로). 작은 파일이 거대한 크기를 적어 메모리를 다 쓰게 하는 것(압축 폭탄)을 막는다.
# 5천만 픽셀 = RGB 로 약 150 MB. Pillow 기본 한도(약 8900만, 그 두 배에서 오류)보다 낮게 둔다.
MAX_PHOTO_PIXELS = 50_000_000
# 사진 확인이 돌려줄 수 있는 거절 코드 (등록 확인 not_registered 는 여기서 절대 나오지 않는다)
PHOTO_REASONS = (NO_FACE, MULTIPLE_FACES, NOT_FRONTAL, NOT_PROFILE, WRONG_DIRECTION)


class PhotoFormatError(ValueError):
    """PNG 나 JPEG 가 아니거나, 깨졌거나, 너무 큰 그림 (메시지에는 그림 내용을 절대 넣지 않는다)."""


def photo_magic_ok(data):
    """파일 앞부분(매직 바이트)이 PNG 나 JPEG 인지만 빠르게 본다."""
    head = bytes(data[:8])
    return head.startswith(PNG_MAGIC) or head.startswith(JPEG_MAGIC)


def decode_photo_bytes(data, max_pixels=MAX_PHOTO_PIXELS):
    """사진 바이트 -> 높이 x 너비 x 3 uint8 RGB 배열 (메모리 안에서만). 아니면 PhotoFormatError.

    순서: 매직 바이트 -> 머리말만 읽어 형식(PNG/JPEG)과 크기 확인 -> 그다음에야 픽셀을 푼다.
    휴대폰 사진의 회전 정보(EXIF orientation)가 있으면 그대로 세워 준다.
    """
    import io
    import warnings
    from PIL import ImageOps
    if not isinstance(data, (bytes, bytearray, memoryview)) or not photo_magic_ok(data):
        raise PhotoFormatError("not a PNG or JPEG")
    try:
        with warnings.catch_warnings():
            # 압축 폭탄 경고도 오류로 본다
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(bytes(data))) as im:
                # Image.open 은 머리말만 읽는다: 픽셀을 풀기 전에 형식과 크기를 먼저 본다
                if im.format not in PHOTO_FORMATS:
                    raise PhotoFormatError("not a PNG or JPEG")
                w, h = im.size
                if w <= 0 or h <= 0 or w * h > max_pixels:
                    raise PhotoFormatError("image too large")
                im = ImageOps.exif_transpose(im)
                return np.array(im.convert("RGB"), dtype=np.uint8)
    except PhotoFormatError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise PhotoFormatError("image too large") from None
    except (OSError, ValueError, SyntaxError, MemoryError):
        # 깨진 파일, 잘린 파일 (원래 오류 글은 버린다)
        raise PhotoFormatError("could not decode the image") from None


def check_photo_bytes(data, view, detector, config):
    """올린 사진 한 장을 장면(view) 하나로 검사한다. 메모리 안에서만 하고 아무것도 쓰지 않는다.

    make_face_input 과 같은 검사에서 등록 확인만 뺀다:
    가운데 정사각형 + 크기 맞추기 -> 검출기 (0개 no_face, 2개 이상 multiple_faces) -> 장면 검사 (check_landmarks).
    data: PNG 또는 JPEG 파일 바이트. view: "front" | "profile". detector: 주입된 검출기. config: load_settings 결과.
    -> "ok" | "no_face" | "multiple_faces" | "not_frontal" | "not_profile" | "wrong_direction".
    형식이 틀리거나 너무 크거나 깨진 그림이면 PhotoFormatError, 모르는 장면이면 ValueError.
    """
    _check_view(view)
    size = int(config["face_input_size"])
    # 1. 메모리에서 풀기 (형식, 크기 검사 포함)
    img = decode_photo_bytes(data)
    # 2. 가운데 정사각형 + 크기 맞추기
    sq = square_image(img, size)
    del img
    # 3. 얼굴 찾기
    found = [_as_landmarks(a) for a in (detector(sq) or [])]
    if len(found) == 0:
        return NO_FACE
    if len(found) > 1:
        return MULTIPLE_FACES
    # 4. 장면 검사 (부위 면적 검사는 하지 않는다: 시술을 고르기 전이다)
    chk = check_landmarks(found[0], view, config)
    return OK if chk["reason"] is None else chk["reason"]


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

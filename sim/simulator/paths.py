"""실행 데이터 경로 모음. 기본 위치는 모두 git이 무시하는 폴더(sim/data/, sim/results/)다.

모든 함수는 root(선택)를 받는다. 테스트는 임시 폴더를 root로 넘겨서 실제 데이터 폴더를 건드리지 않는다.
"""
from pathlib import Path

# sim/ 폴더와 저장소 루트 (이 파일 위치에서 계산)
SIM_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = SIM_DIR.parent
DEFAULT_DATA_ROOT = SIM_DIR / "data"
DEFAULT_RATINGS_PATH = SIM_DIR / "results" / "ratings.json"
MODELS_DIR = SIM_DIR / "models"


def data_root(root=None):
    """데이터 루트. root를 주면 그 폴더, 아니면 sim/data/."""
    return Path(root) if root is not None else DEFAULT_DATA_ROOT


def faces_dir(root=None):
    """샘플 얼굴 원본 이미지 폴더 (사람이 넣는다)."""
    return data_root(root) / "faces"


def face_inputs_dir(root=None):
    """얼굴 입력(정사각형 이미지 + 랜드마크) 폴더."""
    return data_root(root) / "face_inputs"


# 장면(view) 이름. config.VIEWS 와 같은 값 (paths 는 config 를 import 하지 않는다)
VIEWS = ("front", "profile")


def face_input_dir(face_id, view="front", root=None):
    """얼굴 하나, 장면 하나의 얼굴 입력 폴더: face_inputs/<face id>/<view>/ (view 는 front 또는 profile).

    예전 호출 face_input_dir(face_id, root) 도 그대로 동작한다: 두 번째 값이 장면 이름이 아니고
    root 를 따로 주지 않았으면 그 값을 root 로 보고 장면은 정면(front)으로 한다.
    """
    if view not in VIEWS:
        if root is not None:
            raise ValueError("unknown view %r; only %s" % (view, list(VIEWS)))
        # 두 번째 위치 인자로 root 를 준 예전 호출 (예: backend 의 face_input_dir(face_id, ctx.root))
        root, view = view, "front"
    return face_inputs_dir(root) / face_id / view


def illustrations_dir(root=None):
    """라벨이 붙은 예시 그림 폴더."""
    return data_root(root) / "illustrations"


def originals_dir(root=None):
    """라벨이 붙은 원본 이미지 폴더."""
    return data_root(root) / "originals"


def overlays_dir(root=None):
    """부위 윤곽선을 그린 원본 폴더."""
    return data_root(root) / "overlays"


def archive_dir(root=None):
    """보관(archive) 폴더: <데이터 루트>/archive/. 보관된 샘플 얼굴의 옛 파일이 여기로 옮겨진다."""
    return data_root(root) / "archive"


def face_archive_dir(face_id, date, root=None):
    """얼굴 하나, 날짜 하나의 보관 폴더: <데이터 루트>/archive/<face id>-<YYYY-MM-DD>/.

    date 는 'YYYY-MM-DD' 글자 또는 datetime.date (isoformat 으로 바꾼다).
    """
    day = date.isoformat() if hasattr(date, "isoformat") else str(date)
    return archive_dir(root) / ("%s-%s" % (face_id, day))


def manifest_path(root=None):
    """예시 그림 기록 파일."""
    return data_root(root) / "manifest.json"


def screens_dir(root=None):
    """브라우저 스크린샷 폴더."""
    return data_root(root) / "screens"


def trait_sheet_path(root=None):
    """얼굴 특징 비교 시트 이미지."""
    return data_root(root) / "trait_sheet.png"


def ratings_path(root=None):
    """평가 파일. root가 없으면 sim/results/ratings.json, 있으면 <root>/ratings.json (테스트용)."""
    return Path(root) / "ratings.json" if root is not None else DEFAULT_RATINGS_PATH


def model_dir(folder, root=None):
    """모델 폴더: sim/models/<folder>. root를 주면 <root>/<folder> (읽기 전용, 코드가 받지 않는다)."""
    base = Path(root) if root is not None else MODELS_DIR
    return base / folder


def default_data_paths(root=None):
    """이름 -> 경로. git check-ignore 검사와 폴더 만들기에 쓴다."""
    return {
        "data_root": data_root(root),
        "faces": faces_dir(root),
        "face_inputs": face_inputs_dir(root),
        "illustrations": illustrations_dir(root),
        "originals": originals_dir(root),
        "overlays": overlays_dir(root),
        "manifest": manifest_path(root),
        "screens": screens_dir(root),
        "trait_sheet": trait_sheet_path(root),
    }


def ensure_data_dirs(root=None):
    """데이터 폴더들을 만든다 (파일 경로는 만들지 않는다). 데이터 루트를 돌려준다."""
    for name, p in default_data_paths(root).items():
        if name not in ("manifest", "trait_sheet"):
            p.mkdir(parents=True, exist_ok=True)
    return data_root(root)

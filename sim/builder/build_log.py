"""빌드 기록(build log): 빌드 한 번 = JSON 파일 하나 (스펙 "Build log", AC-9).

담는 것: 고른 값, 장면과 seed, 보낸 프롬프트 전부, 모든 도구 호출과 그 결과, 모든 판정,
쓴 이미지 수, 비용(USD), 걸린 시간(초), 끝난 상태와 이유, 받아들인 후보 요약.
이미지 바이트는 넣지 않는다 (sha256 만). 모델 응답의 글도 짧게 남긴다 (주인이 읽을 수 있게).

파일 위치: 부르는 쪽이 준 폴더 / build-<build id>.json. 기본 폴더는 <데이터 루트>/builder/build_logs
(sim/data/ 아래라 git 이 무시한다). 계정 id 같은 정보는 부르는 쪽이 meta 로 넣을 수 있다.
파일은 임시 파일에 쓴 뒤 바꿔 넣는다 (쓰다 만 파일이 남지 않게).
"""
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from simulator import paths as sim_paths

FORMAT_VERSION = 1
LOG_FOLDER = ("builder", "build_logs")


def default_log_dir(data_root=None):
    """기본 빌드 기록 폴더: <데이터 루트>/builder/build_logs (git 무시)."""
    return sim_paths.data_root(data_root).joinpath(*LOG_FOLDER)


def sha256(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def _now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class BuildLog:
    """빌드 하나의 기록을 모은다. write(folder) 로 파일 하나를 쓴다."""

    def __init__(self, build_id, picks, seed, scenes, limits, meta=None):
        self.data = {
            "format_version": FORMAT_VERSION,
            "build_id": build_id,
            "started_at": _now(),     # 지역 시간 (하루 빌드 수 세기에 쓴다)
            "finished_at": None,
            "meta": dict(meta or {}),
            "picks": dict(picks),
            "seed": seed,
            "scenes": dict(scenes),   # {"1": scene id, ...} 후보 번호 -> 장면
            "limits": dict(limits),
            "prompts": [],            # [{candidate, view, attempt, scene_id, fix_line_id, prompt}]
            "turns": [],              # [{turn, text, tool, input, result, refused}]
            "verdicts": [],           # [{candidate, view, attempt, code_check, verdicts, report_passed, passed}]
            "images_used": 0,
            "usd": {"image": 0.0, "haiku": 0.0, "total": 0.0},
            "seconds": None,
            "status": None,
            "stop_reason": None,
            "candidates": [],         # [{candidate, scene_id, front_sha256, profile_sha256}]
            "label": None,
        }

    def add_prompt(self, candidate, view, attempt, scene_id, fix_line_id, prompt):
        self.data["prompts"].append({"candidate": candidate, "view": view, "attempt": attempt,
                                     "scene_id": scene_id, "fix_line_id": fix_line_id, "prompt": prompt})

    def add_turn(self, turn, text, tool, tool_input, result, refused):
        """모델 응답 하나와 그 도구 호출 결과 (이미지 바이트는 없다)."""
        self.data["turns"].append({"turn": turn, "text": text, "tool": tool, "input": tool_input,
                                   "result": result, "refused": refused})

    def add_verdict(self, record):
        self.data["verdicts"].append(dict(record))

    def finish(self, *, status, stop_reason, images_used, usd_image, usd_haiku, seconds, candidates, label,
               error=None):
        d = self.data
        d["finished_at"] = _now()
        d["status"] = status
        d["stop_reason"] = stop_reason
        d["images_used"] = images_used
        d["usd"] = {"image": round(usd_image, 6), "haiku": round(usd_haiku, 6),
                    "total": round(usd_image + usd_haiku, 6)}
        d["seconds"] = round(seconds, 3)
        d["candidates"] = list(candidates)
        d["label"] = label
        if error is not None:
            d["error"] = error

    def write(self, folder):
        """folder/build-<build id>.json 에 쓰고 경로를 돌려준다."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / ("build-%s.json" % self.data["build_id"])
        text = json.dumps(self.data, ensure_ascii=False, indent=1)
        fd, tmp = tempfile.mkstemp(dir=str(folder), prefix=path.name + ".")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
        return path


def read_log(path):
    """빌드 기록 파일 하나를 읽는다."""
    return json.loads(Path(path).read_text(encoding="utf-8"))

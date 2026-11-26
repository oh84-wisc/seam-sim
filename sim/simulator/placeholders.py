"""임시 예시 그림 (placeholder illustration, ADR 0011): 선택된 방법이 아직 없는 보이는 변화에 주인이 고른 그림 하나.

목록 파일: sim/placeholders.json (주인이 채운다, 처음엔 비어 있다). 모양:
    {"_note": "...", "placeholders": {"P-03": "<manifest 예시 그림 id>", ...}}
읽기는 agent.settings.load_placeholders 로 한다 (보이는 변화 id 도 함께 검사).

시술(treatment) <-> 보이는 변화(visible change):
- 시술 하나는 보이는 변화 하나로만 보인다 (GLOSSARY). 연결은 visible_changes.json 의 각 항목 "treatment" 값이다.
  예: P-01 -> double_eyelid, P-03 -> lip_filler, P-06 -> rhinoplasty, P-07 -> contouring, P-08 -> ultherapy_thermage.
  treatment_visible_change(vcs, treatment) 가 시술 -> 보이는 변화 id 를 찾는다.

목록 항목 하나가 쓸 만한지 (valid_records):
- 보이는 변화 id 가 visible_changes 에 있다
- 예시 그림 id 가 그 데이터 루트의 manifest 에 있다 (조정 tuning 이든 최종 final 이든, 방법은 아무거나)
- 그 기록이 현재 기록이다 (archived_face 가 없다: 보관된 얼굴의 그림은 경고하고 무시한다, ADR 0013)
- 그 기록의 status 가 ok 이다
- 두 장면(정면, 측면) 모두 세 파일(원본, 윤곽선 overlay, 예시 그림)이 데이터 루트 안에 있다
- 그 기록의 visible_change 가 목록의 키와 같다
쓸 수 없는 항목은 영어 경고 한 줄(logging, 콘솔에 보인다)을 남기고 무시한다. 절대 오류로 멈추지 않는다.
보이는 변화에 선택된 방법이 생기면 임시 예시는 무시된다 (backend.face_treatments 가 정한다).

Placeholders (ctx.placeholders):
- illustratable(treatment) -> bool: 그 시술의 그림을 어느 얼굴에서든 보여 줄 수 있는지
  (선택된 방법의 최종 "예" 그림이 있는 얼굴이 있거나, 쓸 만한 임시 예시가 그 얼굴에서 available).
- open_target(treatment) -> (face_id, treatment) 또는 None: 열어 줄 얼굴. 임시 예시면 그 그림의 얼굴,
  선택된 방법이면 그림이 available 인 첫 얼굴 (시뮬레이터 얼굴 목록 순서).
응답이나 반환 값에 예시 그림 id, 방법, 라운드, 프롬프트, 시드는 넣지 않는다.
"""
import json
import logging
import re
from pathlib import Path

from agent import settings as agent_settings
from simulator import manifest
from simulator.config import ConfigError

log = logging.getLogger("simulator.placeholders")

BADGE_KEY = "label.placeholder"     # "개발용 임시 예시" 배지 키 (strings.json)
REAL_ID_RE = re.compile(r"^real-\d{2}$")   # 실제 인물 얼굴 id 모양 (registry 의 규칙과 같다)


def default_path():
    """기본 목록 파일 sim/placeholders.json."""
    return agent_settings.config_path("placeholders")


def treatment_visible_change(vcs, treatment):
    """시술 id -> 그 시술을 보여 주는 보이는 변화 id (없으면 None). visible_changes.json 의 "treatment" 값으로 찾는다."""
    for vc_id, vc in vcs.items():
        if vc.get("treatment") == treatment:
            return vc_id
    return None


def _files_present(rec, root):
    """두 장면 x 세 파일(원본, 윤곽선, 예시 그림)이 모두 데이터 루트 안에 있는지."""
    base = Path(root).resolve()
    try:
        for view in manifest.VIEWS:
            for kind in manifest.FILE_KINDS:
                p = manifest.file_path(rec, kind, root, view)
                if p is None:
                    return False
                p = p.resolve()
                if base not in p.parents or not p.is_file():
                    return False
    except (KeyError, TypeError, ValueError, AttributeError, OSError):
        # 기록 모양이 깨졌으면 (장면이 없음, views 가 null, 파일 값이 글자가 아님 ...) 파일이 없는 것으로 본다
        return False
    return True


class Placeholders:
    """앱 하나의 임시 예시 그림 도우미. 목록 파일은 부를 때마다 새로 읽는다 (주인이 고치면 바로 반영)."""

    def __init__(self, path=None, root=None, face_states=None):
        # path: 목록 파일 (None 이면 sim/placeholders.json), root: 데이터 루트 (manifest 와 그림 파일)
        # face_states: () -> [(face_id, [(항목 dict, 기록 또는 None), ...]), ...]  (backend 가 넣는다)
        self.path = Path(path) if path is not None else default_path()
        self.root = Path(root) if root is not None else None
        self.face_states = face_states
        self._warned = set()

    def warn(self, message):
        """영어 경고 한 줄. 같은 경고는 앱 하나에서 한 번만 남긴다 (요청마다 쏟아지지 않게)."""
        if message not in self._warned:
            self._warned.add(message)
            log.warning("placeholder list %s: %s", self.path.name, message)

    def entries(self, vcs):
        """목록 파일 -> {보이는 변화 id: 예시 그림 id}. 파일이 깨졌으면 경고 후 빈 목록."""
        try:
            return agent_settings.load_placeholders(self.path, set(vcs))
        except ConfigError:
            pass   # 항목 하나만 틀렸을 수 있다: 아래에서 항목마다 따로 본다
        except Exception as e:
            # 읽기 실패 (파일 없음, 너무 깊게 겹친 JSON 의 RecursionError 등): 경고 후 빈 목록
            self.warn("could not read the file, so no placeholder is used (%s: %s)" % (type(e).__name__, e))
            return {}
        # 두 번째 읽기: JSON 을 직접 읽고, 항목마다 따로 검사해서 쓸 만한 것만 남긴다
        try:
            doc = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception as e:
            self.warn("could not read the file, so no placeholder is used (%s: %s)" % (type(e).__name__, e))
            return {}
        raw = doc.get("placeholders") if isinstance(doc, dict) else None
        if not isinstance(raw, dict):
            self.warn("the file needs an object \"placeholders\": {visible change id: illustration id}, "
                      "so no placeholder is used")
            return {}
        out = {}
        for vc_id, ill in raw.items():
            if vc_id not in vcs:
                self.warn("%s: unknown visible change id, entry ignored" % vc_id)
            elif not (isinstance(ill, str) and agent_settings.ILLUSTRATION_ID_RE.fullmatch(ill)):
                # 글자가 아님, 비어 있음, 128자 넘음, "/" 같은 다른 글자: 이 항목만 버린다
                self.warn("%s: illustration id must be 1-128 letters, digits, '.', '-' or '_', entry ignored"
                          % vc_id)
            else:
                out[vc_id] = ill
        return out

    def valid_records(self, vcs, mdoc):
        """쓸 만한 임시 예시만 -> {보이는 변화 id: manifest 기록}. 나머지는 경고하고 무시한다."""
        out = {}
        for vc_id, ill in self.entries(vcs).items():
            rec = manifest.get(mdoc, ill)
            if not isinstance(rec, dict):
                problem = "illustration %s is not in the manifest" % ill
            elif not manifest.is_current(rec):
                # 보관된 얼굴로 만든 그림: 새 얼굴 옆에 옛 얼굴 그림을 보여 주지 않는다 (ADR 0013)
                problem = "illustration %s is on archived face %s" % (ill, rec.get(manifest.ARCHIVED_FACE))
            elif rec.get("kind") not in (manifest.TUNING, manifest.FINAL):
                # 실제 인물 얼굴의 real 기록은 임시 예시로 절대 쓰지 않는다 (ADR 0017)
                problem = "illustration %s is not a tuning or final record" % ill
            elif rec.get("status") != manifest.OK:
                problem = "illustration %s did not succeed (status %s)" % (ill, rec.get("status"))
            elif rec.get("visible_change") != vc_id:
                problem = "illustration %s shows a different visible change" % ill
            elif self.root is None or not _files_present(rec, self.root):
                problem = "illustration %s is missing a front or profile image file" % ill
            else:
                out[vc_id] = rec
                continue
            self.warn("%s: %s, entry ignored" % (vc_id, problem))
        return out

    def open_target(self, treatment):
        """열어 줄 (얼굴 id, 시술) 또는 None. 그 시술이 available 인 첫 얼굴 (임시 예시면 그 그림의 얼굴뿐이다).

        실제 인물 얼굴(id "real-NN")은 절대 고르지 않는다 (ADR 0017): backend 의 face_states 는 샘플 얼굴만 넣고,
        여기서도 한 번 더 거른다."""
        if self.face_states is None:
            return None
        for face_id, items in self.face_states():
            if REAL_ID_RE.fullmatch(str(face_id)):
                continue
            for item, rec in items:
                if item["treatment"] == treatment and item["state"] == "available" and rec is not None:
                    return face_id, treatment
        return None

    def illustratable(self, treatment):
        """그 시술의 그림을 어느 얼굴에서든 보여 줄 수 있는지 (= open_target 이 있는지)."""
        return self.open_target(treatment) is not None

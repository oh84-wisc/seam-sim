"""셀(cell) 목록 다루기: 현재 버전 찾기, 고정(freeze), 편집 프롬프트 바꾸기.

셀 = 보이는 변화 하나 x 방법 하나 x 편집 프롬프트 버전 하나 (예: "P-01.B2" 버전 1).
cells.json 모양: {"cells": [{"cell", "visible_change", "method", "version", "edit_prompt",
                             "prompt_source", "profile_edit_prompt", "profile_prompt_source", "dropped",
                             "frozen", "frozen_at"}, ...]}
- edit_prompt / prompt_source = 정면(front) 편집 프롬프트, profile_edit_prompt / profile_prompt_source = 측면 프롬프트.
  한 버전이 두 프롬프트를 함께 가진다. 고정(freeze)과 버전도 두 프롬프트를 함께 덮는다.
- dropped = true 인 셀은 절대 돌리지 않고, 고정하지 않고, 보여 주지 않는다.
- 같은 "cell" 이름에 버전이 여러 개 있을 수 있다. 가장 큰 버전이 "현재 버전"이다.
- 고정(freeze): 현재 버전에 frozen=true 와 고정 날짜를 적는다. 버전 번호는 그대로다.
- 고정된 셀의 프롬프트(정면이든 측면이든)를 바꾸면, 옛 항목은 그대로 두고 버전 n+1 (frozen=false) 항목을 새로 더한다.
  그래서 옛 버전으로 만든 예시 그림과 평가는 옛 버전 번호를 그대로 가진다.
- 아직 고정 전인 셀의 프롬프트는 그 자리에서 고친다 (조율 단계). 조율 기록(tuning)이 그때 쓴
  두 프롬프트를 그대로 적어 두므로, 어떤 평가가 어떤 프롬프트로 만든 그림인지 알 수 있다.
- 편집 LoRA 방법(methods.json 의 edit_lora: true) 셀에는 두 필드가 더 있다:
  lora_checkpoint ({"folder", "file"} 또는 null) 와 lora_strength (양수 또는 null).
  이 둘은 두 프롬프트와 똑같이 다룬다: 고정 전에는 그 자리에서 고치고(change_lora), 고정하면 프롬프트와
  함께 고정되고, 고정 뒤에 바꾸면 버전 n+1 이 생긴다. 둘 중 하나라도 null 이면 고정(freeze)을 거절한다.

파일 쓰기는 항상 검사(config.validate_cells) 뒤 임시 파일 + os.replace 로 한다.
경로(path)는 바꿀 수 있다. 테스트는 임시 사본만 쓰고, 진짜 sim/cells.json 은 건드리지 않는다.
"""
import copy
import datetime
import json
import os
import tempfile
from pathlib import Path

from simulator import config

# 새 버전 항목의 prompt_source 기본값 (주인이 고친 프롬프트)
DEFAULT_NEW_SOURCE = "owner"

# 장면(view)마다 프롬프트와 출처가 들어 있는 필드 이름
FRONT = "front"
PROFILE = "profile"
VIEWS = (FRONT, PROFILE)
PROMPT_FIELDS = {FRONT: ("edit_prompt", "prompt_source"),
                 PROFILE: ("profile_edit_prompt", "profile_prompt_source")}
# 편집 LoRA 셀에만 있는 두 필드 (체크포인트, 강도)
LORA_FIELDS = config.LORA_CELL_FIELDS

# "주지 않음"을 뜻하는 표시. None(null 로 되돌리기)과 구별하려고 따로 둔다.
_NOT_GIVEN = object()


class DroppedCellError(ValueError):
    """버린(dropped) 셀은 고정할 수 없다. error_key 는 strings.json 의 키."""
    error_key = "error.E_DROPPED_CELL"

    def __init__(self, cell_id):
        self.cell = cell_id
        super().__init__("cell %s is dropped: it is never run and can never be frozen" % cell_id)


class LoraNotSetError(ValueError):
    """체크포인트나 강도가 아직 null 인 LoRA 셀은 고정할 수 없다. error_key 는 strings.json 의 키.
    missing 에는 비어 있는 필드 이름이 들어 있다."""
    error_key = "error.E_LORA_NOT_SET"

    def __init__(self, cell_id, missing):
        self.cell = cell_id
        self.missing = list(missing)
        super().__init__("cell %s cannot be frozen before its LoRA checkpoint and strength are set (null: %s)"
                         % (cell_id, ", ".join(self.missing)))


def is_lora_cell(cell):
    """셀 항목이 편집 LoRA 셀이면 True. 검사(validate_cells)가 LoRA 방법 셀에만 이 필드를 허락한다."""
    return any(k in cell for k in LORA_FIELDS)


def is_dropped(cell):
    """셀 항목이 버린(dropped) 셀이면 True. 옛 모양(필드 없음)은 버리지 않은 것으로 본다."""
    return bool(cell.get("dropped"))


def prompt_for(cell, view=FRONT):
    """셀 항목의 그 장면 편집 프롬프트 (방법 A 처럼 프롬프트가 없으면 None)."""
    if view not in VIEWS:
        raise ValueError("unknown view %r; only %s" % (view, list(VIEWS)))
    return cell.get(PROMPT_FIELDS[view][0])


def cells_path(path=None, config_dir=None):
    """cells.json 경로. path 를 주면 그것, 아니면 config_dir (기본 sim/) 안의 cells.json."""
    return Path(path) if path is not None else config.config_path("cells", config_dir)


def _refs(path, visible_changes, methods):
    """검사에 쓸 보이는 변화와 방법. 주지 않으면 cells.json 과 같은 폴더의 설정 파일을 읽는다
    (그 폴더에 없으면 기본 sim/ 설정)."""
    folder = Path(path).parent
    if visible_changes is None:
        p = folder / config.CONFIG_FILES["visible_changes"]
        visible_changes = config.load_visible_changes(p if p.is_file() else None)
    if methods is None:
        p = folder / config.CONFIG_FILES["methods"]
        methods = config.load_methods(p if p.is_file() else None, visible_changes)
    return visible_changes, methods


def load_doc(path=None, visible_changes=None, methods=None):
    """cells.json 전체(_note 포함)를 읽고 검사한다. -> 원본 모양의 dict."""
    p = cells_path(path)
    vcs, ms = _refs(p, visible_changes, methods)
    doc = config._read_json(p)
    config.validate_cells(doc, vcs, ms, file=p.name)
    return doc


def load_cells(path=None, visible_changes=None, methods=None):
    """-> 셀 항목 목록 (모든 버전)."""
    return load_doc(path, visible_changes, methods)["cells"]


def versions_of(cells, cell_id):
    """한 셀의 모든 버전 항목 (버전 순)."""
    return sorted((c for c in cells if c["cell"] == cell_id), key=lambda c: c["version"])


def current(cells, cell_id):
    """한 셀의 현재 버전(가장 큰 버전) 항목. 없으면 KeyError."""
    vs = versions_of(cells, cell_id)
    if not vs:
        raise KeyError("unknown cell %r" % cell_id)
    return vs[-1]


def current_cells(cells):
    """-> {cell id: 현재 버전 항목} (파일에 처음 나온 순서)."""
    out = {}
    for c in cells:
        if c["cell"] not in out or c["version"] > out[c["cell"]]["version"]:
            out[c["cell"]] = c
    return out


def find_version(cells, cell_id, version):
    """정해진 버전 항목. 없으면 None."""
    for c in cells:
        if c["cell"] == cell_id and c["version"] == version:
            return c
    return None


def _dump(doc):
    """사람이 읽기 쉬운 모양으로 쓴다: 셀 하나가 한 줄 (지금 파일 모양과 같다)."""
    parts = []
    for k, v in doc.items():
        if k == "cells":
            rows = ",\n".join("    " + json.dumps(c, ensure_ascii=False) for c in v)
            parts.append('  "cells": [\n%s\n  ]' % rows)
        else:
            parts.append("  %s: %s" % (json.dumps(k), json.dumps(v, ensure_ascii=False)))
    return "{\n" + ",\n".join(parts) + "\n}\n"


def save_doc(doc, path=None, visible_changes=None, methods=None):
    """검사한 뒤 안전하게 저장한다 (임시 파일 -> os.replace). 검사에 실패하면 파일은 그대로다."""
    p = cells_path(path)
    vcs, ms = _refs(p, visible_changes, methods)
    config.validate_cells(doc, vcs, ms, file=p.name)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".cells-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(_dump(doc))
        os.replace(tmp, p)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return p


def _today():
    return datetime.date.today().isoformat()


def freeze(cell_id, path=None, today=None, visible_changes=None, methods=None):
    """현재 버전을 고정한다 (frozen=true, frozen_at=날짜, 버전 번호는 그대로).

    정면과 측면 프롬프트를 함께 고정한다 (둘 다 이 항목에 들어 있다).
    LoRA 셀이면 체크포인트와 강도도 함께 고정된다. 둘 중 하나라도 null 이면 고정하지 않고
    LoraNotSetError 를 낸다 (파일은 그대로).
    버린(dropped) 셀은 고정하지 않고 DroppedCellError 를 낸다 (파일은 그대로).
    이미 고정돼 있으면 아무것도 바꾸지 않는다 (처음 고정한 날짜를 지킨다).
    -> 고정된 항목 (복사본)
    """
    doc = load_doc(path, visible_changes, methods)
    entry = current(doc["cells"], cell_id)
    if is_dropped(entry):
        raise DroppedCellError(cell_id)
    if entry["frozen"]:
        return copy.deepcopy(entry)
    if is_lora_cell(entry):
        # 반쯤 정한 LoRA 셀이 마지막 라운드로 가지 않게 막는다
        missing = [k for k in LORA_FIELDS if entry.get(k) is None]
        if missing:
            raise LoraNotSetError(cell_id, missing)
    entry["frozen"] = True
    entry["frozen_at"] = today or _today()
    save_doc(doc, path, visible_changes, methods)
    return copy.deepcopy(entry)


def change_prompt(cell_id, new_prompt, view=FRONT, path=None, prompt_source=DEFAULT_NEW_SOURCE,
                  visible_changes=None, methods=None):
    """한 장면(view: "front" 기본 또는 "profile")의 편집 프롬프트를 바꾼다. 다른 장면 프롬프트는 그대로.

    - 현재 버전이 고정돼 있으면: 옛 항목은 그대로 두고, 버전 n+1 (frozen=false) 항목을 더한다.
      (LoRA 셀이면 체크포인트와 강도도 새 버전에 그대로 옮긴다.)
    - 고정 전이면: 그 자리에서 프롬프트만 고친다 (버전 번호 그대로).
    - 프롬프트가 지금과 같으면 아무것도 바꾸지 않는다.
    편집 프롬프트를 쓰지 않는 방법(A)이면 검사에서 ConfigError 가 난다.
    -> 바뀐(또는 새) 현재 버전 항목 (복사본)
    """
    if view not in VIEWS:
        raise ValueError("unknown view %r; only %s" % (view, list(VIEWS)))
    if not isinstance(new_prompt, str) or not new_prompt.strip():
        raise ValueError("new edit prompt must be a non-empty string")
    prompt_key, source_key = PROMPT_FIELDS[view]
    doc = load_doc(path, visible_changes, methods)
    entry = current(doc["cells"], cell_id)
    if entry.get(prompt_key) == new_prompt:
        return copy.deepcopy(entry)
    if entry["frozen"]:
        # 고정된 프롬프트는 고치지 않는다: 다음 버전을 새로 만든다 (다른 장면 프롬프트는 그대로 옮긴다)
        new = dict(entry)
        new.update(version=entry["version"] + 1, frozen=False, frozen_at=None)
        new[prompt_key] = new_prompt
        new[source_key] = prompt_source
        # 옛 버전 바로 뒤에 넣어 같은 셀끼리 모여 있게 한다
        idx = max(i for i, c in enumerate(doc["cells"]) if c["cell"] == cell_id)
        doc["cells"].insert(idx + 1, new)
        entry = new
    else:
        entry[prompt_key] = new_prompt
        entry[source_key] = prompt_source
    save_doc(doc, path, visible_changes, methods)
    return copy.deepcopy(entry)


def change_lora(cell_id, checkpoint=_NOT_GIVEN, strength=_NOT_GIVEN, path=None,
                visible_changes=None, methods=None):
    """LoRA 셀의 체크포인트({"folder", "file"} 또는 None)나 강도(양수 또는 None)를 바꾼다.

    change_prompt 와 똑같은 규칙이다:
    - 현재 버전이 고정돼 있으면: 옛 항목은 한 글자도 바꾸지 않고, 버전 n+1 (frozen=false) 항목을 더한다.
      두 프롬프트와 주지 않은 다른 LoRA 필드는 새 버전에 그대로 옮긴다.
    - 고정 전이면: 그 자리에서 고친다 (버전 번호 그대로).
    - 값이 지금과 같으면 아무것도 바꾸지 않는다.
    주지 않은 인자는 그대로 둔다. None 을 주면 그 필드를 null 로 되돌린다 (고정 전에만 의미가 있다).
    값이 틀리면 ValueError, LoRA 셀이 아니면 ConfigError (검사에서) 가 난다. 둘 다 파일은 그대로다.
    -> 바뀐(또는 새) 현재 버전 항목 (복사본)
    """
    given = {}
    if checkpoint is not _NOT_GIVEN:
        problem = config.lora_checkpoint_problem(checkpoint)
        if problem:
            raise ValueError("lora_checkpoint %s" % problem)
        given["lora_checkpoint"] = copy.deepcopy(checkpoint)
    if strength is not _NOT_GIVEN:
        problem = config.lora_strength_problem(strength)
        if problem:
            raise ValueError("lora_strength %s" % problem)
        given["lora_strength"] = strength
    if not given:
        raise ValueError("give a checkpoint, a strength or both")
    doc = load_doc(path, visible_changes, methods)
    entry = current(doc["cells"], cell_id)
    # 보통 셀(LoRA 필드 없음)이면 아래 save_doc 의 검사가 ConfigError 로 거절한다 (파일은 그대로)
    if all(k in entry and entry[k] == v for k, v in given.items()):
        return copy.deepcopy(entry)
    if entry["frozen"]:
        # 고정된 설정은 고치지 않는다: 다음 버전을 새로 만든다 (프롬프트와 다른 필드는 그대로 옮긴다)
        new = copy.deepcopy(entry)
        new.update(version=entry["version"] + 1, frozen=False, frozen_at=None)
        new.update(given)
        # 옛 버전 바로 뒤에 넣어 같은 셀끼리 모여 있게 한다
        idx = max(i for i, c in enumerate(doc["cells"]) if c["cell"] == cell_id)
        doc["cells"].insert(idx + 1, new)
        entry = new
    else:
        entry.update(given)
    save_doc(doc, path, visible_changes, methods)
    return copy.deepcopy(entry)

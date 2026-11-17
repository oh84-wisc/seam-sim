"""셀(cell) 목록 다루기: 현재 버전 찾기, 고정(freeze), 편집 프롬프트 바꾸기.

셀 = 보이는 변화 하나 x 방법 하나 x 편집 프롬프트 버전 하나 (예: "P-01.B2" 버전 1).
cells.json 모양: {"cells": [{"cell", "visible_change", "method", "version", "edit_prompt",
                             "prompt_source", "frozen", "frozen_at"}, ...]}
- 같은 "cell" 이름에 버전이 여러 개 있을 수 있다. 가장 큰 버전이 "현재 버전"이다.
- 고정(freeze): 현재 버전에 frozen=true 와 고정 날짜를 적는다. 버전 번호는 그대로다.
- 고정된 셀의 프롬프트를 바꾸면, 옛 항목은 그대로 두고 버전 n+1 (frozen=false) 항목을 새로 더한다.
  그래서 옛 버전으로 만든 예시 그림과 평가는 옛 버전 번호를 그대로 가진다.
- 아직 고정 전인 셀의 프롬프트는 그 자리에서 고친다 (연습 단계).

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

    이미 고정돼 있으면 아무것도 바꾸지 않는다 (처음 고정한 날짜를 지킨다).
    -> 고정된 항목 (복사본)
    """
    doc = load_doc(path, visible_changes, methods)
    entry = current(doc["cells"], cell_id)
    if entry["frozen"]:
        return copy.deepcopy(entry)
    entry["frozen"] = True
    entry["frozen_at"] = today or _today()
    save_doc(doc, path, visible_changes, methods)
    return copy.deepcopy(entry)


def change_prompt(cell_id, new_prompt, path=None, prompt_source=DEFAULT_NEW_SOURCE,
                  visible_changes=None, methods=None):
    """편집 프롬프트를 바꾼다.

    - 현재 버전이 고정돼 있으면: 옛 항목은 그대로 두고, 버전 n+1 (frozen=false) 항목을 더한다.
    - 고정 전이면: 그 자리에서 프롬프트만 고친다 (버전 번호 그대로).
    - 프롬프트가 지금과 같으면 아무것도 바꾸지 않는다.
    편집 프롬프트를 쓰지 않는 방법(A)이면 검사에서 ConfigError 가 난다.
    -> 바뀐(또는 새) 현재 버전 항목 (복사본)
    """
    if not isinstance(new_prompt, str) or not new_prompt.strip():
        raise ValueError("new edit prompt must be a non-empty string")
    doc = load_doc(path, visible_changes, methods)
    entry = current(doc["cells"], cell_id)
    if entry["edit_prompt"] == new_prompt:
        return copy.deepcopy(entry)
    if entry["frozen"]:
        # 고정된 프롬프트는 고치지 않는다: 다음 버전을 새로 만든다
        new = dict(entry)
        new.update(version=entry["version"] + 1, edit_prompt=new_prompt, prompt_source=prompt_source,
                   frozen=False, frozen_at=None)
        # 옛 버전 바로 뒤에 넣어 같은 셀끼리 모여 있게 한다
        idx = max(i for i, c in enumerate(doc["cells"]) if c["cell"] == cell_id)
        doc["cells"].insert(idx + 1, new)
        entry = new
    else:
        entry["edit_prompt"] = new_prompt
        entry["prompt_source"] = prompt_source
    save_doc(doc, path, visible_changes, methods)
    return copy.deepcopy(entry)

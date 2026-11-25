"""샘플 얼굴 하나를 보관(archive)한다 (ADR 0013, `python -m simulator archive-face <face id>`).

같은 얼굴 id 로 얼굴을 새로 만들기 전에, 지금 얼굴의 흔적을 하나도 지우지 않고 옆으로 치운다.
  1. 파일 옮기기 (shutil.move, 절대 지우지 않는다):
     - 두 장면 그림 (등록부의 얼굴 폴더; 데이터 루트 안이든 밖이든)
     - 두 장면 얼굴 입력 폴더 face_inputs/<얼굴>/<장면>/
     - intake 윤곽 그림 overlays/intake/<얼굴>/<장면>/
     -> <데이터 루트>/archive/<얼굴>-<YYYY-MM-DD>/ 아래, 같은 하위 폴더 이름으로.
     없는 파일(반쯤 만든 얼굴)은 건너뛰고 "not present" 로 알린다.
  2. manifest 의 그 얼굴 기록마다 archived_face = '<얼굴>@<날짜>' 를 적는다 (안전한 저장).
  3. 등록부: archived_faces 에 옛 항목 전체 사본을 더하고, 살아 있는 항목을 v2 문서로 다시 채운다 (안전한 저장).

거절(아무것도 쓰기 전에 모두 검사, 명령은 종료 코드 2):
  등록부가 잘못됨, 모르는 얼굴 id, v2 줄이 없는 얼굴(face-02), 최종(final) 기록이 있는 얼굴,
  최종 라운드 평가가 있는 얼굴, 이미 있는 보관 폴더, 읽을 수 없는 manifest / 평가 파일.

실패 처리 ("파일이 허락하는 만큼 전부 아니면 전무"):
  - 옮기다 실패: 옮긴 것을 거꾸로 되돌리고, 등록부와 manifest 는 건드리지 않는다 (명령 종료 코드 1).
  - manifest 저장 실패: 파일을 되돌린다.
  - 등록부 저장 실패: manifest 를 원래 내용으로 다시 저장하고 파일을 되돌린다.
  되돌리기마저 실패하면 남은 상태와 손으로 되돌리는 방법을 알려 준다.

이 모듈의 어떤 길도 파일, 기록, 평가를 지우지 않는다. 되돌릴 때 이 명령이 새로 만든 빈 폴더만 치운다
(Path.rmdir: 비어 있지 않은 폴더는 애초에 치울 수 없다).
"""
import copy
import datetime
import json
import shutil
from pathlib import Path

from simulator import config, face_prompts_v2, manifest, paths, ratings, registry

ARCHIVE_ID_SEP = "@"
IMAGE_FOLDER_OUTSIDE_ROOT = "faces"   # 얼굴 폴더가 데이터 루트 밖이면 보관 폴더 안에서 이 이름을 쓴다


class ArchiveError(Exception):
    """apply 가 끝까지 가지 못했다. message 에 남은 상태와 되돌리는 방법이 들어간다."""


def archive_id(face_id, day):
    """보관 id: '<얼굴>@<YYYY-MM-DD>'."""
    return "%s%s%s" % (face_id, ARCHIVE_ID_SEP, day)


def _day(today):
    """날짜 값 -> 'YYYY-MM-DD'. None 이면 이 컴퓨터의 오늘 날짜."""
    if today is None:
        today = datetime.date.today()
    return today.isoformat() if hasattr(today, "isoformat") else str(today)


def _files_under(folder):
    """폴더 안의 모든 파일 (하위 폴더 포함, 이름 순). 폴더가 없으면 빈 목록."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.rglob("*") if p.is_file() or p.is_symlink())


def _intake_overlay_dir(face_id, view, root):
    """intake 윤곽 그림 폴더 overlays/intake/<얼굴>/<장면>/ (commands.save_intake_overlays 가 쓰는 자리)."""
    from simulator import commands   # 명령 모듈이 이 모듈을 부르므로 여기서 늦게 읽는다
    return paths.overlays_dir(root) / commands.INTAKE_OVERLAY_FOLDER / face_id / view


def _image_dest(src, folder, root, target):
    """그림 파일이 보관 폴더 안에서 갈 자리. 얼굴 폴더가 데이터 루트 안이면 같은 상대 경로, 밖이면 faces/."""
    try:
        rel = Path(folder).resolve().relative_to(Path(root).resolve())
    except ValueError:
        rel = Path(IMAGE_FOLDER_OUTSIDE_ROOT)
    return target / rel / src.name


def _ratings_problem_ids(path, record_ids):
    """평가 파일에서 이 얼굴 기록에 붙은 최종 라운드 평가 id 목록 (평가 파일은 읽기만 한다)."""
    doc = ratings.load(path=path)
    return sorted(rid for rid, e in doc["entries"].items() if e["round"] == ratings.FINAL and rid in record_ids)


def _placeholder_hits(path, marked_ids):
    """임시 예시 목록 중 표시할 기록을 가리키는 것 -> ([(보이는 변화, 기록 id)], 읽기 문제 글 또는 None)."""
    if path is None:
        return [], None
    path = Path(path)
    if not path.is_file():
        return [], None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as ex:
        return [], "could not read %s (%s); check its lines by hand" % (path, ex)
    raw = doc.get("placeholders") if isinstance(doc, dict) else None
    if not isinstance(raw, dict):
        return [], None
    return [(vc, ill) for vc, ill in raw.items() if isinstance(ill, str) and ill in marked_ids], None


def _reset_entry(entry, filled):
    """살아 있는 얼굴 항목을 새 얼굴 등록 전 모양으로 바꾼다 (그 자리에서 고친다).

    해시, 날짜, 상태 -> null; 주인 확인 -> null; 특징 -> v2 계획 값 (확인 안 됨);
    후속 메시지 -> []; 정면/측면 얼굴 프롬프트 -> v2 문서를 채운 글. 파일 이름, 출처, 메모, 역할은 그대로.
    """
    for view in config.VIEWS:
        v = entry["views"][view]
        v["image_sha256"] = None
        v["generated_on"] = None
        v["follow_ups"] = []
    entry["views"][registry.FRONT]["face_prompt"] = filled["front_prompt"]
    entry["views"][registry.PROFILE]["face_prompt"] = filled["profile_prompt"]
    entry["status"] = None
    entry["owner_checks"] = {k: None for k in entry["owner_checks"]}
    entry["traits"] = {t: {"value": val, "confirmed": False} for t, val in filled["planned_traits"].items()}


def plan(face_id, root, registry_path, today=None, ratings_path=None, placeholders_path=None, v2_doc=None):
    """보관 계획을 만든다. 아무것도 쓰지 않는다 (--check 와 진짜 실행이 같은 계획을 쓴다).

    face_id: 보관할 얼굴. root: 데이터 루트. registry_path: 등록부 파일.
    today: 날짜 (datetime.date 또는 'YYYY-MM-DD'; None 이면 오늘). ratings_path: 평가 파일 (읽기만).
    placeholders_path: 임시 예시 목록 (읽기만, 없으면 알림 없음). v2_doc: face_prompts_v2.read() 결과 (테스트용).

    -> {"face_id", "date", "archive_id",
        "root": Path, "archive_dir": Path, "archive_folder": 데이터 루트 기준 상대 경로 글자,
        "registry_path": Path,
        "refusals": [영어 문장, ...]   (비어 있지 않으면 apply 하면 안 된다),
        "moves": [{"what": str, "src": Path, "dst": Path}, ...]   (옮길 파일, 순서대로),
        "not_present": [{"what": str, "path": Path}, ...]   (없어서 건너뛸 것),
        "records": [표시할 manifest 기록 dict, ...],
        "placeholders": [(보이는 변화 id, 기록 id), ...], "placeholder_problem": str | None,
        "registry_doc": 저장할 새 등록부 dict | None, "manifest_doc": 저장할 새 manifest dict | None,
        "manifest_before": 원래 manifest dict | None}
    """
    root = Path(paths.data_root(root))
    day = _day(today)
    aid = archive_id(face_id, day)
    target = paths.face_archive_dir(face_id, day, root)
    out = {"face_id": face_id, "date": day, "archive_id": aid, "root": root, "archive_dir": target,
           "archive_folder": target.relative_to(root).as_posix(), "registry_path": Path(registry_path),
           "refusals": [], "moves": [], "not_present": [], "records": [], "placeholders": [],
           "placeholder_problem": None, "registry_doc": None, "manifest_doc": None, "manifest_before": None}
    refuse = out["refusals"].append

    # 1. 등록부: 읽히고 규칙에 맞아야 한다. 아니면 더 볼 수 없다
    try:
        raw = json.loads(Path(registry_path).read_text(encoding="utf-8"))
        reg = registry.validate_registry(raw, file=Path(registry_path).name)
    except (OSError, ValueError, config.ConfigError) as ex:
        refuse("the registry %s is not valid (%s); fix it first, nothing was archived" % (registry_path, ex))
        return out
    # 2. 모르는 얼굴 id (오타로 다른 얼굴을 지우지 않게)
    entry = reg["faces"].get(face_id)
    if entry is None:
        refuse("unknown face id %r; the registry has %s" % (face_id, ", ".join(reg["faces"])))
        return out

    # 3. v2 줄: 새로 채울 프롬프트와 계획 특징 (face-02 처럼 줄이 없으면 거절)
    filled = None
    try:
        filled = face_prompts_v2.fill(face_id, v2_doc)
    except face_prompts_v2.NoV2RowError as ex:
        refuse("%s has no row in the v2 face prompts doc, so its entry cannot be reset (%s)" % (face_id, ex))
    except (OSError, config.ConfigError) as ex:
        refuse("could not read the v2 face prompts doc (%s)" % ex)

    # 4. manifest: 이 얼굴의 기록. 최종(final) 기록이 하나라도 있으면 거절 (통과 기준 증거를 보관하지 않는다)
    mdoc = None
    try:
        mdoc = manifest.load(root)
    except (OSError, ValueError) as ex:
        refuse("could not read the records file %s (%s)" % (paths.manifest_path(root), ex))
    face_records = [r for r in mdoc["records"] if r.get("face_id") == face_id] if mdoc is not None else []
    finals = [r["id"] for r in face_records if r.get("kind") == manifest.FINAL]
    if finals:
        refuse("%s has %d final illustration record(s) (%s); final-round evidence is never archived"
               % (face_id, len(finals), ", ".join(finals)))
    # 이미 보관된 기록은 처음 보관 id 를 그대로 둔다 (아무도 그 값을 바꾸거나 지우지 않는다)
    out["records"] = [r for r in face_records if manifest.is_current(r)]

    # 5. 평가 파일: 이 얼굴 기록의 최종 라운드 평가가 있으면 거절 (평가 파일은 읽기만)
    if ratings_path is not None:
        try:
            rated = _ratings_problem_ids(ratings_path, {r["id"] for r in face_records})
        except (OSError, ValueError) as ex:
            rated = []
            refuse("could not read the ratings file %s (%s)" % (ratings_path, ex))
        if rated:
            refuse("%s has %d final-round rating(s) (%s) in %s; final-round evidence is never archived"
                   % (face_id, len(rated), ", ".join(rated), ratings_path))

    # 6. 같은 날짜의 보관 폴더가 이미 있으면 거절 (첫 보관을 덮어쓰지 않는다)
    if target.exists():
        refuse("the archive folder %s already exists; an archive is never overwritten (try again another day "
               "or move that folder aside by hand)" % target)

    # 7. 옮길 파일 목록: 그림 두 장, 얼굴 입력 두 폴더, intake 윤곽 그림 두 폴더
    folder = registry.faces_folder(reg)
    for view in config.VIEWS:
        src = folder / registry.view_file(entry, view)
        what = "%s image" % view
        if src.is_file():
            out["moves"].append({"what": what, "src": src, "dst": _image_dest(src, folder, root, target)})
        else:
            out["not_present"].append({"what": what, "path": src})
    for what, src_dir in [("%s face input" % v, paths.face_input_dir(face_id, v, root)) for v in config.VIEWS] + \
                         [("%s intake overlays" % v, _intake_overlay_dir(face_id, v, root)) for v in config.VIEWS]:
        files = _files_under(src_dir)
        if not files:
            out["not_present"].append({"what": what, "path": src_dir})
        for f in files:
            out["moves"].append({"what": what, "src": f, "dst": target / f.relative_to(root)})

    # 8. 임시 예시 알림 (목록 파일은 바꾸지 않는다)
    marked_ids = {r["id"] for r in out["records"]}
    out["placeholders"], out["placeholder_problem"] = _placeholder_hits(placeholders_path, marked_ids)

    # 9. 저장할 새 manifest (표시할 기록이 있을 때만)
    if mdoc is not None and out["records"]:
        new_m = copy.deepcopy(mdoc)
        for r in new_m["records"]:
            if r["id"] in marked_ids:
                r[manifest.ARCHIVED_FACE] = aid
        out["manifest_before"] = mdoc
        out["manifest_doc"] = new_m

    # 10. 저장할 새 등록부: 옛 항목 사본을 더하고 살아 있는 항목을 다시 채운다. 쓰기 전에 규칙 검사
    if filled is not None and not out["refusals"]:
        new_r = copy.deepcopy(raw)
        live = next(e for e in new_r["faces"] if e["id"] == face_id)
        item = {"archive_id": aid, "face_id": face_id, "archived_on": day, "folder": out["archive_folder"],
                "entry": copy.deepcopy(live)}
        new_r.setdefault("archived_faces", []).append(item)
        _reset_entry(live, filled)
        try:
            registry.validate_registry(new_r, file=Path(registry_path).name)
        except config.ConfigError as ex:
            refuse("the archived registry would not be valid (%s); nothing was archived" % ex)
        else:
            out["registry_doc"] = new_r
    return out


# ---------------- 실행 ----------------
def move_file(src, dst):
    """파일 하나를 옮긴다 (복사 후 지우기가 아니라 이름 바꾸기; 다른 디스크면 shutil 이 복사 뒤 옮긴다)."""
    shutil.move(str(src), str(dst))


def _make_parents(folder, created):
    """폴더를 (위에서부터) 만든다. 새로 만든 폴더만 created 에 순서대로 적는다 (되돌릴 때 빈 폴더만 치운다)."""
    folder = Path(folder)
    missing = []
    while not folder.exists():
        missing.append(folder)
        folder = folder.parent
    for f in reversed(missing):
        f.mkdir()
        created.append(f)


def _drop_empty_created(created):
    """이 명령이 만든 폴더를 깊은 것부터 치운다. 비어 있을 때만 (파일은 절대 지우지 않는다)."""
    for f in reversed(created):
        try:
            f.rmdir()
        except OSError:
            pass   # 비어 있지 않거나 이미 없다: 그대로 둔다


def _move_back(done, created):
    """옮긴 파일을 거꾸로 되돌린다. -> 되돌리지 못한 줄 목록 (영어)."""
    problems = []
    for m in reversed(done):
        try:
            move_file(m["dst"], m["src"])
        except Exception as ex:   # 하나가 실패해도 나머지는 계속 되돌린다
            problems.append("%s is still at %s (move it back to %s by hand: %s)" % (m["what"], m["dst"], m["src"], ex))
    _drop_empty_created(created)
    return problems


def apply(p, log=None):
    """plan() 의 계획을 실행한다. 거절이 있는 계획은 받지 않는다 (ValueError).

    log: 줄 하나를 받는 함수 (옮긴 파일마다 부른다). 없으면 조용히.
    -> {"moved": [옮긴 move dict], "marked": [표시한 기록 id], "registry_path": Path}
    실패하면 ArchiveError (메시지 = 남은 상태와 되돌리는 방법). 옮기기 실패면 파일은 되돌려져 있고
    등록부와 manifest 는 그대로다.
    """
    if p["refusals"]:
        raise ValueError("this plan has refusals; nothing to apply")
    say = log if log is not None else (lambda _line: None)
    root = p["root"]
    done, created = [], []
    # 1. 파일 옮기기. 하나라도 실패하면 거꾸로 되돌리고 멈춘다 (등록부와 manifest 는 아직 그대로)
    for m in p["moves"]:
        try:
            _make_parents(m["dst"].parent, created)
            move_file(m["src"], m["dst"])
        except Exception as ex:
            left = _move_back(done, created)
            raise ArchiveError(_failure_text("moving %s %s failed (%s)" % (m["what"], m["src"], ex),
                                             "the %d file(s) moved so far were moved back" % len(done), left,
                                             "registry and records file unchanged"))
        done.append(m)
        say(m)
    # 2. manifest 저장 (안전한 저장). 실패하면 파일을 되돌린다
    marked = [r["id"] for r in p["records"]]
    if p["manifest_doc"] is not None:
        try:
            manifest.save(p["manifest_doc"], root)
        except Exception as ex:
            left = _move_back(done, created)
            raise ArchiveError(_failure_text("saving the records file %s failed (%s)" % (paths.manifest_path(root), ex),
                                             "the %d moved file(s) were moved back" % len(done), left,
                                             "registry and records file unchanged"))
    # 3. 등록부 저장 (안전한 저장). 실패하면 manifest 를 원래대로 다시 쓰고 파일을 되돌린다
    try:
        registry.save_registry(p["registry_doc"], p["registry_path"])
    except Exception as ex:
        notes = []
        if p["manifest_doc"] is not None:
            try:
                manifest.save(p["manifest_before"], root)
                notes.append("records file restored (no record is marked)")
            except Exception as ex2:
                notes.append("records file NOT restored (%s): the %d record(s) of %s still carry %s=%s; take "
                             "that field off them by hand" % (ex2, len(marked), p["face_id"], manifest.ARCHIVED_FACE,
                                                               p["archive_id"]))
        left = _move_back(done, created)
        raise ArchiveError(_failure_text("saving the registry %s failed (%s)" % (p["registry_path"], ex),
                                         "the %d moved file(s) were moved back" % len(done), left,
                                         "registry unchanged; " + "; ".join(notes or ["records file unchanged"])))
    return {"moved": done, "marked": marked, "registry_path": p["registry_path"]}


def _failure_text(what, moved_back, left, rest):
    """실패 설명 한 덩어리: 무엇이 실패했는지, 무엇을 되돌렸는지, 손으로 되돌릴 것."""
    if left:
        return "%s; %s except: %s; %s" % (what, moved_back, "; ".join(left), rest)
    return "%s; %s; %s" % (what, moved_back, rest)

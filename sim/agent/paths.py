"""채팅 에이전트의 로컬 데이터 경로. 모두 <데이터 루트>/agent/ 아래에 있고, git이 무시한다 (sim/data/).

데이터 루트는 시뮬레이터와 같다 (simulator.paths.data_root): root를 주면 그 폴더, 아니면 sim/data/.
테스트는 임시 폴더를 root로 넘겨서 실제 데이터 폴더를 건드리지 않는다.
"""
import re

from simulator import paths as sim_paths

# 출처 id 모양: 소문자, 숫자, '-', '_' 만 (파일 이름으로 쓰므로 경로 밖으로 나가지 못하게)
SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def agent_dir(root=None):
    """에이전트 데이터 폴더: <데이터 루트>/agent/."""
    return sim_paths.data_root(root) / "agent"


def accounts_db_path(root=None):
    """계정, 건강 프로필, 상담 노트를 담는 SQLite 파일."""
    return agent_dir(root) / "accounts.sqlite3"


def usage_log_path(root=None):
    """모델 호출마다 한 줄씩 쓰는 사용량(토큰, 예상 비용) 기록."""
    return agent_dir(root) / "usage.jsonl"


def trace_log_path(root=None):
    """대화 턴마다 한 줄씩 쓰는 추적 기록 (평가와 디버깅용)."""
    return agent_dir(root) / "traces.jsonl"


def sources_dir(root=None):
    """승인된 출처 페이지의 저장된 원문 폴더."""
    return agent_dir(root) / "sources"


def source_text_path(source_id, root=None):
    """출처 하나의 저장된 원문: sources/<id>.txt. id 모양이 이상하면 거절한다."""
    if not isinstance(source_id, str) or not SOURCE_ID_RE.match(source_id):
        raise ValueError("bad source id %r" % (source_id,))
    return sources_dir(root) / ("%s.txt" % source_id)


def sources_check_path(root=None):
    """sources 명령이 남기는 검사 결과 (해시 확인, 토큰 합계)."""
    return agent_dir(root) / "sources_check.json"


def eval_dir(root=None):
    """평가 실행 결과(추적, 결과 파일, 보고서) 폴더."""
    return agent_dir(root) / "eval"


def default_agent_paths(root=None):
    """이름 -> 경로. git check-ignore 검사와 폴더 만들기에 쓴다."""
    return {
        "agent": agent_dir(root),
        "accounts_db": accounts_db_path(root),
        "usage_log": usage_log_path(root),
        "trace_log": trace_log_path(root),
        "sources": sources_dir(root),
        "sources_check": sources_check_path(root),
        "eval": eval_dir(root),
    }


def ensure_agent_dirs(root=None):
    """에이전트 폴더들(agent/, sources/, eval/)을 만든다. 파일은 만들지 않는다. agent 폴더를 돌려준다."""
    for name in ("agent", "sources", "eval"):
        default_agent_paths(root)[name].mkdir(parents=True, exist_ok=True)
    return agent_dir(root)

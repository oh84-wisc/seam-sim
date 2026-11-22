"""승인된 출처(Approved source)를 읽고, 모델에 보낼 문서 블록으로 만들고, 검사 결과를 확인한다 (ADR 0009).

    ../.venv/bin/python -m agent.sources [--data-root DIR] [--list FILE] [--env FILE]   (sim/ 폴더에서)

정의 (저장할 때와 확인할 때 똑같이 쓴다):
- 저장된 원문 = <데이터 루트>/agent/sources/<id>.txt 파일의 바이트 그대로 (UTF-8).
  text_sha256 = 그 파일 바이트의 SHA-256 (소문자 16진수 64자). 줄바꿈이나 BOM을 바꾸지 않는다.
  text_hash(text) 는 같은 값을 문자열에서 계산한다: sha256(text.encode("utf-8")).
  파일을 바이트로 읽어서 UTF-8로 풀면(엄격하게) 다시 인코딩한 바이트가 원래와 같으므로 둘은 언제나 같다.
- 목록 지문(fingerprint) = 승인된 항목들의 (id, text_sha256, title, url) 를 목록 순서대로,
  그리고 설정의 모델 이름을 JSON 으로 적은 것의 SHA-256. 승인 항목이 하나 늘거나 빠지거나,
  원문 해시/제목/순서/모델이 바뀌면 지문이 달라져서 예전 검사 기록은 맞지 않게 된다.
- 검사 기록 = paths.sources_check_path(root) (sources_check.json):
    {"fingerprint": str, "total_tokens": int, "limit": int, "date": "YYYY-MM-DD",
     "model": str, "source_ids": [str, ...]}
  sources 명령이 통과했을 때만 쓴다. 실패하면 기록 파일을 지운다 (남은 기록이 통과로 보이지 않게).

check_ready() 가 False 인 경우 (이유는 아래 REASON_* 코드로 시작한다):
- 승인된 출처가 하나도 없다 (출처 없이는 아무 질문에도 답할 수 없으므로 준비 안 됨으로 본다)
- 원문 파일이 없다 / 해시가 다르다 / 목록이나 설정을 읽을 수 없다
- 기록이 없다 / 기록이 깨졌다 / 기록이 다른 목록(지문)에 대한 것이다 / 기록된 합계가 한도 이상이다

명령의 끝 코드: 0 = 통과(기록 씀), 1 = 검사 실패(기록 지움), 2 = 시작하지 못함 (설정·목록이 잘못됨, 키 없음).
모델 호출 실패(API 오류, 시간 초과, 예산 도달)는 검사 실패(1)로 본다.
화면 문구는 영어이고 API 키는 절대 출력하지 않는다.
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import date
from pathlib import Path

from simulator import paths as sim_paths
from simulator.config import ConfigError

from agent import model_client, paths, settings

# check_ready 이유 코드 (이유 문자열은 "코드" 또는 "코드: 자세한 내용")
REASON_BAD_CONFIG = "bad_config"
REASON_BAD_LIST = "bad_list"
REASON_NO_APPROVED = "no_approved_sources"
REASON_MISSING_TEXT = "missing_text"
REASON_HASH_MISMATCH = "hash_mismatch"
REASON_NO_CHECK = "no_check"
REASON_BAD_CHECK = "bad_check_record"
REASON_OTHER_LIST = "check_for_other_list"
REASON_OVER_LIMIT = "over_limit"

# 토큰 세기 요청에 붙이는 아주 짧은 사용자 글 (문서 블록만으로는 메시지를 보낼 수 없다)
COUNT_PROBE_TEXT = "."

DEFAULT_ENV_PATH = sim_paths.SIM_DIR.parent / ".env"


# ---------- 해시와 원문 ----------
def text_hash(text):
    """문자열의 SHA-256 (UTF-8 바이트 기준). 저장된 파일 바이트의 해시와 같다."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def bytes_hash(data):
    """저장된 파일 바이트의 SHA-256."""
    return hashlib.sha256(data).hexdigest()


def read_text(source_id, data_root=None):
    """저장된 원문 -> (문자열, 해시). 파일이 없으면 FileNotFoundError, UTF-8 이 아니면 UnicodeDecodeError."""
    raw = paths.source_text_path(source_id, data_root).read_bytes()
    return raw.decode("utf-8"), bytes_hash(raw)


# ---------- 목록 ----------
def load_list(list_path=None, config=None):
    """출처 목록을 읽고 검사한다 (설정이 있으면 주제도 확인). ConfigError/OSError 를 그대로 던진다."""
    topics = config.get("source_topics") if config else None
    return settings.load_source_list(list_path, topics=topics)


def approved_entries(entries):
    """approved 가 true 인 항목만, 목록 순서 그대로."""
    return [e for e in entries if e.get("approved") is True]


def fingerprint(entries, model):
    """승인된 항목들의 지문. entries 에 승인 안 된 항목이 섞여 있어도 승인된 것만 쓴다."""
    items = [[e["id"], e["text_sha256"], e["title"], e["url"]] for e in approved_entries(entries)]
    doc = json.dumps({"model": model, "sources": items}, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":"))
    return hashlib.sha256(doc.encode("utf-8")).hexdigest()


# ---------- 문서 블록 ----------
def document_blocks(entries, data_root=None):
    """승인된 출처마다 문서 블록 하나 (목록 순서). 마지막 블록에만 cache_control (캐시 지점 하나).

    블록 i 의 응답 인용은 document_index == i 로 돌아온다 -> citation_source(entries, i) 로 찾는다.
    원문 파일이 없으면 FileNotFoundError (부르기 전에 check_ready 로 확인한다).
    """
    blocks = []
    for e in approved_entries(entries):
        text, _ = read_text(e["id"], data_root)
        blocks.append({
            "type": "document",
            "source": {"type": "text", "media_type": "text/plain", "data": text},
            "title": e["title"],
            "citations": {"enabled": True},
        })
    # 출처 묶음 전체가 고정된 앞부분이므로, 마지막 출처 뒤에 캐시 지점을 하나 둔다
    if blocks:
        blocks[-1]["cache_control"] = {"type": "ephemeral"}
    return blocks


def document_index_map(entries):
    """document_index -> {"id", "title", "url", "publisher"} 목록 (document_blocks 와 같은 순서)."""
    return [{"id": e["id"], "title": e["title"], "url": e["url"], "publisher": e["publisher"]}
            for e in approved_entries(entries)]


def citation_source(entries, document_index):
    """인용의 document_index -> 출처 정보 dict. 범위 밖이거나 정수가 아니면 None."""
    m = document_index_map(entries)
    if isinstance(document_index, bool) or not isinstance(document_index, int):
        return None
    if 0 <= document_index < len(m):
        return m[document_index]
    return None


# ---------- 원문 확인 ----------
def check_texts(entries, data_root=None):
    """승인된 항목마다 원문이 있고 해시가 맞는지 본다 -> 문제 목록 [(코드, id)] (없으면 [])."""
    problems = []
    for e in approved_entries(entries):
        try:
            _, h = read_text(e["id"], data_root)
        except FileNotFoundError:
            problems.append((REASON_MISSING_TEXT, e["id"]))
            continue
        except (OSError, UnicodeDecodeError):
            # 읽을 수 없거나 UTF-8 이 아니면 해시를 믿을 수 없다
            problems.append((REASON_HASH_MISMATCH, e["id"]))
            continue
        if h != e["text_sha256"]:
            problems.append((REASON_HASH_MISMATCH, e["id"]))
    return problems


# ---------- 검사 기록 ----------
def read_record(data_root=None):
    """검사 기록 dict, 없으면 None. 깨졌으면 ValueError."""
    p = paths.sources_check_path(data_root)
    try:
        raw = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    doc = json.loads(raw)   # 깨진 JSON 은 ValueError (JSONDecodeError)
    if not isinstance(doc, dict):
        raise ValueError("check record must be an object")
    for k, typ in (("fingerprint", str), ("total_tokens", int), ("limit", int), ("date", str)):
        if not isinstance(doc.get(k), typ) or isinstance(doc.get(k), bool):
            raise ValueError("check record field %s is missing or wrong" % k)
    return doc


def write_record(data_root, record):
    """기록을 임시 파일에 쓰고 바꿔 끼운다 (반쯤 쓴 파일이 남지 않게)."""
    p = paths.sources_check_path(data_root)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, p)
    return p


def remove_record(data_root=None):
    """예전 기록을 지운다 (실패한 검사 뒤에 통과로 보이지 않게)."""
    p = paths.sources_check_path(data_root)
    try:
        p.unlink()
    except FileNotFoundError:
        pass


def check_ready(data_root=None, list_path=None, config=None, config_path=None):
    """채팅을 시작해도 되는지 -> (ok, reason). ok 이면 reason 은 None. 모델은 부르지 않는다."""
    try:
        cfg = config if config is not None else settings.load_agent_config(config_path)
    except (ConfigError, OSError) as e:
        return False, "%s: %s" % (REASON_BAD_CONFIG, e)
    try:
        entries = load_list(list_path, cfg)
    except (ConfigError, OSError) as e:
        return False, "%s: %s" % (REASON_BAD_LIST, e)
    approved = approved_entries(entries)
    if not approved:
        return False, REASON_NO_APPROVED
    # 1) 원문이 모두 있고 해시가 맞는가
    problems = check_texts(entries, data_root)
    if problems:
        code, sid = problems[0]
        return False, "%s: %s" % (code, sid)
    # 2) 기록이 있고, 지금 목록에 대한 것이고, 한도 아래인가
    try:
        rec = read_record(data_root)
    except (OSError, ValueError) as e:
        return False, "%s: %s" % (REASON_BAD_CHECK, e)
    if rec is None:
        return False, REASON_NO_CHECK
    if rec["fingerprint"] != fingerprint(entries, cfg["model"]):
        return False, REASON_OTHER_LIST
    limit = int(cfg["sources_token_limit"])
    if rec["total_tokens"] >= limit:
        return False, "%s: %d >= %d" % (REASON_OVER_LIMIT, rec["total_tokens"], limit)
    return True, None


# ---------- 토큰 세기 ----------
def count_request(blocks):
    """토큰 세기 요청 본문: 모든 문서 블록 + 아주 짧은 사용자 글 하나 (model 은 클라이언트가 채운다)."""
    return {"messages": [{"role": "user",
                          "content": list(blocks) + [{"type": "text", "text": COUNT_PROBE_TEXT}]}]}


# ---------- 명령 ----------
def build_parser():
    p = argparse.ArgumentParser(prog="python -m agent.sources",
                                description="Check the approved sources' saved texts and hashes, count their "
                                            "tokens (free endpoint, still logged) and record the result.")
    p.add_argument("--data-root", default=None,
                   help="data root folder (default: sim/data/); texts are <root>/agent/sources/<id>.txt")
    p.add_argument("--list", default=None, help="source list file (default: sim/source_list.json)")
    p.add_argument("--env", default=None, help="file holding ANTHROPIC_API_KEY (default: the repo .env)")
    p.add_argument("--config", default=None, help="agent config file (default: sim/agent_config.json)")
    return p


def main(argv=None, client=None, transport=None, out=None, err=None, today=None):
    """-> 끝 코드 (0, 1, 2). 테스트는 client(ModelClient) 또는 transport(FakeTransport)를 넣는다.

    둘 다 없을 때만 --env 파일에서 키를 읽어 진짜 전송을 만든다.
    """
    out = out or sys.stdout
    err = err or sys.stderr
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as e:   # --help 는 0, 잘못된 인자는 2
        return e.code if isinstance(e.code, int) else 2
    today = today or date.today()
    root = args.data_root

    # 1) 설정과 목록 읽기 (잘못되면 시작하지 않는다)
    try:
        cfg = settings.load_agent_config(args.config)
    except (ConfigError, OSError) as e:
        print("sources: cannot read the agent config: %s" % e, file=err)
        return 2
    try:
        entries = load_list(args.list, cfg)
    except (ConfigError, OSError) as e:
        print("sources: cannot read the source list: %s" % e, file=err)
        return 2

    # 2) 모델 클라이언트 준비 (키가 없으면 시작하지 않는다). 키는 화면에 쓰지 않는다
    if client is None:
        if transport is None:
            env_path = Path(args.env) if args.env else DEFAULT_ENV_PATH
            try:
                key = model_client.read_api_key(env_path)
            except OSError:
                key = None
            if not key:
                print("sources: no ANTHROPIC_API_KEY in %s" % env_path, file=err)
                return 2
            transport = model_client.real_transport(key)
        client = model_client.ModelClient(transport, data_root=root, config=cfg)

    limit = int(cfg["sources_token_limit"])

    def fail(msg):
        # 실패하면 예전 기록을 지워서 check_ready 가 False 가 되게 한다
        remove_record(root)
        print("sources: check FAILED: %s" % msg, file=out)
        print("sources: no valid check is recorded; chat stays closed", file=out)
        return 1

    # 3) 승인된 항목이 있는가
    approved = approved_entries(entries)
    if not approved:
        return fail("no approved sources in the list")

    # 4) 원문과 해시 확인
    problems = check_texts(entries, root)
    for code, sid in problems:
        what = "saved text is missing" if code == REASON_MISSING_TEXT else "saved text hash does not match the list"
        print("  %s: %s" % (sid, what), file=out)
    if problems:
        return fail("%d of %d approved sources have a problem" % (len(problems), len(approved)))
    print("%d approved sources: texts present, hashes match" % len(approved), file=out)

    # 5) 토큰 세기 (무료 엔드포인트, 사용량 기록에는 남는다)
    blocks = document_blocks(entries, root)
    try:
        resp = client.count_tokens(**count_request(blocks))
    except model_client.BudgetReached as e:
        return fail("model budget reached (%s)" % e.reason)
    except model_client.ModelError as e:
        return fail(str(e))
    total = getattr(resp, "input_tokens", None)
    if isinstance(total, bool) or not isinstance(total, int) or total < 0:
        return fail("token count response has no input_tokens")
    print("token total: %d (limit %d)" % (total, limit), file=out)
    if total >= limit:
        return fail("token total %d is not under the limit %d" % (total, limit))

    # 6) 통과: 기록 쓰기
    record = {
        "fingerprint": fingerprint(entries, cfg["model"]),
        "total_tokens": total,
        "limit": limit,
        "date": today.isoformat(),
        "model": cfg["model"],
        "source_ids": [e["id"] for e in approved],
    }
    try:
        p = write_record(root, record)
    except OSError as e:
        remove_record(root)
        print("sources: cannot write the check record: %s" % e, file=err)
        return 1
    print("sources: check passed, recorded in %s" % p, file=out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

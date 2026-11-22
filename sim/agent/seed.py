"""`python -m agent.seed` (sim/ 폴더에서 실행): 가상의 예시 계정을 계정 저장소에 넣는다 (ADR 0010).

    ../.venv/bin/python -m agent.seed [--data-root DIR] [--accounts FILE]

- 예시 계정 파일(기본 sim/demo_accounts.example.json)을 settings.load_demo_accounts 로 읽고 검사한다.
  계정, 비밀번호, 생년월일, 건강 프로필은 모두 지어낸 것이고 프로필 글에는 '(예시)'가 붙어 있다.
- 이미 있는 id는 건드리지 않고 건너뛴다 (다시 실행해도 안전).
- 끝 코드: 0 = 모두 추가, 1 = 일부(또는 전부) 건너뜀, 2 = 시작하지 못함 (파일이 잘못됨, 데이터 루트에 쓸 수 없음).
- 화면에는 id만 쓰고 비밀번호는 쓰지 않는다.
"""
import argparse
import sqlite3
import sys
from datetime import date

from simulator.config import ConfigError

from agent import accounts, paths, settings


def build_parser():
    p = argparse.ArgumentParser(prog="python -m agent.seed",
                                description="Add the fictional demo accounts (and their (예시) health profiles) "
                                            "to the local accounts store. Existing IDs are skipped.")
    p.add_argument("--data-root", default=None,
                   help="data root folder (default: sim/data/); the store is <root>/agent/accounts.sqlite3")
    p.add_argument("--accounts", default=None,
                   help="demo accounts file (default: sim/demo_accounts.example.json)")
    return p


def main(argv=None, out=None, err=None, today=None):
    """-> 끝 코드 (0, 1, 2). today는 테스트용 (성인 확인 날짜)."""
    out = out or sys.stdout
    err = err or sys.stderr
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as e:   # --help 는 0, 잘못된 인자는 2
        return e.code if isinstance(e.code, int) else 2
    today = today or date.today()

    # 1) 예시 계정 파일 읽기 (잘못되면 시작하지 않는다)
    try:
        demo = settings.load_demo_accounts(args.accounts, today=today)
    except (ConfigError, OSError) as e:
        print("seed: cannot read the demo accounts file: %s" % e, file=err)
        return 2

    # 2) 계정 저장소 열기 (폴더를 만들 수 없거나 DB를 열 수 없으면 시작하지 않는다)
    db_path = paths.accounts_db_path(args.data_root)
    try:
        store = accounts.open(db_path)
    except (OSError, sqlite3.Error) as e:
        print("seed: cannot open the accounts store at %s: %s" % (db_path, e), file=err)
        return 2

    # 3) 계정마다 추가. 이미 있으면 건너뛴다
    added, skipped = [], []
    for a in demo:
        aid = a["id"]
        if store.has_account(aid):
            skipped.append(aid)
            print("skipped %s: already exists" % aid, file=out)
            continue
        try:
            store.create_account(aid, a["password"], a["birth_date"], today=today, profile=a["profile"])
        except accounts.AccountError as e:
            # 예: 동시에 다른 곳에서 같은 id를 만든 경우 (E_ID_TAKEN)
            skipped.append(aid)
            print("skipped %s: %s (%s)" % (aid, e, e.error_key), file=out)
            continue
        added.append(aid)
        print("added %s" % aid, file=out)

    print("%d added, %d skipped (store: %s)" % (len(added), len(skipped), db_path), file=out)
    return 1 if skipped else 0


if __name__ == "__main__":
    sys.exit(main())

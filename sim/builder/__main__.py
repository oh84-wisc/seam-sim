"""얼굴 만들기의 주인 명령: 스모크 빌드, 평가, 보고서 (스펙 "Live runs need the owner", AC-23, AC-24).

    cd sim
    ../.venv/bin/python -m builder smoke  --dry-run | --live  [--data-root DIR] [--env FILE] [--mixes FILE] [--mix ID]
    ../.venv/bin/python -m builder eval   --dry-run | --live  [--data-root DIR] [--env FILE] [--mixes FILE] [--only ID ...]
    ../.venv/bin/python -m builder report RUN_DIR

- --live 가 없으면 smoke 와 eval 은 아무것도 만들지 않고 거절한다 (클라이언트도, 전송도, 키 읽기도 없다).
  --live 는 주인만 쓴다: 진짜 GPT Image 2.5 와 Haiku 5.5 를 부르는 유료 호출이다 (빌드 하나 약 USD 0.5).
  테스트는 절대 --live 를 쓰지 않는다.
- --live 는 sim/builder_config.json 과 sim/image_config.json 의 status 가 "APPROVED" 일 때만 돈다 (빠진 것을 알려 준다).
  키는 serve 와 같은 규칙으로 .env 에서 읽고 (OPENAI_API_KEY, ANTHROPIC_API_KEY), 값은 절대 출력하지 않는다.
- --dry-run 은 가짜(테스트 대역)만 쓴다: 키를 읽지 않고 유료 호출도 없다. --env 와 같이 쓰면 거절한다.
- 결과는 <데이터 루트>/builder/eval/<run id>/ 와 <데이터 루트>/builder/smoke/<run id>/ (기본 sim/data, git 무시).
종료 코드: 0 끝남, 1 끝났지만 실패/멈춤이 있음, 2 시작하지 않음 (호출 없음).
"""
import argparse
import sys
from pathlib import Path

from builder import eval as E
from builder import picks as P

OK, DONE_WITH_PROBLEMS, NOT_STARTED = 0, 1, 2

REFUSAL = ("refusing to run: '%s' makes paid OpenAI and Anthropic calls with --live (owner only, about USD 0.5 per "
           "build), or runs on fakes with --dry-run. Pass one of them.")


class Console:
    """출력 (테스트는 StringIO 를 넣는다)."""

    def __init__(self, out=None, err=None):
        self.out = out if out is not None else sys.stdout
        self.err = err if err is not None else sys.stderr

    def say(self, text=""):
        print(text, file=self.out, flush=True)

    def error(self, text):
        print("error: " + text, file=self.err, flush=True)


def build_parser():
    # allow_abbrev=False: "--liv" 같은 줄임말이 진짜 실행 표시로 받아들여지지 않게 한다
    ap = argparse.ArgumentParser(prog="python -m builder", allow_abbrev=False,
                                 description="Face builder owner commands: smoke build, eval, report.")
    sub = ap.add_subparsers(dest="command", required=True)
    for name, help_text in (("smoke", "one build (at most 12 images), no illustrations"),
                            ("eval", "one build per fixed trait-pick mix, first candidate picked, its "
                                     "illustration queue run, then report.json and report.md")):
        sp = sub.add_parser(name, help=help_text, allow_abbrev=False)
        mode = sp.add_mutually_exclusive_group()
        mode.add_argument("--live", action="store_true",
                          help="owner only: real paid calls (needs APPROVED pick table and image config, and keys)")
        mode.add_argument("--dry-run", action="store_true",
                          help="fakes only: no key read, no paid call (FICTIONAL fixture faces)")
        sp.add_argument("--data-root", default=None,
                        help="data root (default sim/data); outputs go under <data-root>/builder/%s/" % name)
        sp.add_argument("--env", default=None,
                        help="with --live: .env file with the keys (default: the repo .env, only for the default "
                             "data root, as in serve)")
        sp.add_argument("--mixes", default=None, help="trait-pick mixes file (default sim/builder_eval.json)")
        if name == "smoke":
            sp.add_argument("--mix", default=None, help="mix id to build (default: the first mix)")
        else:
            sp.add_argument("--only", nargs="+", default=None, help="run only these mix ids")
    rp = sub.add_parser("report", allow_abbrev=False, help="recompute report.json and report.md of an eval run folder (no call)")
    rp.add_argument("run_dir")
    return ap


def _live_clients(args, c):
    """진짜 클라이언트 (serve 와 같은 방법). -> (chat ModelClient, ImageClient, 검출기) 또는 None. 키는 출력하지 않는다."""
    from simulator import commands
    args.config_dir = None
    chat, _ = commands.serve_model_client(args, c)
    if chat is None:
        c.error("--live needs ANTHROPIC_API_KEY (see the chat line above)")
        return None
    kw, _ = commands.serve_builder_clients(args, c, chat, {})
    if not kw.get("image_client") or not kw.get("detector"):
        c.error("--live needs OPENAI_API_KEY and the face detector (see the builder line above)")
        return None
    return chat, kw["image_client"], kw["detector"]


def _start_checks(args, c, table):
    """시작 전 확인 (호출 없음). 문제가 있으면 종료 코드, 없으면 None."""
    if not args.live and not args.dry_run:
        c.error(REFUSAL % args.command)
        return NOT_STARTED
    if args.dry_run and args.env:
        c.error("--dry-run cannot be combined with --env (fakes never mix with live API keys)")
        return NOT_STARTED
    try:
        _, mixes = E.load_mixes(args.mixes, table)
    except E.EvalError as e:
        c.error(str(e))
        return NOT_STARTED
    # 조합 id 를 먼저 확인한다 (dry-run 이 fixture 폴더를 쓰기 전에: 잘못된 id 면 아무 폴더도 남기지 않는다)
    known = {m["id"] for m in mixes}
    wanted = list(getattr(args, "only", None) or []) + ([args.mix] if getattr(args, "mix", None) else [])
    unknown = [m for m in wanted if m not in known]
    if unknown:
        c.error("unknown mix id(s): %s" % ", ".join(unknown))
        return NOT_STARTED
    if args.live:
        from imagegen import client as image_mod
        blockers = E.live_blockers(table, image_mod.load_image_config())
        if blockers:
            c.error("--live refused; missing owner approval:")
            for b in blockers:
                c.say("  - " + b)
            return NOT_STARTED
    return None


def cmd_smoke(args, c):
    table = P.load_table()
    bad = _start_checks(args, c, table)
    if bad is not None:
        return bad
    run_id = E.new_run_id()
    run_dir = E.smoke_root(args.data_root) / run_id
    if args.live:
        clients = _live_clients(args, c)
        if clients is None:
            return NOT_STARTED
        c.say("smoke: LIVE build, at most %d images (about USD 0.5)" % table["agent"]["max_images"])
        setup = E.live_setup(*clients, data_root=args.data_root)
    else:
        c.say("smoke: DRY RUN on fakes (FICTIONAL, no key read, no paid call)")
        setup = E.dry_run_setup(run_dir)
    try:
        s = E.run_smoke(setup, mixes_path=args.mixes, mix_id=args.mix, table=table, run_dir=run_dir, run_id=run_id)
    except E.EvalError as e:
        c.error(str(e))
        return NOT_STARTED
    c.say("status %s (%s), images %s, usd %s, seconds %s, candidates %d" % (
        s["status"], s["stop_reason"], s["images"], s["usd"], s["seconds"], s["candidates"]))
    c.say("log: %s" % s["log_path"])
    c.say("folder: %s" % s["folder"])
    return OK if s["status"] == "done" else DONE_WITH_PROBLEMS


def cmd_eval(args, c):
    table = P.load_table()
    bad = _start_checks(args, c, table)
    if bad is not None:
        return bad
    run_id = E.new_run_id()
    run_dir = E.eval_root(args.data_root) / run_id
    if args.live:
        clients = _live_clients(args, c)
        if clients is None:
            return NOT_STARTED
        c.say("eval: LIVE, one build per mix (about USD 0.5 each, about USD 5 in all) plus the illustration queue "
              "of each picked face on this Mac (minutes per treatment)")
        setup = E.live_setup(*clients, data_root=args.data_root)
    else:
        c.say("eval: DRY RUN on fakes (FICTIONAL, no key read, no paid call)")
        setup = E.dry_run_setup(run_dir)
    try:
        run_dir, r = E.run_eval(setup, mixes_path=args.mixes, only=args.only, table=table, run_dir=run_dir,
                                run_id=run_id, say=c.say)
    except E.EvalError as e:
        c.error(str(e))
        return NOT_STARTED
    fc, ill = r["face_check"], r["illustrations"]
    c.say("builds %d, with a candidate %d, images/build %s, usd/build %s, minutes/build %s" % (
        r["builds"], r["builds_with_candidate"]["count"], r["images"]["per_build"], r["usd"]["per_build"],
        r["minutes"]["per_build"]))
    c.say("face check pass: first try %s, after retry %s; illustration check pass: first try %s, after retry %s" % (
        fc["first_try_pass_rate"], fc["after_retry_pass_rate"], ill["first_try_pass_rate"],
        ill["after_retry_pass_rate"]))
    c.say("report: %s" % (Path(run_dir) / "report.json"))
    failed = any(p["status"] == "failed" for p in r["per_build"])
    return DONE_WITH_PROBLEMS if (r["stopped_early"] or failed) else OK


def cmd_report(args, c):
    run_dir = Path(args.run_dir)
    if not (run_dir / "run.json").is_file():
        c.error("not an eval run folder (no run.json): %s" % run_dir)
        return NOT_STARTED
    E.write_report(run_dir)
    c.say("report: %s" % (run_dir / "report.json"))
    return OK


def main(argv=None, *, out=None, err=None):
    c = Console(out, err)
    args = build_parser().parse_args(argv)
    return {"smoke": cmd_smoke, "eval": cmd_eval, "report": cmd_report}[args.command](args, c)


if __name__ == "__main__":
    sys.exit(main())

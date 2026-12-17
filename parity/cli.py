import argparse
import importlib.util
import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import psycopg
import yaml

from . import analyze, config, db, engine, findings, importer, redact, report, simulate
from .engine import wait_port
from .service import Service


def traffic(cfg):
    if not cfg.traffic:
        return simulate
    spec = importlib.util.spec_from_file_location("parity_traffic", cfg.traffic)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def reset_old(cfg):
    if cfg.old_reset_cmd:
        return lambda: subprocess.run(cfg.old_reset_cmd, shell=True, cwd=cfg.root, check=True)
    sql = cfg.reset_sql.read_text()
    return lambda: simulate.reset(cfg.old_db, sql)


def cmd_init(cfg, conn, args):
    db.migrate(conn)
    print("store ready")


def cmd_record(cfg, conn, args):
    db.migrate(conn)
    with engine.deps(cfg, "record", ["-recording", args.name]):
        _record(cfg, args)
    if cfg.redact is not None:
        _redact(conn, cfg.redact, db.recording_id(conn, args.name))


def _record(cfg, args):
    proc = engine.start_recorder(cfg, args.name, f"127.0.0.1:{args.port}")
    try:
        wait_port("127.0.0.1", args.port)
        n = traffic(cfg).run(
            f"http://127.0.0.1:{args.port}", reset_old(cfg),
            seed=args.seed, sessions=args.sessions,
            on_session=lambda name, sent: print(f"  {name}: {sent} requests"),
        )
        print(f"sent {n} requests")
    finally:
        proc.send_signal(signal.SIGINT)
        proc.wait(timeout=30)


def cmd_shadow(cfg, conn, args):
    db.migrate(conn)
    if conn.execute("SELECT 1 FROM recordings WHERE name = %s", (args.name,)).fetchone():
        sys.exit(f"recording {args.name} exists; pick a new --name")
    rec = db.create_recording(conn, args.name, cfg.target)
    sides = ["old", "old2", "new"] if args.old2 else ["old", "new"]
    run_id = db.create_run(conn, rec, sides, label="shadow")
    extra = ["-shadow-run", str(run_id), "-shadow", f"new={cfg.new_url}"]
    if args.old2:
        extra += ["-shadow", f"old2={args.old2}"]
    if args.writes:
        extra.append("-shadow-writes")
    proc = engine.start_recorder(cfg, args.name, f"{args.host}:{args.port}", extra)
    print(f"shadowing on {args.host}:{args.port}: old {cfg.old_url} answers, new {cfg.new_url} "
          f"is compared (run {run_id}). Ctrl-C to stop and score.")
    try:
        proc.wait()
    except KeyboardInterrupt:
        proc.send_signal(signal.SIGINT)
        proc.wait(timeout=60)
    summary = analyze.analyze(conn, cfg, run_id)
    print(report.table(summary, args.by))


def _redact(conn, rules: dict, rec: int):
    print(f"redacted {redact.recording(conn, rec, redact.Redactor(rules or {}))} requests")


def cmd_redact(cfg, conn, args):
    _redact(conn, cfg.redact or {}, db.recording_id(conn, args.recording))


def cmd_import(cfg, conn, args):
    db.migrate(conn)
    extra = dict(h.split(":", 1) for h in args.header)
    items = importer.load(Path(args.file), args.format, args.gap,
                          {k.strip().lower(): v.strip() for k, v in extra.items()},
                          Path(args.env).read_text() if args.env else None)
    if not items:
        sys.exit(f"no requests found in {args.file}")
    rec = db.create_recording(conn, args.name, cfg.target)
    db.save_exchanges(conn, rec, items)
    print(f"imported {len(items)} requests in {len({i['session'] for i in items})} sessions")
    if cfg.redact is not None:
        _redact(conn, cfg.redact, rec)


def _replay_and_analyze(cfg, conn, run_id: int, by: str):
    engine.replay(cfg, run_id)
    summary = analyze.analyze(conn, cfg, run_id)
    print(f"run {run_id}")
    print(report.table(summary, by))
    return summary


def cmd_baseline(cfg, conn, args):
    rec = db.recording_id(conn, args.recording)
    if cfg.old_state and cfg.new_state:
        db.add_state_steps(conn, rec)
    run_id = db.create_run(conn, rec, ["old", "old2"], label="baseline")
    _replay_and_analyze(cfg, conn, run_id, args.by)


def cmd_replay(cfg, conn, args):
    rec = db.recording_id(conn, args.recording)
    base = db.latest_baseline(conn, rec)
    if base is None:
        sys.exit(f"no baseline for {args.recording}; run `parity baseline` first")
    run_id = db.create_run(conn, rec, ["new"], label=args.label, baseline=base)
    if args.start:
        with Service(cfg):
            summary = _replay_and_analyze(cfg, conn, run_id, args.by)
    else:
        summary = _replay_and_analyze(cfg, conn, run_id, args.by)
    if args.min is not None and (summary["parity"] or 0) < args.min:
        sys.exit(1)


def cmd_report(cfg, conn, args):
    run = db.get_run(conn, args.run)
    if not run["summary"]:
        sys.exit(f"run {args.run} has no results (status {run['status']})")
    if args.format == "markdown":
        print(report.markdown_table(run["summary"], args.by))
    elif args.format == "json":
        print(report.json_report(run["summary"]))
    else:
        print(report.table(run["summary"], args.by))


def cmd_mismatches(cfg, conn, args):
    rows = db.mismatches(conn, args.run, [args.endpoint] if args.endpoint else None,
                         args.group, args.limit)
    if args.format == "json":
        print(json.dumps(rows, indent=2))
        return
    for row in rows:
        print(report.mismatch_text(row))
    if not rows:
        print("no mismatches")


def cmd_runs(cfg, conn, args):
    rec = db.recording_id(conn, args.recording)
    for r in db.list_runs(conn, rec):
        print(f"{r['id']:>4}  {r['status']:<8} {','.join(r['sides']):<9} "
              f"{report.pct(r['parity'])}  {r['label']}")


def cmd_findings(cfg, conn, args):
    md = findings.build(conn, cfg, args.recording)
    if args.out:
        open(args.out, "w").write(md)
        print(f"wrote {args.out}")
    else:
        print(md, end="")


def cmd_agent(cfg, conn, args):
    from .agent.loop import ClaudeLLM
    from .agent.session import port

    groups = args.group or list(cfg.groups)
    unknown = set(groups) - set(cfg.groups)
    if unknown:
        sys.exit(f"unknown group(s): {', '.join(sorted(unknown))}")
    if args.local:
        from .agent.ollama import OllamaLLM
        llm = OllamaLLM(args.local, think=args.think)
    else:
        llm = ClaudeLLM(effort=args.effort)
    outcomes = port(cfg, conn, args.recording, groups, llm,
                    max_usd=args.max_usd, max_steps=args.max_steps)
    for o in outcomes:
        print(f"{o.group:<10} {o.status:<9} {report.pct(o.parity)}  runs {o.runs}")
        if o.note:
            print(f"  {o.note}")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _ensure_db(url: str):
    info = psycopg.conninfo.conninfo_to_dict(url)
    name = info.get("dbname")
    with psycopg.connect(**{**info, "dbname": "postgres"}, autocommit=True) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            conn.execute(f'CREATE DATABASE "{name}"')


def _step(text: str):
    print(f"\n\033[1m{text}\033[0m")


def cmd_demo(args):
    sys.stdout.reconfigure(line_buffering=True)
    work = Path(args.dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    src = Path(__file__).parent / "demo"
    for name in ("old_app.py", "new_app.py", "seed.sql", "traffic.py"):
        shutil.copy(src / name, work / name)
    seed = work / "seed.db"
    seed.unlink(missing_ok=True)
    with sqlite3.connect(seed) as c:
        c.executescript((work / "seed.sql").read_text())
    _ensure_db(args.store)

    ports = {"old": _free_port(), "new": _free_port()}
    sides = {side: {"url": f"http://127.0.0.1:{port}",
                    "reset": {"kind": "sqlite", "file": f"{side}.db", "snapshot": "seed.db"}}
             for side, port in ports.items()}
    sides["new"]["cmd"] = [sys.executable, "new_app.py", str(ports["new"]), "new.db"]
    (work / "parity.yaml").write_text(yaml.safe_dump({
        "target": "demo-shop", "store": args.store, "traffic": "traffic.py", **sides,
        "endpoints": ["GET /products", "GET /products/:id", "POST /carts", "GET /carts/:id"],
    }, sort_keys=False))
    cfg = config.load(work / "parity.yaml")

    procs = []
    for side, port in ports.items():
        shutil.copy(seed, work / f"{side}.db")
        procs.append(subprocess.Popen([sys.executable, f"{side}_app.py", str(port), f"{side}.db"],
                                      cwd=work))
    try:
        for port in ports.values():
            wait_port("127.0.0.1", port)
        name = f"demo-{int(time.time())}"
        with db.connect(cfg.store) as conn:
            _step("1/4 Record: shoppers use the OLD shop through Parity's recording proxy")
            os.chdir(work)
            cmd_record(cfg, conn, argparse.Namespace(name=name, sessions=6, seed=7,
                                                     port=_free_port()))
            _step("2/4 Baseline: replay OLD against itself to learn what is just noise")
            cmd_baseline(cfg, conn, argparse.Namespace(recording=name, by="endpoints"))
            _step("3/4 Replay: same sessions against the REWRITE")
            rec = db.recording_id(conn, name)
            run_id = db.create_run(conn, rec, ["new"], label="demo",
                                   baseline=db.latest_baseline(conn, rec))
            _replay_and_analyze(cfg, conn, run_id, "endpoints")
            _step("4/4 What changed (one example of each difference)")
            seen = set()
            for row in db.mismatches(conn, run_id, None, None, 100):
                text = report.mismatch_text(row)
                # "kind $.path" of each diff line, with list indexes folded together
                kinds = {" ".join(line.split()[:2]).split("[")[0]
                         for line in text.splitlines()[1:]}
                if not kinds <= seen:
                    seen |= kinds
                    print(text)
    finally:
        for proc in procs:
            proc.terminate()
    print(f"\nThe rewrite has 3 bugs. Fix them in {work / 'new_app.py'}, then run\n"
          f"  cd {work} && parity replay --recording {name} --start\n"
          f"and watch the score climb to 100%.")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="parity")
    p.add_argument("-c", "--config", default="parity.yaml")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="create store tables")

    s = sub.add_parser("record", help="record simulated traffic against the old service")
    s.add_argument("--name", required=True)
    s.add_argument("--sessions", type=int, default=90)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--port", type=int, default=3100)

    s = sub.add_parser("import", help="make a recording from HAR, GoReplay, access log, "
                                      "OpenAPI or Postman")
    s.add_argument("file")
    s.add_argument("--name", required=True)
    s.add_argument("--format", choices=["har", "goreplay", "log", "openapi", "postman"])
    s.add_argument("--gap", type=float, default=1800, help="seconds of quiet that end a session")
    s.add_argument("--header", action="append", default=[], help="add to every request, 'K: V'")
    s.add_argument("--env", help="Postman environment JSON file")

    for name, help_ in (("baseline", "replay old twice to learn noise"),
                        ("replay", "replay against the new service and score it")):
        s = sub.add_parser(name, help=help_)
        s.add_argument("--recording", required=True)
        s.add_argument("--by", choices=["endpoints", "groups"], default="endpoints")
        if name == "replay":
            s.add_argument("--label", default="")
            s.add_argument("--min", type=float, help="exit 1 if parity is below this")
            s.add_argument("--start", action="store_true", help="start the new service from config")

    s = sub.add_parser("shadow", help="proxy live traffic to old and compare new on the side")
    s.add_argument("--name", required=True, help="recording to save live traffic in")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=3100)
    s.add_argument("--old2", help="url of a second old instance, to learn noise")
    s.add_argument("--writes", action="store_true",
                   help="mirror writes too (only when new has its own data)")
    s.add_argument("--by", choices=["endpoints", "groups"], default="endpoints")

    s = sub.add_parser("report", help="print a run's parity table")
    s.add_argument("--run", type=int, required=True)
    s.add_argument("--by", choices=["endpoints", "groups"], default="endpoints")
    s.add_argument("--format", choices=["text", "markdown", "json"], default="text")

    s = sub.add_parser("mismatches", help="show mismatching requests of a run")
    s.add_argument("--run", type=int, required=True)
    s.add_argument("--endpoint")
    s.add_argument("--group")
    s.add_argument("--limit", type=int, default=10)
    s.add_argument("--format", choices=["text", "json"], default="text")

    s = sub.add_parser("findings", help="write what the recording reveals about the old service")
    s.add_argument("--recording", required=True)
    s.add_argument("--out")

    s = sub.add_parser("agent", help="let Claude port groups until parity is reached")
    s.add_argument("--recording", required=True)
    s.add_argument("--group", action="append", help="group to port (repeatable); default all")
    s.add_argument("--max-usd", type=float, default=10.0)
    s.add_argument("--max-steps", type=int, default=150)
    s.add_argument("--effort", choices=["low", "medium", "high", "xhigh", "max"], default="high")
    s.add_argument("--local", metavar="MODEL", help="local Ollama model, e.g. qwen3:8b (free)")
    s.add_argument("--think", action="store_true", help="let the local model think first (slower)")

    s = sub.add_parser("redact", help="replace emails, cards and `redact:` fields with fakes")
    s.add_argument("--recording", required=True)

    s = sub.add_parser("demo", help="run the whole flow on a tiny built-in shop and its rewrite")
    s.add_argument("--dir", default="parity-demo", help="where to put the demo files")
    s.add_argument("--store", default=os.environ.get("PARITY_STORE",
                                                     "postgresql://localhost:5432/parity_demo"))

    s = sub.add_parser("runs", help="list runs of a recording")
    s.add_argument("--recording", required=True)
    return p


COMMANDS = {
    "init": cmd_init, "record": cmd_record, "baseline": cmd_baseline, "replay": cmd_replay,
    "report": cmd_report, "mismatches": cmd_mismatches, "runs": cmd_runs,
    "agent": cmd_agent, "findings": cmd_findings, "import": cmd_import,
    "redact": cmd_redact, "shadow": cmd_shadow,
}


def main(argv: list[str] | None = None):
    args = parser().parse_args(argv)
    if args.cmd == "demo":
        return cmd_demo(args)
    cfg = config.load(args.config)
    with db.connect(cfg.store) as conn:
        COMMANDS[args.cmd](cfg, conn, args)


if __name__ == "__main__":
    main()

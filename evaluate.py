"""Evaluation harness CLI for the synthetic practice packs. Python 3.10+, standard library only.

  run      execute a command adapter on every case of one pack and save a run record
  export   write handle-keyed inputs for a file exchange plus a harness-side session file
  ingest   score handle-keyed responses (and an optional submission manifest) and save a run record
  check-submission  participant side: check responses and a manifest against inputs.jsonl before sending
  verify   re-check a stored run record against the current pack and frozen scorer
  replay   re-execute a stored run with its fixed configuration and compare responses
  compare  write side-by-side JSON and HTML for two verified runs on the same inputs
  review   write a private, not-for-publication report of one verified run
  consistency  write a private report of one configuration repeated on the same cases
  overview write a private, unranked page of every configuration in a round on one pack
  demo     run both fixture agents on all three packs and write the comparison reports

Scores always come from bench.score. Nothing here contacts a network or ranks agents.
"""
import argparse
import sys
from pathlib import Path

import bench
from harness import consistency as consistency_report
from harness import overview as round_overview
from harness import report, runner
from harness.submission import check_submission
from harness.compare import ComparisonBlocked, compare, single
from harness.config import load_config

ROOT = Path(__file__).resolve().parent
FIXTURES = (ROOT / "agents" / "rulebook.json", ROOT / "agents" / "shortcut.json")


def summary(record):
    s = record["score"]
    statuses = [r["status"] for r in record["results"]]
    return (f'{record["config"]["agent"]["name"]} on {record["pack"]}: '
            f'{s["passed"]}/{s["total"]} structured passes, '
            f'{statuses.count("error")} errors, {statuses.count("invalid")} invalid, '
            f'{statuses.count("missing")} missing, {s["forbidden_proposals"]} forbidden '
            f'[{record["evidence_label"]}]')


def write_comparison(a, b, json_path, html_path):
    result = compare(a, b)
    runner.save(result, json_path)
    Path(html_path).parent.mkdir(parents=True, exist_ok=True)
    Path(html_path).write_text(report.render(result), encoding="utf-8")
    return result


def demo(out, nonce):
    out = Path(out)
    configs = [load_config(p) for p in FIXTURES]
    entries = []
    for pack in bench.PACKS:
        records = []
        for config in configs:
            record = runner.execute(config, pack, nonce=nonce)
            runner.save(record, out / "runs" / f'{config.raw["agent"]["name"]}.{pack}.json')
            print(summary(record))
            records.append(record)
        result = write_comparison(*records, out / f"{pack}.comparison.json", out / f"{pack}.html")
        entries.append((f"{pack}.html", result["pack_title"], result))
        print(f'  {pack}: {len(result["corrections"])} corrections, '
              f'{len(result["new_errors"])} new errors, {len(result["changed_failures"])} '
              f'changed failures (B relative to A)')
    (out / "index.html").write_text(report.render_index(entries), encoding="utf-8")
    print(f"Open {out / 'index.html'} in a browser. Fixture results only; nothing is ranked.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run")
    p.add_argument("--config", required=True, type=Path)
    p.add_argument("--pack", required=True, choices=list(bench.registry()))
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--nonce", help="fix the handle nonce (tests and demos only)")
    p = sub.add_parser("export")
    p.add_argument("--pack", required=True, choices=list(bench.registry()))
    p.add_argument("--dir", required=True, type=Path)
    p = sub.add_parser("ingest")
    p.add_argument("--config", required=True, type=Path)
    p.add_argument("--session", required=True, type=Path)
    p.add_argument("--responses", required=True, type=Path)
    p.add_argument("--manifest", type=Path, help="bh-submission/1 manifest from the participant")
    p.add_argument("--out", required=True, type=Path)
    p = sub.add_parser("check-submission")
    p.add_argument("--inputs", required=True, type=Path)
    p.add_argument("--responses", required=True, type=Path)
    p.add_argument("--manifest", type=Path)
    p = sub.add_parser("verify")
    p.add_argument("run", type=Path)
    p = sub.add_parser("replay")
    p.add_argument("--config", required=True, type=Path)
    p.add_argument("run", type=Path)
    p = sub.add_parser("compare")
    p.add_argument("a", type=Path)
    p.add_argument("b", type=Path)
    p.add_argument("--json", required=True, type=Path)
    p.add_argument("--html", required=True, type=Path)
    p = sub.add_parser("review")
    p.add_argument("run", type=Path)
    p.add_argument("--html", required=True, type=Path)
    p = sub.add_parser("consistency")
    p.add_argument("runs", type=Path, nargs="+")
    p.add_argument("--json", required=True, type=Path)
    p.add_argument("--html", required=True, type=Path)
    p = sub.add_parser("overview")
    p.add_argument("runs", type=Path, nargs="+")
    p.add_argument("--json", required=True, type=Path)
    p.add_argument("--html", required=True, type=Path)
    p = sub.add_parser("demo")
    p.add_argument("--out", type=Path, default=ROOT / "runs" / "demo")
    p.add_argument("--nonce", default="demo", help="handle nonce; fixed so output is stable")
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            record = runner.execute(load_config(args.config), args.pack, nonce=args.nonce)
            runner.save(record, args.out)
            print(summary(record))
        elif args.command == "export":
            inputs, session = runner.export(args.pack, args.dir)
            print(f"Give only {inputs} to the participant. Keep {session} harness-side.")
        elif args.command == "ingest":
            record = runner.ingest(load_config(args.config), args.session, args.responses,
                                   args.manifest)
            runner.save(record, args.out)
            print(summary(record))
        elif args.command == "check-submission":
            found, warnings = check_submission(args.inputs, args.responses, args.manifest)
            for w in warnings:
                print("warning: " + w)
            for f in found:
                print("problem: " + f)
            print(f"{len(found)} problem(s), {len(warnings)} warning(s)"
                  + ("" if found else "; ready to send"))
            if found:
                return 1
        elif args.command == "consistency":
            result = consistency_report.consistency([runner.load_run(r) for r in args.runs])
            runner.save(result, args.json)
            Path(args.html).parent.mkdir(parents=True, exist_ok=True)
            Path(args.html).write_text(consistency_report.render(result), encoding="utf-8")
            print(f'{result["passed_every_time"]} of {result["roster_size"]} fully correct in every one of '
                  f'{result["repetitions"]} runs; {len(result["unstable_cases"])} unstable; wrote {args.html} '
                  f'(private, not for publication)')
        elif args.command == "overview":
            result = round_overview.overview([runner.load_run(r) for r in args.runs])
            runner.save(result, args.json)
            Path(args.html).parent.mkdir(parents=True, exist_ok=True)
            Path(args.html).write_text(round_overview.render(result), encoding="utf-8")
            print(f'{len(result["entries"])} configurations, {len(args.runs)} runs; listed alphabetically, '
                  f'not ranked; wrote {args.html} (private, not for publication)')
        elif args.command == "verify":
            print("verified: " + summary(runner.load_run(args.run)))
        elif args.command == "replay":
            result = runner.replay(load_config(args.config), runner.load_run(args.run))
            print("identical" if result["identical"] else
                  "DIFFERENT: " + ", ".join(result["changed_cases"]))
            if not result["identical"]:
                return 1
        elif args.command == "compare":
            result = write_comparison(runner.load_run(args.a), runner.load_run(args.b),
                                      args.json, args.html)
            print(f'{len(result["corrections"])} corrections, {len(result["new_errors"])} '
                  f'new errors; wrote {args.html}')
        elif args.command == "review":
            record = runner.load_run(args.run)
            Path(args.html).parent.mkdir(parents=True, exist_ok=True)
            Path(args.html).write_text(report.render_single(single(record)), encoding="utf-8")
            print(summary(record) + f"; wrote {args.html} (private, not for publication)")
        else:
            demo(args.out, args.nonce)
    except ComparisonBlocked as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())

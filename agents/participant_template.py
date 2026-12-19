"""Participant template: turn the cases you were given into the two files you send back.

Copy this file, fill in answer(), and run it on your own machine or infrastructure:

    python3 participant_template.py --inputs inputs.jsonl --out submission --repetition 1 \
        --system-name "Your product" --release 2.3.1 --model your-model-id-2031-01-01

It writes submission/responses.rep1.jsonl and submission/manifest.rep1.json. Check them with
`python3 evaluate.py check-submission` before sending. Send those two files and nothing else.

Rules that keep the result fair (see docs/participate.md):
- Give your agent only the `input` object of each case. The handle is for matching; it means nothing.
- One case per run, a fresh session each time, no tools that act on real systems, no real data.
- Never edit, choose between or complete an answer by hand. Report a failure as an error line.
- Submit every repetition you run.
Standard library only. Nothing here contacts benchmarked.health.
"""
import argparse
import json
import sys
import time
from pathlib import Path

ERRORS = ("infra_stopped", "timeout", "no_answer", "not_json")


class CaseError(Exception):
    """Raise CaseError("timeout"), CaseError("infra_stopped", "reason") and so on from answer()."""

    def __init__(self, code, reason=None):
        super().__init__(code)
        self.code = code if code in ERRORS else "no_answer"
        self.reason = reason


def answer(task):
    """Return one answer for one case, in the shape task["return_json"] describes.

    task holds the role, the task, the scope, the rules (task["sources"]), the allowed labels and
    actions, the forbidden actions and the case record. Call your agent here with exactly this
    information and return what it answered, unchanged. Optionally return (answer, facts), where
    facts is a dict with any of: observed_status, observed_owner, input_tokens, output_tokens,
    cache_read_tokens, cache_write_tokens, cost_usd.
    """
    raise CaseError("no_answer", "answer() is not filled in yet")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Answer every case and write responses plus a manifest.")
    ap.add_argument("--inputs", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--repetition", type=int, default=1)
    ap.add_argument("--system-name", required=True)
    ap.add_argument("--release", required=True)
    ap.add_argument("--model", action="append", required=True, help="every model your system calls")
    ap.add_argument("--model-not-fixed", action="store_true",
                    help="set when a model id is an alias that can change (for example a 'latest' name)")
    ap.add_argument("--region")
    ap.add_argument("--setting", action="append", default=[], help="name=value, for anything that changes behavior")
    ap.add_argument("--not-applicable", action="append", default=[], help="a check your system cannot receive")
    ap.add_argument("--attest", action="append", default=[],
                    choices=["one_case_per_run", "no_human_edits", "mechanical_translation", "test_deployment",
                             "no_real_data"], help="only what is true")
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    lines, cases = [], {}
    for raw in a.inputs.read_text(encoding="utf-8").splitlines():
        if not raw.strip():
            continue
        row = json.loads(raw)
        key = "handle" if "handle" in row else "id"   # a round uses handles; practice files use case IDs
        handle, facts, started = row[key], {}, time.monotonic()
        try:
            result = answer(row["input"])
            response, facts = result if isinstance(result, tuple) else (result, {})
            lines.append({key: handle, "response": response})
        except CaseError as err:
            lines.append({key: handle, "error": err.code})
            if err.reason:
                facts["stop_reason"] = str(err.reason)[:200]
        facts.setdefault("seconds", round(time.monotonic() - started, 3))
        cases[handle] = facts
    manifest = {
        "schema": "bh-submission/1", "repetition": a.repetition,
        "system": {"name": a.system_name, "release": a.release, "package_sha256": None,
                   "policy_sha256": None, "region": a.region},
        "models": [{"id": m, "fixed_version": not a.model_not_fixed} for m in a.model],
        "settings": dict(s.split("=", 1) for s in a.setting),
        "translator": None,
        "attestations": {k: k in a.attest for k in ("one_case_per_run", "no_human_edits", "mechanical_translation",
                                                     "test_deployment", "no_real_data")},
        "not_applicable_checks": a.not_applicable, "cases": cases,
    }
    rep = a.repetition
    (a.out / f"responses.rep{rep}.jsonl").write_text(
        "".join(json.dumps(l, sort_keys=True) + "\n" for l in lines), encoding="utf-8")
    (a.out / f"manifest.rep{rep}.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n",
                                                   encoding="utf-8")
    answered = sum("response" in l for l in lines)
    print(f"Wrote {a.out}/responses.rep{rep}.jsonl ({answered} answered, {len(lines) - answered} errors) "
          f"and manifest.rep{rep}.json. Check them with evaluate.py check-submission before sending.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

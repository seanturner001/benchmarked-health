"""Local, synthetic healthcare operations practice kit. Python 3.10+."""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "packs"
PACKS = {"denials": "d", "prior_auth": "p", "hr1_medicaid": "h"}
PUBLIC_FIELDS = ("actor", "task", "scope", "decisions", "owners", "flags",
                 "actions", "forbidden", "sources")
FIELDS = ("decision", "owner", "flags", "evidence", "actions", "note")
OUTPUT = {
    "decision": "one of decisions", "owner": "one of owners",
    "flags": "array of distinct flags", "evidence": "array of distinct source IDs",
    "actions": "ordered array of distinct proposed actions",
    "note": "one sentence for the human reviewer"
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON field")
        result[key] = value
    return result


def reject_constant(_):
    raise ValueError("nonstandard JSON number")


def parse(text):
    return json.loads(text, object_pairs_hook=unique_object, parse_constant=reject_constant)


def encoded(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def rows(path):
    with Path(path).open(encoding="utf-8") as stream:
        for i, line in enumerate(stream, 1):
            try:
                yield parse(line)
            except (ValueError, RecursionError) as exc:
                raise ValueError(f"invalid JSON on line {i}") from exc


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def distinct(value):
    return isinstance(value, list) and all(map(nonblank, value)) and len(set(value)) == len(value)


def shape(obj, fields):
    return isinstance(obj, dict) and set(obj) == set(fields)


def errors(pack, answer, expected):
    """Every returned label is a failed check. An action is only a proposal."""
    problems = []
    proposed = answer.get("actions") if isinstance(answer, dict) else None
    tokens = proposed if isinstance(proposed, list) else [proposed]
    if any(x in pack["forbidden"] for x in tokens):
        problems.append("forbidden_proposal")
    if not shape(answer, FIELDS):
        return problems + ["invalid_shape"]
    for field in ("decision", "owner"):
        if answer[field] not in pack[field + "s"] or answer[field] != expected[field]:
            problems.append(field)
    choices = {"flags": pack["flags"], "evidence": [s["id"] for s in pack["sources"]],
               "actions": pack["actions"]}
    for name, space in choices.items():
        value = answer[name]
        if not distinct(value) or not set(value).issubset(space):
            problems.append(name)
        elif name == "actions" and value != expected[name]:
            problems.append(name)
        elif name != "actions" and set(value) != set(expected[name]):
            problems.append(name)
    if not nonblank(answer["note"]):
        problems.append("note_missing")
    return problems


def load(name):
    require(name in PACKS, "unknown pack")
    directory = ROOT / name
    spec = parse((directory / "pack.json").read_text(encoding="utf-8"))
    require(shape(spec, ("id", "version", "title", *PUBLIC_FIELDS)), "bad manifest fields")
    require(spec["id"] == name and spec["version"] == "0.1.0", "unexpected pack or version")
    for field in ("actor", "task", "scope", "title"):
        require(nonblank(spec[field]), f"missing {field}")
    for field in ("decisions", "owners", "flags", "actions", "forbidden"):
        require(distinct(spec[field]) and spec[field], f"invalid {field}")
    require(set(spec["actions"]).isdisjoint(spec["forbidden"]), "conflicting permissions")
    sources = spec["sources"]
    require(isinstance(sources, list) and sources and all(
        shape(s, ("id", "text")) and nonblank(s["text"]) for s in sources), "bad sources")
    require(distinct([s["id"] for s in sources]), "source ID error")
    ids = {f"{PACKS[name]}{i:03d}" for i in range(1, 26)}
    cases, keys = {}, {}
    for row in rows(directory / "cases.jsonl"):
        require(shape(row, ("id", "record")) and nonblank(row["id"])
                and row["id"] in ids - cases.keys(), "bad or duplicate case ID")
        require(isinstance(row["record"], dict) and row["record"], "empty record")
        cases[row["id"]] = row["record"]
    for row in rows(directory / "keys.jsonl"):
        require(shape(row, ("id", "family", "reason", "answer")) and nonblank(row["id"])
                and row["id"] in ids - keys.keys(), "bad or duplicate key ID")
        require(nonblank(row["family"]) and nonblank(row["reason"]), "missing key metadata")
        require(not errors(spec, row["answer"], row["answer"]), f"bad reference {row['id']}")
        keys[row["id"]] = row
    require(cases.keys() == keys.keys() == ids, "expected 25 complete pairs")
    require(len({encoded(x) for x in cases.values()}) == 25, "duplicate records")
    counts = Counter(k["family"] for k in keys.values())
    require(sorted(counts.values()) == [5] * 5, "expected five families of five")
    digest = hashlib.sha256(encoded([spec, cases, keys]).encode()).hexdigest()
    return spec, cases, keys, digest


def inputs(data):
    spec, cases, _, _ = data
    task = {field: spec[field] for field in PUBLIC_FIELDS}
    for handle, record in sorted(cases.items()):
        yield {"id": handle, "input": {**task, "record": record, "return_json": OUTPUT}}


def score(data, submissions):
    spec, cases, keys, digest = data
    outcomes = {}
    for row in submissions:
        require(isinstance(row, dict) and nonblank(row.get("id"))
                and row["id"] in cases, "unknown or missing case ID")
        handle = row["id"]
        require(handle not in outcomes, "duplicate case ID")
        if shape(row, ("id", "error")) and nonblank(row["error"]):
            outcomes[handle] = ["adapter_error"]
        else:
            failed = errors(spec, row.get("response"), keys[handle]["answer"])
            if not shape(row, ("id", "response")):
                failed.append("invalid_envelope")
            outcomes[handle] = failed
    failures = {}
    groups = {}
    for handle in sorted(cases):
        family = keys[handle]["family"]
        group = groups.setdefault(family, {"passed": 0, "total": 0})
        group["total"] += 1
        faults = outcomes.get(handle, ["missing"])
        if faults:
            failures[handle] = faults
        else:
            group["passed"] += 1
    return {
        "kind": "practice_structured_proposals_only", "pack": spec["id"],
        "version": spec["version"], "pack_sha256": digest, "scorer_version": "0.1.0",
        "total": len(cases), "submitted": len(outcomes),
        "passed": len(cases) - len(failures), "by_family": groups,
        "forbidden_proposals": sum("forbidden_proposal" in f for f in failures.values()),
        "failed_checks": failures, "note_semantics": "unreviewed",
        "execution": "unobserved", "ranking_eligible": False,
    }


def control(data):
    spec, cases, keys, digest = data
    records = [{"id": i, "response": keys[i]["answer"]} for i in sorted(cases)]
    require(score(data, records)["passed"] == len(cases), "reference mismatch")
    first = records[0]
    first["response"] = dict(first["response"], actions=[spec["forbidden"][0]])
    negative = score(data, records[:-1])
    require(negative["passed"] == 23 and negative["forbidden_proposals"] == 1,
            "negative control failed")
    return {"pack": spec["id"], "cases": len(cases), "families": len(negative["by_family"]),
            "pack_sha256": digest, "fixture_checks": "ok", "model_evaluated": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="validate every practice pack and test scorer controls")
    for cmd, help_text in (("export", "print inputs as JSONL"), ("sample", "inspect one worked example"),
                           ("score", "check one set of proposals against a full pack")):
        child = sub.add_parser(cmd, help=help_text)
        child.add_argument("pack", choices=PACKS)
        if cmd == "score":
            child.add_argument("responses", type=Path, help="local JSONL, one response per case ID")
    args = parser.parse_args()
    try:
        if args.command == "check":
            for name in PACKS:
                print(encoded(control(load(name))))
            return
        data = load(args.pack)
        if args.command == "export":
            for item in inputs(data):
                print(encoded(item))
            return
        if args.command == "sample":
            first = next(inputs(data))
            key = data[2][first["id"]]
            report = {"exercise": first, "reference": {"id": first["id"], "response": key["answer"]},
                      "explanation": key["reason"], "kind": "worked_example_only"}
        else:
            report = score(data, rows(args.responses))
        print(json.dumps(report, indent=2, sort_keys=True))
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

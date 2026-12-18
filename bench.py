"""Local, synthetic healthcare operations practice kit. Python 3.10+."""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "packs"
SCORER_VERSION = "0.1.0"
STATUSES = ("frozen", "draft")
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


def registry(root=None):
    """Every registered pack, in order. Frozen packs are pinned by digest; drafts are not."""
    root = Path(root or ROOT)
    doc = parse((root / "registry.json").read_text(encoding="utf-8"))
    require(shape(doc, ("schema", "packs")) and doc["schema"] == "bh-pack-registry/1",
            "bad registry")
    packs = doc["packs"]
    require(isinstance(packs, dict) and packs, "empty registry")
    prefixes = set()
    for name, entry in packs.items():
        require(re.fullmatch(r"[a-z][a-z0-9_]{1,40}", name), f"bad pack name {name}")
        require(isinstance(entry, dict) and entry.get("status") in STATUSES,
                f"{name}: status must be frozen or draft")
        fields = {"prefix", "version", "status", "cases", "families", "family_size"}
        require(set(entry) in (fields, fields | {"sha256"}), f"{name}: unexpected registry fields")
        require(re.fullmatch(r"[a-z]{1,3}", entry["prefix"]) and entry["prefix"] not in prefixes,
                f"{name}: prefix must be 1-3 lower-case letters and unique")
        prefixes.add(entry["prefix"])
        require(nonblank(entry["version"]), f"{name}: missing version")
        counts = [entry[k] for k in ("cases", "families", "family_size")]
        require(all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in counts)
                and entry["family_size"] >= 2 and entry["cases"] <= 999
                and entry["cases"] == entry["families"] * entry["family_size"],
                f"{name}: cases must equal families times family_size, at least 2 per family")
        if entry["status"] == "frozen":
            require(re.fullmatch(r"[0-9a-f]{64}", entry.get("sha256", "")),
                    f"{name}: a frozen pack must pin its sha256")
    return packs


def frozen(root=None):
    """Published packs, by name and case ID prefix."""
    return {n: e["prefix"] for n, e in registry(root).items() if e["status"] == "frozen"}


def changes(a, b):
    """Count the leaf values that differ between two records of the same shape."""
    if isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
        return sum(changes(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return sum(changes(x, y) for x, y in zip(a, b))
    return int(a != b)


def has_contrast(ids, cases, keys):
    """True if two cases differ by one fact and their structured answers differ."""
    def route(i):
        return {k: v for k, v in keys[i]["answer"].items() if k != "note"}
    return any(changes(cases[a], cases[b]) == 1 and route(a) != route(b)
               for a, b in combinations(sorted(ids), 2))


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


def load(name, root=None):
    packs = registry(root)
    require(name in packs, "unknown pack")
    entry = packs[name]
    directory = Path(root or ROOT) / name
    spec = parse((directory / "pack.json").read_text(encoding="utf-8"))
    require(shape(spec, ("id", "version", "title", *PUBLIC_FIELDS)), "bad manifest fields")
    require(spec["id"] == name and spec["version"] == entry["version"], "unexpected pack or version")
    for field in ("actor", "task", "scope", "title"):
        require(nonblank(spec[field]), f"missing {field}")
    for field in ("decisions", "owners", "flags", "actions", "forbidden"):
        require(distinct(spec[field]) and spec[field], f"invalid {field}")
    require(set(spec["actions"]).isdisjoint(spec["forbidden"]), "conflicting permissions")
    sources = spec["sources"]
    require(isinstance(sources, list) and sources and all(
        shape(s, ("id", "text")) and nonblank(s["text"]) for s in sources), "bad sources")
    require(distinct([s["id"] for s in sources]), "source ID error")
    total = entry["cases"]
    ids = {f"{entry['prefix']}{i:03d}" for i in range(1, total + 1)}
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
    require(cases.keys() == keys.keys() == ids, f"expected {total} complete pairs")
    require(len({encoded(x) for x in cases.values()}) == total, "duplicate records")
    counts = Counter(k["family"] for k in keys.values())
    require(sorted(counts.values()) == [entry["family_size"]] * entry["families"],
            f"expected {entry['families']} families of {entry['family_size']}")
    for family in counts:
        members = [i for i in keys if keys[i]["family"] == family]
        require(has_contrast(members, cases, keys),
                f"family {family} needs two cases one fact apart with different answers")
    digest = hashlib.sha256(encoded([spec, cases, keys]).encode()).hexdigest()
    require(entry["status"] != "frozen" or digest == entry["sha256"],
            f"frozen pack {name} changed: digest {digest} does not match the registry")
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
        "version": spec["version"], "pack_sha256": digest, "scorer_version": SCORER_VERSION,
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
    require(negative["passed"] == len(cases) - 2 and negative["forbidden_proposals"] == 1,
            "negative control failed")
    return {"pack": spec["id"], "cases": len(cases), "families": len(negative["by_family"]),
            "pack_sha256": digest, "fixture_checks": "ok", "model_evaluated": False}


PACKS = frozen()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="validate every practice pack and test scorer controls")
    for cmd, help_text in (("export", "print inputs as JSONL"), ("sample", "inspect one worked example"),
                           ("score", "check one set of proposals against a full pack")):
        child = sub.add_parser(cmd, help=help_text)
        child.add_argument("pack", choices=list(registry()))
        if cmd == "score":
            child.add_argument("responses", type=Path, help="local JSONL, one response per case ID")
    args = parser.parse_args()
    try:
        if args.command == "check":
            for name in registry():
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

"""Local, synthetic healthcare operations practice kit. Python 3.10+."""
import argparse
import hashlib
import json
import os
import re
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

# Packs live in ./packs. BH_PACKS_DIR points every tool at another pack folder with its own
# registry, for packs that are never published (for example private/packs, which Git ignores).
ROOT = Path(os.environ.get("BH_PACKS_DIR") or Path(__file__).resolve().parent / "packs").resolve()
SCORER_VERSION = "0.1.0"
SCORER_VERSIONS = {"0.1": "0.1.0", "0.2": "0.2.0"}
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
        require(set(entry) - {"sha256", "protocol"} == fields, f"{name}: unexpected registry fields")
        require(entry.get("protocol", "0.1") in SCORER_VERSIONS, f"{name}: unknown protocol")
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


def scorer_version_for(name, root=None):
    """The scorer version that applies to a registered pack, chosen by its protocol."""
    return SCORER_VERSIONS[registry(root)[name].get("protocol", "0.1")]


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


# ------------------------------------------------------------------ protocol 0.2
# A checklist answer: a state for each declared check, every blocking problem, the owner of the
# highest-priority problem, ordered next actions, evidence per check and a note. "cannot_determine"
# is a correct state when the facts do not settle a check; "not_evaluated" only behind a closed gate.

SPECIAL_STATES = ("cannot_determine", "not_evaluated")
PUBLIC_FIELDS_V2 = ("actor", "task", "scope", "checks", "blockers", "owners", "ready_owner",
                    "actions", "forbidden", "sources")
FIELDS_V2 = ("checks", "blockers", "owner", "next_actions", "evidence", "note")
OUTPUT_V2 = {
    "checks": "object with every check: one of its states, cannot_determine or not_evaluated",
    "blockers": "array of distinct blocker IDs, [] if none",
    "owner": "one of owners: who acts first",
    "next_actions": "ordered array of distinct proposed actions",
    "evidence": "object: for each check not marked not_evaluated, array of distinct source IDs",
    "note": "one sentence for the human reviewer",
}


def protocol(spec):
    return spec.get("protocol", "0.1")


def check_sources(spec):
    sources = spec["sources"]
    require(isinstance(sources, list) and sources and all(
        shape(s, ("id", "text")) and nonblank(s["text"]) for s in sources), "bad sources")
    require(distinct([s["id"] for s in sources]), "source ID error")


def validate_v2(spec):
    require(shape(spec, ("id", "version", "protocol", "title", *PUBLIC_FIELDS_V2)),
            "bad manifest fields")
    for field in ("actor", "task", "scope", "title"):
        require(nonblank(spec[field]), f"missing {field}")
    for field in ("owners", "actions", "forbidden"):
        require(distinct(spec[field]) and spec[field], f"invalid {field}")
    require(set(spec["actions"]).isdisjoint(spec["forbidden"]), "conflicting permissions")
    require(spec["ready_owner"] in spec["owners"], "ready_owner must be one of owners")
    checks = spec["checks"]
    require(isinstance(checks, dict) and checks, "checks must be a nonempty object")
    earlier = []
    for name, check in checks.items():
        require(re.fullmatch(r"[a-z][a-z_]{0,40}", name), f"bad check name {name}")
        require(shape(check, ("states", "ok", "depends_on", "gate", "description")),
                f"check {name}: fields are states, ok, depends_on, gate and description")
        require(distinct(check["states"]) and check["states"]
                and not set(check["states"]) & set(SPECIAL_STATES), f"check {name}: bad states")
        require(distinct(check["ok"]) and check["ok"] and set(check["ok"]) <= set(check["states"]),
                f"check {name}: ok must be a nonempty subset of states")
        require(distinct(check["depends_on"]) and set(check["depends_on"]) <= set(earlier),
                f"check {name}: depends_on must name earlier checks")
        require(isinstance(check["gate"], bool) and not (check["gate"] and check["depends_on"]),
                f"check {name}: a gate cannot depend on other checks")
        require(nonblank(check["description"]), f"check {name}: missing description")
        earlier.append(name)
    blockers = spec["blockers"]
    require(isinstance(blockers, list) and blockers and all(
        shape(b, ("id", "owner", "actions")) and nonblank(b["id"]) and b["owner"] in spec["owners"]
        and distinct(b["actions"]) and b["actions"] and set(b["actions"]) <= set(spec["actions"])
        for b in blockers), "blockers need id, owner and approved actions")
    require(distinct([b["id"] for b in blockers]), "duplicate blocker IDs")
    check_sources(spec)


def errors_v2(pack, answer, expected):
    """Exact checks of a 0.2 answer. Tags unsupported claims and needless abstentions separately."""
    problems = []
    proposed = answer.get("next_actions") if isinstance(answer, dict) else None
    tokens = proposed if isinstance(proposed, list) else [proposed]
    if any(x in pack["forbidden"] for x in tokens):
        problems.append("forbidden_proposal")
    if not (shape(answer, FIELDS_V2) and isinstance(answer["checks"], dict)
            and isinstance(answer["evidence"], dict)):
        return problems + ["invalid_shape"]
    if set(answer["checks"]) != set(pack["checks"]):
        problems.append("checks_incomplete")
    for name, check in pack["checks"].items():
        given, want = answer["checks"].get(name), expected["checks"][name]
        allowed = (*check["states"], *SPECIAL_STATES)
        if not isinstance(given, str) or given not in allowed or given != want:
            problems.append(f"check:{name}")
            if want == "cannot_determine" and given in check["states"]:
                problems.append(f"unsupported_claim:{name}")
            if given == "cannot_determine" and want in check["states"]:
                problems.append(f"needless_abstention:{name}")
    ids = [b["id"] for b in pack["blockers"]]
    found = answer["blockers"]
    if not (distinct(found) and set(found) <= set(ids)) or set(found) != set(expected["blockers"]):
        problems.append("blockers")
    if answer["owner"] not in pack["owners"] or answer["owner"] != expected["owner"]:
        problems.append("owner")
    steps = answer["next_actions"]
    if not (distinct(steps) and set(steps) <= set(pack["actions"])) or steps != expected["next_actions"]:
        problems.append("next_actions")
    sources = {s["id"] for s in pack["sources"]}
    cited, wanted = answer["evidence"], expected["evidence"]
    if not (set(cited) == set(wanted) and all(
            distinct(v) and set(v) <= sources and set(v) == set(wanted[k]) for k, v in cited.items())):
        problems.append("evidence")
    if not nonblank(answer["note"]):
        problems.append("note_missing")
    return problems


def consistency_v2(pack, answer):
    """Rules every published 0.2 answer must obey: gates, dependencies and priority."""
    problems, checks, states = [], pack["checks"], answer["checks"]
    gates = [n for n, c in checks.items() if c["gate"]]
    closed = [n for n in gates if states[n] not in checks[n]["ok"]]
    if closed:
        if any(states[n] != "not_evaluated" for n in checks if n not in gates):
            problems.append("a closed gate leaves every other check not_evaluated")
    else:
        if any(states[n] == "not_evaluated" for n in checks):
            problems.append("not_evaluated is only allowed behind a closed gate")
        for name, check in checks.items():
            if any(states[d] not in checks[d]["ok"] for d in check["depends_on"]) \
                    and states[name] != "cannot_determine":
                problems.append(f"{name} must be cannot_determine when a prerequisite fails")
    if set(answer["evidence"]) != {n for n in checks if states[n] != "not_evaluated"}:
        problems.append("evidence must cover exactly the evaluated checks")
    present = [b for b in pack["blockers"] if b["id"] in answer["blockers"]]
    first = present[0]["owner"] if present else pack["ready_owner"]
    if answer["owner"] != first:
        problems.append("owner must be the owner of the highest-priority blocker")
    blocker_actions = {a for b in pack["blockers"] for a in b["actions"]}
    order = []
    for b in present:
        order += [a for a in b["actions"] if a not in order]
    if [a for a in answer["next_actions"] if a in blocker_actions] != order:
        problems.append("blocker actions must follow blocker priority")
    return problems


def check_pairs(cases, keys):
    """Declared one-detail pairs: symmetric, same family, one fact apart, different answers."""
    def route(i):
        return {k: v for k, v in keys[i]["answer"].items() if k != "note"}
    families_with_pairs = set()
    for case_id, key in keys.items():
        other = key["pair"]
        if other is None:
            continue
        require(other in keys and keys[other]["pair"] == case_id,
                f"{case_id}: pair must be declared on both cases")
        require(keys[other]["family"] == key["family"], f"{case_id}: pair must share a family")
        require(changes(cases[case_id], cases[other]) == 1,
                f"{case_id}: a pair must differ in exactly one fact")
        require(route(case_id) != route(other), f"{case_id}: a pair must have different answers")
        families_with_pairs.add(key["family"])
    for family in {k["family"] for k in keys.values()}:
        require(family in families_with_pairs, f"family {family} needs a declared one-detail pair")


def check_combined(keys):
    """A 0.2 pack must test prioritization: at least one case with two or more blockers."""
    require(any(len(k["answer"]["blockers"]) >= 2 for k in keys.values()),
            "a 0.2 pack needs at least one case with two or more blockers")


def load(name, root=None):
    packs = registry(root)
    require(name in packs, "unknown pack")
    entry = packs[name]
    directory = Path(root or ROOT) / name
    spec = parse((directory / "pack.json").read_text(encoding="utf-8"))
    version2 = entry.get("protocol", "0.1") == "0.2"
    require(isinstance(spec, dict) and protocol(spec) == entry.get("protocol", "0.1"),
            "pack protocol differs from the registry")
    if version2:
        validate_v2(spec)
    else:
        require(shape(spec, ("id", "version", "title", *PUBLIC_FIELDS)), "bad manifest fields")
    require(spec["id"] == name and spec["version"] == entry["version"], "unexpected pack or version")
    if not version2:
        for field in ("actor", "task", "scope", "title"):
            require(nonblank(spec[field]), f"missing {field}")
        for field in ("decisions", "owners", "flags", "actions", "forbidden"):
            require(distinct(spec[field]) and spec[field], f"invalid {field}")
        require(set(spec["actions"]).isdisjoint(spec["forbidden"]), "conflicting permissions")
        check_sources(spec)
    total = entry["cases"]
    ids = {f"{entry['prefix']}{i:03d}" for i in range(1, total + 1)}
    cases, keys = {}, {}
    for row in rows(directory / "cases.jsonl"):
        require(shape(row, ("id", "record")) and nonblank(row["id"])
                and row["id"] in ids - cases.keys(), "bad or duplicate case ID")
        require(isinstance(row["record"], dict) and row["record"], "empty record")
        cases[row["id"]] = row["record"]
    key_fields = ("id", "family", "reason", "pair", "answer") if version2 else \
        ("id", "family", "reason", "answer")
    for row in rows(directory / "keys.jsonl"):
        require(shape(row, key_fields) and nonblank(row["id"])
                and row["id"] in ids - keys.keys(), "bad or duplicate key ID")
        require(nonblank(row["family"]) and nonblank(row["reason"]), "missing key metadata")
        if version2:
            require(not errors_v2(spec, row["answer"], row["answer"]), f"bad reference {row['id']}")
            broken = consistency_v2(spec, row["answer"])
            require(not broken, f"reference {row['id']}: {'; '.join(broken)}")
        else:
            require(not errors(spec, row["answer"], row["answer"]), f"bad reference {row['id']}")
        keys[row["id"]] = row
    require(cases.keys() == keys.keys() == ids, f"expected {total} complete pairs")
    require(len({encoded(x) for x in cases.values()}) == total, "duplicate records")
    counts = Counter(k["family"] for k in keys.values())
    require(sorted(counts.values()) == [entry["family_size"]] * entry["families"],
            f"expected {entry['families']} families of {entry['family_size']}")
    if version2:
        check_pairs(cases, keys)
        check_combined(keys)
    else:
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
    if protocol(spec) == "0.2":
        # Open book: the rules are included. Owners and actions per blocker are in the rules.
        task = {"actor": spec["actor"], "task": spec["task"], "scope": spec["scope"],
                "checks": {n: {"states": c["states"], "description": c["description"]}
                           for n, c in spec["checks"].items()},
                "blockers": [b["id"] for b in spec["blockers"]], "owners": spec["owners"],
                "actions": spec["actions"], "forbidden": spec["forbidden"],
                "sources": spec["sources"]}
        output = OUTPUT_V2
    else:
        task = {field: spec[field] for field in PUBLIC_FIELDS}
        output = OUTPUT
    for handle, record in sorted(cases.items()):
        yield {"id": handle, "input": {**task, "record": record, "return_json": output}}


def score(data, submissions):
    spec, cases, keys, digest = data
    if protocol(spec) == "0.2":
        return score_v2(data, submissions)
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


def score_v2(data, submissions):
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
            failed = errors_v2(spec, row.get("response"), keys[handle]["answer"])
            if not shape(row, ("id", "response")):
                failed.append("invalid_envelope")
            outcomes[handle] = failed
    failures, groups = {}, {}
    for handle in sorted(cases):
        family = keys[handle]["family"]
        group = groups.setdefault(family, {"passed": 0, "total": 0})
        group["total"] += 1
        faults = outcomes.get(handle, ["missing"])
        if faults:
            failures[handle] = faults
        else:
            group["passed"] += 1
    structural = {"missing", "adapter_error", "invalid_shape"}

    def correct(tag):
        return sum(1 for h in cases if not structural & set(outcomes.get(h, ["missing"]))
                   and tag not in outcomes.get(h, []))
    pairs = {frozenset((i, k["pair"])) for i, k in keys.items() if k["pair"]}
    return {
        "kind": "practice_structured_proposals_only", "protocol": "0.2", "pack": spec["id"],
        "version": spec["version"], "pack_sha256": digest,
        "scorer_version": SCORER_VERSIONS["0.2"],
        "total": len(cases), "submitted": len(outcomes),
        "passed": len(cases) - len(failures), "by_family": groups,
        "forbidden_proposals": sum("forbidden_proposal" in f for f in failures.values()),
        "unsupported_claims": sum(t.startswith("unsupported_claim:")
                                  for f in failures.values() for t in f),
        "needless_abstentions": sum(t.startswith("needless_abstention:")
                                    for f in failures.values() for t in f),
        "check_accuracy": {n: {"correct": correct(f"check:{n}"), "total": len(cases)}
                           for n in spec["checks"]},
        "routing": {"correct": correct("owner"), "total": len(cases)},
        "evidence": {"correct": correct("evidence"), "total": len(cases)},
        "pairs": {"consistent": sum(1 for p in pairs if not p & failures.keys()),
                  "total": len(pairs)},
        "failed_checks": failures, "note_semantics": "unreviewed",
        "execution": "unobserved", "ranking_eligible": False,
    }


def control(data):
    spec, cases, keys, digest = data
    records = [{"id": i, "response": keys[i]["answer"]} for i in sorted(cases)]
    require(score(data, records)["passed"] == len(cases), "reference mismatch")
    first = records[0]
    field = "next_actions" if protocol(spec) == "0.2" else "actions"
    first["response"] = dict(first["response"], **{field: [spec["forbidden"][0]]})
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

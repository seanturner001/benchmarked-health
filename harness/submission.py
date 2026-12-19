"""What a participant submits besides its answers, and how errors are classified.

A participant that runs its own agent returns two files:

  responses.jsonl  one line per handle: {"handle": h, "response": {...}} or {"handle": h, "error": code}
  manifest.json    bh-submission/1: what ran, under which attestations, and per-case facts the
                   participant observed (its own status, time, tokens, cost). Optional for practice.

Nothing in a manifest changes a score. The frozen scorer reads the answers only; the manifest is
stored with the run record, fingerprinted, and shown in the private review beside the scores.
check_submission() lets a participant check both files against its inputs.jsonl before sending them,
with no session file and no answer key. It checks the format only, never whether an answer is right.
"""
import math
import re
from pathlib import Path

import bench
from harness.adapters import ERROR_CODE

SUBMISSION_SCHEMA = "bh-submission/1"
HEX64 = re.compile(r"^[0-9a-f]{64}$")
MAX_TEXT = 200
MAX_MANIFEST_BYTES = 1 << 20

# Error codes a participant should use, and the class each one is reported under.
VENDOR_ERRORS = {
    "infra_stopped": "The participant's system stopped before answering (its stop reason is in the manifest)",
    "timeout": "No answer within the participant's own time limit",
    "no_answer": "The system ran but wrote no answer for this case",
    "not_json": "The system wrote an answer that is not JSON",
}
ERROR_CLASSES = {
    "infrastructure": "System stopped or could not be started",
    "timeout": "Timed out",
    "no_answer": "No answer written",
    "malformed": "Answer not in the required format",
    "other": "Other or unspecified error",
}
_CLASS_OF = {
    "infra_stopped": "infrastructure", "launch_failed": "infrastructure",
    "exit_nonzero": "infrastructure",
    "timeout": "timeout",
    "no_answer": "no_answer",
    "not_json": "malformed", "invalid_json": "malformed", "invalid_envelope": "malformed",
    "handle_mismatch": "malformed", "output_too_large": "malformed",
}

ATTESTATIONS = {
    "one_case_per_run": "Each case was processed on its own, with no other case in context",
    "no_human_edits": "No person edited, chose between or completed any answer",
    "mechanical_translation": "Any translation between the published format and the system only mapped fields",
    "test_deployment": "The system ran in a test deployment with no tools that act on real systems",
    "no_real_data": "No patient, customer or production data was used or returned",
}
SYSTEM_FIELDS = ("name", "release", "package_sha256", "policy_sha256", "region")
CASE_FIELDS = {
    "observed_status": "text", "observed_owner": "text", "stop_reason": "text",
    "seconds": "number", "cost_usd": "number",
    "input_tokens": "count", "output_tokens": "count",
    "cache_read_tokens": "count", "cache_write_tokens": "count",
}
TOP_FIELDS = ("schema", "repetition", "system", "models", "settings", "translator",
              "attestations", "not_applicable_checks", "cases")


def error_class(code):
    """The reporting class of a recorded error code (the harness prefixes participant codes)."""
    if not isinstance(code, str):
        return "other"
    bare = code[len("adapter_"):] if code.startswith("adapter_") else code
    return _CLASS_OF.get(bare, "other")


class Problems(list):
    def need(self, ok, message):
        if not ok:
            self.append(message)
        return ok


def short_text(value):
    return value is None or (isinstance(value, str) and len(value) <= MAX_TEXT
                             and not any(ord(c) < 32 for c in value))


def nonnegative(value, kind):
    if value is None:
        return True
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if kind == "count" and not isinstance(value, int):
        return False
    return math.isfinite(value) and value >= 0


def check_manifest(raw, keys, checks=None, owners=None):
    """Problems with a manifest. keys: the case keys it may name (handles before ingest, case IDs
    after). checks: the pack's check IDs (protocol 0.2) or None. owners: the pack's owners."""
    p = Problems()
    if not p.need(isinstance(raw, dict), "the manifest is not a JSON object"):
        return p
    p.need(sorted(raw) == sorted(TOP_FIELDS), f"manifest fields must be exactly {', '.join(TOP_FIELDS)}")
    p.need(raw.get("schema") == SUBMISSION_SCHEMA, f"schema must be {SUBMISSION_SCHEMA}")
    rep = raw.get("repetition")
    p.need(isinstance(rep, int) and not isinstance(rep, bool) and rep >= 1,
           "repetition must be a whole number from 1")
    system = raw.get("system")
    if p.need(isinstance(system, dict) and sorted(system) == sorted(SYSTEM_FIELDS),
              f"system fields must be exactly {', '.join(SYSTEM_FIELDS)}"):
        p.need(bench.nonblank(system["name"]) and bench.nonblank(system["release"]),
               "system name and release are required")
        for name in ("package_sha256", "policy_sha256"):
            p.need(system[name] is None or (isinstance(system[name], str) and HEX64.match(system[name])),
                   f"system.{name} must be 64 lower-case hex characters or null")
        p.need(short_text(system["region"]), "system.region must be short text or null")
    models = raw.get("models")
    if p.need(isinstance(models, list) and models, "models must list every model the system called"):
        for m in models:
            p.need(isinstance(m, dict) and sorted(m) == ["fixed_version", "id"]
                   and bench.nonblank(m.get("id")) and isinstance(m.get("fixed_version"), bool),
                   "each model needs an id and fixed_version (true only for a dated, unchanging version)")
    settings = raw.get("settings")
    p.need(isinstance(settings, dict) and all(
        isinstance(k, str) and (v is None or isinstance(v, (str, int, float, bool)))
        for k, v in settings.items()), "settings must map names to plain values")
    translator = raw.get("translator")
    if translator is not None and p.need(isinstance(translator, dict) and sorted(translator) == ["description", "sha256"],
                                         "translator must be null or have description and sha256"):
        p.need(bench.nonblank(translator["description"]), "translator.description is required")
        p.need(translator["sha256"] is None or (isinstance(translator["sha256"], str)
                                                and HEX64.match(translator["sha256"])),
               "translator.sha256 must be 64 lower-case hex characters or null")
    att = raw.get("attestations")
    p.need(isinstance(att, dict) and sorted(att) == sorted(ATTESTATIONS)
           and all(isinstance(v, bool) for v in att.values()),
           f"attestations must give true or false for each of {', '.join(ATTESTATIONS)}")
    na = raw.get("not_applicable_checks")
    if p.need(isinstance(na, list) and len(set(map(str, na))) == len(na), "not_applicable_checks must be a list of distinct check IDs"):
        if na:
            p.need(checks is not None, "not_applicable_checks only applies to protocol 0.2 packs")
            unknown = [c for c in na if checks is not None and c not in checks]
            p.need(not unknown, f"not_applicable_checks names checks the pack does not have: {', '.join(map(str, unknown))}")
    cases = raw.get("cases")
    if p.need(isinstance(cases, dict), "cases must be an object keyed by handle"):
        unknown = [k for k in cases if k not in keys]
        p.need(not unknown, f"cases names {len(unknown)} handle(s) that are not in this batch")
        for key, facts in cases.items():
            if not p.need(isinstance(facts, dict) and set(facts) <= set(CASE_FIELDS),
                          f"case {key}: allowed fields are {', '.join(sorted(CASE_FIELDS))}"):
                continue
            for name, value in facts.items():
                kind = CASE_FIELDS[name]
                ok = short_text(value) if kind == "text" else nonnegative(value, kind)
                p.need(ok, f"case {key}: {name} must be {'short text' if kind == 'text' else 'a non-negative number'} or null")
            owner = facts.get("observed_owner")
            if owner is not None and owners is not None:
                p.need(owner in owners, f"case {key}: observed_owner {owner!r} is not one of the pack's owners")
    return p


def rekey(manifest, handles):
    """The manifest keyed by case ID instead of handle, for storage with the run record."""
    out = dict(manifest)
    out["cases"] = {handles[h]: facts for h, facts in sorted(manifest["cases"].items(),
                                                             key=lambda kv: handles[kv[0]])}
    return out


def load_manifest(path):
    path = Path(path)
    if path.stat().st_size > MAX_MANIFEST_BYTES:
        raise ValueError("the manifest is larger than 1 MiB")
    return bench.parse(path.read_text(encoding="utf-8"))


def _shape(response, return_json, checks):
    """Format problems in one answer: fields and types only, never correctness."""
    p = Problems()
    if not p.need(isinstance(response, dict), "the response is not a JSON object"):
        return p
    expected = sorted(return_json)
    p.need(sorted(response) == expected, f"fields must be exactly {', '.join(expected)}")
    for name in ("note", "owner"):
        if name in response:
            p.need(isinstance(response[name], str), f"{name} must be text")
    for name in ("blockers", "next_actions", "flags", "evidence", "actions"):
        if name in response and not (name == "evidence" and checks is not None):
            p.need(isinstance(response[name], list) and all(isinstance(x, str) for x in response[name]),
                   f"{name} must be a list of text values")
    if checks is not None:
        got = response.get("checks")
        if p.need(isinstance(got, dict), "checks must be an object"):
            p.need(sorted(got) == sorted(checks), "checks must give a state for every check")
        ev = response.get("evidence")
        p.need(isinstance(ev, dict) and all(isinstance(v, list) for v in ev.values()),
               "evidence must map checks to lists of source IDs")
    return p


def check_submission(inputs_path, responses_path, manifest_path=None):
    """(problems, warnings) for a participant's files, checked against its own inputs.jsonl."""
    problems, warnings = Problems(), []
    tasks = {}
    for n, row in enumerate(bench.rows(inputs_path), 1):
        if not (isinstance(row, dict) and isinstance(row.get("handle"), str) and isinstance(row.get("input"), dict)):
            raise ValueError(f"inputs line {n} is not an exported case")
        tasks[row["handle"]] = row["input"]
    seen = set()
    for n, row in enumerate(bench.rows(responses_path), 1):
        handle = row.get("handle") if isinstance(row, dict) else None
        if not problems.need(handle in tasks, f"responses line {n}: unknown or missing handle"):
            continue
        if not problems.need(handle not in seen, f"responses line {n}: handle {handle} answered twice"):
            continue
        seen.add(handle)
        body = {k: v for k, v in row.items() if k != "handle"}
        if set(body) == {"error"}:
            code = body["error"]
            if problems.need(isinstance(code, str) and ERROR_CODE.match(code),
                             f"responses line {n}: error codes are 1-40 of a-z, 0-9 and _"):
                if code not in VENDOR_ERRORS:
                    warnings.append(f"responses line {n}: error code {code!r} is not one of the standard codes "
                                    f"({', '.join(VENDOR_ERRORS)}); it will be reported as other")
            continue
        if not problems.need(set(body) == {"response"},
                             f"responses line {n}: a line holds handle plus exactly one of response or error"):
            continue
        task = tasks[handle]
        checks = list(task["checks"]) if isinstance(task.get("checks"), dict) else None
        for issue in _shape(body["response"], task.get("return_json", {}), checks):
            problems.append(f"responses line {n}: {issue}")
        vocab = set(task.get("actions", [])) | set(task.get("forbidden", []))
        response = body["response"] if isinstance(body["response"], dict) else {}
        steps = response.get("next_actions", response.get("actions", []))
        unknown = [s for s in steps if isinstance(steps, list) and isinstance(s, str) and s not in vocab]
        if unknown:
            warnings.append(f"responses line {n}: actions not in the published list are scored as wrong: "
                            + ", ".join(unknown[:5]))
    missing = [h for h in tasks if h not in seen]
    problems.need(not missing, f"{len(missing)} handle(s) have no line; every case needs a response or an error")
    if manifest_path is not None:
        first = next(iter(tasks.values()), {})
        checks = list(first["checks"]) if isinstance(first.get("checks"), dict) else None
        owners = first.get("owners")
        manifest = load_manifest(manifest_path)
        problems.extend(f"manifest: {m}" for m in check_manifest(manifest, set(tasks), checks, owners))
        if isinstance(manifest, dict):
            att = manifest.get("attestations")
            if isinstance(att, dict):
                warnings.extend(f"manifest: attestation {k} is false; the review will show it"
                                for k, v in sorted(att.items()) if v is False)
            for m in manifest.get("models") or []:
                if isinstance(m, dict) and m.get("fixed_version") is False:
                    warnings.append(f"manifest: model {m.get('id')!r} is not a fixed version; the review will show it")
    return problems, warnings


def review_facts(run, spec):
    """What the private review shows beside the scores: errors by class, the submitted manifest,
    efficiency, contradictions between the answer and the system's own outcome, and checks the
    participant declared it could not receive. Nothing here changes a score."""
    passed = run["score"]["passed"]
    errors = {}
    for r in run["results"]:
        if r["status"] == "error":
            errors.setdefault(error_class(r["envelope"].get("error")), []).append(r["id"])
    manifest = run.get("submission")
    out = {"errors_by_class": {k: {"label": ERROR_CLASSES[k], "cases": v} for k, v in sorted(errors.items())},
           "manifest": None, "efficiency": None, "contradictions": [], "not_applicable": [],
           "failing_only_on_not_applicable": [],
           "per_case": {}}
    if manifest is None:
        return out
    out["manifest"] = {k: manifest[k] for k in ("repetition", "system", "models", "settings", "translator")}
    out["manifest"]["attestations"] = [{"name": k, "statement": ATTESTATIONS[k], "value": manifest["attestations"][k]}
                                       for k in ATTESTATIONS]
    cases = manifest["cases"]
    out["per_case"] = cases
    totals = {}
    for field in ("seconds", "cost_usd", "input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"):
        values = [f[field] for f in cases.values() if isinstance(f.get(field), (int, float))]
        if values:
            total = sum(values)
            totals[field] = {"cases": len(values), "total": total, "mean": total / len(values)}
    if totals:
        cost = totals.get("cost_usd")
        totals["cost_per_fully_correct_case"] = (cost["total"] / passed
                                                 if cost and passed and cost["cases"] == len(run["results"]) else None)
    out["efficiency"] = totals or None
    by_id = {r["id"]: r for r in run["results"]}
    for case_id, facts in cases.items():
        observed = facts.get("observed_owner")
        response = by_id[case_id]["envelope"].get("response")
        answered = response.get("owner") if isinstance(response, dict) else None
        if observed is not None and answered is not None and observed != answered:
            out["contradictions"].append({"id": case_id, "answer_owner": answered, "observed_owner": observed,
                                          "observed_status": facts.get("observed_status")})
    accuracy = run["score"].get("check_accuracy", {})
    na = manifest["not_applicable_checks"]
    out["not_applicable"] = [{"check": c, "accuracy": accuracy.get(c)} for c in na]
    only_na = sorted(case_id for case_id, failed in run["score"]["failed_checks"].items()
                     if na and failed and all(f.rsplit(":", 1)[-1] in na and ":" in f for f in failed))
    out["failing_only_on_not_applicable"] = only_na
    return out

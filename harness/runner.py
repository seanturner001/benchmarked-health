"""Execute, export, ingest, verify and replay runs. Scores always come from bench.score."""
import hashlib
import secrets
import subprocess
from pathlib import Path

import bench
from harness import HARNESS_VERSION, RUN_SCHEMA, RUN_TYPES
from harness.adapters import (ERROR, INVALID, MISSING, RESPONSE, CommandAdapter, Outcome,
                              interpret, make_handles, request_envelope)
from harness.config import fingerprint, load_config, validate
from harness.submission import check_manifest, load_manifest, rekey

ROOT = Path(bench.__file__).resolve().parent
SESSION_SCHEMA = "bh-session/1"
STATUSES = (RESPONSE, INVALID, ERROR, MISSING)


def code_identity():
    """Content hash of the scoring and harness code, plus the git revision when available."""
    files = [ROOT / "bench.py", *sorted((ROOT / "harness").glob("*.py"))]
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + path.read_bytes())
    revision = dirty = None
    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, timeout=5, check=False)
        status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                                cwd=ROOT, capture_output=True, text=True, timeout=5, check=False)
        if head.returncode == 0 and status.returncode == 0:
            revision, dirty = head.stdout.strip(), bool(status.stdout.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    return {"harness_sha256": digest.hexdigest(), "git_revision": revision, "git_dirty": dirty}


def checked_pack(config, pack):
    data = bench.load(pack)
    pinned = config.pinned_digest(pack)
    if pinned is None:
        raise ValueError(f"configuration does not pin a digest for pack {pack}")
    if pinned != data[3]:
        raise ValueError(f"pack digest mismatch for {pack}: configuration pins {pinned}, "
                         f"current pack is {data[3]}")
    needed = bench.scorer_version_for(pack)
    if config.raw["scorer_version"] != needed:
        raise ValueError(f"scorer version mismatch for {pack}: configuration pins "
                         f"{config.raw['scorer_version']}, the pack is scored by {needed}")
    return data


def submission(result):
    return {**result["envelope"], "id": result["id"]}


def pack_vocabulary(spec):
    """The check IDs (protocol 0.2 only) and owners a manifest may name for this pack."""
    checks = list(spec["checks"]) if bench.protocol(spec) == "0.2" else None
    return checks, spec.get("owners")


def build_record(config, data, outcomes, submission_manifest=None):
    spec, cases, _, digest = data
    results = []
    for case_id in sorted(cases):
        outcome = outcomes.get(case_id, Outcome(MISSING, {}))
        results.append({"id": case_id, "status": outcome.status, "envelope": outcome.payload})
    report = bench.score(data, [submission(r) for r in results if r["status"] != MISSING])
    record = {
        "schema": RUN_SCHEMA, "harness_version": HARNESS_VERSION,
        "run_type": config.run_type, "evidence_label": RUN_TYPES[config.run_type],
        "pack": spec["id"], "pack_version": spec["version"], "pack_sha256": digest,
        "scorer_version": report["scorer_version"],
        "config": config.raw, "config_sha256": config.sha256,
        "adapter_files_sha256": config.adapter_files(),
        "network_enforcement": config.network_enforcement(),
        "code": code_identity(), "roster": sorted(cases), "results": results, "score": report,
    }
    if submission_manifest is not None:
        record["submission"] = submission_manifest
    record["record_sha256"] = fingerprint(record)
    return record


def execute(config, pack, nonce=None, adapter=None, progress=None):
    """Run every case of a pack through the adapter. The roster is always complete."""
    if config.adapter["kind"] != "command" and adapter is None:
        raise ValueError("this configuration uses file_exchange: use export and ingest")
    data = checked_pack(config, pack)
    adapter = adapter or CommandAdapter(config)
    tasks = {row["id"]: row["input"] for row in bench.inputs(data)}
    handles = make_handles(tasks, nonce or secrets.token_hex(16))
    outcomes = {}
    for n, case_id in enumerate(sorted(tasks, key=handles.get), 1):
        outcomes[case_id] = adapter.call(handles[case_id], tasks[case_id])
        if progress:
            progress(n, len(tasks))
    return build_record(config, data, outcomes)


def export(pack, directory, nonce=None):
    """Write participant inputs and a separate harness-side session file."""
    data = bench.load(pack)
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    tasks = {row["id"]: row["input"] for row in bench.inputs(data)}
    handles = make_handles(tasks, nonce or secrets.token_hex(16))
    lines = [request_envelope(handles[i], tasks[i]) for i in sorted(tasks, key=handles.get)]
    (directory / "inputs.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    session = {"schema": SESSION_SCHEMA, "pack": pack, "pack_sha256": data[3],
               "handles": {handles[i]: i for i in sorted(tasks)}}
    (directory / "session.json").write_text(bench.encoded(session) + "\n", encoding="utf-8")
    return directory / "inputs.jsonl", directory / "session.json"


def ingest(config, session_path, responses_path, manifest_path=None):
    """Score a participant's responses keyed by handle. Batch problems fail closed. An optional
    bh-submission/1 manifest is checked, re-keyed by case ID and stored with the record."""
    if config.adapter["kind"] != "file_exchange":
        raise ValueError("ingest requires a file_exchange configuration")
    session = bench.parse(Path(session_path).read_text(encoding="utf-8"))
    if not (isinstance(session, dict) and session.get("schema") == SESSION_SCHEMA):
        raise ValueError("unreadable session file")
    data = checked_pack(config, session["pack"])
    if session["pack_sha256"] != data[3]:
        raise ValueError("pack digest mismatch: the pack changed after export")
    handles = session["handles"]
    if sorted(handles.values()) != sorted(data[1]):
        raise ValueError("session roster is incomplete")
    outcomes = {}
    for row in bench.rows(responses_path):
        handle = row.get("handle") if isinstance(row, dict) else None
        if handle not in handles:
            raise ValueError("unknown or missing handle: the batch is invalid")
        if handles[handle] in outcomes:
            raise ValueError("duplicate handle: the batch is invalid")
        outcomes[handles[handle]] = interpret(row, handle)
    manifest = None
    if manifest_path is not None:
        manifest = load_manifest(manifest_path)
        found = check_manifest(manifest, set(handles), *pack_vocabulary(data[0]))
        if found:
            raise ValueError("submission manifest is invalid: " + "; ".join(found))
        manifest = rekey(manifest, handles)
    return build_record(config, data, outcomes, manifest)


def problems(record):
    """Everything that makes a stored run unusable. An empty list means it verifies."""
    found = []
    if not isinstance(record, dict) or record.get("schema") != RUN_SCHEMA:
        return ["not a run record"]
    body = {k: v for k, v in record.items() if k != "record_sha256"}
    if fingerprint(body) != record.get("record_sha256"):
        found.append("record hash does not match its contents")
    if record.get("run_type") not in RUN_TYPES:
        found.append("unknown run type")
    try:
        validate(record["config"])
        if fingerprint(record["config"]) != record["config_sha256"]:
            found.append("configuration hash mismatch")
    except (KeyError, ValueError) as exc:
        found.append(f"invalid configuration ({exc})")
    try:
        data = bench.load(record["pack"])
    except (KeyError, ValueError) as exc:
        return found + [f"pack cannot be loaded ({exc})"]
    if record.get("pack_sha256") != data[3]:
        found.append("pack digest mismatch")
    if record.get("pack_version") != data[0]["version"]:
        found.append("pack version changed")
    if record.get("scorer_version") != bench.scorer_version_for(record["pack"]):
        found.append("scorer version changed")
    roster = sorted(data[1])
    if record.get("roster") != roster:
        found.append("roster is incomplete or differs from the pack")
    results = record.get("results")
    if not isinstance(results, list) or [r.get("id") for r in results] != roster:
        found.append("results do not cover the roster exactly once")
        return found
    if any(r.get("status") not in STATUSES for r in results):
        found.append("unknown result status")
        return found
    if any(not isinstance(r.get("envelope"), dict) or "id" in r["envelope"]
           or (r["status"] == MISSING) != (r["envelope"] == {}) for r in results):
        found.append("malformed result envelope")
        return found
    try:
        rescored = bench.score(data, [submission(r) for r in results if r["status"] != MISSING])
    except ValueError as exc:
        return found + [f"results cannot be rescored ({exc})"]
    if rescored != record.get("score"):
        found.append("stored score differs from a fresh rescoring")
    if "submission" in record:
        bad = check_manifest(record["submission"], set(roster), *pack_vocabulary(data[0]))
        if bad:
            found.append("stored submission manifest is invalid (" + "; ".join(bad[:3]) + ")")
    return found


def verify(record):
    found = problems(record)
    if found:
        raise ValueError("run does not verify: " + "; ".join(found))
    return record


def replay(config, record, nonce=None):
    """Re-execute a stored run with the same fixed configuration and compare responses."""
    verify(record)
    if config.sha256 != record["config_sha256"]:
        raise ValueError("configuration changed since the stored run")
    if config.adapter_files() != record["adapter_files_sha256"]:
        raise ValueError("adapter files changed since the stored run")
    fresh = execute(config, record["pack"], nonce=nonce)
    changed = [a["id"] for a, b in zip(record["results"], fresh["results"]) if a != b]
    return {"identical": not changed and fresh["score"] == record["score"],
            "changed_cases": changed, "fresh": fresh}


def load_run(path):
    return verify(bench.parse(Path(path).read_text(encoding="utf-8")))


def save(obj, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(bench.encoded(obj) + "\n", encoding="utf-8")
    return path


__all__ = ["execute", "export", "ingest", "verify", "replay", "problems", "load_run",
           "load_config", "save", "code_identity"]

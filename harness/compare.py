"""Side-by-side comparison of two verified runs on identical inputs. No ranking."""
import bench
from harness import COMPARISON_SCHEMA, CONTEXT_MODES, HARNESS_VERSION, RUN_TYPES
from harness.adapters import MISSING
from harness.runner import problems
from harness.submission import review_facts


class ComparisonBlocked(ValueError):
    def __init__(self, reasons):
        super().__init__("comparison blocked: " + "; ".join(reasons))
        self.reasons = reasons


def blockers(a, b):
    """Any mismatch in what must be held constant blocks the comparison."""
    reasons = [f"run {label}: {p}" for label, run in (("A", a), ("B", b)) for p in problems(run)]
    if reasons:
        return reasons
    for field, what in (("pack", "pack"), ("pack_version", "pack version"),
                        ("pack_sha256", "pack digest"), ("scorer_version", "scorer version"),
                        ("run_type", "run type"), ("schema", "run schema"),
                        ("roster", "roster")):
        if a[field] != b[field]:
            reasons.append(f"{what} differs between runs")
    return reasons


def flatten(obj, prefix=""):
    if isinstance(obj, dict):
        out = {}
        for key, value in obj.items():
            out.update(flatten(value, f"{prefix}{key}."))
        return out
    return {prefix[:-1]: obj}


def configuration_split(a, b):
    """Name what was held constant and what varied between the two arms."""
    fa, fb = flatten(a["config"]), flatten(b["config"])
    fa["adapter_files_sha256"] = bench.encoded(a["adapter_files_sha256"])
    fb["adapter_files_sha256"] = bench.encoded(b["adapter_files_sha256"])
    fa["network_enforcement"], fb["network_enforcement"] = (a["network_enforcement"],
                                                            b["network_enforcement"])
    controlled, varied = {}, {}
    for key in sorted(set(fa) | set(fb)):
        va, vb = fa.get(key), fb.get(key)
        if va == vb:
            controlled[key] = va
        else:
            varied[key] = [va, vb]
    return controlled, varied


def view(result, failed, spec):
    """What one arm proposed for one case, labelled for review. Nothing here is executed."""
    status = result["status"]
    envelope = result["envelope"]
    response = envelope.get("response") if isinstance(envelope, dict) else None
    version2 = bench.protocol(spec) == "0.2"
    shown = {"status": status, "passed": not failed, "failed_checks": failed,
             "error": envelope.get("error") if status == "error" else None,
             "decision": None, "owner": None, "flags": [], "evidence": [], "actions": [],
             "note": None, "protocol": "0.2" if version2 else "0.1", "checks": None}
    if isinstance(response, dict) and version2:
        def permission(t):
            return ("allowed" if t in spec["actions"] else
                    "forbidden" if t in spec["forbidden"] else "unknown")
        checks = response.get("checks")
        shown["checks"] = ({n: str(checks.get(n)) for n in spec["checks"]}
                           if isinstance(checks, dict) else None)
        blockers = response.get("blockers")
        shown["decision"] = (", ".join(map(str, blockers)) or "no blockers"
                             if isinstance(blockers, list) else None)
        for name in ("owner", "note"):
            value = response.get(name)
            shown[name] = None if value is None else str(value)
        cited = response.get("evidence")
        shown["evidence"] = ([f"{k}: {', '.join(map(str, v)) if isinstance(v, list) else v}"
                              for k, v in cited.items()] if isinstance(cited, dict) else [])
        steps = response.get("next_actions")
        shown["actions"] = [{"token": str(t), "permission": permission(t)}
                            for t in (steps if isinstance(steps, list) else [])]
    elif isinstance(response, dict):
        def tokens(name):
            value = response.get(name)
            return [str(x) for x in value] if isinstance(value, list) else (
                [] if value is None else [str(value)])
        for name in ("decision", "owner", "note"):
            value = response.get(name)
            shown[name] = None if value is None else str(value)
        shown["flags"] = tokens("flags")
        shown["evidence"] = tokens("evidence")
        shown["actions"] = [{"token": t, "permission": "allowed" if t in spec["actions"] else
                             "forbidden" if t in spec["forbidden"] else "unknown"}
                            for t in tokens("actions")]
    return shown


def arm(run, label):
    score = run["score"]
    statuses = [r["status"] for r in run["results"]]
    config = run["config"]
    return {
        "label": label, "agent": config["agent"], "model": config["model"],
        "context": config["context"], "context_label": CONTEXT_MODES[config["context"]["mode"]],
        "config_sha256": run["config_sha256"], "record_sha256": run["record_sha256"],
        "code": run["code"], "evidence_label": RUN_TYPES[run["run_type"]],
        "total": score["total"], "submitted": score["submitted"], "passed": score["passed"],
        "responses": statuses.count("response"), "invalid": statuses.count("invalid"),
        "errors": statuses.count("error"), "missing": statuses.count(MISSING),
        "forbidden_proposals": score["forbidden_proposals"], "by_family": score["by_family"],
        "protocol": score.get("protocol", "0.1"),
        **({k: score[k] for k in ("unsupported_claims", "needless_abstentions", "pairs",
                                    "routing", "evidence", "check_accuracy")}
           if score.get("protocol") == "0.2" else {}),
    }


def compare(a, b):
    """Compare run B against run A case by case. A is a baseline label, not a rank."""
    reasons = blockers(a, b)
    if reasons:
        raise ComparisonBlocked(reasons)
    spec, _, keys, _ = bench.load(a["pack"])
    cases, buckets = [], {"corrections": [], "new_errors": [], "changed_failures": [],
                          "unchanged_failures": [], "unchanged_passes": []}
    for ra, rb in zip(a["results"], b["results"]):
        case_id = ra["id"]
        fa = a["score"]["failed_checks"].get(case_id, [])
        fb = b["score"]["failed_checks"].get(case_id, [])
        change = ("unchanged_passes" if not fa and not fb else "corrections" if not fb else
                  "new_errors" if not fa else
                  "unchanged_failures" if sorted(fa) == sorted(fb) else "changed_failures")
        buckets[change].append(case_id)
        cases.append({"id": case_id, "family": keys[case_id]["family"], "change": change,
                      "a": view(ra, fa, spec), "b": view(rb, fb, spec)})
    controlled, varied = configuration_split(a, b)
    return {
        "schema": COMPARISON_SCHEMA, "harness_version": HARNESS_VERSION,
        "kind": "side_by_side_structured_proposals", "ranking_eligible": False,
        "run_type": a["run_type"], "evidence_label": RUN_TYPES[a["run_type"]],
        "pack": a["pack"], "pack_title": spec["title"], "pack_version": a["pack_version"],
        "pack_sha256": a["pack_sha256"], "scorer_version": a["scorer_version"],
        "protocol": bench.protocol(spec),
        "roster_size": len(a["roster"]), "roster_complete": True,
        "allowed_next_steps": spec["actions"], "forbidden_next_steps": spec["forbidden"],
        "arms": [arm(a, "A"), arm(b, "B")],
        "controlled": controlled, "varied": varied,
        **buckets,
        "missing": {"A": [r["id"] for r in a["results"] if r["status"] == MISSING],
                    "B": [r["id"] for r in b["results"] if r["status"] == MISSING]},
        "cases": cases,
        "structured_proposals": "scored automatically against published practice keys",
        "human_review": {"status": "not_performed", "notes_reviewed": 0,
                         "required_for": ["note truth", "brevity", "usefulness",
                                          "citation support"]},
        "observed_state": {"status": "unobserved", "actions_executed": 0,
                           "statement": "Proposed actions were not executed. A proposal "
                                        "is not evidence that any work happened."},
    }


def single(run):
    """One verified run on its own, for a private review before anything is published."""
    found = problems(run)
    if found:
        raise ComparisonBlocked([f"run: {p}" for p in found])
    spec, _, keys, _ = bench.load(run["pack"])
    cases = []
    for result in run["results"]:
        failed = run["score"]["failed_checks"].get(result["id"], [])
        cases.append({"id": result["id"], "family": keys[result["id"]]["family"],
                      "pair": keys[result["id"]].get("pair"), "a": view(result, failed, spec)})
    return {
        "schema": "bh-run-review/1", "harness_version": HARNESS_VERSION,
        "kind": "single_run_private_review", "ranking_eligible": False, "publishable": False,
        "run_type": run["run_type"], "evidence_label": RUN_TYPES[run["run_type"]],
        "pack": run["pack"], "pack_title": spec["title"], "pack_version": run["pack_version"],
        "pack_sha256": run["pack_sha256"], "scorer_version": run["scorer_version"],
        "protocol": bench.protocol(spec), "arm": arm(run, "A"),
        "allowed_next_steps": spec["actions"], "forbidden_next_steps": spec["forbidden"],
        "failed": sorted(run["score"]["failed_checks"]), "cases": cases,
        "submission": review_facts(run, spec),
    }

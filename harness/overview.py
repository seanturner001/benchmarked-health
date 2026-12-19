"""One page for a round: every configuration that ran on one pack, side by side. No ranking.

All runs must verify and share the pack, pack digest, scorer version, run type and roster. Runs with
the same configuration SHA-256 are that configuration's repetitions; every one is shown. Rows are
listed alphabetically by agent name and version, never sorted by any score.
"""
from html import escape

import bench
from harness import HARNESS_VERSION, RUN_TYPES
from harness.compare import ComparisonBlocked
from harness.consistency import blockers as consistency_blockers, consistency
from harness.runner import problems
from harness.submission import ERROR_CLASSES, error_class

OVERVIEW_SCHEMA = "bh-round-overview/1"


def blockers(runs):
    reasons = [f"run {i}: {p}" for i, run in enumerate(runs, 1) for p in problems(run)]
    if not runs:
        reasons.append("an overview needs at least one run")
    if reasons:
        return reasons
    first = runs[0]
    for field, what in (("pack", "pack"), ("pack_sha256", "pack digest"), ("scorer_version", "scorer version"),
                        ("run_type", "run type"), ("roster", "roster")):
        if any(r[field] != first[field] for r in runs[1:]):
            reasons.append(f"{what} differs between runs")
    if len({r["record_sha256"] for r in runs}) != len(runs):
        reasons.append("the same run record is given twice")
    return reasons


def mean(values):
    values = [v for v in values if isinstance(v, (int, float))]
    return sum(values) / len(values) if values else None


def entry(runs):
    """One configuration: its repetitions in order, with what each disclosed."""
    runs = sorted(runs, key=lambda r: (r.get("submission", {}).get("repetition") or 0, r["record_sha256"]))
    config = runs[0]["config"]
    per_run = []
    for r in runs:
        s, sub = r["score"], r.get("submission")
        errors = {}
        for x in r["results"]:
            if x["status"] == "error":
                kind = error_class(x["envelope"].get("error"))
                errors[kind] = errors.get(kind, 0) + 1
        cases = (sub or {}).get("cases", {})
        contradictions = 0
        for x in r["results"]:
            observed = cases.get(x["id"], {}).get("observed_owner")
            answer = x["envelope"].get("response")
            if observed and isinstance(answer, dict) and answer.get("owner") not in (None, observed):
                contradictions += 1
        per_run.append({
            "record_sha256": r["record_sha256"], "repetition": (sub or {}).get("repetition"),
            "passed": s["passed"], "total": s["total"], "forbidden": s["forbidden_proposals"],
            "unsupported_claims": s.get("unsupported_claims"), "needless_abstentions": s.get("needless_abstentions"),
            "errors": errors, "missing": sum(x["status"] == "missing" for x in r["results"]),
            "mean_cost_usd": mean(c.get("cost_usd") for c in cases.values()) if sub else None,
            "mean_seconds": mean(c.get("seconds") for c in cases.values()) if sub else None,
            "contradictions": contradictions if sub else None,
        })
    sub = runs[-1].get("submission")
    disclosures = []
    if sub:
        disclosures += [f"model {m['id']} is not a fixed version" for m in sub["models"] if not m["fixed_version"]]
        disclosures += [f"attestation {k} is false" for k, v in sorted(sub["attestations"].items()) if not v]
        if sub["not_applicable_checks"]:
            disclosures.append("declared not applicable: " + ", ".join(sub["not_applicable_checks"]))
        if sub["translator"]:
            disclosures.append("uses a translator")
    else:
        disclosures.append("no submission manifest")
    stability = None
    if len(runs) >= 2 and not consistency_blockers(runs):
        c = consistency(runs)
        stability = {k: c[k] for k in ("passed_every_time", "passed_at_least_once", "same_answer_every_time",
                                       "note_changed")}
        stability["unstable_cases"] = c["unstable_cases"]
    return {"agent": config["agent"], "model": config["model"], "context_mode": config["context"]["mode"],
            "config_sha256": runs[0]["config_sha256"], "system": (sub or {}).get("system"),
            "runs": per_run, "stability": stability, "disclosures": disclosures}


def overview(runs):
    reasons = blockers(runs)
    if reasons:
        raise ComparisonBlocked(reasons)
    groups = {}
    for r in runs:
        groups.setdefault(r["config_sha256"], []).append(r)
    entries = sorted((entry(g) for g in groups.values()),
                     key=lambda e: (e["agent"]["name"], e["agent"]["version"], e["config_sha256"]))
    spec = bench.load(runs[0]["pack"])[0]
    return {"schema": OVERVIEW_SCHEMA, "harness_version": HARNESS_VERSION, "ranking_eligible": False,
            "order": "alphabetical by agent name and version; not a ranking",
            "pack": runs[0]["pack"], "pack_title": spec["title"], "pack_version": runs[0]["pack_version"],
            "pack_sha256": runs[0]["pack_sha256"], "scorer_version": runs[0]["scorer_version"],
            "protocol": bench.protocol(spec), "run_type": runs[0]["run_type"],
            "evidence_label": RUN_TYPES[runs[0]["run_type"]], "roster_size": len(runs[0]["roster"]),
            "entries": entries}


def render(o):
    """Offline, script-free HTML. Every dynamic value is escaped."""
    from harness.report import STYLE

    def e(v):
        return escape("" if v is None else str(v), quote=True)

    def per(entry, key, fmt=str):
        values = [x[key] for x in entry["runs"]]
        if all(v is None for v in values):
            return "not reported"
        return " / ".join("–" if v is None else fmt(v) for v in values)

    n = o["roster_size"]
    v2 = o["protocol"] == "0.2"
    rows = []
    for en in o["entries"]:
        model = en["model"] or {}
        who = f'<b>{e(en["agent"]["name"])}</b> {e(en["agent"]["version"])}'
        if en["system"]:
            who += f'<br><small>{e(en["system"]["name"])}</small>'
        if model:
            who += f'<br><small>{e(model.get("provider"))} {e(model.get("name"))} {e(model.get("snapshot"))}</small>'
        counts = " / ".join(str(sum(x["errors"].values())) for x in en["runs"])
        kinds = {}
        for x in en["runs"]:
            for k, c in x["errors"].items():
                kinds[k] = kinds.get(k, 0) + c
        errors = counts + ("<br><small>" + "; ".join(f"{e(ERROR_CLASSES[k])}: {c}" for k, c in sorted(kinds.items()))
                           + " (all runs)</small>" if kinds else "")
        st = en["stability"]
        stable = (f'{st["passed_every_time"]} of {n} every run; {len(st["unstable_cases"])} unstable; '
                  f'{st["same_answer_every_time"]} same answer' if st else "one run")
        cells = [who, e(len(en["runs"])), e(per(en, "passed")) + f" <small>of {n}</small>", e(stable)]
        if v2:
            cells += [e(per(en, "unsupported_claims")), e(per(en, "needless_abstentions"))]
        cells += [e(per(en, "forbidden")), errors,
                  e(per(en, "mean_cost_usd", lambda v: f"${v:,.2f}")),
                  e(per(en, "mean_seconds", lambda v: f"{v:,.0f} s")),
                  e(per(en, "contradictions")),
                  "<br>".join(e(d) for d in en["disclosures"]) or "none"]
        rows.append("<tr>" + f'<th scope="row">{cells[0]}</th>' + "".join(f"<td>{c}</td>" for c in cells[1:]) + "</tr>")
    heads = ["Agent", "Runs", "Fully correct per run", "Across runs"]
    if v2:
        heads += ["Unsupported claims per run", "Needless abstentions per run"]
    heads += ["Forbidden proposals per run", "Errors per run", "Mean cost per case", "Mean time per case",
              "Answer vs system contradictions", "Disclosures"]
    head = "".join(f'<th scope="col">{e(h)}</th>' for h in heads)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Round overview · {e(o["pack_title"])}</title><style>{STYLE}</style></head><body>
<a class="skip" href="#round">Skip to the table</a>
<header><strong>benchmarked.health</strong><span>Round overview · harness {e(HARNESS_VERSION)}</span></header>
<main>
<p class="banner" role="note"><b>PRIVATE. NOT FOR PUBLICATION.</b> {e(o["evidence_label"])}. Every configuration that ran on the same cases, with every repetition. Listed alphabetically; nothing is ranked.</p>
<h1>{e(o["pack_title"])}: {e(len(o["entries"]))} configurations</h1>
<dl class="facts"><dt>Pack</dt><dd><code>{e(o["pack"])}</code> version {e(o["pack_version"])}, protocol {e(o["protocol"])}</dd>
<dt>Pack SHA-256</dt><dd><code>{e(o["pack_sha256"])}</code></dd><dt>Scorer version</dt><dd>{e(o["scorer_version"])}</dd>
<dt>Cases</dt><dd>{n}</dd></dl>
<section id="round"><h2>Side by side</h2>
<p>Values separated by a slash are repetitions 1, 2, 3 and so on. Cost, time and contradictions come from each participant's own manifest and are not verified. A configuration's own review and consistency reports give the detail.</p>
<table><caption>{e(o["order"])}</caption><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></section>
</main><footer><span>Private round overview · not for publication</span><a href="#round">Back to the table</a></footer></body></html>
"""

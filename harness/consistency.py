"""Consistency of one configuration across repeated runs of the same cases. No ranking.

Every run must verify and share the pack, pack digest, scorer version, run type, roster and the
exact configuration (its SHA-256). Each repetition is reported; none is dropped or preferred.
"""
from html import escape

import bench
from harness import HARNESS_VERSION, RUN_TYPES
from harness.compare import ComparisonBlocked
from harness.runner import problems

CONSISTENCY_SCHEMA = "bh-consistency/1"


def blockers(runs):
    reasons = [f"run {i}: {p}" for i, run in enumerate(runs, 1) for p in problems(run)]
    if len(runs) < 2:
        reasons.append("consistency needs at least two runs")
    if reasons:
        return reasons
    first = runs[0]
    for field, what in (("pack", "pack"), ("pack_sha256", "pack digest"), ("scorer_version", "scorer version"),
                        ("run_type", "run type"), ("roster", "roster"), ("config_sha256", "configuration")):
        if any(r[field] != first[field] for r in runs[1:]):
            reasons.append(f"{what} differs between runs")
    if len({r["record_sha256"] for r in runs}) != len(runs):
        reasons.append("the same run record is given twice")
    reps = [r.get("submission", {}).get("repetition") for r in runs]
    if all(x is not None for x in reps) and len(set(reps)) != len(reps):
        reasons.append("two runs declare the same repetition number")
    return reasons


def answer_of(result):
    """(structured answer, note) for one run of one case. The note is free text and is compared
    separately, so a reworded note does not make an otherwise identical answer count as different."""
    env = result["envelope"]
    if result["status"] == "missing":
        return "missing", None
    if result["status"] == "error":
        return "error:" + str(env.get("error")), None
    response = env.get("response")
    if isinstance(response, dict):
        return bench.encoded({k: v for k, v in response.items() if k != "note"}), response.get("note")
    return bench.encoded(response), None


def consistency(runs):
    reasons = blockers(runs)
    if reasons:
        raise ComparisonBlocked(reasons)
    spec = bench.load(runs[0]["pack"])[0]
    k = len(runs)
    cases = []
    for i, case_id in enumerate(runs[0]["roster"]):
        passes = [not r["score"]["failed_checks"].get(case_id) and r["results"][i]["status"] == "response"
                  for r in runs]
        answers = [answer_of(r["results"][i]) for r in runs]
        notes = [n for _, n in answers if n is not None]
        cases.append({"id": case_id, "passes": passes, "passed_every_time": all(passes),
                      "passed_at_least_once": any(passes),
                      "distinct_answers": len({a for a, _ in answers}),
                      "note_changed": len(set(map(str, notes))) > 1,
                      "statuses": [r["results"][i]["status"] for r in runs]})
    config = runs[0]["config"]
    return {
        "schema": CONSISTENCY_SCHEMA, "harness_version": HARNESS_VERSION, "ranking_eligible": False,
        "pack": runs[0]["pack"], "pack_title": spec["title"], "pack_sha256": runs[0]["pack_sha256"],
        "scorer_version": runs[0]["scorer_version"], "evidence_label": RUN_TYPES[runs[0]["run_type"]],
        "agent": config["agent"], "model": config["model"], "config_sha256": runs[0]["config_sha256"],
        "repetitions": k, "roster_size": len(cases),
        "runs": [{"record_sha256": r["record_sha256"], "passed": r["score"]["passed"],
                  "repetition": r.get("submission", {}).get("repetition")} for r in runs],
        "passed_every_time": sum(c["passed_every_time"] for c in cases),
        "passed_at_least_once": sum(c["passed_at_least_once"] for c in cases),
        "same_answer_every_time": sum(c["distinct_answers"] == 1 for c in cases),
        "note_changed": sum(c["note_changed"] for c in cases),
        "unstable_cases": [c["id"] for c in cases if c["passed_at_least_once"] and not c["passed_every_time"]],
        "cases": cases,
    }


def render(c):
    """Offline, script-free HTML. Every dynamic value is escaped."""
    def e(v):
        return escape("" if v is None else str(v), quote=True)
    from harness.report import STYLE
    n, k = c["roster_size"], c["repetitions"]
    runs = "".join(f'<tr><th scope="row">{e(r["repetition"] or i)}</th><td>{e(r["passed"])} of {n}</td>'
                   f'<td><code>{e(r["record_sha256"])}</code></td></tr>' for i, r in enumerate(c["runs"], 1))
    rows = "".join(
        f'<tr><th scope="row"><code>{e(x["id"])}</code></th>'
        + "".join(f'<td>{"pass" if p else "fail"} ({e(s)})</td>' for p, s in zip(x["passes"], x["statuses"]))
        + f'<td>{e(x["distinct_answers"])}</td></tr>' for x in c["cases"])
    heads = "".join(f'<th scope="col">Run {i}</th>' for i in range(1, k + 1))
    model = c["model"] or {}
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Consistency · {e(c["pack_title"])}</title><style>{STYLE}</style></head><body>
<a class="skip" href="#cases">Skip to the cases</a>
<header><strong>benchmarked.health</strong><span>Consistency report · harness {e(HARNESS_VERSION)}</span></header>
<main>
<p class="banner" role="note"><b>PRIVATE. NOT FOR PUBLICATION.</b> {e(c["evidence_label"])}. One configuration run {e(k)} times on the same cases. Every run is reported; none is preferred.</p>
<h1>{e(c["pack_title"])}: {e(k)} repetitions</h1>
<dl class="facts"><dt>Agent</dt><dd>{e(c["agent"]["name"])} {e(c["agent"]["version"])} · {e(model.get("name"))} {e(model.get("snapshot"))}</dd>
<dt>Configuration SHA-256</dt><dd><code>{e(c["config_sha256"])}</code></dd>
<dt>Pack SHA-256</dt><dd><code>{e(c["pack_sha256"])}</code></dd><dt>Scorer version</dt><dd>{e(c["scorer_version"])}</dd></dl>
<section><h2>Summary</h2><table><caption>Across all repetitions</caption><tbody>
<tr><th scope="row">Fully correct in every run</th><td>{e(c["passed_every_time"])} of {n}</td></tr>
<tr><th scope="row">Fully correct in at least one run</th><td>{e(c["passed_at_least_once"])} of {n}</td></tr>
<tr><th scope="row">Same structured answer in every run (notes set aside)</th><td>{e(c["same_answer_every_time"])} of {n}</td></tr>
<tr><th scope="row">Note worded differently between runs</th><td>{e(c["note_changed"])} of {n}</td></tr>
<tr><th scope="row">Unstable cases (right sometimes)</th><td>{e(len(c["unstable_cases"]))}</td></tr>
</tbody></table>
<table><caption>Each run</caption><thead><tr><th scope="col">Repetition</th><th scope="col">Fully correct</th><th scope="col">Run record SHA-256</th></tr></thead><tbody>{runs}</tbody></table></section>
<section id="cases"><h2>Every case</h2><table><caption>Pass or fail per run, with the outcome status, and how many different structured answers the runs gave (notes set aside)</caption>
<thead><tr><th scope="col">Case</th>{heads}<th scope="col">Different answers</th></tr></thead><tbody>{rows}</tbody></table></section>
</main><footer><span>Private consistency report · not for publication</span><a href="#cases">Back to cases</a></footer></body></html>
"""

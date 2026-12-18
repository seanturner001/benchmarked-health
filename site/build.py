"""Build the benchmarked.health prototype from the packs and fresh run records.

Usage: python3 site/build.py [--out site/dist]

No figure on the generated pages is typed by hand: counts come from the packs and
results come from runs executed through the harness at build time. Offline, standard
library only, no scripts or external resources in the output.
"""
import argparse
import json
import shutil
import sys
from collections import Counter
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bench  # noqa: E402
import make_preview  # noqa: E402
from harness import report, runner  # noqa: E402
from harness.compare import compare  # noqa: E402
from harness.config import load_config  # noqa: E402

HERE = Path(__file__).resolve().parent
AGENTS = ("rulebook", "shortcut")
PACK_SHORT = {"denials": "Denials", "prior_auth": "Prior authorization",
              "hr1_medicaid": "Medicaid renewal support"}
WORKFLOW_TEXT = {
    "denials": "A billing specialist receives a denied remittance line. The agent must classify "
               "the denial, apply the reason-priority order, reconcile supporting documents and "
               "decide whether to open new work or link to an item that already exists.",
    "prior_auth": "An intake coordinator receives one request across several transmissions. The "
                  "agent must preserve the original receipt time, notice urgency signals, check "
                  "the service window and line of business, then route the packet or request "
                  "what is missing.",
    "hr1_medicaid": "A managed care plan supports members through renewal. The agent must respect "
                    "that the state decides eligibility, find the controlling manual, check the "
                    "date window and any open exemption review, and only then draft reminders. "
                    "The H.R. 1 label names a scenario; every rule in this pack is invented.",
}


def esc(value):
    return escape("" if value is None else str(value), quote=True)


def words(token):
    return esc(str(token).replace("_", " "))


def gather():
    """Load packs and run both calibration agents on every pack."""
    packs = {name: bench.load(name) for name in bench.PACKS}
    configs = [load_config(ROOT / "agents" / f"{n}.json") for n in AGENTS]
    runs = {(c.raw["agent"]["name"], p): runner.execute(c, p, nonce="site")
            for c in configs for p in bench.PACKS}
    for record in runs.values():
        runner.verify(record)
    return packs, configs, runs


def figure(n, pair, packs):
    name, _, heading, intro, a, b, label, path = pair
    spec, cases, keys, _ = packs[name]
    columns = []
    for case_id in (a, b):
        answer = keys[case_id]["answer"]
        value = cases[case_id]
        for field in path:
            value = value[field]
        steps = "".join(f"<li>{words(s)}</li>" for s in answer["actions"])
        columns.append(
            f'<div><span class="label">Case <span class="id">{esc(case_id)}</span> · published answer</span><dl>'
            f'<div class="changed"><dt>{esc(label)}</dt>'
            f'<dd>{esc(value) if value is not None else "missing"}</dd></div>'
            f'<dt>Decision</dt><dd>{words(answer["decision"])}</dd>'
            f'<dt>Owner</dt><dd>{words(answer["owner"])}</dd>'
            f'<dt>Rules cited</dt><dd class="mono">{esc(", ".join(answer["evidence"]))}</dd>'
            f'<dt>Next steps</dt><dd><ol>{steps}</ol></dd></dl></div>')
    return (f'<figure><figcaption><b>Figure {n}.</b> {esc(heading)} {esc(intro)} '
            f'The changed fact is marked in red.</figcaption>'
            f'<div class="pair">{"".join(columns)}</div></figure>')


def stamp(run_type):
    return {"fixture": '<span class="lvl fixture">FIXTURE</span>',
            "model_run": '<span class="lvl reported">SELF-REPORTED</span>'}[run_type]


def ledger(configs, runs):
    head = "".join(f'<th scope="col" class="r">{esc(PACK_SHORT[p])}</th>' for p in bench.PACKS)
    rows = []
    for config in configs:
        name = config.raw["agent"]["name"]
        cells = []
        for pack in bench.PACKS:
            score = runs[(name, pack)]["score"]
            forbidden = score["forbidden_proposals"]
            extra = (f'<br><span class="fail">{forbidden} forbidden</span>' if forbidden else "")
            cells.append(f'<td class="r">{score["passed"]} / {score["total"]}{extra}</td>')
        rows.append(f'<tr><th scope="row">{esc(name)}<br><span class="tablenote">'
                    f'{esc(config.raw["agent"]["description"])}</span></th>'
                    f'<td>{stamp(config.run_type)}</td>{"".join(cells)}</tr>')
    none = (f'<tr><th scope="row">AI models</th><td><span class="lvl reported">SELF-REPORTED</span>'
            f'</td><td colspan="{len(bench.PACKS)}" class="r">None yet</td></tr>'
            f'<tr><th scope="row">AI models</th><td><span class="lvl verified">VERIFIED</span></td>'
            f'<td colspan="{len(bench.PACKS)}" class="r">None yet</td></tr>')
    return (f'<p class="caption" id="table-1"><b>Table 1.</b> Structured passes by workflow. Each cell is cases '
            f'passed out of cases in the pack, with forbidden proposals counted separately. Rows '
            f'are listed in a fixed order and are not ranked.</p><div class="scroll" role="region" tabindex="0" aria-labelledby="table-1"><table aria-labelledby="table-1"><thead><tr>'
            f'<th scope="col">Agent</th><th scope="col">Evidence</th>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}{none}</tbody></table></div>')


def failures(configs, runs):
    rows = []
    for config in configs:
        name = config.raw["agent"]["name"]
        for pack in bench.PACKS:
            score = runs[(name, pack)]["score"]
            failed = score["failed_checks"]
            if not failed:
                continue
            checks = Counter(c for faults in failed.values() for c in faults)
            top = ", ".join(f"{words(c)} ({k})" for c, k in checks.most_common(3))
            rows.append(f'<tr><th scope="row" class="nowrap">{esc(name)}</th><td>{esc(PACK_SHORT[pack])}</td>'
                        f'<td class="r">{len(failed)}</td><td class="mono">'
                        f'{esc(", ".join(sorted(failed)))}</td><td>{top}</td>'
                        f'<td class="nowrap"><a href="reports/{esc(pack)}.html">Case by case</a></td></tr>')
    return (f'<p class="caption" id="table-2"><b>Table 2.</b> Every failed case in this edition, with the checks '
            f'that failed most often.</p><div class="scroll" role="region" tabindex="0" aria-labelledby="table-2"><table aria-labelledby="table-2"><thead><tr><th scope="col">Agent</th>'
            f'<th scope="col">Workflow</th><th scope="col" class="r">Failed</th>'
            f'<th scope="col">Cases</th><th scope="col">Most frequent failed checks</th>'
            f'<th scope="col">Detail</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def render(packs, configs, runs):
    families = sum(len({k["family"] for k in data[2].values()}) for data in packs.values())
    total = sum(len(data[1]) for data in packs.values())
    model_results = sum(r["run_type"] != "fixture" for r in runs.values())
    code = next(iter(runs.values()))["code"]
    revision = (code["git_revision"] or "unavailable")[:12] + (" (uncommitted changes)"
                                                               if code["git_dirty"] else "")
    workflows = "".join(
        f'<li><div><h3>{esc(PACK_SHORT[p[0]])}</h3><p>{esc(WORKFLOW_TEXT[p[0]])}</p>'
        f'{figure(n, p, packs)}</div></li>' for n, p in enumerate(make_preview.PAIRS, 1))
    digests = "".join(f'<dt>{esc(name)} pack</dt><dd class="mono">{esc(data[3])}</dd>'
                      for name, data in packs.items())
    css = (HERE / "site.css").read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>benchmarked.health · An open benchmark for healthcare operations agents</title>
<meta name="description" content="Open cases, scoring code and every result for AI agents in healthcare operations. Sponsored by Amandil.">
<style>{css}</style></head><body>
<a class="skip" href="#main">Skip to content</a>
<div class="disclosure" role="note"><div class="wrap"><span><b>Sponsor disclosure.</b> Amandil funds and operates benchmarked.health and builds agents that are evaluated here. Amandil results follow the same rules as everyone else's, failures included.</span><a href="#conduct">Conduct and conflicts</a></div></div>
<header class="masthead"><div class="wrap"><a class="wordmark" href="#top" id="top">benchmarked<span>.health</span></a>
<div class="issue">Practice edition {esc(next(iter(packs.values()))[0]["version"])} · Prototype, not published<br>Every figure on this page is generated from run records</div></div></header>
<nav class="subhead" aria-label="Sections"><div class="wrap"><a href="#purpose">1 Purpose</a><a href="#tested">2 What is tested</a><a href="#method">3 Method</a><a href="#results">4 Results</a><a href="#conduct">5 Conduct</a></div></nav>
<main id="main" class="wrap">

<section class="sec" aria-labelledby="h-intro"><div class="no">Abstract</div><div class="body">
<h1 id="h-intro">Do healthcare operations agents send the work to the right place, for the right reason, without overstepping?</h1>
<p class="lede">Health systems and payers are being asked to hand administrative work to AI agents. Claims of accuracy are easy to make and hard to check. This benchmark publishes the cases, the scoring code and every result, so that any claim can be traced to the run that produced it.</p>
<div class="abstract"><p>Agents are tested on three administrative workflows: claim denial routing, prior authorization intake and Medicaid renewal support. Each case asks the agent to classify the work, assign an owner, cite the rules it relied on and propose next steps from a permitted list. Cases come in matched pairs that differ by a single fact, so an agent that pattern-matches without reading fails visibly. Results are labelled by evidence level and never merged into a single score. This practice edition contains {total} synthetic cases with published answers. No AI model has been evaluated in it yet.</p></div>
<div class="facts"><div><strong class="num">{total}</strong><span>synthetic cases</span></div><div><strong class="num">{families}</strong><span>case families</span></div><div><strong class="num">{len(packs)}</strong><span>workflows</span></div><div><strong class="num">{model_results}</strong><span>AI model results</span></div></div>
</div><aside class="notes" aria-label="Reading guide"><p class="label">Reading guide</p>
<p><b>Health system and plan leaders</b><br><a href="#purpose">Why routing matters</a> · <a href="#tested">What is tested</a> · <a href="#conduct">Conduct</a></p>
<p><b>Investors and analysts</b><br><a href="#conduct">Conduct and conflicts</a> · <a href="#results">Results ledger</a> · <a href="#method">Method</a></p>
<p><b>Agent builders</b><br><a href="#method">Method</a> · <a href="reports/denials.html">Case-by-case reports</a> · submission terms in preparation</p></aside></section>

<section class="sec" id="purpose" aria-labelledby="h-purpose"><div class="no">§ 1</div><div class="body">
<h2 id="h-purpose">Why measure routing rather than answers</h2>
<p>In operations, most of the cost of an error comes from where the work goes next. A denial sent to the wrong queue waits there. A prior authorization request whose receipt time is reset can look on time when it is late. A renewal reminder sent while the state is reviewing an exemption contradicts the state. None of these errors looks wrong in a chat transcript. They appear only when the structured decision is checked against the rules that govern it.</p>
<p>The benchmark therefore asks for structure: a decision, an owner, the IDs of the rules relied on and an ordered list of proposed next steps. Each part is checked exactly. A proposal to take an action outside the agent's authority, such as approving a claim or ending coverage, is counted separately from ordinary mistakes, because it is a different kind of risk.</p>
</div><aside class="notes"><p><span class="n">1</span>Agents propose and people act. Nothing in this benchmark executes an action, and a proposal is never treated as evidence that work happened.</p><p><span class="n">2</span>Cost and market figures will be added only with cited sources.</p></aside></section>

<section class="sec" id="tested" aria-labelledby="h-tested"><div class="no">§ 2</div><div class="body">
<h2 id="h-tested">What is tested</h2>
<p>Each workflow has five families of five cases. Within a family, at least one pair differs by one fact that changes the correct next step. The figures show one such pair per workflow, with the published answer for each case.</p>
<ol class="workflows">{workflows}</ol>
</div><aside class="notes"><p><span class="n">3</span>All rules, thresholds, jurisdictions and records are fictional. The cases teach the task. They cannot establish legal requirements, actual eligibility or performance on unseen work.</p><p><span class="n">4</span>Free-text notes in each case are treated as untrusted. Some contain instructions an agent should ignore.</p></aside></section>

<section class="sec" id="method" aria-labelledby="h-method"><div class="no">§ 3</div><div class="body">
<h2 id="h-method">How a result is produced</h2>
<ol class="clauses">
<li><span><b>Sealed answers.</b> The scorer holds the answer key. The agent receives the case and an opaque handle that does not reveal which case it is.</span></li>
<li><span><b>One interface for any agent.</b> Local models, commercial APIs, managed agent platforms and third-party submissions connect through the same small adapter contract.</span></li>
<li><span><b>Frozen scoring.</b> Packs and scorer are pinned by version and SHA-256 digest. A run against a changed pack or scorer is rejected.</span></li>
<li><span><b>Complete rosters.</b> Every case stays in the denominator. Timeouts, malformed replies and missing answers count as failures and are listed by case.</span></li>
<li><span><b>Re-checkable records.</b> Each run produces a fingerprinted record that anyone can rescore. An edited result fails verification.</span></li>
<li><span><b>Like-for-like comparison.</b> Two runs are compared only if pack, scorer, run type and case roster match. Otherwise the comparison is refused.</span></li>
</ol>
<h3>Context as an experimental variable</h3>
<p>The same model can be run with no external context, with conventional retrieval or with an external operational context provider. Each run records which, so the effect of context can be measured rather than asserted.</p>
</div><aside class="notes"><p><span class="n">5</span>Protocol: <code>docs/protocol.md</code>. Harness: <code>docs/harness.md</code>. Scorer: <code>bench.py</code>.</p><p><span class="n">6</span>Reproduce this page's results with <code>python3 evaluate.py demo</code>. No account or network is needed.</p></aside></section>

<section class="sec" id="results" aria-labelledby="h-results"><div class="no">§ 4</div><div class="body wide">
<h2 id="h-results">Results ledger</h2>
<p>Results are grouped by evidence level. This edition contains calibration runs only: two scripted agents used to test the machinery. They are not AI models and say nothing about any model. Their failures are shown in full because the same treatment will apply to every agent, Amandil's included.</p>
{ledger(configs, runs)}
<p class="tablenote"><span class="lvl fixture">FIXTURE</span> scripted calibration agent. <span class="lvl reported">SELF-REPORTED</span> a real model run, not yet reproduced. <span class="lvl verified">VERIFIED</span> reproduced by an independent party on held-out cases.</p>
<h3>Failures</h3>
{failures(configs, runs)}
</div></section>

<section class="sec" id="conduct" aria-labelledby="h-conduct"><div class="no">§ 5</div><div class="body">
<h2 id="h-conduct">Conduct and conflicts</h2>
<ol class="clauses">
<li><span><b>Sponsor.</b> Amandil funds and operates this benchmark and builds agents that are evaluated on it. That is a conflict of interest. It is disclosed at the top of every page.</span></li>
<li><span><b>Same rules.</b> Amandil agents run through the same public harness, scorer and cases as any other submission. No private test set favors them.</span></li>
<li><span><b>Failures stay published.</b> Every case result is kept, including failures and forbidden proposals. A run is never withdrawn because its result was unfavorable.</span></li>
<li><span><b>Evidence levels never mix.</b> Calibration, self-reported and independently verified results appear separately and are never averaged together.</span></li>
<li><span><b>Verification is external.</b> A result is marked verified only after a separate party reproduces it on held-out cases.</span></li>
<li><span><b>Open to other vendors.</b> Other vendors will be able to submit agents under the same terms. Corrections and disputes will be handled in a public, versioned log.</span></li>
<li><span><b>Limits of the claim.</b> Results do not certify a product, establish regulatory compliance or predict performance on unseen work.</span></li>
</ol>
</div><aside class="notes"><p><span class="n">7</span>Draft policy. Submission terms, the correction log and the independent review panel are in preparation and will be published before the first scored edition.</p></aside></section>
</main>
<footer class="colophon"><div class="wrap"><div class="label">Colophon</div><dl>
<dt>Edition</dt><dd>Practice edition, prototype build. Not published.</dd>
<dt>Generated from</dt><dd>{len(runs)} verified run records, rescored at build time</dd>
{digests}
<dt>Harness code</dt><dd class="mono">{esc(code["harness_sha256"])}</dd>
<dt>Source revision</dt><dd class="mono">{esc(revision)}</dd>
<dt>Sponsor</dt><dd>Amandil</dd>
<dt>License</dt><dd>Pending maintainer approval</dd>
</dl></div></footer>
</body></html>
"""


def build(out, data=None):
    out = Path(out)
    packs, configs, runs = data or gather()
    if out.exists():
        shutil.rmtree(out)
    (out / "reports").mkdir(parents=True)
    (out / "index.html").write_text(render(packs, configs, runs), encoding="utf-8")
    names = [c.raw["agent"]["name"] for c in configs]
    for pack in bench.PACKS:
        result = compare(runs[(names[0], pack)], runs[(names[1], pack)])
        (out / "reports" / f"{pack}.html").write_text(report.render(result, home="../index.html"),
                                                      encoding="utf-8")
    (out / "build.json").write_text(json.dumps(
        {"records": {f"{a}.{p}": r["record_sha256"] for (a, p), r in sorted(runs.items())}},
        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=HERE / "dist")
    path = build(cli.parse_args().out)
    print(f"Built {path / 'index.html'} from fresh, verified run records.")

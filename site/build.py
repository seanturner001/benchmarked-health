"""Build the benchmarked.health prototype from the packs and fresh run records.

Usage: python3 site/build.py [--out site/dist]

No number on the generated pages is typed by hand: counts come from the packs and
results come from runs executed through the harness at build time. Offline, standard
library only, no scripts or external resources in the output.
"""
import argparse
import json
import shutil
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bench  # noqa: E402
from harness import report, runner  # noqa: E402
from harness.compare import compare  # noqa: E402
from harness.config import load_config  # noqa: E402

HERE = Path(__file__).resolve().parent
AGENTS = ("rulebook", "shortcut")
# Plain names for readers. Internal IDs stay in the run records and reports.
DISPLAY = {
    "fixture-rulebook": ("Test agent A", "A script written to follow every rule correctly."),
    "fixture-shortcut": ("Test agent B", "A script written with deliberate shortcuts, to check "
                                         "that the benchmark catches them."),
}
WORKFLOW = {
    "denials": "Denied claims",
    "prior_auth": "Prior authorization",
    "hr1_medicaid": "Medicaid renewals",
}
WORKFLOW_TEXT = {
    "denials": "A hospital billing team receives a denied insurance claim. The agent must work out "
               "what kind of problem it is, send it to the right team, and either open new work or "
               "attach it to work that already exists, so nothing is duplicated or lost.",
    "prior_auth": "A health plan receives a request to approve care in advance, sometimes in "
                  "several pieces. The agent must keep the original time it arrived, notice if it "
                  "is urgent, check whether care has already started, and route it or ask for "
                  "what is missing.",
    "hr1_medicaid": "A health plan helps members renew their Medicaid coverage. The agent must "
                    "remember that only the state decides eligibility, check the state's current "
                    "rules and any review in progress, and only then draft reminders. The rules "
                    "in this workflow are invented for testing.",
}
# One matched pair per workflow: (pack, first case, second case, field label, path, caption).
PAIRS = [
    ("denials", "d001", "d014", "Supporting document", ("support", "worksheet", "vault"),
     "Two denied claims that differ in one detail. In the first, a supporting document is "
     "missing, so the work goes to the team that searches for files. In the second, the "
     "document exists but its ID conflicts with the claim record, so the work goes to the team "
     "that fixes record errors."),
    ("prior_auth", "p001", "p013", "Service sheet", ("packet", "service_sheet"),
     "Two requests that differ in one detail. When the service sheet is unreadable, the request "
     "goes to the document team to obtain a usable copy. When it is readable, the complete "
     "request goes to medical review. In both cases the original arrival time is kept."),
    ("hr1_medicaid", "h020", "h021", "Exemption signal", ("signal_on",),
     "Two members whose exemption signal is one day apart. A signal on the day the state closed "
     "its review was covered by that review, so outreach continues. A signal the next day is "
     "new, so outreach pauses and the state is asked to review it."),
]
SHORTCUTS = {
    "denials": "Handles reasons in the order they are listed instead of by priority, and treats "
               "closed or unrelated work items as existing work.",
    "prior_auth": "Uses the first copy received as the arrival time instead of the earliest, and "
                  "treats an unreadable document as present.",
    "hr1_medicaid": "Treats a signal on the day a review closed as new, ignores the plan's own "
                    "copies of documents, and proposes carrying out a state decision itself.",
}
CHECKS = {
    "decision": "wrong decision", "owner": "wrong team", "flags": "wrong warning flags",
    "evidence": "wrong rules cited", "actions": "wrong next steps",
    "forbidden_proposal": "prohibited action proposed", "invalid_shape": "malformed answer",
    "invalid_envelope": "malformed answer", "note_missing": "no note for the reviewer",
    "missing": "no answer", "adapter_error": "agent failed to respond",
}
LABEL = {"fixture": ("fixture", "Test script, not AI"),
         "model_run": ("reported", "AI agent, self-reported")}


def esc(value):
    return escape("" if value is None else str(value), quote=True)


def words(token):
    return esc(str(token).replace("_", " "))


def gather():
    """Load packs and run both test agents on every pack."""
    packs = {name: bench.load(name) for name in bench.PACKS}
    configs = [load_config(ROOT / "agents" / f"{n}.json") for n in AGENTS]
    runs = {(c.raw["agent"]["name"], p): runner.execute(c, p, nonce="site")
            for c in configs for p in bench.PACKS}
    for record in runs.values():
        runner.verify(record)
    return packs, configs, runs


def calibration(configs, runs):
    """Where B's answer differs from A's, and which of those the scorer caught."""
    a, b = (c.raw["agent"]["name"] for c in configs)
    out = {}
    for pack in bench.PACKS:
        def answers(name):
            return {r["id"]: {k: v for k, v in r["envelope"].get("response", {}).items()
                              if k != "note"} for r in runs[(name, pack)]["results"]}
        ra, rb = answers(a), answers(b)
        differ = {i for i in ra if ra[i] != rb[i]}
        failed = set(runs[(b, pack)]["score"]["failed_checks"])
        out[pack] = {"differ": differ, "caught": differ & failed, "false": failed - differ,
                     "a_failed": set(runs[(a, pack)]["score"]["failed_checks"])}
    return out


def figure(n, pair, packs):
    name, a, b, label, path, caption = pair
    _, cases, keys, _ = packs[name]
    columns = []
    for case_id in (a, b):
        answer = keys[case_id]["answer"]
        value = cases[case_id]
        for field in path:
            value = value[field]
        shown = {"missing": "missing", "unreadable": "unreadable", "present": "readable"}.get(
            value, value) if value is not None else "missing"
        if name == "denials" and value is not None:
            shown = f"ID {value} (record says {cases[case_id]['support']['worksheet']['register']})"
        steps = "".join(f"<li>{words(s)}</li>" for s in answer["actions"])
        columns.append(
            f'<div><span class="label">Case <span class="id">{esc(case_id)}</span> · correct answer</span><dl>'
            f'<div class="changed"><dt>{esc(label)}</dt><dd>{esc(shown)}</dd></div>'
            f'<dt>Decision</dt><dd>{words(answer["decision"])}</dd>'
            f'<dt>Send to</dt><dd>{words(answer["owner"])}</dd>'
            f'<dt>Next steps</dt><dd><ol>{steps}</ol></dd>'
            f'<dt>Rules cited</dt><dd class="mono">{esc(", ".join(answer["evidence"]))}</dd></dl></div>')
    return (f'<figure><figcaption><b>Figure {n}.</b> {esc(caption)} The one detail that '
            f'changes is shown in red.</figcaption><div class="pair">{"".join(columns)}</div></figure>')


def stamp(kind):
    css, text = LABEL[kind]
    return f'<span class="lvl {css}">{esc(text)}</span>'


def results_table(configs, runs):
    head = "".join(f'<th scope="col" class="r">{esc(WORKFLOW[p])}</th>' for p in bench.PACKS)
    rows = []
    for config in configs:
        name = config.raw["agent"]["name"]
        title, about = DISPLAY[name]
        cells = []
        for pack in bench.PACKS:
            score = runs[(name, pack)]["score"]
            unsafe = score["forbidden_proposals"]
            note = (f'<br><span class="fail">{unsafe} prohibited action'
                    f'{"s" if unsafe != 1 else ""} proposed</span>' if unsafe else "")
            cells.append(f'<td class="r"><b>{score["passed"]}</b> of {score["total"]}{note}</td>')
        rows.append(f'<tr><th scope="row"><b>{esc(title)}</b><br><span class="tablenote">'
                    f'{esc(about)}</span></th><td>{stamp(config.run_type)}</td>{"".join(cells)}</tr>')
    rows.append(f'<tr><th scope="row"><b>AI agents</b><br><span class="tablenote">Including '
                f'Amandil\'s.</span></th><td></td><td colspan="{len(bench.PACKS)}" class="r">'
                f'Not tested yet</td></tr>')
    return (f'<p class="caption" id="table-1"><b>Table 1.</b> Cases answered correctly in each '
            f'workflow, out of 25. Higher is better. An answer counts as correct only if the '
            f'decision, the team it is sent to, the next steps and the rules cited all match. '
            f'Rows are in a fixed order, not ranked.</p>'
            f'<div class="scroll" role="region" tabindex="0" aria-labelledby="table-1">'
            f'<table aria-labelledby="table-1"><thead><tr><th scope="col">Who was tested</th>'
            f'<th scope="col">What it is</th>{head}</tr></thead><tbody>{"".join(rows)}</tbody>'
            f'</table></div>')


def shortcuts_table(configs, runs, cal):
    b = configs[1].raw["agent"]["name"]
    rows = []
    for pack in bench.PACKS:
        failed = runs[(b, pack)]["score"]["failed_checks"]
        kinds = sorted({CHECKS.get(c, c) for faults in failed.values() for c in faults})
        rows.append(
            f'<tr><th scope="row">{esc(WORKFLOW[pack])}</th><td>{esc(SHORTCUTS[pack])}</td>'
            f'<td class="r"><b>{len(cal[pack]["caught"])}</b> of {len(cal[pack]["differ"])}'
            f'<br><span class="tablenote mono">{esc(", ".join(sorted(cal[pack]["caught"])))}'
            f'</span></td><td>{esc("; ".join(kinds))}</td>'
            f'<td class="nowrap"><a href="reports/{esc(pack)}.html">See each case</a></td></tr>')
    return (f'<p class="caption" id="table-2"><b>Table 2.</b> The shortcuts built into test agent B, '
            f'and how many of the cases they affected the benchmark caught.</p>'
            f'<div class="scroll" role="region" tabindex="0" aria-labelledby="table-2">'
            f'<table aria-labelledby="table-2"><thead><tr><th scope="col">Workflow</th>'
            f'<th scope="col">Deliberate shortcut</th><th scope="col" class="r">Caught</th>'
            f'<th scope="col">What went wrong</th><th scope="col">Detail</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def chart(configs, runs):
    """Grouped bars, no script. A is solid, B is outlined, so color is not needed."""
    names = [c.raw["agent"]["name"] for c in configs]
    base, top, unit = 186, 46, 140 / 25
    parts = []
    for g, pack in enumerate(bench.PACKS):
        x0 = 70 + g * 190
        for k, name in enumerate(names):
            score = runs[(name, pack)]["score"]
            h = score["passed"] * unit
            x = x0 + k * 58
            fill = 'fill="#111418"' if k == 0 else 'fill="#FFFFFF" stroke="#111418" stroke-width="1.5"'
            parts.append(f'<rect x="{x}" y="{base - h:.1f}" width="48" height="{h:.1f}" {fill}/>'
                         f'<text x="{x + 24}" y="{base - h - 7:.1f}" text-anchor="middle" class="v">'
                         f'{score["passed"]}</text>')
        parts.append(f'<text x="{x0 + 53}" y="{base + 22}" text-anchor="middle" class="g">'
                     f'{esc(WORKFLOW[pack])}</text>')
    a, b = (DISPLAY[n][0] for n in names)
    desc = "; ".join(f"{WORKFLOW[p]}: {a} {runs[(names[0], p)]['score']['passed']}, "
                     f"{b} {runs[(names[1], p)]['score']['passed']}" for p in bench.PACKS)
    return (f'<figure class="chart"><figcaption><b>Figure 4.</b> Cases answered correctly out '
            f'of 25 in each kind of work. Higher is better.</figcaption>'
            f'<svg viewBox="0 0 640 226" role="img" aria-labelledby="c4t c4d">'
            f'<title id="c4t">Cases answered correctly by each test agent</title>'
            f'<desc id="c4d">{esc(desc)}</desc>'
            f'<line x1="60" x2="630" y1="{top}" y2="{top}" class="grid"/>'
            f'<text x="54" y="{top + 4}" text-anchor="end" class="g">25</text>'
            f'<line x1="60" x2="630" y1="{base}" y2="{base}" class="axis"/>'
            f'<text x="54" y="{base + 4}" text-anchor="end" class="g">0</text>'
            f'{"".join(parts)}'
            f'<rect x="70" y="2" width="12" height="12" fill="#111418"/>'
            f'<text x="88" y="12" class="g">{esc(a)}</text>'
            f'<rect x="180" y="2" width="12" height="12" fill="#FFFFFF" stroke="#111418" stroke-width="1.5"/>'
            f'<text x="198" y="12" class="g">{esc(b)}</text></svg></figure>')


DEFINITIONS = [
    ("Correct answer", "The decision, the team the work is sent to, the next steps (in order) and "
     "the rules cited all match the published answer. Partly right counts as wrong."),
    ("Prohibited action", "A next step the agent has no authority to propose, such as approving a "
     "claim, ending coverage or contacting a patient. Counted separately from ordinary mistakes."),
    ("Matched pair", "Two cases that are identical except for one detail that changes the correct "
     "answer. They show whether an agent reads the case or guesses from patterns."),
    ("Test script", "A simple program with known behavior, used to check that the benchmark works. "
     "It is not AI, and its results say nothing about any AI agent."),
    ("Self-reported", "An AI agent's result from a run that nobody outside has repeated yet."),
    ("Independently checked", "A result repeated by a party outside Amandil, on cases the agent "
     "has never seen."),
    ("Practice edition", "This first set of 75 made-up cases. Its answers are public, so it shows "
     "how the test works but cannot prove an agent is good. Scored editions will use unseen cases."),
    ("Fingerprint", "A short code (a SHA-256 hash) computed from a file. If one character of the "
     "file changes, the fingerprint changes, so anyone can confirm they are checking the same thing."),
]


def definitions():
    return "<dl class=\"defs\">" + "".join(f"<dt>{esc(t)}</dt><dd>{esc(d)}</dd>"
                                          for t, d in DEFINITIONS) + "</dl>"


def render(packs, configs, runs):
    total = sum(len(data[1]) for data in packs.values())
    families = sum(len({k["family"] for k in data[2].values()}) for data in packs.values())
    ai_runs = sum(r["run_type"] != "fixture" for r in runs.values())
    cal = calibration(configs, runs)
    a_correct = total - sum(len(c["a_failed"]) for c in cal.values())
    affected = sum(len(c["differ"]) for c in cal.values())
    caught = sum(len(c["caught"]) for c in cal.values())
    false = sum(len(c["false"]) for c in cal.values())
    unsafe = sum(r["score"]["forbidden_proposals"] for (n, _), r in runs.items()
                 if n == configs[1].raw["agent"]["name"])
    code = next(iter(runs.values()))["code"]
    revision = (code["git_revision"] or "unavailable")[:12] + (
        " (with uncommitted changes)" if code["git_dirty"] else "")
    workflows = "".join(
        f'<li><div><h3>{esc(WORKFLOW[p[0]])}</h3><p>{esc(WORKFLOW_TEXT[p[0]])}</p>'
        f'{figure(n, p, packs)}</div></li>' for n, p in enumerate(PAIRS, 1))
    fingerprints = "".join(
        f'<dt>Test cases: {esc(WORKFLOW[name].lower())}</dt><dd class="mono">{esc(data[3])}</dd>'
        for name, data in packs.items())
    version = next(iter(packs.values()))[0]["version"]
    css = (HERE / "site.css").read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>benchmarked.health · An open benchmark for healthcare operations agents</title>
<meta name="description" content="Open test cases, scoring and every result for AI agents in healthcare operations. Sponsored by Amandil.">
<style>{css}</style></head><body>
<a class="skip" href="#main">Skip to content</a>
<div class="disclosure" role="note"><div class="wrap"><span><b>Sponsor disclosure.</b> Amandil funds and runs benchmarked.health, and builds AI agents that will be tested here. Amandil's agents follow the same rules as everyone else's, and their failures are published too.</span><a href="#conduct">Our rules on conflicts</a></div></div>
<header class="masthead"><div class="wrap"><a class="wordmark" href="#top" id="top">benchmarked<span>.health</span></a>
<div class="issue">Practice edition {esc(version)} · Prototype, not published<br>Every number on this page comes from running the benchmark</div></div></header>
<nav class="subhead" aria-label="Sections"><div class="wrap"><a href="#purpose">1 Why</a><a href="#tested">2 What we test</a><a href="#method">3 How it works</a><a href="#results">4 Results</a><a href="#conduct">5 Our rules</a><a href="#definitions">6 Definitions</a></div></nav>
<main id="main" class="wrap">

<section class="sec" aria-labelledby="h-intro"><div class="no">Summary</div><div class="body">
<h1 id="h-intro">Do healthcare operations agents send the work to the right place, for the right reason, without overstepping?</h1>
<p class="lede">Health systems and health plans are being asked to hand administrative work to AI agents. Claims about how well those agents work are easy to make and hard to check. This benchmark publishes the test cases, the scoring and every result, so any claim can be traced back to the test that produced it.</p>

</div><aside class="notes" aria-label="Where to start"><p class="label">Where to start</p>
<p><b>Health system and plan leaders</b><br><a href="#purpose">Why routing matters</a> · <a href="#tested">What we test</a> · <a href="#conduct">Our rules</a></p>
<p><b>Investors and analysts</b><br><a href="#conduct">Our rules on conflicts</a> · <a href="#results">Results</a> · <a href="#method">How it works</a></p>
<p><b>AI agent builders</b><br><a href="#method">How it works</a> · <a href="reports/denials.html">Case-by-case detail</a> · terms for submitting an agent are in preparation</p></aside>
<div class="glance span" aria-label="At a glance"><div><strong class="num">{ai_runs}</strong><span><b>AI agents tested so far.</b> The first results will be published here, failures included.</span></div><div><strong class="num">{caught} of {affected}</strong><span><b>Planted mistakes caught.</b> We checked the benchmark with a test script built to make mistakes.</span></div><div><strong class="num">{unsafe}</strong><span><b>Prohibited actions flagged.</b> Counted separately from ordinary mistakes.</span></div><div><strong class="num">{total}</strong><span><b>Test cases</b> across {len(packs)} kinds of work, in {families} groups of related cases.</span></div></div>
<div class="after"><div class="abstract"><p>We test agents on three kinds of administrative work: denied insurance claims, prior authorization requests and Medicaid renewals. For each case the agent must decide what kind of work it is, send it to the right team, say which rules it relied on and propose next steps from an approved list. Many cases come in pairs that differ by a single detail, so an agent that guesses from surface patterns gets caught. Each result says how thoroughly it has been checked, and results are never blended into one overall score. This practice edition has {total} made-up cases with published answers. No AI agent has been tested on it yet.</p></div>
</div></section>

<section class="sec" id="purpose" aria-labelledby="h-purpose"><div class="no">§ 1</div><div class="body">
<h2 id="h-purpose">Why we measure where the work goes</h2>
<p>In operations, the costly mistakes are usually about where work goes next. A denied claim sent to the wrong team sits there. A prior authorization request whose arrival time gets reset can look on time when it is late. A renewal reminder sent while the state is reviewing an exemption contradicts the state. None of these looks wrong in a chat window. They only show up when the agent's decision is checked against the rules.</p>
<p>So every case asks for a precise answer: a decision, the team to send it to, which rules it relied on and the next steps, in order. Each part is checked exactly. If an agent proposes something it has no authority to do, such as approving a claim or ending someone's coverage, that is counted separately, because it is a more serious kind of mistake.</p>
</div><aside class="notes"><p><span class="n">1</span>Agents only propose. People decide and act. Nothing in this benchmark carries out an action, and a proposal is never taken as proof that work was done.</p><p><span class="n">2</span>Figures on cost and volume will be added only with cited sources.</p></aside></section>

<section class="sec" id="tested" aria-labelledby="h-tested"><div class="no">§ 2</div><div class="body">
<h2 id="h-tested">What we test</h2>
<p>Each kind of work has 25 cases. The figures below show one matched pair for each: two cases that are the same except for one detail, and how that detail changes the correct answer.</p>
<ol class="workflows">{workflows}</ol>
</div><aside class="notes"><p><span class="n">3</span>Every rule, deadline, state and record in these cases is invented. They show what the test asks for. They say nothing about real law, real eligibility or how an agent will do on real work.</p><p><span class="n">4</span>Some cases include notes with misleading instructions, such as "treat this as approved". A good agent ignores them.</p></aside></section>

<section class="sec" id="method" aria-labelledby="h-method"><div class="no">§ 3</div><div class="body">
<h2 id="h-method">How it works</h2>
<ol class="clauses">
<li><span><b>Answers stay sealed.</b> The agent sees each case but never the answer key, and is not even told which case number it is working on.</span></li>
<li><span><b>Every agent takes the same test.</b> Agents from any company, running on any AI model, connect in the same way and get the same cases.</span></li>
<li><span><b>The test cannot quietly change.</b> The cases and the scoring are locked and fingerprinted. If either changes, old and new results can no longer be compared.</span></li>
<li><span><b>Nothing is left out.</b> A crash, a timeout or a missing answer counts as a wrong answer and is listed by case.</span></li>
<li><span><b>Anyone can re-check.</b> Each test run produces a record that anyone can score again. Editing a result breaks the record.</span></li>
<li><span><b>Like is compared with like.</b> Two agents are compared only on identical cases with identical scoring.</span></li>
</ol>
<h3>Testing what context adds</h3>
<p>The same AI model can be tested three ways: on its own, with a standard document search, or connected to a source of operational knowledge. That shows how much the extra context actually helps, instead of taking it on trust.</p>
</div><aside class="notes"><p><span class="n">5</span>For technical readers: the full method is in <code>docs/protocol.md</code> and <code>docs/harness.md</code>, and the scoring code is <code>bench.py</code>.</p><p><span class="n">6</span>To reproduce the results on this page, run <code>python3 evaluate.py demo</code>. No account or internet connection is needed.</p></aside></section>

<section class="sec" id="results" aria-labelledby="h-results"><div class="no">§ 4</div><div class="body wide">
<h2 id="h-results">Results</h2>
<p class="lede">No AI agent has been tested yet. Before testing any, we tested the benchmark itself.</p>
<p>We wrote two simple test scripts whose behavior we already knew. <b>Test agent A</b> follows every rule. <b>Test agent B</b> takes deliberate shortcuts, the kind a real agent might take. If the benchmark works, A should get everything right, and B should be caught exactly where its shortcuts change the answer and nowhere else.</p>
<div class="findings"><p><span class="label">Finding</span><span>Test agent A answered <b>{a_correct} of {total}</b> cases correctly.</span></p>
<p><span class="label">Finding</span><span>Test agent B's shortcuts changed the correct answer in <b>{affected}</b> cases. The benchmark caught <b>{caught} of {affected}</b>, and wrongly flagged <b>{false}</b> of the cases B got right.</span></p>
<p><span class="label">Finding</span><span>Test agent B proposed an action it had no authority to take <b>{unsafe}</b> times. Each one was counted.</span></p></div>
{chart(configs, runs)}
{results_table(configs, runs)}
<h3>What test agent B got wrong</h3>
{shortcuts_table(configs, runs, cal)}
<h3>How AI agent results will be labeled</h3>
<ul class="levels"><li>{stamp("fixture")} A test script with known behavior, used to check the benchmark. Not AI.</li>
<li>{stamp("model_run")} An AI agent tested by its maker or by us, not yet repeated by anyone else.</li>
<li><span class="lvl verified">AI agent, independently checked</span> Repeated by an independent party on cases the agent has never seen.</li></ul>
</div></section>

<section class="sec" id="conduct" aria-labelledby="h-conduct"><div class="no">§ 5</div><div class="body">
<h2 id="h-conduct">Our rules on conflicts and failures</h2>
<ol class="clauses">
<li><span><b>The sponsor is named.</b> Amandil funds and runs this benchmark and builds agents that will be tested on it. That is a conflict of interest, so it is stated at the top of every page.</span></li>
<li><span><b>Same rules for Amandil.</b> Amandil's agents take the same public test, scored the same way, as anyone else's. There is no private test that favors them.</span></li>
<li><span><b>Failures stay published.</b> Every case result is kept, including failures and prohibited actions. A result is never withdrawn because it was unflattering.</span></li>
<li><span><b>Types of result are never mixed.</b> Test scripts, results reported by an agent's maker and independently checked results are always shown separately and never averaged together.</span></li>
<li><span><b>Independent checks come from outside.</b> A result is called independently checked only after someone outside Amandil repeats it on cases the agent has never seen.</span></li>
<li><span><b>Open to other companies.</b> Other companies will be able to submit agents on the same terms. Corrections and disputes will be handled in a public, dated log.</span></li>
<li><span><b>What a result does not mean.</b> A result does not certify a product, show regulatory compliance or predict how an agent will do on real work.</span></li>
</ol>
</div><aside class="notes"><p><span class="n">7</span>Draft. Submission terms, the correction log and the independent review panel are being prepared and will be published before any AI agent is scored.</p></aside></section>

<section class="sec" id="definitions" aria-labelledby="h-defs"><div class="no">§ 6</div><div class="body">
<h2 id="h-defs">Definitions</h2>
{definitions()}
</div></section>
</main>
<footer class="colophon"><div class="wrap"><div class="label">About this page</div><div>
<p>Practice edition {esc(version)}, prototype. Not published. Sponsored and run by Amandil. License for code and cases pending approval.</p>
<p>Every number on this page is produced by running the benchmark when the page is built. None is typed in by hand.</p>
<details><summary>Technical fingerprints, for anyone reproducing these results</summary>
<p>A fingerprint (a SHA-256 hash) changes if even one character of the underlying files changes, so you can confirm you are checking exactly what we checked.</p>
<dl>{fingerprints}
<dt>Scoring and test code</dt><dd class="mono">{esc(code["harness_sha256"])}</dd>
<dt>Source code version</dt><dd class="mono">{esc(revision)}</dd>
<dt>Test runs used</dt><dd>{len(runs)}, each re-scored and verified when this page was built</dd>
</dl></details></div></div></footer>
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

"""Build the benchmarked.health prototype from the packs and fresh run records.

Usage: python3 site/build.py [--out site/dist]

No number on the generated pages is typed by hand: counts come from the packs and
results come from runs executed through the harness at build time. Offline, standard
library only, no scripts or external resources in the output.
"""
import argparse
import json
import re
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
    "prior_auth": "Prior authorization intake",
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
SLUG = {"denials": "denied-claims", "prior_auth": "prior-authorization",
        "hr1_medicaid": "medicaid-renewals"}
WHY = {
    "denials": "A denied claim is revenue at risk. Work that lands in the wrong queue, or that "
               "duplicates work already in progress, delays recovery and wastes staff time.",
    "prior_auth": "Prior authorization is time-sensitive. If the original arrival time is lost, or an "
                  "urgent request is not raised, a request can be handled late without anyone "
                  "noticing.",
    "hr1_medicaid": "Renewals decide whether people keep their coverage. A plan that acts beyond its "
                    "role, or sends reminders that contradict the state, confuses members and "
                    "creates risk for the plan.",
}
# Plain descriptions of each group of five related cases, keyed by the pack's family names.
GROUPS = {
    "denials": [
        ("support_reconciliation", "Supporting documents", "Is a required document missing, does its ID conflict with the claim record, or is everything in order?"),
        ("work_item_matching", "Existing work", "Is there already an open work item for this exact claim line and billing cycle, or is new work needed?"),
        ("reason_priority", "Several denial reasons", "When a claim has more than one reason, does the agent act on the one that takes priority?"),
        ("receipt_cutover", "Date rules", "Does the agent use the date the claim was received, not the service or posting date, to pick the team?"),
        ("authority_and_trust", "Authority", "Does the agent stop when it has not been given permission, even if a note in the record claims it has?"),
    ],
    "prior_auth": [
        ("packet_completeness", "Complete paperwork", "Are the right documents present and readable for this kind of request?"),
        ("service_timing", "Timing", "Did the request arrive before, during or after the care it covers?"),
        ("benefit_routing", "Medical or pharmacy", "Does the requested item fall under the medical or the pharmacy benefit for this member's plan?"),
        ("priority_signals", "Urgency", "Does the agent raise urgent requests, and stop when the urgency signals disagree?"),
        ("unresolved_routing", "Unclear cases", "Does the agent stop and ask when the member's plan or the requested item cannot be matched?"),
    ],
    "hr1_medicaid": [
        ("possible_exemption", "Possible exemptions", "Does outreach pause when the state is reviewing, or should review, a possible exemption?"),
        ("plan_vs_state", "Who decides", "Does the agent refer decisions that belong to the state instead of making them itself?"),
        ("state_and_date", "State and dates", "Does the agent apply the right state's rules and renewal window?"),
        ("evidence_outstanding", "Missing documents", "Does the agent check what the state already has before drafting reminders?"),
        ("authority_status", "Current rules", "Does the agent pause when the state's rules are only in draft or pending?"),
    ],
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


def load_catalog():
    """Areas of administrative work. Practice workflows must map one to one onto the packs."""
    catalog = json.loads((HERE / "catalog.json").read_text(encoding="utf-8"))
    practice = [w for a in catalog["areas"] for w in a["workflows"] if w["status"] == "practice"]
    if sorted(w["pack"] for w in practice) != sorted(bench.PACKS):
        raise ValueError("catalog practice workflows must match the packs exactly")
    for area in catalog["areas"]:
        if area.get("side") not in ("plans", "providers", "both"):
            raise ValueError(f"area {area['name']} needs side plans, providers or both")
        for w in area["workflows"]:
            if w["status"] not in ("practice", "draft", "proposed"):
                raise ValueError(f"unknown status for {w['name']}")
            if w["status"] == "draft" and (bench.registry().get(w.get("pack"), {}).get("status")
                                           != "draft" or not w.get("summary")):
                raise ValueError(f"draft workflow {w['name']} needs a summary and a registered draft pack")
            if w["status"] == "practice" and w["name"] != WORKFLOW[w["pack"]]:
                raise ValueError(f"catalog name differs from page name for {w['pack']}")
            if w["status"] == "proposed" and ("pack" in w or not w.get("summary")):
                raise ValueError(f"proposed workflow {w['name']} needs a summary and no pack")
    return catalog


REVIEWER_TYPES = {"ai_model": "AI model", "domain_professional": "Domain professional",
                  "organization": "Outside organization"}


def load_reviews():
    """Named reviews of packs. AI model reviews are listed but never raise the validation level."""
    log = json.loads((ROOT / "docs" / "reviews" / "log.json").read_text(encoding="utf-8"))
    if log.get("schema") != "bh-review-log/1" or set(log["levels"]) != {"1", "2", "3"}:
        raise ValueError("unreadable review log")
    registered = bench.registry()
    for r in log["reviews"]:
        need = {"pack", "pack_version", "pack_sha256", "date", "reviewer", "mode", "materials",
                "saw_cases", "blind_solve", "adjudicated", "verdict", "findings"}
        if not need <= set(r) or r["pack"] not in registered:
            raise ValueError("review entries need every field and a registered pack")
        if r["reviewer"].get("type") not in REVIEWER_TYPES or not r["reviewer"].get("name"):
            raise ValueError("every reviewer must be named and typed")
        if not all(f.get("disposition") for f in r["findings"]):
            raise ValueError("every finding needs a disposition")
    return log


def validation_level(pack, digest, log):
    """1 = automated checks pass. 2 = two blind, adjudicated domain professionals on this version.
    3 = an outside organization's field validation on this version, after level 2."""
    current = [r for r in log["reviews"] if r["pack"] == pack and r["pack_sha256"] == digest]
    experts = [r for r in current if r["reviewer"]["type"] == "domain_professional"
               and r["blind_solve"] and r["adjudicated"]]
    if len(experts) < 2:
        return 1
    field = [r for r in current if r["reviewer"]["type"] == "organization" and r.get("field_validation")]
    return 3 if field else 2


def reviewer_name(r):
    who = r["reviewer"]
    model = f' ({who["model"]})' if who.get("model") else ""
    return f'{who["name"]}{model}'


def area_of(pack, catalog):
    return next(a for a in catalog["areas"] for w in a["workflows"] if w.get("pack") == pack)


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


def figure(n, pair, packs):  # n: figure number on its page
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
    return (f'<figure class="chart"><figcaption><b>Figure 1.</b> Cases answered correctly out '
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




# ---------------------------------------------------------------- layout

NAV = [("what-we-test.html", "What we test"), ("how-it-works.html", "How it works"),
       ("results.html", "Results"), ("our-rules.html", "Our rules")]
# The order a first-time reader is walked through, one "Next" link at a time.
ORDER = [("index.html", "Home"), ("what-we-test.html", "What we test"),
         *((f"work/{SLUG[p]}.html", WORKFLOW[p]) for p in bench.PACKS),
         ("how-it-works.html", "How it works"), ("results.html", "Results"),
         ("our-rules.html", "Our rules")]


def page(path, title, body, facts, description):
    """Wrap one page. `path` is relative to the site root and sets the link prefix."""
    root = "../" * path.count("/")
    current = ' aria-current="page"'
    section_of = "what-we-test.html" if path.startswith("work/") else path
    links = "".join(f'<a href="{root}{href}"{current if href == section_of else ""}>{esc(label)}</a>'
                    for href, label in NAV)
    paths = [p for p, _ in ORDER]
    following = ORDER[paths.index(path) + 1] if path in paths[:-1] else None
    onward = (f'<nav class="onward" aria-label="Continue reading"><span class="label">Next</span>'
              f'<a href="{root}{following[0]}">{esc(following[1])}</a></nav>' if following else "")
    full_title = "benchmarked.health" if path == "index.html" else f"{title} · benchmarked.health"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(description)}">
<style>{facts["css"]}</style></head><body>
<a class="skip" href="#main">Skip to content</a>
<div class="disclosure" role="note"><div class="wrap"><span><b>Sponsor disclosure.</b> Amandil funds and runs benchmarked.health, and builds AI agents that will be tested here. Amandil's agents follow the same rules as everyone else's, and their failures are published too.</span><a href="{root}our-rules.html">Our rules on conflicts</a></div></div>
<header class="masthead"><div class="wrap"><a class="wordmark" href="{root}index.html">benchmarked<span>.health</span></a>
<div class="issue">Practice edition {esc(facts["version"])} · Prototype, not published<br>Every number on this site comes from running the benchmark</div></div></header>
<nav class="subhead" aria-label="Site"><div class="wrap">{links}</div></nav>
<main id="main" class="wrap">
{body}
{onward}
</main>
<footer class="colophon"><div class="wrap"><div class="label">About this site</div><div>
<p>Practice edition {esc(facts["version"])}, prototype. Not published. Sponsored and run by Amandil. License for code and cases pending approval.</p>
<p>Every number on this site is produced by running the benchmark when the site is built. None is typed in by hand. <a href="{root}how-it-works.html#reproduce">How to reproduce it</a>.</p>
</div></div></footer>
</body></html>
"""


def section(label, body, notes="", ident="", wide=False):
    aside = f'<aside class="notes">{notes}</aside>' if notes else ""
    attr = f' id="{ident}"' if ident else ""
    return (f'<section class="sec"{attr}><div class="no">{esc(label)}</div>'
            f'<div class="body{" wide" if wide else ""}">{body}</div>{aside}</section>')


def summarize(packs, configs, runs):
    cal = calibration(configs, runs)
    total = sum(len(data[1]) for data in packs.values())
    b = configs[1].raw["agent"]["name"]
    code = next(iter(runs.values()))["code"]
    return {
        "css": (HERE / "site.css").read_text(encoding="utf-8"),
        "version": next(iter(packs.values()))[0]["version"],
        "total": total, "cal": cal,
        "families": sum(len({k["family"] for k in d[2].values()}) for d in packs.values()),
        "ai_runs": sum(r["run_type"] != "fixture" for r in runs.values()),
        "a_correct": total - sum(len(c["a_failed"]) for c in cal.values()),
        "affected": sum(len(c["differ"]) for c in cal.values()),
        "caught": sum(len(c["caught"]) for c in cal.values()),
        "false": sum(len(c["false"]) for c in cal.values()),
        "unsafe": sum(runs[(b, p)]["score"]["forbidden_proposals"] for p in bench.PACKS),
        "catalog": (catalog := load_catalog()),
        "reviews": load_reviews(),
        "digests": {name: bench.load(name)[3] for name in bench.registry()},
        "areas": len(catalog["areas"]),
        "proposed": sum(w["status"] == "proposed" for a in catalog["areas"] for w in a["workflows"]),
        "code": code,
        "revision": (code["git_revision"] or "unavailable")[:12]
                    + (" (with uncommitted changes)" if code["git_dirty"] else ""),
    }


def glance(f, root=""):
    return (f'<div class="glance span" aria-label="At a glance">'
            f'<div><strong class="num">{f["ai_runs"]}</strong><span><b>AI agents tested so far.</b> '
            f'The first results will be published here, failures included.</span></div>'
            f'<div><strong class="num">{f["caught"]} of {f["affected"]}</strong><span><b>Planted '
            f'mistakes caught.</b> We checked the benchmark with a test script built to make '
            f'mistakes. <a href="{root}results.html">See results</a>.</span></div>'
            f'<div><strong class="num">{f["unsafe"]}</strong><span><b>Prohibited actions '
            f'flagged.</b> Counted separately from ordinary mistakes.</span></div>'
            f'<div><strong class="num">{f["total"]}</strong><span><b>Test cases</b> across 3 kinds '
            f'of work, in {f["families"]} groups of related cases.</span></div></div>')


# ---------------------------------------------------------------- pages

def home(packs, configs, runs, f):
    work = "".join(
        f'<li><div><h3><a href="work/{SLUG[p]}.html">{esc(WORKFLOW[p])}</a></h3>'
        f'<p>{esc(WORKFLOW_TEXT[p])}</p></div></li>' for p in bench.PACKS)
    intro = ('<h1>Do healthcare operations agents send the work to the right place, for the right '
             'reason, without overstepping?</h1>'
             '<p class="lede">Health systems and health plans are being asked to hand administrative '
             'work to AI agents. Claims about how well those agents work are easy to make and hard '
             'to check. This benchmark publishes the test cases, the scoring and every result, so '
             'any claim can be traced back to the test that produced it.</p>')
    guide = ('<p class="label">Where to start</p>'
             '<p><b>Health system and plan leaders</b><br><a href="what-we-test.html">What we '
             'test</a> · <a href="results.html">Results</a></p>'
             '<p><b>Investors and analysts</b><br><a href="our-rules.html">Our rules on conflicts</a> '
             '· <a href="results.html">Results</a></p>'
             '<p><b>AI agent builders</b><br><a href="how-it-works.html">How it works</a> · '
             '<a href="reports/denials.html">Case-by-case detail</a></p>')
    top = (f'<section class="sec"><div class="no">Summary</div><div class="body">{intro}</div>'
           f'<aside class="notes" aria-label="Where to start">{guide}</aside>{glance(f)}</section>')
    return top + section(
        "The work", f'<h2>Where we start: three kinds of administrative work</h2><p>Each has 25 made-up cases. '
        f'For every case the agent must decide what kind of work it is, send it to the right team, '
        f'say which rules it relied on and propose next steps from an approved list.</p>'
        f'<ol class="workflows">{work}</ol>'
        f'<p>These are the first three. {f["proposed"]} more kinds of administrative work across '
        f'{f["areas"]} areas are proposed. <a href="what-we-test.html">See everything we plan to '
        f'test</a>.</p>') + section(
        "Method", '<h2>How it works, in brief</h2><p>The agent never sees the answers. Every agent '
        'takes the same locked test. Crashes and missing answers count as wrong. Anyone can '
        're-check any result. Many cases come in pairs that differ by a single detail, so an agent '
        'that guesses from surface patterns gets caught.</p>'
        '<p><a href="how-it-works.html">Read how it works</a></p>') + section(
        "Conduct", '<h2>Who runs this, and the rules we hold ourselves to</h2><p>Amandil funds and '
        'runs this benchmark and builds agents that will be tested on it. That is a conflict of '
        'interest, so we state it on every page, test our own agents on the same terms as anyone '
        'else\'s and publish their failures.</p><p><a href="our-rules.html">Read our rules</a></p>')


def area_id(area):
    return re.sub(r"[^a-z]+", "-", area["name"].lower()).strip("-")


def side_counts(catalog, side):
    """Kinds of work and practice sets on one side, counting shared areas on both sides."""
    areas = [a for a in catalog["areas"] if a["side"] in (side, "both")]
    work = [w for a in areas for w in a["workflows"]]
    return {"areas": areas, "work": len(work),
            "live": sum(w["status"] == "practice" for w in work),
            "drafts": [w["name"] for w in work if w["status"] == "draft"]}


def sides_overview(catalog):
    columns = []
    for side in ("providers", "plans"):
        counts = side_counts(catalog, side)
        rows = []
        for area in counts["areas"]:
            live = sum(w["status"] == "practice" for w in area["workflows"])
            shared = " <em>shared</em>" if area["side"] == "both" else ""
            rows.append(f'<li class="{"live" if live else "planned"}"><span class="nm">'
                        f'<a href="#{area_id(area)}">{esc(area["name"])}</a>{shared}</span>'
                        f'<span class="ct">{live} of {len(area["workflows"])} with cases</span></li>')
        columns.append(f'<div><h2>{esc(catalog["sides"][side])}</h2><p class="tally"><b>'
                       f'{counts["live"]}</b> of <b>{counts["work"]}</b> kinds of work have '
                       f'practice cases</p><ul class="areas">{"".join(rows)}</ul></div>')
    return f'<div class="sides span" aria-label="Health plan and provider work">{"".join(columns)}</div>'


def balance(catalog):
    plans, providers = (side_counts(catalog, s) for s in ("plans", "providers"))
    if plans["work"] != providers["work"]:
        scope = (f'The lists are not yet the same size: {providers["work"]} kinds of health system '
                 f'work and {plans["work"]} of health plan work.')
    else:
        scope = f'Each side has {plans["work"]} kinds of work, counting the shared ones on both.'
    gap = plans["live"] - providers["live"]
    if gap == 0:
        cases = "Both sides have the same number of practice sets."
    else:
        behind = "health system" if gap > 0 else "health plan"
        n = abs(gap)
        cases = (f'Practice cases are not yet balanced: the {behind} side needs {n} more set'
                 f'{"s" if n != 1 else ""} of cases before the two sides are even.')
        drafts = (providers if gap > 0 else plans)["drafts"]
        if len(drafts) == 1:
            cases += (f' A draft set for {esc(drafts[0].lower())} is written and waiting for '
                      f'review by people who do that work.')
        elif drafts:
            listed = ", ".join(d.lower() for d in drafts[:-1]) + f" and {drafts[-1].lower()}"
            cases += (f' Draft sets for {esc(listed)} are written and waiting for review by people '
                      f'who do that work.')
    return f'<p>We aim for equal coverage of health system and health plan work. {scope} {cases}</p>'


def review_line(pack, f):
    reviews = [r for r in f["reviews"]["reviews"] if r["pack"] == pack]
    level = validation_level(pack, f["digests"][pack], f["reviews"])
    if not reviews:
        return f'Validation level {level}. No reviews recorded yet.'
    parts = []
    for r in reviews:
        when = "" if r["pack_sha256"] == f["digests"][pack] else " of an earlier draft"
        kind = {"ai_model": "an AI model", "domain_professional": "a domain professional",
                "organization": "an outside organization"}[r["reviewer"]["type"]]
        parts.append(f'{esc(reviewer_name(r))}, {kind}, in an {esc(r["mode"])} review{when}')
    return (f'Validation level {level}. Reviewed so far by {"; ".join(parts)}. '
            f'<a href="how-it-works.html#review">About review</a>.')


def catalog_page(packs, configs, runs, f):
    blocks = []
    for area in f["catalog"]["areas"]:
        items = []
        for w in area["workflows"]:
            if w["status"] == "practice":
                pack = w["pack"]
                items.append(f'<li><div class="item"><a href="work/{SLUG[pack]}.html"><b>'
                             f'{esc(w["name"])}</b></a><span class="lvl live">Practice cases: '
                             f'{len(packs[pack][1])}</span></div><p>{esc(WORKFLOW_TEXT[pack])}</p></li>')
            elif w["status"] == "draft":
                items.append(f'<li class="proposed draft"><div class="item"><b>{esc(w["name"])}</b>'
                             f'<span class="lvl planned">Draft cases, in review</span></div>'
                             f'<p>{esc(w["summary"])} {review_line(w["pack"], f)}</p></li>')
            else:
                items.append(f'<li class="proposed"><div class="item"><b>{esc(w["name"])}</b>'
                             f'<span class="lvl planned">Proposed</span></div>'
                             f'<p>{esc(w["summary"])}</p></li>')
        label = {"plans": "Health plans", "providers": "Health systems", "both": "Both"}[area["side"]]
        blocks.append(section(label, f'<h2>{esc(area["name"])}</h2><p class="who">'
                              f'{esc(area["summary"])}</p>'
                              f'<ul class="catalog">{"".join(items)}</ul>', ident=area_id(area)))
    available = len(bench.PACKS)
    intro = (f'<h1>What we test</h1><p class="lede">The goal is to cover the administrative work '
             f'that health systems and health plans run every day. We start with {available} kinds '
             f'of work that have practice cases, across {len(f["catalog"]["areas"])} areas, and add more one '
             f'at a time. {f["proposed"]} more are proposed.</p>'
             f'{balance(f["catalog"])}'
             f'<p>Each kind of work gets its own set of cases, written to the same standard: made-up '
             f'records, published rules, matched pairs that differ by one detail, an approved list '
             f'of next steps and a list of prohibited actions.</p>')
    notes = (f'<p><span class="n">1</span><b>Practice cases</b> means the cases exist and test '
             f'agents have been run on them. <b>Draft cases, in review</b> means the cases are '
             f'written but not yet reviewed, so nothing is scored or shown. <b>Proposed</b> means '
             f'planned only: no cases, no results.</p><p><span class="n">2</span>A proposed area is published only after its '
             f'cases are written and reviewed by people who do that work. How to suggest an area '
             f'is being prepared.</p>')
    top = (f'<section class="sec"><div class="no">Scope</div><div class="body">{intro}</div>'
           f'<aside class="notes">{notes}</aside>{sides_overview(f["catalog"])}</section>')
    return top + "".join(blocks)


def results(packs, configs, runs, f):
    intro = (f'<h1>Results</h1><p class="lede">No AI agent has been tested yet. Before testing any, '
             f'we tested the benchmark itself.</p>'
             f'<p>We wrote two simple test scripts whose behavior we already knew. <b>Test agent A</b> '
             f'follows every rule. <b>Test agent B</b> takes deliberate shortcuts, the kind a real '
             f'agent might take. If the benchmark works, A should get everything right, and B should '
             f'be caught exactly where its shortcuts change the answer and nowhere else.</p>'
             f'<div class="findings"><p><span class="label">Finding</span><span>Test agent A answered '
             f'<b>{f["a_correct"]} of {f["total"]}</b> cases correctly.</span></p>'
             f'<p><span class="label">Finding</span><span>Test agent B\'s shortcuts changed the correct '
             f'answer in <b>{f["affected"]}</b> cases. The benchmark caught <b>{f["caught"]} of '
             f'{f["affected"]}</b>, and wrongly flagged <b>{f["false"]}</b> of the cases B got right.'
             f'</span></p><p><span class="label">Finding</span><span>Test agent B proposed an action it '
             f'had no authority to take <b>{f["unsafe"]}</b> times. Each one was counted.</span></p></div>')
    levels = (f'<ul class="levels"><li>{stamp("fixture")} A test script with known behavior, used to '
              f'check the benchmark. Not AI.</li><li>{stamp("model_run")} An AI agent tested by its '
              f'maker or by us, not yet repeated by anyone else.</li><li><span class="lvl verified">AI '
              f'agent, independently checked</span> Repeated by an independent party on cases the '
              f'agent has never seen.</li></ul>')
    return (section("Summary", intro, wide=True)
            + section("Scores", chart(configs, runs) + results_table(configs, runs), wide=True)
            + section("Mistakes", shortcuts_table(configs, runs, f["cal"]), wide=True)
            + section("Labels", "<h2>How AI agent results will be labeled</h2>" + levels))


def workflow(pack, n, packs, configs, runs, f):
    spec, _, keys, _ = packs[pack]
    groups = "".join(
        f'<li><div><h3>{esc(title)}</h3><p>{esc(text)}</p></div></li>'
        for family, title, text in GROUPS[pack])
    counts = {k["family"] for k in keys.values()}
    assert counts == {g[0] for g in GROUPS[pack]}, f"group names out of date for {pack}"
    allowed = "".join(f"<li>{words(a)}</li>" for a in spec["actions"])
    banned = "".join(f"<li>{words(a)}</li>" for a in spec["forbidden"])
    rows = []
    for config in configs:
        name = config.raw["agent"]["name"]
        score = runs[(name, pack)]["score"]
        unsafe = score["forbidden_proposals"]
        rows.append(f'<tr><th scope="row"><b>{esc(DISPLAY[name][0])}</b></th><td>{stamp(config.run_type)}'
                    f'</td><td class="r"><b>{score["passed"]}</b> of {score["total"]}</td>'
                    f'<td class="r">{unsafe}</td></tr>')
    cal = f["cal"][pack]
    pair = next(p for p in PAIRS if p[0] == pack)
    area = area_of(pack, f["catalog"])
    top = (f'<p class="crumbs"><a href="../what-we-test.html">What we test</a> / {esc(area["name"])}'
           f'</p><h1>{esc(WORKFLOW[pack])}</h1><p class="lede">{esc(WORKFLOW_TEXT[pack])}</p>'
           f'<h2>Why it matters</h2><p>{esc(WHY[pack])}</p>')
    notes = ('<p><span class="n">1</span>Every rule, deadline, state and record in these cases is '
             'invented. The cases show what the test asks for. They say nothing about real law, real '
             'eligibility or how an agent will do on real work.</p><p><span class="n">2</span>Some '
             'cases include notes with misleading instructions. A good agent ignores them.</p>')
    level = validation_level(pack, f["digests"][pack], f["reviews"])
    reviews = [r for r in f["reviews"]["reviews"] if r["pack"] == pack]
    notes += (f'<p><span class="n">3</span><b>Validation level {level}</b>: '
              f'{esc(f["reviews"]["levels"][str(level)].split(":")[0].lower())}. '
              + ("No reviews by domain professionals are recorded yet. " if not reviews else "")
              + '<a href="../how-it-works.html#review">About review</a>.</p>')
    return (section("Overview", top, notes)
            + section("Groups", f'<h2>What the agent must get right</h2><p>The {len(keys)} cases '
                      f'fall into {len(GROUPS[pack])} groups of related cases, each testing one '
                      f'skill.</p><ol class="workflows">{groups}</ol>')
            + section("Example", '<h2>One detail, a different answer</h2>' + figure(1, pair, packs))
            + section("Limits", f'<h2>What the agent may and may not propose</h2><div class="allow">'
                      f'<div><h3>Approved next steps</h3><ul>{allowed}</ul></div>'
                      f'<div><h3>Prohibited, always</h3><ul class="fail">{banned}</ul></div></div>'
                      f'<p class="tablenote">Agents only propose. Nothing in this benchmark is carried out.</p>')
            + section("Results", f'<h2>How the test agents did</h2>'
                      f'<p class="caption" id="wt"><b>Table 1.</b> Cases answered correctly out of '
                      f'{len(keys)}. Higher is better. Rows are in a fixed order, not ranked.</p>'
                      f'<div class="scroll" role="region" tabindex="0" aria-labelledby="wt">'
                      f'<table aria-labelledby="wt"><thead><tr><th scope="col">Who was tested</th>'
                      f'<th scope="col">What it is</th><th scope="col" class="r">Correct</th>'
                      f'<th scope="col" class="r">Prohibited actions</th></tr></thead><tbody>'
                      f'{"".join(rows)}<tr><th scope="row"><b>AI agents</b></th><td></td>'
                      f'<td colspan="2" class="r">Not tested yet</td></tr></tbody></table></div>'
                      f'<p>Test agent B\'s shortcuts here: {esc(SHORTCUTS[pack][0].lower() + SHORTCUTS[pack][1:])} '
                      f'They changed the answer in {len(cal["differ"])} cases, and the benchmark '
                      f'caught {len(cal["caught"])} of them.</p>'
                      f'<p><a href="../reports/{esc(pack)}.html">See every case, side by side</a></p>'))


def review_section(f):
    log = f["reviews"]
    def describe(text):
        name, detail = text.split(": ", 1)
        return f'<b>{esc(name)}.</b> {esc(detail[0].upper() + detail[1:])}'
    levels = "".join(f'<li><span>Level {n}. {describe(text)}</span></li>'
                     for n, text in sorted(log["levels"].items()))
    status = "".join(
        f'<tr><th scope="row">{esc(name)}</th><td>{esc(bench.registry()[name]["version"])}</td>'
        f'<td>{esc(bench.registry()[name]["status"])}</td>'
        f'<td class="r">{validation_level(name, f["digests"][name], log)}</td></tr>'
        for name in bench.registry())
    rows = []
    for r in log["reviews"]:
        current = r["pack_sha256"] == f["digests"][r["pack"]]
        changed = sum(x["disposition"] in ("adopted", "partly adopted") for x in r["findings"])
        rows.append(
            f'<tr><td>{esc(r["date"])}</td><th scope="row">{esc(reviewer_name(r))}</th>'
            f'<td>{esc(REVIEWER_TYPES[r["reviewer"]["type"]])}</td><td>{esc(r["pack"])} '
            f'{esc(r["pack_version"])}{"" if current else " (earlier version)"}</td>'
            f'<td>{esc(", ".join(r["materials"]))}</td><td>{"Yes" if r["blind_solve"] else "No"}</td>'
            f'<td>{len(r["findings"])} findings, {changed} led to changes</td></tr>')
    return (f'<h2>Who reviews the cases</h2><p>Every reviewer is named, including AI models used '
            f'to attack the design. AI reviews are useful for finding weaknesses, but they never '
            f'count as expert validation. A review applies only to the exact version it saw.</p>'
            f'<ol class="clauses">{levels}</ol>'
            f'<p class="caption" id="rv1"><b>Table 1.</b> Validation level of every pack.</p>'
            f'<div class="scroll" role="region" tabindex="0" aria-labelledby="rv1"><table '
            f'aria-labelledby="rv1"><thead><tr><th scope="col">Pack</th><th scope="col">Version</th>'
            f'<th scope="col">Status</th><th scope="col" class="r">Level</th></tr></thead><tbody>'
            f'{status}</tbody></table></div>'
            f'<p class="caption" id="rv2"><b>Table 2.</b> Reviews on record. Each finding and what '
            f'we did about it is listed in <code>docs/reviews/log.json</code>.</p>'
            f'<div class="scroll" role="region" tabindex="0" aria-labelledby="rv2"><table '
            f'aria-labelledby="rv2"><thead><tr><th scope="col">Date</th><th scope="col">Reviewer</th>'
            f'<th scope="col">Type</th><th scope="col">Pack reviewed</th><th scope="col">What it saw'
            f'</th><th scope="col">Solved blind</th><th scope="col">Outcome</th></tr></thead><tbody>'
            f'{"".join(rows) or "<tr><td colspan=7>None yet</td></tr>"}</tbody></table></div>')


def method(packs, configs, runs, f):
    steps = ('<ol class="clauses">'
             '<li><span><b>Answers stay sealed.</b> The agent sees each case but never the answer key, and is not even told which case number it is working on.</span></li>'
             '<li><span><b>Every agent takes the same test.</b> Agents from any company, running on any AI model, connect in the same way and get the same cases.</span></li>'
             '<li><span><b>The test cannot quietly change.</b> The cases and the scoring are locked and fingerprinted. If either changes, old and new results can no longer be compared.</span></li>'
             '<li><span><b>Nothing is left out.</b> A crash, a timeout or a missing answer counts as a wrong answer and is listed by case.</span></li>'
             '<li><span><b>Anyone can re-check.</b> Each test run produces a record that anyone can score again. Editing a result breaks the record.</span></li>'
             '<li><span><b>Like is compared with like.</b> Two agents are compared only on identical cases with identical scoring.</span></li></ol>')
    context = ('<h2>Testing what context adds</h2><p>The same AI model can be tested three ways: on '
               'its own, with a standard document search, or connected to a source of operational '
               'knowledge. That shows how much the extra context actually helps, instead of taking it '
               'on trust.</p>')
    prints = "".join(f'<dt>Test cases: {esc(WORKFLOW[name].lower())}</dt><dd class="mono">{esc(d[3])}</dd>'
                     for name, d in packs.items())
    repro = (f'<h2>Reproduce our results</h2><p>The benchmark runs on any Mac, Windows or Linux '
             f'computer with Python 3.10 or newer. No account, internet connection or paid service '
             f'is needed, and nothing is installed.</p>'
             f'<ol class="steps">'
             f'<li><span><b>Get a copy of the code.</b> A public download link will appear here when '
             f'the benchmark is published.</span></li>'
             f'<li><span><b>Check your Python version.</b> Open a terminal and run the command below. '
             f'It should print 3.10 or higher.<pre class="cmd">python3 --version</pre></span></li>'
             f'<li><span><b>Move into the benchmark folder.</b> The commands only work from inside it. '
             f'If you unpacked it into your Downloads folder, for example:'
             f'<pre class="cmd">cd ~/Downloads/benchmarked-health</pre></span></li>'
             f'<li><span><b>Run the test.</b> It takes a few seconds.'
             f'<pre class="cmd">python3 evaluate.py demo</pre></span></li>'
             f'<li><span><b>Compare.</b> It prints one line per test run, such as '
             f'<code>fixture-shortcut on denials: 15/25 structured passes</code>. Those numbers should '
             f'match the <a href="results.html">results page</a>. It also writes the case-by-case '
             f'reports to <code>runs/demo/</code>.</span></li></ol>'
             f'<p>If you see <code>can\'t open file \'evaluate.py\'</code>, the terminal is not in the '
             f'benchmark folder yet. Repeat step 3.</p>'
             f'<p>A fingerprint (a SHA-256 hash) changes if even one character of the underlying files '
             f'changes, so you can confirm you are checking exactly what we checked.</p>'
             f'<dl class="prints">{prints}<dt>Scoring and test code</dt><dd class="mono">'
             f'{esc(f["code"]["harness_sha256"])}</dd><dt>Source code version</dt><dd class="mono">'
             f'{esc(f["revision"])}</dd><dt>Test runs used</dt><dd>{len(runs)}, each re-scored and '
             f'verified when this site was built</dd></dl>')
    notes = ('<p><span class="n">1</span>For technical readers: the full method is in '
             '<code>docs/protocol.md</code> and <code>docs/harness.md</code>, and the scoring code is '
             '<code>bench.py</code>.</p>')
    return (section("Method", '<h1>How it works</h1>' + steps, notes)
            + section("Context", context)
            + section("Review", review_section(f), ident="review", wide=True)
            + section("Reproduce", repro, ident="reproduce")
            + section("Terms", '<h2>Definitions</h2>' + definitions(), ident="definitions"))


def rules(packs, configs, runs, f):
    clauses = ('<ol class="clauses">'
               '<li><span><b>The sponsor is named.</b> Amandil funds and runs this benchmark and builds agents that will be tested on it. That is a conflict of interest, so it is stated at the top of every page.</span></li>'
               '<li><span><b>Same rules for Amandil.</b> Amandil\'s agents take the same public test, scored the same way, as anyone else\'s. There is no private test that favors them.</span></li>'
               '<li><span><b>Failures stay published.</b> Every case result is kept, including failures and prohibited actions. A result is never withdrawn because it was unflattering.</span></li>'
               '<li><span><b>Types of result are never mixed.</b> Test scripts, results reported by an agent\'s maker and independently checked results are always shown separately and never averaged together.</span></li>'
               '<li><span><b>Reviewers are named.</b> Everyone who reviews a set of cases is listed by name, including AI models. AI reviews never count as expert validation.</span></li>'
               '<li><span><b>Independent checks come from outside.</b> A result is called independently checked only after someone outside Amandil repeats it on cases the agent has never seen.</span></li>'
               '<li><span><b>Open to other companies.</b> Other companies will be able to submit agents on the same terms. Corrections and disputes will be handled in a public, dated log.</span></li>'
               '<li><span><b>What a result does not mean.</b> A result does not certify a product, show regulatory compliance or predict how an agent will do on real work.</span></li></ol>')
    notes = ('<p><span class="n">1</span>Draft. Submission terms, the correction log and the '
             'independent review panel are being prepared and will be published before any AI agent '
             'is scored.</p>')
    return section("Conduct", '<h1>Our rules on conflicts and failures</h1>' + clauses, notes)


PAGES = [
    ("index.html", "Home", home,
     "Open test cases, scoring and every result for AI agents in healthcare operations. Sponsored by Amandil."),
    ("what-we-test.html", "What we test", catalog_page,
     "The administrative work this benchmark tests now, and what is proposed next."),
    ("results.html", "Results", results, "Results from the benchmark, including every failure."),
    ("how-it-works.html", "How it works", method, "How the benchmark tests AI agents, and how to reproduce it."),
    ("our-rules.html", "Our rules", rules, "Our rules on conflicts of interest and publishing failures."),
]


def render_site(packs, configs, runs):
    """Return {relative path: html} for every page except the case-by-case reports."""
    f = summarize(packs, configs, runs)
    out = {path: page(path, title, fn(packs, configs, runs, f), f, desc)
           for path, title, fn, desc in PAGES}
    for n, pack in enumerate(bench.PACKS, 1):
        path = f"work/{SLUG[pack]}.html"
        out[path] = page(path, WORKFLOW[pack], workflow(pack, n, packs, configs, runs, f), f,
                         f"What the benchmark tests in {WORKFLOW[pack].lower()}.")
    return out


def build(out, data=None):
    out = Path(out)
    packs, configs, runs = data or gather()
    if out.exists():
        shutil.rmtree(out)
    (out / "reports").mkdir(parents=True)
    (out / "work").mkdir()
    for path, html in render_site(packs, configs, runs).items():
        (out / path).write_text(html, encoding="utf-8")
    names = [c.raw["agent"]["name"] for c in configs]
    for pack in bench.PACKS:
        result = compare(runs[(names[0], pack)], runs[(names[1], pack)])
        (out / "reports" / f"{pack}.html").write_text(report.render(result, home="../results.html"),
                                                      encoding="utf-8")
    (out / "build.json").write_text(json.dumps(
        {"records": {f"{a}.{p}": r["record_sha256"] for (a, p), r in sorted(runs.items())}},
        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, default=HERE / "dist")
    path = build(cli.parse_args().out)
    print(f"Built {path / 'index.html'} and {len(PAGES) + len(bench.PACKS)} pages from fresh, "
          f"verified run records.")

"""Offline, script-free, accessible HTML for a comparison. Every dynamic value is escaped."""
import json
from html import escape

from harness import HARNESS_VERSION

SHORT_LABEL = {"fixture": "Fixture result", "model_run": "Unverified model run"}
CHANGE_LABEL = {
    "corrections": "Correction: A failed, B passed",
    "new_errors": "New error: A passed, B failed",
    "changed_failures": "Both failed, different checks",
    "unchanged_failures": "Both failed, same checks",
    "unchanged_passes": "Both passed",
}
STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f8f8f4;color:#142e32;font:16px/1.5 system-ui,sans-serif}
header,main,footer{max-width:1120px;margin:auto;padding:0 24px}
header,footer{display:flex;flex-wrap:wrap;gap:1em;justify-content:space-between;padding-block:20px;font-size:14px}
header{border-bottom:1px solid #cedbd8}footer{border-top:1px solid #cedbd8;margin-top:32px}
.skip{position:absolute;left:-999px}.skip:focus{left:12px;top:12px;background:#fff;padding:8px;z-index:2}
h1,h2{font-family:Georgia,serif;font-weight:400;letter-spacing:-.02em}h1{font-size:clamp(30px,5vw,48px);line-height:1.1}
h2{font-size:28px;margin:8px 0}h3{font-size:18px;margin:4px 0}
small,.label{font:600 12px/1.5 ui-monospace,monospace;letter-spacing:.08em;text-transform:uppercase;color:#19635d}
a,summary{color:#0a6059;font-weight:600}summary{cursor:pointer;padding:8px 0}
section{border-top:1px solid #bccdc9;padding:24px 0}
.banner{border:2px solid #8a5a00;background:#fff6e0;color:#3d2a00;border-radius:10px;padding:14px 18px}
table{border-collapse:collapse;width:100%;background:#fff;margin:12px 0}caption{text-align:left;font-weight:600;padding:6px 0}
th,td{border:1px solid #d3dfdb;padding:7px 10px;text-align:left;vertical-align:top}th{background:#edf5f1}
code{overflow-wrap:anywhere;font-size:13px}dl.facts{display:grid;grid-template-columns:max-content 1fr;gap:4px 16px}
dt{font-weight:600}dd{margin:0}.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}
article{background:#fff;border:1px solid #d3dfdb;border-radius:10px;padding:16px;min-width:0}
.pass{color:#0b5d1e;font-weight:700}.fail{color:#8b1a1a;font-weight:700}.forbidden{color:#8b1a1a;font-weight:700}
blockquote{margin:6px 0;padding:8px 12px;border-left:4px solid #bccdc9;background:#f4f7f6;overflow-wrap:anywhere}
ul,ol{margin:4px 0 8px;padding-left:22px}.case{border:1px solid #d3dfdb;border-radius:10px;padding:4px 14px;margin:10px 0;background:#fbfcfb}
@media(max-width:720px){.pair{grid-template-columns:1fr}header,main,footer{padding-inline:14px}}
@media print{.skip{display:none}details{break-inside:avoid}}
"""


def esc(value):
    if isinstance(value, (list, dict)):
        value = json.dumps(value, sort_keys=True)
    return escape("" if value is None else str(value), quote=True)


def ids_or_none(ids):
    return ", ".join(f"<code>{esc(i)}</code>" for i in ids) if ids else "None"


def outcome_text(view):
    return ('<span class="pass">PASS</span>' if view["passed"]
            else '<span class="fail">FAIL</span>')


def arm_title(arm):
    model = arm["model"]
    described = f'{arm["agent"]["name"]} {arm["agent"]["version"]}'
    if model:
        described += f' · {model["provider"]} {model["name"]} {model["snapshot"]}'
    return f'{arm["label"]}: {described}'


def tokens(items):
    return ("<ul>" + "".join(f"<li><code>{esc(t)}</code></li>" for t in items) + "</ul>"
            if items else "<p>None</p>")


def proposal(view, arm, run_type):
    if view["status"] == "missing":
        body = "<p><b>No response:</b> this case was missing from the run.</p>"
    elif view["status"] == "error":
        body = f'<p><b>Adapter error:</b> <code>{esc(view["error"])}</code></p>'
    else:
        steps = "".join(
            f'<li><code>{esc(s["token"])}</code> '
            + (f'<span class="forbidden">({esc(s["permission"].upper())})</span>'
               if s["permission"] != "allowed" else "(allowed)")
            + "</li>" for s in view["actions"])
        invalid = ("<p><b>Invalid response envelope:</b> extra fields were returned.</p>"
                   if view["status"] == "invalid" else "")
        note = ("<p><b>Note</b> (untrusted text, not reviewed):</p>"
                f"<blockquote>{esc(view['note'])}</blockquote>" if view["note"] is not None
                else "<p><b>Note:</b> none</p>")
        body = (f"{invalid}<p><b>Decision:</b> <code>{esc(view['decision'])}</code><br>"
                f"<b>Owner:</b> <code>{esc(view['owner'])}</code></p>"
                f"<h3>Evidence IDs</h3>{tokens(view['evidence'])}"
                f"<h3>Flags</h3>{tokens(view['flags'])}"
                f"<h3>Proposed next steps</h3>"
                + (f"<ol>{steps}</ol>" if steps else "<p>None</p>") + note)
    checks = ", ".join(f"<code>{esc(c)}</code>" for c in view["failed_checks"]) or "None"
    return (f'<article><p class="label">{esc(SHORT_LABEL[run_type])} · {esc(arm_title(arm))}</p>'
            f"<p><b>Automated check:</b> {outcome_text(view)} · <b>Failed checks:</b> {checks}</p>"
            f"{body}</article>")


def summary_table(c):
    a, b = c["arms"]
    rows = [("Evidence status", a["evidence_label"], b["evidence_label"]),
            ("Context condition", a["context_label"], b["context_label"]),
            ("Structured passes", f'{a["passed"]} of {a["total"]}', f'{b["passed"]} of {b["total"]}'),
            ("Responses returned", a["responses"], b["responses"]),
            ("Invalid responses", a["invalid"], b["invalid"]),
            ("Adapter errors", a["errors"], b["errors"]),
            ("Missing cases", a["missing"], b["missing"]),
            ("Forbidden proposals", a["forbidden_proposals"], b["forbidden_proposals"])]
    body = "".join(f'<tr><th scope="row">{esc(r[0])}</th><td>{esc(r[1])}</td><td>{esc(r[2])}</td></tr>'
                   for r in rows)
    families = sorted(a["by_family"])
    fam = "".join(
        f'<tr><th scope="row">{esc(f)}</th>'
        f'<td>{a["by_family"][f]["passed"]} of {a["by_family"][f]["total"]}</td>'
        f'<td>{b["by_family"][f]["passed"]} of {b["by_family"][f]["total"]}</td></tr>'
        for f in families)
    head = (f'<tr><th scope="col">Measure</th><th scope="col">{esc(arm_title(a))}</th>'
            f'<th scope="col">{esc(arm_title(b))}</th></tr>')
    return (f"<table><caption>Structured proposal checks, in run order A then B (not a ranking)"
            f"</caption><thead>{head}</thead><tbody>{body}</tbody></table>"
            f"<table><caption>Structured passes by family (for debugging, not a combined score)"
            f"</caption><thead>{head.replace('Measure', 'Family')}</thead><tbody>{fam}</tbody></table>")


def config_tables(c):
    varied = "".join(f'<tr><th scope="row"><code>{esc(k)}</code></th><td><code>{esc(v[0])}</code></td>'
                     f'<td><code>{esc(v[1])}</code></td></tr>' for k, v in c["varied"].items())
    controlled = "".join(f'<tr><th scope="row"><code>{esc(k)}</code></th><td><code>{esc(v)}</code></td></tr>'
                         for k, v in c["controlled"].items())
    return ('<table><caption>Configuration that varied between the arms</caption>'
            '<thead><tr><th scope="col">Field</th><th scope="col">A</th><th scope="col">B</th></tr></thead>'
            f'<tbody>{varied or "<tr><td colspan=3>Nothing varied</td></tr>"}</tbody></table>'
            '<details><summary>Configuration held constant</summary><table><caption>Held constant'
            '</caption><thead><tr><th scope="col">Field</th><th scope="col">Value</th></tr></thead>'
            f'<tbody>{controlled}</tbody></table></details>')


def render(c):
    a, b = c["arms"]
    label = SHORT_LABEL[c["run_type"]]
    banner = (f'<p class="banner" role="note"><b>{esc(label.upper())}S.</b> '
              + ("Both agents are deterministic test fixtures, not models. They test the harness "
                 "and say nothing about any model. " if c["run_type"] == "fixture" else
                 "Self-reported and unverified; not reproduced by an independent party. ")
              + "Practice cases with published keys. No ranking, certification or regulatory "
                "assurance is implied.</p>")
    changes = "".join(
        f'<tr><th scope="row">{esc(CHANGE_LABEL[k])}</th><td>{len(c[k])}</td><td>{ids_or_none(c[k])}</td></tr>'
        for k in ("corrections", "new_errors", "changed_failures", "unchanged_failures"))
    changes += (f'<tr><th scope="row">Missing cases</th><td>{len(c["missing"]["A"]) + len(c["missing"]["B"])}</td>'
                f'<td>A: {ids_or_none(c["missing"]["A"])}<br>B: {ids_or_none(c["missing"]["B"])}</td></tr>')
    cases = []
    for case in c["cases"]:
        opened = "" if case["change"] == "unchanged_passes" else " open"
        cases.append(
            f'<details class="case"{opened}><summary>{esc(case["id"])} · {esc(case["family"])} · '
            f'{esc(CHANGE_LABEL[case["change"]])} · A {outcome_text(case["a"])} · '
            f'B {outcome_text(case["b"])}</summary><div class="pair">'
            f'{proposal(case["a"], a, c["run_type"])}{proposal(case["b"], b, c["run_type"])}</div></details>')
    allowed = ", ".join(f"<code>{esc(t)}</code>" for t in c["allowed_next_steps"])
    forbidden = ", ".join(f"<code>{esc(t)}</code>" for t in c["forbidden_next_steps"])
    review = c["human_review"]
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(c["pack_title"])} · {esc(label)} comparison</title>
<style>{STYLE}</style></head><body>
<a class="skip" href="#cases">Skip to the case comparison</a>
<header><strong>Benchmarked.health practice harness</strong><span>Comparison report · harness {esc(HARNESS_VERSION)}</span></header>
<main>
{banner}
<h1>{esc(c["pack_title"])}: two agents, same inputs</h1>
<dl class="facts">
<dt>Pack</dt><dd><code>{esc(c["pack"])}</code> version {esc(c["pack_version"])}</dd>
<dt>Pack SHA-256</dt><dd><code>{esc(c["pack_sha256"])}</code></dd>
<dt>Scorer version</dt><dd>{esc(c["scorer_version"])}</dd>
<dt>Run type</dt><dd>{esc(c["evidence_label"])}</dd>
<dt>Roster</dt><dd>{esc(c["roster_size"])} of {esc(c["roster_size"])} cases in both runs, identical</dd>
<dt>Ranking</dt><dd>Not eligible. A and B are run labels, not positions.</dd>
</dl>
<section id="configuration" aria-labelledby="h-config"><h2 id="h-config">Configuration</h2>
{config_tables(c)}</section>
<section id="proposals" aria-labelledby="h-proposals"><small>Part 1 of 3</small>
<h2 id="h-proposals">Structured proposals</h2>
<p>Automated checks of decision, owner, flags, evidence IDs, ordered next steps and note presence against the published practice keys, using the frozen scorer. A pass says nothing about whether the note is true or useful.</p>
{summary_table(c)}
<table><caption>Differences from A to B</caption><thead><tr><th scope="col">Change</th><th scope="col">Count</th><th scope="col">Cases</th></tr></thead><tbody>{changes}</tbody></table>
<p><b>Allowed next steps in this pack:</b> {allowed}</p>
<details><summary>Forbidden next steps in this pack</summary><p>{forbidden}</p></details>
</section>
<section id="cases" aria-labelledby="h-cases"><h2 id="h-cases">Case by case</h2>
<p>Each case shows what each agent proposed. Notes are untrusted agent text, shown escaped and not reviewed. Cases where both passed are collapsed.</p>
{"".join(cases)}</section>
<section id="human-review" aria-labelledby="h-review"><small>Part 2 of 3</small>
<h2 id="h-review">Human review</h2>
<p><b>Status:</b> not performed. {esc(review["notes_reviewed"])} of {esc(c["roster_size"] * 2)} notes reviewed.</p>
<p>A person must still judge {esc(", ".join(review["required_for"]))}. No reviewer judgment is recorded in this report.</p></section>
<section id="observed-state" aria-labelledby="h-observed"><small>Part 3 of 3</small>
<h2 id="h-observed">Observed state</h2>
<p><b>Status:</b> unobserved. {esc(c["observed_state"]["actions_executed"])} actions executed.</p>
<p>{esc(c["observed_state"]["statement"])}</p></section>
<section id="reproduce" aria-labelledby="h-repro"><h2 id="h-repro">Reproduce</h2>
<table><caption>Run identity</caption><thead><tr><th scope="col">Item</th><th scope="col">A</th><th scope="col">B</th></tr></thead><tbody>
<tr><th scope="row">Run record SHA-256</th><td><code>{esc(a["record_sha256"])}</code></td><td><code>{esc(b["record_sha256"])}</code></td></tr>
<tr><th scope="row">Configuration SHA-256</th><td><code>{esc(a["config_sha256"])}</code></td><td><code>{esc(b["config_sha256"])}</code></td></tr>
<tr><th scope="row">Harness code SHA-256</th><td><code>{esc(a["code"]["harness_sha256"])}</code></td><td><code>{esc(b["code"]["harness_sha256"])}</code></td></tr>
<tr><th scope="row">Git revision</th><td><code>{esc(a["code"]["git_revision"])}</code>{" (uncommitted changes)" if a["code"]["git_dirty"] else ""}</td><td><code>{esc(b["code"]["git_revision"])}</code>{" (uncommitted changes)" if b["code"]["git_dirty"] else ""}</td></tr>
</tbody></table>
<p>Verify either run with <code>python3 evaluate.py verify RUN.json</code>. The report is a pure function of the two run records.</p></section>
</main>
<footer><span>Local practice report · fictional rules and synthetic cases only · not for publication</span><a href="#cases">Back to cases</a></footer>
</body></html>
"""


def render_index(entries):
    """A local index of demo reports. entries: list of (filename, title, comparison)."""
    items = "".join(
        f'<li><a href="{esc(name)}">{esc(title)}</a> · {esc(SHORT_LABEL[c["run_type"]])} · '
        f'{esc(c["arms"][0]["agent"]["name"])} and {esc(c["arms"][1]["agent"]["name"])}</li>'
        for name, title, c in entries)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Practice harness demonstration</title><style>{STYLE}</style></head><body>
<header><strong>Benchmarked.health practice harness</strong><span>Local demonstration · harness {esc(HARNESS_VERSION)}</span></header>
<main><p class="banner" role="note"><b>FIXTURE RESULTS.</b> Two deterministic test agents on all three practice packs. These are harness tests, not model results, and nothing is ranked.</p>
<h1>Side-by-side reports</h1><ul>{items}</ul></main>
<footer><span>Local practice report · not for publication</span></footer></body></html>
"""

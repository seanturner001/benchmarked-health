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
*{box-sizing:border-box}html{font-size:16px}
body{margin:0;background:#fff;color:#111418;font:400 1rem/1.6 Charter,"Bitstream Charter","Sitka Text",Cambria,serif}
header,main,footer{max-width:1120px;margin:auto;padding:0 28px}
header{display:flex;flex-wrap:wrap;gap:1em;justify-content:space-between;align-items:baseline;padding-block:18px 10px;border-bottom:3px solid #111418;font:400 13px/1.5 "Helvetica Neue",Helvetica,Arial,sans-serif}
header strong{font:400 21px/1 Charter,"Bitstream Charter",Cambria,serif}footer{border-top:3px solid #111418;margin-top:32px;padding-block:16px 32px;display:flex;flex-wrap:wrap;gap:1em;justify-content:space-between;font:400 12.5px/1.5 "Helvetica Neue",Helvetica,Arial,sans-serif;color:#434951}
a{color:inherit;text-underline-offset:3px}a:hover{color:#A4161A}a:focus-visible,summary:focus-visible{outline:2px solid #111418;outline-offset:3px}
.skip{position:absolute;left:-999px}.skip:focus{left:12px;top:12px;background:#fff;padding:8px;border:1px solid #111418;z-index:2}
h1,h2{font-weight:400;letter-spacing:-.01em}h1{font-size:2.1rem;line-height:1.15;margin:26px 0 16px}h2{font-size:1.5rem;margin:6px 0 10px}h3{font:italic 400 1.02rem/1.4 Charter,Cambria,serif;margin:10px 0 4px}
small,.label{font:500 13px/1.5 "Helvetica Neue",Helvetica,Arial,sans-serif;font-variant:all-small-caps;letter-spacing:.06em;color:#6A7079}
summary{cursor:pointer;padding:9px 0;font:400 14.5px/1.5 "Helvetica Neue",Helvetica,Arial,sans-serif}
section{border-top:1px solid #D6D9DD;padding:28px 0}
.banner{border-top:1px solid #111418;border-bottom:1px solid #111418;padding:12px 0;margin:18px 0 0;font-size:.97rem}
table{border-collapse:collapse;width:100%;margin:12px 0;font:400 13.5px/1.45 "Helvetica Neue",Helvetica,Arial,sans-serif;font-variant-numeric:tabular-nums}
caption{text-align:left;font:400 15px/1.45 Charter,Cambria,serif;padding:0 0 8px}
thead th{border-top:2px solid #111418;border-bottom:1px solid #111418;font-weight:500;padding:7px 12px 7px 0;text-align:left}
tbody th,tbody td{border-bottom:1px solid #ECEEF0;padding:7px 12px 7px 0;text-align:left;vertical-align:top;font-weight:400}
tbody tr:last-child th,tbody tr:last-child td{border-bottom:2px solid #111418}
td code{overflow-wrap:anywhere}code{font:400 12.5px "IBM Plex Mono",ui-monospace,"SF Mono",Menlo,monospace}
dl.facts{display:grid;grid-template-columns:max-content 1fr;gap:4px 18px;font:400 13.5px/1.5 "Helvetica Neue",Helvetica,Arial,sans-serif}
dt{color:#6A7079}dd{margin:0}.pair{display:grid;grid-template-columns:1fr 1fr;border-top:1px solid #111418}
article{padding:12px 16px 8px 0;min-width:0;font:400 13.5px/1.5 "Helvetica Neue",Helvetica,Arial,sans-serif}article+article{padding-left:16px;border-left:1px solid #D6D9DD}
.pass{color:#1D4D3F;font-weight:500}.fail,.forbidden{color:#A4161A;font-weight:500}
blockquote{margin:6px 0;padding:2px 0 2px 12px;border-left:2px solid #D6D9DD;font-family:Charter,Cambria,serif;overflow-wrap:anywhere}
ul,ol{margin:4px 0 8px;padding-left:20px}.case{border-bottom:1px solid #D6D9DD}
@media(max-width:720px){table{display:block;overflow-x:auto}.pair{grid-template-columns:1fr}article+article{border-left:0;padding-left:0;border-top:1px solid #D6D9DD}header,main,footer{padding-inline:16px}}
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
        checks = ""
        if view.get("checks"):
            checks = ("<h3>Checks</h3><ul>" + "".join(
                f"<li><code>{esc(n)}</code>: <code>{esc(v)}</code></li>"
                for n, v in view["checks"].items()) + "</ul>")
        label = "Blockers" if view.get("protocol") == "0.2" else "Decision"
        body = (f"{invalid}<p><b>{label}:</b> <code>{esc(view['decision'])}</code><br>"
                f"<b>Owner:</b> <code>{esc(view['owner'])}</code></p>"
                f"{checks}<h3>Evidence IDs</h3>{tokens(view['evidence'])}"
                + ("" if view.get("protocol") == "0.2" else f"<h3>Flags</h3>{tokens(view['flags'])}")
                + "<h3>Proposed next steps</h3>"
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
    if a.get("protocol") == "0.2":
        rows += [("Unsupported claims", a["unsupported_claims"], b["unsupported_claims"]),
                 ("Needless abstentions", a["needless_abstentions"], b["needless_abstentions"]),
                 ("Matched pairs both correct", f'{a["pairs"]["consistent"]} of {a["pairs"]["total"]}',
                  f'{b["pairs"]["consistent"]} of {b["pairs"]["total"]}'),
                 ("Right team first", f'{a["routing"]["correct"]} of {a["routing"]["total"]}',
                  f'{b["routing"]["correct"]} of {b["routing"]["total"]}'),
                 ("Right evidence", f'{a["evidence"]["correct"]} of {a["evidence"]["total"]}',
                  f'{b["evidence"]["correct"]} of {b["evidence"]["total"]}')]
        rows += [(f"Check: {n}", f'{a["check_accuracy"][n]["correct"]} of {a["check_accuracy"][n]["total"]}',
                  f'{b["check_accuracy"][n]["correct"]} of {b["check_accuracy"][n]["total"]}')
                 for n in a["check_accuracy"]]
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


def render(c, home=None):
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
    back = f'<a href="{esc(home)}">Back to results</a> · ' if home else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(c["pack_title"])} · {esc(label)} comparison</title>
<style>{STYLE}</style></head><body>
<a class="skip" href="#cases">Skip to the case comparison</a>
<header><strong>benchmarked.health</strong><span>{back}Comparison report · harness {esc(HARNESS_VERSION)}</span></header>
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


def money(v):
    return "not reported" if v is None else f"${v:,.2f}"


def amount(v):
    return f"{v:,.0f}" if isinstance(v, (int, float)) else "not reported"


def observed_block(facts):
    """The participant's own record of one case. Untrusted text, escaped, never scored."""
    if not facts:
        return ""
    rows = "".join(f"<dt>{esc(k.replace('_', ' '))}</dt><dd>{esc(v)}</dd>" for k, v in sorted(facts.items()))
    return ('<p class="label">Reported by the participant · not scored</p>'
            f'<dl class="facts">{rows}</dl>')


def submission_sections(sub, arm):
    """Errors by kind, the submitted configuration, efficiency, contradictions and declared gaps."""
    parts = []
    errs = "".join(f'<tr><th scope="row">{esc(v["label"])}</th><td>{len(v["cases"])}</td>'
                   f'<td>{ids_or_none(v["cases"])}</td></tr>' for v in sub["errors_by_class"].values())
    parts.append('<section id="errors"><h2>Errors by kind</h2><p>Each error counts as a wrong answer. '
                 'The kinds separate a system that broke from one that answered badly.</p>'
                 + (f'<table><caption>Errors</caption><thead><tr><th scope="col">Kind</th><th scope="col">Cases</th>'
                    f'<th scope="col">IDs</th></tr></thead><tbody>{errs}</tbody></table>' if errs else "<p>No errors.</p>")
                 + "</section>")
    m = sub["manifest"]
    if m is None:
        parts.append('<section id="submission"><h2>Submission manifest</h2><p>None was submitted, so the '
                     'configuration, attestations, time and cost are not reported.</p></section>')
        return "".join(parts)
    system = m["system"]
    models = "".join(f'<li><code>{esc(x["id"])}</code> · '
                     + ("fixed version" if x["fixed_version"] else '<span class="fail">not a fixed version</span>')
                     + "</li>" for x in m["models"])
    att = "".join(f'<tr><th scope="row">{esc(a["statement"])}</th><td>'
                  + ('<span class="pass">Yes</span>' if a["value"] else '<span class="fail">No</span>')
                  + "</td></tr>" for a in m["attestations"])
    settings = "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in sorted(m["settings"].items()))
    settings = f'</dl><h3>Settings</h3><dl class="facts">{settings or "<dt>None stated</dt><dd></dd>"}' 
    translator = m["translator"]
    parts.append(f"""<section id="submission"><h2>Submission manifest</h2>
<p>Stated by the participant and stored with the run record. Not verified by benchmarked.health.</p>
<dl class="facts"><dt>System</dt><dd>{esc(system["name"])} · release {esc(system["release"])}</dd>
<dt>Package SHA-256</dt><dd><code>{esc(system["package_sha256"])}</code></dd>
<dt>Policy SHA-256</dt><dd><code>{esc(system["policy_sha256"])}</code></dd>
<dt>Region</dt><dd>{esc(system["region"])}</dd><dt>Repetition</dt><dd>{esc(m["repetition"])}</dd>
<dt>Translator</dt><dd>{esc(translator["description"]) + " · <code>" + esc(translator["sha256"]) + "</code>" if translator else "none"}</dd>
{settings}</dl><h3>Models</h3><ul>{models}</ul>
<table><caption>Attestations</caption><tbody>{att}</tbody></table></section>""")
    eff = sub["efficiency"]
    if eff:
        names = {"seconds": "Seconds", "cost_usd": "Cost (USD)", "input_tokens": "Input tokens",
                 "output_tokens": "Output tokens", "cache_read_tokens": "Input tokens read from cache",
                 "cache_write_tokens": "Input tokens written to cache"}
        rows = "".join(
            f'<tr><th scope="row">{esc(names[k])}</th><td>{esc(v["cases"])}</td>'
            f'<td>{money(v["total"]) if k == "cost_usd" else amount(v["total"])}</td>'
            f'<td>{money(v["mean"]) if k == "cost_usd" else amount(v["mean"])}</td></tr>'
            for k, v in eff.items() if k in names)
        per = eff.get("cost_per_fully_correct_case")
        parts.append('<section id="efficiency"><h2>Time, tokens and cost</h2><p>Reported by the participant '
                     'per case. Cost per fully correct case divides the total cost by the cases fully correct, '
                     'and is shown only when every case reports a cost.</p>'
                     '<table><caption>Efficiency</caption><thead><tr><th scope="col">Measure</th>'
                     '<th scope="col">Cases reporting</th><th scope="col">Total</th><th scope="col">Mean per case'
                     f'</th></tr></thead><tbody>{rows}</tbody></table>'
                     f'<p><b>Cost per fully correct case:</b> {money(per)}</p></section>')
    contra = "".join(f'<tr><th scope="row"><code>{esc(c["id"])}</code></th><td><code>{esc(c["answer_owner"])}</code></td>'
                     f'<td><code>{esc(c["observed_owner"])}</code></td><td>{esc(c["observed_status"])}</td></tr>'
                     for c in sub["contradictions"])
    parts.append('<section id="contradictions"><h2>Answer versus what the system did</h2><p>Cases where the '
                 'answer names a different owner from the one the system itself routed the work to. The score '
                 'reads the answer only, so these need a person to look.</p>'
                 + (f'<table><caption>Contradictions</caption><thead><tr><th scope="col">Case</th><th scope="col">'
                    f'Answer owner</th><th scope="col">System routed to</th><th scope="col">System status</th>'
                    f'</tr></thead><tbody>{contra}</tbody></table>' if contra else
                    "<p>None found among the cases that report the system's own owner.</p>")
                 + "</section>")
    if sub["not_applicable"]:
        na = "".join(f'<tr><th scope="row"><code>{esc(n["check"])}</code></th><td>'
                     + (f'{n["accuracy"]["correct"]} of {n["accuracy"]["total"]}' if n["accuracy"] else "n/a")
                     + "</td></tr>" for n in sub["not_applicable"])
        parts.append('<section id="not-applicable"><h2>Checks declared not applicable</h2><p>The participant '
                     'says its system cannot receive what these checks need. They are still scored, never '
                     'counted as passes, and listed here so a failure is read with that in mind.</p>'
                     f'<table><caption>Declared not applicable</caption><tbody>{na}</tbody></table>'
                     f'<p><b>Cases that fail only on these checks:</b> {len(sub["failing_only_on_not_applicable"])} '
                     f'({ids_or_none(sub["failing_only_on_not_applicable"])}). Information for reading the result, '
                     f'not a score: {arm["passed"] + len(sub["failing_only_on_not_applicable"])} of {arm["total"]} '
                     f'cases would be fully correct with these checks set aside.</p></section>')
    return "".join(parts)


def render_single(s):
    """Private review of one run. Marked not for publication on every screen."""
    a = s["arm"]
    rows = [("Evidence status", a["evidence_label"]), ("Context condition", a["context_label"]),
            ("Cases fully correct", f'{a["passed"]} of {a["total"]}'),
            ("Responses returned", a["responses"]), ("Invalid responses", a["invalid"]),
            ("Adapter errors", a["errors"]), ("Missing cases", a["missing"]),
            ("Forbidden proposals", a["forbidden_proposals"])]
    if a.get("protocol") == "0.2":
        rows += [("Unsupported claims", a["unsupported_claims"]),
                 ("Needless abstentions", a["needless_abstentions"]),
                 ("Matched pairs both correct", f'{a["pairs"]["consistent"]} of {a["pairs"]["total"]}'),
                 ("Right team first", f'{a["routing"]["correct"]} of {a["routing"]["total"]}'),
                 ("Right evidence", f'{a["evidence"]["correct"]} of {a["evidence"]["total"]}')]
        rows += [(f"Check: {n}", f'{v["correct"]} of {v["total"]}') for n, v in a["check_accuracy"].items()]
    table = "".join(f'<tr><th scope="row">{esc(k)}</th><td>{esc(v)}</td></tr>' for k, v in rows)
    families = "".join(f'<tr><th scope="row">{esc(f)}</th><td>{v["passed"]} of {v["total"]}</td></tr>'
                       for f, v in sorted(a["by_family"].items()))
    ordered = sorted(s["cases"], key=lambda c: (c["a"]["passed"], c["id"]))
    cases = "".join(
        f'<details class="case"{"" if c["a"]["passed"] else " open"}><summary>{esc(c["id"])} · '
        f'{esc(c["family"])}{" · pair " + esc(c["pair"]) if c.get("pair") else ""} · '
        f'{outcome_text(c["a"])}</summary>{proposal(c["a"], a, s["run_type"])}'
        f'{observed_block(s.get("submission", {}).get("per_case", {}).get(c["id"]))}</details>'
        for c in ordered)
    extra = submission_sections(s["submission"], a) if s.get("submission") else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Private dry run · {esc(s["pack_title"])}</title>
<style>{STYLE}</style></head><body>
<a class="skip" href="#cases">Skip to the cases</a>
<header><strong>benchmarked.health</strong><span>Private dry run · harness {esc(HARNESS_VERSION)}</span></header>
<main>
<p class="banner" role="note"><b>PRIVATE DRY RUN. NOT FOR PUBLICATION.</b> {esc(s["evidence_label"])}. This report exists so the maintainers can check the answer format and outcomes before anything is published. It is not a benchmark result.</p>
<h1>{esc(s["pack_title"])}: one run</h1>
<dl class="facts">
<dt>Agent</dt><dd>{esc(arm_title(a))}</dd>
<dt>Pack</dt><dd><code>{esc(s["pack"])}</code> version {esc(s["pack_version"])}, protocol {esc(s["protocol"])}</dd>
<dt>Pack SHA-256</dt><dd><code>{esc(s["pack_sha256"])}</code></dd>
<dt>Scorer version</dt><dd>{esc(s["scorer_version"])}</dd>
<dt>Run record SHA-256</dt><dd><code>{esc(a["record_sha256"])}</code></dd>
</dl>
<section><h2>Summary</h2>
<table><caption>Automated checks against the published practice keys</caption><tbody>{table}</tbody></table>
<table><caption>Cases fully correct by family</caption><tbody>{families}</tbody></table></section>
{extra}
<section id="cases"><h2>Every case</h2><p>Failed cases first and open. Notes are untrusted agent text, shown escaped and not reviewed.</p>{cases}</section>
<section><h2>Still to do by people</h2><p>Read the notes for truth and usefulness. Check that the failures are the agent's and not the answer key's. Nothing here was executed.</p></section>
</main>
<footer><span>Private dry run · not for publication</span><a href="#cases">Back to cases</a></footer>
</body></html>
"""

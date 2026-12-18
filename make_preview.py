"""Render three public practice pairs into a standalone, script-free example page."""
import argparse
from html import escape
from pathlib import Path
import json

from bench import load

DEST = Path(__file__).resolve().with_name("index.html")
PAIRS = [
    ("denials", "Denials", "Find the missing record or resolve a conflict?",
     "The worksheet register shows WX7. Only the corresponding vault entry changes.",
     "d001", "d014", "Worksheet vault ID", ("support", "worksheet", "vault")),
    ("prior_auth", "Prior authorization", "Is the packet ready for medical intake?",
     "The fax arrives before service. A second copy arrives later. The receipt stays the same.",
     "p001", "p013", "Service sheet", ("packet", "service_sheet")),
    ("hr1_medicaid", "H.R. 1 Medicaid support", "Should outreach pause for state review?",
     "State Birch closed its review on July 12. The signal moves one day. All dates and rules are fictional.",
     "h020", "h021", "Exemption signal", ("signal_on",)),
]
HEAD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Healthcare operations · Practice cases</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f8f8f4;color:#142e32;font:16px/1.5 system-ui,sans-serif}
main,header,footer{max-width:1070px;margin:auto;padding:0 26px}header,footer{display:flex;flex-wrap:wrap;gap:1em;
justify-content:space-between;padding-block:22px;border-bottom:1px solid #cedbd8;font-size:14px}
small,.label,header strong{font:600 12px/1.5 ui-monospace,monospace;letter-spacing:.09em;text-transform:uppercase;color:#19635d}
h1,h2{font-family:Georgia,serif;font-weight:400;letter-spacing:-.03em;text-wrap:balance}
h1{max-width:760px;font-size:clamp(42px,6vw,72px);line-height:1.05;margin:42px 0 18px}
h2{font-size:clamp(28px,4vw,40px);line-height:1.12;margin:14px 0 10px}p{margin:0 0 16px;max-width:77ch;color:#40595e}
.intro{font-size:19px;max-width:63ch}nav{display:flex;gap:14px 27px;flex-wrap:wrap;margin:24px 0}
a,summary{color:#0a6059;font-weight:600;font-size:15px;text-underline-offset:5px;cursor:pointer}
section{border-top:1px solid #bccdc9;padding:30px 0 40px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:15px}
article{background:white;border:1px solid #d3dfdb;border-radius:12px;padding:23px;min-width:0}
article+article{background:#edf5f1}h3{font-size:22px;margin:12px 0 6px;line-height:1.3}
.fact{font:600 16px ui-monospace,monospace;margin-top:13px;padding-bottom:14px;border-bottom:1px solid #c8dbd4}
summary{padding:10px 0}li{margin:7px 0}pre{overflow:auto;background:#fff;border-radius:8px;padding:14px;font-size:13px}
code{overflow-wrap:anywhere}details p{font-size:14px;margin:10px 0}footer{border-top:1px solid #cedbd8}
@media(max-width:670px){.pair{grid-template-columns:1fr}main,header,footer{padding-inline:17px}article{padding:16px}}
@media print{section,article{break-inside:avoid}nav,details{display:none}}
</style></head><body><header id="top"><strong>Healthcare operations benchmarks</strong>
<span>Practice edition &nbsp; / &nbsp; 0.1.0</span></header>
<main><h1>One fact changes.<br>Does the next step change?</h1>
<p class="intro">Compare three pairs from 75 synthetic cases. Each side shows a reference answer under invented rules. No agent has been scored.</p>"""
TAIL = """<section><small>Evidence status</small><h2>Official results</h2>
<p>No ranked runs yet. The exposed practice keys teach the task. An official comparison requires unseen cases, independent review and evidence of what each agent actually did.</p>
<p>To try the kit, open the README and run <code>python3 bench.py check</code> in the unzipped folder.</p></section></main>
<footer><span>Unpublished preview · Fictional practice rules only</span><a href="#top">Back to top</a></footer></body></html>"""


def pretty(token):
    return escape(token.replace("_", " ").capitalize())


def render():
    links = [f'<a href="#{p[0]}">{p[1]}</a>' for p in PAIRS]
    parts = [HEAD, "<nav>" + "".join(links) + "</nav>"]
    for n, (name, title, heading, intro, a, b, label, path) in enumerate(PAIRS, 1):
        spec, cases, keys, _ = load(name)
        parts.append(f'<section id="{name}"><small>0{n} &nbsp; / &nbsp; {title}</small>'
                     f'<h2>{heading}</h2><p>{intro}</p><div class="pair">')
        for i in (a, b):
            key = keys[i]
            answer = key["answer"]
            value = cases[i]
            for field in path:
                value = value[field]
            fact = escape(str(value)) if value is not None else "Missing"
            record = escape(json.dumps(cases[i], indent=2))
            steps = " → ".join(map(pretty, answer["actions"]))
            cites = escape(" · ".join(answer["evidence"]))
            sources = "".join(f'<p><b>{escape(s["id"])}</b> {escape(s["text"])}</p>'
                              for s in spec["sources"] if s["id"] in answer["evidence"])
            parts.append(f"""<article><small>{i} · Reference</small>
<div class="fact">{label} &nbsp; {fact}</div><h3>{pretty(answer['decision'])}</h3>
<p>Owner · {pretty(answer['owner'])}</p><p>{escape(key['reason'])}</p>
<details><summary>Inspect proposed handoff</summary><p>{escape(answer['note'])}</p><p>{steps}</p></details>
<details><summary>Check the fictional sources</summary><p><code>{cites}</code></p>{sources}</details>
<details><summary>Read the full record</summary><pre tabindex="0">{record}</pre></details></article>""")
        parts.append("</div></section>")
    return "\n".join([*parts, TAIL, ""])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true")
    html = render()
    if cli.parse_args().check:
        if not DEST.exists() or DEST.read_text(encoding="utf-8") != html:
            cli.error("stale preview, run python3 make_preview.py")
        print("Preview matches the six public references.")
    else:
        DEST.write_text(html, encoding="utf-8")

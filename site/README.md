# benchmarked.health site prototype

```sh
python3 site/build.py          # writes site/dist/ (ignored by Git); open site/dist/index.html
```

The build runs the calibration agents through the harness, verifies every run record and renders the homepage and the case-by-case reports from them. No figure on the pages is typed by hand. The output is plain HTML with inline CSS: no scripts, no web fonts and no external requests. Nothing here deploys or publishes anything.

## Design: "clinical ledger"

The site should read like a well-edited journal article or a trial registry entry, not a product page.

- **Paper and ink.** White page, near-black text. One signal color, a dark registry red (`#A4161A`), used only for section marks, changed facts and failures.
- **Type.** Charter for reading (free license, ships with macOS, can be self-hosted later). Helvetica Neue for small interface text. A monospace face for IDs, digests and rule citations.
- **Structure.** Numbered sections, with § marks in the left margin and margin notes on the right. Figures and tables carry numbered captions. Tables use three horizontal rules (booktabs style) and no vertical lines.
- **No decoration.** Square corners, no shadows, gradients, cards, pills or hero imagery. Evidence levels are square stamps: `FIXTURE`, `SELF-REPORTED`, `VERIFIED`.
- **Disclosure first.** A full-width strip at the top of every page states that Amandil funds and operates the site and builds agents evaluated on it.
- **Failures in full.** The results ledger lists every failed case next to the scores.

## Not done yet

- Self-host Charter and a monospace face (needs an approved font download).
- Business context figures (cost of denials, prior authorization volumes). Add only with cited sources.
- Submission terms, correction log and independent review panel, referenced as "in preparation".
- Separate pages for method, workflows and submissions once there is more content than one page holds.
- Logo and wordmark beyond the current typographic treatment.

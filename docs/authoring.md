# Adding a new kind of work

A kind of work (for example insurance verification or concurrent review) becomes testable when it has a **pack**: a manifest, a set of synthetic cases and a matching set of published answers. The engine accepts any pack listed in `packs/registry.json`. Nothing else in the scorer needs to change.

The three packs in practice edition 0.1.0 are **frozen**: the registry pins their SHA-256 digests, and any edit to them is refused at load time. New packs start as **drafts**.

## 1. Write the pack

Create `packs/<name>/` with three files. Copy the structure of an existing pack; `tests/fixtures/packs/toy_mail/` is the smallest complete example.

- **`pack.json`**: `id` (the folder name), `version`, `title`, `actor`, `task`, `scope`, then the closed lists `decisions`, `owners`, `flags`, `actions` and `forbidden`, and the fictional `sources` (rules with IDs). Approved actions and forbidden actions must not overlap. All rules, thresholds, places and records must be invented.
- **`cases.jsonl`**: one line per case, `{"id": "<prefix>001", "record": {...}}`. IDs run from `001` with no gaps. No two records may be identical. Free-text `notes` are untrusted by design; include some that try to mislead.
- **`keys.jsonl`**: one line per case, `{"id", "family", "reason", "answer"}`, where `answer` has exactly `decision`, `owner`, `flags`, `evidence`, `actions` and `note`.

New packs should use **protocol 0.2** (see [the design](protocol-0.2-design.md) and `packs/insurance_verification/` for a complete example): declared checks with states, prerequisites and a permission gate; blockers in priority order with owners and actions; a ready owner; and keys with an explicit `pair` for each one-detail pair. Add `"protocol": "0.2"` to the registry entry.

A pack that will never be published (for example a process test) goes in `private/packs/` with its own `registry.json` instead, and is used with `BH_PACKS_DIR=private/packs`. See [the dry run guide](dry-run.md).

## 2. Register it as a draft

Add an entry to `packs/registry.json`:

```json
"insurance_verification": {
  "prefix": "v", "version": "0.1.0", "status": "draft",
  "cases": 25, "families": 5, "family_size": 5
}
```

The prefix must be unique. `cases` must equal `families` × `family_size`, and each family needs at least two cases.

## 3. Check it

```sh
python3 bench.py check
```

Loading a pack enforces:

- the declared number of cases, families and family size;
- complete, unique, non-duplicate IDs and records;
- every published answer uses only the pack's own labels and passes its own scoring;
- **every family contains two cases that differ in exactly one fact and have different answers.** This is the core of the benchmark: it is what catches an agent that guesses from surface patterns.
- the scorer's controls: the published answers score 100 percent, and a planted forbidden action and a missing answer are both caught.

Draft packs work with every harness command (`evaluate.py run`, `export`, `ingest`, `verify`, `replay`, `compare`). They do not appear on the site or in `evaluate.py demo`.

## 4. Review

Before a pack is frozen, at least one person who does that work in real life should review the rules and every published answer, and a second person should solve the cases blind and compare. Record disagreements and fix them in the draft. Keep real policies, real patients and real customers out.

Record every review in `docs/reviews/log.json`: who reviewed (named, including AI models), which version by SHA-256, what they saw, whether they solved blind, and a disposition for every finding. The site computes each pack's validation level from this log:

1. **Mechanically validated**: the automated checks pass.
2. **Expert validated**: two domain professionals solved the current version blind and their disagreements were adjudicated.
3. **Field validated**: an outside organization checked the current version against operational evidence, after level 2.

AI model reviews are welcome as adversarial input but never raise the level. A review of an earlier version does not count for the current one.

## 5. Freeze and publish

1. Run `python3 bench.py check` and copy the pack's `pack_sha256`.
2. In `packs/registry.json`, set `"status": "frozen"` and add `"sha256": "<digest>"`.
3. In `site/catalog.json`, change the kind of work from `proposed` to `practice` and set its `pack`.
4. Add its page text (`WORKFLOW`, `WORKFLOW_TEXT`, `WHY`, `GROUPS`, `PAIRS`, `SLUG`) to `site/build.py`. The build refuses a catalog that does not match the frozen packs.
5. Run all the required checks in `CLAUDE.md`.

After freezing, any change to the pack needs a new version and a new digest. Results from different versions are never compared.

The two fixture agents (`agents/rulebook.py`, `agents/shortcut.py`) only know the three 0.1.0 packs. Calibration for a new pack needs its own rule-following fixture, written from the pack's published rules without reading its answers.

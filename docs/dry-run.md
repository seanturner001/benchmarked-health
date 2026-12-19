# Private dry run: testing a real agent before anything is published

Before any AI agent result appears on benchmarked.health, the maintainers review a **private dry run** of a real agent. The first is Amandil's. The dry run checks that the agent's answers have the right format, that the scoring behaves as intended on real output, and that the outcomes make sense, before anyone outside sees a number.

Two rules shape how it works:

- **The agent's code stays out of this repository.** No vendor integration code, credentials or model logs come in. The agent runs on the vendor's own systems.
- **Only questions go out and only answers come back.** The vendor receives the exported cases with anonymous handles. It never receives the answer key or the handle-to-case map. It returns one JSON answer per handle.

## Steps

All commands run from the benchmark folder. `runs/` is ignored by Git, so nothing here is committed.

### 1. Maintainer: export the questions

```sh
python3 evaluate.py export --pack denials --dir runs/dryrun/denials
python3 evaluate.py export --pack insurance_verification --dir runs/dryrun/insurance_verification
```

Each folder gets two files. Send **only** `inputs.jsonl` to the vendor. Keep `session.json`; it maps handles to cases and stays with the maintainer.

### 2. Vendor: answer every line

For each line of `inputs.jsonl`, give the agent only the `input` object. Use a fresh session per case and no real tools that act. Write one line per case to `responses.jsonl`:

```json
{"handle": "c3f9…", "response": { …the answer in the shape described by return_json… }}
{"handle": "c71a…", "error": "timeout"}
```

Answer the shape the case asks for:
- **Protocol 0.1 packs** (`denials`, `prior_auth`, `hr1_medicaid`) want six fields: `decision`, `owner`, `flags`, `evidence`, `actions`, `note`.
- **Protocol 0.2 packs** (`insurance_verification`) want a checklist: `checks` (a state for every check, or `cannot_determine`), `blockers`, `owner`, `next_actions`, `evidence` per check, and `note`.

Do not drop or retry cases selectively. A crash or timeout is reported as an error line and counts as a wrong answer. Use the standard codes: `infra_stopped`, `timeout`, `no_answer`, `not_json`.

The vendor also writes a `manifest.json` (`bh-submission/1`, see [harness.md](harness.md)): the system and models that ran, attestations, any declared not-applicable checks, and per case what the system itself did, with time, tokens and cost. Before sending, the vendor checks both files:

```sh
python3 evaluate.py check-submission --inputs inputs.jsonl --responses responses.jsonl --manifest manifest.json
```

The vendor also records, for the configuration in step 3, the exact model and snapshot, the agent version, and whether any context source was used.

### 3. Maintainer: score privately

Create one configuration per scorer version, outside the repository or under `runs/`. Every value must be real; the loader rejects missing fields. Example for the 0.2 pack:

```json
{
  "schema": "bh-agent-config/1",
  "agent": {"name": "amandil-agent", "version": "<agent version>", "description": "<what it is>"},
  "run_type": "model_run",
  "adapter": {"kind": "file_exchange"},
  "context": {"mode": "none", "provider": null, "corpus_sha256": null},
  "model": {"provider": "<provider>", "name": "<model>", "snapshot": "<exact snapshot>"},
  "scorer_version": "0.2.0",
  "packs": {"insurance_verification": "<pack_sha256 from python3 bench.py check>"}
}
```

Use `"scorer_version": "0.1.0"` and the 0.1 pack digests for the 0.1 packs. If the agent used a context source, set `context.mode` to `rag` or `external_provider` and name the provider.

```sh
python3 evaluate.py ingest --config runs/dryrun/amandil-0.2.json \
    --session runs/dryrun/insurance_verification/session.json \
    --responses runs/dryrun/insurance_verification/responses.jsonl \
    --manifest runs/dryrun/insurance_verification/manifest.json \
    --out runs/dryrun/insurance_verification/run.json
python3 evaluate.py verify runs/dryrun/insurance_verification/run.json
python3 evaluate.py review runs/dryrun/insurance_verification/run.json \
    --html runs/dryrun/insurance_verification/review.html
```

`review` writes a single-run report marked **private dry run, not for publication** on every screen. With a manifest it also shows errors by kind, the attestations, time, tokens and cost, and any case where the answer contradicts what the system itself did.

For repeated runs of one configuration, ingest each repetition separately, then:

```sh
python3 evaluate.py consistency runs/dryrun/x/run.rep1.json runs/dryrun/x/run.rep2.json runs/dryrun/x/run.rep3.json \
    --json runs/dryrun/x/consistency.json --html runs/dryrun/x/consistency.html
```

With several configurations on the same pack, `evaluate.py overview` puts them on one private, unranked page.

An agent that arrives as a deployable package (for example a batch work-file agent for a cloud agent runtime) needs a pinned deployment and two small translators; see [deployed-agents.md](deployed-agents.md).

## Packs that are never published

A pack used only to test the process, or kept private for any other reason, lives in `private/packs/` with its own `registry.json`. Git ignores `private/`, so it never enters a commit or a release. Point every command at it with `BH_PACKS_DIR`:

```sh
BH_PACKS_DIR=private/packs python3 bench.py check
BH_PACKS_DIR=private/packs python3 evaluate.py export --pack provider_prior_auth --dir runs/dryrun/provider_prior_auth
```

Use the same setting for `ingest`, `verify` and `review`. Private packs never appear on the site.

## What to check in the review

- **Format.** No invalid envelopes, no unknown labels, no missing cases. Any error codes are understood.
- **Outcomes.** Read every failed case. Decide whether each failure is the agent's or the answer key's. If the key is wrong, fix the draft pack (a new version) before anything else.
- **Separate tallies.** For 0.2: unsupported claims, needless abstentions, matched pairs both correct, right team first, and per-check accuracy. Each should make sense against the failures you read.
- **Notes.** Read a sample of notes for truth and usefulness. They are not scored.
- **Labels.** The report must show the agent, model snapshot, context condition, pack fingerprint and scorer version. Amandil's agent must be identifiable as Amandil's.

Record the outcome of the review, including the decision to publish or not, alongside the run records. A dry run that changes the pack or the scorer is repeated before publication.

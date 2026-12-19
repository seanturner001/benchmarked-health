# Evaluation harness 0.1.0

The harness runs an agent on every case of a practice pack, keeps the answer keys on its own side of a process boundary, scores with the frozen 0.1.0 scorer in `bench.py`, and writes a side-by-side report for two runs on identical inputs. It uses only the Python standard library, needs no account or network, and ranks nothing.

It does not change the protocol. Cases, keys, digests and scoring rules are exactly those in [protocol.md](protocol.md). Every score in a run record is the unmodified output of `bench.score`.

## Evidence status

Every run record, comparison and report carries one of these labels:

| Label | Meaning | Produced here |
|---|---|---|
| `fixture` | Deterministic test agent. Not a model. Says nothing about any model. | Yes |
| `model_run` | A real model or agent ran. Self-reported and unverified. | Yes |
| `independently_verified` | Reproduced by a separate party on held-out cases. | **No.** The config loader refuses it. Verification is an external attestation. |

Runs with different labels cannot be compared. The practice packs publish their keys, so even a `model_run` here is a development check, not a benchmark result.

## Commands

```sh
python3 evaluate.py demo                      # both fixtures, all three packs, reports in runs/demo/
python3 evaluate.py run --config agents/rulebook.json --pack denials --out runs/a.json
python3 evaluate.py run --config agents/shortcut.json --pack denials --out runs/b.json
python3 evaluate.py verify runs/a.json        # rescore against the current pack and scorer
python3 evaluate.py replay --config agents/rulebook.json runs/a.json   # re-execute, expect identical
python3 evaluate.py compare runs/a.json runs/b.json --json runs/ab.json --html runs/ab.html
python3 evaluate.py export --pack prior_auth --dir runs/exchange       # file exchange, see below
python3 evaluate.py check-submission --inputs inputs.jsonl --responses responses.jsonl \
    --manifest manifest.json                  # participant side, before sending; no key needed
python3 evaluate.py ingest --config my-model.json --session runs/exchange/session.json \
    --responses runs/exchange/responses.jsonl --manifest runs/exchange/manifest.json --out runs/m.json
python3 evaluate.py review runs/m.json --html runs/m.html          # private, not for publication
python3 evaluate.py consistency runs/m1.json runs/m2.json runs/m3.json \
    --json runs/m.consistency.json --html runs/m.consistency.html    # one configuration, repeated
python3 evaluate.py overview runs/round/*.json --json runs/round.json --html runs/round.html
                                              # every configuration in a round on one pack, unranked
```

`runs/` is ignored by Git. A blocked comparison exits with status 2 and writes nothing.

## The adapter boundary (bh-adapter/1)

An adapter is any program. For each case it receives one JSON object on stdin:

```json
{"protocol": "bh-adapter/1", "handle": "c3f9…", "input": { …exported task input… }}
```

and prints one JSON object on stdout:

```json
{"handle": "c3f9…", "response": {"decision": "…", "owner": "…", "flags": [], "evidence": [], "actions": [], "note": "…"}}
{"handle": "c3f9…", "error": "short_code"}
```

- **What crosses.** Only the `input` that `bench.py export` already produces (task, actor, scope, allowed labels, forbidden actions, fictional sources, record, output shape) and an opaque handle. Case IDs, families, reasons and keys never cross.
- **Handles.** HMAC-SHA256 of the case ID under a random per-run nonce. Cases are presented in handle order, so neither the handle nor the order reveals the ID. Handles are not stored in run records; deterministic agents therefore produce byte-identical records whatever the nonce.
- **Process isolation.** One fresh process per case, an empty temporary working directory, stderr discarded (no private logs are kept), and a minimal environment. Variables listed in `env_passthrough` are passed by name for model runs (for example an API key); their values are never written anywhere. Fixtures may not pass anything through.
- **Network.** With `"network": "deny"`, Python adapters run under `harness/offline_guard.py`, which disables socket creation and name resolution. This is a tripwire for honest adapters, not a sandbox. Untrusted third-party code needs an operating-system sandbox with networking removed.
- **Failures are recorded per case, never dropped.** Harness-assigned codes: `timeout`, `exit_nonzero`, `launch_failed`, `invalid_json` (including duplicate JSON keys and NaN), `output_too_large`, `handle_mismatch`, `invalid_envelope`. Adapter-reported codes are reduced to `adapter_<code>` if they match `[a-z0-9_]{1,40}`, else `adapter_unspecified`. A reply with a response plus extra fields is kept as `invalid` and handed to the scorer unchanged, so forbidden proposals in it are still counted and the scorer adds `invalid_envelope`. Errors, invalid replies and missing cases stay in the denominator.

### File exchange (manual trials and third-party submissions)

`export` writes `inputs.jsonl` (request envelopes in handle order) and a separate `session.json` that maps handles to IDs. Give the participant only `inputs.jsonl`. They return `responses.jsonl` with one envelope per line. `ingest` applies the protocol's batch rules: unreadable JSONL, duplicate JSON keys, unknown or duplicate handles invalidate the whole batch; omitted handles are recorded as `missing`. The exported inputs contain the record, so with public keys a participant could still look answers up. A public fixture cannot provide secrecy.

### Submissions from participants (bh-submission/1)

A participant that runs its own agent sends back two files and nothing else: `responses.jsonl` and, for anything beyond practice, a `manifest.json`. The benchmark never runs participant code, never calls a participant's system and never holds its credentials.

Before sending, the participant runs `evaluate.py check-submission` against its own `inputs.jsonl`. It needs no session file and no key, and it checks format only: every handle answered exactly once, each line a response or an error, each response with the fields and types the case asks for, error codes in the standard set, and a valid manifest. It never says whether an answer is right.

The manifest states what ran and what the participant observed. Nothing in it changes a score. `ingest --manifest` checks it, re-keys it from handles to case IDs and stores it in the run record, where the record fingerprint covers it.

| Field | Holds |
|---|---|
| `repetition` | Which repetition this is, from 1. Every repetition is submitted and reported. |
| `system` | `name`, `release`, `package_sha256` and `policy_sha256` (or null), `region` |
| `models` | Every model the system called, each with `fixed_version`: true only for a dated, unchanging version, false for an alias such as a cross-region inference profile |
| `settings` | Plain values that change behavior: step limits, timeouts, temperature |
| `translator` | `description` and `sha256` of the participant's own mapping between the published format and its system, or null |
| `attestations` | True or false for: `one_case_per_run`, `no_human_edits`, `mechanical_translation`, `test_deployment` (no tools that act on real systems), `no_real_data` |
| `not_applicable_checks` | Protocol 0.2 checks the system cannot receive. Still scored, never counted as passes, listed in the review. |
| `cases` | Per handle, all optional: `observed_status` and `observed_owner` (what the system itself did), `stop_reason`, `seconds`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_write_tokens`, `cost_usd` |

Standard error codes for a case the system did not answer: `infra_stopped` (the system stopped; give its `stop_reason` in the manifest), `timeout`, `no_answer`, `not_json`. Other codes are accepted and reported as "other". The review groups every error by kind (infrastructure, timeout, no answer, malformed, other), because a system that broke and a system that answered badly need different fixes. Every error still counts as a wrong answer.

The private review adds, when a manifest is present: the system, models and attestations, with false attestations and unfixed model versions marked; time, tokens and cost per case, with totals, means and cost per fully correct case; cases where the answer names a different owner from the one the system itself routed the work to; and the checks declared not applicable.

`consistency` reads two or more verified runs of one configuration (same configuration SHA-256, pack digest, scorer, run type and roster, distinct repetitions) and reports, per case and overall, how often the agent was fully correct in every run, in at least one, and gave the same structured answer every time. Notes are free text, so a reworded note is counted separately and does not make an otherwise identical answer count as different.

When a manifest declares checks not applicable, the review also says how many cases fail only on those checks, and how many would be fully correct with them set aside. That is information for reading the result, never a score.

`overview` puts every configuration of a round on one page: all runs must verify and share the pack, digest, scorer, run type and roster. Runs with the same configuration SHA-256 are shown as that configuration's repetitions. Per configuration it shows fully correct cases, unsupported claims, needless abstentions, forbidden proposals and errors per run, stability across runs, mean cost and time per case and answer-versus-system contradictions from the manifests, and disclosures (unfixed models, false attestations, declared not-applicable checks, translators). Rows are alphabetical by agent name. Nothing is sorted by score and nothing is ranked.

## Fixed configuration

A run is defined by an agent configuration file (`bh-agent-config/1`, see `agents/rulebook.json`):

| Field | Purpose |
|---|---|
| `agent` | name, version, description |
| `run_type` | `fixture` or `model_run` |
| `model` | `null` for fixtures; provider, name and exact snapshot for model runs, plus any parameters |
| `context` | `mode` = `none`, `rag` or `external_provider`, with the provider name and a corpus digest when used |
| `adapter` | `command` (argv, timeout, network, output limit, env pass-through names) or `file_exchange` |
| `scorer_version` | must equal the frozen scorer's own reported version |
| `packs` | pinned SHA-256 digest for every pack the configuration may run |

The loader rejects unknown or missing fields. The run record stores the whole configuration, its SHA-256, the SHA-256 of every local file named in the command, the network enforcement in effect, the harness code hash and the Git revision.

## Verification and comparison

`verify` recomputes the record hash, checks the configuration hash, reloads the pack and compares its digest and version, checks the scorer version, requires the roster to equal the full pack with exactly one result per ID, and rescores every stored response. Any difference fails. `replay` additionally refuses a changed configuration or adapter file and re-executes to confirm identical responses.

`compare` requires both runs to verify and to share pack, pack version, pack digest, scorer version, run type, schema and roster. Any mismatch blocks the comparison. Configurations may differ: the report lists which configuration fields varied and which were held constant.

The report shows, per case and per agent, the decision, owner, flags, evidence IDs and proposed next steps (each marked allowed, FORBIDDEN or unknown), failed checks and the note as escaped, unreviewed text. It lists corrections (A failed, B passed), new errors (A passed, B failed), changed failures and missing cases. It separates three things that must never be merged:

1. **Structured proposals**: automated checks against the published practice keys.
2. **Human review**: not performed by the harness; recorded as zero.
3. **Observed state**: unobserved; no action is ever executed.

There is no ranking, winner or combined score. A and B are the order the runs were given. The HTML has no scripts, no external resources and no links outside the page, escapes every value, and uses captions, scoped headers, landmarks and text labels (not colour alone).

## Fixture agents

Both live in `agents/`, read one envelope on stdin and never open a file.

- **fixture-rulebook** implements the published fictional rules for all three packs. It independently reproduces all 75 published keys, which is a useful consistency check on the keys themselves.
- **fixture-shortcut** follows simplified rules with documented mistakes (list order instead of reason priority, first transmission instead of earliest, closure-day boundary, unreadable counted as present, a forbidden `execute_referral` token). Expected structured passes: denials 15, prior_auth 20, hr1_medicaid 19, with 3 forbidden proposals in hr1_medicaid.

`tests/fixtures/misbehave.py` is a test-only adapter that times out, crashes, prints garbage, returns the wrong handle, leaks private error text, tries the network and so on.

## Designing for model comparisons

The same contract serves every future integration. A small adapter program outside the scoring process does the vendor-specific work:

- **Local models**: an adapter that loads weights or calls a local server, `run_type: model_run`, `network: deny` when the model is in-process.
- **Commercial APIs and AWS Bedrock AgentCore**: an adapter that calls the API, with `network: allow` and the credential variable named in `env_passthrough`. Not implemented here; doing so would incur cost.
- **MCP-connected agents**: an adapter that acts as the MCP client. Real tool access must stay prohibited by the pack scope; the adapter should expose no tools that act.
- **Third-party submissions**: `export`, then `check-submission` on the participant's side, then `ingest --manifest`. Data only: no submitted code is run here.
- **Context conditions**: run the same model three times with `context.mode` `none`, `rag` and `external_provider`, holding everything else fixed. The comparison report's "varied" table should then show only the context fields. The context source must never index the packs' keys files.

A credible comparison still needs what [protocol.md](protocol.md) lists: an unseen, frozen suite; independent reviewers; disclosed configuration, sponsor and conflicts; uncertainty; and independent reproduction.

## Paths added in this change

- `evaluate.py`: CLI
- `harness/`: `__init__.py` (labels and schema names), `config.py`, `adapters.py`, `offline_guard.py`, `runner.py`, `compare.py`, `report.py`
- `agents/`: `rulebook.py`, `rulebook.json`, `shortcut.py`, `shortcut.json`
- `tests/test_harness.py`, `tests/fixtures/misbehave.py`
- `docs/harness.md` (this file); small additions to `README.md`, `CLAUDE.md` and `docs/release.md`

Site prototype (later change): `site/build.py`, `site/site.css`, `site/README.md`, `tests/test_site.py`; `harness/report.py` restyled to match and given an optional link back to the site.

Pack registry (later change): `packs/registry.json`, registry and contrast checks in `bench.py` (frozen digests and CLI output unchanged), `docs/authoring.md`, `tests/test_registry.py`, `tests/fixtures/packs/`.

Deployed agent packages: `docs/deployed-agents.md` (pinning, converter and extractor, repetitions, untestable checks).

Participant submissions (later change): `harness/submission.py` (manifest `bh-submission/1`, standard error codes and kinds, `check_submission`, review facts), `harness/consistency.py` (repetitions), `harness/overview.py` (round overview), the `check-submission`, `consistency` and `overview` commands; vendor guide `docs/participate.md`, `agents/participant_template.py`, `docs/examples/manifest.example.json` and `tests/test_participant_template.py` and `ingest --manifest` in `evaluate.py`, review sections in `harness/report.py`, `tests/test_submission.py`; `docs/deployed-agents.md` rewritten so every translator is the participant's own.

Unchanged in the first change: `bench.py`, `make_preview.py`, `index.html`, `packs/`, `docs/protocol.md`, `tests/test_bench.py`, `tests/test_release.py`.

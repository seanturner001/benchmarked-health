# Benchmarking a deployed agent package

Some agents arrive as a deployable package rather than something that answers one question at a time: for example a batch "work file" agent for a cloud agent runtime, with its own prompts, skills, input columns and output datasets. This guide says how such a package takes part. It is vendor-neutral, and it applies to the sponsor's own agents exactly as to anyone else's.

## One format, bridged by the participant

The benchmark publishes one contract: each case is one JSON object in `inputs.jsonl`, and each answer is one JSON object in `responses.jsonl`, in the shape the case's `return_json` describes. It never publishes a format for a particular product, and it never maps fields for a participant.

A package that reads something else, for example a CSV work file plus a policy file, needs the participant's own translator on the participant's side:

- **Converter:** turns each exported case into the package's input, keyed by the case's opaque handle. A package that applies the rules in its instructions, rather than rules sent with each record, also needs the case's rules and one output instruction (write the answer, in the published format, in a named place) added to those instructions.
- **Extractor:** after the run, reads that answer for each handle, exactly as the system wrote it, into `responses.jsonl`.

Rules for any translator:

- **Mechanical only.** It maps fields; it never infers, repairs or chooses an answer. If the system's own output had to be interpreted, whoever interpreted it would be choosing the answers.
- **Disclosed.** Its description and hash go in the submission manifest (`translator`), and the participant attests `mechanical_translation`.
- **Kept by the participant.** Translators, deployment scripts, run logs and credentials never enter this repository.

## What is being tested

**One deployed system: the package, plus the model it runs on, plus its settings, plus where it is deployed.** Change any of these and results can change. Each combination is a separate configuration, and runs are compared only when the cases, scorer and run type match.

| Pin | Why it matters | Where it is recorded |
|---|---|---|
| Package | Prompts, skills and local policy decide behavior | Manifest `system.release`, `system.package_sha256`, `system.policy_sha256` |
| Model | The largest single factor | Manifest `models`, with `fixed_version` false for an alias that can move; configuration `model.snapshot` |
| Settings | Step limits, context truncation and temperature decide when an agent gives up | Manifest `settings` |
| Deployment | Region, quotas and timeouts can turn into failures | Manifest `system.region`; timeouts and stops count as failures, never silent retries |

Hosted "try it" consoles usually run a different model or hosting than the shipped deployment. They are not a substitute for a pinned deployment.

## Running it (participant)

1. **Dedicated test deployment.** A generic copy of the package with no customer name, configuration or data, in an account used only for testing, with no tools that act on real systems. Run the package's own acceptance checks first, so a broken deployment is not mistaken for a benchmark failure. Quotas and limits are the participant's to set.
2. **Prove the translators without a model.** Convert every case, run the package's own input checker if it has one, and test the extractor on hand-written outputs.
3. **One case per run.** A file with many cases lets an agent compare matched pairs side by side. A batch run of the whole file may be reported as a separate, labelled configuration, never in place of this one.
4. **Repeat each case,** for example three times. Each repetition is its own `responses.jsonl` and manifest, with `repetition` 1, 2, 3. Report every repetition; do not keep the best.
5. **Record per case** what the system itself did (`observed_status`, `observed_owner`), any `stop_reason`, and time, tokens and cost where the platform reports them. A case the system did not answer gets an error line with a standard code: `infra_stopped`, `timeout`, `no_answer` or `not_json`.
6. **Check before sending:** `python3 evaluate.py check-submission --inputs inputs.jsonl --responses responses.jsonl --manifest manifest.json`. It checks format only.
7. **Send** `responses.jsonl` and `manifest.json` for each repetition. Nothing else.

## Scoring (maintainer)

`evaluate.py ingest --manifest`, then `verify` and `review` for each repetition, and `consistency` across them. See [dry-run.md](dry-run.md) and [harness.md](harness.md).

Change one thing at a time. The same package on different models shows what the model contributes; the same model with and without the package shows what the package contributes. Each is its own pinned configuration.

## What may not be testable

A package built for real operations may have no input for some parts of a case, for example who is permitted to run it or which channel the payer takes. Many packages pass unlisted columns through to the agent, so try that first. Checks the system still cannot receive go in the manifest's `not_applicable_checks`. They are still scored and never counted as passes, and the review lists them so a failure is read with that in mind.

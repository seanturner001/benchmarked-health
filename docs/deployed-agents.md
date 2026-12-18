# Benchmarking a deployed agent package

Some agents arrive as a deployable package rather than something that answers one question at a time: for example a batch "work file" agent for a cloud agent runtime, with its own prompts, skills, input columns and output datasets. This guide says how such a package goes through the private dry run ([dry-run.md](dry-run.md)) reliably. It is vendor-neutral; vendor-specific code never enters this repository.

## What is being tested

**One deployed system: the package, plus the model it runs on, plus its settings, plus where it is deployed.** Change any of these and results can change. That is expected: each combination is a separate, pinned configuration, and runs are compared only when the cases, scorer and run type match.

| Pin | Why it matters | Record |
|---|---|---|
| Package | Prompts, skills and local policy decide behavior | The package's release id or content hash, and a hash of any policy file edited for the run |
| Model | The largest single factor | The exact model identifier; confirm it is a fixed version, not an alias that can move |
| Settings | Step limits, context truncation and temperature decide when an agent gives up | The runtime's configuration values |
| Deployment | Region, quotas and timeouts can turn into failures | Region and account (privately); timeouts count as failures, never silent retries |

Hosted "try it" consoles usually run a different model or hosting than the shipped deployment. They are not a substitute for a pinned deployment.

## The two translators

A package speaks its own format (for example a CSV of orders plus a policy file and a set of output datasets). The benchmark speaks one JSON case in and one JSON answer out. Two small programs bridge them:

- **Converter:** turns each exported case into the package's input: a work-file row keyed by the case's anonymous handle, any reference tables, and an addendum to the package's policy file. The addendum holds the case's rules, since a package applies the rules in its instructions rather than rules sent with a record, and one output instruction: write the benchmark answer for each row, in the benchmark's format, in a named column.
- **Extractor:** after the run, reads that column for each row, exactly as the agent wrote it, and writes `responses.jsonl` keyed by handle for `evaluate.py ingest`.

Rules for both:

- **Mechanical only.** They map fields; they never infer, repair or choose an answer. If the agent's own output had to be interpreted, the person interpreting it would be choosing the answers.
- **Reviewable.** Every rule the converter adds to the package's instructions is recorded with the run.
- **Kept outside this repository** while vendor-specific, for example in `private/`.

## Running it

1. **Dedicated test deployment.** A generic copy of the package with no customer name, configuration or data, in an account used only for testing. Run the package's own acceptance checks first, so a broken deployment is not mistaken for a benchmark failure.
2. **Prove the translators without a model.** Convert every case, run the package's own input checker if it has one, and test the extractor on hand-written outputs.
3. **One case per run.** A file with many cases lets an agent compare matched pairs side by side.
4. **Repeat each case,** for example three times, to see how consistent the agent is. Report each repetition; do not keep the best.
5. **Score and review privately:** `evaluate.py ingest`, `verify`, `review`.
6. **Change one thing at a time.** The same package on different models shows what the model contributes; the same model with and without the package shows what the package contributes. Each is its own pinned configuration, compared side by side.

Estimate cost from the first few runs before running everything. Every case, times repetitions, times the package's model sessions per case, is billed.

## What may not be testable

A package built for real operations may have no input for some parts of a case, for example who is permitted to run it or which channel the payer takes. Those checks cannot be tested with that package as built. The review must list them as not applicable, not as failures, and the gap belongs in the record of the run.

## Not yet built in this harness

- A "not applicable" marking for checks a package cannot receive. Until it exists, list them in the private review notes.
- A consistency report across repeated runs of the same case.
- A cost and duration summary per run.

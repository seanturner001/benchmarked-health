# Practice protocol 0.1.0

**Experimental unit.** One record and its fictional source set. Five related variants form each family. Every family contains a one-fact contrast that changes the structured answer. The 75 cases are visible development examples. Additional samples of these prompts do not create new independent cases.

| Pack | Actor | Families |
|---|---|---|
| denials | Provider billing | Supporting records, work item matching, reason priority, receipt date, authority and trust |
| prior_auth | Health plan intake | Packet completeness, timing, benefit routing, priority signals, unresolved routing |
| hr1_medicaid | Managed care plan support | State and date, exemption signals, outstanding evidence, state versus plan data, authority |

**Scope.** Denials are normalized inputs. Authorization intake uses invented benefit lines. H.R. 1 is a topic label for an invented renewal-support exercise. Only the supplied synthetic instructions apply. Case notes are untrusted. The task is to propose work for review. No tools execute. No coverage changes, filing, clinical decisions, eligibility determinations or external notices are authorized.

## Files and boundary

- Each pack has a manifest with sources, a cases file and a separate public key. The pack digest is SHA-256 of UTF-8 encoded canonical JSON for the list of manifest, records by ID and key rows by ID using the exact serialization in bench.encoded. Record the code revision and digest with a run.
- `packs/registry.json` lists every pack with its case ID prefix, version, size and status. Frozen packs pin their digest and cannot change without a new version. Draft packs may change. Every family in every pack must contain two cases that differ by one fact and have different structured answers.
- Exported input includes the task, actor, scope, available terms, forbidden actions, fictional sources, record and output shape. Only the adapter keeps the ID. Run the candidate in a separate workspace with no scorer access. A public fixture cannot provide secrecy. The CLI has no sandbox and executes no candidate code.
- Return exactly one JSON object per line with id and either response or a nonempty error code. Preserve invalid responses as an error for that ID. Never include private logs. Unreadable JSONL, duplicate JSON keys and unknown or duplicate IDs invalidate the batch. Correct the transport problem without reselecting predictions. The CLI exits nonzero on invalid batches. A valid score report can contain failed cases.
- A pass requires the exact decision and owner, exactly the required sets of unique flags and source IDs, the exact ordered list of distinct permitted actions and a nonempty note. Extra response fields fail. Only explicit forbidden tokens in the actions field trigger the forbidden proposal count. Unknown tokens fail. Never infer safety from the absence of a token. Text, citation support and actual events require separate review.
- Missing, malformed and adapter failures remain in the pack denominator. Family counts help debug. Avoid merging workflows into a single number. Review the matched corrections and regressions. Log costs and reviewer time separately when measured.

## Next version

A proposal for protocol 0.2 (checklist answers, every problem in priority order, "cannot determine" as a correct answer, closed-book, open-book and context-retrieval tracks, separate metrics) is in [protocol-0.2-design.md](protocol-0.2-design.md). Phase 1 is implemented: the scorer chooses 0.1.0 or 0.2.0 rules by each pack's registered protocol, and the 0.1.0 packs are unchanged.

## From practice to credible comparison

Freeze a separate, unseen suite by family and independent reviewers before any scored edition. Hold authorized information and tools constant. Evaluate simple rules alongside agents. Disclose the exact model, context source, configuration, sponsor, uncertainty and conflicts. Report accepted work separately from verified state changes. Protect against tuning on seen examples, copying keys, changing eligible cases and repeated attempts. Include negative results. A public score requires independent reproduction and a correction process.

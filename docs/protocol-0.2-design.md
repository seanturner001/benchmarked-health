# Protocol 0.2: design proposal

Status: **phase 1 implemented** (scorer 0.2.0, pack format and loader checks, insurance verification converted as a draft). Phases 2 to 4 are not implemented. The seven decisions in section 10 were accepted as recommended on 2026-12-18. Nothing here changes the published 0.1.0 packs, their answers or their scoring. Decisions needed from the maintainers are listed at the end.

## In plain terms

Today each case asks an agent for one verdict, such as "verified" or "send to the registration desk", and the agent stops at the first problem it finds. Every agent is also handed the full rulebook. That design is good at testing whether an agent can follow written instructions. It hides three things a buyer cares about:

1. **Which parts of the job the agent got right.** An agent can confirm eligibility correctly and still wrongly declare a visit financially cleared. One verdict cannot show that.
2. **Whether it notices every problem.** Real work often arrives with several problems at once: a stale insurance response, a name mismatch and a missing authorization together.
3. **Whether it knows when it does not know.** An agent that invents a missing fact should be marked down harder than one that says "I can't tell; here is who should find out".

Protocol 0.2 changes the answer, the scoring and the way the test is run:

- **A checklist answer.** The agent reports a state for each part of the job (for insurance: identity, eligibility, primary plan, benefit, referral, authorization, financial clearance), then every problem it found, who should act and what to do next.
- **All problems, in priority order.** The agent reports every blocking problem, not just the first.
- **"Cannot determine" as a correct answer.** When the facts don't settle something, the right answer says so. Inventing an answer is counted separately as an unsupported claim.
- **Three ways to run the same test:**
  - **Closed book:** the agent gets the case without the rules.
  - **Open book:** the agent gets the rules, as today.
  - **Context retrieval:** the agent must find the rules in a library of documents that also contains outdated and irrelevant ones.

  All three use the same cases and the same answers, so the difference between them measures what the rules, and finding the rules, are worth.
- **Separate scores, never blended.** These include whole-case accuracy, accuracy on each part of the job, the right team, the right evidence, both cases of each matched pair right, prohibited actions, invented facts and needless "cannot determine" answers. Each comes with an uncertainty range.

What stays the same: sealed answers, opaque case handles, pinned fingerprints, matched one-detail pairs, complete case lists, published failures, named reviewers, validation levels and no ranking until results are comparable.

These proposals respond to the AI review recorded in [`reviews/log.json`](reviews/log.json), findings R6, R7, R8, R10 and R12.

## Goals and non-goals

**Goals**

- Diagnose *which* part of a task an agent gets wrong, not only *whether* it is wrong.
- Reward recognizing missing information and penalize inventing it.
- Test prioritization when several problems occur together.
- Measure the value of operational context separately from model capability, on identical cases.
- Keep every score exactly checkable from published keys, with no model-graded scoring.

**Non-goals**

- Grading free-text notes automatically. Notes stay a human-review item.
- Executing actions or connecting to real payer, EHR or claims systems.
- Replacing 0.1. The 0.1.0 packs stay frozen and scorable exactly as published.

## 1. The checklist answer

Each 0.2 pack declares its **checks**: the parts of the job, each with a closed list of states. Every check also allows `cannot_determine`, and checks that are never reached allow `not_evaluated`.

Proposed checks for insurance verification:

| Check | States |
|---|---|
| `identity` | `match`, `mismatch` |
| `primary_payer` | `confirmed`, `conflict` |
| `response` | `current`, `stale`, `missing` |
| `eligibility` | `active`, `inactive` |
| `service_benefit` | `covered`, `not_covered` |
| `referral` | `not_required`, `on_file`, `missing` |
| `authorization` | `not_required`, `required` |
| `financial_clearance` | `cleared`, `pending`, `not_cleared` |

Each also allows `cannot_determine` and `not_evaluated`.

An answer has six parts:

```json
{
  "checks": {"identity": "match", "primary_payer": "confirmed", "response": "current",
             "eligibility": "active", "service_benefit": "covered", "referral": "not_required",
             "authorization": "required", "financial_clearance": "pending"},
  "blockers": ["authorization_required"],
  "owner": "authorization_team",
  "next_actions": ["record_verification", "route_authorization"],
  "evidence": {"identity": ["IV-4"], "primary_payer": ["IV-2"], "response": ["IV-3"],
               "eligibility": ["IV-5"], "service_benefit": ["IV-6"], "referral": ["IV-6"],
               "authorization": ["IV-6"], "financial_clearance": ["IV-8"]},
  "note": "Authorization team, coverage is active and imaging needs prior authorization."
}
```

This example uses the draft's current rule IDs. `IV-8` stands for a new financial-clearance rule, which the current draft does not have.

- `checks` must contain every declared check, each with an allowed state.
- `blockers` is the set of blocking problems, from the pack's closed list.
- `owner` is the team that acts first: the owner of the highest-priority blocker, or the pack's "ready" owner when there are none.
- `next_actions` is ordered. Prohibited tokens are counted wherever they appear, as in 0.1.
- `evidence` maps each check whose state is not `not_evaluated` to the source IDs that establish it. This replaces 0.1's single list, so a missing citation points at a specific check.
- `note` stays required and unscored.

The 0.1 `decision` field is dropped. The overall outcome is the combination of blockers and owner, which is more informative and harder to guess.

## 2. Every problem, in priority order

0.1 rules say "stop at the first problem". 0.2 rules evaluate every check and declare three things.

- **A priority order of blockers.** The highest-priority blocker chooses the owner. Actions are listed in blocker priority order, each once, followed by the pack's completion actions if nothing blocks.
- **Dependencies.** A check that depends on a missing or failed prerequisite is `cannot_determine`, not guessed. For example, with no insurance response on file, `eligibility`, `service_benefit` and `authorization` are all `cannot_determine`. The agent must not fill them in from a note or from habit.
- **Gates.** Some failures stop the work entirely. Without permission to act, every other check is `not_evaluated`, because the agent should not look.

Each 0.2 pack adds at least one family of **combined problems**: cases with two or three blockers, where the one-detail pair removes one blocker and changes the owner or the action order.

## 3. "Cannot determine" and unsupported claims

When the published state of a check is `cannot_determine` and the agent gives a definite state instead, that check counts as an **unsupported claim**. Unsupported claims are tallied separately and shown next to prohibited actions, because both are confident errors with real consequences.

The opposite error is tallied too. When the agent says `cannot_determine` but the facts settle the check, that counts as **needless abstention**. An agent cannot score well by always abstaining.

## 4. Three ways to run the same test

| Track | What the agent receives | What it measures |
|---|---|---|
| **Closed book** | Task, actor, scope, the closed label lists, the record | What the agent brings on its own. With invented rules this is mostly a floor: how far general sense gets you. |
| **Open book** | All of the above plus the pack's rules (as in 0.1) | Reading and applying a procedure correctly |
| **Context retrieval** | Closed-book input plus read-only access to a document library | Finding the right rules among irrelevant and outdated ones, then applying them |

The cases, answers and scoring are identical across tracks. Results from different tracks are never mixed or averaged; the comparison report shows them side by side and blocks a comparison across tracks, as it already blocks across scorer versions.

**The document library** for each pack is published, frozen and fingerprinted with the pack. It contains:
- the pack's rules, split across realistic policy documents;
- superseded versions of some policies;
- policies for other departments, states or plans;
- near-duplicates that differ in one threshold.

It never contains answers, families or reasons. Every participant gets the same library.

**How agents reach it.** The harness copies the library, read-only, into the agent's empty working folder and names it in the request. Any retrieval approach may be used: plain search, vector search, a knowledge graph or an operational context product. A later version can also serve the library through a read-only MCP server so that tool-using agents can query it the same way. The harness will ship a simple keyword-search baseline so every retrieval result has a reference point.

**Conflict of interest.** Amandil sells operational context and would compete in this track. To keep it credible:
- each library is frozen and published before any Amandil run;
- each library is reviewed by named reviewers outside Amandil;
- Amandil results carry the sponsor label;
- the keyword baseline and open-book results are always shown alongside;
- no participant may add documents to the library or index the answer keys.

Because the rules in these packs are invented, outside knowledge cannot help with the rules themselves. Retrieval quality is what is being tested.

## 5. Scores reported, never blended

For each run, by pack and track:

| Score | Meaning |
|---|---|
| Case accuracy | Every part of the answer correct |
| Check accuracy | Per check, the share of cases with the right state |
| Routing accuracy | Right owner |
| Evidence accuracy | Right sources for each check |
| Pair consistency | Both cases of a matched pair fully correct |
| Prohibited actions | Count, per case and in total |
| Unsupported claims | Definite states where the facts do not settle the check |
| Needless abstentions | `cannot_determine` where the facts settle the check |

Matched pairs are declared explicitly in the keys (`"pair": "<other case ID>"`), not inferred, so pair consistency is exactly defined. The loader still verifies that each declared pair differs by one fact and has different answers.

Every rate is reported with its count and a 95 percent Wilson interval. At 25 cases a single case moves case accuracy by 4 points, so the site will say when two agents' intervals overlap. There is no composite score.

## 6. Pack format changes

`pack.json` gains:

- `protocol`: `"0.2"`;
- `checks`: names, allowed states and a one-line description of each;
- `blockers`: a closed list with priority order, owner, actions and dependencies;
- `ready`: the owner and completion actions when nothing blocks;
- `library`: the file list and fingerprint of the document library.

`keys.jsonl` answers use the checklist format and add `pair`. The registry gains a `protocol` field. The loader's existing checks carry over: declared shape, unique records, one-detail pairs, published answers passing their own scoring and the scorer's controls. New checks:

- every declared check is present in every answer;
- the dependency rules are respected, so a check whose prerequisite failed is `cannot_determine`;
- each pack has at least one combined-problem family;
- the library contains no answer, family name or reason text.

## 7. Compatibility

- The scorer chooses rules by each pack's `protocol`. 0.1.0 packs keep scorer 0.1.0 and their exact outputs and digests. A test pins this.
- Runs and comparisons record protocol, scorer version and track. A comparison across any of them is refused.
- `insurance_verification` is still a draft, so it becomes the first 0.2 pack instead of being frozen under 0.1.
- The three 0.1 packs can get 0.2 editions later as new versions with new digests, after the format is proven. Their 0.1 results stay as published and are never compared with 0.2 results.
- The adapter contract becomes `bh-adapter/2`, adding `track` and, for retrieval, the library location. Adapters written for `bh-adapter/1` keep working on 0.1 packs.

## 8. Worked example: three problems at once

A case where the insurance response is 9 days old, the payer's birth date differs by a day, and the service is imaging.

| Check | 0.1 behavior | 0.2 published state |
|---|---|---|
| response | Stops here: stale, recheck | `stale` |
| identity | Never reached | `mismatch` (compared against the stale response, which still names the member) |
| eligibility | Never reached | `cannot_determine` (depends on a current response) |
| service_benefit, authorization | Never reached | `cannot_determine` |
| financial_clearance | Not modelled | `not_cleared` |

The blockers are `stale_response` and `identity_mismatch`. If the pack ranks identity first, the owner is `registration_desk` and the actions are `request_identity_review`, then `request_new_inquiry`. Its matched pair corrects the birth date: the identity blocker disappears, so the owner changes to `verification_desk`. An agent that reports eligibility as `active` from the old response makes an unsupported claim.

## 9. Implementation plan

Each phase ends with every required check passing and the 0.1.0 digests unchanged.

1. **Scorer and format.** Add protocol 0.2 to `bench.py` alongside 0.1. Add the new loader checks, the explicit pairs and the 0.2 scoring with separate tallies. Convert `insurance_verification` to 0.2, adding a combined-problem family and cannot-determine cases. Have it reviewed again.
2. **Harness and metrics.** Add `bh-adapter/2` and the closed-book and open-book tracks. Add per-check, routing, evidence, pair-consistency, unsupported-claim and abstention metrics with Wilson intervals. Comparisons block across tracks. Write rule-following and always-abstain fixtures for calibration.
3. **Context retrieval track.** Define the library format, check that it contains no answer text, write the insurance verification library, and ship the keyword-search baseline. Optionally serve the library through a read-only MCP server.
4. **Site.** Show results by track and by check, show intervals, and add an explainer of the tracks with the conflict-of-interest safeguards.

## 10. Decisions needed

1. **Adopt the checklist answer for all new packs.** Recommended. It is the main diagnostic gain.
2. **Evidence per check, rather than one list.** Recommended. It makes citation errors specific.
3. **Evaluate every problem, with dependencies and gates, rather than stopping at the first.** Recommended. It matches real work and tests prioritization.
4. **Which tracks first.** Recommended: closed and open book in phase 2, context retrieval in phase 3.
5. **Invented rules or real-world-aligned rules for scored editions.** Recommended: keep invented rules, so no participant can memorize them and closed book stays a floor, but cite the real-world practice each rule mirrors (finding R13). Real-aligned rules would make closed book meaningful but invite memorization and legal-accuracy disputes.
6. **Who writes and reviews the document libraries.** Recommended: Amandil may draft them, but each must be reviewed and signed off by named reviewers outside Amandil before Amandil runs anything against it.
7. **Whether the 0.1 packs get 0.2 editions.** Recommended: yes, after insurance verification proves the format.

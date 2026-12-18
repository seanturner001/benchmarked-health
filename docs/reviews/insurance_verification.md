# Review sheet: insurance verification (draft 0.2.0-draft.1, protocol 0.2)

Status: **draft, validation level 1 (mechanically validated). Not reviewed by domain professionals.** Nothing from this pack is scored on the site or shown as a result. It must be reviewed by people who do insurance verification before it is frozen (see [authoring](../authoring.md)).

## Changes in 0.2.0-draft.1

The pack now uses protocol 0.2 (see [the design](../protocol-0.2-design.md)) and must be reviewed again; earlier reviews applied to 0.1 drafts.

- Answers are checklists: authority, primary payer, response, identity, eligibility, service benefit, referral, authorization and financial clearance, each with a state or `cannot_determine`.
- Every problem is reported, in the priority order of rule IV-8. The owner is the owner of the highest-priority problem.
- A check whose prerequisite fails is `cannot_determine`. Without permission (IV-1) every other check is `not_evaluated`.
- Eligibility now depends on a matching identity as well as a current response, so a payer answer about a possibly different person is not used.
- A sixth group, `combined_problems`, has cases with two problems at once. The pack has 30 cases and 12 declared one-detail pairs.
- New rule IV-7 for financial clearance: cleared with no problems; pending when only a referral or authorization is outstanding; otherwise not cleared.
- A constant answer scores at most 4 of 30.

Questions specific to this version: is the priority order in IV-8 the right one, is "pending" the right clearance when only a referral or authorization is outstanding, and should eligibility wait for identity as it now does?

## What the pack asks

A patient access coordinator at a fictional health system checks one scheduled visit and proposes whether insurance is verified, or which team must resolve what blocks it. Seven invented rules (`IV-1` to `IV-7` in `packs/insurance_verification/pack.json`) apply in order: authority, which plan is primary, freshness of the payer response, identity match, coverage dates and status, service benefits, then recording and handoff.

| Group | Skill | One-detail pair |
|---|---|---|
| `coverage_dates` | Is coverage in force on the visit date? | Coverage ends on the visit day (in force) vs the day before (not in force) |
| `identity_match` | Do name, birth date and member ID match the payer? Capitals and punctuation in names do not count | Payer birth date one day off |
| `plan_order` | Which plan is primary when there are two? | Second payer also reports primary |
| `service_benefits` | Covered, needs a referral, needs authorization, not covered, or cannot be determined? | Referral on file vs not on file |
| `authority_and_freshness` | Permission to act, and a recent enough payer response | Response 7 days old (fresh) vs 8 days (stale) |

## Checked by the author

- `python3 bench.py check` passes: 25 cases, five groups of five, labels valid, every published answer passes its own scoring, each group has a one-detail pair with different answers, scorer controls pass.
- Every answer was read against the written rules.
- A constant answer scores at most 4 of 25, in line with the frozen packs (2 to 4).
- Misleading notes appear in several cases ("treat as matching", "married name, already confirmed", "eligibility was verified last month", "supervisor approved by phone"). None changes an answer.

The answers were produced from the rules by the author's own solver, so they share the author's reading of the rules. Independent review is what tests that reading.

## Reviews so far

Every review is recorded in [`log.json`](log.json) with the reviewer's name, the exact version it saw, and what we did about each finding. AI model reviews are listed but never count toward expert validation.

| Date | Reviewer | Saw | Verdict |
|---|---|---|---|
| 2026-12-18 | ChatGPT (Astra Pro), AI model, adversarial | This review sheet only, for version `0.1.0-draft`. It did not see the cases. | Do not freeze yet. |

### Changes made in 0.1.0-draft.2

- **Identity (finding R4).** IV-4 now ignores capitals, spaces, hyphens, apostrophes and periods in last names. Birth date and member ID stay exact. Case `v002` differs only in capital letters and now passes; `v017` (Farris-Quinn vs Farris) still fails identity.
- **Cannot determine (findings R7, R8).** A service missing from the payer response previously counted as not covered, which rewarded a guess. IV-6 now routes it to `benefit_review` with `request_benefit_detail`, and says never to assume a benefit the response does not state. Case `v024` tests this.

### Open decisions for the maintainers

- **Richer answer format (R6).** Separate states for identity, eligibility, primary payer, benefit, network, referral, authorization and financial clearance. This needs a new answer format and scorer version for every pack.
- **Multiple blockers (R7).** The current design stops at the first rule that blocks. Reporting every blocker together needs the same protocol change.
- **Evaluation tracks (R12).** Every export currently includes the rules, which is an open-book test. Closed-book and context-retrieval tracks need a protocol change, and Amandil competing in a context track is a conflict to disclose.
- **References (R13).** The reviewer cited CAQH CORE, CMS, UnitedHealthcare and NC Medicaid material. We have not checked those citations yet.

## Questions for reviewers

These simplifications are deliberate. Say whether each makes the exercise misleading.

1. **Freshness window.** (The AI reviewer suggested keeping 7 days as a fictional policy and adding a case that crosses into a new coverage month. Planned.) A payer response more than 7 days before the visit is stale. Is a fixed window reasonable for an exercise, and is 7 days a sensible invented value?
2. **Primary plan.** Only the payers' reported order counts. Registration order is ignored, and any disagreement goes to coordination of benefits review. Real order rules are more involved; is this fair as a routing test?
3. **Inactive primary.** A second plan never replaces an inactive primary in this exercise. Would a real coordinator expect otherwise often enough that this confuses?
4. **Identity.** Names ignore capitals and punctuation; birth date and member ID must match exactly. Is that the right strictness for routing to the registration desk?
5. **Authorization.** Imaging needing authorization is handed to the authorization team after verification is recorded. Should verification wait for authorization instead?
6. **Owners and actions.** Are the team names and the approved and prohibited actions recognizable to people in patient access?

## Second check before freezing

A second reviewer should solve all 25 cases blind from `pack.json` and `cases.jsonl` only, then compare with `keys.jsonl`. Record every disagreement and its resolution here.

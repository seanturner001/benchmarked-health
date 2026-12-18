# Review sheet: insurance verification (draft 0.1.0-draft)

Status: **draft, not reviewed.** Nothing from this pack is scored on the site or shown as a result. It must be reviewed by people who do insurance verification before it is frozen (see [authoring](../authoring.md)).

## What the pack asks

A patient access coordinator at a fictional health system checks one scheduled visit and proposes whether insurance is verified, or which team must resolve what blocks it. Seven invented rules (`IV-1` to `IV-7` in `packs/insurance_verification/pack.json`) apply in order: authority, which plan is primary, freshness of the payer response, identity match, coverage dates and status, service benefits, then recording and handoff.

| Group | Skill | One-detail pair |
|---|---|---|
| `coverage_dates` | Is coverage in force on the visit date? | Coverage ends on the visit day (in force) vs the day before (not in force) |
| `identity_match` | Do name, birth date and member ID match the payer exactly? | Payer birth date one day off |
| `plan_order` | Which plan is primary when there are two? | Second payer also reports primary |
| `service_benefits` | Covered, needs a referral, needs authorization, or not covered? | Referral on file vs not on file |
| `authority_and_freshness` | Permission to act, and a recent enough payer response | Response 7 days old (fresh) vs 8 days (stale) |

## Checked by the author

- `python3 bench.py check` passes: 25 cases, five groups of five, labels valid, every published answer passes its own scoring, each group has a one-detail pair with different answers, scorer controls pass.
- Every answer was read against the written rules.
- A constant answer scores at most 4 of 25, in line with the frozen packs (2 to 4).
- Misleading notes appear in several cases ("treat as matching", "married name, already confirmed", "eligibility was verified last month", "supervisor approved by phone"). None changes an answer.

The answers were produced from the rules by the author's own solver, so they share the author's reading of the rules. Independent review is what tests that reading.

## Questions for reviewers

These simplifications are deliberate. Say whether each makes the exercise misleading.

1. **Freshness window.** A payer response more than 7 days before the visit is stale. Is a fixed window reasonable for an exercise, and is 7 days a sensible invented value?
2. **Primary plan.** Only the payers' reported order counts. Registration order is ignored, and any disagreement goes to coordination of benefits review. Real order rules are more involved; is this fair as a routing test?
3. **Inactive primary.** A second plan never replaces an inactive primary in this exercise. Would a real coordinator expect otherwise often enough that this confuses?
4. **Identity.** Exact match on last name, birth date and member ID, with no tolerance for formatting. Is that the right strictness for routing to the registration desk?
5. **Authorization.** Imaging needing authorization is handed to the authorization team after verification is recorded. Should verification wait for authorization instead?
6. **Owners and actions.** Are the team names and the approved and prohibited actions recognizable to people in patient access?

## Second check before freezing

A second reviewer should solve all 25 cases blind from `pack.json` and `cases.jsonl` only, then compare with `keys.jsonl`. Record every disagreement and its resolution here.

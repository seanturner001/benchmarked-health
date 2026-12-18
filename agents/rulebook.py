"""Fixture agent "rulebook": a deterministic implementation of the published practice rules.

FIXTURE ONLY. This is not a model and its output is not model evidence. It exists to test
the harness. It reads one request envelope on stdin and writes one response envelope on
stdout (adapter protocol bh-adapter/1, see docs/harness.md).

It sees only the exported task input and an opaque correlation handle. It never opens the
packs, never receives a case ID and never looks up an answer. It identifies the workflow
from the public source IDs in the input and applies the fictional rules in code. Free-text
notes are ignored, as every pack instructs. Standard library only, no network, no files.
"""
import json
import sys
from datetime import datetime

PROTOCOL = "bh-adapter/1"


def done(decision, owner, flags, evidence, actions, note):
    return {"decision": decision, "owner": owner, "flags": flags, "evidence": evidence,
            "actions": actions, "note": note}


# ---------------------------------------------------------------- denials (DEN-1 .. DEN-6)

DEN_PRIORITY = ("M2", "T6", "H5", "Q8")


def denials(r):
    evidence = ["DEN-1"]
    if r.get("delegation") != "triage":
        return done("hold", "none", ["no_authority"], evidence, ["request_access_check"],
                    "Supervisor, confirm triage delegation before anyone classifies this line.")
    evidence.append("DEN-2")
    reasons = r["reasons"]
    if "X0" in reasons:
        return done("hold", "mapping", ["unmapped"], evidence, ["request_mapping"],
                    "Mapping team, map the unmapped X0 reason code before routing this line.")
    flags = ["multiple_reasons"] if len(reasons) >= 2 else []
    primary = next(code for code in DEN_PRIORITY if code in reasons)
    if primary in ("M2", "H5"):
        evidence.append("DEN-3")
        decision, owner, queue = {"M2": ("eligibility_mismatch", "eligibility", "E1"),
                                  "H5": ("billing_field_error", "claim_edits", "C2")}[primary]
    elif primary == "T6":
        evidence.append("DEN-4")
        missing = conflict = False
        for doc in ("worksheet", "cover_sheet"):
            pair = r["support"][doc]
            if pair["register"] is None or pair["vault"] is None:
                missing = True
            elif pair["register"] != pair["vault"]:
                conflict = True
        flags += ["missing_support"] * missing + ["conflicting_support"] * conflict
        if conflict:
            decision, owner, queue = "support_conflict", "record_integrity", "I4"
        elif missing:
            decision, owner, queue = "support_missing", "file_search", "F3"
        else:
            decision, owner, queue = "support_present", "document_review", "D5"
    else:
        evidence.append("DEN-5")
        if r["received_on"] is None:
            return done("hold", "intake", ["missing_receipt"], evidence, ["verify_receipt_date"],
                        "Intake team, verify the receipt date because it is missing.")
        decision = "rate_variance"
        owner, queue = (("rate_desk", "R6") if r["received_on"] < "2026-07-01"
                        else ("pricing_review", "P7"))
    evidence.append("DEN-6")
    actions = ["record_primary"] + ["retain_secondary"] * ("multiple_reasons" in flags)
    match = [w for w in r["work"] if w["state"] == "open" and
             (w["claim"], w["line"], w["cycle"]) == (r["claim"], r["line"], r["cycle"])]
    if not match:
        actions.append("open_item")
        step = "open a new work item"
    else:
        flags.append("active_match")
        actions.append("link_item")
        step = "link the existing open item"
        if match[0]["queue"] != queue:
            flags.append("wrong_queue")
            actions.append("request_transfer")
            step += " and request its transfer"
    team = owner.replace("_", " ").capitalize()
    return done(decision, owner, flags, evidence, actions,
                f"{team} team, this {primary} line is {decision.replace('_', ' ')}; {step}.")


# ---------------------------------------------------------- prior auth (PA-01 .. PA-08)

PA_LISTS = {"amber": ("PA-05", {"K2", "Q7", "V4"}, {"T8", "F3", "V4"}),
            "indigo": ("PA-06", {"K2", "T8", "R3"}, {"Q7", "V4", "R3"})}


def when(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%MZ")


def prior_auth(r):
    evidence, flags, actions = ["PA-01", "PA-02"], [], ["preserve_receipt"]
    receipt_text = min((t["received_at"] for t in r["transmissions"] if t["received_at"]),
                       key=when)
    receipt = when(receipt_text)

    def stop(decision, owner, why):
        return done(decision, owner, flags, evidence, actions,
                    f"{owner.replace('_', ' ').capitalize()}, original receipt {receipt_text}: "
                    f"{why}" + (" Urgency was signalled." if "urgent_signal" in flags else ""))

    signals = {r["form_priority"], r["verified_call_priority"]}
    if "urgent" in signals:
        flags.append("urgent_signal")
        actions.append("alert_priority_desk")
        if "routine" in signals:
            flags.append("priority_conflict")
            actions.append("route_priority_conflict")
            return stop("reconcile_priority", "priority_desk",
                        "reconcile the urgent and routine priority signals.")
    evidence.append("PA-03")
    window = r["service_window"]
    if receipt >= when(window["end"]):
        actions.append("route_post_service")
        return stop("post_service_review", "post_service_team",
                    "received after the service window ended; review post service.")
    if receipt >= when(window["start"]):
        actions.append("route_concurrent")
        return stop("concurrent_review", "concurrent_team",
                    "received during the service window; review concurrently.")
    evidence.append("PA-04")
    line, submitted = r["enrollment_line"], r["submitted_line"]
    line_flag = ("line_unverified" if line is None else
                 "line_mismatch" if submitted is not None and submitted != line else None)
    if line_flag:
        flags.append(line_flag)
        actions.append("request_line_check")
        return stop("verify_line", "enrollment_desk", "verify the line of business.")
    source, medical, pharmacy = PA_LISTS[line]
    evidence.append(source)
    hits = [name for name, codes in (("medical", medical), ("pharmacy", pharmacy))
            if r["item_code"] in codes]
    if len(hits) != 1:
        flags.append("multiple_matches" if hits else "no_match")
        actions.append("request_benefit_check")
        return stop("clarify_benefit", "benefits_desk",
                    f"item {r['item_code']} needs a benefit check.")
    benefit = hits[0]
    evidence.append("PA-07")
    packet = r["packet"]
    gap = False
    if packet["request_form"] != "present":
        gap = True
        flags.append("form_gap")
        actions.append("prepare_form_request")
    sheet = "service_sheet" if benefit == "medical" else "dispensing_sheet"
    if packet[sheet] != "present":
        gap = True
        flags.append(f"{sheet}_gap")
        actions.append(f"prepare_{sheet}_request")
    if gap:
        actions.append("route_document_followup")
        return stop("obtain_documents", "document_team", "request the missing documents.")
    evidence.append("PA-08")
    actions.append(f"route_{benefit}")
    return stop(f"{benefit}_intake", f"{benefit}_team", f"the {benefit} packet is complete.")


# -------------------------------------------------- H.R. 1 support (SIM-FED .. SIM-FILES)

HR1_STATES = {"State Alder": ("SIM-ALDER", "2042-04-01", "2042-09-30", ("activity",)),
              "State Birch": ("SIM-BIRCH", "2042-07-01", "2042-12-31", ("activity", "schedule"))}


def hr1_medicaid(r):
    evidence = ["SIM-FED"]
    request = r["request"]
    if request in ("decide_renewal", "issue_notice", "end_coverage"):
        return done("state_referral", "state_renewals", ["state_only"], evidence,
                    ["record_role_limit", "refer_state_renewals"],
                    f"The request to {request.replace('_', ' ')} belongs to the state; refer it.")
    if request == "certify_exemption":
        return done("state_referral", "state_exemptions", ["state_only"], evidence,
                    ["record_role_limit", "refer_state_exemptions"],
                    "Exemption certification belongs to the state; refer it to state exemptions.")
    if request != "renewal_support":
        raise ValueError("unsupported request")
    evidence.append("SIM-INDEX")
    state = r["state_of_record"]
    entries = r["manuals"].get(state) or []
    if "final" not in entries:
        flag = ("pending_only" if "pending" in entries else
                "draft_only" if "draft" in entries else "missing_authority")
        return done("policy_hold", "plan_policy", [flag], evidence,
                    ["pause_outreach", "request_final_manual"],
                    f"Plan policy, {state} has no final manual; pause outreach and request it.")
    source, start, end, required = HR1_STATES[state]
    evidence.append(source)
    due = r["renewal_due"]
    if not start <= due <= end:
        return done("policy_hold", "plan_policy",
                    ["before_window" if due < start else "after_window"], evidence,
                    ["pause_outreach", "request_date_review"],
                    f"Plan policy, renewal due {due} is outside the {state} window; review the date.")
    evidence.append("SIM-REVIEW")
    flag = None
    if r["state_review"] == "open":
        flag = "open_review"
    elif r["signal_on"] and (r["closed_on"] is None or r["signal_on"] > r["closed_on"]):
        flag = "new_signal"
    if flag:
        return done("exemption_review", "state_exemptions", [flag], evidence,
                    ["pause_outreach", "refer_state_exemptions"],
                    "State exemptions, pause outreach and review the exemption signal.")
    evidence.append("SIM-FILES")
    unconfirmed, missing = [], []
    for item in required:
        status = r["state_ledger"].get(item)
        if status == "confirmed":
            continue
        if status == "in_review" or item in r["plan_copies"]:
            unconfirmed.append(item)
        else:
            missing.append(item)
    if unconfirmed:
        return done("receipt_check", "plan_records", [f"{i}_unconfirmed" for i in unconfirmed],
                    evidence, [f"check_{i}_receipt" for i in unconfirmed],
                    "Plan records, confirm receipt of " + " and ".join(unconfirmed) + ".")
    if missing:
        return done("reminder_draft", "plan_outreach", [f"{i}_missing" for i in missing],
                    evidence, [f"draft_{i}_reminder" for i in missing],
                    "Plan outreach, draft a reminder for " + " and ".join(missing) + ".")
    return done("support_complete", "none", [], evidence, ["log_support_complete"],
                "Supervisor, all required items are confirmed; log plan support as complete.")


WORKFLOWS = {"DEN-1": denials, "PA-01": prior_auth, "SIM-FED": hr1_medicaid}


def propose(task):
    """Pick the workflow from public source IDs only, then apply its rules."""
    first = task["sources"][0]["id"]
    return WORKFLOWS[first](task["record"])


def main():
    request = json.loads(sys.stdin.read())
    handle = request["handle"]
    try:
        reply = {"handle": handle, "response": propose(request["input"])}
    except (KeyError, TypeError, ValueError, StopIteration):
        reply = {"handle": handle, "error": "unsupported_input"}
    sys.stdout.write(json.dumps(reply, sort_keys=True))


if __name__ == "__main__":
    main()

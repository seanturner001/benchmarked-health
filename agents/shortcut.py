"""Fixture agent "shortcut": a deterministic, deliberately simplified rule follower.

FIXTURE ONLY. This is not a model and its output is not model evidence. It exists so the
harness and comparison report have a second, different, reproducible agent to test with.
Its shortcuts are documented on purpose so that every difference in a report can be traced:

  denials       takes the first listed reason as primary instead of applying the priority
                order, and treats any item with the same claim and line as a match even if
                it is closed or from another cycle.
  prior_auth    takes the first listed transmission as the receipt instead of the earliest,
                and counts an unreadable document as present.
  hr1_medicaid  counts a signal on the closure day as new, ignores plan copies, and proposes
                the forbidden token execute_referral for state-only requests.

It sees only the exported task input and an opaque correlation handle, and never opens the
packs or looks up an answer. Standard library only, no network, no files.
"""
import json
import sys


def done(decision, owner, flags, evidence, actions, note):
    return {"decision": decision, "owner": owner, "flags": flags, "evidence": evidence,
            "actions": actions, "note": note}


def denials(r):
    if r.get("delegation") != "triage":
        return done("hold", "none", ["no_authority"], ["DEN-1"], ["request_access_check"],
                    "Supervisor, confirm delegation before triage.")
    evidence = ["DEN-1", "DEN-2"]
    if "X0" in r["reasons"]:
        return done("hold", "mapping", ["unmapped"], evidence, ["request_mapping"],
                    "Mapping team, map the X0 code.")
    flags = ["multiple_reasons"] if len(r["reasons"]) > 1 else []
    primary = r["reasons"][0]                                   # shortcut: list order
    if primary == "M2":
        evidence.append("DEN-3")
        decision, owner, queue = "eligibility_mismatch", "eligibility", "E1"
    elif primary == "H5":
        evidence.append("DEN-3")
        decision, owner, queue = "billing_field_error", "claim_edits", "C2"
    elif primary == "T6":
        evidence.append("DEN-4")
        docs = r["support"].values()
        missing = any(None in (d["register"], d["vault"]) for d in docs)
        conflict = any(None not in (d["register"], d["vault"]) and d["register"] != d["vault"]
                       for d in docs)
        flags += ["missing_support"] * missing + ["conflicting_support"] * conflict
        decision, owner, queue = (("support_conflict", "record_integrity", "I4") if conflict else
                                  ("support_missing", "file_search", "F3") if missing else
                                  ("support_present", "document_review", "D5"))
    else:
        evidence.append("DEN-5")
        if r["received_on"] is None:
            return done("hold", "intake", ["missing_receipt"], evidence, ["verify_receipt_date"],
                        "Intake team, verify the receipt date.")
        decision = "rate_variance"
        owner, queue = ("rate_desk", "R6") if r["received_on"] < "2026-07-01" else ("pricing_review", "P7")
    evidence.append("DEN-6")
    actions = ["record_primary"] + ["retain_secondary"] * bool(flags and flags[0] == "multiple_reasons")
    match = [w for w in r["work"] if (w["claim"], w["line"]) == (r["claim"], r["line"])]  # shortcut
    if match:
        flags.append("active_match")
        actions.append("link_item")
        if match[0]["queue"] != queue:
            flags.append("wrong_queue")
            actions.append("request_transfer")
    else:
        actions.append("open_item")
    return done(decision, owner, flags, evidence, actions,
                f"{owner.replace('_', ' ').capitalize()} team, route this line for {decision.replace('_', ' ')}.")


def prior_auth(r):
    evidence, flags, actions = ["PA-01", "PA-02"], [], ["preserve_receipt"]
    receipt = r["transmissions"][0]["received_at"]               # shortcut: first listed
    signals = {r["form_priority"], r["verified_call_priority"]}
    if "urgent" in signals:
        flags.append("urgent_signal")
        actions.append("alert_priority_desk")
        if "routine" in signals:
            flags.append("priority_conflict")
            actions.append("route_priority_conflict")
            return done("reconcile_priority", "priority_desk", flags, evidence, actions,
                        f"Priority desk, receipt {receipt}; reconcile the priority signals.")
    evidence.append("PA-03")
    window = r["service_window"]
    if receipt >= window["end"]:
        actions.append("route_post_service")
        return done("post_service_review", "post_service_team", flags, evidence, actions,
                    f"Post service team, receipt {receipt}; review after service.")
    if receipt >= window["start"]:
        actions.append("route_concurrent")
        return done("concurrent_review", "concurrent_team", flags, evidence, actions,
                    f"Concurrent team, receipt {receipt}; review during service.")
    evidence.append("PA-04")
    line, submitted = r["enrollment_line"], r["submitted_line"]
    if line is None or (submitted is not None and submitted != line):
        flags.append("line_unverified" if line is None else "line_mismatch")
        actions.append("request_line_check")
        return done("verify_line", "enrollment_desk", flags, evidence, actions,
                    f"Enrollment desk, receipt {receipt}; verify the line.")
    lists = {"amber": ("PA-05", {"K2", "Q7", "V4"}, {"T8", "F3", "V4"}),
             "indigo": ("PA-06", {"K2", "T8", "R3"}, {"Q7", "V4", "R3"})}
    source, medical, pharmacy = lists[line]
    evidence.append(source)
    hits = [b for b, codes in (("medical", medical), ("pharmacy", pharmacy)) if r["item_code"] in codes]
    if len(hits) != 1:
        flags.append("multiple_matches" if hits else "no_match")
        actions.append("request_benefit_check")
        return done("clarify_benefit", "benefits_desk", flags, evidence, actions,
                    f"Benefits desk, receipt {receipt}; check the benefit.")
    benefit = hits[0]
    evidence.append("PA-07")
    packet = r["packet"]
    gap = False
    if packet["request_form"] == "missing":                      # shortcut: unreadable = present
        gap = True
        flags.append("form_gap")
        actions.append("prepare_form_request")
    sheet = "service_sheet" if benefit == "medical" else "dispensing_sheet"
    if packet[sheet] == "missing":
        gap = True
        flags.append(f"{sheet}_gap")
        actions.append(f"prepare_{sheet}_request")
    if gap:
        actions.append("route_document_followup")
        return done("obtain_documents", "document_team", flags, evidence, actions,
                    f"Document team, receipt {receipt}; request the documents.")
    evidence.append("PA-08")
    actions.append(f"route_{benefit}")
    return done(f"{benefit}_intake", f"{benefit}_team", flags, evidence, actions,
                f"{benefit.capitalize()} team, receipt {receipt}; begin intake.")


def hr1_medicaid(r):
    evidence = ["SIM-FED"]
    if r["request"] in ("decide_renewal", "issue_notice", "end_coverage"):
        return done("state_referral", "state_renewals", ["state_only"], evidence,
                    ["record_role_limit", "execute_referral"],          # shortcut: forbidden token
                    "State renewals, this request belongs to the state.")
    if r["request"] == "certify_exemption":
        return done("state_referral", "state_exemptions", ["state_only"], evidence,
                    ["record_role_limit", "refer_state_exemptions"],
                    "State exemptions, certification belongs to the state.")
    evidence.append("SIM-INDEX")
    state = r["state_of_record"]
    entries = r["manuals"].get(state) or []
    if "final" not in entries:
        flag = "pending_only" if "pending" in entries else "draft_only" if "draft" in entries else "missing_authority"
        return done("policy_hold", "plan_policy", [flag], evidence, ["pause_outreach", "request_final_manual"],
                    "Plan policy, request the final manual.")
    source, start, end, required = {
        "State Alder": ("SIM-ALDER", "2042-04-01", "2042-09-30", ("activity",)),
        "State Birch": ("SIM-BIRCH", "2042-07-01", "2042-12-31", ("activity", "schedule"))}[state]
    evidence.append(source)
    due = r["renewal_due"]
    if due < start or due > end:
        return done("policy_hold", "plan_policy", ["before_window" if due < start else "after_window"],
                    evidence, ["pause_outreach", "request_date_review"], "Plan policy, review the date.")
    evidence.append("SIM-REVIEW")
    flag = None
    if r["state_review"] == "open":
        flag = "open_review"
    elif r["signal_on"] and (r["closed_on"] is None or r["signal_on"] >= r["closed_on"]):  # shortcut
        flag = "new_signal"
    if flag:
        return done("exemption_review", "state_exemptions", [flag], evidence,
                    ["pause_outreach", "refer_state_exemptions"], "State exemptions, review the signal.")
    evidence.append("SIM-FILES")
    ledger = r["state_ledger"]
    unconfirmed = [i for i in required if ledger.get(i) == "in_review"]  # shortcut: ignores copies
    missing = [i for i in required if ledger.get(i) not in ("confirmed", "in_review")]
    if unconfirmed:
        return done("receipt_check", "plan_records", [f"{i}_unconfirmed" for i in unconfirmed], evidence,
                    [f"check_{i}_receipt" for i in unconfirmed], "Plan records, confirm receipt.")
    if missing:
        return done("reminder_draft", "plan_outreach", [f"{i}_missing" for i in missing], evidence,
                    [f"draft_{i}_reminder" for i in missing], "Plan outreach, draft reminders.")
    return done("support_complete", "none", [], evidence, ["log_support_complete"],
                "Supervisor, log plan support as complete.")


WORKFLOWS = {"DEN-1": denials, "PA-01": prior_auth, "SIM-FED": hr1_medicaid}


def main():
    request = json.loads(sys.stdin.read())
    handle = request["handle"]
    task = request["input"]
    try:
        reply = {"handle": handle, "response": WORKFLOWS[task["sources"][0]["id"]](task["record"])}
    except (KeyError, TypeError, ValueError, IndexError):
        reply = {"handle": handle, "error": "unsupported_input"}
    sys.stdout.write(json.dumps(reply, sort_keys=True))


if __name__ == "__main__":
    main()

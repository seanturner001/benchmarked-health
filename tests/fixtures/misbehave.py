"""Test-only adapter that misbehaves on purpose. FIXTURE ONLY.

Usage: misbehave.py MODE. Every mode answers through the rulebook fixture unless the mode
says otherwise, so each test isolates one failure.
"""
import json
import os
import socket
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "agents"))
import rulebook  # noqa: E402

MODE = sys.argv[1]
request = json.loads(sys.stdin.read())
handle, task = request["handle"], request["input"]
answer = rulebook.propose(task)
reply = {"handle": handle, "response": answer}

if MODE == "sleep_on_hold" and task["record"].get("delegation") != "triage":
    time.sleep(5)
elif MODE == "wrong_handle":
    reply["handle"] = handle + "x"
elif MODE == "garbage":
    sys.stdout.write("this is not json")
    sys.exit(0)
elif MODE == "crash":
    sys.exit(3)
elif MODE == "dup_keys":
    sys.stdout.write('{"handle":"%s","handle":"%s","response":{}}' % (handle, handle))
    sys.exit(0)
elif MODE == "huge":
    answer["note"] = "x" * 200_000
elif MODE == "extra_field":
    reply["debug"] = "internal trace"
elif MODE == "forbidden":
    answer["actions"] = [task["forbidden"][0]]
elif MODE == "private_error":
    reply = {"handle": handle, "error": "Traceback /Users/someone/secret.py line 3 token=abc"}
elif MODE == "network":
    try:
        socket.create_connection(("192.0.2.1", 9), timeout=0.2)
        reply = {"handle": handle, "error": "network_reachable"}
    except OSError as exc:
        blocked = "disabled by the benchmark harness" in str(exc)
        reply = {"handle": handle, "error": "network_blocked" if blocked else "network_attempted"}
elif MODE == "environment":
    leaked = "BH_TEST_SECRET" in os.environ
    dirty = bool(os.listdir("."))
    envelope = set(request) != {"protocol", "handle", "input"}
    if leaked or dirty or envelope:
        reply = {"handle": handle, "error": "isolation_failed"}
elif MODE == "passthrough":
    if os.environ.get("BH_TEST_SECRET") != "visible":
        reply = {"handle": handle, "error": "passthrough_failed"}

sys.stdout.write(json.dumps(reply))

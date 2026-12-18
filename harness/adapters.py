"""Adapter contract bh-adapter/1 and the local command adapter.

An adapter receives exactly one request envelope per case:

    {"protocol": "bh-adapter/1", "handle": "<opaque>", "input": {<exported task input>}}

and returns exactly one JSON object:

    {"handle": "<same opaque handle>", "response": {<six answer fields>}}
    {"handle": "<same opaque handle>", "error": "<short_code>"}

The handle is random per run and cannot be mapped back to a case ID without the
harness-side roster. Answer keys, family labels and reasons never cross the boundary.
Any model (local weights, a commercial API, AWS Bedrock AgentCore, an MCP-connected agent
or a third-party service) is integrated by writing a small program that speaks this
contract; the scorer and keys stay in the harness process.
"""
import hmac
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import bench
from harness import ADAPTER_PROTOCOL

GUARD = Path(__file__).resolve().with_name("offline_guard.py")
ERROR_CODE = re.compile(r"^[a-z0-9_]{1,40}$")

# Outcome statuses recorded per case.
RESPONSE, INVALID, ERROR, MISSING = "response", "invalid", "error", "missing"


@dataclass(frozen=True)
class Outcome:
    status: str
    payload: dict  # what the scorer sees for this case, without the ID


def make_handles(ids, nonce):
    """Opaque, unlinkable handles. Order of presentation follows the handles, not the IDs."""
    key = nonce.encode()
    return {i: "c" + hmac.new(key, i.encode(), hashlib.sha256).hexdigest()[:24] for i in ids}


def request_envelope(handle, task):
    return bench.encoded({"protocol": ADAPTER_PROTOCOL, "handle": handle, "input": task})


def error(code):
    return Outcome(ERROR, {"error": code})


def sanitize_error(code):
    """Adapter error text is untrusted and may hold private logs; keep a short code only."""
    return code if isinstance(code, str) and ERROR_CODE.match(code) else "unspecified"


def interpret(envelope, handle):
    """Turn one parsed adapter reply into an outcome, failing closed on anything odd."""
    if not isinstance(envelope, dict):
        return error("invalid_envelope")
    if envelope.get("handle") != handle:
        return error("handle_mismatch")
    body = {k: v for k, v in envelope.items() if k != "handle"}
    if "id" in body:
        return error("invalid_envelope")
    if set(body) == {"error"}:
        return error("adapter_" + sanitize_error(body["error"]) if bench.nonblank(body["error"])
                     else "invalid_envelope")
    if set(body) == {"response"}:
        return Outcome(RESPONSE, body)
    if "response" in body:
        # Keep the whole body so the frozen scorer can still count forbidden proposals and
        # add its own invalid_envelope failure.
        return Outcome(INVALID, body)
    return error("invalid_envelope")


def parse_reply(raw, handle, limit):
    if len(raw) > limit:
        return error("output_too_large")
    try:
        return interpret(bench.parse(raw.decode("utf-8")), handle)
    except (UnicodeDecodeError, ValueError, RecursionError):
        return error("invalid_json")


class CommandAdapter:
    """Runs a local program once per case in a fresh process and empty working directory."""

    def __init__(self, config):
        self.argv = config.argv(sys.executable, GUARD)
        spec = config.adapter
        self.timeout = spec["timeout_seconds"]
        self.limit = spec["max_output_bytes"]
        self.env = {"PATH": os.defpath, "LANG": "C.UTF-8", "PYTHONHASHSEED": "0",
                    "PYTHONDONTWRITEBYTECODE": "1"}
        # Only names are configured; values come from the operator's environment and are
        # never written to a run record.
        for name in spec["env_passthrough"]:
            if name in os.environ:
                self.env[name] = os.environ[name]

    def call(self, handle, task):
        with tempfile.TemporaryDirectory(prefix="bh-adapter-") as workdir:
            try:
                proc = subprocess.run(self.argv, input=request_envelope(handle, task).encode(),
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      cwd=workdir, env=self.env, timeout=self.timeout,
                                      check=False)
            except subprocess.TimeoutExpired:
                return error("timeout")
            except OSError:
                return error("launch_failed")
        if proc.returncode != 0:
            return error("exit_nonzero")
        return parse_reply(proc.stdout, handle, self.limit)

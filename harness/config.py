"""Agent run configuration: a fixed, hashed declaration of what is being evaluated."""
import hashlib
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import bench
from harness import CONFIG_SCHEMA, CONTEXT_MODES, RESERVED_RUN_TYPES, RUN_TYPES

ADAPTER_KINDS = ("command", "file_exchange")
NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
ENV_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
TOP = ("schema", "agent", "run_type", "adapter", "context", "model", "scorer_version", "packs")


def require(ok, message):
    if not ok:
        raise ValueError(f"config: {message}")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(obj):
    return sha256_bytes(bench.encoded(obj).encode())


@dataclass(frozen=True)
class Config:
    raw: dict
    path: Path
    sha256: str

    @property
    def run_type(self):
        return self.raw["run_type"]

    @property
    def adapter(self):
        return self.raw["adapter"]

    def pinned_digest(self, pack):
        return self.raw["packs"].get(pack)

    def argv(self, python, guard):
        """Resolve the adapter command. Paths are relative to the config file."""
        command = list(self.adapter["command"])
        base = self.path.parent
        if command[0] == "{python}":
            script = str((base / command[1]).resolve())
            if self.adapter["network"] == "deny":
                return [python, "-I", str(guard), script, *command[2:]]
            return [python, "-I", script, *command[2:]]
        local = base / command[0]
        program = str(local.resolve()) if local.is_file() else command[0]
        return [program, *command[1:]]

    def adapter_files(self):
        """Hash every local file named in the command so a changed agent is detected."""
        digests = {}
        if self.adapter["kind"] != "command":
            return digests
        for part in self.adapter["command"]:
            candidate = self.path.parent / part
            if part != "{python}" and candidate.is_file():
                digests[part] = sha256_bytes(candidate.read_bytes())
        return dict(sorted(digests.items()))

    def network_enforcement(self):
        if self.adapter["kind"] != "command" or self.adapter["network"] == "allow":
            return "none"
        return ("python_socket_guard" if self.adapter["command"][0] == "{python}"
                else "declared_only")


def validate(raw):
    require(isinstance(raw, dict) and set(raw) == set(TOP), f"fields must be exactly {TOP}")
    require(raw["schema"] == CONFIG_SCHEMA, "unsupported schema")
    agent = raw["agent"]
    require(isinstance(agent, dict) and set(agent) == {"name", "version", "description"},
            "agent needs name, version and description")
    require(isinstance(agent["name"], str) and NAME.match(agent["name"]), "invalid agent name")
    require(bench.nonblank(agent["version"]) and bench.nonblank(agent["description"]),
            "agent version and description are required")
    run_type = raw["run_type"]
    require(run_type not in RESERVED_RUN_TYPES,
            "independent verification cannot be self-declared by a local run")
    require(run_type in RUN_TYPES, f"run_type must be one of {sorted(RUN_TYPES)}")
    model = raw["model"]
    if run_type == "fixture":
        require(model is None, "a fixture declares no model")
    else:
        require(isinstance(model, dict) and {"provider", "name", "snapshot"} <= set(model)
                and all(bench.nonblank(model[k]) for k in ("provider", "name", "snapshot")),
                "a model run must declare model provider, name and exact snapshot")
    context = raw["context"]
    require(isinstance(context, dict) and set(context) == {"mode", "provider", "corpus_sha256"},
            "context needs mode, provider and corpus_sha256")
    require(context["mode"] in CONTEXT_MODES, f"context mode must be one of {sorted(CONTEXT_MODES)}")
    if context["mode"] == "none":
        require(context["provider"] is None and context["corpus_sha256"] is None,
                "no-context runs declare no provider or corpus")
    else:
        require(bench.nonblank(context["provider"]), "context provider must be named")
    adapter = raw["adapter"]
    require(isinstance(adapter, dict) and adapter.get("kind") in ADAPTER_KINDS,
            f"adapter kind must be one of {ADAPTER_KINDS}")
    if adapter["kind"] == "command":
        require(set(adapter) == {"kind", "command", "timeout_seconds", "network",
                                 "max_output_bytes", "env_passthrough"},
                "command adapter fields are kind, command, timeout_seconds, network, "
                "max_output_bytes and env_passthrough")
        command = adapter["command"]
        require(isinstance(command, list) and command and all(map(bench.nonblank, command)),
                "command must be a nonempty list of strings")
        require(command[0] != "{python}" or len(command) >= 2, "{python} needs a script path")
        timeout = adapter["timeout_seconds"]
        require(isinstance(timeout, (int, float)) and not isinstance(timeout, bool)
                and 0 < timeout <= 600, "timeout_seconds must be in (0, 600]")
        require(adapter["network"] in ("deny", "allow"), "network must be deny or allow")
        size = adapter["max_output_bytes"]
        require(isinstance(size, int) and not isinstance(size, bool) and 0 < size <= 1 << 22,
                "max_output_bytes must be a positive integer up to 4 MiB")
        names = adapter["env_passthrough"]
        require(isinstance(names, list) and all(isinstance(n, str) and ENV_NAME.match(n)
                                                for n in names) and len(set(names)) == len(names),
                "env_passthrough must list distinct upper-case variable names")
        if run_type == "fixture":
            require(adapter["network"] == "deny" and not names,
                    "fixtures run offline with no passed-through environment")
    else:
        require(set(adapter) == {"kind"}, "file_exchange adapter has no other fields")
    require(raw["scorer_version"] == bench_scorer_version(), "scorer version differs from bench.py")
    packs = raw["packs"]
    require(isinstance(packs, dict) and packs and set(packs) <= set(bench.PACKS) and all(
        isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in packs.values()),
        "packs must pin SHA-256 digests for known packs")
    return raw


@lru_cache(maxsize=1)
def bench_scorer_version():
    """The scorer version is read from the frozen scorer's own report, not restated."""
    data = bench.load("denials")
    return bench.score(data, [])["scorer_version"]


def load_config(path):
    path = Path(path).resolve()
    raw = validate(bench.parse(path.read_text(encoding="utf-8")))
    return Config(raw=raw, path=path, sha256=fingerprint(raw))

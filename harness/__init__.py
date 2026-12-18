"""Model-agnostic evaluation harness for the synthetic practice packs.

The harness never changes how answers are scored: every score comes from bench.score with
the frozen 0.1.0 scorer. It adds controlled execution (adapters see only the exported
input and an opaque handle), fixed run manifests, verification and comparison reports.
Standard library only. No network access is required or used by the harness itself.
"""

HARNESS_VERSION = "0.1.0"
ADAPTER_PROTOCOL = "bh-adapter/1"
CONFIG_SCHEMA = "bh-agent-config/1"
RUN_SCHEMA = "bh-run/1"
COMPARISON_SCHEMA = "bh-comparison/1"

# Evidence status of a run. The harness can only ever produce the first two. Independent
# verification is an external attestation (reproduction by a separate party on held-out
# cases) and is deliberately impossible to self-declare here.
RUN_TYPES = {
    "fixture": "Fixture result: deterministic test agent, not a model",
    "model_run": "Model run: self-reported, unverified",
}
RESERVED_RUN_TYPES = {"independently_verified"}

CONTEXT_MODES = {
    "none": "No external context: the model sees only the exported input",
    "rag": "Conventional retrieval-augmented context declared by the adapter",
    "external_provider": "External operational context provider declared by the adapter",
}

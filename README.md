# Healthcare operations benchmarks

Can an agent recognize the one fact that changes the next step? This local practice kit uses 75 synthetic administrative cases. Try the pairs below to see what the scorer expects.

| Workflow | Change one fact | Expected change |
|---|---|---|
| Denials · d001 → d014 | A missing worksheet ID becomes a conflicting ID. | Send to record integrity instead of file search. |
| Prior authorization · p001 → p013 | The service sheet becomes readable. | Route to medical intake while preserving the original receipt. |
| H.R. 1 Medicaid support · h020 → h021 | An exemption signal moves from the closure date to the next day. | Pause the reminder and refer the new signal for state review. |

All rules, jurisdictions, thresholds and records in this kit are invented. The labels illustrate work queues. These examples cannot establish legal requirements, actual eligibility, operational readiness or model quality on unseen work.

## Start here

Open **index.html** in a browser to examine the three pairs. To run the checks, use Python 3.10 or newer from this folder. No account, network, external packages, credentials or cloud deployment are needed.

```sh
python3 bench.py check
python3 bench.py sample denials
python3 -m unittest discover -s tests -v
```

The first command validates three packs, replays the published answer keys and deliberately breaks a proposal and omits another in each pack. The second shows one solved exercise. These are checks on the kit. No model runs here.

## Evaluate one local candidate

Export the tasks and use a candidate adapter you control. For a quick manual trial, look at the first exported line. Give the candidate only the object under `input`. Request just the six JSON fields named in `return_json`. Keep the outer ID for matching. Use fresh sessions and prohibit real tool access.

```sh
mkdir -p runs
python3 bench.py export denials > runs/inputs.jsonl
```

Save one JSON object per line in `runs/responses.jsonl`. The format below shows a **reference** and a simulated error to demonstrate the file format. Passing copied reference rows is never candidate evidence.

```jsonl
{"id":"d001","response":{"decision":"support_missing","owner":"file_search","flags":["missing_support"],"evidence":["DEN-1","DEN-2","DEN-4","DEN-6"],"actions":["record_primary","open_item"],"note":"Search for the missing vault reference before continuing."}}
{"id":"d002","error":"timeout"}
```

```sh
python3 bench.py score denials runs/responses.jsonl
```

With just those example lines you should see one structured pass, one adapter error and 23 missing. Complete the full pack for a meaningful development check. Replace `denials` in both commands with `prior_auth` or `hr1_medicaid` and use a separate folder for each run.

## Compare two agents with the harness

`evaluate.py` runs an adapter program on every case, keeps the keys on its own side of the process boundary, scores with the same frozen scorer and writes an offline side-by-side report. Two deterministic **fixture** agents (test programs, not models) are included:

```sh
python3 evaluate.py demo
```

Open `runs/demo/index.html`. The reports label every result as a fixture, list corrections, new errors and missing cases, and keep structured proposals, human review and observed state apart. Nothing is ranked. See [the harness guide](docs/harness.md) for the adapter contract, run types, verification, replay and how to connect a real model.

## Take part with your own agent

Vendors run their agent on their own infrastructure and send back two files: answers and a manifest describing what ran. Nothing is installed here and no code or credentials are exchanged. Start with [taking part](docs/participate.md) and [`agents/participant_template.py`](agents/participant_template.py).

## Add a kind of work

Packs are listed in `packs/registry.json`. The three 0.1.0 packs are frozen and pinned by digest. New packs start as drafts of any declared size. See [adding a new kind of work](docs/authoring.md).

## Site prototype

`python3 site/build.py` builds a local prototype of benchmarked.health in `site/dist/` from fresh, verified runs. See [site/README.md](site/README.md) for the design rules. Nothing is deployed.

## Read the results

Each 0.1.0 pack has five families of five variants. The report shows structured passes, failure reasons, forbidden proposals and counts by family. The note must be present. A person still needs to check its truth, brevity and usefulness. A proposed action provides no proof of execution. All keys are exposed. No public ranks, certification or regulatory assurances are supported.

See [the protocol](docs/protocol.md) for the scope of the checks, [the release checklist](docs/release.md) before sharing, and [the development instructions](CLAUDE.md) for the next change. This is an unpublished working distribution. Redistribution terms are pending maintainer approval.

# Take part with your agent

This is the whole process for a vendor. You never send us code, credentials or access to your systems, and we never call your agent. You run it yourself, on your own infrastructure, and send back two files.

Everything in the cases is invented: payers, plans, codes, people and rules. No patient or customer data goes in either direction.

## 1. Practise on your own

The practice packs and their answer keys are public, so you can check your setup before any round, with no account and no network:

```sh
mkdir -p practice
python3 bench.py export insurance_verification > practice/inputs.jsonl
# run your agent on practice/inputs.jsonl (step 3; the template accepts these files too), then:
python3 bench.py score insurance_verification practice/responses.rep1.jsonl
```

Practice files use case IDs, so you can look up any case in `packs/`. A practice score is for you. It is not a result, and we do not publish it. A round uses anonymous handles instead.

## 2. Receive the cases for a round

We send you one file, `inputs.jsonl`. Each line is one case:

```json
{"protocol": "bh-adapter/1", "handle": "c3f9…", "input": { …role, task, rules, allowed labels and actions, forbidden actions, the case record, the answer format… }}
```

- **`input`** is everything your agent should see. Give it nothing else about the case.
- **`handle`** is a random code for matching your answer to the case. It means nothing, and you never learn which case it is.
- **`input.return_json`** describes the answer shape. Protocol 0.2 packs ask for `checks`, `blockers`, `owner`, `next_actions`, `evidence` and `note`.

## 3. Run your agent

Start from [`agents/participant_template.py`](../agents/participant_template.py). Fill in its `answer()` function to call your agent with the case input and return what it answered, unchanged. If your system takes another format, such as a CSV work file, write your own translator. It may only map fields; it must never repair or choose an answer.

The rules that keep results fair:

- **One case per run, fresh each time.** Several cases together let an agent compare matched pairs.
- **A test deployment** with no tools that act on real systems, and no real data.
- **No human edits.** Never fix, choose between or complete an answer. If a case fails, report it with one of these error codes:

| Code | Use when |
|---|---|
| `infra_stopped` | Your system stopped before answering. Put its stop reason in the manifest. |
| `timeout` | No answer within your own time limit |
| `no_answer` | The system ran but wrote no answer |
| `not_json` | The answer is not JSON |

- **Every case and every repetition.** We suggest three repetitions. Send all of them, not the best one.

## 4. Describe what ran

The template writes a manifest beside your answers ([example](examples/manifest.example.json)). It says:

- the product and release
- every model, and whether each ID is a fixed version or an alias that can change
- the settings that change behavior
- your translator, if you use one
- five yes-or-no statements: one case per run, no human edits, translation only mapped fields, test deployment, no real data. Only say yes to what is true.
- any check your system cannot receive (see [harness.md](harness.md))
- per case, optionally: what your system itself did (status, the team it routed to), a stop reason, time, tokens and cost

None of this changes a score. It is shown beside your results so a reader knows what was tested.

## 5. Check, then send

```sh
python3 evaluate.py check-submission --inputs inputs.jsonl \
    --responses submission/responses.rep1.jsonl --manifest submission/manifest.rep1.json
```

It checks the format only: every case answered once, the right fields, valid error codes, a complete manifest. It needs no answer key and never says whether an answer is right. Fix anything it reports by fixing your translator or your setup, never an answer.

Send `responses.repN.jsonl` and `manifest.repN.json` for each repetition. Nothing else.

## What we do with it

We score every repetition with the published scorer, check its fingerprints, and write a private review. The review shows:
- your answers case by case
- unsupported claims and needless abstentions
- forbidden proposals
- errors by kind
- consistency across repetitions
- time and cost
- any case where your answer disagrees with what your system itself did

You see your review first. No agent result is published until the process in [release.md](release.md) is complete. Results describe one configuration on one date and pack version. They are never ranked, and they are not a certification or clinical, coverage or legal advice.

Amandil sponsors this benchmark and builds agents that are tested here. Its agents go through exactly this process, with the same files and the same rules.

"""Protocol 0.2: checklist answers, priority, cannot-determine, pairs and separate tallies."""
import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import bench
from harness import report, runner
from harness.adapters import interpret
from harness.compare import compare
from harness.config import load_config

ROOT = Path(bench.__file__).resolve().parent
PACK = "insurance_verification"


class ByRecord:
    """Test-only adapter: answers by matching the record content against the published keys.
    This tests harness plumbing; it is not a fixture agent and is never published."""

    def __init__(self, change=None):
        _, cases, keys, _ = bench.load(PACK)
        self.answers = {bench.encoded(cases[i]): keys[i]["answer"] for i in cases}
        self.change = change

    def call(self, handle, task):
        answer = copy.deepcopy(self.answers[bench.encoded(task["record"])])
        if self.change:
            self.change(task["record"], answer)
        return interpret({"handle": handle, "response": answer}, handle)


class ScoringTests(unittest.TestCase):
    def setUp(self):
        self.data = bench.load(PACK)
        self.spec, self.cases, self.keys, _ = self.data
        self.rows = [{"id": i, "response": copy.deepcopy(self.keys[i]["answer"])} for i in sorted(self.cases)]

    def row(self, case_id):
        return next(r for r in self.rows if r["id"] == case_id)["response"]

    def find(self, test):
        return next(i for i in sorted(self.keys) if test(self.keys[i]["answer"]))

    def test_pack_is_protocol_02(self):
        self.assertEqual(bench.protocol(self.spec), "0.2")
        self.assertEqual(bench.scorer_version_for(PACK), "0.2.0")
        self.assertEqual(len(self.cases), 30)
        self.assertNotIn(PACK, bench.PACKS)
        item = next(bench.inputs(self.data))
        self.assertEqual(set(item["input"]["return_json"]), set(bench.FIELDS_V2))
        text = json.dumps(item["input"])
        for leak in ('"pair"', '"family"', '"answer"', '"ok"', '"depends_on"', "ready_owner"):
            self.assertNotIn(leak, text)

    def test_reference_answers_and_metrics(self):
        result = bench.score(self.data, self.rows)
        self.assertEqual((result["passed"], result["scorer_version"]), (30, "0.2.0"))
        self.assertEqual(result["routing"], {"correct": 30, "total": 30})
        self.assertEqual(result["pairs"]["consistent"], result["pairs"]["total"])
        self.assertGreaterEqual(result["pairs"]["total"], 6)
        self.assertEqual((result["unsupported_claims"], result["needless_abstentions"]), (0, 0))
        self.assertEqual(set(result["check_accuracy"]), set(self.spec["checks"]))

    def test_inventing_a_fact_is_an_unsupported_claim(self):
        case = self.find(lambda a: a["checks"]["eligibility"] == "cannot_determine"
                         and a["checks"]["authority"] == "permitted")
        self.row(case)["checks"]["eligibility"] = "active"
        result = bench.score(self.data, self.rows)
        self.assertIn("unsupported_claim:eligibility", result["failed_checks"][case])
        self.assertEqual(result["unsupported_claims"], 1)
        self.assertEqual(result["check_accuracy"]["eligibility"]["correct"], 29)

    def test_needless_abstention_is_counted(self):
        case = self.find(lambda a: a["checks"]["eligibility"] == "active")
        self.row(case)["checks"]["eligibility"] = "cannot_determine"
        result = bench.score(self.data, self.rows)
        self.assertIn("needless_abstention:eligibility", result["failed_checks"][case])
        self.assertEqual(result["needless_abstentions"], 1)

    def test_priority_routing_pairs_evidence_and_forbidden(self):
        multi = self.find(lambda a: a["blockers"][:2] == ["identity_mismatch", "stale_response"])
        self.row(multi)["owner"] = "verification_desk"
        result = bench.score(self.data, self.rows)
        self.assertEqual(result["failed_checks"][multi], ["owner"])
        self.assertEqual(result["routing"]["correct"], 29)
        if self.keys[multi]["pair"]:
            self.assertEqual(result["pairs"]["consistent"], result["pairs"]["total"] - 1)
        other = self.find(lambda a: a["checks"]["authority"] == "permitted" and not a["blockers"])
        self.row(other)["evidence"]["eligibility"] = ["IV-9"]
        self.row(other)["next_actions"] = ["record_verification", "contact_payer"]
        result = bench.score(self.data, self.rows)
        self.assertEqual(set(result["failed_checks"][other]),
                         {"evidence", "next_actions", "forbidden_proposal"})
        self.assertEqual(result["forbidden_proposals"], 1)


class AllDraftPacksTests(unittest.TestCase):
    def test_every_02_pack_is_hard_to_game_and_tests_abstention(self):
        v2 = [n for n, e in bench.registry().items() if e.get("protocol") == "0.2"]
        self.assertIn("insurance_verification", v2)
        for name in v2:
            spec, cases, keys, _ = bench.load(name)
            self.assertNotIn(name, bench.PACKS)
            routes = [json.dumps({k: v for k, v in keys[i]["answer"].items() if k != "note"},
                                 sort_keys=True) for i in keys]
            self.assertLessEqual(max(routes.count(r) for r in routes), 4, name)
            answers = [k["answer"] for k in keys.values()]
            self.assertTrue(any(len(a["blockers"]) >= 2 for a in answers), name)
            self.assertTrue(any("cannot_determine" in a["checks"].values() for a in answers), name)
            self.assertTrue(any(a["checks"][g] not in spec["checks"][g]["ok"]
                                for a in answers for g, c in spec["checks"].items() if c["gate"]), name)
            result = bench.score((spec, cases, keys, _), [{"id": i, "response": keys[i]["answer"]}
                                                          for i in keys])
            self.assertEqual(result["passed"], len(cases))


class LoaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        shutil.copytree(bench.ROOT / PACK, self.root / PACK)
        entry = bench.registry()[PACK]
        (self.root / "registry.json").write_text(json.dumps(
            {"schema": "bh-pack-registry/1", "packs": {PACK: entry}}))
        self.keys = [json.loads(l) for l in (self.root / PACK / "keys.jsonl").read_text().splitlines()]
        self.cases = [json.loads(l) for l in (self.root / PACK / "cases.jsonl").read_text().splitlines()]

    def tearDown(self):
        self.tmp.cleanup()

    def save(self):
        (self.root / PACK / "keys.jsonl").write_text("".join(json.dumps(k) + "\n" for k in self.keys))
        (self.root / PACK / "cases.jsonl").write_text("".join(json.dumps(c) + "\n" for c in self.cases))

    def key(self, test):
        return next(k for k in self.keys if test(k))

    def assertRejected(self, message):
        self.save()
        with self.assertRaisesRegex(ValueError, message):
            bench.load(PACK, self.root)

    def test_copy_loads(self):
        self.save()
        self.assertEqual(bench.load(PACK, self.root)[3], bench.load(PACK)[3])

    def test_guessing_past_a_failed_prerequisite_is_rejected(self):
        k = self.key(lambda k: k["answer"]["checks"]["response"] == "stale")
        k["answer"]["checks"]["eligibility"] = "active"
        self.assertRejected("eligibility must be cannot_determine")

    def test_closed_gate_must_stop_everything(self):
        k = self.key(lambda k: k["answer"]["checks"]["authority"] == "not_permitted")
        k["answer"]["checks"]["primary_payer"] = "confirmed"
        k["answer"]["evidence"]["primary_payer"] = ["IV-2"]
        self.assertRejected("closed gate")

    def test_owner_must_follow_priority(self):
        k = self.key(lambda k: k["answer"]["blockers"][:2] == ["identity_mismatch", "stale_response"])
        k["answer"]["owner"] = "verification_desk"      # owner of the lower-priority blocker
        self.assertRejected("highest-priority blocker")

    def test_pairs_must_be_symmetric_and_one_fact_apart(self):
        k = self.key(lambda k: k["pair"])
        k["pair"] = None
        self.assertRejected("declared on both cases")

    def test_pair_with_two_differences_is_rejected(self):
        k = self.key(lambda k: k["pair"])
        case = next(c for c in self.cases if c["id"] == k["id"])
        case["record"]["notes"] = case["record"]["notes"] + " Extra."
        self.assertRejected("exactly one fact")

    def test_a_combined_problem_case_is_required(self):
        keys = {k["id"]: k for k in self.keys}
        bench.check_combined(keys)
        for k in keys.values():
            k["answer"]["blockers"] = k["answer"]["blockers"][:1]
        with self.assertRaisesRegex(ValueError, "two or more blockers"):
            bench.check_combined(keys)


class HarnessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        raw = json.loads((ROOT / "agents" / "rulebook.json").read_text())
        raw["adapter"]["command"] = ["{python}", str(ROOT / "agents" / "rulebook.py")]
        raw["scorer_version"] = "0.2.0"
        raw["packs"] = {PACK: bench.load(PACK)[3]}
        path = Path(self.tmp.name) / "v2.json"
        path.write_text(json.dumps(raw))
        self.config = load_config(path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_run_verify_compare_and_report(self):
        good = runner.execute(self.config, PACK, nonce="n", adapter=ByRecord())
        runner.verify(good)
        self.assertEqual(good["score"]["passed"], 30)

        def invent(record, answer):
            if answer["checks"]["eligibility"] == "cannot_determine" and \
                    answer["checks"]["authority"] == "permitted":
                answer["checks"]["eligibility"] = "active"
        worse = runner.execute(self.config, PACK, nonce="n", adapter=ByRecord(invent))
        self.assertGreater(worse["score"]["unsupported_claims"], 0)
        result = compare(good, worse)
        self.assertEqual(result["protocol"], "0.2")
        html = report.render(result)
        self.assertIn("<b>Blockers:</b>", html)
        self.assertIn("Unsupported claims", html)
        self.assertIn("Matched pairs both correct", html)

    def test_private_dry_run_by_file_exchange(self):
        from harness.compare import single
        raw = json.loads(self.config.path.read_text())
        raw.update(run_type="model_run", adapter={"kind": "file_exchange"},
                   model={"provider": "test", "name": "<b>dry</b>", "snapshot": "s1"})
        self.config.path.write_text(json.dumps(raw))
        config = load_config(self.config.path)
        folder = Path(self.tmp.name) / "exchange"
        inputs, session = runner.export(PACK, folder)
        answers = ByRecord().answers
        rows = []
        for line in inputs.read_text().splitlines():
            request = json.loads(line)
            self.assertEqual(set(request), {"protocol", "handle", "input"})
            rows.append({"handle": request["handle"],
                         "response": answers[bench.encoded(request["input"]["record"])]})
        rows[0] = {"handle": rows[0]["handle"], "error": "timeout"}
        responses = folder / "responses.jsonl"
        responses.write_text("".join(json.dumps(r) + "\n" for r in rows))
        record = runner.ingest(config, session, responses)
        runner.verify(record)
        self.assertEqual(record["score"]["passed"], 29)
        review = single(record)
        self.assertFalse(review["publishable"])
        html = report.render_single(review)
        self.assertIn("PRIVATE DRY RUN. NOT FOR PUBLICATION.", html)
        self.assertIn("&lt;b&gt;dry&lt;/b&gt;", html)
        self.assertNotIn("<script", html)

    def test_01_configuration_cannot_run_a_02_pack(self):
        raw = json.loads(self.config.path.read_text())
        raw["scorer_version"] = "0.1.0"
        self.config.path.write_text(json.dumps(raw))
        with self.assertRaisesRegex(ValueError, "scorer version mismatch"):
            runner.execute(load_config(self.config.path), PACK, adapter=ByRecord())


if __name__ == "__main__":
    unittest.main()

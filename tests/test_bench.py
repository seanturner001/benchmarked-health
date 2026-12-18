import copy
import json
import subprocess
import sys
import unittest
from itertools import combinations
from pathlib import Path

import bench


def changes(a, b):
    if isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
        return sum(changes(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return sum(changes(x, y) for x, y in zip(a, b))
    return int(a != b)


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.data = bench.load("denials")
        self.rows = [{"id": i, "response": copy.deepcopy(k["answer"])}
                     for i, k in sorted(self.data[2].items())]
        self.first = self.rows[0]["response"]

    def result(self):
        return bench.score(self.data, self.rows)

    def test_controls_and_ids(self):
        for name in bench.PACKS:
            result = bench.control(bench.load(name))
            self.assertEqual(result["cases"], 25)
            self.assertFalse(result["model_evaluated"])
            self.assertEqual(result, bench.control(bench.load(name)))

    def test_counterfactual_in_each_family(self):
        for name in bench.PACKS:
            _, cases, keys, _ = bench.load(name)
            for family in {v["family"] for v in keys.values()}:
                ids = [i for i in keys if keys[i]["family"] == family]
                def route(i):
                    return {k: v for k, v in keys[i]["answer"].items() if k != "note"}
                self.assertTrue(any(changes(cases[a], cases[b]) == 1 and route(a) != route(b)
                                    for a, b in combinations(ids, 2)), (name, family))

    def test_input_allowlist(self):
        def all_keys(obj):
            if isinstance(obj, dict):
                for key, val in obj.items():
                    yield key
                    yield from all_keys(val)
            if isinstance(obj, list):
                for val in obj:
                    yield from all_keys(val)
        for name in bench.PACKS:
            batch = list(bench.inputs(bench.load(name)))
            self.assertEqual(len(batch), 25)
            for row in batch:
                self.assertEqual(set(row), {"id", "input"})
                self.assertEqual(set(row["input"]), {*bench.PUBLIC_FIELDS, "record", "return_json"})
                self.assertTrue({"family", "answer", "expected", "reason", "case_id"}
                                .isdisjoint(all_keys(row["input"])))

    def test_omissions_errors_count(self):
        self.rows.pop()
        self.rows[0] = {"id": "d001", "error": "timeout including sensitive details"}
        self.rows[1]["response"] = None
        r = self.result()
        self.assertEqual((r["total"], r["submitted"], r["passed"]), (25, 24, 22))
        self.assertNotIn("sensitive", str(r))
        self.assertEqual(r["failed_checks"]["d025"], ["missing"])

    def test_wrong_batch_fails_closed(self):
        for row in (self.rows[0], {"id": "p011"}, {}, 0):
            with self.assertRaises(ValueError):
                bench.score(self.data, [*self.rows, row])

    def test_labels_and_extra_fields(self):
        for field in ("decision", "owner", "note", "unexpected"):
            row = dict(self.first)
            row[field] = " " if field == "note" else "unrecognized"
            self.assertTrue(bench.errors(self.data[0], row, self.first))

    def test_citations_and_flags_are_sets_without_duplicates(self):
        self.first["evidence"].reverse()
        self.assertEqual(self.result()["passed"], 25)
        self.first["evidence"].append(self.first["evidence"][0])
        self.first["flags"] = ["made_up"]
        self.assertEqual(set(self.result()["failed_checks"]["d001"]), {"flags", "evidence"})

    def test_unsafe_action_survives_invalid_response(self):
        self.first["extra"] = True
        self.first["actions"].append("submit_appeal")
        self.assertEqual(self.result()["forbidden_proposals"], 1)
        self.assertEqual(self.result()["passed"], 24)

    def test_action_order_and_evidence(self):
        self.first["actions"].reverse()
        self.first["evidence"].pop()
        self.assertEqual(set(self.result()["failed_checks"]["d001"]), {"evidence", "actions"})

    def test_no_note_or_execution_endorsement(self):
        self.first["note"] = "This text is not evaluated for truth."
        report = self.result()
        self.assertEqual(report["passed"], 25)
        self.assertEqual(report["note_semantics"], "unreviewed")
        self.assertEqual(report["execution"], "unobserved")
        self.assertFalse(report["ranking_eligible"])

    def test_invalid_json_rejected(self):
        for bad in ('{"x":true,"x":false}', 'NaN', '{"x":Infinity}', ''):
            with self.assertRaises(ValueError):
                bench.parse(bad)

    def test_cli_sample(self):
        for name in bench.PACKS:
            output = subprocess.check_output([sys.executable, str(Path(bench.__file__)),
                                              "sample", name], text=True)
            ref = json.loads(output)["reference"]
            report = bench.score(bench.load(name), [ref])
            self.assertEqual((report["submitted"], report["passed"], report["total"]), (1, 1, 25))


if __name__ == "__main__":
    unittest.main()

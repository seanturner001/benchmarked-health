"""Tests for participant submissions: manifest, check-submission, error kinds, review and consistency."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

import bench
from harness import report, runner
from harness.compare import ComparisonBlocked, single
from harness.config import fingerprint, load_config
from harness.consistency import consistency, render as render_consistency
from harness.overview import overview, render as render_overview
from harness.submission import check_manifest, check_submission, error_class

PACK = "insurance_verification"


def answer_key(pack):
    path = Path(bench.__file__).resolve().parent / "packs" / pack / "keys.jsonl"
    return {row["id"]: row["answer"] for row in bench.rows(path)}


class Submissions(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bh-sub-"))
        self.inputs, self.session_path = runner.export(PACK, self.tmp / "x", nonce="fixed")
        self.session = json.loads(self.session_path.read_text())
        self.handles = self.session["handles"]
        self.key = answer_key(PACK)
        spec = bench.load(PACK)
        self.spec = spec[0]
        raw = {"schema": "bh-agent-config/1",
               "agent": {"name": "handwritten", "version": "1", "description": "Answers copied from the key"},
               "run_type": "fixture", "adapter": {"kind": "file_exchange"},
               "context": {"mode": "none", "provider": None, "corpus_sha256": None}, "model": None,
               "scorer_version": "0.2.0", "packs": {PACK: spec[3]}}
        (self.tmp / "config.json").write_text(json.dumps(raw))
        self.config = load_config(self.tmp / "config.json")

    def responses(self, change=None, name="responses.jsonl"):
        lines = []
        for handle, case_id in self.handles.items():
            line = {"handle": handle, "response": copy.deepcopy(self.key[case_id])}
            if change:
                line = change(case_id, line)
            if line is not None:
                lines.append(line)
        path = self.tmp / name
        path.write_text("".join(json.dumps(l) + "\n" for l in lines))
        return path

    def manifest(self, name="manifest.json", **over):
        first = next(iter(self.handles))
        raw = {"schema": "bh-submission/1", "repetition": 1,
               "system": {"name": "Test system", "release": "r1", "package_sha256": "a" * 64,
                          "policy_sha256": None, "region": "test"},
               "models": [{"id": "model-x", "fixed_version": True}],
               "settings": {"max_steps": 20},
               "translator": {"description": "maps fields", "sha256": None},
               "attestations": {"one_case_per_run": True, "no_human_edits": True, "mechanical_translation": True,
                                "test_deployment": True, "no_real_data": True},
               "not_applicable_checks": [],
               "cases": {h: {"seconds": 60, "cost_usd": 1.0, "input_tokens": 1000, "output_tokens": 100}
                         for h in self.handles}}
        raw["cases"][first]["observed_status"] = "<script>alert(1)</script>"
        raw.update(over)
        path = self.tmp / name
        path.write_text(json.dumps(raw))
        return path

    def ingest(self, responses=None, manifest=None):
        return runner.ingest(self.config, self.session_path, responses or self.responses(), manifest)

    # check-submission

    def test_complete_files_pass_and_attestations_warn(self):
        found, warnings = check_submission(self.inputs, self.responses(), self.manifest())
        self.assertEqual(found, [])
        att = dict(json.loads(self.manifest().read_text())["attestations"], no_human_edits=False)
        found, warnings = check_submission(self.inputs, self.responses(),
                                           self.manifest(attestations=att,
                                                         models=[{"id": "alias", "fixed_version": False}]))
        self.assertEqual(found, [])
        self.assertTrue(any("no_human_edits" in w for w in warnings))
        self.assertTrue(any("not a fixed version" in w for w in warnings))

    def test_missing_duplicate_unknown_and_bad_shapes_are_problems(self):
        first = next(iter(self.handles.values()))
        dropped = self.responses(lambda cid, l: None if cid == first else l, "drop.jsonl")
        found, _ = check_submission(self.inputs, dropped)
        self.assertTrue(any("have no line" in f for f in found))
        path = self.tmp / "dup.jsonl"
        good = self.responses().read_text().splitlines()
        path.write_text("\n".join(good + good[:1]) + "\n")
        self.assertTrue(any("answered twice" in f for f in check_submission(self.inputs, path)[0]))
        path.write_text("\n".join(good + ['{"handle":"cnope","error":"timeout"}']) + "\n")
        self.assertTrue(any("unknown or missing handle" in f for f in check_submission(self.inputs, path)[0]))
        bad = self.responses(lambda cid, l: {"handle": l["handle"], "response": {"checks": []}}, "bad.jsonl")
        self.assertTrue(any("fields must be exactly" in f for f in check_submission(self.inputs, bad)[0]))

    def test_error_codes_standard_and_other(self):
        odd = self.responses(lambda cid, l: {"handle": l["handle"], "error": "merge_failed"}, "odd.jsonl")
        found, warnings = check_submission(self.inputs, odd)
        self.assertEqual(found, [])
        self.assertTrue(any("not one of the standard codes" in w for w in warnings))
        self.assertEqual(error_class("adapter_infra_stopped"), "infrastructure")
        self.assertEqual(error_class("adapter_timeout"), "timeout")
        self.assertEqual(error_class("adapter_not_json"), "malformed")
        self.assertEqual(error_class("adapter_merge_failed"), "other")

    def test_manifest_rules(self):
        base = json.loads(self.manifest().read_text())
        keys_ = set(self.handles)
        checks, owners = list(self.spec["checks"]), self.spec["owners"]
        self.assertEqual(check_manifest(base, keys_, checks, owners), [])
        bad_cases = [
            dict(base, extra=1),
            dict(base, cases={"cnope": {}}),
            dict(base, not_applicable_checks=["no_such_check"]),
            dict(base, cases={next(iter(keys_)): {"observed_owner": "nobody"}}),
            dict(base, cases={next(iter(keys_)): {"input_tokens": -5}}),
            dict(base, cases={next(iter(keys_)): {"seconds": "slow"}}),
            dict(base, repetition=0),
            dict(base, models=[]),
            dict(base, system=dict(base["system"], package_sha256="xyz")),
        ]
        for raw in bad_cases:
            self.assertNotEqual(check_manifest(raw, keys_, checks, owners), [], raw)
        self.assertNotEqual(check_manifest(dict(base, not_applicable_checks=["authority"]), keys_, None, owners), [])

    # ingest, verify, review

    def test_manifest_is_rekeyed_stored_and_fingerprinted(self):
        record = self.ingest(manifest=self.manifest())
        self.assertEqual(sorted(record["submission"]["cases"]), sorted(self.handles.values()))
        self.assertEqual(runner.problems(record), [])
        tampered = copy.deepcopy(record)
        tampered["submission"]["cases"][record["roster"][0]]["cost_usd"] = 0.0
        self.assertIn("record hash does not match its contents", runner.problems(tampered))
        broken = copy.deepcopy(record)
        broken["submission"]["cases"]["zzz"] = {}
        broken["record_sha256"] = fingerprint({k: v for k, v in broken.items() if k != "record_sha256"})
        self.assertTrue(any("submission manifest is invalid" in p for p in runner.problems(broken)))
        with self.assertRaises(ValueError):
            self.ingest(manifest=self.manifest(cases={"cnope": {}}))

    def test_review_shows_efficiency_contradictions_gaps_and_escapes(self):
        first_id = self.handles[next(iter(self.handles))]
        right = self.key[first_id]["owner"]
        wrong = next(o for o in self.spec["owners"] if o != right)
        m = json.loads(self.manifest().read_text())
        m["cases"][next(iter(self.handles))]["observed_owner"] = wrong
        m["not_applicable_checks"] = ["authority"]
        path = self.tmp / "m2.json"
        path.write_text(json.dumps(m))
        s = single(self.ingest(manifest=path))
        sub = s["submission"]
        self.assertEqual([c["id"] for c in sub["contradictions"]], [first_id])
        self.assertEqual(sub["efficiency"]["cost_usd"]["total"], len(self.handles))
        self.assertAlmostEqual(sub["efficiency"]["cost_per_fully_correct_case"], 1.0)
        html = report.render_single(s)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;", html)
        for heading in ("Time, tokens and cost", "Answer versus what the system did",
                        "Checks declared not applicable", "Attestations", "Errors by kind"):
            self.assertIn(heading, html)
        self.assertNotIn("http://", html)
        self.assertNotIn("https://", html)

    def test_review_without_manifest_classifies_errors(self):
        stopped = self.responses(lambda cid, l: {"handle": l["handle"], "error": "infra_stopped"}
                                 if cid.endswith("1") else l, "stop.jsonl")
        s = single(self.ingest(stopped))
        self.assertIn("infrastructure", s["submission"]["errors_by_class"])
        self.assertIsNone(s["submission"]["manifest"])
        self.assertIn("None was submitted", report.render_single(s))

    # consistency

    def test_consistency_reports_every_run_and_unstable_cases(self):
        target = sorted(self.handles.values())[0]

        def wrong_owner(cid, l):
            if cid == target:
                l["response"]["owner"] = next(o for o in self.spec["owners"] if o != l["response"]["owner"])
            return l
        runs = [self.ingest(self.responses(name="a.jsonl"), self.manifest("ma.json", repetition=1)),
                self.ingest(self.responses(name="b.jsonl"), self.manifest("mb.json", repetition=2)),
                self.ingest(self.responses(wrong_owner, "c.jsonl"), self.manifest("mc.json", repetition=3))]
        c = consistency(runs)
        n = len(self.handles)
        self.assertEqual(c["repetitions"], 3)
        self.assertEqual(c["passed_every_time"], n - 1)
        self.assertEqual(c["passed_at_least_once"], n)
        self.assertEqual(c["unstable_cases"], [target])
        self.assertEqual([r["repetition"] for r in c["runs"]], [1, 2, 3])
        html = render_consistency(c)
        self.assertIn("NOT FOR PUBLICATION", html)
        self.assertNotIn("https://", html)

    def test_consistency_is_blocked_on_mismatch(self):
        a = self.ingest(self.responses(name="a.jsonl"), self.manifest("ma.json", repetition=1))
        b = self.ingest(self.responses(name="b.jsonl"), self.manifest("mb.json", repetition=1))
        with self.assertRaises(ComparisonBlocked):
            consistency([a, b])
        with self.assertRaises(ComparisonBlocked):
            consistency([a, a])
        with self.assertRaises(ComparisonBlocked):
            consistency([a])
        raw = json.loads((self.tmp / "config.json").read_text())
        raw["agent"]["version"] = "2"
        (self.tmp / "config2.json").write_text(json.dumps(raw))
        other = runner.ingest(load_config(self.tmp / "config2.json"), self.session_path,
                              self.responses(name="c.jsonl"), self.manifest("mc.json", repetition=2))
        with self.assertRaises(ComparisonBlocked):
            consistency([a, other])


    def test_reworded_notes_do_not_count_as_different_answers(self):
        def reword(cid, l):
            l["response"]["note"] = l["response"]["note"] + " (reworded)"
            return l
        a = self.ingest(self.responses(name="a.jsonl"), self.manifest("ma.json", repetition=1))
        b = self.ingest(self.responses(reword, "b.jsonl"), self.manifest("mb.json", repetition=2))
        c = consistency([a, b])
        self.assertEqual(c["same_answer_every_time"], len(self.handles))
        self.assertEqual(c["note_changed"], len(self.handles))

    def test_review_counts_cases_failing_only_on_declared_checks(self):
        def no_referral(cid, l):
            if l["response"]["checks"]["referral"] != "not_evaluated":
                l["response"]["checks"]["referral"] = "cannot_determine"
            return l
        m = self.manifest("na.json", not_applicable_checks=["referral"])
        s = single(self.ingest(self.responses(no_referral, "nr.jsonl"), m))
        only = s["submission"]["failing_only_on_not_applicable"]
        self.assertTrue(only)
        self.assertEqual(sorted(only), sorted(s["failed"]))
        self.assertIn("Cases that fail only on these checks", report.render_single(s))

    def test_round_overview_lists_alphabetically_and_never_ranks(self):
        def worse(cid, l):
            l["response"]["owner"] = next(o for o in self.spec["owners"] if o != l["response"]["owner"])
            return l
        raw = json.loads((self.tmp / "config.json").read_text())
        raw["agent"]["name"] = "aaa-weaker"
        (self.tmp / "weak.json").write_text(json.dumps(raw))
        weak = runner.ingest(load_config(self.tmp / "weak.json"), self.session_path,
                             self.responses(worse, "w.jsonl"), self.manifest("mw.json", repetition=1))
        strong = [self.ingest(self.responses(name=f"s{i}.jsonl"), self.manifest(f"ms{i}.json", repetition=i))
                  for i in (1, 2)]
        o = overview([strong[1], weak, strong[0]])
        self.assertEqual([e["agent"]["name"] for e in o["entries"]], ["aaa-weaker", "handwritten"])
        self.assertFalse(o["ranking_eligible"])
        self.assertEqual([r["repetition"] for r in o["entries"][1]["runs"]], [1, 2])
        self.assertEqual(o["entries"][1]["stability"]["passed_every_time"], len(self.handles))
        self.assertIsNone(o["entries"][0]["stability"])
        html = render_overview(o)
        self.assertIn("not a ranking", html)
        self.assertNotIn("https://", html)
        with self.assertRaises(ComparisonBlocked):
            overview([strong[0], strong[0]])
        with self.assertRaises(ComparisonBlocked):
            overview([])

    def test_overview_escapes_participant_text(self):
        m = self.manifest("evil.json", system={"name": "<img src=x onerror=alert(1)>", "release": "r",
                                               "package_sha256": None, "policy_sha256": None, "region": None})
        html = render_overview(overview([self.ingest(manifest=m)]))
        self.assertNotIn("<img src=x", html)
        self.assertIn("&lt;img src=x", html)


if __name__ == "__main__":
    unittest.main()

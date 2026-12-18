"""The pack registry: frozen packs stay pinned, new packs of any declared shape work end to end."""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bench
from harness import report, runner
from harness.adapters import interpret
from harness.compare import compare
from harness.config import load_config

ROOT = Path(bench.__file__).resolve().parent
TOY = ROOT / "tests" / "fixtures" / "packs"
PINS = {
    "denials": "4c513c9580fba395f478ad8e342d674fe868c50e91d716d337c7627130830142",
    "prior_auth": "1bc784944b1be3ae4c11772f173c23835ff357236c8134b1c90bf3f12beee678",
    "hr1_medicaid": "01e6e053849ae1845ee4d8bf0277e11f9c7a44372986f294e8de4930928c42e9",
}


def toy_rules(task):
    """Test-only rule implementation for the toy pack. Reads the record, never an ID."""
    record = task["record"]
    if record["address"] is None:
        return {"decision": "hold", "owner": "none", "flags": ["no_address"], "evidence": ["TOY-1"],
                "actions": ["check_address"], "note": "Check the address."}
    fragile = record["fragile"]
    return {"decision": "deliver", "owner": "mailroom", "flags": ["fragile"] if fragile else [],
            "evidence": ["TOY-1", "TOY-2"],
            "actions": ["deliver_item", "mark_fragile"] if fragile else ["deliver_item"],
            "note": "Deliver it."}


class Rules:
    def __init__(self, rule):
        self.rule = rule

    def call(self, handle, task):
        return interpret({"handle": handle, "response": self.rule(task)}, handle)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def copy_toy(self):
        root = self.dir / "packs"
        shutil.copytree(TOY, root)
        return root

    def edit_registry(self, root, change):
        path = root / "registry.json"
        doc = json.loads(path.read_text())
        change(doc["packs"])
        path.write_text(json.dumps(doc))

    def test_published_packs_unchanged(self):
        self.assertEqual(bench.PACKS, {"denials": "d", "prior_auth": "p", "hr1_medicaid": "h"})
        registry = bench.registry()
        self.assertEqual({n: e["sha256"] for n, e in registry.items() if e["status"] == "frozen"}, PINS)
        output = subprocess.check_output([sys.executable, str(ROOT / "bench.py"), "check"], text=True)
        lines = [json.loads(line) for line in output.splitlines()]
        self.assertEqual([line["pack"] for line in lines], list(registry))
        self.assertEqual({line["pack"]: line["pack_sha256"] for line in lines
                          if registry[line["pack"]]["status"] == "frozen"}, PINS)

    def test_insurance_verification_draft(self):
        entry = bench.registry()["insurance_verification"]
        self.assertEqual(entry["status"], "draft")
        spec, cases, keys, _ = bench.load("insurance_verification")
        self.assertEqual((len(cases), entry.get("protocol")), (30, "0.2"))
        self.assertNotIn("insurance_verification", bench.PACKS)
        routes = [{k: v for k, v in keys[i]["answer"].items() if k != "note"} for i in keys]
        most = max(routes.count(r) for r in routes)
        self.assertLessEqual(most, 4, "a constant answer would score too well")

    def test_private_pack_folder_setting(self):
        import os
        env = dict(os.environ, BH_PACKS_DIR=str(TOY))
        output = subprocess.check_output([sys.executable, str(ROOT / "bench.py"), "check"], text=True,
                                         env=env)
        self.assertEqual([json.loads(line)["pack"] for line in output.splitlines()], ["toy_mail"])
        public = subprocess.check_output([sys.executable, str(ROOT / "bench.py"), "check"], text=True,
                                         env={k: v for k, v in os.environ.items() if k != "BH_PACKS_DIR"})
        self.assertNotIn("toy_mail", public)

    def test_draft_pack_of_another_shape_loads_and_scores(self):
        data = bench.load("toy_mail", TOY)
        spec, cases, keys, _ = data
        self.assertEqual((len(cases), len({k["family"] for k in keys.values()})), (6, 2))
        self.assertEqual(bench.control(data)["fixture_checks"], "ok")
        rows = list(bench.inputs(data))
        self.assertNotIn("family", json.dumps(rows))
        responses = [{"id": r["id"], "response": toy_rules(r["input"])} for r in rows]
        self.assertEqual(bench.score(data, responses)["passed"], 6)
        self.assertNotIn("toy_mail", bench.PACKS)

    def test_registry_rejects_bad_entries(self):
        for change, message in (
                (lambda p: p["toy_mail"].update(status="published"), "frozen or draft"),
                (lambda p: p["toy_mail"].update(cases=7), "families times family_size"),
                (lambda p: p["toy_mail"].update(family_size=1, families=6), "at least 2"),
                (lambda p: p["toy_mail"].update(extra=True), "unexpected registry fields"),
                (lambda p: p["toy_mail"].update(status="frozen"), "must pin its sha256"),
                (lambda p: p.update(other=dict(p["toy_mail"])), "unique")):
            root = self.copy_toy()
            self.edit_registry(root, change)
            with self.assertRaisesRegex(ValueError, message):
                bench.registry(root)
            shutil.rmtree(root)

    def test_declared_shape_is_enforced(self):
        root = self.copy_toy()
        self.edit_registry(root, lambda p: p["toy_mail"].update(families=3, family_size=2))
        with self.assertRaisesRegex(ValueError, "families of 2"):
            bench.load("toy_mail", root)

    def test_every_family_needs_a_one_fact_contrast(self):
        root = self.copy_toy()
        path = root / "toy_mail" / "cases.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[1]["record"]["item"] = "parcel"      # t002 now differs from t001 in two facts
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        with self.assertRaisesRegex(ValueError, "family address needs two cases one fact apart"):
            bench.load("toy_mail", root)

    def test_frozen_pack_cannot_change_silently(self):
        root = self.dir / "packs"
        root.mkdir()
        shutil.copytree(bench.ROOT / "denials", root / "denials")
        entry = bench.registry()["denials"]
        (root / "registry.json").write_text(json.dumps(
            {"schema": "bh-pack-registry/1", "packs": {"denials": entry}}))
        self.assertEqual(bench.load("denials", root)[3], PINS["denials"])
        keys = root / "denials" / "keys.jsonl"
        keys.write_text(keys.read_text().replace("File search team", "File-search team", 1))
        with self.assertRaisesRegex(ValueError, "frozen pack denials changed"):
            bench.load("denials", root)

    def test_harness_runs_and_compares_a_draft_pack(self):
        digest = bench.load("toy_mail", TOY)[3]
        raw = json.loads((ROOT / "agents" / "rulebook.json").read_text())
        raw["adapter"]["command"] = ["{python}", str(ROOT / "agents" / "rulebook.py")]
        raw["packs"] = {"toy_mail": digest}
        with mock.patch.object(bench, "ROOT", TOY):
            path = self.dir / "toy.json"
            path.write_text(json.dumps(raw))
            config = load_config(path)
            good = runner.execute(config, "toy_mail", nonce="n", adapter=Rules(toy_rules))

            def sloppy(task):
                answer = toy_rules(task)
                answer["flags"] = []
                return answer
            worse = runner.execute(config, "toy_mail", nonce="n", adapter=Rules(sloppy))
            runner.verify(good)
            self.assertEqual(good["score"]["passed"], 6)
            self.assertEqual(worse["score"]["passed"], 3)
            result = compare(good, worse)
            self.assertEqual(result["new_errors"], ["t002", "t004", "t006"])
            self.assertIn("Test-only mail sorting", report.render(result))
        bad = copy.deepcopy(raw)
        bad["packs"] = {"not_registered": digest}
        path.write_text(json.dumps(bad))
        with self.assertRaisesRegex(ValueError, "packs must pin"):
            load_config(path)


if __name__ == "__main__":
    unittest.main()

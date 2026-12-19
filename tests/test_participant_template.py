"""The participant template writes files that pass check-submission, in a round and in practice."""
import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import bench
from harness import runner
from harness.submission import check_manifest, check_submission

ROOT = Path(bench.__file__).resolve().parent
TEMPLATE = ROOT / "agents" / "participant_template.py"


def load():
    spec = importlib.util.spec_from_file_location("participant_template", TEMPLATE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ARGS = ["--repetition", "1", "--system-name", "Test product", "--release", "1.0", "--model", "m-2031-01-01",
        "--attest", "one_case_per_run", "--attest", "no_human_edits"]


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bh-tpl-"))

    def test_unfilled_template_reports_every_case_as_unanswered_and_passes_the_check(self):
        inputs, _ = runner.export("insurance_verification", self.tmp / "round", nonce="t")
        out = self.tmp / "sub"
        run = subprocess.run([sys.executable, str(TEMPLATE), "--inputs", str(inputs), "--out", str(out), *ARGS],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        lines = [json.loads(l) for l in (out / "responses.rep1.jsonl").read_text().splitlines()]
        self.assertTrue(lines and all(l.get("error") == "no_answer" for l in lines))
        found, warnings = check_submission(inputs, out / "responses.rep1.jsonl", out / "manifest.rep1.json")
        self.assertEqual(found, [])
        self.assertTrue(any("mechanical_translation is false" in w for w in warnings))

    def test_filled_template_answers_in_a_round_and_in_practice(self):
        module = load()
        module.answer = lambda task: {k: ([] if "list" in v or "array" in v else {} if "object" in v else "x")
                                      for k, v in task["return_json"].items()}
        inputs, _ = runner.export("insurance_verification", self.tmp / "round", nonce="t")
        with contextlib.redirect_stdout(io.StringIO()):
            module.main(["--inputs", str(inputs), "--out", str(self.tmp / "r"), *ARGS])
        lines = [json.loads(l) for l in (self.tmp / "r" / "responses.rep1.jsonl").read_text().splitlines()]
        self.assertTrue(all("response" in l and "handle" in l for l in lines))
        practice = self.tmp / "practice.jsonl"
        practice.write_text("".join(bench.encoded(row) + "\n" for row in bench.inputs(bench.load("insurance_verification"))))
        with contextlib.redirect_stdout(io.StringIO()):
            module.main(["--inputs", str(practice), "--out", str(self.tmp / "p"), *ARGS])
        first = json.loads((self.tmp / "p" / "responses.rep1.jsonl").read_text().splitlines()[0])
        self.assertIn("id", first)
        self.assertNotIn("handle", first)

    def test_example_manifest_is_valid(self):
        raw = json.loads((ROOT / "docs" / "examples" / "manifest.example.json").read_text())
        spec = bench.load("insurance_verification")[0]
        self.assertEqual(check_manifest(raw, set(raw["cases"]), list(spec["checks"]), spec["owners"]), [])


if __name__ == "__main__":
    unittest.main()

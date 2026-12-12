import json
from pathlib import Path
import shlex
import subprocess
import sys
import unittest

from jobscope.assisted import validate_evidence
from jobscope.rules import extract, key, load_sources

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "billing"


class JobScopeTest(unittest.TestCase):
    def run_cli(self, action, *options):
        result = subprocess.run(
            [sys.executable, "-m", "jobscope", action, str(EXAMPLE / "source"), *options],
            check=True, text=True, capture_output=True,
        )
        return json.loads(result.stdout)

    def test_rules_match_manual_reference_and_preserve_evidence(self):
        sources = load_sources(EXAMPLE / "source")
        facts = extract(sources)
        reference = json.loads((EXAMPLE / "reference.json").read_text())["relations"]
        self.assertEqual({key(item) for item in facts},
                         {key(item) for item in reference if item["type"] != "feeds"})
        for item in facts:
            self.assertEqual(validate_evidence(item["evidence"], sources), [])
        self.assertEqual(self.run_cli("map")["facts"], facts)

    def test_dd_is_scoped_and_proc_does_not_inherit_previous_step(self):
        sources = {
            "source.jcl": ["//TEST JOB", "//ONE EXEC PGM=APP", "//DD1 DD DSN=TEST.ONE",
                           "//TWO EXEC PGM=APP", "//THREE EXEC PROC=OTHER",
                           "//DD1 DD DSN=TEST.THREE"],
            "app.cbl": ["PROGRAM-ID. APP.", "FILE-CONTROL.", "SELECT F ASSIGN TO DD1.",
                        "PROCEDURE DIVISION.", "OPEN I-O F"],
        }
        self.assertEqual({key(item) for item in extract(sources)}, {
            ("step:TEST/ONE", "executes", "program:APP"),
            ("step:TEST/TWO", "executes", "program:APP"),
            ("step:TEST/ONE", "reads", "dataset:TEST.ONE"),
            ("step:TEST/ONE", "writes", "dataset:TEST.ONE"),
        })

    def test_comparison_separates_false_claim_from_invalid_evidence(self):
        result = self.run_cli("evaluate", "--reference", str(EXAMPLE / "reference.json"),
                              "--simulation", str(EXAMPLE / "simulated.json"))
        self.assertEqual(result["assistance"], "simulated")
        evaluation = result["evaluation"]
        self.assertEqual(evaluation["rules"]["counts"], {"correct": 6, "false": 0, "missing": 1})
        self.assertEqual(evaluation["rules_with_suggestions"]["counts"],
                         {"correct": 7, "false": 1, "missing": 0})
        self.assertEqual(evaluation["invalid_evidence_count"], 1)
        self.assertEqual({item["review_status"] for item in result["suggestions"]}, {"pending"})

    def test_evidence_rejects_unknown_path_and_mismatched_snippet(self):
        citations = [{"path": "../x", "start_line": 1, "end_line": 1, "snippet": "A"},
                     {"path": "x", "start_line": 1, "end_line": 1, "snippet": "B"}]
        errors = validate_evidence(citations, {"x": ["A"]})
        self.assertIn("evidência 1: caminho inexistente", errors)
        self.assertIn("evidência 2: trecho divergente", errors)

    def test_external_adapter_protocol_with_stub(self):
        code = (
            "import json,sys; from pathlib import Path; r=json.load(sys.stdin); "
            "assert len(r['facts']) == 6 and r['sources']['billing.jcl'][0]['line'] == 1; "
            "print(Path(sys.argv[1]).read_text())"
        )
        command = shlex.join([sys.executable, "-c", code, str(EXAMPLE / "simulated.json")])
        result = self.run_cli("map", "--model-command", command)
        self.assertEqual(result["assistance"], "model_adapter")
        self.assertEqual(len(result["suggestions"]), 2)
        self.assertEqual(len(result["rejected_suggestions"]), 1)


if __name__ == "__main__":
    unittest.main()

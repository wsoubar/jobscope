import csv
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from jobscope.review import FIELDS, checked_evidence, export_review, import_review
from jobscope.rules import extract, key, load_sources

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "billing"
SOURCE = EXAMPLE / "source"


def csv_text(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    stream.seek(0)
    return stream


class JobScopeTest(unittest.TestCase):
    def run_cli(self, action, *options, check=True):
        return subprocess.run(
            [sys.executable, "-m", "jobscope", action, *map(str, options)],
            check=check, text=True, encoding="utf-8", capture_output=True,
        )

    def setUp(self):
        self.sources = load_sources(SOURCE)
        self.mapping = extract(self.sources)

    def review_rows(self):
        stream = io.StringIO()
        export_review(self.mapping, stream)
        return list(csv.DictReader(io.StringIO(stream.getvalue())))

    def test_rules_match_reference_and_preserve_evidence(self):
        result = self.run_cli("evaluate", SOURCE, "--reference", EXAMPLE / "reference.json")
        evaluation = json.loads(result.stdout)["evaluation"]
        self.assertEqual(evaluation["rules"]["counts"], {"correct": 7, "false": 0, "missing": 3})
        self.assertEqual(evaluation["pending_by_reason"], {
            "control_cards_uninterpreted": 1, "proc_unexpanded": 1, "source_missing": 1,
        })
        for item in self.mapping["facts"] + self.mapping["pending"]:
            self.assertEqual(checked_evidence(item["evidence"], self.sources), item["evidence"])

    def test_inventory_has_conditions_and_records_unexpanded_proc(self):
        steps = {step["id"]: step for step in self.mapping["jobs"][0]["steps"]}
        self.assertEqual(len(steps), 4)
        self.assertEqual(steps["step:BILLING/FILTER"]["condition"]["expression"], "(4,LT,POST)")
        self.assertEqual(steps["step:BILLING/FILTER"]["condition"]["evidence"][0]["end_line"], 9)
        self.assertEqual(steps["step:BILLING/ARCHIVE"]["proc"], "ARCHPROC")
        self.assertIsNone(steps["step:BILLING/ARCHIVE"]["program"])

    def test_dd_ambiguity_and_unsupported_exec_are_visible(self):
        sources = {
            "source.jcl": ["//TEST JOB", "//ONE EXEC PGM=APP",
                           "//DD1 DD DSN=TEST.ONE", "// DD DSN=TEST.EXTRA",
                           "//TWO EXEC PGM=APP", "//THREE EXEC PROC=OTHER",
                           "//DD1 DD DSN=TEST.THREE", "//FOUR EXEC PGM=&SYMBOL"],
            "app.cbl": ["PROGRAM-ID. APP.", "FILE-CONTROL.", "SELECT F ASSIGN TO DD1.",
                        "PROCEDURE DIVISION.", "OPEN I-O F", "OPEN INPUT F OTHER"],
        }
        mapping = extract(sources)
        self.assertEqual({key(item) for item in mapping["facts"]}, {
            ("step:TEST/ONE", "executes", "program:APP"),
            ("step:TEST/TWO", "executes", "program:APP"),
        })
        self.assertEqual({item["reason"] for item in mapping["pending"]}, {
            "dd_ambiguous", "dd_missing", "proc_unexpanded", "unsupported_exec", "unsupported_open",
        })

    def test_cli_review_and_report_end_to_end(self):
        with tempfile.TemporaryDirectory() as directory:
            map_path = Path(directory) / "map.json"
            review_path = Path(directory) / "reviewed.json"
            map_path.write_text(self.run_cli("map", SOURCE).stdout, encoding="utf-8")
            report = self.run_cli("report", map_path).stdout
            self.assertIn("flowchart LR", report)
            self.assertIn("-. proc_unexpanded .->", report)
            rows = list(csv.DictReader(io.StringIO(self.run_cli("review-export", map_path).stdout)))
            self.assertEqual(len(rows), 11)
            reviewed = self.run_cli("review-import", map_path, EXAMPLE / "review.csv",
                                    "--source", SOURCE)
            output = json.loads(reviewed.stdout)
            self.assertEqual(output["facts"], self.mapping["facts"])
            self.assertEqual(output["pending"], self.mapping["pending"])
            self.assertEqual(len(output["reviews"]), 6)
            expected = json.loads((EXAMPLE / "reference.json").read_text())["relations"]
            self.assertEqual({key(item) for item in output["reviewed_relations"]},
                             {key(item) for item in expected})
            review_path.write_text(reviewed.stdout, encoding="utf-8")
            final = self.run_cli("report", review_path).stdout
            self.assertIn("Decisões e anotações da revisão", final)
            self.assertIn("dataset:DEMO.APPROVED", final)
            self.assertIn("invoice.cpy:1-3", final)
            self.assertIn("-. proc_unexpanded .->", final)

    def test_review_rejects_invalid_evidence_and_unknown_or_duplicate_ids(self):
        fact = self.review_rows()[0]
        cases = [
            ([dict(fact, id="missing")], "identificador desconhecido"),
            ([fact, fact], "duplicado"),
            ([dict(fact, decision="confirmed")], "justificativa ausente"),
            ([dict(fact, decision="confirmed", justification="teste",
                   extra_evidence='[{"path":"../x","start_line":1,"end_line":1}]')], "caminho"),
            ([dict(fact, decision="confirmed", justification="teste",
                   extra_evidence='[{"path":"billing.jcl","start_line":99,"end_line":99}]')], "intervalo"),
            ([dict(fact, decision="confirmed", justification="teste",
                   extra_evidence='[{"path":"billing.jcl","start_line":1,"end_line":1,"snippet":"X"}]')],
             "trecho divergente"),
        ]
        for rows, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                import_review(self.mapping, csv_text(rows), self.sources)

    def test_human_can_contradict_a_claim_with_valid_citations(self):
        row = self.review_rows()[0]
        invalid_claim = dict(self.mapping["facts"][0], destination="program:WRONG")
        mapping = dict(self.mapping, facts=[invalid_claim, *self.mapping["facts"][1:]])
        row.update(destination="program:WRONG", decision="contradicted",
                   justification="O trecho existe, mas PGM nomeia outro programa.")
        result = import_review(mapping, csv_text([row]), self.sources)
        self.assertIn(invalid_claim, result["facts"])
        self.assertNotIn(invalid_claim, result["reviewed_relations"])

    def test_corrections_replace_relation_and_preserve_original(self):
        row = self.review_rows()[0]
        row.update(decision="corrected", justification="Teste de substituição de relação.",
                   new_origin=row["origin"], new_type=row["type"], new_destination="program:NEW")
        output = import_review(self.mapping, csv_text([row]), self.sources)
        self.assertEqual(output["facts"], self.mapping["facts"])
        self.assertNotIn(self.mapping["facts"][0], output["reviewed_relations"])
        self.assertIn("program:NEW", {item["destination"] for item in output["reviewed_relations"]})


if __name__ == "__main__":
    unittest.main()

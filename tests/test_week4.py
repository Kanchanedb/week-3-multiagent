"""Integrity checks and negative controls for the offline paired study."""

import json
from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from benchmarks.week4.__main__ import REVISIONS, dataset
from benchmarks.week4.summary import summarize
from benchmarks.week4.worker import assess, execute

REPORT = Path(__file__).resolve().parents[1] / "reports/week4"


class WeekFourTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.digest = dataset()
        cls.report = json.loads((REPORT / "results.json").read_bytes())
        cls.inputs = {case["id"]: case for case in cls.data["cases"]}
        cls.rows = {row["id"]: row for row in cls.report["cases"]}

    def test_frozen_cases_and_paired_traces(self):
        self.assertEqual(self.report["dataset_sha256"], self.digest)
        self.assertEqual(self.report["commits"], REVISIONS)
        self.assertEqual(len(self.report["cases"]), 30)
        self.assertEqual(set(self.inputs), set(self.rows))
        trace_ids = set()
        for key, row in self.rows.items():
            target = self.inputs[key]
            for stage in REVISIONS:
                result = row[stage]
                path = REPORT / "traces" / f"{key}-{stage}.json"
                self.assertEqual(result["trace"], str(path.relative_to(REPORT.parents[1])))
                trace = json.loads(path.read_bytes())
                trace_ids.add(trace["run_id"])
                self.assertTrue(trace["simulated"] and trace["events"])
                self.assertFalse(trace["truncated"])
                self.assertEqual(trace["reference"], target["expected"])
                self.assertEqual(trace["dataset_sha256"], self.digest)
                self.assertEqual(trace["case_id"], key)
                self.assertEqual(trace["version"], REVISIONS[stage])
                self.assertEqual(trace["evaluation"], result)
                self.assertEqual(result["passed"], not result["errors"])
                self.assertEqual(result["citations_total"], len(trace["claim_checks"]))
                self.assertLessEqual(result["searches"], target["limit"])
                self.assertEqual(result["expected_retry"], target["expected"]["deep_retry"])
        self.assertEqual(len(trace_ids), 60)

    def test_published_counts_and_latency_match_saved_events(self):
        summary = summarize(self.report["cases"])
        self.assertEqual(summary, json.loads((REPORT / "summary.json").read_bytes()))
        self.assertEqual((summary["baseline"]["passed"], summary["improved"]["passed"]), (18, 30))
        self.assertEqual(len(summary["wins"]), 12)
        self.assertFalse(summary["regressions"])
        self.assertEqual([g["count"] for g in summary["failures"].values()], [7, 3, 2])
        self.assertEqual(self.rows["W4-19"]["baseline"]["citations_total"], 1)
        self.assertEqual(self.rows["W4-19"]["improved"]["citations_total"], 0)

    def test_one_search_slot_changes_retry(self):
        left, right = (self.inputs[k] for k in ("W4-22", "W4-23"))
        for key in ("request", "provider", "fixtures"):
            self.assertEqual(left[key], right[key])
        self.assertEqual(right["limit"] - left["limit"], 1)
        self.assertFalse(self.rows["W4-22"]["improved"]["retry"])
        self.assertTrue(self.rows["W4-23"]["improved"]["retry"])

    def test_engine_rejects_false_citation_retry_and_shortlist(self):
        row = self.inputs["W4-26"]
        with patch("socket.socket.connect", side_effect=AssertionError("offline only")) as block:
            brief, trace, error, issues = execute(row, self.data["as_of"], {})
        block.assert_not_called()
        self.assertIsNotNone(brief)
        self.assertTrue(assess(row, brief, trace, error, issues, {})[0]["passed"])
        altered = deepcopy(row)
        altered["expected"].update(rivals=["Wrong company"], deep_retry=False)
        for rule in altered["fixtures"]:
            for page in rule["results"]:
                page["content"] = "Unrelated product."
        result, _ = assess(altered, brief, trace, error, issues, {})
        self.assertFalse(result["passed"])
        self.assertEqual(result["citations_correct"], 0)
        self.assertIn("Unexpected Deep retry", result["errors"])
        self.assertIn("Competitors differ from reference", result["errors"])

    def test_abstention_needs_the_correct_reason_and_no_citation_credit(self):
        row = self.inputs["W4-17"]
        with patch("socket.socket.connect", side_effect=AssertionError("offline only")) as block:
            brief, trace, error, issues = execute(row, self.data["as_of"], {})
        block.assert_not_called()
        self.assertIsNone(brief)
        correct = assess(row, brief, trace, error, issues, {})[0]
        self.assertTrue(correct["passed"])
        self.assertEqual(correct["citations_total"], 0)
        rejected = assess(row, None, trace, "No usable evidence for the target or rivals.", issues, {})[0]
        self.assertFalse(rejected["passed"])

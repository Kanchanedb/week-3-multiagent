"""Golden retrieval labels, agent calls and query regression control."""

import json
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

from benchmarks.cases import asana, synthetic
from benchmarks.trajectory import evaluate, labeled_retrieval, main


class TrajectoryBenchmarkTests(TestCase):
    @classmethod
    def setUpClass(cls):
        with (
            patch("marketlens.workflow.dotenv_values", side_effect=AssertionError) as settings,
            patch("httpx.Client.send", side_effect=AssertionError) as chat,
            patch("requests.Session.send", side_effect=AssertionError) as search,
        ):
            cls.report = evaluate()
        for external in (settings, chat, search):
            external.assert_not_called()

    def test_six_replays_and_independent_retrieval_scores(self):
        self.assertTrue(self.report["passed"], [row["failed"] for row in self.report["runs"]])
        self.assertEqual(len(self.report["runs"]), 6)
        for mode in ("auto", "deepagents"):
            rows = [r for r in self.report["runs"] if r["mode"] == mode]
            self.assertEqual({r["company"] for r in rows}, {"Asana", "Shopify", "Airbnb"})
            for row in rows:
                self.assertTrue(all(row["checks"].values()))
                self.assertTrue(row["runtime_checks"])
                self.assertEqual(row["labeled_retrieval"]["recall_pct"], 100)
            self.assertEqual(
                self.report["by_mode"][mode],
                {
                    "hits": 39,
                    "judged": 43,
                    "relevant": 39,
                    "unjudged": 0,
                    "precision_pct": 90.7,
                    "recall_pct": 100.0,
                },
            )
        shopify = next(r for r in self.report["runs"] if r["company"] == "Shopify")["labeled_retrieval"]
        self.assertEqual(shopify["precision_pct"], 80)
        by_topic = {(r["subject"], r["topic"]): r for r in shopify["by_subject_topic"]}
        self.assertEqual(by_topic["BigCommerce", "pricing"]["hits"], 2)
        blog = by_topic["WooCommerce", "pricing"]
        self.assertEqual(blog["irrelevant"], ["p3"])
        self.assertEqual(blog["precision_pct"], 0)
        self.assertIsNone(blog["recall_pct"])

    def test_query_regression_detected_when_evidence_and_final_labels_still_pass(self):
        control = self.report["negative_control"]
        self.assertTrue(control["detected"], control["failed"])
        self.assertTrue(control["runtime_warning"])
        self.assertEqual(control["failed"], ["queries"])
        self.assertEqual(control["unexpected_queries"], [("ClickUp", "features", "office furniture")])
        self.assertTrue(control["checks"]["briefing"])
        self.assertEqual(control["labeled_retrieval"]["precision_pct"], 100)

    def test_cli_json_and_failure_exit(self):
        with (
            patch("benchmarks.trajectory.evaluate", return_value=self.report) as evaluate_fixture,
            patch("sys.argv", ["trajectory", "--json"]),
            patch("sys.stdout", new_callable=StringIO) as output,
        ):
            main()
            self.assertTrue(json.loads(output.getvalue())["negative_control"]["detected"])
            evaluate_fixture.return_value = self.report | {"passed": False}
            with self.assertRaises(SystemExit) as raised:
                main()
            self.assertEqual(raised.exception.code, 1)


class LabeledRetrievalTests(TestCase):
    def test_duplicate_wrong_subject_and_unknown_id(self):
        result = labeled_retrieval(
            asana(),
            [
                {
                    "subject": "Asana",
                    "name": "pricing",
                    "details": {
                        "source_ids": ["asana-price", "asana-price", "clickup-price", "uncategorized"]
                    },
                }
            ],
        )
        self.assertEqual((result["hits"], result["judged"], result["unjudged"]), (1, 2, 1))
        self.assertEqual((result["precision_pct"], result["recall_pct"]), (50, 7.14))
        rows = {(r["subject"], r["topic"]): r for r in result["by_subject_topic"]}
        self.assertFalse(rows["Asana", "pricing"]["fixture_matches"])
        self.assertEqual(rows["ClickUp", "pricing"]["missing"], ["clickup-price"])
        self.assertIsNone(rows["ClickUp", "pricing"]["precision_pct"])

    def test_missing_or_unjudged_evidence_never_produces_perfect_precision(self):
        result = labeled_retrieval(synthetic("Airbnb"), [])
        self.assertEqual(result["relevant"], 13)
        self.assertIsNone(result["precision_pct"])
        self.assertEqual(result["recall_pct"], 0)

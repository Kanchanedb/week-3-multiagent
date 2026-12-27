"""Pinned Quick Scan and Auto have distinct budgets even when both take the Quick path."""

from unittest import TestCase

from benchmarks.offline import measure


class QuickBenchmarkTests(TestCase):
    def test_feature_first_allocation_and_auto_coverage(self):
        for mode, searches, prices, news, fields in (("tavily", 8, 2, 0, 10), ("auto", 14, 4, 4, 16)):
            with self.subTest(mode=mode):
                result = measure(mode, 0)
                self.assertEqual((result["searches"], result["models"]), (searches, 0))
                self.assertEqual((result["features"], result["positioning"]), (4, 4))
                self.assertEqual((result["prices"], result["news"]), (prices, news))
                self.assertEqual(result["covered_fields"], fields)

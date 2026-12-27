"""Check paid discovery query content offline, before any provider ranking or scoring."""

import json
from unittest import TestCase
from unittest.mock import patch

import httpx

from benchmarks.retrieval import SCOPE
from marketlens.models import ResearchRequest
from marketlens.search import ExaResearch


class DiscoveryEfficiencyTests(TestCase):
    def setUp(self):
        self.web = ExaResearch("test-credential")
        self.addCleanup(self.web.close)
        self.transport = self.enterContext(
            patch.object(
                httpx.HTTPTransport, "handle_request", return_value=httpx.Response(200, json={"results": []})
            )
        )

    def queries(self, request, first, second):
        for slot, topic in enumerate((first, second), start=1):
            self.web.scoped_search(
                request, None, "discovery", topic, discovery_slot=slot, earlier=(first,) if slot == 2 else ()
            )
        self.assertEqual(self.transport.call_count, 2)
        return [
            json.loads(call.args[0].content)["query"].casefold() for call in self.transport.call_args_list
        ]

    def test_live_phrases_retain_buyer_and_pricing_without_repeating_scope(self):
        first, second = self.queries(
            SCOPE,
            "asana alternatives gantt chart project management software small teams usa",
            "small team project management software gantt charts usa 10 seats simple pricing",
        )
        for query in (first, second):
            for term in (
                "asana",
                "project management software",
                "small project teams",
                "gantt charts",
                "united states",
            ):
                self.assertEqual(query.count(term), 1, query)
            self.assertEqual(query.count("gantt"), 1, query)
            self.assertEqual(query.count("team"), 1, query)
        self.assertIn("alternatives", first)
        self.assertNotIn("comparisons", first)
        self.assertNotIn("migration", first)
        self.assertIn("migration", second)
        self.assertIn("simple pricing", second)
        self.assertNotIn("alternatives", second)

    def test_repeated_angle_does_not_hide_new_topic_on_another_market(self):
        scope = ResearchRequest(
            company="Orbit",
            industry="accounting software",
            capability="invoice reminders",
            audience="small finance teams",
            region="Canada",
        )
        first, second = self.queries(
            scope,
            "Orbit invoice reminder direct alternatives annual billing",
            "small team annual billing migration data export",
        )
        self.assertIn("annual billing", first)
        self.assertNotIn("annual billing", second)
        self.assertIn("data export", second)
        self.assertEqual(second.count("migration"), 1)
        for query in (first, second):
            self.assertEqual(query.count("invoice"), 1, query)
            self.assertEqual(query.count("team"), 1, query)
            for term in (
                "orbit",
                "accounting software",
                "invoice reminders",
                "small finance teams",
                "canada",
            ):
                self.assertIn(term, query)

    def test_near_duplicate_keeps_a_single_new_buying_criterion(self):
        first, second = self.queries(
            SCOPE,
            "annual billing user limits",
            "annual billing user limits integrations",
        )
        self.assertIn("annual billing user limits", first)
        self.assertIn("integrations", second)
        self.assertNotIn("annual billing", second)

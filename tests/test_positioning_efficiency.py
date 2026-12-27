"""Avoid spending a second lookup when a complete buyer claim is already in hand."""

from unittest import TestCase

from benchmarks.retrieval import DAY, SCOPE, SUBJECT, page
from marketlens.analysis import extract, verify
from marketlens.models import Claim, Profile
from marketlens.workflow import _gap


class BuyerStatements(TestCase):
    def packet(self, text, **kwargs):
        return [
            page("amount", "Pro USD 12 per user per month billed annually.", "pricing", path="pricing"),
            page("feature", "Asana supports Gantt charts for project tracking."),
            page("audience", text, **kwargs),
        ]

    def check_resolved(self, text):
        sources = self.packet(text)
        checked, _ = verify(extract(SUBJECT, sources, SCOPE, DAY), sources, SCOPE, DAY)
        self.assertEqual(checked.positioning, Claim(text=text, source_ids=["audience"]))
        self.assertIsNone(_gap(SUBJECT, sources, SCOPE, DAY))

    def test_explicit_buyer_on_a_product_page(self):
        self.check_resolved("A scheduling tool designed specifically for small business owners")

    def test_capability_for_a_teams_work(self):
        for statement in (
            "Interactive Gantt charts for your team’s projects",
            "Gantt charts for your team's workflows",
        ):
            with self.subTest(statement=statement):
                self.check_resolved(statement)

    def test_neither_generic_nor_qualified_statements_satisfy_the_gap(self):
        for text in (
            "A tool not designed specifically for small business owners",
            "A product designed specifically for speed",
            "A future module could be designed specifically for small business owners",
            "Gantt charts for your team’s projects coming soon",
            "Download files for your team's projects",
            "Gantt charts for your team’s projects?",
            "Gantt charts for your team’s projects start free",
            "Instantly improve your team's coordination",
        ):
            with self.subTest(text=text):
                sources = self.packet(text)
                self.assertEqual(_gap(SUBJECT, sources, SCOPE, DAY).field, "positioning")
                claim = Claim(text=text, source_ids=["audience"])
                checked, _ = verify(Profile(candidate=SUBJECT, positioning=claim), sources, SCOPE, DAY)
                self.assertIsNone(checked.positioning)

    def test_ineligible_and_truncated_quotes_stay_unverified(self):
        text = "A tool designed specifically for small business owners"
        for kwargs in ({"host": "elsewhere.example"}, {"path": "templates/project"}):
            sources = self.packet(text, **kwargs)
            self.assertEqual(_gap(SUBJECT, sources, SCOPE, DAY).field, "positioning")
        sources = self.packet(
            "The company will evaluate whether to launch a tool designed specifically for small business owners"
        )
        partial = Claim(text=text, source_ids=["audience"])
        checked, _ = verify(Profile(candidate=SUBJECT, positioning=partial), sources, SCOPE, DAY)
        self.assertIsNone(checked.positioning)

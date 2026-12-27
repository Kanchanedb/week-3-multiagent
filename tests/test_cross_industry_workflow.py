"""Offline graph exercises with invented companies. No domain list or real transport."""

import os
from unittest import TestCase
from unittest.mock import patch

from marketlens.discovery import DiscoveryPlan, Proposal
from marketlens.models import Briefing, ResearchRequest, RunPolicy
from marketlens.report import render_markdown
from marketlens.runtime import RunControl
from marketlens.search import ExaResearch, TavilyResearch, domain_for
from marketlens.semantic import SemanticDecision, SemanticReview
from marketlens.workflow import ResearchError, run_research
from tests.test_company_search import row, vendor

# Only the scheduled product search has the company's actual offering.
# Its comparison could never be ranked with a blank industry.
MARKETS = (
    ("Windglass", "manufactures", "industrial heat pumps", "factories", "AltaWorks"),
    ("Bloomvale", "grows", "edible flowers", "restaurants", "FloretFields"),
    ("Frosttrail", "transports", "refrigerated freight", "supermarkets", "Coldway"),
    ("Chimehouse", "installs", "acoustic insulation", "music studios", "Soundpack"),
    ("Nookwood", "provides", "furniture restoration", "hotels", "Grainwork"),
    ("Loombridge", "delivers", "workforce training", "employers", "Studyhive"),
)


class Reader:
    """A scripted planner and verifier that can only select supplied passages."""

    def __init__(self):
        self.pages = []
        self.review = None

    def discover(self, req, pages):
        self.pages = pages[:20]
        return DiscoveryPlan(
            topics=[],
            proposals=[
                Proposal(
                    name="Studyhive",
                    source_ids=[p.id],
                    task_terms=["employee workshops"],
                    relationship="direct",
                )
                for p in self.pages
                if "Studyhive" in p.title
            ],
        )

    def verify_competitors(self, request):
        self.review = request
        target, option = request.targets[0], request.options[0]
        return SemanticReview(
            decisions=[
                SemanticDecision(
                    name=option.name,
                    verdict="same_task",
                    target_source_id=target.source_id,
                    target_task=target.task,
                    rival_source_ids=[m.page.id for m in option.matches],
                    rival_task=option.task,
                )
            ]
        )


class CrossIndustryWorkflowTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={}))
        for method in ("requests.Session.send", "httpx.HTTPTransport.handle_request"):
            block = self.enterContext(patch(method, side_effect=AssertionError("offline")))
            self.addCleanup(block.assert_not_called)

    def research(self, name, results, *, cap=8, reader=None, adapter=TavilyResearch, **scope):
        self.queries = []
        req = ResearchRequest(company=name, max_depth="openai" if reader else "tavily", **scope)
        self.assertFalse(domain_for(name))

        def lookup(query, *args, **kwargs):
            self.queries.append(query)
            return {"results": results(query)}

        provider = adapter("offline")
        self.addCleanup(provider.close)
        control = RunControl(RunPolicy(search_provider=provider.provider, search_limit=cap))
        with patch.object(provider, "_search", side_effect=lookup):
            report = run_research(req, research=provider, analyst=reader, control=control)
        self.trace = control.trajectory.snapshot()
        self.assertEqual(self.trace["retrieval"]["attempted"], len(self.queries))
        self.assertFalse([c for c in self.trace["checks"] if c["status"] == "fail"])
        self.assertEqual(report.request, req)
        self.assertEqual(Briefing.model_validate_json(report.model_dump_json()), report)
        self.assertEqual(report.usage.searches, len(self.queries))
        self.assertLessEqual(len(self.queries), cap)
        self.assertLessEqual(report.usage.model_calls, 2 if reader else 0)
        self.assertEqual(sum(name in q and "product features" in q for q in self.queries), 1)
        return report

    def test_late_offerings_reach_shortlist_and_product_worker_once_across_markets(self):
        for name, verb, task, buyers, other in MARKETS:
            pages = vendor(name, name.lower() + ".com", f"{name} {verb} {task} for {buyers}.")
            comparison = row("guide.test/pair", f"{name} vs {other}", f"{other} offers {task} for {buyers}.")

            def results(query, name=name, pages=pages, pair=comparison):
                if "alternatives to" in query:
                    return [pair]
                if "product features" in query and name in query:
                    return pages
                return []

            for adapter, reader in [(TavilyResearch, None), (ExaResearch, Reader())]:
                with self.subTest(company=name, provider=adapter.provider):
                    report = self.research(name, results, reader=reader, adapter=adapter)
                    self.assertEqual(report.inferred_category, task)
                    self.assertTrue(report.category_refs)
                    product_query = next(
                        q
                        for q in self.trace["retrieval"]["by_query"]
                        if q["subject"] == name and q["topic"] == "features"
                    )
                    self.assertTrue(set(report.category_refs) <= set(product_query["briefing_source_ids"]))
                    self.assertEqual([p.candidate.name for p in report.profiles], [other])
                    self.assertTrue(report.baseline.features)
                    self.assertIn(pages[0]["url"], render_markdown(report))
                    self.assertTrue(any(other in q and "product features" in q for q in self.queries))
                    if reader:
                        self.assertIn(pages[0]["url"], [p.url for p in reader.pages])

    def test_an_unmatched_broad_heading_can_be_refined_before_ranking(self):
        overview = [
            row(
                "windglass.com/",
                "Windglass | Building technology",
                "Windglass provides building technology to industrial buyers.",
            )
        ]

        def results(query):
            if "official website" in query:
                return overview
            if "Windglass" in query and "product features" in query:
                return [
                    row(
                        "windglass.com/product",
                        "Windglass",
                        "Windglass manufactures industrial heat pumps for factories.",
                    )
                ]
            if "alternatives to" in query:
                return [
                    row(
                        "buyers.test/compare",
                        "Windglass vs AltaWorks",
                        "AltaWorks makes industrial heat pumps.",
                    )
                ]
            return []

        for confirmed in (False, True):
            if confirmed:
                overview.append(
                    row("windglass.com/about", "About Windglass", "Windglass was established in 1981.")
                )
            with self.subTest(confirmed=confirmed):
                report = self.research("Windglass", results)
                self.assertEqual(report.inferred_category, "industrial heat pumps")
                self.assertEqual(report.profiles[0].candidate.name, "AltaWorks")

    def test_lookup_by_product_reaches_model_before_it_decides_between_different_wording(self):
        def results(query):
            if "Loombridge" in query and "product features" in query:
                return vendor(
                    "Loombridge", "loombridge.com", "Loombridge delivers workforce training for employers."
                )
            if "workforce training" in query and "alternative comparison" in query:
                return [
                    row(
                        "buyer.test/pair",
                        "Loombridge vs Studyhive",
                        "Studyhive offers employee workshops for employers.",
                    )
                ]
            return []

        reader = Reader()
        report = self.research("Loombridge", results, reader=reader, adapter=ExaResearch)
        self.assertEqual(report.usage.model_calls, 2)
        self.assertEqual(report.inferred_category, "workforce training")
        self.assertEqual(reader.review.targets[0].task, "workforce training")
        self.assertEqual(report.profiles[0].candidate.semantic_evidence.rival_task, "employee workshops")

    def test_identity_lookup_can_scope_the_first_product_query(self):
        product = vendor(
            "Windglass", "windglass.com", "Windglass manufactures industrial heat pumps for factories."
        )

        def results(query):
            if "what we do" in query or "industrial heat pumps product features" in query:
                return product
            if "alternatives to" in query:
                return [
                    row(
                        "buyer.test/pair", "Windglass vs AltaWorks", "AltaWorks offers industrial heat pumps."
                    )
                ]
            return []

        report = self.research("Windglass", results)
        self.assertEqual(report.baseline.candidate.domain, "windglass.com")
        self.assertTrue(report.baseline.features)
        self.assertEqual(report.profiles[0].candidate.name, "AltaWorks")

    def test_same_url_and_heading_keep_the_description_of_the_actual_product(self):
        def results(query):
            if "alternatives to" in query:
                return [
                    row("guide.test/pair", "Windglass vs AltaWorks", "AltaWorks makes industrial heat pumps.")
                ]
            if "Windglass" in query:
                text = (
                    "Learn more about this exciting future and what we see for industry in the decades ahead."
                )
                if "product features" in query:
                    text = "Windglass manufactures industrial heat pumps for factories."
                return [row("windglass.com/", "Windglass | Building technology", text)]
            return []

        report = self.research("Windglass", results)
        self.assertEqual(report.inferred_category, "industrial heat pumps")
        self.assertEqual(len(report.category_refs), 1)
        self.assertEqual(report.profiles[0].candidate.name, "AltaWorks")

    def test_one_external_profile_guides_corroboration_and_keeps_buyer_wording(self):
        def results(query):
            if "alternatives to" in query:
                return [
                    row(
                        "buyer.test/pair",
                        "Loombridge vs Studyhive",
                        "Studyhive offers employee workshops for employers.",
                    )
                ]
            if "Loombridge" in query and "product features" in query:
                return [
                    row(
                        "directory.test/about",
                        "Loombridge",
                        "About: Loombridge delivers workforce training for employers.",
                    )
                ]
            if "Loombridge" in query and "workforce training" in query:
                return [
                    row(
                        "industry.test/learning",
                        "Loombridge profile",
                        "Loombridge offers workforce training for local managers.",
                    )
                ]
            return []

        reader = Reader()
        report = self.research("Loombridge", results, reader=reader, industry="staff development")
        self.assertTrue(any("workforce training" in q and "company profile" in q for q in self.queries))
        self.assertEqual(report.request.industry, "staff development")
        self.assertFalse(report.inferred_category)
        self.assertFalse(report.baseline.candidate.domain)
        self.assertTrue(all("official pricing" not in q for q in self.queries))
        self.assertEqual(len(report.offering_refs), 2)
        self.assertEqual(report.profiles[0].candidate.name, "Studyhive")
        self.assertEqual(reader.review.scope.industry, "staff development")

    def test_one_branded_page_can_find_potential_suppliers_but_never_authorize_a_price(self):
        def results(query):
            if "Bloomvale" in query and "product features" in query:
                return [
                    row(
                        "bloomvale.com/product",
                        "Bloomvale",
                        "Bloomvale grows edible flowers for restaurants.",
                    )
                ]
            if "edible flowers companies providers comparison" in query:
                return [
                    row(
                        "garden.test/options", "Growers", "FloretFields grows edible flowers for restaurants."
                    ),
                    row(
                        "trade.test/guide",
                        "Supplier profile",
                        "FloretFields supplies edible flowers to hotels.",
                    ),
                ]
            return []

        report = self.research("Bloomvale", results)
        self.assertFalse(report.baseline.candidate.domain)
        self.assertFalse(any("official pricing" in q for q in self.queries))
        self.assertEqual(
            [(p.candidate.name, p.candidate.relationship) for p in report.profiles],
            [("FloretFields", "potential")],
        )

    def test_a_tiny_cap_keeps_the_company_lookup_and_does_not_multiply_rival_queries(self):
        def results(query):
            if "product features" in query:
                return vendor(
                    "Windglass",
                    "windglass.com",
                    "Windglass manufactures industrial heat pumps for factories.",
                )
            if "alternatives to" in query:
                return [
                    row(
                        "buyer.test/pair",
                        "Windglass vs AltaWorks",
                        "AltaWorks offers industrial heat pumps for factories.",
                    )
                ]
            return []

        report = self.research("Windglass", results, cap=3)
        self.assertEqual(report.profiles[0].candidate.name, "AltaWorks")
        self.assertTrue(report.baseline.features)
        self.assertFalse(report.profiles[0].features)
        self.assertEqual(report.usage.searches, 3)

    def test_already_corroborated_supplier_does_not_require_an_extra_search(self):
        def results(query):
            if "alternatives to" in query:
                return [
                    row(
                        "garden.test/options", "Growers", "FloretFields grows edible flowers for restaurants."
                    ),
                    row(
                        "trade.test/guide",
                        "Supplier profile",
                        "FloretFields supplies edible flowers to hotels.",
                    ),
                ]
            if "product features" in query:
                return [
                    row(
                        "bloomvale.com/product",
                        "Bloomvale",
                        "Bloomvale grows edible flowers for restaurants.",
                    )
                ]
            return []

        report = self.research("Bloomvale", results, cap=3)
        self.assertEqual(report.usage.searches, 3)
        self.assertEqual(report.profiles[0].candidate.relationship, "potential")
        self.assertEqual(len(report.profiles[0].candidate.source_ids), 2)

    def test_unrelated_sources_cannot_enter_the_profile_or_trigger_a_model_charge(self):
        def results(query):
            return [row("elsewhere.test/page", "Unrelated supplier", "Otherfirm makes fishing rods.")]

        reader = Reader()
        with self.assertRaisesRegex(ResearchError, "Add a product category"):
            self.research("Windglass", results, reader=reader)
        self.assertEqual(reader.pages, [])
        self.assertFalse(any("fishing rods" in q for q in self.queries))
        self.assertLessEqual(len(self.queries), 8)

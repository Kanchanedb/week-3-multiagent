"""Synthetic comparisons inspired by a failed scoped search. No network access."""

import os
from unittest import TestCase
from unittest.mock import patch

from marketlens.discovery import DiscoveryPlan, Proposal
from marketlens.models import Candidate, ResearchRequest, RunPolicy, Source
from marketlens.report import render_markdown
from marketlens.runtime import RunControl
from marketlens.search import ExaResearch, _rank
from marketlens.semantic import ReviewScreen, SemanticDecision, SemanticReview, prepare_review
from marketlens.target import TargetEvidence
from marketlens.vocabulary import offering_options
from marketlens.workflow import run_research


def page(key, host, title, text):
    return Source(id=key, kind="discovery", url=f"https://{host}/products/{key}", title=title, excerpt=text)


class AbbreviatedOfferingTests(TestCase):
    def setUp(self):
        self.request = ResearchRequest(company="zscaler", industry="security platform", audience="enterprise")
        self.vendor = page(
            "offer", "zscaler.com", "Security Service Edge (SSE) | Zscaler", "Explore our SSE platform."
        )
        self.a = page("a", "guide.test", "Zscaler alternatives", "Netskope offers SSE for remote offices.")
        self.b = page(
            "b", "press.test", "Alternatives to Zscaler", "Netskope provides SSE to protect applications."
        )

    def test_explicit_and_inferred_scope_resolve_repeated_abbreviation(self):
        for category in ("security platform", "Security Service Edge"):
            req = self.request.model_copy(update={"industry": category})
            (rival,) = _rank(req, [self.vendor, self.a, self.b])
            self.assertEqual(rival.name, "Netskope")
            self.assertEqual(rival.confidence, "moderate")
            self.assertEqual(rival.unconfirmed_scope, ["enterprise"])
            self.assertCountEqual(rival.source_ids, ["offer", "a", "b"])
            self.assertIn("Security Service Edge as SSE", rival.reason)
            self.assertFalse(_rank(req, [self.vendor, self.a]))

    def test_exa_graph_rejects_a_model_verdict_citing_an_about_page_heading(self):
        class Analyst:
            def discover(self, req, pages):
                self.about = next(p.id for p in pages if "About" in p.title)
                self.compare = next(p.id for p in pages if "Windglass" in p.title)
                return DiscoveryPlan(
                    topics=[],
                    proposals=[
                        Proposal(
                            name="Windglass",
                            task_terms=["traffic inspection"],
                            source_ids=[self.compare],
                            relationship="direct",
                        )
                    ],
                )

            def verify_competitors(self, request):
                self.offers = [t.task for t in request.targets]
                return SemanticReview(
                    decisions=[
                        SemanticDecision(
                            name="Windglass",
                            verdict="same_task",
                            target_source_id=self.about,
                            target_task="About Zscaler",
                            rival_task="traffic inspection",
                            rival_source_ids=[self.compare],
                        )
                    ]
                )

        pages = [
            page("about", "zscaler.com", "About Zscaler | Zscaler Inc", "Learn more about our company."),
            self.vendor,
            self.a,
            self.b,
            page("c", "review.test", "Zscaler vs Windglass", "Windglass provides traffic inspection."),
        ]

        def lookup(query, **options):
            discovery = "alternatives to" in query or "company overview" in query
            return {
                "results": [{"url": p.url, "title": p.title, "content": p.excerpt} for p in pages]
                if discovery
                else []
            }

        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(
            patch("httpx.HTTPTransport.handle_request", side_effect=AssertionError("Offline only"))
        )
        self.enterContext(patch("marketlens.exa.ExaClient.search", side_effect=lookup))
        for req in [ResearchRequest(company="zscaler"), self.request]:
            analyst = Analyst()
            provider = ExaResearch("offline")
            self.addCleanup(provider.close)
            report = run_research(
                req,
                research=provider,
                analyst=analyst,
                control=RunControl(RunPolicy(search_provider="exa", search_limit=8)),
            )
            self.assertEqual(report.request, req)
            self.assertEqual(analyst.offers, ["Security Service Edge"])
            self.assertEqual([p.candidate.name for p in report.profiles], ["Netskope"])
            self.assertEqual(report.inferred_category, "" if req.industry else "Security Service Edge")
            self.assertTrue(report.offering_refs if req.industry else report.category_refs)
            self.assertNotIn("About Zscaler", render_markdown(report))
            self.assertEqual(report.usage.model_calls, 2)
            self.assertLessEqual(report.usage.searches, 8)

    def test_no_static_lookup_or_unrelated_category(self):
        scope = ResearchRequest(company="Windglass", industry="routing software")
        vendor = page(
            "v",
            "windglass.com",
            "Windglass | Dynamic Routing Optimization (DRO)",
            "Our DRO software for logistics.",
        )
        a = page("a", "first.test", "Windglass alternatives", "FleetPath provides DRO for vans.")
        b = page(
            "b", "second.test", "Alternatives to Windglass", "FleetPath offers DRO for freight operators."
        )
        (rival,) = _rank(scope, [vendor, a, b])
        self.assertEqual(rival.name, "FleetPath")
        self.assertFalse(_rank(scope.model_copy(update={"industry": "warehouse software"}), [vendor, a, b]))
        self.assertFalse(_rank(scope, [a, b]))

    def test_binding_requires_exact_initials_a_branded_page_and_scope(self):
        for changes in (
            {"url": "https://unrelated.test/products/offer"},
            {"title": "Software Service Desk (SSE) | Zscaler"},
            {"title": "Secure Storage Environment (SSE) | Zscaler"},
            {"excerpt": "A provider of other products."},
            {"excerpt": "We do not sell an SSE platform."},
            {"title": "Security Service Edge (SSE) | Another"},
        ):
            with self.subTest(changes=changes):
                self.assertFalse(
                    _rank(self.request, [self.vendor.model_copy(update=changes), self.a, self.b])
                )
        stock = page(
            "stock", "stocks.test", "Annual report", "Zscaler (NASDAQ: SSE) reported its quarterly earnings."
        )
        self.assertFalse(_rank(self.request, [self.vendor, self.a, self.b, stock]))

    def test_borrowed_task_negation_and_issuer_annotations_fail(self):
        for text in (
            "Netskope offers payroll, OtherCo provides SSE.",
            "Netskope says OtherCo provides SSE.",
            "Netskope integrates with an SSE platform.",
            "Netskope (NYSE: SSE) provides payroll.",
            "Netskope does not offer SSE.",
        ):
            with self.subTest(text=text):
                ranks = _rank(
                    self.request, [self.vendor, self.a, self.b.model_copy(update={"excerpt": text})]
                )
                self.assertNotIn("Netskope", [c.name for c in ranks])

    def test_headings_cannot_become_offerings(self):
        for title in (
            "About Zscaler | Zscaler Inc",
            "About Us | Windglass",
            "Replace Legacy Systems for Better Security | Windglass",
        ):
            self.assertFalse(
                offering_options("zscaler" if "Zscaler" in title else "Windglass", title, title=True)
            )
        self.assertFalse(offering_options("Windglass", "Windglass is a fast-growing company.", title=False))
        self.assertFalse(
            offering_options(
                "Windglass",
                "Windglass provides the technology and expertise to manage operations.",
                title=False,
            )
        )

    def test_review_of_a_short_task_and_precise_skip_reasons(self):
        plan = DiscoveryPlan(
            topics=[],
            proposals=[
                Proposal(name="Netskope", task_terms=["SSE"], source_ids=["a", "b"], relationship="direct")
            ],
        )
        profile = TargetEvidence(Candidate(name="zscaler", reason="Target"))

        def check(pages):
            screen = ReviewScreen()
            request = prepare_review(self.request, profile, [], pages, plan, (), screen=screen)
            return request, screen

        request, screen = check([self.a, self.b])
        self.assertIsNone(request)
        self.assertIn("requested company", screen.explanation())
        request, screen = check([self.vendor, self.a])
        self.assertIsNone(request)
        self.assertIn("independent", screen.explanation())
        request, screen = check([self.vendor, self.a, self.b])
        self.assertEqual(request.options[0].task, "SSE")
        self.assertEqual(request.targets[0].task, "Security Service Edge")
        self.assertEqual(request.scope, self.request)

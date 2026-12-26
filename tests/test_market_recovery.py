"""Synthetic comparisons through the production graph. No provider requests leave the process."""

import os
from datetime import date
from unittest import TestCase
from unittest.mock import patch

import httpx

from marketlens.discovery import DiscoveryPlan, Proposal
from marketlens.models import ResearchRequest, RunPolicy
from marketlens.runtime import RunControl
from marketlens.search import TavilyResearch
from marketlens.workflow import run_research
from tests.test_discovery_scope import row


def comparisons(target, first, second, task, adjacent):
    return [
        row("https://guide.test/one", f"{target} vs {first}", f"{target} and {first} compete in {task}."),
        row(
            "https://trade.test/two",
            f"{target} vs {second}",
            f"{second} competes with {target} in {task} and {adjacent}.",
        ),
    ]


class Planner:
    def discover(self, req, pages):
        # The proposals cite different tasks. Only the first task appears in both comparisons.
        return DiscoveryPlan(
            topics=["oilfield services", "drilling equipment"],
            proposals=[
                Proposal(
                    name=name,
                    source_ids=[p.id for p in pages if name in p.title],
                    task_terms=[term],
                    relationship="direct",
                )
                for name, term in (("Halliburton", "oilfield services"), ("SLB", "drilling equipment"))
            ],
        )


class MarketRecoveryTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("offline")))
        self.enterContext(
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("offline"))
        )
        self.search = self.enterContext(
            patch("marketlens.search.TavilyClient.search", side_effect=self.lookup)
        )
        self.reviews = comparisons(
            "Baker Hughes", "Halliburton", "SLB", "oilfield services", "drilling equipment"
        )
        self.news = []

    def lookup(self, query, topic, **options):
        if topic == "news":
            return {"results": self.news}
        return {"results": self.reviews if "alternatives to" in query else []}

    def research(self, company="Baker Hughes", *, industry="", model=True):
        self.search.reset_mock()
        provider = TavilyResearch("offline")
        self.addCleanup(provider.close)
        req = ResearchRequest(company=company, industry=industry, max_depth="openai" if model else "tavily")
        brief = run_research(req, research=provider, analyst=Planner() if model else None)
        self.assertEqual(brief.request, req)
        self.assertEqual(brief.usage.model_calls, int(model))
        self.assertEqual(brief.usage.searches, self.search.call_count)
        self.assertLessEqual(brief.usage.searches, brief.usage.search_limit)
        self.assertFalse(brief.baseline.candidate.domain)
        self.assertFalse(any("official pricing" in c.kwargs["query"] for c in self.search.call_args_list))
        return brief

    def assert_recovered(self, brief, task, names):
        self.assertEqual(brief.inferred_category.casefold(), task)
        self.assertCountEqual([p.candidate.name for p in brief.profiles], names)
        self.assertCountEqual([s.url for s in brief.sources], [r["url"] for r in self.reviews])
        self.assertCountEqual(brief.category_refs, [s.id for s in brief.sources])
        for p in brief.profiles:
            self.assertEqual(p.candidate.confidence, "weak")
            self.assertEqual(len(p.candidate.source_ids), 1)
            self.assertFalse(p.features or p.pricing or p.news)

    def test_two_grounded_names_can_share_a_category_without_product_or_website_evidence(self):
        brief = self.research()
        self.assertIn("grounded 2 proposed names", " ".join(brief.discovery_notes))
        self.assert_recovered(brief, "oilfield services", ["Halliburton", "SLB"])

    def test_tickers_in_the_joint_claim_do_not_break_the_pair_or_change_the_source(self):
        self.reviews[0]["content"] = (
            "Baker Hughes (NASDAQ: BKR) and Halliburton (NYSE: HAL) compete in oilfield services."
        )
        brief = self.research()
        self.assert_recovered(brief, "oilfield services", ["Halliburton", "SLB"])
        self.assertEqual(
            [s.excerpt for s in brief.sources if s.id in brief.alias_refs], [self.reviews[0]["content"]]
        )

    def test_quick_scan_can_read_competing_supplier_names_from_titles_in_another_market(self):
        self.reviews = comparisons(
            "Windward", "Northline", "Redstone", "industrial filtration", "water treatment"
        )
        brief = self.research("Windward", model=False)
        self.assert_recovered(brief, "industrial filtration", ["Northline", "Redstone"])

    def test_explicit_buyer_task_takes_precedence(self):
        brief = self.research(industry="drilling equipment")
        self.assertFalse(brief.inferred_category or brief.category_refs)
        self.assertEqual([p.candidate.name for p in brief.profiles], ["SLB"])

    def test_competing_business_lines_resolve_by_comparisons_and_use_a_targeted_query(self):
        # No site or pricing authority is granted by the two publisher profiles.
        company = "Aster North"
        profiles = [
            row(
                "https://business.test/a",
                "Profile",
                "Aster North provides industrial filters. Aster North offers marine engines.",
            ),
            row(
                "https://publisher.test/b",
                "Profile",
                "Aster North Company is a global supplier built around two operating segments: "
                "Industrial Filters & Equipment, or IFE, and Marine Engines, or ME.",
            ),
        ]
        rival = row(
            "https://general.test/sellers",
            "Supplier profile",
            "Dewpoint makes industrial filters for water treatment.",
        )
        pair = row(
            "https://guide.test/compare",
            "Aster North vs Dewpoint",
            "Dewpoint offers industrial filters for large facilities.",
        )

        class Suggested:
            def discover(self, req, pages):
                return DiscoveryPlan(
                    topics=["marine engines"],
                    proposals=[
                        Proposal(
                            name="Dewpoint",
                            source_ids=[p.id for p in pages if p.url == rival["url"]],
                            task_terms=["industrial filters"],
                            relationship="direct",
                        )
                    ],
                )

        def lookup(query, **options):
            if "official website" in query:
                return {"results": profiles}
            if "alternatives to" in query:
                return {"results": [rival]}
            if '"Aster North" vs "Dewpoint"' in query and "industrial filters" in query.lower():
                return {"results": [pair]}
            return {"results": []}

        self.search.side_effect = lookup
        provider = TavilyResearch("offline")
        self.addCleanup(provider.close)
        brief = run_research(
            ResearchRequest(company=company),
            research=provider,
            analyst=Suggested(),
            control=RunControl(RunPolicy(search_limit=8)),
        )
        self.assertLessEqual(self.search.call_count, 8)
        self.assertEqual(brief.inferred_category.casefold(), "industrial filters")
        self.assertEqual(len(brief.category_refs), 2)
        self.assertEqual([p.candidate.name for p in brief.profiles], ["Dewpoint"])
        self.assertFalse(brief.baseline.candidate.domain)

    def assert_unresolved(self):
        self.news = [
            row("https://news.test/event", "Baker Hughes launches new office", "The office opened today.")
            | {"published_date": date.today().isoformat()}
        ]
        brief = self.research()
        self.assertFalse(brief.profiles or brief.inferred_category or brief.category_refs)
        self.assertTrue(brief.usage.partial)
        self.assertEqual([s.kind for s in brief.sources], ["news"])

    def test_competitors_own_pages_cannot_supply_two_independent_votes(self):
        self.reviews[0]["url"] = "https://halliburton.com/compare"
        self.reviews[1]["url"] = "https://slb.com/compare"
        self.assert_unresolved()

    def test_negation_and_rival_only_claims_cannot_establish_the_target_market(self):
        for first, second in (
            (
                "Baker Hughes and Halliburton do not compete in oilfield services.",
                "SLB does not compete with Baker Hughes in oilfield services or drilling equipment.",
            ),
            (
                "Halliburton provides oilfield services.",
                "SLB provides oilfield services and drilling equipment.",
            ),
        ):
            with self.subTest(first=first):
                self.reviews[0]["content"] = first
                self.reviews[1]["content"] = second
                self.assert_unresolved()

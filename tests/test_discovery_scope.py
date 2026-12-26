"""Synthetic vendor copy and comparisons through the real graph, with network access blocked."""

import json
import os
from datetime import date
from unittest import TestCase
from unittest.mock import patch

import httpx

from marketlens.discovery import DiscoveryPlan, Proposal
from marketlens.models import ResearchRequest, RunPolicy
from marketlens.runtime import RunControl
from marketlens.search import TavilyResearch
from marketlens.workflow import ResearchError, run_research
from tests.test_openrouter import CONFIG
from tests.test_planner_transport import output_schema, response


def row(url, title, content):
    return {"url": url, "title": title, "content": content}


def vendor(name, host, title, description):
    return [
        row(f"https://{host}/", title, description),
        row(f"https://{host}/about", f"About {name}", f"{name} was established in 1998."),
    ]


def comparisons(name, rival, category):
    return [
        row(
            f"https://trade.test/{rival}",
            f"{name} vs {rival}",
            f"{rival} provides {category} for enterprises.",
        ),
        row(
            f"https://guide.test/{rival}",
            f"{name} vs {rival}",
            f"{rival} offers {category} for buyers in Europe.",
        ),
    ]


class DiscoveryScopeTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={}))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("offline")))
        self.enterContext(
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("offline"))
        )
        self.search = self.enterContext(
            patch("marketlens.search.TavilyClient.search", side_effect=self.lookup)
        )

    def lookup(self, query, **kwargs):
        results = []
        if "official website" in query and self.name in query:
            results = self.vendor
        elif "alternatives to" in query or "vs competitors" in query:
            results = self.reviews
        return {"results": results, "usage": {"credits": 1}}

    def research(self, name, pages, reviews, industry=""):
        self.search.reset_mock()
        self.name = name
        self.vendor = pages
        self.reviews = reviews
        provider = TavilyResearch("offline")
        self.addCleanup(provider.close)
        req = ResearchRequest(company=name, industry=industry, max_depth="tavily")
        brief = run_research(req, mode="tavily", research=provider)
        self.assertEqual(brief.request, req)
        self.assertEqual(brief.usage.model_calls, 0)
        self.assertEqual(brief.usage.searches, self.search.call_count)
        self.assertLessEqual(brief.usage.searches, 8)
        return brief

    def test_name_only_uses_a_specific_offering_supported_by_comparisons(self):
        for name, host, title, description, rival, category in (
            (
                "CrowdStrike",
                "crowdstrike.com",
                "AI-Native Cybersecurity Platform | CrowdStrike",
                "CrowdStrike offers endpoint protection and cloud security on a single platform.",
                "SentinelOne",
                "endpoint protection",
            ),
            (
                "Baker Hughes",
                "bakerhughes.com",
                "Baker Hughes | Energy Technology Company",
                "Baker Hughes provides oilfield services and industrial technology for energy customers.",
                "Halliburton",
                "oilfield services",
            ),
            (
                "Genesys",
                "genesys.com",
                "Genesys | AI-Powered Experience Orchestration",
                "Genesys provides cloud contact center software for customer service teams.",
                "Five9",
                "cloud contact center software",
            ),
        ):
            with self.subTest(company=name):
                reviews = comparisons(name, rival, category)
                brief = self.research(name, vendor(name, host, title, description), reviews)
                self.assertEqual(brief.inferred_category, category)
                self.assertEqual([p.candidate.name for p in brief.profiles], [rival])
                sources = {s.id: s for s in brief.sources}
                self.assertEqual(len(brief.category_refs), 1)
                evidence = sources[brief.category_refs[0]]
                self.assertEqual(evidence.url, f"https://{host}/")
                self.assertIn(category, evidence.excerpt)
                self.assertNotIn(category, evidence.title.casefold())
                self.assertCountEqual(
                    [sources[ref].url for ref in brief.profiles[0].candidate.source_ids],
                    [review["url"] for review in reviews],
                )

    def test_submitted_category_wins_even_when_more_comparisons_support_the_body(self):
        reviews = comparisons("Genesys", "Five9", "cloud contact center software")
        reviews += comparisons("Genesys", "WavePath", "call routing")[:1]
        brief = self.research(
            "Genesys",
            vendor(
                "Genesys",
                "genesys.com",
                "Genesys | AI-Powered Experience Orchestration",
                "Genesys provides cloud contact center software for customer service teams.",
            ),
            reviews,
            industry="call routing",
        )
        self.assertFalse(brief.inferred_category)
        self.assertFalse(brief.category_refs)
        self.assertEqual([p.candidate.name for p in brief.profiles], ["WavePath"])

    def test_unrelated_vendor_and_comparison_pages_cannot_identify_the_requested_company(self):
        with self.assertRaisesRegex(ResearchError, "product category"):
            self.research(
                "MissingWorks",
                vendor(
                    "Other Company",
                    "othercompany.com",
                    "Other Company | Contact Center Software",
                    "Other Company offers cloud contact center software.",
                ),
                comparisons("Other Company", "Five9", "cloud contact center software"),
            )
        self.assertFalse(any("official pricing" in c.kwargs["query"] for c in self.search.call_args_list))

    def test_openrouter_gets_the_original_name_only_scope_and_can_refine_an_overview(self):
        # Simulate the HTTP transport only. Exercise the configured model adapter,
        # the structured response, the search cap and the actual ranking checks.
        for name, host, title, text, rival, industry in (
            (
                "CrowdStrike",
                "crowdstrike.com",
                "CrowdStrike",
                "CrowdStrike is a global leader in cybersecurity.",
                "SentinelOne",
                "cybersecurity",
            ),
            (
                "Baker Hughes",
                "bakerhughes.com",
                "Energy Technology | Baker Hughes",
                "Baker Hughes helps producers manage costs through oilfield services.",
                "Halliburton",
                "oilfield services",
            ),
            (
                "Genesys",
                "genesys.com",
                "Genesys Cloud CX",
                "Genesys empowers organizations through its cloud contact center software.",
                "Five9",
                "cloud contact center software",
            ),
        ):
            with self.subTest(name=name):
                self.name = name
                self.vendor = [row(f"https://{host}/", title, text)]
                self.reviews = comparisons(name, rival, industry)
                self.search.reset_mock()
                requests = []

                def reply(request, industry=industry, rival=rival, requests=requests):
                    body = json.loads(request.content)
                    requests.append(body)
                    payload = json.loads(body["messages"][-1]["content"])
                    refs = [p["id"] for p in payload["pages"] if rival in p["title"]]
                    return response(
                        body,
                        {
                            "topics": ["invented search category", industry],
                            "proposals": [
                                {
                                    "name": rival,
                                    "source_ids": refs,
                                    "task_terms": [industry],
                                    "relationship": "direct",
                                }
                            ],
                        },
                    )

                with (
                    patch("marketlens.workflow.dotenv_values", return_value=CONFIG),
                    patch.object(httpx.HTTPTransport, "handle_request", side_effect=reply),
                ):
                    brief = run_research(
                        ResearchRequest(company=name), control=RunControl(RunPolicy(search_limit=8))
                    )
                self.assertEqual([output_schema(b)["name"] for b in requests], ["DiscoveryPlan"])
                payload = json.loads(requests[0]["messages"][-1]["content"])
                self.assertEqual(payload["scope"]["industry"], "")
                self.assertEqual(brief.usage.model_calls, 1)
                self.assertEqual(brief.usage.metrics.reported_calls, 1)
                self.assertLessEqual(self.search.call_count, 8)
                self.assertEqual([p.candidate.name for p in brief.profiles], [rival])
                self.assertEqual(brief.inferred_category, industry)
                self.assertTrue(brief.category_refs)
                self.assertFalse(brief.baseline.candidate.domain)
                self.assertFalse(
                    any(
                        "invented search category" in call.kwargs["query"]
                        for call in self.search.call_args_list
                    )
                )

    def test_quick_scan_explains_why_no_model_was_used(self):
        with self.assertRaisesRegex(ResearchError, "Quick Scan used search results"):
            self.research("NoResults", [], [])

    def task_only(self, pages, reviews, extra=()):
        """The planner found a rival's task, but supplied no target topics."""
        self.name = "crowdstrike"
        self.vendor = pages
        self.reviews = reviews
        self.search.reset_mock()

        def lookup(query, **options):
            if options.get("topic") == "news" and "crowdstrike" in query:
                story = row(
                    "https://news.test/new",
                    "CrowdStrike announces an update",
                    "CrowdStrike released an update.",
                )
                return {"results": [dict(story, published_date=date.today().isoformat())]}
            if 'vs "SentinelOne"' in query:
                return {"results": list(extra)}
            return self.lookup(query, **options)

        self.search.side_effect = lookup

        class Planner:
            def discover(self, req, pages):
                return DiscoveryPlan(
                    topics=[],
                    proposals=[
                        Proposal(
                            name="SentinelOne",
                            source_ids=[p.id for p in pages if "SentinelOne" in p.title],
                            task_terms=["endpoint protection"],
                            relationship="direct",
                        )
                    ],
                )

        provider = TavilyResearch("offline")
        self.addCleanup(provider.close)
        result = run_research(
            ResearchRequest(company=self.name),
            research=provider,
            analyst=Planner(),
            control=RunControl(RunPolicy(search_limit=8)),
        )
        self.assertLessEqual(self.search.call_count, 8)
        self.assertEqual(result.usage.model_calls, 1)
        self.assertFalse(result.request.industry)
        self.assertFalse(result.baseline.candidate.domain)
        return result

    def test_grounded_task_unlocks_a_shared_category_in_either_order(self):
        reviews = comparisons("CrowdStrike", "SentinelOne", "endpoint protection")
        reviews[0]["content"] = "Both CrowdStrike Falcon and SentinelOne provide endpoint protection."
        reviews[1]["content"] = "SentinelOne and CrowdStrike Falcon are endpoint protection platforms."
        brief = self.task_only([], reviews)
        self.assertEqual(brief.inferred_category, "endpoint protection")
        self.assertEqual(len(brief.category_refs), 2)
        self.assertEqual([p.candidate.name for p in brief.profiles], ["SentinelOne"])
        self.assertCountEqual(brief.profiles[0].candidate.source_ids, brief.category_refs)

    def test_directory_and_comparison_headings_can_ground_the_market_without_a_model(self):
        # Synthetic version of two distinct heading layouts in the live search.
        reviews = comparisons("Windberry", "Suncloud", "water filtration")
        reviews.extend(
            [
                row(
                    "https://directory.test/catalog",
                    "Windberry Flow Suite Alternatives",
                    "# Water Filtration - Midmarket Top Windberry Flow Suite Alternatives and Competitors\n"
                    "## Top seller reviews",
                ),
                row(
                    "https://buyers.test/picks",
                    "The best alternatives to Windberry for water filtration: 8 options",
                    "See how suppliers compare on replacement costs.",
                ),
            ]
        )
        brief = self.research("Windberry", [], reviews)
        self.assertEqual(brief.inferred_category.casefold(), "water filtration")
        self.assertEqual([p.candidate.name for p in brief.profiles], ["Suncloud"])
        self.assertFalse(brief.baseline.candidate.domain)
        self.assertCountEqual(
            [s.url for s in brief.sources if s.id in brief.category_refs], [r["url"] for r in reviews[-2:]]
        )
        for title in (
            "Best alternatives to Windberry for life insurance",
            "Alternatives to OtherCo for water filtration",
            "Best alternatives to Windberry for water filtration site:spam.test",
            "Windberry alternatives without water filtration",
            "Alternatives to Windberry for water filtration without a subscription",
        ):
            reviews[-1]["title"] = title
            with self.subTest(title=title), self.assertRaisesRegex(ResearchError, "product category"):
                self.research("Windberry", [], reviews)

    def test_unresolved_category_uses_a_targeted_search_and_rechecks_the_evidence(self):
        reviews = comparisons("CrowdStrike", "SentinelOne", "endpoint protection")
        reviews[0]["content"] = "CrowdStrike and SentinelOne both offer endpoint protection."
        reviews[1]["title"] = "SentinelOne vs CrowdStrike: endpoint protection compared"
        brief = self.task_only([], reviews[:1], reviews[1:])
        self.assertTrue(
            any(
                '"crowdstrike" vs "SentinelOne"' in c.kwargs["query"]
                and "endpoint protection" in c.kwargs["query"]
                for c in self.search.call_args_list
            )
        )
        self.assertEqual(len(brief.category_refs), 2)
        self.assertEqual([p.candidate.name for p in brief.profiles], ["SentinelOne"])

    def test_branded_promotional_copy_needs_a_separate_comparison(self):
        branded = [row("https://crowdstrike.com/", "CrowdStrike", "Stop breaches with endpoint protection.")]
        reviews = comparisons("CrowdStrike", "SentinelOne", "endpoint protection")
        brief = self.task_only(branded, reviews)
        self.assertEqual(len(brief.category_refs), 1)
        self.assertEqual(brief.inferred_category, "endpoint protection")
        self.assertEqual([p.candidate.name for p in brief.profiles], ["SentinelOne"])

    def test_rival_only_or_copied_comparisons_do_not_establish_a_market(self):
        # News keeps the baseline available, like the original partial report.
        baseline = [row("https://crowdstrike.com/", "CrowdStrike", "CrowdStrike (NASDAQ: CRWD)")]
        for copy in (False, True):
            reviews = comparisons("CrowdStrike", "SentinelOne", "endpoint protection")
            if copy:
                for review in reviews:
                    review["content"] = "CrowdStrike and SentinelOne provide endpoint protection."
            brief = self.task_only(baseline, reviews)
            self.assertFalse(brief.inferred_category)
            self.assertFalse(brief.profiles)
            self.assertTrue(brief.usage.partial)
            self.assertIn("could not be ranked", " ".join(brief.discovery_notes))
            self.assertFalse(any("CRWD" in c.kwargs["query"] for c in self.search.call_args_list))

    def test_product_slug_can_identify_a_category_without_authorizing_pricing(self):
        reviews = comparisons("Windberry", "Suncloud", "water filtration")
        heading = "Water filtration | Windberry"
        content = "Windberry supplies water filtration for industrial buyers."
        for path in ("solutions/filtration-units", "capabilities/water-filtration", "windberry-flow"):
            with self.subTest(path=path):
                brief = self.research(
                    "Windberry", [row(f"https://windberry.com/{path}", heading, content)], reviews
                )
                self.assertEqual(brief.inferred_category.casefold(), "water filtration")
                self.assertEqual([p.candidate.name for p in brief.profiles], ["Suncloud"])
                self.assertFalse(brief.baseline.candidate.domain)
                self.assertFalse(
                    any("official pricing" in c.kwargs["query"] for c in self.search.call_args_list)
                )
        for path in ("blog/filtration", "partners/filtration", "compare/filtration"):
            with self.subTest(path=path), self.assertRaises(ResearchError):
                self.research("Windberry", [row(f"https://windberry.com/{path}", heading, content)], reviews)

    def test_missing_company_does_not_trigger_a_model_charge(self):
        self.name = "NoResults"
        self.vendor = self.reviews = []
        with (
            patch("marketlens.workflow.dotenv_values", return_value=CONFIG),
            patch.object(httpx.HTTPTransport, "handle_request") as http,
        ):
            with self.assertRaisesRegex(ResearchError, "Discovery skipped the model"):
                run_research(ResearchRequest(company=self.name))
            http.assert_not_called()

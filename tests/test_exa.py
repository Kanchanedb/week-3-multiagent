"""Synthetic Exa responses at the HTTP boundary. No network access or account charges."""

import json
import os
from datetime import date, timedelta
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock, patch

import httpx

from marketlens.analysis import extract
from marketlens.comparison import Decision
from marketlens.models import Briefing, Candidate, ResearchRequest, RunPolicy
from marketlens.providers import configured_search
from marketlens.replay import ScriptedModel
from marketlens.report import render_markdown
from marketlens.runtime import EvidenceCache, InterruptedRun, RunControl
from marketlens.search import ExaResearch, TavilyResearch, company_label
from marketlens.workflow import ResearchError, run_research

KEY = "synthetic-search-key"
REQ = ResearchRequest()
RIVAL = Candidate(name="Trello", domain="trello.com", reason="Compared with Asana.")


def page(url="https://guide.test/review", **values):
    return {
        "url": url,
        "title": "Asana vs Trello",
        "highlights": ["Trello offers project management for small teams in the United States."],
        **values,
    }


def reply(request):
    body = json.loads(request.content)
    query = body["query"]
    if body["numResults"] == 10:
        if "alternatives to" in query or query.endswith("direct alternatives"):
            hit = page()
        else:
            hit = page(
                "https://review.test/tools",
                highlights=["Trello supports project tracking for small teams in the US."],
            )
    else:
        name = query.split('"')[1]
        site = f"https://{name.lower()}.com/"
        if "startPublishedDate" in body:
            hit = page(
                site + "news",
                title=f"{name} launches planning boards",
                highlights=[f"{name} updates project management."],
                publishedDate=f"{date.today()}T07:15:00Z",
            )
        elif "maxAgeHours" in body["contents"]:
            hit = page(
                site + "pricing",
                title=f"{name} plans",
                highlights=["Core USD 12 per user per month billed annually."],
            )
        else:
            hit = page(
                site + "product",
                title=f"{name} product",
                highlights=[
                    f"{name} supports Kanban boards for project tracking.",
                    f"{name} is built for small teams.",
                ],
            )
    return httpx.Response(200, json={"results": [hit], "costDollars": {"total": 0.007}})


class ExaTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.settings = {"EXA_API_KEY": KEY, "TAVILY_API_KEY": "other-account", "LLM_PROVIDER": "openrouter"}
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value=self.settings))
        self.http = self.enterContext(patch.object(httpx.HTTPTransport, "handle_request", side_effect=reply))
        self.tavily = self.enterContext(
            patch("marketlens.search.TavilyClient.search", side_effect=AssertionError("offline"))
        )
        self.addCleanup(self.tavily.assert_not_called)

    def adapter(self, **options):
        control = RunControl(RunPolicy(**options))
        self.addCleanup(control.close)
        research = ExaResearch(KEY)
        self.addCleanup(research.close)
        research.bind_run(control, REQ.company)
        return research

    def test_config_priority_and_missing_exa_key_fail_before_io(self):
        self.assertEqual(configured_search({}), "tavily")
        self.assertEqual(configured_search(self.settings), "exa")
        self.settings["SEARCH_PROVIDER"] = "tavily"
        self.assertEqual(configured_search(self.settings), "tavily")
        os.environ["SEARCH_PROVIDER"] = " EXA "
        self.assertEqual(configured_search(self.settings), "exa")
        del self.settings["EXA_API_KEY"]
        with self.assertRaisesRegex(ResearchError, "EXA_API_KEY"):
            run_research(REQ, "tavily")
        os.environ["SEARCH_PROVIDER"] = "bad"
        with self.assertRaisesRegex(ResearchError, "SEARCH_PROVIDER"):
            run_research(REQ, "tavily")
        with self.assertRaises(ValueError):
            ExaResearch("", keyless=True)
        self.http.assert_not_called()

    def test_exa_overrides_tavily_for_auto_and_quick_preserving_verified_sources(self):
        self.settings["SEARCH_PROVIDER"] = "tavily"
        for mode in ("auto", "tavily"):
            self.http.reset_mock()
            control = RunControl(RunPolicy(search_provider="exa"))
            brief = run_research(ResearchRequest(max_depth="tavily"), mode, control=control)
            usage = brief.usage
            self.assertEqual((usage.searches, usage.model_calls), (8, 0))
            self.assertEqual(usage.metrics.policy.search_provider, "exa")
            self.assertEqual(usage.metrics.search_credits, 0)
            self.assertEqual(usage.metrics.search_receipts, 8)
            self.assertEqual(usage.metrics.exa_cost_usd, Decimal("0.056"))
            self.assertEqual(usage.metrics.estimated_usd, Decimal("0.056"))
            self.assertEqual([p.candidate.name for p in brief.profiles], ["Trello"])
            self.assertTrue(brief.baseline.pricing and brief.baseline.news and brief.profiles[0].features)
            self.assertFalse(usage.partial, brief.warnings)
            self.assertEqual(brief, Briefing.model_validate_json(brief.model_dump_json()))
            report = render_markdown(brief)
            self.assertIn("Exa searches", report)
            self.assertIn("Exa estimate USD 0.056", report)
            self.assertNotIn("Tavily", report)
            self.assertNotIn(KEY, brief.model_dump_json())
            self.assertEqual(self.http.call_count, usage.searches)
            for call in self.http.call_args_list:
                request = call.args[0]
                self.assertEqual((request.method, str(request.url)), ("POST", "https://api.exa.ai/search"))
                self.assertEqual(request.headers["x-api-key"], KEY)
                self.assertNotIn("authorization", request.headers)
                self.assertNotIn(KEY, request.content.decode())
                self.assertNotIn("other-account", str(request.headers))
                self.assertLessEqual(request.extensions["timeout"]["read"], 18)
                payload = json.loads(request.content)
                self.assertEqual(payload["type"], "auto")
                self.assertIn(payload["numResults"], (5, 10))
                self.assertEqual(payload["contents"]["highlights"], {"maxCharacters": 2200})
                self.assertFalse({"search_depth", "include_answer", "topic"}.intersection(payload))

    def test_model_and_delegated_paths_share_exa_with_no_extra_searches(self):
        analyst = Mock()
        analyst.analyze.side_effect = lambda pick, pages, req: extract(pick, pages, req, date.today())
        analyst.conclude.side_effect = lambda req, base, rivals: Decision(
            lead="Trello",
            baseline_feature_id=base.features[0].source_ids[0],
            rival_feature_id=rivals[0].features[0].source_ids[0],
            news_id=None,
        )
        for mode, options in (
            ("openai", {"analyst": analyst}),
            ("deepagents", {"deep_model": ScriptedModel()}),
        ):
            with self.subTest(mode=mode):
                self.http.reset_mock()
                brief = run_research(REQ, mode, **options)
                self.assertTrue(brief.profiles[0].features)
                self.assertEqual(brief.mode, mode)
                self.assertGreater(brief.usage.model_calls, 0)
                if mode == "deepagents":
                    self.assertGreater(brief.usage.tool_calls, 0)
                    self.assertEqual(brief.usage.delegations["company-research"], 2)
                self.assertEqual(self.http.call_count, brief.usage.searches)
                self.assertEqual(brief.usage.searches, 8)
                self.assertIn("Exa + OpenRouter", render_markdown(brief))
                self.assertNotIn(KEY, brief.model_dump_json())

    def test_scoped_filters_are_translated_and_checked_locally(self):
        research = self.adapter()
        start = date.today() - timedelta(days=REQ.news_days - 1)

        def response(request):
            return httpx.Response(
                200,
                json={
                    "results": [
                        page("https://wrong.test/pricing", title="Trello plans"),
                        page(
                            "https://trello.com/pricing",
                            title="Trello plans",
                            highlights=[],
                            text="Trello Core USD 9 per month.",
                        ),
                        page(
                            "https://press.test/new",
                            title="Trello launches boards",
                            publishedDate=f"{start}T01:00:00Z",
                        ),
                        page(
                            "https://press.test/old",
                            title="Trello launches boards",
                            publishedDate=str(start - timedelta(days=1)),
                        ),
                        page(
                            "https://press.test/future",
                            title="Trello launches boards",
                            publishedDate=str(date.today() + timedelta(days=1)),
                        ),
                    ]
                },
            )

        self.http.side_effect = response
        prices = research.scoped_search(REQ, RIVAL, "pricing", "annual terms")
        self.assertEqual([s.url for s in prices], ["https://trello.com/pricing"])
        price = json.loads(self.http.call_args.args[0].content)
        self.assertEqual(price["includeDomains"], ["trello.com"])
        self.assertEqual(price["contents"]["maxAgeHours"], 24)
        news = research.scoped_search(REQ, RIVAL, "news", "board launches")
        self.assertEqual([s.published for s in news], [start])
        regular = json.loads(self.http.call_args.args[0].content)
        self.assertEqual(regular["startPublishedDate"], f"{start}T00:00:00Z")
        self.assertNotIn("includeDomains", regular)
        self.assertFalse(research.follow_up(REQ, RIVAL, "news"))
        follow_up = json.loads(self.http.call_args.args[0].content)
        self.assertEqual(follow_up["includeDomains"], ["trello.com"])
        self.assertEqual(follow_up["startPublishedDate"], regular["startPublishedDate"])

    def test_screening_deduplication_and_no_generated_summary_as_evidence(self):
        self.http.side_effect = None
        self.http.return_value = httpx.Response(
            200,
            json={
                "results": [
                    None,
                    page("https://private.internal/"),
                    page("https://bad.test/", title=KEY),
                    page("https://bad.test/s", highlights=[], summary="Invented"),
                    page("https://bad.test/p", highlights=[None, KEY]),
                    page("https://guide.test/review?utm_source=x", highlights=[42, "First", "Second"]),
                    page(),
                ]
            },
        )
        research = self.adapter()
        uuid_key = "01234567-89ab-cdef-0123-456789abcdef"
        self.assertEqual(company_label(uuid_key), "")
        with self.assertRaises(ValueError):
            research.discover(ResearchRequest(company=uuid_key))
        for phrase in ("site:evil.test", KEY, uuid_key):
            with self.assertRaises(ValueError):
                research.scoped_search(REQ, None, "discovery", phrase)
        for phrase in ("buyer reviews", "Buyer  reviews"):
            pages = research.scoped_search(REQ, None, "discovery", phrase)
            self.assertEqual(
                [(s.url, s.excerpt) for s in pages], [("https://guide.test/review", "First\nSecond")]
            )
        self.http.assert_called_once()

    def test_no_redirect_retry_or_private_diagnostics_on_failure(self):
        self.http.side_effect = None
        for status in (301, 401, 402, 403, 429, 500, 200):
            research = self.adapter()
            self.http.reset_mock()
            self.http.return_value = httpx.Response(
                status, headers={"Location": "https://other.test"}, json={"error": KEY}
            )
            with self.assertRaisesRegex(RuntimeError, "Exa") as failure:
                research.scoped_search(REQ, None, "discovery", "market")
            self.assertNotIn(KEY, str(failure.exception))
            self.assertNotIn(KEY, str(research.warnings))
            self.assertEqual(research.blocked, status in (401, 402, 403, 429))
            if research.blocked:
                with self.assertRaises(RuntimeError):
                    research.gather(REQ, RIVAL)
            self.http.assert_called_once()

    def test_provider_and_account_partition_the_same_cached_query(self):
        cache = EvidenceCache()

        def lookup(research):
            self.addCleanup(research.close)
            control = RunControl(cache=cache)
            self.addCleanup(control.close)
            research.bind_run(control, REQ.company)
            pages = research.scoped_search(REQ, None, "discovery", "buyer reviews")
            control.publish(pages)
            return research.attempts

        self.assertEqual(lookup(ExaResearch(KEY)), 1)
        self.assertEqual(lookup(ExaResearch(KEY)), 0)
        self.assertEqual(lookup(ExaResearch("second-key")), 1)
        with patch.object(TavilyResearch, "_search", return_value={"results": []}) as search:
            self.assertEqual(lookup(TavilyResearch(KEY)), 1)
            search.assert_called_once()
        self.assertEqual(self.http.call_count, 2)

    def test_exa_budget_reserves_before_dispatch_and_stops_after_overrun(self):
        for cap, reason in ((0, "spending limit"), (1, "USD per Exa search")):
            with self.assertRaisesRegex(ResearchError, reason):
                run_research(REQ, "tavily", control=RunControl(RunPolicy(limit_usd=cap)))
        self.http.assert_not_called()
        research = self.adapter(limit_usd=1, search_usd="0.006")
        research.scoped_search(REQ, None, "discovery", "buyer reviews")
        self.assertIn("Exa reported more", research.control.reason)
        self.assertEqual(research.control.metrics(set(), 1, 0).accounted_usd, Decimal("0.007"))
        with self.assertRaises(InterruptedRun):
            research.control.search()
        self.http.assert_called_once()

    def test_unreported_exa_cost_is_not_treated_as_free(self):
        for rate in (None, Decimal("0.01")):
            control = RunControl(RunPolicy(search_provider="exa", search_usd=rate))
            self.addCleanup(control.close)
            control.search()
            control.search_receipt({"total": 0.007})
            control.search()
            for invalid in (None, "0", True, -1, float("inf")):
                control.search_receipt({"total": invalid})
            metrics = control.metrics(set(), 2, 0)
            self.assertEqual(metrics.search_receipts, 1)
            self.assertEqual(metrics.exa_cost_usd, Decimal("0.007"))
            self.assertEqual(metrics.estimated_usd, Decimal("0.02") if rate else None)
            self.assertIn("Exa estimated USD 0.007 (1/2 receipts)", control.attempted())

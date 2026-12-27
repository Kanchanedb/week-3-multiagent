"""Simulate Context.dev at the HTTP boundary. No provider traffic."""

import json
import os
from datetime import date
from unittest import TestCase
from unittest.mock import patch

import httpx

from marketlens.context_dev import SCRAPE_URL, SEARCH_URL
from marketlens.context_pages import enrich_product
from marketlens.intelligence import improve_discovery
from marketlens.models import Briefing, Candidate, ResearchRequest, RunPolicy
from marketlens.providers import configured_search
from marketlens.replay import ScriptedModel
from marketlens.report import render_markdown
from marketlens.runtime import EvidenceCache, RunControl
from marketlens.search import ContextResearch
from marketlens.workflow import ResearchError, run_research

REQ = ResearchRequest()
KEY = "offline-context-secret"
GUIDE = "https://fieldnotes.com/review"
VENDOR = "https://asana.com/product"
OVERVIEW = "https://www.windglass.com/products/inspection"


def page(url, title, text, **extra):
    return {"url": url, "title": title, "highlights": [text], **extra}


def response(*rows):
    return httpx.Response(200, json={"results": list(rows), "key_metadata": {"credits_consumed": 2}})


def markdown(url, text):
    return httpx.Response(
        200,
        json={
            "url": url,
            "markdown": {"success": True, "data": text},
            "key_metadata": {"credits_consumed": 1},
        },
    )


def reply(request):
    body = json.loads(request.content)
    if str(request.url) == SCRAPE_URL:
        url = body["url"]
        if url in (GUIDE, "https://editorial.com/tools"):
            return markdown(
                url,
                "Trello offers project management for small teams in the United States. Trello supports Kanban boards.",
            )
        name = url.split("/")[2].split(".")[0].title()
        return markdown(
            url, f"{name} supports Kanban boards for project tracking. {name} is built for small teams."
        )
    if str(request.url) != SEARCH_URL:
        raise AssertionError("Unexpected request")
    query = body["query"]
    if body["limit"] == 10:
        if "alternatives to" in query:
            return response(
                page(
                    GUIDE,
                    "Asana vs Trello",
                    "Trello offers project management for small teams in the United States.",
                )
            )
        return response(
            page(
                "https://editorial.com/tools",
                "Asana vs Trello",
                "Trello supports project tracking for small teams in the US.",
            )
        )
    name = query.split('"')[1]
    site = f"https://{name.lower()}.com/"
    if "date" in body["index"]:
        return response(
            page(
                site + "news",
                f"{name} launches planning boards",
                f"{name} updates project management.",
                published_at=f"{date.today()}T07:15:00Z",
            )
        )
    if "pricing" in query:
        return response(
            page(site + "pricing", f"{name} pricing", "Core USD 12 per user per month billed annually.")
        )
    return response(
        page(site + "product", f"{name} product", f"{name} offers Kanban boards for project tracking.")
    )


class ContextWorkflowTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.settings = {"CONTEXT_DEV_API_KEY": KEY, "EXA_API_KEY": "other-account", "SEARCH_PROVIDER": "exa"}
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value=self.settings))
        self.http = self.enterContext(patch.object(httpx.HTTPTransport, "handle_request", side_effect=reply))
        for path in ("TavilyClient.search", "ExaClient.search"):
            other = self.enterContext(
                patch("marketlens.search." + path, side_effect=AssertionError("wrong provider"))
            )
            self.addCleanup(other.assert_not_called)

    def reads(self):
        return [
            json.loads(c.args[0].content)["url"]
            for c in self.http.call_args_list
            if str(c.args[0].url) == SCRAPE_URL
        ]

    def adapter(self, cache=None, **kwargs):
        control = RunControl(RunPolicy(search_provider="context", context_scrape=True, **kwargs), cache=cache)
        self.addCleanup(control.close)
        provider = ContextResearch(KEY)
        self.addCleanup(provider.close)
        provider.bind_run(control, REQ.company)
        return provider

    def test_provider_priority_aliases_and_no_unrequested_fallback(self):
        self.assertEqual(configured_search({"CONTEXT_DEV_API_KEY": KEY}), "context")
        for key, expected in (("TAVILY_API_KEY", "tavily"), ("EXA_API_KEY", "exa")):
            self.assertEqual(configured_search({key: "present", "CONTEXT_DEV_API_KEY": KEY}), expected)
        for name in ("context", "Context.dev", "context_dev"):
            self.settings["SEARCH_PROVIDER"] = name
            self.assertEqual(configured_search(self.settings), "context")
        del self.settings["CONTEXT_DEV_API_KEY"]
        with self.assertRaisesRegex(ResearchError, "CONTEXT_DEV_API_KEY"):
            run_research(REQ, "tavily")
        with self.assertRaises(ValueError):
            ContextResearch("", keyless=True)
        self.http.assert_not_called()

    def test_quick_and_auto_never_read_pages_by_default(self):
        self.settings["SEARCH_PROVIDER"] = "context"
        for mode in ("tavily", "auto"):
            self.http.reset_mock()
            brief = run_research(ResearchRequest(max_depth="tavily"), mode)
            self.assertEqual([p.candidate.name for p in brief.profiles], ["Trello"])
            self.assertTrue(brief.baseline.pricing and brief.baseline.features and brief.baseline.news)
            usage = brief.usage
            self.assertEqual((usage.searches, usage.model_calls, usage.metrics.context_scrapes), (8, 0, 0))
            self.assertEqual((usage.metrics.search_credits, usage.metrics.search_receipts), (16, 8))
            self.assertEqual(self.reads(), [])
            self.assertNotIn(KEY, brief.model_dump_json())
            self.assertIn("Context.dev", render_markdown(brief))
            for call in self.http.call_args_list:
                request = call.args[0]
                self.assertEqual(str(request.url), SEARCH_URL)
                self.assertEqual(request.headers["authorization"], "Bearer " + KEY)
                self.assertNotIn("other-account", str(request.headers))
                self.assertNotIn(KEY, request.content.decode())

    def test_deep_uses_selected_provider_and_promotes_useful_pages_without_double_counting(self):
        policy = RunPolicy(search_provider="context", context_scrape=True)
        brief = run_research(REQ, "deepagents", deep_model=ScriptedModel(), control=RunControl(policy))
        self.assertEqual(self.reads(), ["https://editorial.com/tools", VENDOR])
        usage = brief.usage
        self.assertEqual(usage.searches, self.http.call_count)
        self.assertEqual(usage.metrics.context_scrapes, 2)
        self.assertEqual(usage.metrics.search_credits, usage.searches * 2 - 2)
        self.assertTrue(brief.baseline.positioning)
        self.assertEqual([p.candidate.name for p in brief.profiles], ["Trello"])
        self.assertEqual([s.url for s in brief.sources if s.scraped and s.kind == "features"], [VENDOR])
        self.assertEqual(sum(s.url == self.reads()[0] for s in brief.sources), 1)
        self.assertIn("Context.dev page", render_markdown(brief))
        self.assertNotIn("Tavily", render_markdown(brief))
        self.assertEqual(Briefing.model_validate_json(brief.model_dump_json()), brief)

    def test_page_read_shared_limit_preserves_product_slots(self):
        for cap, expected in ((6, []), (8, [GUIDE])):
            self.http.reset_mock()
            policy = RunPolicy(search_provider="context", context_scrape=True, search_limit=cap)
            brief = run_research(REQ, "tavily", control=RunControl(policy))
            self.assertEqual(self.reads(), expected)
            self.assertLessEqual(brief.usage.searches, cap)
            self.assertEqual(self.http.call_count, brief.usage.searches)
            self.assertTrue(brief.baseline.features and brief.profiles[0].features)

    def test_transient_page_failure_keeps_excerpt_and_never_retries(self):
        def reject(request):
            if str(request.url) == SCRAPE_URL:
                return httpx.Response(503, text="private " + KEY)
            return reply(request)

        self.http.side_effect = reject
        policy = RunPolicy(search_provider="context", context_scrape=True)
        brief = run_research(REQ, "tavily", control=RunControl(policy))
        self.assertEqual(self.reads(), [GUIDE])
        self.assertTrue(brief.usage.partial)
        self.assertTrue(brief.profiles[0].features)
        self.assertIn("page read request failed", str(brief.warnings))
        self.assertNotIn(KEY, brief.model_dump_json())
        self.assertEqual(brief.usage.metrics.search_receipts, brief.usage.searches - 1)

    def test_only_observed_safe_urls_can_be_read_and_cache_requires_new_search_scope(self):
        cache = EvidenceCache()
        adapter = self.adapter(cache)
        _, pages = adapter.discover(REQ)
        page = next(s for s in pages if s.url == GUIDE)
        for changes in ({"url": "https://unseen.com/path"}, {"kind": "features"}, {"url": GUIDE + "?id=1"}):
            self.assertIsNone(adapter.read_page(page.model_copy(update=changes)))
        self.assertEqual(self.reads(), [])
        rich = adapter.read_page(page)
        self.assertTrue(rich.scraped)
        self.assertIsNone(adapter.read_page(page))
        adapter.control.publish([rich])
        second = self.adapter(cache, limit_usd=0)
        self.assertIsNone(second.read_page(page))
        _, cached = second.discover(REQ)
        self.assertEqual(cached, [page])
        self.assertEqual(second.read_page(page), rich)
        self.assertEqual(second.attempts, 0)
        self.assertEqual(self.reads(), [GUIDE])

    def test_unsafe_result_and_reflected_key_do_not_reach_page_evidence(self):
        def unsafe(request):
            if str(request.url) == SCRAPE_URL:
                return markdown(GUIDE, "credential " + KEY)
            return response(
                page(GUIDE, "Asana vs Trello", "Trello supports project management."),
                page(
                    "https://external.com/path?user=1",
                    "Asana vs Trello",
                    "Trello supports project management.",
                ),
            )

        self.http.side_effect = unsafe
        adapter = self.adapter()
        _, pages = adapter.discover(REQ)
        self.assertEqual(len(pages), 2)
        for source in pages:
            self.assertIsNone(adapter.read_page(source))
        self.assertEqual(self.reads(), [GUIDE])
        self.assertNotIn(KEY, str(adapter.warnings))

    def test_company_lookup_can_supply_missing_vendor_context_before_ranking(self):
        def windglass(request):
            body = json.loads(request.content)
            if str(request.url) == SCRAPE_URL:
                return markdown(body["url"], "Navigation menu\n" * 300 + "Our DRO software for logistics.")
            if body["limit"] == 10:
                return response(
                    page(GUIDE, "Windglass alternatives", "FleetPath provides DRO for vans."),
                    page(
                        "https://editorial.com/route",
                        "Alternatives to Windglass",
                        "FleetPath offers DRO for freight operators.",
                    ),
                )
            if body["limit"] == 6 and '"Windglass"' in body["query"]:
                return response(
                    page(
                        OVERVIEW,
                        "Windglass | Dynamic Routing Optimization (DRO)",
                        "Explore all our products.",
                    )
                )
            return response()

        self.http.side_effect = windglass
        policy = RunPolicy(search_provider="context", context_scrape=True)
        scope = ResearchRequest(company="Windglass", industry="routing software")
        brief = run_research(scope, "tavily", control=RunControl(policy))
        self.assertEqual(self.reads(), [OVERVIEW])
        self.assertEqual([p.candidate.name for p in brief.profiles], ["FleetPath"])
        self.assertIn(OVERVIEW, [s.url for s in brief.sources if s.scraped])
        self.assertEqual(len(brief.profiles[0].candidate.source_ids), 3)
        self.assertLessEqual(brief.usage.searches, 8)

    def test_malformed_results_cannot_hide_reported_charges(self):
        for response_body in (b'{"results":null}', b"not JSON"):
            with self.subTest(body=response_body):
                self.http.side_effect = lambda request, body=response_body: httpx.Response(
                    200, content=body, headers={"X-Credits-Used": "4"}
                )
                provider = self.adapter(search_usd="0.01", limit_usd="0.10")
                with self.assertRaises(RuntimeError):
                    provider.investigate_company(REQ, REQ.company)
                self.assertTrue(provider.blocked)
                self.assertEqual(provider.control.metrics(set(), 1, 0).search_credits, 4)

    def test_product_read_cannot_drop_a_ticker_link(self):
        def ticker(request):
            if str(request.url) == SCRAPE_URL:
                return markdown(VENDOR, "Asana supports planning boards. Asana is built for small teams.")
            return response(page(VENDOR, "Asana product", "Asana (NYSE: ASAN) supports planning boards."))

        self.http.side_effect = ticker
        provider = self.adapter()
        target = Candidate(name="Asana", domain="asana.com", reason="Synthetic")
        sources = provider.scoped_search(REQ, target, "features", "planning boards")
        self.assertEqual(enrich_product(provider, REQ, target, sources, date.today()), sources)
        self.assertEqual(self.reads(), [VENDOR])

    def test_unrelated_product_line_does_not_erase_target_offering(self):
        def unrelated(request):
            if str(request.url) == SCRAPE_URL:
                return markdown(OVERVIEW, "Windglass builds fleet scheduling software.")
            return response(page(OVERVIEW, "Windglass products", "Windglass builds heat pumps."))

        self.http.side_effect = unrelated
        for industry in ("heat pumps", ""):
            self.http.reset_mock()
            scope = ResearchRequest(company="Windglass", industry=industry)
            provider = self.adapter()
            target = Candidate(name=scope.company, reason="Synthetic")
            rivals, pages = provider.discover(scope)
            result = improve_discovery(provider, scope, target, rivals, pages, "tavily", None)
            self.assertEqual(self.reads(), [OVERVIEW])
            self.assertEqual([s.excerpt for s in result.pages], ["Windglass builds heat pumps."])
            self.assertEqual(result.scope.industry, "heat pumps")

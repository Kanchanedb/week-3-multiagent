"""Offline checks for Context.dev attempts, credit accounting and page provenance."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from unittest import TestCase

from pydantic import ValidationError

from marketlens.models import AgentUsage, Briefing, ResearchRequest, RunMetrics, RunPolicy, Source
from marketlens.report import BriefView, render_markdown
from marketlens.runtime import EvidenceCache, InterruptedRun, RunControl
from tests.test_runtime import request


def activity(meter, count):
    return AgentUsage(
        searches=count,
        search_limit=meter.policy.search_limit or 8,
        model_calls=0,
        model_limit=0,
        tool_calls=0,
        tool_limit=0,
        notes=0,
        metrics=meter.metrics(set(), count, 0),
    )


class ContextBudgetTests(TestCase):
    def meter(self, **changes):
        settings = {"search_provider": "context", "search_usd": "0.01", "search_limit": 8}
        meter = RunControl(RunPolicy.model_validate(settings | changes))
        self.addCleanup(meter.close)
        return meter

    def test_requires_explicit_provider_permission_and_a_rate_if_capped(self):
        for provider in (None, "exa", "tavily"):
            with self.subTest(provider=provider), self.assertRaises(ValidationError):
                RunPolicy(search_provider=provider, context_scrape=True)
        with self.assertRaises(ValidationError):
            self.meter(context_scrape="false")
        meter = self.meter(search_usd=None, limit_usd=1)
        with self.assertRaisesRegex(InterruptedRun, "not enabled"):
            meter.search(scrape=True)
        with self.assertRaisesRegex(InterruptedRun, "Context.dev requires an API key"):
            meter.search(keyless=True)
        with self.assertRaisesRegex(InterruptedRun, "USD per Context.dev credit"):
            meter.search()
        self.assertIn("0 search attempts", meter.attempted())
        self.assertEqual(activity(meter, 0).metrics.accounted_usd, 0)

    def test_page_and_search_attempts_share_the_cap_and_the_spending_limit(self):
        meter = self.meter(search_limit=3, context_scrape=True, limit_usd="0.04")
        meter.search()
        meter.search(scrape=True)
        with self.assertRaisesRegex(InterruptedRun, "spending limit"):
            meter.search()
        meter.search(scrape=True)
        with self.assertRaisesRegex(InterruptedRun, "request limit"):
            meter.search()
        metrics = activity(meter, 3).metrics
        self.assertEqual(metrics.context_scrapes, 2)
        self.assertEqual(metrics.estimated_usd, Decimal("0.04"))
        self.assertIn("1 search attempt · 2 page read attempts", meter.attempted())
        self.assertIn("Context.dev credit usage unavailable", meter.attempted())

    def test_two_read_limit_is_atomic_and_leaves_web_capacity(self):
        meter = self.meter(context_scrape=True)

        def admit(_):
            try:
                meter.search(scrape=True)
                return True
            except InterruptedRun:
                return False

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(admit, range(30))), 2)
        meter.search()
        self.assertEqual(activity(meter, 3).metrics.accounted_usd, Decimal("0.04"))

    def test_only_a_valid_receipt_for_the_right_operation_releases_its_reservation(self):
        meter = self.meter(context_scrape=True, limit_usd="0.03")
        meter.search()
        meter.search_receipt({"credits": 0}, scrape=True)
        meter.search(scrape=True)
        for invalid in (None, "1", True, -1, 1.5):
            meter.search_receipt({"credits": invalid})
        self.assertEqual(activity(meter, 2).metrics.estimated_usd, Decimal("0.03"))
        meter.search_receipt({"credits": 0}, scrape=True)
        meter.search_receipt({"credits": 0}, scrape=True)
        meter.search_receipt({"credits": 1})
        meter.search()
        metrics = activity(meter, 3).metrics
        self.assertEqual((metrics.search_receipts, metrics.search_credits), (2, 1))
        self.assertEqual(metrics.estimated_usd, Decimal("0.03"))
        self.assertIn("Context.dev reported 1 credit (2/3 receipts)", meter.attempted())
        self.assertNotIn("Tavily", meter.attempted())

    def test_burst_reports_raise_cost_and_stop_all_capped_dispatch(self):
        for scrape, credits in ((False, 4), (True, 2)):
            with self.subTest(scrape=scrape):
                meter = self.meter(context_scrape=True, limit_usd=1)
                meter.search(scrape=scrape)
                meter.search_receipt({"credits": credits}, scrape=scrape)
                self.assertTrue(meter.stopped)
                self.assertIn("Context.dev reported more credits", meter.reason)
                with self.assertRaises(InterruptedRun):
                    meter.search()
                with self.assertRaises(InterruptedRun):
                    meter.request(request(), output_limit=1000)
                self.assertEqual(meter.http_calls, 0)
                metrics = activity(meter, 1).metrics
                self.assertEqual(metrics.search_credits, credits)
                self.assertEqual(metrics.accounted_usd, credits * Decimal("0.01"))

    def test_uncapped_runs_keep_credit_receipts_even_without_a_usd_rate(self):
        for rate in (None, Decimal("0.01")):
            meter = self.meter(search_usd=rate)
            meter.search()
            meter.search_receipt({"credits": 4})
            meter.search()
            metrics = activity(meter, 2).metrics
            self.assertEqual(metrics.estimated_usd, None if rate is None else Decimal("0.06"))
            self.assertEqual((metrics.search_credits, metrics.search_receipts), (4, 1))
            self.assertFalse(meter.stopped)

    def test_serialization_omits_defaults_and_rejects_impossible_page_activity(self):
        meter = self.meter()
        metrics = activity(meter, 0).metrics
        self.assertNotIn("context_scrape", RunPolicy().model_dump())
        self.assertNotIn("context_scrapes", metrics.model_dump())
        for field in ("context_scrapes", "keyless_searches"):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                RunMetrics.model_validate(metrics.model_dump() | {field: 1})
        meter = self.meter(context_scrape=True)
        meter.search(scrape=True)
        with self.assertRaises(ValidationError):
            activity(meter, 0)
        with self.assertRaises(ValidationError):
            RunMetrics.model_validate(activity(meter, 1).metrics.model_dump() | {"context_scrapes": 3})

    def test_report_and_cache_distinguish_a_page_read_from_a_matching_excerpt(self):
        meter = self.meter(context_scrape=True)
        meter.search()
        meter.search_receipt({"credits": 2})
        meter.search(scrape=True)
        meter.cache = EvidenceCache()
        excerpt = Source(id="s", url="https://guide.test/tools", title="Supplier guide", kind="discovery")
        self.assertNotIn("scraped", excerpt.model_dump())
        page = excerpt.model_copy(update={"scraped": True})
        meter.stage("snippet", [excerpt])
        meter.stage("page", [page])
        meter.publish([page])
        self.assertIsNone(meter.cache.get("snippet", "discovery", "expired"))
        self.assertIsNotNone(meter.cache.get("page", "discovery", "expired"))
        brief = Briefing(
            request=ResearchRequest(),
            as_of=date(2026, 12, 25),
            mode="tavily",
            headline="Synthetic company profile",
            summary="No verified alternatives.",
            counterpoint="Coverage is limited.",
            action="Confirm the market.",
            usage=activity(meter, 2),
            profiles=[],
            sources=[page],
        )
        self.assertEqual(Briefing.model_validate_json(brief.model_dump_json()), brief)
        self.assertEqual(BriefView(brief).usage_rows(), [("Context.dev requests", 2, 8)])
        text = render_markdown(brief)
        self.assertIn("1 web search attempt · 1 page read attempt", text)
        self.assertIn("2 credits reported · 1/2 receipts", text)
        self.assertIn("[Supplier guide](https://guide.test/tools) · discovery · Context.dev page", text)
        self.assertNotIn("Tavily", text)
        self.assertNotIn("Exa", text)

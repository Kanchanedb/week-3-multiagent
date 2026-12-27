"""Offline checks for reader-facing usage, using synthetic requests and archived samples."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import TestCase

import httpx

from marketlens.models import AgentUsage, Briefing, ResearchRequest, RunPolicy
from marketlens.runtime import InterruptedRun, RunControl
from marketlens.usage_display import final_usage, live_usage


class UsageDisplayTests(TestCase):
    def meter(self, **settings):
        self.now = 0
        meter = RunControl(RunPolicy(**settings), clock=lambda: self.now)
        self.addCleanup(meter.close)
        return meter

    @staticmethod
    def report(meter, partial=False):
        progress = meter.progress()
        usage = AgentUsage(
            searches=progress.searches,
            search_limit=progress.policy.search_limit or 15,
            model_calls=progress.model_calls,
            tool_calls=0,
            notes=0,
            partial=partial,
            metrics=meter.metrics(set(), progress.searches, progress.model_calls),
        )
        return Briefing(
            request=ResearchRequest(company="Example"),
            as_of=date(2026, 12, 27),
            mode="openai",
            headline="Example",
            summary="",
            counterpoint="",
            action="",
            profiles=[],
            sources=[],
            usage=usage,
        )

    def test_elapsed_and_remaining_time_use_the_run_clock_and_original_budget(self):
        meter = self.meter(search_limit=15, limit_usd="0.50", search_usd="0.01")
        for _ in range(7):
            meter.search()
        self.now = 36
        self.assertEqual(
            live_usage(meter, ai_limit=2),
            "1m 24s remaining · Searches 7/15 · AI calls 0/2 · Estimated cost USD 0.07 of 0.50",
        )
        self.now = 46
        report = self.report(meter)
        before = report.model_dump_json()
        self.now = 60
        self.assertEqual(
            final_usage(report),
            "Completed in 46s · 7 searches · 0 AI calls · Estimated cost USD 0.07 of 0.50",
        )
        self.assertEqual(report.model_dump_json(), before)

    def test_unknown_search_cost_never_looks_free_and_exa_can_resolve_it(self):
        meter = self.meter(search_provider="exa", search_limit=3)
        meter.search()
        self.assertIn("Estimate unavailable", live_usage(meter))
        self.assertIn("Estimate unavailable", final_usage(self.report(meter)))
        meter.search_receipt({"total": 0.00043})
        self.assertIn("Estimated cost USD 0.00043", live_usage(meter))
        self.assertIn("1 search · 0 AI calls · Estimated cost USD 0.00043", final_usage(self.report(meter)))
        meter.search()
        self.assertIn("Estimate unavailable", live_usage(meter))
        self.assertNotIn("Estimated cost USD", final_usage(self.report(meter, partial=True)))

    def test_model_holds_are_separate_until_a_receipt_arrives(self):
        meter = self.meter(
            search_usd="0.01", input_per_million=1, output_per_million=2, context_tokens=10000, limit_usd=1
        )
        meter.search()
        request = httpx.Request("POST", "https://example.test", json={"max_output_tokens": 1000})
        meter.request(request, output_limit=1000)
        for status in (live_usage(meter, ai_limit=6), final_usage(self.report(meter, partial=True))):
            self.assertIn("Estimate unavailable", status)
            self.assertIn("USD 0.01 accounted for", status)
            self.assertIn("USD 0.012 reserved", status)
            self.assertIn("Limit USD 1.00", status)
            self.assertNotIn("$", status)
        self.assertIn("AI calls 1/6", live_usage(meter, ai_limit=6))
        meter.response(
            httpx.Response(200, request=request, json={"usage": {"input_tokens": 500, "output_tokens": 250}})
        )
        self.assertIn("1 AI call · Estimated cost USD 0.011 of 1.00", final_usage(self.report(meter)))
        self.assertNotIn("reserved", live_usage(meter))

    def test_context_page_reads_consume_request_slots(self):
        meter = self.meter(search_provider="context", search_limit=8, context_scrape=True, search_usd=0.01)
        meter.search()
        meter.search(scrape=True)
        self.assertIn("Context.dev requests 2/8", live_usage(meter))
        self.assertIn(
            "2 Context.dev requests · 0 AI calls · Estimated cost USD 0.03", final_usage(self.report(meter))
        )

    def test_cancel_and_deadline_keep_usage_visible_and_do_not_claim_completion(self):
        meter = self.meter(search_limit=8, limit_usd=0, search_usd=1)
        with self.assertRaises(InterruptedRun):
            meter.search()
        meter.cancel()
        self.assertIn("Research cancelled. · Searches 0/8", live_usage(meter))
        self.assertIn("Estimated cost USD 0.00 of 0.00", live_usage(meter))
        meter = self.meter(deadline_seconds=75)
        self.now = 75
        self.assertIn("Research deadline reached.", live_usage(meter))
        self.assertIn("Partial results in 1m 15s", final_usage(self.report(meter, partial=True)))

    def test_parallel_readings_pair_counts_with_the_same_accounted_amount(self):
        meter = self.meter(search_limit=25, search_usd="0.013")

        def run_one(_):
            meter.search()
            return meter.progress()

        with ThreadPoolExecutor(max_workers=8) as pool:
            readings = list(pool.map(run_one, range(25)))
        for reading in readings:
            self.assertEqual(reading.estimated_usd, Decimal("0.013") * reading.searches)
        self.assertEqual(meter.progress().searches, 25)

    def test_archives_and_replays_do_not_imply_new_provider_charges(self):
        samples = Path(__file__).resolve().parents[1] / "samples"
        for path in samples.glob("asana*.json"):
            brief = Briefing.model_validate_json(path.read_bytes())
            text = final_usage(brief)
            if brief.usage:
                self.assertIn("Simulated run", text)
                self.assertIn("No provider requests", text)
                self.assertNotIn("USD", text)
            else:
                self.assertEqual(text, "")

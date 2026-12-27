"""V1.3 billing, cache and deadline contracts. Rates and provider data are synthetic."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from threading import Event
from time import monotonic
from unittest import TestCase
from unittest.mock import patch

import httpx
from pydantic import ValidationError, create_model

from marketlens.models import Briefing, ResearchRequest, RunPolicy, Source
from marketlens.report import render_markdown
from marketlens.runtime import EvidenceCache, InterruptedRun, RunControl
from marketlens.workflow import ResearchError, run_research

RATES = {"search_usd": "0.01", "input_per_million": "1", "output_per_million": "2", "context_tokens": 10000}
REQ = ResearchRequest()
STRATEGY = ResearchRequest(objective="strategy", detailed_recommendations=True)


def request():
    return httpx.Request("POST", "https://example.test/v1/responses", json={"max_output_tokens": 1000})


def reply(req, inputs, outputs):
    return httpx.Response(
        200, request=req, json={"usage": {"input_tokens": inputs, "output_tokens": outputs}}
    )


class MeterTests(TestCase):
    def meter(self, cap="0.12", **options):
        meter = RunControl(RunPolicy(limit_usd=cap, **RATES), **options)
        self.addCleanup(meter.close)
        return meter

    def test_failed_search_distinguishes_missing_receipts_from_zero_credits(self):
        meter = self.meter()
        self.assertEqual(meter.attempted(), "0 search attempts · 0 model requests")
        for _ in range(4):
            meter.search()
        meter.search_receipt({"credits": False})
        summary = meter.attempted()
        self.assertIn("4 search attempts · 0 model requests", summary)
        self.assertIn("Tavily credit usage unavailable", summary)
        self.assertNotIn("0 credits", summary)
        self.assertNotIn("Model usage", summary)
        meter.search_receipt({"credits": 0})
        self.assertIn("Tavily reported 0 credits (1/4 receipts)", meter.attempted())

    def test_attempts_separate_tavily_receipts_from_model_reports(self):
        meter = self.meter()
        for _ in range(2):
            meter.search()
        meter.search_receipt({"credits": 1})
        a, b = request(), request()
        for req in (a, b):
            meter.request(req, output_limit=1000)
        self.assertIn("Model usage reports received (0/2)", meter.attempted())
        meter.response(reply(a, 500, 250))
        summary = meter.attempted()
        self.assertIn("Tavily reported 1 credit (1/2 receipts)", summary)
        self.assertIn("Model usage reports received (1/2)", summary)
        self.assertIn("Check provider billing", summary)
        meter.search_receipt({"credits": 2})
        self.assertIn("Tavily reported 3 credits (2/2 receipts)", meter.attempted())

    def test_concurrent_modalities_never_overbook_the_same_allowance(self):
        meter = self.meter()

        def attempt(i):
            try:
                if i % 2:
                    meter.request(request(), output_limit=1000)
                    return 12
                meter.search()
                return 10
            except InterruptedRun:
                return 0

        with ThreadPoolExecutor(max_workers=12) as pool:
            held = sum(pool.map(attempt, range(100)))
        self.assertLessEqual(held, 120)
        self.assertGreater(held, 110)
        self.assertIn("spending limit", meter.reason)

    def test_partial_usage_settles_once_and_unreported_calls_keep_full_hold(self):
        meter = self.meter("0.024")
        a, b = request(), request()
        for req in (a, b):
            meter.request(req, output_limit=1000)
        with self.assertRaises(InterruptedRun):
            meter.search()
        answer = reply(a, 500, 250)
        meter.response(answer)
        meter.response(answer)
        meter.response(reply(b, -999, True))
        meter.search()
        metrics = meter.metrics(set(), 1, 2)
        self.assertEqual((metrics.reported_calls, metrics.input_tokens, metrics.output_tokens), (1, 500, 250))
        self.assertEqual(metrics.held_usd, Decimal("0.012"))
        self.assertIsNone(metrics.estimated_usd)
        with self.assertRaises(InterruptedRun):
            meter.search()

    def test_operator_bound_violation_stops_later_calls_and_discloses_overage(self):
        meter = self.meter("0.012")
        a = request()
        meter.request(a, output_limit=1000)
        meter.response(reply(a, 15000, 200))
        self.assertIn("exceeded", meter.reason)
        self.assertGreater(meter.metrics(set(), 0, 1).estimated_usd, meter.policy.limit_usd)
        with self.assertRaises(InterruptedRun):
            meter.search()

    def test_capped_run_rejects_a_missing_or_inflated_transport_limit(self):
        for body in ({}, {"max_output_tokens": 4000}):
            meter = self.meter()
            req = httpx.Request("POST", "https://example.test/v1/responses", json=body)
            with self.assertRaisesRegex(InterruptedRun, "output limit"):
                meter.request(req, output_limit=1200)
            self.assertEqual(meter.http_calls, 0)

    def test_fresh_report_cannot_extend_near_expiry_news(self):
        meter = self.meter()
        meter.hit(599, "news")
        self.assertEqual(meter.metrics(set(), 0, 0).reuse_seconds, 0)

    def test_invalid_policy_and_missing_rates_fail_closed(self):
        for invalid in (
            {"limit_usd": -1},
            {"search_usd": 0},
            {"input_per_million": "NaN"},
            {"context_tokens": 0},
            {"deadline_seconds": 0},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                RunPolicy.model_validate(invalid)
        meter = RunControl(RunPolicy(limit_usd=10))
        self.addCleanup(meter.close)
        with self.assertRaisesRegex(InterruptedRun, "USD per basic search"):
            meter.search()
        with self.assertRaises(InterruptedRun):
            meter.request(request(), output_limit=1200)
        self.assertEqual(meter.http_calls, 0)

    def test_cache_lifetimes_are_non_sliding_and_only_cited_work_survives(self):
        now = [0]
        cache = EvidenceCache(clock=lambda: now[0])
        meter = RunControl(cache=cache)
        self.addCleanup(meter.close)
        cited = []
        for kind in ("news", "features", "pricing", "discovery"):
            src = Source(id=kind, title="Example", kind=kind, url="https://example.test/" + kind)
            meter.stage(kind, [src])
            if kind != "discovery":
                cited.append(src)
        meter.publish(cited)
        self.assertIsNone(cache.get("discovery", "discovery", "expired"))
        now[0] = 599
        news, age = cache.get("news", "news", "expired")
        self.assertEqual(age, 599)
        news[0].title = "Do not save"
        self.assertEqual(cache.get("news", "news", "expired")[0][0].title, "Example")
        now[0] = 600
        self.assertIsNone(cache.get("news", "news", "expired"))
        now[0] = 1800
        self.assertIsNone(cache.get("pricing", "pricing", "expired"))
        self.assertIsNotNone(cache.get("features", "features", "expired"))
        now[0] = 7200
        self.assertIsNone(cache.get("features", "features", "expired"))


class RuntimeGraphTests(TestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(os.environ, {"TAVILY_API_KEY": "fake-tv", "OPENAI_API_KEY": "fake-oai"}, clear=True)
        )
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={}))
        self.search = self.enterContext(
            patch("marketlens.search.TavilyClient.search", side_effect=self.lookup)
        )
        self.http = self.enterContext(
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=self.respond)
        )
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("Offline only")))
        self.cache = EvidenceCache()
        self.missing = False

    def lookup(self, query, topic, **kwargs):
        if "alternatives to" in query or "vs competitors" in query:
            first = "alternatives to" in query
            return {
                "results": [
                    {
                        "url": "https://guide.test/tools" if first else "https://review.test/tools",
                        "title": "Asana vs Trello",
                        "content": "Trello supports project tracking for small teams in the US."
                        if first
                        else "Trello offers project management for small teams in the United States.",
                    }
                ]
            }
        name = query.split('"')[1]
        url = f"https://{name.lower()}.com/"
        if topic == "news":
            result = {
                "url": url + "news",
                "title": f"{name} launches task boards",
                "content": f"{name} updates boards.",
                "published_date": date.today().isoformat(),
            }
        elif "pricing" in query or "billing FAQ" in query:
            if self.missing and name == "Trello" and "billing FAQ" not in query:
                return {"results": []}
            result = {
                "url": url + "pricing",
                "title": name + " plans",
                "content": "Core USD 12 per user per month billed annually.",
            }
        else:
            result = {
                "url": url + "product",
                "title": name + " product",
                "content": f"{name} supports Kanban boards for project tracking.\n{name} is built for small teams.",
            }
        return {"results": [result]}

    def respond(self, req):
        data = json.loads(req.content)
        if data["text"]["format"]["name"] == "Selections":
            result = {"features": [], "pricing": None, "news": [], "positioning": None}
        else:
            context = json.loads(data["input"][-1]["content"])
            result = {
                "lead": "Trello",
                "news_id": None,
                "rival_feature_id": context["rivals"][0]["features"][0]["source_ids"][0],
                "baseline_feature_id": context["unranked_target"]["features"][0]["source_ids"][0],
            }
        return httpx.Response(
            200,
            json={
                "id": "resp_test",
                "object": "response",
                "created_at": 1,
                "status": "completed",
                "model": data["model"],
                "error": None,
                "usage": {"input_tokens": 500, "output_tokens": 250, "total_tokens": 750},
                "output": [
                    {
                        "id": "msg_test",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [{"type": "output_text", "text": json.dumps(result), "annotations": []}],
                    }
                ],
            },
        )

    def execute(self, req=REQ, *, cap="1", refresh="expired", mode="auto", cache=None, **options):
        control = RunControl(
            RunPolicy(limit_usd=cap, **RATES), cache=cache or self.cache, refresh=refresh, **options
        )
        return run_research(req, mode=mode, control=control)

    def test_auto_and_standard_charge_reported_usage_once_and_preserve_exports(self):
        for mode, calls in (("auto", 1), ("openai", 3)):
            with self.subTest(mode=mode):
                report = self.execute(STRATEGY, mode=mode, refresh="all")
                usage = report.usage
                m = usage.metrics
                self.assertFalse(usage.partial, report.warnings)
                self.assertEqual((usage.searches, usage.model_calls, m.reported_calls), (8, calls, calls))
                self.assertEqual((m.input_tokens, m.output_tokens), (500 * calls, 250 * calls))
                self.assertEqual(m.estimated_usd, Decimal("0.08") + Decimal("0.001") * calls)
                self.assertEqual(m.extra_model_calls, 1)
                self.assertEqual(m.added_fields, 0)
                self.assertIn("Research", m.stage_ms)
                self.assertLessEqual(abs(sum(m.stage_ms.values()) - m.elapsed_ms), 5)
                md = render_markdown(report)
                self.assertIn("Estimated cost", md)
                self.assertIn("Reported tokens", md)
                self.assertNotIn("fake-oai", report.model_dump_json())
                self.assertEqual(Briefing.model_validate_json(report.model_dump_json()), report)

    def test_zero_cap_never_dispatches_or_claims_paid_success(self):
        with self.assertRaisesRegex(ResearchError, "spending limit"):
            self.execute(cap="0")
        self.search.assert_not_called()
        self.http.assert_not_called()
        with self.assertRaisesRegex(ResearchError, "spending limit"):
            self.execute(cap="0", mode="deepagents")
        self.http.assert_not_called()

    def test_insufficient_headroom_for_model_keeps_verified_scan(self):
        result = self.execute(STRATEGY, cap="0.09")
        self.http.assert_not_called()
        self.assertEqual(result.usage.model_calls, 0)
        self.assertTrue(result.usage.partial)
        self.assertEqual(result.mode, "tavily")
        self.assertTrue(result.baseline.pricing)
        self.assertIn("spending limit", result.usage.metrics.stopped)
        self.assertEqual(result.usage.metrics.estimated_usd, Decimal("0.08"))

    def test_partial_cap_stops_searches_across_parallel_workers(self):
        report = self.execute(cap="0.04")
        self.assertTrue(report.usage.partial)
        self.assertEqual(self.search.call_count, 4)
        self.assertEqual(report.usage.searches, 4)
        self.assertEqual(report.usage.metrics.estimated_usd, Decimal("0.04"))
        self.assertEqual(len(report.profiles), 1)
        self.assertIn("spending limit", render_markdown(report))

    def test_cached_sources_from_before_a_module_reload_survive_standard_comparison(self):
        first = self.execute()
        self.search.reset_mock()
        earlier_source = create_model(
            "Source", **{k: v for k, v in Source.__annotations__.items() if k != "scraped"}
        )
        get = self.cache.get

        def before_reload(*args):
            pages, age = get(*args)
            return [earlier_source(**page.model_dump()) for page in pages], age

        with patch.object(self.cache, "get", side_effect=before_reload):
            result = self.execute(STRATEGY)
        self.assertEqual(result.sources, first.sources)
        self.assertEqual(result.usage.metrics.cache_hits, 8)
        self.assertEqual((result.usage.searches, result.usage.model_calls), (0, 1))
        self.search.assert_not_called()
        self.http.assert_called_once()

    def test_incremental_news_full_refresh_account_and_session_isolation(self):
        first = self.execute()
        self.assertEqual(first.usage.searches, 8)
        second = self.execute(cap="0")
        self.assertEqual((second.usage.searches, second.usage.metrics.cache_hits), (0, 8))
        self.assertEqual(second.usage.metrics.estimated_usd, Decimal("0"))
        self.assertEqual(first.profiles, second.profiles)
        self.assertFalse(second.usage.partial)
        updated = self.execute(refresh="news")
        self.assertEqual((updated.usage.searches, updated.usage.metrics.cache_hits), (2, 6))
        self.assertTrue(all(c.kwargs["topic"] == "news" for c in self.search.call_args_list[-2:]))
        self.assertEqual(self.execute(refresh="all").usage.searches, 8)
        self.assertEqual(self.execute(cache=EvidenceCache()).usage.searches, 8)
        with patch.dict(os.environ, {"TAVILY_API_KEY": "another-account"}):
            self.assertEqual(self.execute().usage.searches, 8)
        self.assertEqual(self.execute(ResearchRequest(news_days=7)).usage.searches, 2)

    def test_failed_force_refresh_does_not_revive_stale_results(self):
        self.execute()
        self.search.side_effect = TimeoutError("do not leak")
        with self.assertRaises(ResearchError):
            self.execute(refresh="all")
        self.search.side_effect = self.lookup
        self.assertEqual(self.execute().usage.searches, 8)

    def test_followup_reports_net_gain_without_double_charging(self):
        self.missing = True
        report = self.execute(ResearchRequest(follow_up=True))
        m = report.usage.metrics
        self.assertEqual((m.before_fields, m.after_fields, m.added_fields, m.lost_fields), (7, 8, 1, 0))
        self.assertEqual((m.extra_searches, m.extra_model_calls), (1, 0))
        self.assertEqual(m.estimated_usd, Decimal("0.09"))

    def test_cancel_after_discovery_preserves_shortlist_and_halts_dispatch(self):
        control = RunControl()

        def progress(text):
            if "baseline" in text:
                control.cancel()

        report = run_research(REQ, control=control, progress=progress)
        self.assertIn("cancelled", report.usage.metrics.stopped)
        self.assertEqual(report.usage.searches, 2)
        self.assertTrue(report.usage.partial)
        self.assertEqual(len(report.profiles), 1)
        self.assertTrue(report.sources)
        self.http.assert_not_called()

    def test_deadline_abandons_blocked_io_and_retains_completed_work(self):
        release = Event()
        started = Event()
        clock = [0]

        def blocked(query, **kwargs):
            if "official pricing" in query:
                started.set()
                clock[0] = 121
                release.wait(4)
            return self.lookup(query, **kwargs)

        self.search.side_effect = blocked
        before = monotonic()
        try:
            result = self.execute(clock=lambda: clock[0])
            self.assertTrue(started.is_set())
            self.assertLess(monotonic() - before, 2)
            self.assertIn("deadline", result.usage.metrics.stopped)
            self.assertTrue(result.usage.partial)
            self.assertTrue(result.profiles)
            self.assertIsNone(result.baseline.pricing)
        finally:
            release.set()

    def test_missing_openai_usage_keeps_reservation_and_does_not_invent_tokens(self):
        def no_usage(request):
            payload = self.respond(request).json()
            del payload["usage"]
            return httpx.Response(200, json=payload)

        self.http.side_effect = no_usage
        report = self.execute(STRATEGY)
        m = report.usage.metrics
        self.assertEqual((m.reported_calls, m.input_tokens, m.output_tokens), (0, 0, 0))
        self.assertIsNone(m.estimated_usd)
        self.assertEqual(m.held_usd, Decimal("0.0124"))
        self.assertIn("Unavailable", render_markdown(report))

    def test_streamlit_policy_cache_identity_news_and_refresh_on_real_graph(self):
        from pathlib import Path

        from streamlit.testing.v1 import AppTest

        from tests.test_controls import save_billing_settings

        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=8).run()

        def field(label):
            return next(f for f in app.number_input if f.label == label)

        def submit(label="Run live research"):
            next(b for b in app.button if b.label == label).click().run()
            self.assertFalse(app.exception)
            self.assertFalse(app.error)
            self.assertNotIn("live_job", app.session_state)
            return app.session_state.briefing.usage.metrics

        save_billing_settings(
            app,
            {
                "USD per basic search": 0.01,
                "Input rate": 1.0,
                "Output rate": 2.0,
                "Model context window (tokens)": 10000,
            },
        )
        field("Deadline in seconds").set_value(30)
        field("Maximum estimated spend (USD)").set_value(0.50)
        self.search.assert_not_called()
        scope = ("Asana", "project management software", "small teams", "United States")
        for field_input, value in zip(app.text_input, scope, strict=False):
            field_input.set_value(value)
        metrics = submit()
        self.assertEqual(metrics.policy.deadline_seconds, 30)
        self.assertEqual(metrics.estimated_usd, Decimal("0.08"))
        self.assertIn("Estimated cost USD 0.08 of 0.50", " ".join(item.value for item in app.caption))
        self.assertNotIn("Estimated cost", "".join(item.value for item in app.html))
        app.button(key="switch_workspace").click().run()
        self.assertFalse(app.exception)
        self.assertIn("Estimated cost", "".join(item.value for item in app.html))
        app.button(key="switch_workspace").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state.briefing.usage.metrics, metrics)
        self.assertEqual(submit(), metrics)
        self.assertTrue(app.session_state.reused)
        field("Deadline in seconds").set_value(25)
        self.assertEqual(submit().cache_hits, 8)
        self.assertFalse(app.session_state.reused)
        self.assertEqual(submit("Update news").cache_hits, 6)
        self.assertEqual(submit("Refresh").cache_hits, 0)
        self.assertEqual(self.search.call_count, 18)
        self.http.assert_not_called()

    def test_cancellation_during_model_call_keeps_scan_without_a_retry(self):
        release = Event()
        control = RunControl(RunPolicy(limit_usd=1, **RATES))

        def blocked(request):
            control.cancel()
            release.wait(4)
            return httpx.Response(429, json={"error": {"message": "private"}})

        self.http.side_effect = blocked
        try:
            start = monotonic()
            report = run_research(STRATEGY, control=control)
            self.assertLess(monotonic() - start, 2)
            self.assertEqual(self.http.call_count, 1)
            self.assertEqual(report.usage.metrics.held_usd, Decimal("0.0124"))
            self.assertTrue(report.usage.partial)
            self.assertEqual(report.mode, "tavily")
            self.assertIn("cancelled", report.usage.metrics.stopped)
            self.assertTrue(report.baseline.pricing)
        finally:
            release.set()

    def test_stop_action_rejoins_the_job_instead_of_dispatching_again(self):
        from concurrent.futures import Future
        from queue import SimpleQueue
        from unittest.mock import Mock

        from marketlens import controls

        job = controls.LiveJob(controls.Submission(REQ, "auto", False), RunControl(), Future(), SimpleQueue())
        self.addCleanup(job.control.close)

        def click_stop(label, key, on_click):
            self.assertEqual(label, "Stop research")
            on_click()
            job.future.set_result(controls.workflow.load_sample())

        with patch.object(controls, "st") as ui, patch.object(controls, "_start") as start:
            ui.session_state = Mock()
            ui.session_state.get.side_effect = lambda name: job if name == "live_job" else None
            ui.empty.return_value.button.side_effect = click_stop
            controls.run(None)
            start.assert_not_called()
            self.assertTrue(job.control.stopped)
            self.assertIn("cancelled", job.control.reason)

    def test_partial_provider_failure_recovers_only_the_missing_search(self):
        def interrupted(query, **kwargs):
            if "Trello" in query and kwargs.get("topic") == "news":
                raise TimeoutError("private account")
            return self.lookup(query, **kwargs)

        self.search.side_effect = interrupted
        partial = self.execute()
        self.assertTrue(partial.usage.partial)
        self.assertEqual(partial.usage.metrics.estimated_usd, Decimal("0.08"))
        self.assertNotIn("private account", partial.model_dump_json())
        self.search.side_effect = self.lookup
        recovered = self.execute()
        self.assertFalse(recovered.usage.partial)
        self.assertEqual(recovered.usage.searches, 1)
        self.assertEqual(recovered.usage.metrics.cache_hits, 7)
        self.assertTrue(recovered.profiles[0].news)

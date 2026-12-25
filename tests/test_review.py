"""Contracts across the review fixes. No provider or credentials required."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

import httpx
from pydantic import ValidationError

from marketlens.analysis import verify
from marketlens.models import AgentUsage, Candidate, Claim, Profile, ResearchRequest, Source
from marketlens.search import TavilyResearch
from marketlens.workflow import ModelBudget, ResearchError, run_research


def fake_search(query, **kwargs):
    if "alternatives to" in query or "vs competitors" in query:
        site = "first" if "alternatives to" in query else "second"
        return {
            "results": [
                {
                    "title": "Asana vs Trello",
                    "url": f"https://{site}.test/market",
                    "content": "Trello offers project management with kanban for small teams in the United States.",
                }
            ]
        }
    subject = query.split('"')[1]
    pricing = "official pricing" in query
    if kwargs.get("topic") == "news":
        return {"results": []}
    return {
        "results": [
            {
                "title": f"{subject} product",
                "url": f"https://{subject.lower()}.com/" + ("pricing" if pricing else "product"),
                "content": "Team USD 9 per seat per month billed annually."
                if pricing
                else f"{subject} supports project tracking using Kanban boards.",
            }
        ]
    }


class RunReviewTests(TestCase):
    def setUp(self):
        self.adapter = TavilyResearch("offline-dummy")
        self.addCleanup(self.adapter.close)
        self.search = self.enterContext(
            patch("marketlens.search.TavilyClient.search", side_effect=fake_search)
        )
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={}))
        self.enterContext(patch.dict(os.environ, {"OPENAI_API_KEY": "offline-fake"}, clear=True))

    def test_tavily_usage_matches_io_and_unverified_news_is_not_a_provider_error(self):
        brief = run_research(ResearchRequest(), research=self.adapter)
        self.assertEqual((brief.usage.model_calls, brief.usage.model_limit), (0, 0))
        self.assertEqual((brief.usage.searches, self.search.call_count), (8, 8))
        self.assertFalse(brief.usage.partial)
        self.assertTrue(brief.warnings)

    def test_invalid_model_choices_recover_facts_from_the_same_evidence(self):
        analyst = Mock()

        def invalid(candidate, sources, req):
            return Profile(candidate=candidate, pricing=Claim(text="Free forever", source_ids=["unknown"]))

        analyst.analyze.side_effect = invalid
        analyst.conclude.side_effect = RuntimeError("internal diagnostics")
        brief = run_research(ResearchRequest(), "openai", research=self.adapter, analyst=analyst)
        self.assertTrue(brief.usage.partial)
        self.assertEqual(brief.usage.model_calls, 3)
        for profile in [brief.baseline, *brief.profiles]:
            self.assertIn("USD 9", profile.pricing.text)
            self.assertTrue(profile.features)
        self.assertNotIn("Free forever", brief.model_dump_json())
        self.assertNotIn("internal diagnostics", brief.model_dump_json())
        self.assertIn("local verification recovered", " ".join(brief.warnings))

    def test_no_synthesis_for_weak_candidates(self):
        def weak(query, **options):
            if "alternatives to" in query or "vs competitors" in query:
                return {
                    "results": [
                        {
                            "title": "Asana vs Trello",
                            "url": "https://guide.test/overview",
                            "content": "Trello provides project management.",
                        }
                    ]
                }
            return fake_search(query, **options)

        self.search.side_effect = weak
        analyst = Mock()
        analyst.analyze.side_effect = lambda c, sources, r: Profile(candidate=c)
        brief = run_research(ResearchRequest(), "openai", research=self.adapter, analyst=analyst)
        self.assertEqual(brief.profiles[0].candidate.confidence, "weak")
        self.assertEqual(brief.usage.model_calls, 2)
        analyst.conclude.assert_not_called()
        self.assertNotIn("Start with Trello", brief.summary)

    def test_fixed_mode_quota_records_actual_http_requests_and_retains_evidence(self):
        def denied(request):
            return httpx.Response(
                429,
                json={
                    "error": {
                        "message": "provider private details",
                        "type": "insufficient_quota",
                        "code": "insufficient_quota",
                    }
                },
            )

        with patch.object(httpx.HTTPTransport, "handle_request", side_effect=denied) as provider:
            brief = run_research(ResearchRequest(), "openai", research=self.adapter)
        self.assertIn(provider.call_count, (1, 2))  # A second request can be in flight.
        self.assertEqual(brief.usage.model_calls, provider.call_count)
        self.assertTrue(brief.usage.partial)
        self.assertTrue(brief.baseline.features)
        self.assertIn("quota", " ".join(brief.warnings))
        self.assertNotIn("provider private details", brief.model_dump_json())

    def test_provider_failure_on_one_discovery_query_keeps_the_other(self):
        def incomplete(query, **options):
            if "alternatives to" in query:
                raise TimeoutError("internal failure")
            return fake_search(query, **options)

        self.search.side_effect = incomplete
        brief = run_research(ResearchRequest(), research=self.adapter)
        self.assertTrue(brief.usage.partial)
        self.assertTrue(brief.profiles)
        self.assertIn("discovery request failed", " ".join(brief.warnings))
        self.assertNotIn("internal failure", brief.model_dump_json())

    def test_scope_is_checked_before_search_in_every_mode(self):
        for mode in ("tavily", "openai", "deepagents"):
            with self.subTest(mode=mode), self.assertRaises(ResearchError):
                run_research(ResearchRequest(region="office@private.test"), mode, research=self.adapter)
        self.search.assert_not_called()

    def test_feature_selection_cannot_turn_a_mission_statement_into_a_capability(self):
        candidate = Candidate(name="Asana", domain="asana.com", reason="Target")
        source = Source(
            id="f",
            title="About",
            url="https://asana.com/about",
            kind="features",
            excerpt="Asana is a platform built for small teams.",
        )
        claim = Claim(text=source.excerpt, source_ids=["f"])
        profile, rejected = verify(
            Profile(candidate=candidate, features=[claim]), [source], ResearchRequest(), date.today()
        )
        self.assertEqual(rejected, 1)
        self.assertFalse(profile.features)

    def test_five_request_budget_and_stop_after_error(self):
        budget = ModelBudget()

        def try_reserve(_):
            try:
                budget.reserve()
            except ResearchError:
                return False
            return True

        with ThreadPoolExecutor(max_workers=12) as workers:
            self.assertEqual(sum(workers.map(try_reserve, range(40))), 5)
        for status in (401, 402, 403, 429):
            fresh = ModelBudget()
            fresh.response(httpx.Response(status))
            with self.assertRaises(ResearchError):
                fresh.reserve()
            self.assertEqual(fresh.calls, 0)

    def test_inconsistent_counters_fail_validation(self):
        with self.assertRaises(ValidationError):
            AgentUsage(searches=15, search_limit=14, model_calls=0, tool_calls=0, notes=0)

    def test_malformed_private_and_tokenized_citations_are_rejected(self):
        for url in (
            "https://localhost/a",
            "https://router.local/admin",
            "http://192.168.0.2/a",
            "https://x.test:90000/x",
            "https://good.test/a?api%5fkey=abc",
            "https://@source.test/a",
            "https://reader.test\\@evil.test",
            "https://api.test/#\x00",
        ):
            with self.subTest(url=url), self.assertRaises(ValidationError):
                Source(id="x", title="Test", url=url, kind="discovery")

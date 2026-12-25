"""Offline checks for Auto's bounded hand-off to a real Deep Agents specialist."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from unittest import TestCase
from unittest.mock import patch

from langchain_core.messages import HumanMessage

from marketlens.autonomous import COMPARE, RESEARCH, DeepSession
from marketlens.guard import Halt
from marketlens.models import DEEP_MODEL_LIMIT, DEEP_TOOL_LIMIT, ResearchRequest, Source
from marketlens.replay import ScriptedModel
from marketlens.search import TavilyResearch
from marketlens.workflow import load_sample


class TargetedTests(TestCase):
    def setUp(self):
        self.sample = load_sample()
        self.company = self.sample.baseline.candidate
        self.req = ResearchRequest(follow_up=True, max_depth="deepagents")
        self.adapter = TavilyResearch("offline-tavily-credential", follow_up=True)
        self.addCleanup(self.adapter.close)
        self.provider = self.enterContext(patch("marketlens.search.TavilyClient.search"))
        self.provider.return_value = {
            "results": [
                {
                    "title": "Asana plans",
                    "url": "https://asana.com/pricing",
                    "content": "The Starter plan is USD 10 per user per month, billed annually.",
                },
                {"title": "Asana prices", "url": "https://other.example/pricing", "content": "USD 1"},
            ]
        }
        self.session = DeepSession(self.adapter, ScriptedModel())

    def investigate(self, kind="pricing", prior=None):
        return self.session.investigate_gap(
            self.req, self.company, kind, prior or [], reason="Missing renewal terms"
        )

    def conclude(self):
        return self.session.conclude(
            self.req, self.sample.baseline, self.sample.profiles, self.sample.sources
        )

    def test_one_real_delegation_uses_prior_evidence_and_returns_only_new_scoped_pages(self):
        observed = []

        class Inspect(ScriptedModel):
            def next_calls(self, messages, names):
                observed.append((set(names), [m.text for m in messages if isinstance(m, HumanMessage)]))
                return super().next_calls(messages, names)

        self.session = DeepSession(self.adapter, Inspect())
        self.adapter.attempts = 14  # The same adapter has already funded the shared pass.
        prior = Source(
            id="c0_existing",
            kind="features",
            url="https://asana.com/features",
            title="Asana workflows",
            excerpt="Previously collected evidence",
        )
        pages = self.investigate(prior=[prior])
        self.assertEqual([s.url for s in pages], ["https://asana.com/pricing"])
        self.assertEqual(len(observed), 2)
        self.assertEqual(observed[0][0], {"task"})
        self.assertEqual(observed[1][0], {"search_pricing", "read_source", "save_note", "read_note"})
        assignment = next(text for text in observed[1][1] if text.startswith("Assignment data"))
        scope = json.loads(assignment.split("\n", 1)[1])
        self.assertEqual(
            (scope["subject"], scope["gap"], scope["reason"]), ("Asana", "pricing", "Missing renewal terms")
        )
        self.assertEqual(scope["prior"][0]["excerpt"], prior.excerpt)
        self.assertNotIn("offline-tavily-credential", str(observed))
        self.assertEqual(self.provider.call_args.kwargs["include_domains"], ["asana.com"])
        self.assertIn("renewal rate schedule", self.provider.call_args.kwargs["query"])
        self.assertEqual(self.conclude().lead, "ClickUp")
        usage = self.session.usage()
        self.assertEqual(usage.delegations, {RESEARCH: 1, COMPARE: 1})
        self.assertEqual((usage.model_calls, usage.tool_calls, usage.searches), (4, 4, 15))
        self.provider.assert_called_once()

    def test_parallel_same_company_has_one_follow_up_including_manual_path(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.investigate(), range(20)))
        self.assertEqual(sum(map(len, results)), 1)
        self.session.suggestions[self.company.name] = ("pricing", "renewal rate schedule")
        with self.assertRaises(Halt):
            self.session.follow_up(self.req, self.company, "news")
        self.assertEqual(self.session.usage().model_calls, 2)
        self.provider.assert_called_once()

    def test_one_news_query_retains_age_filter_and_one_features_query_uses_new_angle(self):
        self.provider.return_value = {
            "results": [
                {
                    "title": "Asana releases a calendar",
                    "url": "https://asana.com/launch",
                    "content": "New calendar",
                    "published_date": date.today().isoformat(),
                },
                {
                    "title": "Asana launches a feature",
                    "url": "https://asana.com/old",
                    "content": "Old news",
                    "published_date": (date.today() - timedelta(days=90)).isoformat(),
                },
            ]
        }
        self.assertEqual([s.url for s in self.investigate("news")], ["https://asana.com/launch"])
        self.assertEqual(self.provider.call_args.kwargs["topic"], "news")
        rival = self.sample.profiles[0].candidate
        self.session.investigate_gap(self.req, rival, "features", [])
        self.assertIn("workflow availability limits", self.provider.call_args.kwargs["query"])
        self.assertEqual(self.provider.call_args.kwargs["include_domains"], [rival.domain])
        self.assertEqual((self.adapter.attempts, self.session.usage().model_calls), (2, 4))

    def test_same_url_can_add_new_evidence_but_renumbered_duplicates_do_not(self):
        [first] = self.investigate()
        for old, expected in (
            (first.model_copy(update={"id": "c0_old"}), []),
            (first.model_copy(update={"excerpt": "No pricing yet."}), [first]),
        ):
            self.session = DeepSession(self.adapter, ScriptedModel())
            self.assertEqual(self.investigate(prior=[old]), expected)
        self.provider.assert_called_once()  # Adapter cache survives model sessions.

    def test_invalid_or_unapproved_gap_and_exhausted_search_cap_never_start_the_model(self):
        self.assertEqual(self.investigate("discovery"), [])
        unknown = self.company.model_copy(update={"domain": ""})
        self.assertEqual(self.session.investigate_gap(self.req, unknown, "pricing", []), [])
        disabled = self.req.model_copy(update={"follow_up": False})
        self.assertEqual(self.session.investigate_gap(disabled, self.company, "news", []), [])
        self.adapter.attempts = self.adapter.limit
        self.assertEqual(self.investigate(), [])
        self.assertEqual(self.session.usage().model_calls, 0)
        self.provider.assert_not_called()

    def test_no_supervisor_if_remaining_model_or_tool_budget_cannot_cover_delegation(self):
        self.session.limits.calls = DEEP_MODEL_LIMIT - 1
        self.assertEqual(self.investigate(), [])
        self.assertEqual(self.session.usage().model_calls, DEEP_MODEL_LIMIT - 1)
        self.session = DeepSession(self.adapter, ScriptedModel())
        self.session.limits.tools = DEEP_TOOL_LIMIT - 2
        self.assertTrue(self.investigate())
        with self.assertRaises(Halt):
            self.conclude()
        self.assertEqual(self.session.usage().tool_calls, DEEP_TOOL_LIMIT)
        self.assertEqual(self.session.usage().model_calls, 2)
        self.provider.assert_called_once()

    def test_failed_provider_does_not_retry_or_disclose_diagnostics(self):
        self.provider.side_effect = RuntimeError("private diagnostics")
        self.assertEqual(self.investigate(), [])
        self.assertEqual(self.investigate(), [])
        self.assertTrue(self.session.usage().partial)
        self.assertNotIn("private diagnostics", str(self.session.limits.warnings))
        self.assertEqual((self.adapter.attempts, self.session.usage().model_calls), (1, 2))
        self.provider.assert_called_once()

    def test_invalid_model_search_or_failed_worker_cannot_retry_or_escape_scope(self):
        class BadWorker(ScriptedModel):
            action: str

            def next_calls(self, messages, names):
                if "search_pricing" in names:
                    if self.action == "crash":
                        raise RuntimeError("private diagnostics")
                    if self.action == "malformed":
                        return [("search_pricing", {"domain": "other.example"})]
                    if self.action == "operator":
                        return [("search_pricing", {"query": "site:other.example"})]
                    return [("search_discovery", {"query": "company alternatives"})]
                return super().next_calls(messages, names)

        for action in ("crash", "malformed", "operator", "unauthorized"):
            with self.subTest(action=action):
                self.session = DeepSession(self.adapter, BadWorker(action=action))
                self.assertEqual(self.investigate(), [])
                self.assertEqual(self.investigate("news"), [])
                self.assertTrue(self.session.usage().partial)
                self.assertEqual(self.session.usage().model_calls, 2)
                self.assertNotIn("private diagnostics", str(self.session.limits.warnings))
        self.provider.assert_not_called()

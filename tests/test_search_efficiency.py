"""Offline Exa requests and verified evidence are separate evaluation boundaries."""

import json
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch

import httpx

from benchmarks.efficiency import comparisons, evaluate
from benchmarks.retrieval import DAY, SCOPE, SUBJECT, page
from marketlens.analysis import extract, verify
from marketlens.autonomous import DISCOVER, DeepSession, Job
from marketlens.replay import ScriptedModel
from marketlens.retrieval import capture, quality
from marketlens.retrieval_plan import Need
from marketlens.search import ExaResearch, _rank
from marketlens.trajectory import Trajectory, span
from marketlens.workflow import load_sample


class SearchEfficiencyTests(TestCase):
    def setUp(self):
        self.send = self.enterContext(patch.object(httpx.HTTPTransport, "handle_request"))

    def adapter(self, rows):
        self.send.reset_mock()
        self.send.return_value = httpx.Response(200, json={"results": rows})
        web = ExaResearch("offline-key", follow_up=True)
        self.addCleanup(web.close)
        return web

    def batch(self, rows, scope=SCOPE):
        web = self.adapter(rows)
        job = Job(DeepSession(web, ScriptedModel()), DISCOVER, scope)
        search = job.search_tool("discovery")
        with ThreadPoolExecutor(2) as pool:
            list(
                pool.map(search.invoke, [{"query": "direct alternatives"}, {"query": "workflow comparison"}])
            )
        self.assertTrue(job.complete())
        self.assertEqual(self.send.call_count, web.attempts)
        return _rank(scope, list(job.sources.values()))

    def test_budget_and_all_verified_fields_on_the_same_shortlist(self):
        result = evaluate()
        self.assertTrue(result["passed"], result)

    def test_one_lookup_preserves_three_independently_backed_direct_rivals(self):
        result = self.batch(comparisons())
        self.assertEqual({p.name for p in result}, {"Wrike", "Trello", "Smartsheet"})
        self.assertTrue(all(len(p.source_ids) == 2 and p.relationship == "direct" for p in result))
        self.assertEqual(self.send.call_count, 1)

    def test_keep_both_lookups_for_weak_corroboration(self):
        for rows in (
            [],
            comparisons()[:-1],
            comparisons(second="blog.guide.test"),
            comparisons(second="asana.com"),
            comparisons(copied=True),
        ):
            with self.subTest(rows=len(rows)):
                self.batch(rows)
                self.assertEqual(self.send.call_count, 2)

    def test_higher_risk_scopes_keep_both_angles(self):
        for flag in ("emerging_market", "multiple_markets", "complex_pricing", "detailed_recommendations"):
            with self.subTest(flag=flag):
                self.batch(comparisons(), SCOPE.model_copy(update={flag: True}))
                self.assertEqual(self.send.call_count, 2)

    def test_invalid_proposal_is_rejected_before_a_skip_and_correction_is_traced(self):
        web = self.adapter(comparisons())
        job = Job(DeepSession(web, ScriptedModel()), DISCOVER, SCOPE)
        search = job.search_tool("discovery")
        with Trajectory() as trace:
            for phrase in ("direct alternatives", "site:example.com", "workflow comparison"):
                with span("tool", "search_discovery", actor=DISCOVER):
                    search.invoke({"query": phrase})
        events = trace.snapshot()["events"]
        tools = [e for e in events if e["kind"] == "tool"]
        self.assertEqual([e["status"] for e in tools], ["ok", "rejected", "skipped"])
        self.assertEqual(tools[-1]["details"]["corroborated_rivals"], 3)
        self.assertEqual(sum(e["kind"] == "retrieval" for e in events), 1)
        self.assertNotIn("example.com", json.dumps(events))
        self.assertEqual(self.send.call_count, 1)

    def test_missing_amount_retries_an_official_card_as_bounded_contiguous_text(self):
        web = self.adapter(
            [
                {
                    "url": "https://asana.com/pricing",
                    "title": "Asana pricing",
                    "highlights": ["Contact sales."],
                    "text": "### Pro\nUSD 9\nper member per month billed annually\n1-10 Members",
                }
            ]
        )
        prior = page("plan", "Billed yearly 1-10 Members", "pricing", path="pricing")
        with Trajectory() as trace:
            results = web.follow_up(
                SCOPE, SUBJECT, "pricing", need=Need("pricing", "price", "missing"), prior=[prior]
            )
        payload = json.loads(self.send.call_args.args[0].content)
        self.assertEqual(payload["contents"], {"maxAgeHours": 24, "text": {"maxCharacters": 2200}})
        self.assertEqual(payload["includeDomains"], ["asana.com"])
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(trace.snapshot()["events"][-1]["details"]["content_view"], "text")
        profile, _ = verify(extract(SUBJECT, results, SCOPE, DAY), results, SCOPE, DAY)
        self.assertIn("USD 9", profile.pricing.text)

    def test_other_price_gaps_still_use_highlights(self):
        for field, path in (("conflict", "pricing"), ("terms", "pricing"), ("price", "blog/pricing")):
            web = self.adapter([])
            web.follow_up(
                SCOPE,
                SUBJECT,
                "pricing",
                need=Need("pricing", field, "missing"),
                prior=[page("plan", "Billed yearly", "pricing", path=path)],
            )
            payload = json.loads(self.send.call_args.args[0].content)
            self.assertIn("highlights", payload["contents"])
            self.assertNotIn("text", payload["contents"])

    def test_attempts_credit_new_retained_passages_not_repeat_lookups(self):
        first = page("a", "Asana supports boards.")
        richer = first.model_copy(update={"excerpt": "Asana supports boards and Gantt charts."})
        cached = page("b", "Asana supports reporting.")
        brief = load_sample().model_copy(update={"sources": [first, richer, cached]})
        with Trajectory() as trace:
            with (
                span("tool", "search_features", actor="company-research"),
                span("retrieval", "features", subject="Asana", attempted=True) as data,
            ):
                capture(data, "Asana", [first])
            for attempted, pages in [
                (True, [first]),
                (True, [richer]),
                (False, [cached]),
                (True, [cached]),
                (True, []),
            ]:
                with span(
                    "retrieval", "features", subject="Asana", attempted=attempted, cached=not attempted
                ) as data:
                    capture(data, "Asana", pages)
        events = trace.snapshot()["events"]
        scores = quality(events, brief)
        self.assertEqual((scores["attempted"], scores["used"], scores["unique"]), (5, 3, 3))
        self.assertEqual((scores["contributing_attempts"], scores["contribution_pct"]), (2, 40))
        self.assertEqual(scores["by_agent"]["direct"]["contribution_pct"], 25)
        self.assertEqual([q["contribution_pct"] for q in scores["by_query"]], [100, 0, 100, None, 0, 0])
        self.assertIsNone(quality(events, None)["contribution_pct"])

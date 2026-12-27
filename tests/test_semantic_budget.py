"""Exercise the graph's optional review with injected analysts and offline Deep Agents."""

import json
import os
from unittest import TestCase
from unittest.mock import Mock, call, patch

import httpx

from marketlens.discovery import DiscoveryPlan
from marketlens.intelligence import DiscoveryResult
from marketlens.models import Profile
from marketlens.replay import ScriptedModel
from marketlens.search import TavilyResearch
from marketlens.semantic import ReviewRequest, SemanticReview
from marketlens.workflow import run_research
from tests.test_openrouter import REQUEST, search
from tests.test_planner_transport import output_schema, response


class Planner:
    def discover(self, req, pages):
        return DiscoveryPlan(proposals=[], topics=[])


class Analyst(Planner):
    def __init__(self):
        self.review = Mock(return_value=SemanticReview(decisions=[]))
        self.analyze = Mock(side_effect=lambda c, sources, req: Profile(candidate=c))
        self.conclude = Mock(side_effect=AssertionError("No synthesis call left"))

    def verify_competitors(self, request):
        return self.review(request)


class SemanticBudgetTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={}))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("offline")))
        http = self.enterContext(
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=AssertionError("offline"))
        )
        self.addCleanup(http.assert_not_called)
        self.enterContext(patch("marketlens.search.TavilyClient.search", side_effect=self.lookup))
        # Isolate dispatch and accounting from which wording triggers a review.
        self.enterContext(patch("marketlens.workflow.improve_discovery", side_effect=self.discover))
        self.names = ["Trello"]
        self.gap = False
        self.analyst = Analyst()

    def lookup(self, query, topic, **kwargs):
        if query.endswith("direct alternatives"):
            query = "alternatives to"
        elif query.endswith("workflow comparison"):
            query = "vs competitors"
        if self.gap and '"Asana"' in query and "official pricing" in query:
            return {"results": []}
        results = search(query, topic, **kwargs)
        if "alternatives to" in query or "vs competitors" in query:
            row = results["results"][0]
            results["results"] = [
                {k: v.replace("Trello", name) for k, v in row.items()} | {"url": row["url"] + "/" + name}
                for name in self.names
            ]
        return results

    def discover(
        self,
        provider,
        req,
        target,
        rivals,
        pages,
        ceiling,
        planner,
        halted,
        *,
        verifier,
        retry_discovery=None,
    ):
        self.verifier = verifier
        if planner:
            planner(req, pages)
        failed = False
        if verifier:
            request = ReviewRequest(req, (), ())
            try:
                self.assertIsInstance(verifier(request), SemanticReview)
            except TimeoutError:
                failed = True
            self.assertIsNone(verifier(request))  # A second invocation cannot submit another request.
        note = "Review interrupted." if failed else ""
        return DiscoveryResult(target, rivals, pages, [note] if note else [], failed, req, note)

    def execute(self, mode="auto", **options):
        req = REQUEST.model_copy(update=options)
        adapter = TavilyResearch("offline", follow_up=req.follow_up)
        self.addCleanup(adapter.close)
        return run_research(req, mode, research=adapter, analyst=self.analyst, deep_model=ScriptedModel())

    def test_quick_and_planner_only_analysts_do_not_offer_a_verifier(self):
        brief = self.execute(max_depth="tavily")
        self.assertIsNone(self.verifier)
        self.assertEqual(brief.usage.model_calls, 0)
        self.analyst = Planner()
        self.gap = True
        with patch("marketlens.workflow.chat_model") as external:
            brief = self.execute()
        self.assertEqual(brief.usage.model_calls, 1)
        self.assertIsNone(self.verifier)
        external.assert_not_called()

    def test_review_and_profiles_can_fill_standard_allowance_without_false_failures(self):
        self.names = ["Trello", "ClickUp", "Wrike"]
        for mode, limit, executed in (("auto", 2, "tavily"), ("openai", 6, "openai")):
            with self.subTest(mode=mode):
                self.analyst = Analyst()
                brief = self.execute(mode)
                self.analyst.review.assert_called_once()
                self.analyst.conclude.assert_not_called()
                self.assertEqual(self.analyst.analyze.call_count, limit - 2)
                self.assertEqual((brief.usage.model_calls, brief.usage.model_limit), (limit, limit))
                self.assertEqual(brief.usage.metrics.extra_model_calls, 0)
                self.assertEqual(brief.mode, executed)
                self.assertFalse(brief.usage.partial, brief.warnings)
                self.assertIn("Standard model allowance", " ".join(brief.routing.reasons))

    def test_review_timeout_blocks_auto_promotion_and_manual_model_work(self):
        self.gap = True
        self.analyst.review.side_effect = TimeoutError("private diagnostic")
        for mode in ("auto", "openai"):
            with self.subTest(mode=mode), patch("marketlens.autonomous.DeepSession") as deep:
                brief = self.execute(mode, max_depth="deepagents", follow_up=True)
                deep.assert_not_called()
                self.assertTrue(brief.usage.partial)
                self.assertEqual(brief.usage.model_calls, 2)
                self.assertTrue(brief.baseline.features)
                self.assertNotIn("private diagnostic", brief.model_dump_json())
        self.analyst.analyze.assert_not_called()
        self.analyst.conclude.assert_not_called()

    def test_auto_transfers_both_calls_when_delegating_a_gap_to_deep(self):
        self.gap = True
        brief = self.execute(max_depth="deepagents", follow_up=True)
        self.assertEqual(brief.mode, "deepagents")
        self.assertEqual(brief.usage.delegations, {"company-research": 1, "comparative-analysis": 1})
        self.assertEqual((brief.usage.model_calls, brief.usage.metrics.extra_model_calls), (6, 4))

    def test_metered_planning_and_injected_deep_work_count_together(self):
        self.analyst = None
        self.gap = True

        def reply(request):
            body = json.loads(request.content)
            data = {"DiscoveryPlan": {"proposals": [], "topics": []}, "SemanticReview": {"decisions": []}}
            return response(body, data[output_schema(body)["name"]])

        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": "offline"}),
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=reply) as http,
        ):
            brief = self.execute(max_depth="deepagents", follow_up=True)
        self.assertEqual((brief.usage.model_calls, brief.usage.metrics.extra_model_calls), (6, 4))
        self.assertEqual((http.call_count, brief.usage.metrics.reported_calls), (2, 2))

    def test_manual_deep_reviews_with_the_same_model_and_no_extra_tool_delegation(self):
        planner = Mock(invoke=Mock(return_value=DiscoveryPlan(proposals=[], topics=[])))
        verifier = Mock(invoke=Mock(return_value=SemanticReview(decisions=[])))
        with patch.object(ScriptedModel, "with_structured_output", side_effect=[planner, verifier]) as bind:
            brief = self.execute("deepagents")
        self.assertEqual(
            bind.call_args_list,
            [call(schema, method="json_schema", strict=True) for schema in (DiscoveryPlan, SemanticReview)],
        )
        verifier.invoke.assert_called_once()
        self.analyst.review.assert_not_called()
        self.assertEqual(brief.mode, "deepagents")
        self.assertEqual(brief.usage.model_calls, 13)
        self.assertEqual(brief.usage.metrics.extra_model_calls, 2)

    def test_manual_deep_review_timeout_closes_delegation_and_preserves_comparisons(self):
        planner = Mock(invoke=Mock(return_value=DiscoveryPlan(proposals=[], topics=[])))
        verifier = Mock(invoke=Mock(side_effect=TimeoutError("private diagnostic")))
        with patch.object(ScriptedModel, "with_structured_output", side_effect=[planner, verifier]):
            brief = self.execute("deepagents")
        self.assertEqual(brief.usage.model_calls, 5)
        self.assertTrue(brief.usage.partial)
        self.assertEqual(brief.usage.delegations, {"competitor-discovery": 1})
        self.assertEqual(brief.profiles[0].candidate.name, "Trello")
        self.assertTrue(brief.profiles[0].candidate.source_ids)
        self.assertNotIn("private diagnostic", brief.model_dump_json())

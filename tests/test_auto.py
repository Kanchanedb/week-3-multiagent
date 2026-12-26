"""Run Auto end to end with real LangGraph, SDK workers and offline provider boundaries."""

import os
from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

import httpx
from pydantic import ValidationError

from marketlens.comparison import Decision
from marketlens.models import Briefing, ResearchRequest, RouteInfo
from marketlens.replay import ScriptedModel, run_auto_demo
from marketlens.report import render_markdown
from marketlens.search import TavilyResearch
from marketlens.workflow import run_research

VENDORS = ("Asana", "ClickUp", "Wrike", "Trello")
OFFER = "Core USD 12 per user per month billed annually in the United States."


def decide(req, baseline, profiles):
    lead = profiles[-1]
    return Decision(
        lead=lead.candidate.name,
        rival_feature_id=lead.features[0].source_ids[0],
        baseline_feature_id=baseline.features[0].source_ids[0],
        news_id=None,
    )


class AutoGraphTests(TestCase):
    def setUp(self):
        self.missing: set[str] = set()
        self.conflict = False
        self.fail_extra = False
        self.no_features = False
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={}))
        self.search = self.enterContext(
            patch("marketlens.search.TavilyClient.search", side_effect=self.reply)
        )
        self.http = self.enterContext(
            patch.object(
                httpx.HTTPTransport, "handle_request", side_effect=AssertionError("Network prohibited")
            )
        )
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("Network prohibited")))
        self.analyst = Mock()
        self.analyst.conclude.side_effect = decide

    def reply(self, query, topic, **options):
        first = "alternatives to" in query
        if first or "vs competitors" in query:
            host = "guide" if first else "review"
            return {
                "results": [
                    {
                        "title": f"Asana vs {n}",
                        "url": f"https://{host}.test/{n}",
                        "content": f"{n} offers project management for small teams in the United States.",
                    }
                    for n in VENDORS[1:]
                ]
            }
        name = query.split('"')[1]
        url = f"https://{name.lower()}.com"
        if topic == "news":
            return {
                "results": [
                    {
                        "title": f"{name} launches new Kanban boards",
                        "url": url + "/releases",
                        "content": f"{name} updates project management.",
                        "published_date": date.today().isoformat(),
                    }
                ]
            }
        extra = "renewal rate schedule" in query or "billing FAQ" in query
        if extra and self.fail_extra:
            raise TimeoutError("private error")
        if "official pricing" in query or extra:
            if name in self.missing and not extra:
                return {"results": []}
            pages = [{"title": f"{name} plans", "url": url + "/pricing", "content": OFFER}]
            if self.conflict and name == "Asana" and not extra:
                pages.append(
                    {"title": "Asana fee plans", "url": url + "/plans", "content": OFFER.replace("12", "19")}
                )
            return {"results": pages}
        if self.no_features:
            return {"results": []}
        return {
            "results": [
                {
                    "title": f"{name} product",
                    "url": url + "/product",
                    "content": f"{name} supports Kanban boards for project tracking.\n"
                    f"{name} is a platform designed for small teams in the United States.",
                }
            ]
        }

    def execute(self, req, **options):
        provider = TavilyResearch("offline-test", follow_up=req.follow_up)
        self.addCleanup(provider.close)
        before = self.search.call_count
        result = run_research(req, research=provider, **options)
        self.assertEqual(result.usage.searches, self.search.call_count - before)
        self.assertEqual(result.routing.executed, result.mode)
        self.assertEqual(result, Briefing.model_validate_json(result.model_dump_json()))
        self.assertEqual(result.baseline.candidate.name, "Asana")
        self.assertCountEqual([p.candidate.name for p in result.profiles], VENDORS[1:])
        return result

    def strategic(self, **options):
        return ResearchRequest(
            **{
                "objective": "strategy",
                "detailed_recommendations": True,
                "max_depth": "deepagents",
                "follow_up": True,
                **options,
            }
        )

    def test_default_is_auto_quick_with_no_client_or_redundant_search(self):
        with patch("langchain_openai.ChatOpenAI") as model:
            brief = self.execute(ResearchRequest(follow_up=True))
        model.assert_not_called()
        self.assertEqual(
            (brief.routing.requested, brief.routing.ceiling, brief.mode), ("auto", "openai", "tavily")
        )
        self.assertEqual((brief.usage.searches, brief.usage.model_calls), (14, 0))
        self.assertEqual((brief.routing.score, brief.routing.gaps), (0, []))
        self.assertFalse(brief.usage.partial)

    def test_standard_reuses_profiles_in_one_comparison(self):
        brief = self.execute(self.strategic(), analyst=self.analyst)
        self.analyst.analyze.assert_not_called()
        self.analyst.conclude.assert_called_once()
        self.assertEqual((brief.routing.score, brief.mode, brief.usage.searches), (5, "openai", 14))
        self.assertEqual((brief.usage.model_calls, brief.usage.model_limit), (1, 2))
        self.assertIn(brief.profiles[-1].candidate.name, brief.summary)
        self.assertIn("Requested Auto", render_markdown(brief))

    def test_deep_only_delegates_one_material_gap_and_comparison(self):
        self.missing = {"Asana"}
        steps = []
        brief = self.execute(
            self.strategic(), analyst=self.analyst, deep_model=ScriptedModel(), progress=steps.append
        )
        self.assertEqual(self.analyst.mock_calls, [])
        self.assertEqual((brief.mode, brief.routing.score, brief.routing.gaps), ("deepagents", 8, []))
        self.assertEqual(brief.usage.delegations, {"company-research": 1, "comparative-analysis": 1})
        self.assertEqual((brief.usage.searches, brief.usage.model_calls, brief.usage.tool_calls), (15, 4, 4))
        self.assertEqual(len(steps), 5)
        queries = [c.kwargs["query"] for c in self.search.call_args_list]
        self.assertEqual(len(set(queries)), 15)
        self.assertEqual(sum("alternatives to" in q or "vs competitors" in q for q in queries), 2)
        self.assertIn("renewal rate schedule", queries[-1])
        self.assertIn('"Asana"', queries[-1])
        self.assertTrue(brief.baseline.pricing.source_ids[0].startswith("gap"))
        self.assertTrue(brief.baseline.features[0].source_ids[0].startswith("c0_"))
        self.assertFalse(brief.usage.partial)

    def test_all_four_followups_share_the_original_budget_even_on_failure(self):
        self.missing = set(VENDORS)
        self.fail_extra = True
        brief = self.execute(self.strategic(), deep_model=ScriptedModel())
        self.assertEqual((brief.usage.searches, brief.usage.search_limit), (18, 25))
        self.assertEqual(brief.usage.delegations["company-research"], 4)
        self.assertTrue(brief.usage.partial)
        self.assertTrue(brief.baseline.features)
        self.assertIsNone(brief.baseline.pricing)
        self.assertEqual(len(brief.routing.gaps), 4)
        self.assertNotIn("private error", brief.model_dump_json())

    def test_fact_only_deep_follow_up_skips_comparison_specialist(self):
        # A monitoring gap is actionable even when no offer pair supports a pricing judgment.
        req = ResearchRequest(
            objective="monitoring",
            emerging_market=True,
            multiple_markets=True,
            complex_pricing=True,
            follow_up=True,
            max_depth="deepagents",
        )
        self.missing = set(VENDORS)

        def missing_update(query, topic, **options):
            if '"Asana"' in query and topic == "news" and not query.endswith("press release changelog"):
                return {"results": []}
            return self.reply(query, topic, **options)

        self.search.side_effect = missing_update
        brief = self.execute(req, deep_model=ScriptedModel())
        self.assertEqual(brief.mode, "deepagents")
        self.assertTrue(brief.baseline.news)
        self.assertNotIn("comparative-analysis", brief.usage.delegations)
        self.assertIn("Skipped the comparison specialist", render_markdown(brief))

    def test_quick_ceiling_never_spends_follow_up_beyond_cap(self):
        self.missing = {"Wrike"}
        brief = self.execute(
            self.strategic(max_depth="tavily"), analyst=self.analyst, deep_model=ScriptedModel()
        )
        self.assertEqual(self.analyst.mock_calls, [])
        self.assertEqual(
            (brief.mode, brief.routing.suggested, brief.usage.model_calls), ("tavily", "deepagents", 0)
        )
        self.assertEqual((brief.usage.searches, brief.usage.search_limit), (8, 8))
        self.assertTrue(any("Wrike" in gap for gap in brief.routing.gaps))
        self.assertFalse(any("billing FAQ" in c.kwargs["query"] for c in self.search.call_args_list))

    def test_deep_disabled_preserves_missing_fact_with_only_useful_standard_call(self):
        self.missing = {"ClickUp"}
        brief = self.execute(
            self.strategic(follow_up=False), analyst=self.analyst, deep_model=ScriptedModel()
        )
        self.assertEqual((brief.mode, brief.routing.suggested), ("openai", "deepagents"))
        self.assertEqual((brief.usage.searches, brief.usage.model_calls), (14, 1))
        self.assertTrue(any("ClickUp" in g for g in brief.routing.gaps))
        self.assertIn("disabled", render_markdown(brief))
        self.assertIsNone(next(p for p in brief.profiles if p.candidate.name == "ClickUp").pricing)

    def test_no_supported_product_pair_no_model_spend(self):
        self.no_features = True
        brief = self.execute(
            self.strategic(follow_up=False), analyst=self.analyst, deep_model=ScriptedModel()
        )
        self.assertEqual((brief.mode, brief.usage.model_calls), ("tavily", 0))
        self.assertEqual(self.analyst.mock_calls, [])
        self.assertTrue(brief.routing.gaps)

    def test_manual_paths_pinned_despite_score_or_default_auto_ceiling(self):
        self.missing = {"Asana"}
        quick = self.execute(
            self.strategic(), mode="tavily", analyst=self.analyst, deep_model=ScriptedModel()
        )
        self.assertEqual(
            (quick.routing.ceiling, quick.mode, quick.usage.model_calls), ("tavily", "tavily", 0)
        )
        self.missing.clear()
        self.analyst.analyze.side_effect = RuntimeError("unavailable")
        pinned = self.execute(ResearchRequest(max_depth="tavily"), mode="openai", analyst=self.analyst)
        self.assertEqual((pinned.routing.requested, pinned.routing.ceiling, pinned.mode), ("openai",) * 3)
        self.assertEqual(pinned.usage.model_limit, 6)
        self.assertTrue(pinned.usage.partial)

    def test_missing_key_returns_checked_result_without_leaking_or_retrying(self):
        brief = self.execute(self.strategic())
        self.http.assert_not_called()
        self.assertEqual((brief.mode, brief.usage.model_calls, brief.usage.searches), ("tavily", 0, 14))
        self.assertTrue(brief.usage.partial)
        self.assertIn("OPENAI_API_KEY", " ".join(brief.routing.reasons))
        self.missing = {"Asana"}
        deep = self.execute(self.strategic())
        self.assertEqual((deep.mode, deep.usage.model_calls, deep.usage.searches), ("tavily", 0, 15))
        self.assertIsNotNone(deep.baseline.pricing)
        self.assertIn("Deep Research unavailable", render_markdown(deep))

    def test_http_429_counts_one_attempt_and_preserves_paid_and_unpaid_evidence(self):
        self.http.side_effect = lambda req: httpx.Response(
            429,
            json={
                "error": {
                    "message": "provider private details",
                    "code": "insufficient_quota",
                    "type": "insufficient_quota",
                }
            },
        )
        with patch.dict(os.environ, {"OPENAI_API_KEY": "offline-secret"}):
            for deep in (False, True):
                if deep:
                    self.missing = {"Asana"}
                self.http.reset_mock()
                brief = self.execute(self.strategic())
                self.assertEqual(self.http.call_count, 1)
                self.assertEqual(
                    (brief.usage.model_calls, brief.usage.searches, brief.mode), (1, 14, "tavily")
                )
                self.assertTrue(brief.usage.partial)
                self.assertTrue(brief.baseline.features)
                self.assertIn("quota", brief.model_dump_json())
                self.assertNotIn("provider private details", brief.model_dump_json())
                self.assertNotIn("offline-secret", brief.model_dump_json())

    def test_official_conflict_withholds_price_and_preserves_both_sources(self):
        self.conflict = True
        brief = self.execute(self.strategic(), deep_model=ScriptedModel())
        self.assertEqual(brief.mode, "deepagents")
        self.assertIsNone(brief.baseline.pricing)
        self.assertFalse(brief.baseline.terms.unit)
        self.assertFalse(brief.annual_costs)
        self.assertIn("conflicting official rates", render_markdown(brief))
        self.assertEqual(len(brief.routing.conflict_ids["Asana"]), 2)
        self.assertIn("Confirm the rate with the vendor", render_markdown(brief))
        self.assertEqual(len([s for s in brief.sources if s.kind == "pricing" and "asana.com" in s.url]), 2)

    def test_unverified_model_decision_never_replaces_verified_facts(self):
        self.analyst.conclude.side_effect = None
        self.analyst.conclude.return_value = Decision(
            lead="Invented", rival_feature_id="x", baseline_feature_id="y", news_id=None
        )
        brief = self.execute(self.strategic(), analyst=self.analyst)
        self.assertEqual((brief.mode, brief.usage.model_calls), ("tavily", 1))
        self.assertTrue(brief.usage.partial)
        self.assertNotIn("Invented", brief.model_dump_json())

    def test_replay_is_offline_even_with_credentials(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "offline-secret"}):
            result = run_auto_demo()
        self.assertEqual((result.routing.requested, result.mode), ("auto", "tavily"))
        self.assertTrue(result.usage.simulated)
        self.search.assert_not_called()
        self.http.assert_not_called()

    def test_invalid_route_cannot_exceed_budget_or_relabel_a_brief(self):
        with self.assertRaises(ValidationError):
            RouteInfo(
                requested="auto",
                ceiling="tavily",
                suggested="openai",
                executed="openai",
                score=5,
                reasons=["test"],
            )
        data = run_auto_demo().model_dump()
        data["routing"]["executed"] = "openai"
        with self.assertRaises(ValidationError):
            Briefing.model_validate(data)

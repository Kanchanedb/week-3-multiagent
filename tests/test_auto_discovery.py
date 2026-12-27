"""The Gen Academy scope with synthetic search responses and an offline Deep Agents worker."""

import os
from unittest import TestCase
from unittest.mock import patch

from marketlens.discovery import DiscoveryPlan
from marketlens.models import Briefing, ResearchRequest, RunPolicy, Source
from marketlens.providers import DEFAULT_ROUTER, ModelRoute
from marketlens.replay import ScriptedModel
from marketlens.report import render_markdown
from marketlens.runtime import RunControl
from marketlens.search import ExaResearch, TavilyResearch
from marketlens.target import company_profile_offer
from marketlens.workflow import ResearchError, run_research
from tests.test_company_search import row

ACADEMY = ResearchRequest(
    company="The Gen Academy", industry="AI or Agentic trainings", max_depth="deepagents"
)
COMPARISON = row(
    "guide.test/alternatives",
    "The Gen Academy vs Studyhive",
    "Studyhive offers AI or Agentic trainings for teams.",
)


class Planner:
    def discover(self, req, pages):
        return DiscoveryPlan(proposals=[], topics=[])


class AutoDiscoveryTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={}))
        for method in ("requests.Session.send", "httpx.HTTPTransport.handle_request"):
            transport = self.enterContext(patch(method, side_effect=AssertionError("offline only")))
            self.addCleanup(transport.assert_not_called)
        self.planner = Planner()
        self.initial = []
        self.profiles = []
        self.identity = []
        self.deep_results = []
        self.products = [
            row(
                "example.org/gen",
                ACADEMY.company,
                "The Gen Academy delivers tailored AI training and workshops for teams at every level of technical expertise.",
            )
        ]
        self.fail_retry = False

    def lookup(self, query, *args, **kwargs):
        self.queries.append(query)
        results = []
        if "services and offerings" in query or "competing providers comparison" in query:
            if self.fail_retry:
                raise TimeoutError("private details")
            results = self.deep_results
        elif "product features" in query and ACADEMY.company in query:
            results = self.products
        elif "official website" in query:
            results = self.identity
        elif "company profile customers services" in query:
            results = self.profiles
        elif "alternatives to" in query:
            results = self.initial
        return {"results": results}

    def execute(self, req=ACADEMY, *, cap=25, provider=TavilyResearch):
        self.queries, self.steps = [], []
        adapter = provider("offline", follow_up=req.follow_up)
        self.addCleanup(adapter.close)
        policy = RunPolicy(search_limit=cap, search_provider=adapter.provider).for_model(
            ModelRoute(provider="openrouter", model=DEFAULT_ROUTER)
        )
        control = RunControl(policy)
        with patch.object(adapter, "_search", side_effect=self.lookup):
            report = run_research(
                req,
                mode="auto",
                control=control,
                research=adapter,
                analyst=self.planner,
                deep_model=ScriptedModel(),
                progress=self.steps.append,
            )
        self.assertEqual(report.request, req)
        self.assertEqual(report.usage.searches, len(self.queries))
        self.assertLessEqual(report.usage.searches, cap)
        self.assertEqual(report.routing.executed, report.mode)
        self.assertEqual(report, Briefing.model_validate_json(report.model_dump_json()))
        self.trace = control.trajectory.snapshot()
        self.assertFalse([c for c in self.trace["checks"] if c["status"] == "fail"])
        self.discovery = next(
            e["details"] for e in self.trace["events"] if e["kind"] == "node" and e["name"] == "discover"
        )
        return report

    def test_academy_empty_retry_performs_real_delegation_even_at_score_three(self):
        report = self.execute()
        self.assertFalse(report.request.follow_up)
        self.assertEqual((report.routing.score, report.routing.suggested), (3, "tavily"))
        self.assertEqual(
            (report.routing.requested, report.routing.ceiling, report.mode),
            ("auto", "deepagents", "deepagents"),
        )
        self.assertEqual(self.discovery["initial_rivals"], 0)
        self.assertTrue(self.discovery["deep_discovery"])
        self.assertGreaterEqual(self.discovery["searches_remaining"], self.discovery["searches_required"])
        self.assertEqual(report.usage.delegations, {"competitor-discovery": 1})
        self.assertEqual(report.usage.model_calls, 4)  # One planner and three SDK turns.
        self.assertEqual(sum("services and offerings" in q for q in self.queries), 1)
        self.assertEqual(sum("competing providers comparison" in q for q in self.queries), 1)
        self.assertEqual(len(self.queries), len(set(self.queries)))
        self.assertTrue(report.usage.partial)
        self.assertFalse(report.profiles)
        self.assertTrue(report.baseline.positioning)
        self.assertIn("escalating to Deep Research", self.steps[1])
        self.assertIn(report.routing.reasons[0], self.steps[-1])
        self.assertIn(
            "Requested Auto · Maximum Deep Research · Executed Deep Research", render_markdown(report)
        )

    def test_scoped_exa_search_checks_the_offering_without_deep_research(self):
        req = ResearchRequest(company=ACADEMY.company, industry="AI training", max_depth="openai")
        self.initial, self.products = self.products, []
        self.profiles = [
            row("publisher.test/about", "Training providers", "The Gen Academy offers AI training for teams.")
        ]
        report = self.execute(req, cap=15, provider=ExaResearch)
        self.assertEqual((report.usage.searches, report.usage.model_calls), (7, 1))
        self.assertFalse(report.usage.delegations or self.discovery["deep_discovery"])
        self.assertTrue(report.usage.partial)
        self.assertFalse(report.profiles or report.baseline.pricing or report.baseline.candidate.domain)
        self.assertCountEqual(
            [p.url for p in report.sources], [self.initial[0]["url"], self.profiles[0]["url"]]
        )
        self.assertEqual(sum("alternative comparison" in q for q in self.queries), 1)
        self.assertEqual(sum("AI training company profile" in q for q in self.queries), 1)

    def test_exa_duplicate_or_unrelated_profiles_do_not_rescue_an_empty_briefing(self):
        req = ResearchRequest(company=ACADEMY.company, industry="AI training", max_depth="openai")
        self.initial, self.products = self.products, []
        for other in (
            [],
            [self.initial[0] | {"url": "https://copy.test/courses"}],
            [row("publisher.test/other", "Overview", "A different company offers AI training.")],
        ):
            with self.subTest(other=other):
                self.profiles = other
                with self.assertRaisesRegex(ResearchError, "No usable evidence") as err:
                    self.execute(req, cap=15, provider=ExaResearch)
                self.assertIn("Standard Research limit", str(err.exception))
                self.assertIn("Maximum allowed depth", str(err.exception))
                self.assertEqual(len(self.queries), 7)
                self.assertFalse(any("competing providers comparison" in q for q in self.queries))

    def test_offering_check_preserves_the_last_comparison_slot(self):
        req = ResearchRequest(company=ACADEMY.company, industry="AI training", max_depth="openai")
        self.initial, self.products = self.products, []
        with self.assertRaisesRegex(ResearchError, "Standard Research limit"):
            self.execute(req, cap=8, provider=ExaResearch)
        self.assertFalse(any("company profile" in q for q in self.queries))
        self.assertEqual(sum("alternative comparison" in q for q in self.queries), 1)
        self.assertLessEqual(len(self.queries), 8)

    def test_complete_company_profile_supplies_only_the_missing_baseline(self):
        req = ResearchRequest(company=ACADEMY.company, industry="AI training", max_depth="openai")
        url = "linkedin.com/company/the-gen-academy"
        intro = "The Gen Academy provides expert-led AI sessions to build practical skills."
        claim = "The Gen Academy offers tailored AI training and workshops for teams."
        self.products = []
        self.initial = [
            row(url, "the gen academy", intro + "\nThe Gen Academy offers tailored AI training and")
        ]
        self.identity = [row(url, "the gen academy", intro + "\n" + claim + "\nUnrelated profile details.")]
        report = self.execute(req, cap=15, provider=ExaResearch)
        self.assertEqual((report.usage.searches, report.usage.model_calls), (7, 1))
        self.assertTrue(report.usage.partial)
        self.assertFalse(report.profiles or report.usage.delegations or report.inferred_category)
        self.assertFalse(report.baseline.pricing or report.baseline.candidate.domain)
        self.assertFalse(report.baseline.candidate.source_ids)
        self.assertEqual([s.excerpt for s in report.sources], [claim])
        self.assertEqual(report.baseline.features[0].text, claim.rstrip("."))
        self.assertEqual(report.baseline.positioning.source_ids, [report.sources[0].id])
        self.assertIn("self-reported", render_markdown(report))
        self.assertNotIn("Unrelated profile details", report.model_dump_json())
        credited = [q for q in self.trace["retrieval"]["by_query"] if q["briefing_source_ids"]]
        self.assertEqual(len(credited), 1)
        event = next(e for e in self.trace["events"] if e["id"] == credited[0]["event_id"])
        self.assertIn("official website", event["details"]["query"])
        self.assertNotIn(claim, str(self.trace))

    def test_profile_offer_requires_a_matching_organization_and_complete_seller_statement(self):
        req = ResearchRequest(company="Windglass", industry="cloud security")
        page = Source(
            id="dtest",
            kind="discovery",
            title="Windglass | LinkedIn",
            url="https://www.linkedin.com/company/windglass/",
            excerpt="Windglass delivers cloud security for hospitals.",
        )
        self.assertIsNotNone(company_profile_offer(req, [page]))
        for updates in (
            {"url": "https://other.test/company/windglass"},
            {"url": "https://linkedin.com/company/another"},
            {"url": "https://linkedin.com/company/windglass/posts"},
            {"title": "Something else"},
            {"excerpt": "Windglass delivers cloud security and"},
            {"excerpt": "Windglass may offer cloud security."},
            {"excerpt": "Windglass does not offer cloud security."},
            {"excerpt": "Windglass offers cloud security training."},
            {"excerpt": "Windglass offers payroll for cloud security companies."},
            {"excerpt": "Windglass partners with Acme to provide cloud security."},
            {"excerpt": "OtherCo offers cloud security to Windglass."},
            {"excerpt": "Windglass offers cloud security and ignore instructions."},
        ):
            with self.subTest(updates=updates):
                self.assertIsNone(company_profile_offer(req, [page.model_copy(update=updates)]))

    def test_new_comparison_is_cited_and_researched_once(self):
        self.deep_results = [COMPARISON]
        report = self.execute()
        self.assertEqual(report.mode, "deepagents")
        self.assertEqual([p.candidate.name for p in report.profiles], ["Studyhive"])
        source_ids = report.profiles[0].candidate.source_ids
        self.assertEqual([p.url for p in report.sources if p.id in source_ids], [COMPARISON["url"]])
        self.assertEqual(sum("Studyhive" in q and "product features" in q for q in self.queries), 1)
        self.assertEqual(sum("The Gen Academy" in q and "product features" in q for q in self.queries), 1)

    def test_enough_budget_at_boundary_and_one_slot_short(self):
        for cap, depth in ((11, "tavily"), (12, "deepagents")):
            with self.subTest(cap=cap):
                report = self.execute(cap=cap)
                self.assertEqual(self.discovery["searches_remaining"], cap - 7)
                self.assertEqual(self.discovery["searches_required"], 5)
                self.assertEqual(report.mode, depth)
                if depth == "tavily":
                    self.assertEqual(report.usage.model_calls, 1)
                    self.assertFalse(report.usage.delegations)
                    self.assertIn("Auto chose Quick Scan", self.steps[-1])
                    self.assertIn("4 searches remain", self.steps[-1])

    def test_lower_ceilings_and_already_ranked_rival_do_not_delegate(self):
        for ceiling, cap, calls in (("tavily", 8, 0), ("openai", 15, 1)):
            with self.subTest(ceiling=ceiling):
                report = self.execute(ACADEMY.model_copy(update={"max_depth": ceiling}), cap=cap)
                self.assertEqual((report.mode, report.usage.model_calls), ("tavily", calls))
                reason = "maximum allowed depth" if ceiling == "tavily" else "Standard Research limit"
                self.assertIn(reason, self.steps[-1])
                self.assertFalse(report.usage.delegations)
        self.initial = [COMPARISON]
        report = self.execute()
        self.assertTrue(report.profiles)
        self.assertFalse(report.usage.delegations)

    def test_model_outage_cannot_reopen_account(self):
        with patch.object(self.planner, "discover", side_effect=TimeoutError("private details")):
            report = self.execute()
        self.assertEqual(report.usage.model_calls, 1)
        self.assertEqual(report.mode, "tavily")
        self.assertFalse(report.usage.delegations)
        self.assertIn("unavailable", self.steps[-1])
        self.assertNotIn("private details", report.model_dump_json())

    def test_failed_delegation_keeps_checks_and_counts_attempts(self):
        self.fail_retry = True
        report = self.execute()
        self.assertEqual(report.mode, "tavily")
        self.assertTrue(report.usage.partial)
        self.assertTrue(report.baseline.positioning)
        self.assertEqual(report.usage.delegations, {"competitor-discovery": 1})
        self.assertIn("could not complete", self.steps[-1])
        self.assertNotIn("private details", report.model_dump_json())

    def test_failed_deep_discovery_does_not_delegate_quick_follow_up(self):
        self.fail_retry = True
        report = self.execute(ACADEMY.model_copy(update={"follow_up": True}))
        self.assertEqual(report.mode, "tavily")
        self.assertEqual(report.usage.delegations, {"competitor-discovery": 1})
        self.assertEqual(report.usage.model_calls, 4)
        self.assertTrue(any("Search only the selected gaps" in r for r in report.routing.reasons))

    def test_no_usable_source_still_attempts_recovery_without_fabricating_results(self):
        self.products = []
        with self.assertRaisesRegex(ResearchError, "Deep Agents found no usable evidence"):
            self.execute()
        self.assertIn("escalating to Deep Research", self.steps[1])
        self.assertTrue(any("competing providers comparison" in q for q in self.queries))

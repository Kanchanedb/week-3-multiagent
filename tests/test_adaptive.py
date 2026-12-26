"""Synthetic markets exercised through the production graph without external I/O."""

import os
from unittest import TestCase
from unittest.mock import patch

from marketlens.comparison import eligible_rival
from marketlens.discovery import DiscoveryPlan, Proposal
from marketlens.models import Briefing, Claim, Profile, ResearchRequest, RunPolicy, Source
from marketlens.report import render_markdown
from marketlens.runtime import RunControl
from marketlens.search import TavilyResearch, _rank
from marketlens.workflow import ResearchError, run_research

REQUEST = ResearchRequest(
    company="Northwind",
    industry="podcast editing software",
    region="United States",
    audience="enterprise customers",
)


def vendor(name, suffix="com"):
    host = f"https://{name.lower()}.{suffix}"
    return [
        {
            "title": f"{name} product",
            "url": host + "/product",
            "content": f"{name} builds podcast editing software for enterprise customers.",
        },
        {"title": f"About {name}", "url": host + "/about", "content": f"{name} was founded in 2012."},
    ]


def review(index, text):
    return Source(
        kind="discovery",
        id=str(index),
        url=f"https://review{index}.test/tools",
        title="Northwind alternatives",
        excerpt=text,
    )


REVIEWS = [
    review(1, "US enterprise customers choose soundloop for editing podcasts."),
    review(2, "Reviewers rely on soundloop for editing podcasts in distributed teams."),
]


def suggest(pages, name="soundloop", task="editing podcasts", relationship="direct"):
    return Proposal(name=name, source_ids=[p.id for p in pages], task_terms=[task], relationship=relationship)


class Planner:
    def __init__(self):
        self.calls = []

    def discover(self, request, pages):
        self.calls.append((request, pages))
        return DiscoveryPlan(
            topics=["audio production suites", "site:bad.test", "podcast editors"],
            proposals=[suggest(pages), suggest(pages, name="fabricated")],
        )


class AdaptiveTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("offline")))
        self.search = self.enterContext(patch("marketlens.search.TavilyClient.search"))
        self.planner = Planner()

    def run_graph(self, req=REQUEST, *, cap=None, refresh="expired"):
        adapter = TavilyResearch("test-only", follow_up=req.follow_up)
        self.addCleanup(adapter.close)
        return run_research(
            req,
            research=adapter,
            analyst=self.planner,
            control=RunControl(RunPolicy(search_limit=cap), refresh=refresh),
        )

    @staticmethod
    def results(pages):
        return [{"title": p.title, "url": p.url, "content": p.excerpt} for p in pages]

    def test_early_proposal_recovers_unlisted_product_with_two_cited_sites(self):
        def answer(query, **kwargs):
            if "official website" in query:
                return {"results": vendor(query.split('"')[1])}
            if "alternatives to" in query:
                return {"results": self.results(REVIEWS)}
            return {"results": []}

        self.search.side_effect = answer
        self.assertEqual(_rank(REQUEST, REVIEWS), [])
        brief = self.run_graph()
        self.assertEqual(len(self.planner.calls), 1)
        scope, pages = self.planner.calls[0]
        self.assertEqual(scope, REQUEST)
        self.assertEqual(pages[0].url, "https://northwind.com/product")
        self.assertEqual([p.candidate.name for p in brief.profiles], ["soundloop"])
        candidate = brief.profiles[0].candidate
        self.assertEqual((candidate.confidence, candidate.relationship), ("strong", "direct"))
        self.assertEqual(len(candidate.source_ids), 2)
        md = render_markdown(brief)
        self.assertIn("Direct competitor", md)
        self.assertIn("Northwind builds podcast editing software", md)
        self.assertNotIn("fabricated", brief.model_dump_json())
        for subject in (candidate, brief.baseline.candidate):
            self.assertEqual(len(subject.domain_source_ids), 2)
            self.assertTrue(
                any(
                    call.kwargs.get("include_domains") == [subject.domain]
                    and "official pricing" in call.kwargs["query"]
                    for call in self.search.call_args_list
                )
            )
            for ref in subject.domain_source_ids + subject.source_ids:
                self.assertIn(next(p.url for p in brief.sources if p.id == ref), md)
        self.assertEqual((brief.mode, brief.usage.model_calls), ("tavily", 1))
        self.assertEqual((brief.usage.searches, brief.usage.search_limit), (10, 15))
        self.assertEqual(brief.usage.metrics.extra_model_calls, 0)
        self.assertEqual(Briefing.model_validate_json(brief.model_dump_json()), brief)

    def test_buyer_query_preserves_scope_stops_after_match_and_revokes_ambiguous_domain(self):
        def answer(query, **kwargs):
            if "official website" in query:
                return {"results": vendor("Northwind")}
            if "audio production suites" in query:
                alternative = review(3, "StudioLab offers podcast editing for US enterprise customers.")
                alternative.title = "Northwind vs StudioLab"
                return {"results": vendor("Northwind", "io") + self.results([alternative])}
            return {"results": []}

        self.search.side_effect = answer
        brief = self.run_graph()
        queries = [c.kwargs["query"] for c in self.search.call_args_list]
        extra = [q for q in queries if "alternative comparison" in q]
        self.assertEqual(len(extra), 1)
        for term in (
            "Northwind",
            "audio production suites",
            REQUEST.industry,
            REQUEST.region,
            REQUEST.audience,
        ):
            self.assertIn(term, extra[0])
        self.assertFalse(any("site:" in q or "official pricing" in q for q in queries))
        self.assertEqual(brief.baseline.candidate.domain, "")
        self.assertEqual(brief.baseline.candidate.domain_source_ids, [])
        self.assertNotIn("Northwind builds", " ".join(brief.discovery_notes))
        self.assertEqual([p.candidate.name for p in brief.profiles], ["StudioLab"])

    def test_empty_initial_results_allow_query_expansion_without_inventing_candidates(self):
        req = ResearchRequest(
            company="blitzy", industry="AI SDLC", region="United States", audience="enterprise customers"
        )
        pages = [
            review(1, "Devin provides AI coding agents to enterprises in the United States."),
            review(2, "Enterprise customers in the US use Devin for code generation."),
        ]
        for page in pages:
            page.title = "Blitzy alternatives"
        self.planner.discover = lambda request, sources: DiscoveryPlan(
            topics=["autonomous software engineering", "other programming tools"],
            proposals=[suggest(sources, name="fabricated")],
        )

        def answer(query, **kwargs):
            if "autonomous software engineering" in query:
                return {"results": self.results(pages)}
            return {"results": []}

        self.search.side_effect = answer
        brief = self.run_graph(req)
        self.assertEqual(brief.usage.model_calls, 1)
        self.assertEqual([p.candidate.name for p in brief.profiles], ["Devin"])
        self.assertEqual(brief.profiles[0].candidate.confidence, "strong")
        queries = [c.kwargs["query"] for c in self.search.call_args_list]
        self.assertTrue(any("AI SDLC autonomous software engineering" in q for q in queries))
        self.assertFalse(any("other programming tools" in q or "fabricated" in q for q in queries))

    def test_scope_does_not_transfer_from_target_or_different_market(self):
        target_only = review(1, "Northwind provides podcast editing software. BlueLine offers payroll.")
        target_only.title = "Northwind vs BlueLine"
        self.assertEqual(_rank(REQUEST, [target_only]), [])
        pages = [review(i, f"Studio {i} uses soundloop for photo editing.") for i in (1, 2)]
        plan = DiscoveryPlan(proposals=[suggest(pages, task="photo editing")], topics=[])
        self.assertEqual(_rank(REQUEST, pages, plan), [])

    def test_one_regional_match_prompts_a_second_check_of_buyer_fit(self):
        req = ResearchRequest(
            company="EDB",
            industry="enterprise PostgreSQL database",
            region="United States",
            audience="enterprise customers",
            max_depth="tavily",
        )
        first = review(1, "Percona provides PostgreSQL support in the US.")
        second = review(2, "Percona provides PostgreSQL services to enterprise customers.")
        first.title = second.title = "EDB vs Percona"
        (original,) = _rank(req, [first])
        self.assertEqual(original.confidence, "moderate")
        self.assertEqual(original.unconfirmed_scope, [req.audience])

        def answer(query, **kwargs):
            if "alternatives to" in query:
                return {"results": self.results([first])}
            if "alternative comparison" in query and req.audience in query:
                return {"results": self.results([second])}
            return {"results": []}

        self.search.side_effect = answer
        brief = self.run_graph(req)
        self.assertEqual((brief.usage.searches, brief.usage.model_calls), (8, 0))
        candidate = brief.profiles[0].candidate
        self.assertEqual((candidate.name, candidate.confidence), ("Percona", "strong"))
        self.assertEqual(len(candidate.source_ids), 2)
        self.assertFalse(candidate.unconfirmed_scope)

    def test_proposal_cannot_replace_context_task_or_independent_evidence(self):
        for pages, task in [
            (REVIEWS[:1], "editing podcasts"),
            ([REVIEWS[0], review(3, REVIEWS[0].excerpt)], "editing podcasts"),
            (
                [review(i, f"Team {i} uses soundloop for payroll software.") for i in (1, 2)],
                "payroll software",
            ),
            (
                [review(i, f"Team {i} integrates with soundloop for editing podcasts.") for i in (1, 2)],
                "editing podcasts",
            ),
            (
                [
                    review(i, f"Group {i} says soundloop is not a competitor for editing podcasts.")
                    for i in (1, 2)
                ],
                "editing podcasts",
            ),
        ]:
            with self.subTest(text=pages[0].excerpt):
                plan = DiscoveryPlan(proposals=[suggest(pages, task=task)], topics=[])
                self.assertEqual(_rank(REQUEST, pages, plan), [])

    def test_indirect_and_emerging_companies_cannot_be_recommended_as_replacements(self):
        for label, description in [("emerging", "a new entrant"), ("indirect", "a partial substitute")]:
            pages = [
                review(i, f"Publisher {i} identifies soundloop as {description} for editing podcasts.")
                for i in (1, 2)
            ]
            plan = DiscoveryPlan(proposals=[suggest(pages)], topics=[])
            (candidate,) = _rank(REQUEST, pages, plan)
            self.assertEqual((candidate.relationship, candidate.confidence), (label, "moderate"))
            profile = Profile(
                candidate=candidate, features=[Claim(text="Supports editing podcasts.", source_ids=["f"])]
            )
            self.assertFalse(eligible_rival(profile))
            profile.candidate.relationship = "direct"
            self.assertTrue(eligible_rival(profile))

    def test_quick_ceiling_and_news_refresh_honor_a_three_search_limit(self):
        self.search.return_value = {"results": self.results(REVIEWS) + vendor("Northwind")}
        quick = REQUEST.model_copy(update={"max_depth": "tavily", "follow_up": True})
        with self.assertRaisesRegex(ResearchError, "at most 8"):
            self.run_graph(quick, cap=9)
        self.search.assert_not_called()
        for refresh in ("expired", "news"):
            self.search.reset_mock()
            brief = self.run_graph(quick, cap=3, refresh=refresh)
            self.assertEqual((brief.usage.searches, brief.usage.search_limit), (3, 3))
            self.assertEqual(self.search.call_count, 3)
            self.assertEqual(brief.usage.metrics.policy.search_limit, 3)
            final = self.search.call_args.kwargs
            if refresh == "news":
                self.assertEqual(final["topic"], "news")
            else:
                self.assertIn("product features", final["query"])
            self.assertFalse(self.planner.calls)
            self.assertFalse(brief.profiles)

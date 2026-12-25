"""Run the actual graph with isolated, deterministic providers."""

import threading
import unittest
from datetime import date, timedelta
from unittest.mock import Mock, patch

from marketlens.analysis import extract, verify
from marketlens.comparison import Decision
from marketlens.models import Candidate, Claim, Profile, ResearchRequest, Source
from marketlens.report import render_markdown
from marketlens.workflow import ResearchError, load_sample, run_research

DAY = date(2026, 6, 15)
REQ = ResearchRequest(company="Asana")
PICKS = ["One", "Two", "Three"]


def candidate(name):
    return Candidate(
        name=name, domain=name.lower() + ".test", reason="Compared with Example", source_ids=["d"]
    )


class Search:
    def __init__(self, names=PICKS, fail=(), barrier=None):
        self.names, self.fail, self.barrier = names, fail, barrier

    def discover(self, req):
        evidence = Source(id="d", url="https://source.test/a", kind="discovery", title="Alternatives")
        return [candidate(n) for n in self.names], [evidence]

    def gather(self, req, pick):
        if self.barrier:
            self.barrier.wait(timeout=5)
        if pick.name in self.fail:
            raise RuntimeError("private-provider-payload")
        return [
            Source(
                id="p",
                title="Pricing",
                kind="pricing",
                url=f"https://{pick.domain}/pricing",
                excerpt="## Standard\n$5USD\n\nPer user/month if billed annually ($6 billed monthly)",
            ),
            Source(
                id="f",
                title="Shared source",
                kind="features",
                url="https://shared.test/features",
                excerpt=f"{pick.name} offers task automation and dashboards for project teams.\n"
                f"Manage tasks and track milestones in {pick.name}.",
            ),
            Source(
                id="n",
                title=f"{pick.name} launches boards",
                kind="news",
                url="https://news.test/new",
                published=DAY,
                excerpt="Boards release.",
            ),
        ]


class GraphTests(unittest.TestCase):
    def run_graph(self, research, **kwargs):
        return run_research(REQ, research=research, as_of=DAY, **kwargs)

    def test_parallel_workers_preserve_order_isolate_excerpts_and_join(self):
        barrier = threading.Barrier(4)
        steps = []
        report = self.run_graph(Search(barrier=barrier), progress=steps.append)
        self.assertFalse(barrier.broken)
        self.assertEqual([p.candidate.name for p in report.profiles], PICKS)
        self.assertEqual(len(steps), 4)
        self.assertFalse(report.warnings)
        indexed = {s.id: s for s in report.sources}
        self.assertEqual(report.baseline.candidate.name, REQ.company)
        for p in [report.baseline, *report.profiles]:
            self.assertIn("Standard $5USD", p.pricing.text)
            self.assertEqual(len(p.news), 1)
            self.assertIn(p.candidate.name, indexed[p.features[0].source_ids[0]].excerpt)
        self.assertIn("2026-06-15", render_markdown(report))
        self.assertEqual(report.mode, "tavily")

    def test_duplicates_target_and_extras(self):
        report = self.run_graph(Search(["Asana", "One", "one", "Two", "Three", "Four"]))
        self.assertEqual([p.candidate.name for p in report.profiles], PICKS)
        alone = self.run_graph(Search([]))
        self.assertEqual(alone.baseline.candidate.name, REQ.company)
        self.assertFalse(alone.profiles)

    def test_partial_response_keeps_results_and_hides_provider_error(self):
        report = self.run_graph(Search(["One", "Two"], fail=["One"]))
        self.assertEqual(len(report.profiles), 2)
        self.assertIsNone(report.profiles[0].pricing)
        self.assertIsNotNone(report.profiles[1].pricing)
        self.assertIn("Start with Two", report.summary)
        self.assertNotIn("private-provider-payload", report.model_dump_json())
        self.assertIn("Unverified", render_markdown(report))

    def test_no_evidence_no_recommendation(self):
        report = self.run_graph(Search(fail=PICKS))
        self.assertIn("too little", report.summary)
        self.assertNotIn("Start with", report.summary)

    def test_model_fallback_and_credit_free_mode(self):
        model = Mock()
        model.analyze.side_effect = RuntimeError("secret")
        report = self.run_graph(Search(), mode="openai", analyst=model)
        self.assertEqual(model.analyze.call_count, 4)
        model.conclude.assert_not_called()
        self.assertIn("source excerpts", " ".join(report.warnings))
        self.assertNotIn("secret", report.model_dump_json())
        self.run_graph(Search(), mode="tavily", analyst=model)
        self.assertEqual(model.analyze.call_count, 4)

    def test_model_uses_verified_evidence_only(self):
        model = Mock()

        def analyze(pick, sources, req):
            original = extract(pick, sources, req, DAY)
            original.news.append(Claim(text="Invented update", source_ids=["untrusted"]))
            return original

        model.analyze.side_effect = analyze
        model.conclude.return_value = Decision(
            lead="Two", baseline_feature_id="c0_1_f", rival_feature_id="c2_1_f", news_id=None
        )
        report = self.run_graph(Search(), mode="openai", analyst=model)
        model.conclude.assert_called_once()
        self.assertIn("Start with Two", report.summary)
        self.assertNotIn("Invented update", report.model_dump_json())
        self.assertNotIn("Invented update", str(model.conclude.call_args))
        self.assertIn("unsupported", " ".join(report.warnings))

    def test_missing_credentials_are_checked_before_paid_calls(self):
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("marketlens.workflow.dotenv_values", return_value={}),
        ):
            with self.assertRaisesRegex(ResearchError, "TAVILY_API_KEY"):
                run_research(REQ)
            with self.assertRaisesRegex(ResearchError, "OPENAI_API_KEY"):
                run_research(REQ, "openai", research=Search())

    def test_curated_example_has_citations_and_same_basis_costs(self):
        report = load_sample()
        self.assertEqual(report.mode, "sample")
        self.assertEqual(len(report.profiles), 3)
        sources = {s.id: s for s in report.sources}
        self.assertEqual(len(sources), len(report.sources))
        for profile in report.profiles:
            self.assertTrue(profile.pricing and profile.features and profile.analyst_fit and profile.news)
            for item in [
                profile.candidate,
                profile.pricing,
                *profile.features,
                profile.analyst_fit,
                *profile.news,
            ]:
                self.assertTrue(set(item.source_ids) <= sources.keys())
            for item in profile.news:
                for key in item.source_ids:
                    self.assertTrue(
                        0 <= (report.as_of - sources[key].published).days < report.request.news_days
                    )
        amounts = {c.name: c.usd for c in report.annual_costs}
        self.assertAlmostEqual(amounts["Asana"] - amounts["ClickUp"], 238.80)
        self.assertTrue(all(c.source_id in sources for c in report.annual_costs))
        md = render_markdown(report)
        for src in report.sources:
            self.assertIn(src.url, md)


class VerificationTests(unittest.TestCase):
    def test_wrong_vendor_and_unsupported_numbers_are_rejected(self):
        pick = candidate("One")
        p = Profile(candidate=pick, pricing=Claim(text="$15 per seat", source_ids=["p"]))
        for url, excerpt in [
            ("https://one.test.evil.test/", "$15 per seat"),
            ("https://one.test/", "$10 per seat"),
        ]:
            src = Source(id="p", title="Price", url=url, kind="pricing", excerpt=excerpt)
            profile, dropped = verify(p, [src], REQ, DAY)
            self.assertEqual(dropped, 1)
            self.assertIsNone(profile.pricing)

    def test_no_fabricated_links(self):
        src = Source(
            id="f",
            title="Features",
            url="https://one.test/",
            kind="features",
            excerpt="One supports task automation",
        )
        item = Claim(text="[One supports task automation](https://untrusted.test)", source_ids=["f"])
        profile, _ = verify(Profile(candidate=candidate("One"), features=[item]), [src], REQ, DAY)
        self.assertNotIn("untrusted", profile.model_dump_json())

    def test_news_requires_a_recent_dated_event(self):
        for published, title in [
            (DAY - timedelta(days=30), "One launches teams"),
            (DAY + timedelta(days=1), "One launches teams"),
            (None, "One launches teams"),
            (DAY, "One plan comparison"),
        ]:
            src = Source(id="n", kind="news", title=title, published=published, url="https://news.test/a")
            claim = Claim(text=title, source_ids=["n"])
            profile, _ = verify(Profile(candidate=candidate("One"), news=[claim]), [src], REQ, DAY)
            self.assertFalse(profile.news)

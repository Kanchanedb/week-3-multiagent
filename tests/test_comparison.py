"""Baseline-only guidance from synthetic, locally verified profiles."""

from unittest import TestCase

from marketlens.comparison import Decision, comparisons, current_comparison
from marketlens.models import AgentUsage, Briefing, Candidate, Claim, Profile, ResearchRequest, Source
from marketlens.runtime import RunControl


class BaselineOnlyTests(TestCase):
    def setUp(self):
        self.request = ResearchRequest(company="Northwind")
        self.baseline = Profile(candidate=Candidate(name="Northwind", reason="Target"))

    def test_news_only_does_not_suggest_contacting_or_testing_nonexistent_rivals(self):
        self.baseline.news = [Claim(text="Northwind announced a new office.", source_ids=["news"])]
        guidance = comparisons(self.request, self.baseline, [])
        self.assertIn("no verified competitors for Northwind", guidance["summary"])
        self.assertIn("dated news", guidance["summary"])
        self.assertEqual(guidance["summary_ids"], ["news"])
        self.assertIn("Add a product category", guidance["action"])
        for field in ("summary", "counterpoint", "action", "change_trigger"):
            self.assertNotIn("shortlist", guidance[field].lower())
        for field in ("counterpoint_ids", "action_ids", "change_ids"):
            self.assertEqual(guidance[field], [])

    def test_existing_category_and_requirement_guide_the_next_search_without_a_comparison(self):
        req = ResearchRequest(company="Northwind", industry="recording software", capability="noise removal")
        self.baseline.features = [Claim(text="Northwind can record audio.", source_ids=["feature"])]
        guidance = comparisons(req, self.baseline, [])
        self.assertIn("task buyers", guidance["action"])
        self.assertIn(req.capability, guidance["change_trigger"])
        self.assertNotIn("dated news", guidance["summary"])
        self.assertNotIn("Ask vendors", guidance["action"])

    def test_reopening_a_live_report_keeps_the_inferred_scope_without_changing_the_request(self):
        site = Source(
            id="overview", kind="discovery", url="https://northwind.test/", title="Northwind | Audio editing"
        )
        self.baseline.candidate.source_ids = [site.id]
        control = RunControl()
        self.addCleanup(control.close)
        report = Briefing(
            request=self.request,
            inferred_category="Audio editing",
            baseline=self.baseline,
            profiles=[],
            sources=[site],
            mode="tavily",
            as_of="2026-12-25",
            usage=AgentUsage(
                metrics=control.metrics(set(), 1, 0),
                searches=1,
                search_limit=8,
                model_calls=0,
                tool_calls=0,
                notes=0,
            ),
            headline="Research",
            summary="Previous summary",
            action="Test shortlisted products.",
            counterpoint="Previous guidance",
        )
        refreshed = current_comparison(report)
        self.assertIn("task buyers", refreshed.action)
        self.assertEqual(refreshed.request.industry, "")
        self.assertEqual(refreshed.category_refs, [site.id])
        self.assertEqual(report.action, "Test shortlisted products.")

    def test_model_cannot_select_a_missing_rival(self):
        decision = Decision(lead="Other", baseline_feature_id="a", rival_feature_id="b", news_id=None)
        with self.assertRaisesRegex(ValueError, "Unverified decision"):
            comparisons(self.request, self.baseline, [], decision)

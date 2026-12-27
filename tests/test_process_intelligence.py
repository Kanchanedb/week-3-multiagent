"""Synthetic Celonis comparisons through the real discovery and verification paths."""

import os
from decimal import Decimal
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from marketlens.comparison import buyer_task, current_comparison
from marketlens.models import Briefing, Candidate, Claim, Profile, ResearchRequest, Source
from marketlens.providers import configured
from marketlens.report import BriefView, render_markdown
from marketlens.search import _rank, domain_for
from marketlens.workflow import ResearchError, run_research
from marketlens.workspace import Reader

REQUEST = ResearchRequest(
    company="Celonis",
    industry="Process intelligence tool",
    audience="Enterprise Customers",
    region="United States",
)


def comparison(title: str, excerpt: str) -> Source:
    return Source(id="d1", kind="discovery", url="https://review.test/products", title=title, excerpt=excerpt)


class ProcessIntelligenceTests(TestCase):
    def test_title_variants_represent_one_vendor(self):
        for name, domain, title in (
            ("UiPath", "uipath.com", "Celonis vs UiPath Process Mining"),
            ("SAP Signavio", "signavio.com", "Celonis vs SAP Signavio Process Intelligence"),
            ("ARIS", "aris.com", "ARIS Process Mining vs Celonis"),
        ):
            with self.subTest(title=title):
                page = comparison(title, f"{name} provides process mining to enterprises.")
                picks = _rank(REQUEST, [page])
                self.assertEqual([(c.name, c.domain, c.source_ids) for c in picks], [(name, domain, ["d1"])])

    def test_comparison_needs_relevant_evidence_even_for_known_vendors(self):
        request = REQUEST.model_copy(update={"industry": "Process mining software"})
        unrelated = comparison("Celonis vs ARIS", "ARIS provides generic enterprise software.")
        self.assertEqual(_rank(request, [unrelated]), [])
        relevant = comparison("Celonis vs NewCo", "NewCo supports process intelligence for enterprises.")
        picks = _rank(request, [relevant])
        self.assertEqual([(c.name, c.domain) for c in picks], [("NewCo", "")])
        self.assertEqual(domain_for("Celonis Cloud"), "")

    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        settings = {"TAVILY_API_KEY": "offline-only", "LLM_PROVIDER": "openrouter"}
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value=settings))
        self.search = self.enterContext(patch("marketlens.search.TavilyClient.search"))

    def test_auto_keeps_cited_process_evidence_for_requested_company(self):
        def replies(query, topic, **kwargs):
            if "alternatives to" in query or "vs competitors" in query:
                return {
                    "results": [
                        {
                            "url": "https://review.test/alternatives",
                            "title": "Celonis vs SAP Signavio",
                            "content": "SAP Signavio offers process mining for enterprise customers in the US.",
                        }
                    ]
                }
            if topic == "news" or "official pricing" in query:
                return {"results": []}
            target = '"Celonis"' in query
            return {
                "results": [
                    {
                        "url": "https://www.celonis.com/features"
                        if target
                        else "https://signavio.com/features",
                        "title": "Platform overview",
                        "content": "Our platform offers process intelligence for supply chains."
                        if target
                        else "SAP Signavio supports process mining for operations.",
                    }
                ]
            }

        self.search.side_effect = replies
        brief = run_research(REQUEST, mode="auto")
        self.assertEqual(brief.request, REQUEST)
        self.assertEqual(brief.baseline.candidate.domain, "celonis.com")
        self.assertEqual([p.candidate.name for p in brief.profiles], ["SAP Signavio"])
        self.assertEqual((brief.usage.searches, brief.usage.model_calls), (8, 0))
        sources = {s.id: s for s in brief.sources}
        for profile in (brief.baseline, brief.profiles[0]):
            self.assertIsNone(profile.pricing)
            feature = profile.features[0]
            self.assertIn(feature.text, sources[feature.source_ids[0]].excerpt)
        queries = [call.kwargs for call in self.search.call_args_list]
        self.assertTrue(any("vs competitors process mining" in q["query"] for q in queries))
        self.assertTrue(any(q.get("include_domains") == ["celonis.com"] for q in queries))
        html = Reader(BriefView(brief)).render("Synthetic test")
        self.assertIn("Celonis vs. competitors", html)
        self.assertNotIn("Asana", html)
        original = brief.model_dump_json()
        self.assertEqual(current_comparison(brief).model_dump_json(), original)
        brief.counterpoint = "Stale guidance"
        shown = current_comparison(brief)
        self.assertEqual(brief.counterpoint, "Stale guidance")
        self.assertEqual(shown.model_dump_json(), original)
        self.assertEqual(self.search.call_count, 8)
        modeled = brief.model_copy(update={"mode": "openai"})
        self.assertIs(current_comparison(modeled), modeled)

    def test_software_filters_do_not_suggest_a_travel_use_case(self):
        profile = Profile(candidate=Candidate(name="Celonis", reason="Baseline"))
        for text, expected in (
            ("Use filters to review the latest results", "narrowing search results"),
            ("Find objects and events with filters", "finding objects and events in a data model"),
        ):
            profile.features = [Claim(text=text, source_ids=["feature"])]
            self.assertEqual(buyer_task(profile), (expected, profile.features[0]))

    def test_duplicate_news_preserves_both_citations_on_one_row(self):
        urls = ("https://news.test/announcement", "https://news.test/announcement?ref=1")
        sources = [
            Source(id=f"n{i}", kind="news", title="Update", url=url, published="2026-12-02")
            for i, url in enumerate(urls)
        ]
        profile = Profile(
            candidate=Candidate(name=REQUEST.company, reason="Baseline"),
            news=[Claim(text="Community update", source_ids=[s.id]) for s in sources],
        )
        brief = Briefing(
            request=REQUEST,
            baseline=profile,
            sources=sources,
            profiles=[],
            as_of="2026-12-25",
            mode="tavily",
            headline="Test",
            summary="Test",
            action="Test",
            counterpoint="Test",
        )
        self.assertIs(current_comparison(brief), brief)
        self.assertEqual(
            list(BriefView(brief).updates(profile)), [("2026-12-02", "Community update", ["n0", "n1"])]
        )
        self.assertEqual(render_markdown(brief).count("Community update"), 1)

    def test_domain_hints_alone_cannot_create_a_briefing(self):
        self.search.return_value = {"results": []}
        with self.assertRaisesRegex(ResearchError, "No usable evidence"):
            run_research(REQUEST, mode="auto")

    def test_capped_form_identifies_the_missing_rate_and_keeps_the_limit_on_retry(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=10)
        app.session_state.model_defaults = (configured({"LLM_PROVIDER": "openrouter"}), None)
        app.run()

        def amount(label):
            return next(field for field in app.number_input if field.label == label)

        app.text_input[0].set_value(REQUEST.company)
        app.text_input[1].set_value(REQUEST.industry)
        app.text_input[2].set_value(REQUEST.audience)
        app.text_input[3].set_value(REQUEST.region)
        original = app.session_state.briefing
        amount("Maximum estimated spend (USD)").set_value(5.0).run()
        self.assertFalse(app.exception)
        self.search.assert_not_called()
        self.assertIn("USD per basic search", app.error[0].value)
        self.assertIn("Developer workspace", app.error[0].value)
        for key in ("run_research", "update_news", "refresh_research"):
            self.assertTrue(app.button(key=key).disabled)
        self.assertNotIn("live_job", app.session_state)
        self.assertNotIn("failed_research", app.session_state)
        self.assertEqual(app.session_state.briefing, original)
        self.assertEqual(len(app.download_button), 2)
        app.run()
        self.assertEqual(amount("Maximum estimated spend (USD)").value, 5.0)
        self.search.assert_not_called()
        self.search.return_value = {
            "results": [
                {
                    "title": "Celonis platform",
                    "url": "https://www.celonis.com/features",
                    "content": "Our platform offers process intelligence for supply chains.",
                }
            ]
        }
        app.button(key="open_billing").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(app.session_state.developer_workspace)
        amount("USD per basic search").set_value(0.008)
        app.form_submit_button(key="save_billing").click().run()
        self.assertFalse(app.exception)
        app.button(key="switch_workspace").click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertEqual(amount("Maximum estimated spend (USD)").value, 5.0)
        self.assertFalse(app.button(key="run_research").disabled)
        self.search.assert_not_called()
        app.button(key="run_research").click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertEqual(app.session_state.briefing.request, REQUEST)
        metrics = app.session_state.briefing.usage.metrics
        self.assertEqual(metrics.policy.limit_usd, 5)
        self.assertEqual(metrics.estimated_usd, Decimal("0.008") * self.search.call_count)
        html = " ".join(element.value for element in app.html)
        self.assertIn("<h1>What do we still need to compare Celonis with alternatives?</h1>", html)
        self.assertNotIn("Asana", html)
        self.assertEqual(len(app.download_button), 2)

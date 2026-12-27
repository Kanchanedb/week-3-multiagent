"""The research draft is reactive, while running providers still needs an explicit action."""

from concurrent.futures import Future
from pathlib import Path
from queue import SimpleQueue
from unittest import TestCase
from unittest.mock import MagicMock, patch

from streamlit.testing.v1 import AppTest

from marketlens.controls import LiveJob, Submission, _finish
from marketlens.models import ResearchRequest, RunPolicy
from marketlens.runtime import RunControl
from marketlens.workflow import load_sample

APP = Path(__file__).resolve().parents[1] / "app.py"


class ResearchFormTests(TestCase):
    def setUp(self):
        self.live = self.enterContext(patch("marketlens.workflow.run_research"))
        self.app = AppTest.from_file(str(APP), default_timeout=10).run()
        self.assertFalse(self.app.exception)

    def summary(self):
        return self.app.container(key="research_limits").markdown[0].value

    def test_question_changes_promote_settings_without_clearing_other_edits(self):
        app = self.app
        questions = {
            "landscape": ("Who are my competitors?", ["capability", "multiple_markets"]),
            "comparison": ("How do products and prices compare?", ["seats", "capability", "complex_pricing"]),
            "market_entry": ("Should we enter this market?", ["emerging_market", "multiple_markets"]),
            "strategy": ("How should we respond to competitors?", ["detailed_recommendations"]),
            "monitoring": ("What has changed recently?", ["news_days"]),
        }
        select = app.selectbox(key="scope_0_objective")
        self.assertEqual(select.options, [title for title, _ in questions.values()])
        self.assertEqual(select.value, "landscape")
        self.assertIsNone(app.number_input(key="scope_0_seats").value)
        self.assertIn("Past 30 days · No required capability", [c.value for c in app.caption])
        app.text_input(key="scope_0_region").set_value("Canada")
        app.number_input(key="scope_0_seats").set_value(17)
        app.text_input(key="scope_0_capability").set_value("Task lists")
        app.checkbox(key="scope_0_complex_pricing").check()
        app.selectbox(key="scope_0_news_days").select(90)
        descriptions = set()
        for objective, (_, primary) in questions.items():
            with self.subTest(objective=objective):
                app.selectbox(key="scope_0_objective").select(objective).run()
                self.assertFalse(app.exception)
                descriptions.add(app.container(key="research_form").caption[0].value)
                keys = [item.key for item in app.expander(key="refine_research")]
                self.assertEqual(
                    keys[1 : keys.index("other_criteria")], ["scope_0_" + key for key in primary]
                )
                self.assertEqual(
                    set(keys[1:]) - {"other_criteria"},
                    {
                        "scope_0_" + key
                        for key in [
                            "news_days",
                            "seats",
                            "capability",
                            "multiple_markets",
                            "complex_pricing",
                            "emerging_market",
                            "detailed_recommendations",
                        ]
                    },
                )
                self.assertEqual(app.text_input(key="scope_0_region").value, "Canada")
                self.assertTrue(
                    any(
                        "Past 90 days · Team of 17 · Requires `Task lists` · Complex pricing" in c.value
                        for c in app.caption
                    )
                )
        self.assertEqual(len(descriptions), 5)
        self.assertIn("one-time search", app.container(key="research_form").caption[0].value)
        self.live.assert_not_called()

    def test_limits_are_visible_and_current_before_all_actions(self):
        app = self.app
        footer = app.container(key="research_footer")
        self.assertEqual([b.label for b in footer.button], ["Run live research", "Update news", "Refresh"])
        self.assertIn("2 min · Up to 15 searches · 2 AI calls", self.summary())
        self.assertIn("No spending cap", self.summary())
        self.assertEqual([x.key for x in footer.toggle], ["scope_0_follow_up"])
        self.assertNotIn("search_rate_tavily", [f.key for f in app.number_input])
        self.assertFalse(any("Model context window" in f.label for f in app.number_input))
        self.assertIn("AI provider", [s.label for s in app.expander(key="advanced_research").selectbox])
        app.slider(key="search_limit_openai").set_value(9)
        app.number_input(key="deadline_seconds").set_value(75)
        app.toggle(key="scope_0_follow_up").set_value(True).run()
        self.assertIn("75 sec · Up to 9 searches · 2 AI calls · Gap searches on", self.summary())
        for level, calls in (("openai", 6), ("deepagents", 36), ("tavily", 0), ("auto", 2)):
            app.selectbox(key="research_depth").select(level).run()
            self.assertFalse(app.exception)
            self.assertIn(f"{calls} AI calls", self.summary())
        self.assertIn("Up to 9 searches", self.summary())
        app.number_input(key="limit_usd").set_value(0.0).run()
        self.assertIn("Cached results only", self.summary())
        self.assertIn("0 paid requests", self.summary())
        self.assertNotIn("Gap searches on", self.summary())
        self.assertFalse(any(b.disabled for b in app.container(key="research_footer").button))
        self.assertFalse(app.error)
        self.live.assert_not_called()

    def test_clear_copied_team_size(self):
        app = self.app
        next(b for b in app.button if b.label == "Use this scope").click().run()
        self.assertEqual(app.number_input(key="scope_1_seats").value, 10)
        app.number_input(key="scope_1_seats").set_value(None).run()
        self.assertFalse(app.exception)
        self.assertIsNone(app.number_input(key="scope_1_seats").value)
        self.assertFalse(any("Team of 10" in c.value for c in app.caption))
        self.live.assert_not_called()

    def test_reader_progress_uses_running_budget_and_removes_meter_at_completion(self):
        policy = RunPolicy(search_provider="exa", search_limit=9, deadline_seconds=60)
        request = ResearchRequest(company="Example")
        control = RunControl(policy)
        self.addCleanup(control.close)
        control.search()
        future = Future()
        job = LiveJob(Submission(request, "auto", False, policy=policy), control, future, SimpleQueue())
        report = load_sample()
        meter, stop = MagicMock(), MagicMock()
        status = MagicMock()
        with (
            patch("marketlens.controls.st.empty", side_effect=[meter, stop]),
            patch("marketlens.controls.st.session_state", {"live_job": job}),
            patch("marketlens.controls.sleep", side_effect=lambda _: future.set_result(report)),
        ):
            self.assertIs(_finish(job, status, developer=False), report)
        meter.progress.assert_called_once()
        self.assertIn(
            "Searches 1/9 · AI calls 0/2 · Estimate unavailable", meter.progress.call_args.kwargs["text"]
        )
        self.assertEqual(stop.button.call_args.args[0], "Stop research")
        meter.empty.assert_called_once()
        stop.empty.assert_called_once()

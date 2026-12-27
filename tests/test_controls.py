"""The workspace controls never start live work from a view change."""

import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from marketlens.models import ResearchRequest
from marketlens.workflow import load_sample

APP = Path(__file__).resolve().parents[1] / "app.py"


class WorkspaceControlTests(unittest.TestCase):
    def setUp(self):
        self.sample = load_sample()
        self.live = self.enterContext(patch("marketlens.workflow.run_research", return_value=self.sample))
        self.app = AppTest.from_file(str(APP), default_timeout=8).run()
        self.assertFalse(self.app.exception)

    def button(self, label):
        return next(button for button in self.app.button if button.label == label)

    def choice(self, label):
        return next(field for field in self.app.selectbox if field.label == label)

    def test_reload_migrates_the_displayed_report_and_clears_old_discovery(self):
        previous = self.sample.model_copy(deep=True)
        del previous.profiles[0].candidate.semantic_evidence
        self.app.session_state["briefing"] = previous
        self.app.session_state["recent_live"] = (float("inf"), previous)
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertNotIn("recent_live", self.app.session_state)
        self.assertIsNone(self.app.session_state["briefing"].profiles[0].candidate.semantic_evidence)
        self.live.assert_not_called()

    def test_verification_disclosure_tracks_provider_and_existing_model_limits(self):
        def notice():
            return next(c.value for c in self.app.caption if "Live runs may incur charges" in c.value)

        self.assertIn("OpenAI may receive your buyer scope and short source excerpts", notice())
        self.assertIn("2 model calls total", notice())
        self.assertIn(
            "After planning, at most one call within this limit may verify unresolved competitors", notice()
        )
        self.assertIn("Verification may leave no model call for comparison", notice())
        self.choice("AI provider").select("openrouter").run()
        self.assertIn("OpenRouter and its upstream model provider may receive your buyer scope", notice())
        for mode, calls in (("openai", 6), ("deepagents", 36)):
            self.choice("Research mode").select(mode).run()
            self.assertIn(f"{calls} model calls total", notice())
            self.assertIn("verify unresolved competitors", notice())
            self.assertNotIn("no model call for comparison", notice())
        self.choice("Research mode").select("tavily").run()
        self.assertIn("0 model calls. No data goes to OpenAI or OpenRouter", notice())
        self.assertNotIn("verify unresolved competitors", notice())
        self.live.assert_not_called()

    def test_opening_live_settings_uses_only_the_nonsecret_search_default(self):
        config = {"EXA_API_KEY": "fake-private-credential"}
        with (
            patch("marketlens.workflow.dotenv_values", return_value=config) as settings,
            patch.dict("os.environ", {"SEARCH_PROVIDER": ""}),
        ):
            self.app.run()
            settings.assert_not_called()
            panel = AppTest.from_string(
                "from marketlens.controls import research\nresearch(opened=True)"
            ).run()
            self.assertFalse(panel.exception)
            settings.assert_called_once()
            self.assertEqual(next(f for f in panel.selectbox if f.label == "Search provider").value, "exa")
            self.assertNotIn(config["EXA_API_KEY"], str(panel.session_state))
            self.assertNotIn(config["EXA_API_KEY"], str(panel.main))
            config["SEARCH_PROVIDER"] = "invalid"
            panel.run()
            self.assertIn("SEARCH_PROVIDER", panel.error[0].value)
            self.assertFalse(panel.form_submit_button)
            self.live.assert_not_called()

    def test_copy_scope_is_explicit_no_spend_and_preserves_zero_model_limit(self):
        self.assertEqual(self.app.number_input[0].value, 0)
        self.assertEqual(self.app.text_input[4].value, "")
        self.choice("Maximum allowed depth").select("tavily").run()
        self.button("Use this scope").click().run()
        self.assertFalse(self.app.exception)
        self.assertNotIn("panel_revision", self.app.session_state)
        self.assertEqual(self.choice("Maximum allowed depth").value, "tavily")
        self.assertEqual(self.app.number_input[0].value, self.sample.request.seats)
        self.assertEqual(self.app.text_input[4].value, self.sample.request.capability)
        self.assertEqual(self.app.text_input[2].value, self.sample.request.audience)
        self.live.assert_not_called()

        self.app.form_submit_button[0].click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.session_state.panel_revision, 1)
        self.live.assert_called_once()
        self.assertEqual(
            self.live.call_args.args[0], self.sample.request.model_copy(update={"max_depth": "tavily"})
        )

    def test_copy_loads_current_custom_scope_without_copying_its_spending_permissions(self):
        alternate = ResearchRequest(
            company="Shopify",
            industry="Ecommerce",
            audience="Independent retailers",
            region="Canada",
            seats=3,
            capability="Store pickup",
            objective="market_entry",
            news_days=21,
            emerging_market=True,
            complex_pricing=True,
            multiple_markets=True,
            detailed_recommendations=True,
            max_depth="deepagents",
            follow_up=True,
        )
        self.app.session_state.briefing = self.sample.model_copy(update={"request": alternate})
        self.choice("Research mode").select("tavily").run()
        self.button("Use this scope").click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.choice("Research mode").value, "tavily")
        self.assertEqual(self.choice("News window").value, 21)
        self.assertFalse(self.app.toggle[0].value)
        self.assertEqual(self.choice("Research objective").value, "market_entry")
        self.assertTrue(all(box.value for box in self.app.checkbox))
        self.live.assert_not_called()
        self.app.form_submit_button[0].click().run()
        self.live.assert_called_once()
        self.assertEqual(self.live.call_args.kwargs["mode"], "tavily")
        self.assertEqual(
            self.live.call_args.args[0],
            alternate.model_copy(update={"max_depth": "tavily", "follow_up": False}),
        )

    def test_switching_examples_closes_menu_and_leaves_draft_alone(self):
        self.button("Use this scope").click().run()
        self.button("View saved Tavily run").click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.session_state.panel_revision, 1)
        self.assertTrue(self.app.session_state.snapshot)
        self.assertEqual(self.app.number_input[0].value, self.sample.request.seats)
        self.assertEqual(self.app.text_input[4].value, self.sample.request.capability)
        self.live.assert_not_called()

    def test_required_fields_are_validated_on_the_server(self):
        self.app.text_input[0].set_value("   ")
        self.app.form_submit_button[0].click().run()
        self.assertFalse(self.app.exception)
        self.assertTrue(self.app.error)
        self.assertEqual(self.app.session_state.briefing, self.sample)
        self.live.assert_not_called()

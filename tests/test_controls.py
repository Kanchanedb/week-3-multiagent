"""The workspace controls never start live work from a view change."""

import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from marketlens.models import ResearchRequest
from marketlens.workflow import load_sample

APP = Path(__file__).resolve().parents[1] / "app.py"


def save_billing_settings(app, rates):
    """Open the lazy developer controls, save test rates and return to the current draft."""
    app.button(key="switch_workspace").click().run()
    # AppTest has no Expander.open() action.
    app.session_state["billing_settings"] = True
    app.run()
    for label, value in rates.items():
        next(f for f in app.number_input if f.label == label).set_value(value)
    app.form_submit_button(key="save_billing").click().run()
    captions = " ".join(c.value for c in app.caption)
    app.button(key="switch_workspace").click().run()
    return captions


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

    def team_size(self):
        return next(field for field in self.app.number_input if field.label == "Team size (optional)")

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
            self.choice("Research depth").select(mode).run()
            self.assertIn(f"{calls} model calls total", notice())
            self.assertIn("verify unresolved competitors", notice())
            self.assertNotIn("no model call for comparison", notice())
        self.choice("Research depth").select("tavily").run()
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
            self.assertFalse(
                {"run_research", "refresh_research", "update_news"} & {b.key for b in panel.button}
            )
            self.live.assert_not_called()

    def test_copy_scope_is_explicit_no_spend_and_preserves_zero_model_limit(self):
        self.assertIsNone(self.team_size().value)
        self.assertEqual(self.app.text_input[4].value, "")
        self.choice("Maximum allowed depth").select("tavily").run()
        self.button("Use this scope").click().run()
        self.assertFalse(self.app.exception)
        self.assertNotIn("panel_revision", self.app.session_state)
        self.assertEqual(self.choice("Maximum allowed depth").value, "tavily")
        self.assertEqual(self.team_size().value, self.sample.request.seats)
        self.assertEqual(self.app.text_input[4].value, self.sample.request.capability)
        self.assertEqual(self.app.text_input[2].value, self.sample.request.audience)
        self.live.assert_not_called()

        self.app.button(key="run_research").click().run()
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
        self.choice("Research depth").select("tavily").run()
        self.button("Use this scope").click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.choice("Research depth").value, "tavily")
        self.assertEqual(self.choice("News window").value, 21)
        follow_up = next(toggle for toggle in self.app.toggle if toggle.label == "Search once more for gaps")
        self.assertFalse(follow_up.value)
        self.assertEqual(self.choice("What would you like to understand?").value, "market_entry")
        self.assertTrue(all(box.value for box in self.app.checkbox))
        self.live.assert_not_called()
        self.app.button(key="run_research").click().run()
        self.live.assert_called_once()
        self.assertEqual(self.live.call_args.kwargs["mode"], "tavily")
        self.assertEqual(
            self.live.call_args.args[0],
            alternate.model_copy(update={"max_depth": "tavily", "follow_up": False}),
        )

    def test_workspace_button_switches_only_this_session_and_keeps_the_briefing(self):
        def check_header(label):
            self.assertFalse(self.app.exception)
            actions = [
                item.proto.popover.label if item.type == "popover" else item.label
                for item in self.app.container(key="masthead")
                if item.type == "popover" or item.key == "switch_workspace"
            ]
            self.assertEqual(actions, ["Export", label, "New research"])
            self.assertEqual(self.app.session_state.briefing, self.sample)
            self.assertEqual(
                [button.label for button in self.app.download_button], ["Download briefing", "Download data"]
            )

        def check_reader():
            check_header("Developer workspace")
            self.assertNotIn("Save new traces on this computer", [toggle.label for toggle in self.app.toggle])
            buttons = {button.label for button in self.app.button}
            self.assertFalse({"View saved Tavily run", "Replay Auto", "Replay Deep Agents"} & buttons)
            self.assertNotIn("Evaluations", [s.value for s in self.app.subheader])

        check_reader()
        self.button("Developer workspace").click().run()
        check_header("Back to briefing")
        self.assertIn("Evaluations", [s.value for s in self.app.subheader])
        self.assertIn("Replay Auto", [button.label for button in self.app.button])
        other = AppTest.from_file(str(APP), default_timeout=8).run()
        self.assertFalse(other.exception)
        self.assertEqual(other.button(key="switch_workspace").label, "Developer workspace")
        self.assertNotIn("Evaluations", [s.value for s in other.subheader])
        self.button("Back to briefing").click().run()
        check_reader()
        self.live.assert_not_called()

    def test_loading_a_developer_archive_leaves_the_reader_draft_alone(self):
        self.button("Use this scope").click().run()
        self.assertFalse(self.app.exception)
        self.assertNotIn("View saved Tavily run", [button.label for button in self.app.button])
        self.button("Developer workspace").click().run()
        self.assertFalse(self.app.exception)
        self.button("View saved Tavily run").click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.button(key="switch_workspace").label, "Developer workspace")
        self.assertTrue(self.app.session_state.snapshot)
        self.assertEqual(self.team_size().value, self.sample.request.seats)
        self.assertEqual(self.app.text_input[4].value, self.sample.request.capability)
        self.live.assert_not_called()

    def test_view_offline_sample_opens_the_reader_from_the_developer_workspace(self):
        self.button("Developer workspace").click().run()
        self.button("View offline sample").click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.button(key="switch_workspace").label, "Developer workspace")
        self.assertEqual(self.app.session_state.briefing, self.sample)
        self.assertFalse(self.app.session_state.snapshot)
        self.live.assert_not_called()

    def test_required_fields_are_validated_on_the_server(self):
        self.app.text_input[0].set_value("   ")
        self.app.button(key="run_research").click().run()
        self.assertFalse(self.app.exception)
        self.assertTrue(self.app.error)
        self.assertEqual(self.app.session_state.briefing, self.sample)
        self.live.assert_not_called()

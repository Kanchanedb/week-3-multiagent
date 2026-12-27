"""Review actual Streamlit briefings offline, using a temporary database and mocked HTTP."""

import json
import os
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import httpx
from streamlit.testing.v1 import AppTest

from marketlens.eval_store import EvalStore, StoreError, briefing_id
from marketlens.judge import RUBRIC_VERSION, WEIGHTS
from marketlens.providers import DEFAULT_ROUTER, ModelRoute
from marketlens.report import render_markdown
from tests.test_planner_transport import response

APP = Path(__file__).resolve().parents[1] / "app.py"
ROUTER = ModelRoute(provider="openrouter", model=DEFAULT_ROUTER)


class EvaluationPanelTests(TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("marketlens.eval_store.DEFAULT_PATH", root / "reviews.sqlite3"))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "LLM_PROVIDER": "openrouter",
                    "OPENROUTER_API_KEY": "test-credential",
                    "OPENROUTER_MODEL": DEFAULT_ROUTER,
                },
            )
        )
        self.settings = self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={}))
        self.research = self.enterContext(patch("marketlens.workflow.run_research"))
        self.http = self.enterContext(
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=self.reply)
        )
        self.app = AppTest.from_file(str(APP), default_timeout=15).run()
        self.brief = self.app.session_state["briefing"]
        self.store = EvalStore()

    def tearDown(self):
        self.assertFalse(self.app.exception)
        self.research.assert_not_called()

    def reply(self, request):
        return response(
            json.loads(request.content),
            {
                "scores": {
                    name: {
                        "score": 4,
                        "reason": "Check <b>evidence</b>.",
                        "source_ids": [self.brief.sources[0].id],
                    }
                    for name in WEIGHTS
                },
                "summary": "Try a pilot.",
                "critical_issues": ["<script>invalid()</script>"],
            },
        )

    def open_panel(self, panel):
        key = panel + "_" + briefing_id(self.app.session_state["briefing"])
        self.app.session_state[key] = True
        self.app.run()
        self.assertFalse(self.app.exception)

    def click(self, label):
        next(button for button in self.app.button if button.label == label).click().run()
        self.assertFalse(self.app.exception)

    def save(self):
        next(b for b in self.app.form_submit_button if b.label == "Save feedback").click().run()
        self.assertFalse(self.app.exception)

    def html(self):
        return "\n".join(block.value for block in self.app.html)

    def test_feedback_requires_two_answers_and_updates_only_this_session_and_report(self):
        self.assertFalse(self.store.path.exists())
        self.open_panel("rate")
        self.save()
        self.assertTrue(self.app.warning)
        self.assertFalse(self.store.path.exists())
        self.app.radio[0].set_value(2)
        self.app.radio[1].set_value("Partly")
        self.app.multiselect[-1].select("Pricing error")
        self.app.text_area[-1].set_value("private@example.test")
        self.save()
        self.assertFalse(self.store.records())
        self.app.text_area[-1].set_value("Show monthly billing.")
        self.save()
        self.assertTrue(self.app.success)
        self.app.radio[0].set_value(3)
        self.save()
        self.assertEqual(
            [r["payload"] for r in self.store.records()],
            [
                {
                    "usefulness": 3,
                    "decision": "Partly",
                    "issues": ["Pricing error"],
                    "comment": "Show monthly billing.",
                }
            ],
        )
        self.click("View saved Tavily run")
        self.open_panel("rate")
        self.assertIsNone(self.app.radio[0].value)
        self.assertEqual(self.app.text_area[-1].value, "")
        self.click("View offline sample")
        self.open_panel("rate")
        self.assertEqual(self.app.radio[0].value, 3)
        self.app = AppTest.from_file(str(APP), default_timeout=15).run()
        self.open_panel("rate")
        self.assertIsNone(self.app.radio[0].value)
        self.assertEqual(self.app.text_area[-1].value, "")
        self.http.assert_not_called()
        self.settings.assert_not_called()

    def test_explicit_judgment_and_feedback_are_separate_from_research_and_downloads(self):
        original = self.brief.model_dump_json()
        markdown = render_markdown(self.brief)
        self.open_panel("rate")
        self.app.radio[0].set_value(4)
        self.app.radio[1].set_value("Yes")
        self.app.text_area[-1].set_value("Never send this comment.")
        self.save()
        self.open_panel("judge")
        self.http.assert_not_called()
        self.assertTrue(any("separate from the research budget" in c.value for c in self.app.caption))
        self.click("Run LLM judge")
        self.http.assert_called_once()
        req = self.http.call_args.args[0]
        self.assertEqual(str(req.url), ROUTER.endpoint)
        self.assertNotIn(b"Never send this comment", req.content)
        self.assertEqual(self.store.get_judge(self.brief, ROUTER, RUBRIC_VERSION)["overall_pct"], 80)
        self.assertIn("80% weighted score", self.html())
        self.assertIn("Critical issues to review", self.html())
        self.assertIn("&lt;script&gt;invalid()", self.html())
        self.assertIn("Check &lt;b&gt;evidence", self.html())
        self.assertNotIn("<script>invalid()", self.html())
        self.assertTrue(all(label in self.html() for label in WEIGHTS))
        self.assertEqual(len(self.app.download_button), 3)
        self.assertEqual(self.app.session_state["briefing"].model_dump_json(), original)
        self.assertEqual(render_markdown(self.app.session_state["briefing"]), markdown)
        self.app = AppTest.from_file(str(APP), default_timeout=15).run()
        self.assertEqual(len(self.app.download_button), 2)
        self.open_panel("judge")
        self.assertIn("80% weighted score", self.html())
        self.assertNotIn("Run LLM judge", [b.label for b in self.app.button])
        self.app.selectbox[-1].select("OpenAI · " + ModelRoute().model).run()
        self.assertIn("Run LLM judge", [b.label for b in self.app.button])
        self.assertNotIn("80% weighted score", self.html())
        self.http.assert_called_once()

    def test_missing_excerpts_disable_the_judge_but_allow_feedback(self):
        self.click("View saved Tavily run")
        self.open_panel("judge")
        self.assertTrue(any("no saved source excerpts" in i.value for i in self.app.info))
        self.assertNotIn("Run LLM judge", [b.label for b in self.app.button])
        self.open_panel("rate")
        self.assertTrue(self.app.radio)
        self.settings.assert_not_called()
        self.http.assert_not_called()

    def test_unused_invalid_direct_model_cannot_block_the_configured_router(self):
        with patch.dict(os.environ, {"OPENAI_MODEL": "invalid model"}):
            self.open_panel("judge")
            self.assertEqual(self.app.selectbox[-1].value, "OpenRouter · " + DEFAULT_ROUTER)
            self.assertIn("Run LLM judge", [b.label for b in self.app.button])
        self.http.assert_not_called()

    def test_storage_failure_never_resubmits_a_paid_request(self):
        self.open_panel("judge")
        with patch.object(EvalStore, "prepare", side_effect=StoreError()):
            self.click("Run LLM judge")
        self.http.assert_not_called()
        with patch.object(EvalStore, "save_judge", side_effect=StoreError()):
            self.click("Run LLM judge")
            self.assertTrue(self.app.warning)
            self.assertIn("80% weighted score", self.html())
            self.click("Retry saving locally")
            self.assertTrue(self.app.error)
            self.assertEqual(len(self.app.download_button), 3)
        self.click("Retry saving locally")
        self.assertEqual(len(self.store.records()), 1)
        self.http.assert_called_once()

    def test_provider_failure_never_discloses_diagnostics_or_automatically_retries(self):
        self.open_panel("judge")
        self.http.side_effect = RuntimeError("private diagnostics")
        self.click("Run LLM judge")
        self.assertTrue(self.app.error)
        self.assertNotIn("private diagnostics", str(self.app.error))
        self.app.run()
        self.http.assert_called_once()
        self.assertEqual(self.store.records(), [])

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

    def open_judge(self):
        self.click("Developer workspace")
        group = self.app.container(key="evaluations")
        self.assertIn("LLM as judge", group.expander[1].label)
        self.assertNotIn(
            "Did this help you decide what to do next?", [s.label for s in self.app.segmented_control]
        )
        self.app.session_state["judge_" + briefing_id(self.app.session_state["briefing"])] = True
        self.app.run()
        self.assertFalse(self.app.exception)

    def view_snapshot(self):
        self.click("Developer workspace")
        self.click("View saved Tavily run")
        self.click("Back to briefing")

    def field(self, name):
        return self.app.get_by_key(name + "_" + briefing_id(self.app.session_state["briefing"]))

    def choose(self, decision):
        self.field("decision").set_value(decision).run()
        self.assertFalse(self.app.exception)

    def click(self, label):
        next(button for button in self.app.button if button.label == label).click().run()
        self.assertFalse(self.app.exception)

    def save(self):
        next(b for b in self.app.form_submit_button if b.label == "Save feedback").click().run()
        self.assertFalse(self.app.exception)

    def html(self):
        return "\n".join(block.value for block in self.app.html)

    def test_optional_feedback_has_one_question_and_saves_only_on_request(self):
        self.assertFalse(self.store.path.exists())
        self.assertNotIn("Evaluate this briefing", self.html())
        labels = [panel.label for panel in self.app.expander]
        self.assertNotIn("Rate this briefing", labels)
        self.assertFalse(any("LLM as judge" in label or "Agent evals" in label for label in labels))
        self.assertNotIn(briefing_id(self.brief)[:12], str(self.app.caption))
        decision = self.field("decision")
        self.assertEqual(decision.label, "Did this help you decide what to do next?")
        self.assertEqual(decision.options, ["Yes", "Partly", "No"])
        self.assertIsNone(decision.value)
        self.assertNotIn("Save feedback", [button.label for button in self.app.form_submit_button])
        self.assertTrue(any("full original briefing" in caption.value for caption in self.app.caption))
        self.assertTrue(any("stays on the computer running MarketLens" in c.value for c in self.app.caption))
        self.choose("Yes")
        self.assertFalse(self.store.path.exists())
        self.assertIsNone(self.field("usefulness").value)
        self.save()
        self.assertTrue(self.app.success)
        self.assertEqual(
            [row["payload"] for row in self.store.records()],
            [{"decision": "Yes", "usefulness": None, "issues": [], "comment": ""}],
        )
        self.choose("No")
        self.assertIn("What was missing? (optional)", [panel.label for panel in self.app.expander])
        self.assertEqual(self.store.records()[0]["payload"]["decision"], "Yes")
        self.save()
        self.assertEqual(self.store.records()[0]["payload"]["decision"], "No")
        self.http.assert_not_called()
        self.settings.assert_not_called()

    def test_feedback_checks_privacy_and_updates_only_this_session_and_report(self):
        self.choose("Partly")
        self.assertIn("What was missing? (optional)", [panel.label for panel in self.app.expander])
        self.field("usefulness").set_value(2)
        self.field("issues").select("Pricing error")
        self.field("comment").set_value("private@example.test")
        self.save()
        self.assertTrue(self.app.warning)
        self.assertFalse(self.store.path.exists())
        self.field("comment").set_value("Show monthly billing.")
        self.save()
        self.assertTrue(self.app.success)
        self.field("usefulness").set_value(3)
        self.save()
        self.choose("Yes")
        self.save()
        self.assertEqual(
            [r["payload"] for r in self.store.records()],
            [
                {
                    "usefulness": 3,
                    "decision": "Yes",
                    "issues": ["Pricing error"],
                    "comment": "Show monthly billing.",
                }
            ],
        )
        self.view_snapshot()
        self.assertIsNone(self.field("decision").value)
        self.choose("No")
        self.assertIsNone(self.field("usefulness").value)
        self.assertEqual(self.field("comment").value, "")
        self.click("View offline sample")
        self.assertEqual(self.field("decision").value, "Yes")
        self.assertEqual(self.field("usefulness").value, 3)
        self.assertEqual(self.field("comment").value, "Show monthly billing.")
        self.app = AppTest.from_file(str(APP), default_timeout=15).run()
        self.assertIsNone(self.field("decision").value)
        self.choose("Yes")
        self.assertIsNone(self.field("usefulness").value)
        self.assertEqual(self.field("comment").value, "")
        self.http.assert_not_called()
        self.settings.assert_not_called()

    def test_storage_failure_reports_an_error_without_success(self):
        self.choose("Yes")
        with patch.object(EvalStore, "save_feedback", side_effect=StoreError()):
            self.save()
        self.assertTrue(self.app.error)
        self.assertFalse(self.app.success)
        self.assertFalse(self.store.path.exists())
        self.save()
        self.assertTrue(self.app.success)
        self.assertEqual(len(self.store.records()), 1)

    def test_explicit_judgment_and_feedback_are_separate_from_research_and_downloads(self):
        original = self.brief.model_dump_json()
        markdown = render_markdown(self.brief)
        self.choose("Yes")
        self.field("usefulness").set_value(4)
        self.field("comment").set_value("Never send this comment.")
        self.save()
        self.open_judge()
        self.http.assert_not_called()
        self.assertTrue(any("separate from the research budget" in c.value for c in self.app.caption))
        self.click("Run LLM judge")
        self.http.assert_called_once()
        req = self.http.call_args.args[0]
        self.assertEqual(str(req.url), ROUTER.endpoint)
        self.assertNotIn(b"Never send this comment", req.content)
        result = self.store.get_judge(self.brief, ROUTER, RUBRIC_VERSION)
        assert result is not None
        self.assertEqual(result["overall_pct"], 80)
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
        self.open_judge()
        self.assertIn("80% weighted score", self.html())
        self.assertNotIn("Run LLM judge", [b.label for b in self.app.button])
        self.app.selectbox[-1].select("OpenAI · " + ModelRoute().model).run()
        self.assertIn("Run LLM judge", [b.label for b in self.app.button])
        self.assertNotIn("80% weighted score", self.html())
        self.http.assert_called_once()

    def test_missing_excerpts_disable_the_judge_but_allow_feedback(self):
        self.view_snapshot()
        self.choose("Partly")
        self.save()
        self.assertTrue(self.app.success)
        self.open_judge()
        self.assertTrue(any("no saved source excerpts" in i.value for i in self.app.info))
        self.assertNotIn("Run LLM judge", [b.label for b in self.app.button])
        self.settings.assert_not_called()
        self.http.assert_not_called()

    def test_unused_invalid_direct_model_cannot_block_the_configured_router(self):
        with patch.dict(os.environ, {"OPENAI_MODEL": "invalid model"}):
            self.open_judge()
            self.assertEqual(self.app.selectbox[-1].value, "OpenRouter · " + DEFAULT_ROUTER)
            self.assertIn("Run LLM judge", [b.label for b in self.app.button])
        self.http.assert_not_called()

    def test_storage_failure_never_resubmits_a_paid_request(self):
        self.open_judge()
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
        self.open_judge()
        self.http.side_effect = RuntimeError("private diagnostics")
        self.click("Run LLM judge")
        self.assertTrue(self.app.error)
        self.assertNotIn("private diagnostics", str(self.app.error))
        self.app.run()
        self.http.assert_called_once()
        self.assertEqual(self.store.records(), [])

"""Exercise company changes and in-flight submissions without using a provider."""

import unittest
from concurrent.futures import Future
from pathlib import Path
from queue import SimpleQueue
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from marketlens.controls import LiveJob, Submission
from marketlens.models import Briefing, ResearchRequest
from marketlens.runtime import RunControl
from marketlens.workflow import ResearchError, load_sample

APP = Path(__file__).resolve().parents[1] / "app.py"


class ResearchDraftTests(unittest.TestCase):
    def setUp(self):
        self.live = self.enterContext(
            patch("marketlens.workflow.run_research", side_effect=ResearchError("Offline test"))
        )
        self.app = AppTest.from_file(str(APP), default_timeout=10).run()
        self.assertFalse(self.app.exception)

    def copy_scope(self):
        next(b for b in self.app.button if b.label == "Use this scope").click().run()
        self.assertFalse(self.app.exception)
        self.live.assert_not_called()

    def submit(self, label="Run live research"):
        next(b for b in self.app.button if b.label == label).click().run()
        self.assertFalse(self.app.exception)

    def amount(self, label):
        return next(field for field in self.app.number_input if field.label == label)

    def test_renaming_a_copied_sample_clears_its_filters_in_request_and_retry(self):
        self.copy_scope()
        self.app.text_input[0].set_value("Baker Hughes")
        self.submit()
        expected = ResearchRequest(company="Baker Hughes")
        self.assertEqual(self.live.call_args.args[0], expected)
        self.assertEqual([f.value for f in self.app.text_input[:5]], ["Baker Hughes", "", "", "", ""])
        self.assertIsNone(self.amount("Team size (optional)").value)
        self.assertFalse(self.app.warning)
        self.submit("Refresh")
        self.assertEqual(self.live.call_args.args[0], expected)
        self.assertEqual(self.live.call_count, 2)

    def test_edits_and_limits_survive_changing_a_copied_company(self):
        template = load_sample()
        template.request = template.request.model_copy(
            update={"news_days": 21, "complex_pricing": True, "objective": "market_entry"}
        )
        self.app.session_state.briefing = template
        self.copy_scope()
        self.app.text_input[0].set_value("NewCo")
        self.app.text_input[1].set_value("Freight")
        self.app.text_input[3].set_value("India")
        self.app.text_input[4].set_value("Route planning")
        self.amount("Team size (optional)").set_value(8)
        self.amount("Deadline in seconds").set_value(35)
        next(t for t in self.app.toggle if t.label == "Search once more for gaps").set_value(True)
        self.submit("Update news")
        request = self.live.call_args.args[0]
        self.assertEqual(
            request,
            ResearchRequest(
                company="NewCo",
                industry="Freight",
                region="India",
                capability="Route planning",
                seats=8,
                follow_up=True,
            ),
        )
        self.assertEqual(self.live.call_args.kwargs["control"].policy.deadline_seconds, 35)

    def test_same_company_retains_its_settings(self):
        self.copy_scope()
        self.app.text_input[0].set_value(" ASANA ")
        self.submit()
        self.assertEqual(
            self.live.call_args.args[0], load_sample().request.model_copy(update={"company": "ASANA"})
        )

    def test_intentional_cross_company_copy(self):
        self.copy_scope()
        self.app.text_input[0].set_value("Wrike")
        next(t for t in self.app.toggle if "Keep copied settings" in t.label).set_value(True)
        self.submit("Refresh")
        self.assertEqual(
            self.live.call_args.args[0], load_sample().request.model_copy(update={"company": "Wrike"})
        )

    def test_overlapping_submission_warns_and_keeps_the_draft_for_an_explicit_retry(self):
        original = load_sample()
        pending: Future[Briefing] = Future()
        pending.set_result(original)
        control = RunControl()
        self.addCleanup(control.close)
        self.app.session_state.live_job = LiveJob(
            Submission(original.request, "auto", False), control, pending, SimpleQueue()
        )
        self.app.text_input[0].set_value("Stripe")
        self.submit()
        self.assertIn("new search did not start", self.app.warning[0].value)
        self.assertEqual(self.app.session_state.briefing.request.company, "Asana")
        self.assertEqual(self.app.text_input[0].value, "Stripe")
        self.live.assert_not_called()
        self.submit()
        self.live.assert_called_once()
        self.assertEqual(self.live.call_args.args[0].company, "Stripe")

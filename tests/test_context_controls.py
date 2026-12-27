"""Context.dev consent, request limits and cache behavior with an offline worker."""

import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from marketlens.models import AgentUsage, Briefing, Candidate, Profile
from tests.test_controls import save_billing_settings

APP = Path(__file__).resolve().parents[1] / "app.py"
SCRAPE = "Scrape up to 2 relevant public pages"
RATE = "USD per Context.dev credit"


def offline_brief(request, *, mode, control, progress):
    return Briefing(
        request=request,
        mode=mode,
        as_of=date.today(),
        headline="Synthetic comparison",
        summary="Offline test",
        counterpoint="Check buyer fit.",
        action="Review the evidence.",
        profiles=[Profile(candidate=Candidate(name="Ridgeway", reason="Test comparison"))],
        sources=[],
        usage=AgentUsage(
            searches=0,
            search_limit=control.policy.search_limit,
            model_calls=0,
            model_limit=0,
            tool_calls=0,
            tool_limit=0,
            notes=0,
            metrics=control.metrics(set(), 0, 0),
        ),
    )


class ContextControlTests(unittest.TestCase):
    def setUp(self):
        self.live = self.enterContext(patch("marketlens.workflow.run_research", side_effect=offline_brief))
        self.settings = self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={}))
        self.app = AppTest.from_file(str(APP), default_timeout=10).run()
        self.assertFalse(self.app.exception)

    def field(self, label):
        return next(
            f for f in [*self.app.selectbox, *self.app.checkbox, *self.app.number_input] if f.label == label
        )

    def caption(self):
        return " ".join(c.value for c in self.app.caption)

    def submit(self, label="Run live research"):
        next(b for b in self.app.button if b.label == label).click().run()
        self.assertFalse(self.app.exception)
        self.assertFalse(self.app.error)
        return self.live.call_args.kwargs["control"]

    def test_configured_context_defaults_to_search_only_without_retaining_the_key(self):
        secret = "synthetic-secret-for-ui-test"
        self.settings.return_value = {"SEARCH_PROVIDER": "context", "CONTEXT_DEV_API_KEY": secret}
        self.settings.assert_not_called()
        with patch.dict("os.environ", {"SEARCH_PROVIDER": ""}):
            self.app = AppTest.from_string(
                "from marketlens.controls import research\nresearch(opened=True)"
            ).run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.field("Search provider").value, "context")
        self.assertFalse(self.field(SCRAPE).value)
        self.assertIn("Page scraping is off", self.caption())
        self.assertIn("Context.dev receives only search terms", self.caption())
        self.assertNotIn(secret, str(self.app.main))
        self.assertNotIn(secret, str(self.app.session_state))
        self.live.assert_not_called()

    def test_opt_in_and_refresh_share_one_cap_but_do_not_reuse_search_only_results(self):
        billing = save_billing_settings(self.app, {RATE: 0.015})
        for text in ("2 credits", "basic page scrape uses 1 credit", "Burst pricing can double"):
            self.assertIn(text, billing)
        self.field("Research depth").select("tavily").run()
        self.field("Search provider").select("context").run()
        self.assertEqual(self.app.slider[0].label, "Maximum Context.dev requests")
        self.app.slider[0].set_value(4).run()
        self.app.text_input[0].set_value("Northwind")
        self.field("Maximum estimated spend (USD)").set_value(1.0)
        self.assertNotIn(RATE, [f.label for f in self.app.number_input])
        self.live.assert_not_called()
        first = self.submit()
        self.assertFalse(first.policy.context_scrape)
        self.assertEqual(first.policy.search_provider, "context")
        self.assertEqual(first.policy.search_usd, Decimal("0.015"))
        self.assertEqual(first.policy.limit_usd, 1)
        self.field(SCRAPE).check().run()
        self.live.assert_called_once()
        for text in (
            "approved public result URLs",
            "up to 2 page scrapes share a limit of 4 requests",
            "0 model calls",
        ):
            self.assertIn(text, self.caption())
        second = self.submit()
        self.assertEqual(second.policy, first.policy.model_copy(update={"context_scrape": True}))
        self.submit()
        self.assertTrue(self.app.session_state.reused)
        self.assertEqual(self.live.call_count, 2)
        for action, refresh in (("Refresh", "all"), ("Update news", "news")):
            control = self.submit(action)
            self.assertEqual(control.policy, second.policy)
            self.assertEqual(control.refresh, refresh)
        self.field(SCRAPE).uncheck().run()
        self.assertEqual(self.submit().policy, first.policy)
        self.assertEqual(self.live.call_count, 5)

    def test_scraping_and_credit_rate_do_not_transfer_to_other_providers_or_copied_scope(self):
        save_billing_settings(self.app, {RATE: 0.002})
        self.field("Search provider").select("context").run()
        self.field(SCRAPE).check().run()
        next(b for b in self.app.button if b.label == "Use this scope").click().run()
        self.assertFalse(self.field(SCRAPE).value)
        self.field("Research depth").select("tavily").run()
        self.field(SCRAPE).check().run()
        self.live.assert_not_called()
        context = self.submit().policy
        self.assertTrue(context.context_scrape)
        self.assertEqual(context.search_usd, Decimal("0.002"))
        for provider, rate in (("exa", "USD per Exa search"), ("tavily", "USD per basic search")):
            self.field("Search provider").select(provider).run()
            self.assertNotIn(SCRAPE, [box.label for box in self.app.checkbox])
            self.assertNotIn(rate, [f.label for f in self.app.number_input])
            policy = self.submit().policy
            self.assertEqual(policy.search_provider, provider)
            self.assertFalse(policy.context_scrape)
            self.assertIsNone(policy.search_usd)
        self.field("Search provider").select("context").run()
        self.assertFalse(self.field(SCRAPE).value)

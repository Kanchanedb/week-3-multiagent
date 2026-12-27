"""Exercise session billing settings without reading credentials or contacting providers."""

import os
from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from marketlens.billing import missing_rates
from marketlens.models import RunPolicy
from marketlens.providers import DEFAULT_ROUTER, ROUTER_CONTEXT, ROUTER_RATES, ModelRoute

DIRECT = ModelRoute(model="test-direct")
ROUTER = ModelRoute(provider="openrouter", model=DEFAULT_ROUTER)
PANEL = """
import streamlit as st
from marketlens.billing import build_policy, missing_rates, render_billing
from marketlens.providers import ModelRoute

route = st.session_state.get("route", ModelRoute(model="test-direct"))
provider = st.session_state.get("provider", "exa")
policy = build_policy(
    "openai" if route else "tavily", 8, provider, route,
    seconds=35, cap=0.5, context_scrape=provider == "context"
)
st.session_state.policy = policy
st.text(missing_rates(policy, route) or "Ready")
if st.session_state.get("developer", True):
    render_billing()
"""


class BillingTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"OPENAI_MODEL": ""}))
        self.config = self.enterContext(
            patch("marketlens.workflow.dotenv_values", return_value={"OPENAI_MODEL": DIRECT.model})
        )
        self.app = AppTest.from_string(PANEL, default_timeout=10).run()

    def open(self):
        self.app.session_state["developer"] = True
        self.app.session_state["billing_settings"] = True
        self.app.run()
        self.assertFalse(self.app.exception)

    def save(self, **fields):
        for key, value in fields.items():
            self.app.number_input(key=key).set_value(value)
        self.app.form_submit_button(key="save_billing").click().run()
        self.assertFalse(self.app.exception)

    def test_blank_or_cache_only_never_requires_a_rate(self):
        for cap in (None, Decimal(0)):
            self.assertEqual(missing_rates(RunPolicy(limit_usd=cap), DIRECT), "")
        for provider, field in (
            ("context", "USD per Context.dev credit"),
            ("tavily", "USD per basic search"),
            ("exa", "USD per Exa search"),
        ):
            policy = RunPolicy(search_provider=provider, limit_usd=Decimal(1))
            warning = missing_rates(policy, DIRECT)
            self.assertIn("Developer workspace → Billing settings", warning)
            self.assertIn(field, warning)
            self.assertIn("Input rate", warning)
            self.assertIn("Output rate", warning)
            self.assertIn("Model context window", warning)
            self.assertNotIn("OpenAI", missing_rates(policy, None))

    def test_lazy_settings_never_put_secrets_in_the_session(self):
        self.config.assert_not_called()
        self.assertFalse(self.app.number_input)
        secret = "local-test-key-never-echo"
        self.config.return_value["OPENAI_API_KEY"] = secret
        self.open()
        self.config.assert_called_once()
        self.assertNotIn(secret, str(self.app.main))
        self.assertNotIn(secret, str(self.app.session_state))
        self.app.number_input(key="search_rate_exa").set_value(0.01)
        self.app.session_state["developer"] = False
        self.app.run()
        self.assertIsNone(self.app.session_state.policy.search_usd)

    def test_save_updates_preflight_on_same_rerun_and_survives_hiding_panel(self):
        self.open()
        self.save(
            search_rate_exa=0.010001,
            search_rate_tavily=0.008,
            search_rate_context=0.002,
            **{
                "billing_test-direct_input_per_million": 0.75,
                "billing_test-direct_output_per_million": 1.2,
                "billing_test-direct_context_tokens": 10000,
            },
        )
        expected = RunPolicy(
            deadline_seconds=35,
            limit_usd=Decimal("0.5"),
            search_limit=8,
            search_provider="exa",
            search_usd=Decimal("0.010001"),
            input_per_million=Decimal("0.75"),
            output_per_million=Decimal("1.2"),
            context_tokens=10000,
        ).for_model(DIRECT)
        self.assertEqual(self.app.session_state.policy.model_dump_json(), expected.model_dump_json())
        self.assertEqual(self.app.text[0].value, "Ready")
        self.app.session_state["developer"] = False
        self.app.run()
        self.assertEqual(self.app.session_state.policy, expected)
        self.assertFalse(self.app.number_input)
        self.app.session_state["route"] = None
        for provider, cost in (("tavily", "0.008"), ("context", "0.002")):
            self.app.session_state["provider"] = provider
            self.app.run()
            policy = self.app.session_state.policy
            self.assertEqual(policy.search_usd, Decimal(cost))
            self.assertEqual(policy.context_scrape, provider == "context")
            self.assertIsNone(policy.input_per_million)
            self.assertIsNone(policy.model_route)
            self.assertEqual(self.app.text[0].value, "Ready")
        self.open()
        self.assertEqual(self.app.number_input(key="search_rate_exa").value, 0.010001)
        self.save(search_rate_context=None)
        self.assertIn("USD per Context.dev credit", self.app.text[0].value)
        fresh = AppTest.from_string(PANEL, default_timeout=10).run()
        self.assertIsNone(fresh.session_state.policy.search_usd)
        self.assertIsNone(fresh.session_state.policy.context_tokens)

    def test_rates_are_tied_to_direct_model_and_never_override_router(self):
        self.open()
        self.save(search_rate_exa=0.01, **{"billing_test-direct_input_per_million": 3.0})
        self.assertIn("Output rate", self.app.text[0].value)
        self.assertNotIn("Input rate", self.app.text[0].value)
        self.app.session_state["route"] = ModelRoute(model="second-model")
        self.config.return_value["OPENAI_MODEL"] = "second-model"
        self.app.run()
        self.assertIsNone(self.app.session_state.policy.input_per_million)
        self.assertIsNone(self.app.number_input(key="billing_second-model_input_per_million").value)
        self.app.session_state["route"] = ROUTER
        self.app.run()
        self.assertEqual(self.app.text[0].value, "Ready")
        policy = self.app.session_state.policy
        self.assertEqual(policy.input_per_million, ROUTER_RATES[DEFAULT_ROUTER].prompt)
        self.assertEqual(policy.output_per_million, ROUTER_RATES[DEFAULT_ROUTER].completion)
        self.assertEqual(policy.context_tokens, ROUTER_CONTEXT)
        captions = " ".join(c.value for c in self.app.caption)
        for reservation in ("0.421920", "0.422560", "0.105480", "0.105640"):
            self.assertIn(reservation, captions)
        self.app.session_state["route"] = DIRECT
        self.app.run()
        self.assertEqual(self.app.session_state.policy.input_per_million, Decimal(3))

    def test_invalid_direct_config_leaves_search_rates_editable(self):
        self.config.return_value["OPENAI_MODEL"] = "bad model"
        self.open()
        self.assertIn("OPENAI_MODEL", self.app.warning[0].value)
        self.assertEqual(len(self.app.number_input), 3)
        self.save(search_rate_exa=0.02)
        self.assertEqual(self.app.session_state.policy.search_usd, Decimal("0.02"))

    def test_invalid_price_does_not_replace_any_saved_rate(self):
        self.open()
        self.save(search_rate_exa=0.01)
        self.save(search_rate_exa=0.1, search_rate_tavily=0.0123456)
        self.assertIn("six decimal places", self.app.error[0].value)
        self.assertEqual(self.app.session_state.policy.search_usd, Decimal("0.01"))

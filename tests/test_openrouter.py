"""Real LangGraph, LangChain and Deep Agents requests against simulated transports."""

import io
import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import httpx
from streamlit.testing.v1 import AppTest

import check_connections as checks
from marketlens.models import Briefing, ResearchRequest, RunPolicy
from marketlens.providers import DEFAULT_ROUTER, ROUTER, configured
from marketlens.report import render_markdown
from marketlens.runtime import InterruptedRun, RunControl
from marketlens.workflow import ResearchError, run_research

KEY = "offline-router-test"
CONFIG = {
    "LLM_PROVIDER": "openrouter",
    "OPENROUTER_API_KEY": KEY,
    "TAVILY_API_KEY": "offline-search",
    "OPENAI_API_KEY": "wrong-account",
    "OPENAI_BASE_URL": "https://example.invalid",
    "OPENAI_MODEL": "direct-model",
}
REQUEST = ResearchRequest(objective="strategy", detailed_recommendations=True)
NANO = "openai/gpt-4.1-nano"


def search(query, topic, **kwargs):
    if "alternatives to" in query or "vs competitors" in query:
        first = "alternatives to" in query
        return {
            "results": [
                {
                    "url": "https://compare.test/tools" if first else "https://review.test/tools",
                    "title": "Asana vs Trello",
                    "content": "Trello supports project tracking for small teams in the US."
                    if first
                    else "Trello offers project management to small teams in the United States.",
                }
            ]
        }
    name = query.split('"')[1]
    origin = f"https://{name.lower()}.com/"
    page = {
        "url": origin + "features",
        "title": name + " product",
        "content": f"{name} supports Kanban boards for project tracking.\n{name} is built for small teams.",
    }
    if topic == "news":
        page.update(
            url=origin + "news",
            title=name + " launches planning boards",
            published_date=date.today().isoformat(),
        )
    elif "pricing" in query:
        page.update(
            url=origin + "pricing",
            title=name + " plans",
            content="Core USD 12 per user per month billed annually.",
        )
    return {"results": [page]}


class RouterTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.config = CONFIG.copy()
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value=self.config))
        self.enterContext(patch.object(checks, "dotenv_values", return_value=self.config))
        self.search = self.enterContext(patch("marketlens.search.TavilyClient.search", side_effect=search))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("offline")))
        self.http = self.enterContext(
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=self.reply)
        )
        self.calls = []
        self.script = []
        self.status = 200

    def reply(self, request):
        body = json.loads(request.content)
        self.calls.append((request, body))
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": KEY}})
        if "tools" in body:
            if not self.script:
                return httpx.Response(402, json={"error": {"message": KEY}})
            name, args = self.script.pop(0)
            message = {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "type": "function",
                        "id": f"c{len(self.calls)}",
                        "function": {"name": name, "arguments": json.dumps(args)},
                    }
                ],
            }
        else:
            if body["response_format"]["json_schema"]["name"] == "DiscoveryPlan":
                result = {"proposals": [], "topics": []}
            elif body["response_format"]["json_schema"]["name"] == "Selections":
                result = {"features": [], "pricing": None, "positioning": None, "news": []}
            else:
                scope = json.loads(body["messages"][-1]["content"])
                result = {
                    "lead": "Trello",
                    "news_id": None,
                    "baseline_feature_id": scope["unranked_target"]["features"][0]["source_ids"][0],
                    "rival_feature_id": scope["rivals"][0]["features"][0]["source_ids"][0],
                }
            message = {"role": "assistant", "content": json.dumps(result)}
        return httpx.Response(
            200,
            json={
                "object": "chat.completion",
                "created": 1,
                "id": "chatcmpl-test",
                "model": body["model"],
                "choices": [
                    {
                        "index": 0,
                        "message": message,
                        "finish_reason": "tool_calls" if "tools" in body else "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 500,
                    "completion_tokens": 250,
                    "total_tokens": 750,
                    "cost": 0.00055,
                },
            },
        )

    def execute(self, mode="auto", cap="2"):
        return run_research(
            REQUEST, mode=mode, control=RunControl(RunPolicy(limit_usd=cap, search_usd="0.01"))
        )

    def verify_requests(self, model, bound):
        for request, body in self.calls:
            self.assertEqual(str(request.url), ROUTER + "/chat/completions")
            self.assertEqual(request.headers["authorization"], "Bearer " + KEY)
            self.assertEqual(body["model"], model)
            self.assertEqual(body["max_completion_tokens"], bound)
            self.assertTrue(body["provider"]["require_parameters"])
            self.assertFalse(body["provider"]["allow_fallbacks"])
            self.assertEqual(body["provider"]["max_price"]["request"], 0)
            self.assertNotIn(KEY, str(body))
            self.assertNotIn("wrong-account", str(request.headers.raw))

    def test_auto_and_manual_standard_real_json_schema_and_billing(self):
        for mode, calls in (("auto", 1), ("openai", 3)):
            with self.subTest(mode=mode):
                self.calls.clear()
                b = self.execute(mode)
                self.assertFalse(b.usage.partial, b.warnings)
                self.assertEqual(len(self.calls), calls)
                self.verify_requests(DEFAULT_ROUTER, 1200)
                self.assertTrue(
                    all(data["response_format"]["json_schema"]["strict"] for _, data in self.calls)
                )
                self.assertIn("OpenRouter selected", b.methodology)
                m = b.usage.metrics
                self.assertEqual(
                    (m.input_tokens, m.output_tokens, m.reported_calls), (500 * calls, 250 * calls, calls)
                )
                self.assertEqual(m.router_cost_usd, Decimal("0.00055") * calls)
                self.assertEqual(m.estimated_usd, Decimal("0.08") + Decimal("0.0006") * calls)
                self.assertEqual(m.held_usd, 0)
                self.assertIn("OpenRouter model calls", render_markdown(b))
                self.assertIn("OpenRouter reported cost", render_markdown(b))
                self.assertNotIn(KEY, b.model_dump_json())
                self.assertEqual(b, Briefing.model_validate_json(b.model_dump_json()))

    def test_nano_route_and_local_reservation(self):
        self.config["OPENROUTER_MODEL"] = NANO
        result = self.execute(cap="0.20")
        self.assertEqual(result.usage.model_calls, 1)
        self.verify_requests(NANO, 1200)
        self.assertEqual(self.calls[0][1]["provider"]["max_price"]["prompt"], 0.1)
        self.assertEqual(result.usage.metrics.estimated_usd, Decimal("0.08055"))

    def test_insufficient_budget_and_missing_key_retain_scan(self):
        b = self.execute(cap="0.10")
        self.assertIn("spending limit", b.usage.metrics.stopped)
        self.assertTrue(b.baseline.pricing)
        self.config.pop("OPENROUTER_API_KEY")
        b = self.execute()
        self.assertEqual(b.mode, "tavily")
        self.assertIn("OPENROUTER_API_KEY", " ".join(b.routing.reasons))
        self.http.assert_not_called()

    def test_no_paid_retry_on_router_errors(self):
        for status in (401, 402, 429):
            self.status = status
            self.calls.clear()
            b = self.execute()
            self.assertEqual(len(self.calls), 1)
            self.assertTrue(b.usage.partial)
            self.assertIn("OpenRouter", " ".join(b.warnings))
            self.assertNotIn(KEY, b.model_dump_json())
            self.assertEqual(b.mode, "tavily")
            self.assertEqual(b.usage.metrics.held_usd, Decimal("0.42192"))
            self.assertIsNone(b.usage.metrics.router_cost_usd)
            self.assertTrue(b.baseline.pricing)

    def test_real_delegation_and_partial_recovery(self):
        self.script = [
            ("task", {"subagent_type": "competitor-discovery", "description": "Compare alternatives."}),
            ("search_discovery", {"query": "buyer comparisons"}),
        ]
        self.search.side_effect = None
        self.search.return_value = search("alternatives to Asana", "general")
        result = self.execute("deepagents")
        self.assertEqual(result.usage.delegations, {"competitor-discovery": 1})
        self.assertEqual((result.usage.model_calls, result.usage.searches), (3, 1))
        self.assertEqual(result.usage.metrics.reported_calls, 2)
        self.assertIsNone(result.usage.metrics.router_cost_usd)
        self.assertEqual(result.profiles[0].candidate.name, "Trello")
        self.assertTrue(result.usage.partial)
        self.assertIn("OpenRouter", " ".join(result.warnings))
        self.verify_requests(DEFAULT_ROUTER, 1600)
        self.assertEqual({x["function"]["name"] for x in self.calls[0][1]["tools"]}, {"task", "write_todos"})

    def test_academy_form_delegates_empty_discovery_with_one_shared_budget(self):
        def lookup(query, **kwargs):
            if "product features" in query:
                return {
                    "results": [
                        {
                            "url": "https://example.org/training",
                            "title": "The Gen Academy",
                            "content": "The Gen Academy delivers tailored AI training and workshops for teams at every level of technical expertise.",
                        }
                    ]
                }
            return {"results": []}

        self.search.side_effect = lookup
        self.script = [
            ("task", {"subagent_type": "competitor-discovery", "description": "Check the initial gap."}),
            ("search_discovery", {"query": "agentic training courses"}),
            ("search_discovery", {"query": "provider comparison"}),
        ]
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=15)
        app.session_state.model_defaults = (configured(self.config), None)
        app.run()
        self.assertFalse(app.exception)
        app.button(key="switch_workspace").click().run()
        self.assertFalse(app.exception)

        def choice(label):
            return next(s for s in app.selectbox if s.label == label)

        choice("Maximum allowed depth").select("deepagents").run()
        self.assertEqual(choice("Research depth").value, "auto")
        self.assertEqual(choice("AI provider").value, "openrouter")
        self.assertEqual(choice("AI model").value, DEFAULT_ROUTER)
        self.assertEqual(choice("Search provider").value, "tavily")
        self.assertEqual(app.slider[0].value, 25)
        app.text_input[0].set_value("The Gen Academy")
        app.text_input[1].set_value("AI or Agentic trainings")
        next(b for b in app.button if b.label == "Run live research").click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        report = app.session_state.briefing
        self.assertEqual(
            report.request,
            ResearchRequest(
                company="The Gen Academy", industry="AI or Agentic trainings", max_depth="deepagents"
            ),
        )
        self.assertEqual(
            (report.routing.requested, report.routing.ceiling, report.mode),
            ("auto", "deepagents", "deepagents"),
        )
        self.assertIn("Auto chose Deep Research", app.status[0].label)
        self.assertIn("No competitors verified after two discovery passes", app.status[0].label)
        self.assertTrue(any(report.routing.reasons[0] in t.value for t in app.text))
        self.assertTrue(any("escalating to Deep Research" in t.value for t in app.text))
        self.assertFalse(report.profiles)
        self.assertTrue(report.usage.partial)
        self.assertEqual(report.usage.delegations, {"competitor-discovery": 1})
        self.assertEqual(
            (self.http.call_count, report.usage.model_calls, report.usage.metrics.reported_calls), (4, 4, 4)
        )
        self.assertEqual((self.search.call_count, report.usage.searches), (10, 10))
        self.assertEqual(report.usage.tool_calls, 3)
        self.assertEqual(self.script, [])
        self.assertNotIn("recent_live", app.session_state)
        self.assertIn("Executed Deep Research", " ".join(h.value for h in app.html))

    def test_invalid_route_never_silently_switches_providers(self):
        for change in ({"LLM_PROVIDER": "openrotuer"}, {"OPENROUTER_MODEL": "bad-model"}):
            with patch.dict(self.config, change), self.assertRaisesRegex(ResearchError, "LLM_PROVIDER"):
                self.execute()
        self.search.assert_not_called()
        self.execute("tavily")
        self.http.assert_not_called()

    def test_concurrent_reservations_and_missing_receipts(self):
        route = configured(self.config)
        meter = RunControl(RunPolicy(limit_usd="0.5").for_model(route))
        self.addCleanup(meter.close)

        def attempt(_):
            req = httpx.Request(
                "POST",
                route.endpoint,
                json={"model": route.model, "max_completion_tokens": 1200, **route.parameters()},
            )
            try:
                meter.request(req, output_limit=1200)
            except InterruptedRun:
                return 0
            meter.response(
                httpx.Response(200, request=req, json={"usage": {"input_tokens": 50, "output_tokens": 40}})
            )
            return 1

        with ThreadPoolExecutor(max_workers=6) as workers:
            self.assertEqual(sum(workers.map(attempt, range(10))), 1)
        m = meter.metrics(set(), 0, 1)
        self.assertEqual(m.held_usd, Decimal("0.42192"))
        self.assertIsNone(m.estimated_usd)

    def test_local_configuration_and_auth_only_are_distinct(self):
        with redirect_stdout(io.StringIO()) as log:
            self.assertEqual(checks.main(["config"]), 0)
            self.http.assert_not_called()
            self.http.side_effect = None
            self.http.return_value = httpx.Response(200, json={"data": {"label": KEY}})
            self.assertEqual(checks.main(["openrouter-auth"]), 0)
        req = self.http.call_args.args[0]
        self.assertEqual((req.method, str(req.url)), ("GET", ROUTER + "/key"))
        self.assertNotIn(KEY, log.getvalue())
        self.search.assert_not_called()

    def test_ui_selection_is_pinned_and_model_changes_prevent_report_reuse(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=15)
        app.session_state.model_defaults = (configured(self.config), None)
        app.run()
        self.assertFalse(app.exception)

        def select(label):
            return next(s for s in app.selectbox if s.label == label)

        def submit():
            next(b for b in app.button if b.label == "Run live research").click().run()
            self.assertFalse(app.exception)
            self.assertFalse(app.error)

        self.assertEqual(select("AI provider").value, "openrouter")
        self.assertEqual(select("AI model").value, DEFAULT_ROUTER)
        self.assertTrue(any("OpenRouter and its upstream" in s.value for s in app.caption))
        select("Research depth").select("openai").run()
        self.http.assert_not_called()
        scope = ("Asana", "project management software", "small teams", "United States")
        for field_input, value in zip(app.text_input, scope, strict=False):
            field_input.set_value(value)
        submit()
        count = len(self.calls)
        self.assertGreater(count, 0)
        submit()
        self.assertEqual(len(self.calls), count)
        select("AI model").select(NANO).run()
        submit()
        self.assertGreater(len(self.calls), count)
        self.assertEqual(self.calls[-1][1]["model"], NANO)
        self.assertNotIn(KEY, str(app.main))

    def test_uncapped_request_is_still_rate_limited_by_router_parameters(self):
        route = configured(self.config)
        control = RunControl(RunPolicy().for_model(route))
        self.addCleanup(control.close)
        for change in (
            {"provider": {}},
            {"max_completion_tokens": 999999},
            {"model": "unknown"},
            {"stream": True},
            {"n": 2},
            {"max_tokens": 9000},
        ):
            data = {"model": route.model, "max_completion_tokens": 1200, **route.parameters(), **change}
            with self.assertRaises(InterruptedRun):
                control.request(httpx.Request("POST", route.endpoint, json=data), output_limit=1200)
        self.assertEqual(control.http_calls, 0)

    def test_reported_cost_exceeding_reservation_stops_future_calls(self):
        route = configured(self.config)
        control = RunControl(RunPolicy(limit_usd="1").for_model(route))
        self.addCleanup(control.close)
        req = httpx.Request(
            "POST",
            route.endpoint,
            json={"model": route.model, "max_completion_tokens": 1200, **route.parameters()},
        )
        control.request(req, output_limit=1200)
        reply = httpx.Response(
            200, request=req, json={"usage": {"prompt_tokens": 50, "completion_tokens": 20, "cost": 0.50}}
        )
        control.response(reply)
        control.response(reply)
        self.assertEqual(control.metrics(set(), 0, 1).router_cost_usd, Decimal("0.50"))
        with self.assertRaisesRegex(InterruptedRun, "reserved amount"):
            control.request(req, output_limit=1200)

    def test_simulated_connection_check_uses_chosen_account_only(self):
        self.http.side_effect = None
        self.http.return_value = httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]})
        with redirect_stdout(io.StringIO()) as log:
            self.assertEqual(checks.main(["openrouter"]), 0)
        req = self.http.call_args.args[0]
        self.assertEqual(str(req.url), ROUTER + "/chat/completions")
        self.assertEqual(json.loads(req.content)["max_completion_tokens"], 32)
        self.assertNotIn(KEY, log.getvalue())
        self.search.assert_not_called()

    def test_provider_override_does_not_reuse_router_profile_or_credentials(self):
        self.config["LLM_PROVIDER"] = "openai"
        route = configured(self.config, "openrouter")
        with patch.dict(
            os.environ, {"OPENAI_ORG_ID": "private-organization", "OPENAI_PROJECT_ID": "private-project"}
        ):
            result = run_research(REQUEST, control=RunControl(RunPolicy(model_route=route)))
        self.assertEqual(result.usage.metrics.policy.model_route, route)
        self.verify_requests(DEFAULT_ROUTER, 1200)
        self.assertEqual(len(self.calls), 1)
        for request, _ in self.calls:
            self.assertNotIn("openai-organization", request.headers)
            self.assertNotIn("openai-project", request.headers)

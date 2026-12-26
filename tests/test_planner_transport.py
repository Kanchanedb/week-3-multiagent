"""Exercise discovery and synthesis in one graph with synthetic provider replies."""

import json
import os
from unittest import TestCase
from unittest.mock import patch

import httpx

from marketlens.models import ResearchRequest, RunPolicy
from marketlens.runtime import RunControl
from marketlens.workflow import run_research
from tests.test_openrouter import CONFIG, search
from tests.test_runtime import RATES


def lookup(query, topic, **kwargs):
    # One comparison in a narrow category warrants a planner pass. Missing prices
    # create an actionable gap for Deep Research when follow-up is enabled.
    if "alternatives to" in query or "vs competitors" in query or "alternative comparison" in query:
        return {
            "results": [
                {
                    "url": "https://review.test/kanban",
                    "title": "Asana vs Trello",
                    "content": "Trello offers Kanban boards for small teams in the United States.",
                }
            ]
        }
    if "pricing" in query or "billing FAQ" in query:
        return {"results": []}
    return search(query, topic, **kwargs)


def output_schema(body):
    return body["text"]["format"] if "input" in body else body["response_format"]["json_schema"]


def response(body, result):
    """Wrap the same structured answer in each provider's protocol."""
    content = json.dumps(result)
    if "input" in body:
        payload = {
            "id": "resp_test",
            "object": "response",
            "created_at": 1,
            "status": "completed",
            "model": body["model"],
            "error": None,
            "usage": {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150},
            "output": [
                {
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "output_text", "annotations": [], "text": content}],
                }
            ],
        }
    else:
        payload = {
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "created": 1,
            "model": body["model"],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150, "cost": 0.00012},
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "content": content,
                    },
                }
            ],
        }
    return httpx.Response(200, json=payload)


class PlannerTransportTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.config = CONFIG | {"OPENAI_MODEL": "gpt-5.4-mini"}
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value=self.config))
        self.enterContext(patch("marketlens.search.TavilyClient.search", side_effect=lookup))
        self.enterContext(patch("requests.Session.send", side_effect=AssertionError("Offline only")))
        self.http = self.enterContext(
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=self.reply)
        )
        self.reject = False

    def reply(self, request):
        if self.reject:
            return httpx.Response(429, json={"error": {"message": "private planner diagnostic"}})
        body = json.loads(request.content)
        schema = output_schema(body)
        messages = body["input"] if "input" in body else body["messages"]
        context = json.loads(messages[-1]["content"])
        if schema["name"] == "DiscoveryPlan":
            result = {
                "proposals": [
                    {
                        "name": "Trello",
                        "source_ids": [context["pages"][0]["id"]],
                        "task_terms": ["Kanban boards"],
                        "relationship": "direct",
                    }
                ],
                "topics": ["visual task management"],
            }
        elif schema["name"] == "Selections":
            result = {"pricing": None, "features": [], "news": [], "positioning": None}
        else:
            result = {
                "lead": "Trello",
                "news_id": None,
                "baseline_feature_id": context["unranked_target"]["features"][0]["source_ids"][0],
                "rival_feature_id": context["rivals"][0]["features"][0]["source_ids"][0],
            }
        return response(body, result)

    def execute(self, provider, mode, **options):
        self.config["LLM_PROVIDER"] = provider
        self.http.reset_mock()
        request = ResearchRequest(
            industry="kanban", objective="strategy", detailed_recommendations=True, **options
        )
        control = RunControl(RunPolicy(limit_usd="2", **RATES))
        return run_research(request, mode=mode, control=control)

    def test_auto_and_manual_standard_share_planner_and_synthesis_meter(self):
        for provider in ("openai", "openrouter"):
            for mode, count in (("auto", 2), ("openai", 4)):
                with self.subTest(provider=provider, mode=mode):
                    report = self.execute(provider, mode)
                    self.assertEqual(report.mode, "openai")
                    self.assertFalse(report.usage.partial, report.warnings)
                    self.assertIn("grounded 1", " ".join(report.discovery_notes))
                    self.assertIn("selected decision references", report.methodology)
                    self.assertEqual(self.http.call_count, count)
                    self.assertEqual(report.usage.model_calls, count)
                    metrics = report.usage.metrics
                    self.assertEqual(metrics.reported_calls, count)
                    self.assertEqual((metrics.input_tokens, metrics.output_tokens), (100 * count, 50 * count))
                    self.assertEqual(metrics.held_usd, 0)
                    schemas = []
                    for call in self.http.call_args_list:
                        data = json.loads(call.args[0].content)
                        fmt = output_schema(data)
                        self.assertTrue(fmt["strict"])
                        schemas.append(fmt["name"])
                    self.assertEqual(schemas, ["DiscoveryPlan", *(["Selections"] * (count - 2)), "Decision"])

    def test_auto_deep_cannot_reopen_a_rate_limited_planner_account(self):
        self.reject = True
        for provider in ("openai", "openrouter"):
            with self.subTest(provider=provider):
                report = self.execute(provider, "auto", max_depth="deepagents", follow_up=True)
                self.assertEqual(report.routing.suggested, "deepagents")
                self.assertEqual(report.mode, "tavily")
                self.assertEqual(self.http.call_count, 1)
                self.assertEqual(
                    output_schema(json.loads(self.http.call_args.args[0].content))["name"], "DiscoveryPlan"
                )
                self.assertEqual(report.usage.model_calls, 1)
                self.assertTrue(report.usage.partial)
                self.assertEqual(report.usage.metrics.reported_calls, 0)
                self.assertGreater(report.usage.metrics.held_usd, 0)
                self.assertTrue(report.baseline.features)
                self.assertIn("rate limit", " ".join(report.warnings))
                self.assertNotIn("private planner diagnostic", report.model_dump_json())

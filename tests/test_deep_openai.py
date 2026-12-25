"""Offline integration checks at the Deep Agents → ChatOpenAI → HTTP boundary."""

import json
import os
import unittest
from unittest.mock import patch

import httpx

from marketlens.models import ResearchRequest, RunPolicy
from marketlens.runtime import RunControl
from marketlens.search import TavilyResearch
from marketlens.workflow import ResearchError, run_research


class DeepOpenAIIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.secret = "offline-credential-for-redaction"
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "OPENAI_API_KEY": self.secret,
                    "OPENAI_MODEL": "gpt-5.4-mini",
                },
                clear=True,
            )
        )
        # The real adapter checks the project file even when test keys are in the environment.
        # Supply an empty mapping so a local developer's credentials are never opened.
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={}))
        self.research = TavilyResearch("fake")
        self.calls = []
        self.script = []
        self.tavily = self.enterContext(patch("marketlens.search.TavilyClient.search"))
        # Keep the real SDK, request construction and pre-dispatch budget hooks.
        self.enterContext(patch.object(httpx.HTTPTransport, "handle_request", side_effect=self.reply))
        self.enterContext(
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request", side_effect=self.reply)
        )
        other_http = self.enterContext(patch("requests.Session.send", side_effect=AssertionError("Offline")))
        self.addCleanup(other_http.assert_not_called)

    def reply(self, request):
        data = json.loads(request.content)
        self.calls.append((request.method, str(request.url), data))
        if not self.script:
            return httpx.Response(
                429,
                json={
                    "error": {
                        "type": "insufficient_quota",
                        "code": "insufficient_quota",
                        "message": f"private provider diagnostic with key {self.secret}",
                    }
                },
            )
        name, arguments = self.script.pop(0)
        n = len(self.calls)
        return httpx.Response(
            200,
            json={
                "id": f"resp_{n}",
                "object": "response",
                "created_at": 1,
                "status": "completed",
                "model": data["model"],
                "usage": {"input_tokens": 110, "output_tokens": 15, "total_tokens": 125},
                "error": None,
                "output": [
                    {
                        "id": f"fc_{n}",
                        "type": "function_call",
                        "status": "completed",
                        "name": name,
                        "arguments": json.dumps(arguments),
                        "call_id": f"call_{n}",
                    }
                ],
            },
        )

    def test_quota_stops_before_search_without_retries_or_secret_leaks(self):
        with self.assertRaises(ResearchError) as raised:
            run_research(ResearchRequest(), mode="deepagents", research=self.research)
        self.assertEqual([c[:2] for c in self.calls], [("POST", "https://api.openai.com/v1/responses")])
        self.assertEqual(self.research.attempts, 0)
        self.tavily.assert_not_called()
        message = str(raised.exception)
        self.assertIn("insufficient API quota", message)
        self.assertNotIn(self.secret, message)
        self.assertNotIn("private provider diagnostic", message)

    def test_delegation_and_search_share_one_spending_limit(self):
        self.script = [
            ("task", {"subagent_type": "competitor-discovery", "description": "Compare alternatives."}),
            ("search_discovery", {"query": "buyer comparisons"}),
        ]
        self.tavily.return_value = {
            "results": [
                {
                    "url": "https://guide.test/compare",
                    "title": "Asana vs ClickUp",
                    "content": "ClickUp offers project management for small teams in the US.",
                }
            ]
        }
        control = RunControl(
            RunPolicy.model_validate(
                {
                    "limit_usd": "0.02",
                    "input_per_million": 1,
                    "output_per_million": 2,
                    "context_tokens": 10000,
                    "search_usd": "0.01",
                }
            )
        )
        result = run_research(ResearchRequest(), "deepagents", research=self.research, control=control)
        self.assertEqual(len(self.calls), 2)
        self.assertEqual((result.usage.model_calls, result.usage.searches), (2, 1))
        self.assertTrue(result.usage.partial)
        self.assertEqual(str(result.usage.metrics.estimated_usd), "0.01028")
        self.assertIn("spending limit", result.usage.metrics.stopped)
        self.assertEqual(result.profiles[0].candidate.name, "ClickUp")
        self.assertEqual(result.usage.delegations, {"competitor-discovery": 1})

    def test_quota_after_delegation_preserves_discovery_and_halts(self):
        self.script = [
            ("task", {"subagent_type": "competitor-discovery", "description": "Compare alternatives."}),
            ("search_discovery", {"query": "buyer comparisons"}),
        ]
        url = "https://review.test/asana-vs-clickup"
        self.tavily.return_value = {
            "results": [
                {
                    "title": "Asana vs ClickUp",
                    "url": url,
                    "content": "ClickUp is an Asana alternative for project management by small teams in the US.",
                }
            ]
        }
        report = run_research(ResearchRequest(), mode="deepagents", research=self.research)
        self.assertEqual(len(self.calls), 3)
        supervisor, worker, receipt = (payload for _, _, payload in self.calls)
        for method, url_sent, request in self.calls:
            self.assertEqual((method, url_sent), ("POST", "https://api.openai.com/v1/responses"))
            self.assertFalse(request["store"])
            self.assertNotIn(self.secret, json.dumps(request))
        self.assertEqual({t["name"] for t in supervisor["tools"]}, {"task", "write_todos"})
        task = next(t for t in supervisor["tools"] if t["name"] == "task")
        self.assertIn("competitor-discovery", task["description"])
        self.assertNotIn("general-purpose", task["description"])
        self.assertEqual(
            {t["name"] for t in worker["tools"]},
            {"search_discovery", "read_source", "save_note", "read_note"},
        )
        self.assertTrue(
            any(
                i.get("type") == "function_call_output" and i["call_id"] == "call_2" and url in i["output"]
                for i in receipt["input"]
            )
        )
        self.tavily.assert_called_once()
        self.assertEqual(report.usage.model_calls, 3)
        metrics = report.usage.metrics
        self.assertEqual((metrics.reported_calls, metrics.input_tokens, metrics.output_tokens), (2, 220, 30))
        self.assertIsNone(metrics.estimated_usd)
        self.assertEqual(report.usage.tool_calls, 2)
        self.assertEqual(report.usage.delegations, {"competitor-discovery": 1})
        self.assertEqual(report.usage.searches, 1)
        self.assertEqual([p.candidate.name for p in report.profiles], ["ClickUp"])
        self.assertEqual([s.url for s in report.sources], [url])
        self.assertIn("quota", " ".join(report.warnings).lower())
        self.assertNotIn(self.secret, report.model_dump_json())

"""Synthetic Exa transport cases based on the 26 December Asana run."""

import json
from datetime import date, timedelta
from unittest import TestCase
from unittest.mock import patch

import httpx

from marketlens.autonomous import DeepSession
from marketlens.models import Candidate, ResearchRequest
from marketlens.replay import ScriptedModel
from marketlens.search import ExaResearch, _terms
from marketlens.trajectory import Trajectory


class SearchPhraseRegressions(TestCase):
    def setUp(self):
        self.req = ResearchRequest(capability="Gantt charts", news_days=30)
        self.company = Candidate(name="monday.com", domain="monday.com", reason="Comparison evidence")
        self.provider = ExaResearch("synthetic-credential")
        self.addCleanup(self.provider.close)
        self.send = self.enterContext(patch.object(httpx.HTTPTransport, "handle_request"))
        self.send.return_value = httpx.Response(200, json={"results": []})

    def test_assigned_dotted_brand_is_supplied_only_by_graph(self):
        self.provider.scoped_search(self.req, self.company, "features", "Gantt views for MONDAY.com teams")
        body = json.loads(self.send.call_args.args[0].content)
        self.assertIn('"monday.com"', body["query"])
        self.assertTrue(body["query"].endswith("Gantt views for teams"))
        self.assertEqual(body["includeDomains"], ["monday.com"])
        self.provider.scoped_search(self.req, self.company, "features", "Gantt views for teams")
        self.assertEqual(self.provider.attempts, 1)

    def test_assigned_news_window_is_supplied_only_by_graph(self):
        for name, domain in (
            ("monday.com", "monday.com"),
            ("Asana", "asana.com"),
            ("ClickUp", "clickup.com"),
        ):
            company = Candidate(name=name, domain=domain, reason="Comparison evidence")
            self.provider.scoped_search(self.req, company, "news", f"{name} updates in the last 30 days")
            body = json.loads(self.send.call_args.args[0].content)
            self.assertNotIn("last 30 days", body["query"])
            self.assertIn("updates", body["query"])
            self.assertEqual(body["startPublishedDate"], f"{date.today() - timedelta(days=29)}T00:00:00Z")
            self.assertNotIn("includeDomains", body)
        self.assertEqual(self.provider.attempts, 3)

    def test_delegated_worker_has_three_scoped_tool_receipts_and_lookups(self):
        class RepeatScope(ScriptedModel):
            def next_calls(self, messages, names):
                calls = super().next_calls(messages, names)
                for name, args in calls:
                    if name.startswith("search_"):
                        args["query"] = "monday.com " + args["query"]
                        if name == "search_news":
                            args["query"] += " past 30 days"
                return calls

        page = {
            "url": "https://monday.com/pricing",
            "title": "monday.com launches a new team plan",
            "text": "monday.com supports Gantt charts for team projects.",
            "publishedDate": date.today().isoformat(),
        }
        self.send.return_value = httpx.Response(200, json={"results": [page]})
        with Trajectory() as trace:
            sources = DeepSession(self.provider, RepeatScope()).gather(self.req, self.company)
        self.assertCountEqual([s.kind for s in sources], ["pricing", "features", "news"])
        events = trace.snapshot()["events"]
        tools = {e["id"]: e for e in events if e["kind"] == "tool" and e["name"].startswith("search_")}
        lookups = [e for e in events if e["kind"] == "retrieval"]
        self.assertEqual(len(tools), 3)
        self.assertEqual(self.provider.attempts, 3)
        self.assertCountEqual(tools.keys(), [e["parent"] for e in lookups])
        for event in lookups:
            tool = tools[event["parent"]]
            self.assertEqual(event["subject"], "monday.com")
            self.assertEqual(tool["status"], "ok")
            topic = tool["details"]["args"]["query"]
            self.assertNotIn("monday.com", topic)
            self.assertNotIn("30 days", topic)
            self.assertIn(topic, event["details"]["query"])

    def test_invalid_terms_still_stop_before_any_requests(self):
        for phrase in (
            "monday.com",
            "monday.com last 30 days",
            "other.example monday.com updates",
            "monday.com.tw pricing",
            "www.monday.com features",
            "booking.com pricing",
            "site:monday.com updates",
            "monday.com news since 2024",
            "monday.com updates last 60 days",
            "monday.com updates last 30 days OR more",
            "monday.com news synthetic-credential",
            "monday.com updates\nnews",
            "monday.com " + "word " * 16,
            " ".join(["monday.com"] * 11 + ["news"]),
        ):
            with self.subTest(phrase=phrase), self.assertRaises(ValueError):
                self.provider.scoped_search(self.req, self.company, "news", phrase)
        with self.assertRaises(ValueError):
            self.provider.scoped_search(self.req, self.company, "features", "Gantt charts last 30 days")
        with self.assertRaises(ValueError):
            self.provider.scoped_search(self.req, None, "discovery", "monday.com alternatives")
        with self.assertRaises(ValueError):
            _terms("monday.com pricing", "", model=True)
        self.assertEqual(self.provider.attempts, 0)
        self.send.assert_not_called()

    def test_wrike_canonical_hint_prioritizes_only_returned_evidence(self):
        company = Candidate(name="Wrike", domain="wrike.com", reason="Comparison evidence")
        self.assertEqual(self.provider.scoped_search(self.req, company, "pricing", "annual terms"), [])
        body = json.loads(self.send.call_args.args[0].content)
        self.assertIn("wrike.com/price", body["query"])
        self.assertEqual(body["includeDomains"], ["wrike.com"])
        self.send.return_value = httpx.Response(
            200,
            json={
                "results": [
                    {"url": f"https://www.wrike.com/{path}/", "title": "Wrike", "text": "Wrike Team plans"}
                    for path in ("help/plan", "price")
                ]
            },
        )
        pages = self.provider.scoped_search(self.req, company, "pricing", "team plans")
        self.assertEqual(pages[0].url, "https://www.wrike.com/price/")

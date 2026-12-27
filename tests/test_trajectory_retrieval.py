"""Offline retrieval traces at the provider, cache, assignment and briefing boundaries."""

import json
from unittest import TestCase
from unittest.mock import patch

import httpx

from marketlens.models import ResearchRequest, RunPolicy, Source
from marketlens.replay import ScriptedModel, run_auto_demo, run_demo
from marketlens.retrieval import capture, quality
from marketlens.runtime import EvidenceCache, RunControl
from marketlens.search import ContextResearch, ExaResearch, TavilyResearch
from marketlens.trajectory import Trajectory, span
from marketlens.workflow import load_sample, run_research
from tests.test_context_research import reply as context_reply
from tests.test_exa import reply as exa_reply

KEY = "offline-credential-1234"


class RetrievalTests(TestCase):
    def adapter(self, cls, cache=None, **settings):
        provider = cls(KEY)
        control = RunControl(RunPolicy(search_provider=provider.provider, **settings), cache=cache)
        provider.bind_run(control, "Asana")
        self.addCleanup(control.close)
        self.addCleanup(provider.close)
        return provider

    def test_replay_queries_and_saved_evidence_survive_graph_rekeying(self):
        for runner, query in ((run_auto_demo, ""), (run_demo, "workflow dependencies")):
            with self.subTest(runner=runner), Trajectory() as trace:
                runner()
            snapshot = trace.snapshot()
            scores = snapshot["retrieval"]
            self.assertEqual((scores["queries"], scores["unique"], scores["used"]), (14, 14, 14))
            self.assertEqual(scores["attempted"], 0)
            self.assertEqual(scores["by_subject"]["ClickUp"]["retention_pct"], 100.0)
            worker = "company-research" if query else "research"
            self.assertEqual(scores["by_agent"][worker]["queries"], 12)
            row = next(
                q for q in scores["by_query"] if q["subject"] == "ClickUp" and q["topic"] == "features"
            )
            event = next(e for e in snapshot["events"] if e["id"] == row["event_id"])
            self.assertEqual(row["agent"], worker)
            self.assertEqual(event["details"]["query"], query)
            self.assertEqual(event["details"]["source_ids"], ["clickup-chat"])

    def test_exa_and_context_threads_preserve_subject_and_parent_including_page_reads(self):
        for cls, reply, deep in ((ExaResearch, exa_reply, False), (ContextResearch, context_reply, True)):
            adapter = cls(KEY)
            self.addCleanup(adapter.close)
            policy = RunPolicy(search_provider=adapter.provider, context_scrape=deep)
            with (
                self.subTest(provider=adapter.provider),
                patch.object(httpx.HTTPTransport, "handle_request", side_effect=reply) as http,
                Trajectory() as trace,
            ):
                brief = run_research(
                    ResearchRequest(),
                    "deepagents" if deep else "tavily",
                    research=adapter,
                    control=RunControl(policy),
                    deep_model=ScriptedModel() if deep else None,
                )
            snapshot = trace.snapshot()
            scores = snapshot["retrieval"]
            events = {e["id"]: e for e in snapshot["events"]}
            self.assertEqual(scores["attempted"], http.call_count)
            self.assertEqual(scores["queries"], brief.usage.searches)
            self.assertEqual(scores["page_reads"], 2 if deep else 0)
            self.assertEqual(set(scores["by_subject"]), {"Trello", "Asana"})
            for q in scores["by_query"]:
                event = events[q["event_id"]]
                self.assertIn(event["parent"], events)
                self.assertEqual(event["details"]["provider"], adapter.provider)
            self.assertNotIn(KEY, json.dumps(snapshot))
            self.assertNotIn("Core USD 12", json.dumps(scores))

    def test_passage_identity_duplicate_queries_and_unretained_results(self):
        first = Source(id="x", title="Asana", kind="features", url="https://asana.com/", excerpt="Example")
        richer = first.model_copy(update={"scraped": True, "excerpt": "Another passage"})
        other = first.model_copy(update={"id": "y", "title": "Another brand", "url": "https://example.org/"})
        brief = load_sample().model_copy(update={"sources": [richer.model_copy(update={"id": "c1_x"})]})
        with Trajectory() as trace:
            for pages in ([first, other], [first], [richer]):
                with span("retrieval", "features", subject="Asana") as data:
                    capture(data, "Asana", pages)
        scores = quality(trace.snapshot()["events"], brief)
        self.assertEqual((scores["returned"], scores["unique"], scores["used"]), (4, 3, 1))
        self.assertEqual(scores["subject_match_pct"], 75.0)
        self.assertEqual(scores["retention_pct"], 33.3)
        self.assertEqual([q["retention_pct"] for q in scores["by_query"]], [0, 0, 100])
        self.assertIsNone(quality(trace.snapshot()["events"], None)["retention_pct"])

    def test_tavily_cache_hits_and_screened_results_keep_provider_diagnostics_private(self):
        valid = {"url": "https://guide.test/tools", "title": "Asana", "content": "Sample source body"}
        cache = EvidenceCache()
        with (
            Trajectory() as trace,
            patch.object(
                TavilyResearch, "_search", return_value={"results": [valid, valid, {"content": KEY}]}
            ) as search,
        ):
            for _ in range(2):
                adapter = self.adapter(TavilyResearch, cache)
                pages = adapter.scoped_search(ResearchRequest(), None, "discovery", "buyer reviews")
                adapter.control.publish(pages)
        search.assert_called_once()
        events = trace.snapshot()["events"]
        self.assertEqual(events[0]["details"]["provider_rows"], 3)
        self.assertEqual(events[1]["status"], "cached")
        self.assertEqual(quality(events, None)["attempted"], 1)
        self.assertEqual(quality(events, None)["cache_hits"], 1)
        for value in (KEY, "Sample source body", valid["url"]):
            self.assertNotIn(value, json.dumps(events))

    def test_metric_failure_preserves_evidence_and_omits_unavailable_subject_score(self):
        adapter = self.adapter(TavilyResearch)
        row = {"url": "https://guide.test/tools", "title": "Asana", "content": "Sample source body"}
        with (
            Trajectory() as trace,
            patch.object(adapter, "_search", return_value={"results": [row]}) as send,
            patch("marketlens.retrieval.product_pattern", side_effect=RuntimeError(KEY)),
        ):
            pages = adapter.scoped_search(ResearchRequest(), None, "discovery", "buyer reviews")
        send.assert_called_once()
        self.assertEqual(pages[0].excerpt, row["content"])
        events = trace.snapshot()["events"]
        self.assertNotIn(KEY, json.dumps(events))
        scores = quality(events, None)
        self.assertEqual((scores["returned"], scores["capture_errors"]), (1, 1))
        self.assertIsNone(scores["subject_match_pct"])

    def test_failed_empty_and_blocked_queries_have_no_false_quality_scores(self):
        with Trajectory() as trace:
            adapter = self.adapter(TavilyResearch)
            with patch.object(adapter, "_search", side_effect=[{"results": []}, RuntimeError(KEY)]):
                req = ResearchRequest()
                self.assertEqual(adapter.scoped_search(req, None, "discovery", "annual plans"), [])
                with self.assertRaises(RuntimeError):
                    adapter.scoped_search(req, None, "discovery", "company news")
                with self.assertRaises(ValueError):
                    adapter.scoped_search(req, None, "discovery", KEY)
            capped = self.adapter(TavilyResearch, limit_usd=0)
            with patch.object(capped, "_search") as send, self.assertRaises(RuntimeError):
                capped.scoped_search(req, None, "discovery", "market leaders")
            send.assert_not_called()
        events = trace.snapshot()["events"]
        self.assertNotIn(KEY, json.dumps(events))
        scores = quality(events, None)
        self.assertEqual(
            (scores["attempted"], scores["failed"], scores["empty"], scores["blocked"]), (2, 1, 1, 1)
        )
        self.assertIsNone(scores["subject_match_pct"])
        self.assertIsNone(scores["retention_pct"])

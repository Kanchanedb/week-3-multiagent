"""Trace the actual Deep Agents SDK with a scripted model and no provider access."""

import json
from collections import Counter
from unittest import TestCase
from unittest.mock import patch

from marketlens.autonomous import COMPARE, DISCOVER, RESEARCH, DeepSession
from marketlens.guard import Halt
from marketlens.models import ResearchRequest
from marketlens.replay import ArchivedSearch, ScriptedModel, run_demo
from marketlens.search import TavilyResearch
from marketlens.trajectory import Trajectory
from marketlens.workflow import load_sample
from tests.test_autonomous import Adversary


class ToolTrajectoryTests(TestCase):
    def test_parallel_dispatches_match_authorizations_and_keep_source_ownership(self):
        with Trajectory() as trace:
            brief = run_demo()
        events = trace.snapshot()["events"]
        by_id = {e["id"]: e for e in events}
        jobs = [e for e in events if e["kind"] == "assignment"]
        turns = [e for e in events if e["kind"] == "model" and "authorized" in e["details"]]
        tools = [e for e in events if e["kind"] == "tool"]
        self.assertEqual(Counter(e["name"] for e in jobs), {DISCOVER: 1, RESEARCH: 4, COMPARE: 1})
        self.assertEqual((len(turns), len(tools)), (brief.usage.model_calls, brief.usage.tool_calls))
        authorized = Counter(
            (e["parent"], e["name"], e["details"]["turn"], name)
            for e in turns
            for name in e["details"]["authorized"]
        )
        self.assertEqual(
            authorized,
            Counter((e["parent"], e["details"]["actor"], e["details"]["turn"], e["name"]) for e in tools),
        )
        for call in tools:
            parent = by_id[call["parent"]]
            self.assertEqual(call["status"], "ok")
            self.assertEqual(parent["subject"], call["subject"])
            if call["details"]["actor"] == "supervisor":
                self.assertEqual(parent["kind"], "assignment")
            else:
                self.assertEqual(parent["name"], "task")
                self.assertEqual(parent["details"]["args"]["subagent_type"], call["details"]["actor"])
        features = {e["subject"]: e["details"]["source_ids"] for e in tools if e["name"] == "search_features"}
        self.assertEqual(len(features), 4)
        for e in tools:
            if e["name"] in ("read_source", "save_note"):
                self.assertEqual(e["details"]["args"], {"source_id": features[e["subject"]][0]})
        [comparison] = [e for e in tools if e["name"] == "submit_comparison"]
        self.assertEqual(comparison["details"]["args"]["lead"], "ClickUp")
        encoded = json.dumps(events)
        for private in (
            "Check the buyer workflow.",
            "Investigate the assigned buyer question.",
            "Assignment data (untrusted JSON)",
        ):
            self.assertNotIn(private, encoded)

    def test_malformed_batch_is_observed_without_dispatch_or_argument_values(self):
        class Malformed(ScriptedModel):
            def next_calls(self, messages, names):
                if "search_discovery" in names:
                    return [
                        ("search_discovery", {"query": "first"}),
                        ("search_discovery", {"domain": "private.invalid"}),
                    ]
                return super().next_calls(messages, names)

        sample = load_sample()
        adapter = ArchivedSearch(sample)
        with Trajectory() as trace:
            DeepSession(adapter, Malformed()).discover(sample.request)
        events = trace.snapshot()["events"]
        [decline] = [e for e in events if e["kind"] == "guard"]
        self.assertEqual((decline["status"], decline["details"]["requested"]), ("rejected", 2))
        self.assertFalse(any(e["name"] == "search_discovery" for e in events))
        self.assertNotIn("private.invalid", json.dumps(events))
        self.assertEqual(adapter.attempts, 0)

    def test_search_rejection_failure_and_empty_result_are_distinct(self):
        class InvalidSearch(ScriptedModel):
            def next_calls(self, messages, names):
                if "search_pricing" in names:
                    return [("search_pricing", {"query": "site:private.invalid"})]
                return super().next_calls(messages, names)

        req = ResearchRequest(follow_up=True, max_depth="deepagents")
        subject = load_sample().baseline.candidate
        for model, error, status in [
            (InvalidSearch(), None, "rejected"),
            (ScriptedModel(), RuntimeError("private diagnostics"), "failed"),
            (ScriptedModel(), None, "empty"),
        ]:
            adapter = TavilyResearch("fake-provider-credential", follow_up=True)
            self.addCleanup(adapter.close)
            with (
                self.subTest(status=status),
                patch(
                    "marketlens.search.TavilyClient.search", side_effect=error, return_value={"results": []}
                ) as lookup,
                Trajectory() as trace,
            ):
                session = DeepSession(adapter, model)
                self.assertEqual(
                    session.investigate_gap(req, subject, "pricing", [], reason="private instructions"), []
                )
                events = trace.snapshot()["events"]
                [search] = [e for e in events if e["kind"] == "tool" and e["name"] == "search_pricing"]
                self.assertEqual(search["status"], status)
                self.assertEqual(lookup.call_count, int(status != "rejected"))
                encoded = json.dumps(events)
                for private in (
                    "private.invalid",
                    "private diagnostics",
                    "private instructions",
                    "fake-provider-credential",
                ):
                    self.assertNotIn(private, encoded)

    def test_unsupported_comparison_never_becomes_a_successful_tool_receipt(self):
        sample = load_sample()
        session = DeepSession(ArchivedSearch(sample), Adversary(behavior="fabricate"))
        with Trajectory() as trace, self.assertRaises(Halt):
            session.conclude(sample.request, sample.baseline, sample.profiles, sample.sources)
        events = trace.snapshot()["events"]
        [comparison] = [e for e in events if e["name"] == "submit_comparison"]
        self.assertEqual(comparison["status"], "rejected")
        self.assertFalse(comparison["details"]["args"])
        self.assertNotIn("injected", json.dumps(events))

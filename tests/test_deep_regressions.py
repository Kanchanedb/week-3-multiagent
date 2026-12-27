"""Run the Asana incident controls through the installed Deep Agents SDK offline."""

import json
from unittest import TestCase
from unittest.mock import patch

from langchain_core.messages import HumanMessage, ToolMessage

from marketlens.autonomous import DeepSession
from marketlens.comparison import Decision, validate_decision
from marketlens.replay import ArchivedSearch, ScriptedModel
from marketlens.search import ExaResearch
from marketlens.trajectory import Trajectory
from marketlens.trajectory_checks import evaluate
from marketlens.workflow import load_sample, run_research
from tests.test_autonomous import Adversary


class DeepRegressions(TestCase):
    def setUp(self):
        self.sample = load_sample()

    def test_repeated_invalid_search_stops_without_sending_terms_or_starving_peers(self):
        class Loop(ScriptedModel):
            def next_calls(self, messages, names):
                if "search_pricing" in names:
                    return [("search_pricing", {"query": "site:private.invalid"})]
                return super().next_calls(messages, names)

        adapter = ExaResearch("synthetic-credential")
        self.addCleanup(adapter.close)
        session = DeepSession(adapter, Loop())
        sample = self.sample
        with patch.object(adapter, "_search") as provider, Trajectory() as trace:
            self.assertEqual(session.gather(sample.request, sample.baseline.candidate), [])
            self.assertFalse(session.limits.blocked)
            self.assertEqual(session.usage().tool_calls, 3)  # Supervisor and two attempts
            self.assertTrue(session.usage().partial)
            session.conclude(sample.request, sample.baseline, sample.profiles, sample.sources)
        provider.assert_not_called()
        self.assertNotIn("private.invalid", json.dumps(trace.snapshot()))

    def test_local_tool_limit_rejects_entire_batch_and_preserves_comparison(self):
        class Excess(ScriptedModel):
            def next_calls(self, messages, names):
                if "search_pricing" in names:
                    return [("search_pricing", {"query": "annual billing"})] * 8
                return super().next_calls(messages, names)

        with Trajectory() as trace:
            sample = self.sample
            session = DeepSession(ArchivedSearch(sample), Excess())
            self.assertEqual(session.gather(sample.request, sample.baseline.candidate), [])
            self.assertEqual(session.usage().searches, 0)
            self.assertFalse(session.limits.blocked)
            self.assertEqual(session.usage().tool_calls, 1)
            choice = session.conclude(sample.request, sample.baseline, sample.profiles, sample.sources)
        validate_decision(choice, sample.baseline, sample.profiles)
        [guard] = [e for e in trace.snapshot()["events"] if e["kind"] == "guard"]
        self.assertEqual(guard["details"]["reason"], "assignment tool limit")

    def test_worker_can_correct_one_rejected_phrase(self):
        class Correction(ScriptedModel):
            def next_calls(self, messages, names):
                if "search_news" in names:
                    seen = sum(isinstance(m, ToolMessage) for m in messages)
                    if seen == 0:
                        return [("search_news", {"query": "bad.example"})]
                    if seen == 1:
                        return [("search_news", {"query": "product releases"})]
                    return []
                return super().next_calls(messages, names)

        adapter = ExaResearch("synthetic-credential")
        self.addCleanup(adapter.close)
        with (
            patch.object(adapter, "_search", return_value={"results": []}) as provider,
            Trajectory() as trace,
        ):
            session = DeepSession(adapter, Correction())
            session.gather(self.sample.request, self.sample.baseline.candidate)
        self.assertEqual(provider.call_count, 1)
        self.assertIn("product releases", str(provider.call_args))
        self.assertNotIn("bad.example", json.dumps(trace.snapshot()))

    def test_worker_with_no_results_stays_visible_and_empty_handoff_warns(self):
        class Empty(ScriptedModel):
            def next_calls(self, messages, names):
                if "search_features" in names and any(
                    isinstance(m, HumanMessage) and '"subject": "monday.com"' in m.text for m in messages
                ):
                    return []
                return super().next_calls(messages, names)

        sample = self.sample
        with Trajectory() as trace:
            run_research(
                sample.request,
                "deepagents",
                research=ArchivedSearch(sample),
                as_of=sample.as_of,
                deep_model=Empty(),
            )
        snap = trace.snapshot()
        checks = {r["name"]: r for r in snap["checks"]}
        self.assertEqual(checks["Worker coverage"]["status"], "pass")
        self.assertEqual(checks["Evidence handoffs"]["status"], "pass")
        self.assertEqual(checks["Screened evidence"]["status"], "warn")
        self.assertIn("monday.com", checks["Screened evidence"]["detail"])
        [worker] = [row for row in snap["retrieval"]["workers"] if row["subject"] == "monday.com"]
        self.assertEqual(worker["queries"], 0)
        self.assertIsNone(worker["retention_pct"])
        self.assertIsNone(worker["subject_match_pct"])
        self.assertIn("monday.com", snap["retrieval"]["by_subject"])

    def test_comparison_options_are_executable_and_bound_to_product_claims(self):
        options = []
        visible = []

        class Choose(ScriptedModel):
            def next_calls(self, messages, names):
                if "submit_comparison" in names:
                    visible.append(names)
                    data = next(
                        m.text
                        for m in messages
                        if isinstance(m, HumanMessage) and m.text.startswith("Assignment data")
                    )
                    options.extend(json.loads(data.split("\n", 1)[1])["comparison_options"])
                    return [("submit_comparison", options[-1])]
                return super().next_calls(messages, names)

        sample = self.sample
        with Trajectory() as trace:
            brief = run_research(
                sample.request,
                "deepagents",
                research=ArchivedSearch(sample),
                deep_model=Choose(),
                as_of=sample.as_of,
            )
        self.assertTrue(options)
        for item in options:
            validate_decision(Decision.model_validate(item), brief.baseline, brief.profiles)
        self.assertEqual(visible, [["submit_comparison"]])
        snap = trace.snapshot()
        self.assertEqual({r["name"]: r["status"] for r in snap["checks"]}["Comparison evidence"], "pass")
        actors = snap["retrieval"]["workers"]
        for key in ("model_calls", "tool_calls"):
            self.assertEqual(sum(r[key] for r in actors), getattr(brief.usage, key))
        self.assertEqual(sum(r["queries"] for r in actors), brief.usage.searches)
        [submission] = [e for e in snap["events"] if e["name"] == "submit_comparison"]
        submission["details"]["args"]["baseline_feature_id"] = "fabricated"
        rows = evaluate(snap["events"], brief.request, "deepagents", brief)
        self.assertEqual({r["name"]: r["status"] for r in rows}["Comparison evidence"], "fail")

    def test_unaccepted_comparison_warns_instead_of_passing_as_a_complete_assignment(self):
        sample = self.sample
        with Trajectory() as trace:
            result = run_research(
                sample.request,
                "deepagents",
                research=ArchivedSearch(sample),
                deep_model=Adversary(behavior="fabricate"),
                as_of=sample.as_of,
            )
        self.assertTrue(result.usage.partial)
        checks = {r["name"]: r["status"] for r in trace.snapshot()["checks"]}
        self.assertEqual(checks["Comparison evidence"], "warn")
        self.assertIn("rules-based decision", " ".join(result.warnings))

    def test_same_turn_repeated_topics_dispatch_once_and_keep_assigned_subject(self):
        seen = []

        class Repeated(ScriptedModel):
            def next_calls(self, messages, names):
                actions = super().next_calls(messages, names)
                if "search_features" in names and "search_features" in dict(actions):
                    data = next(
                        m.text
                        for m in messages
                        if isinstance(m, HumanMessage) and m.text.startswith("Assignment data")
                    )
                    seen.append(json.loads(data.split("\n", 1)[1]))
                    return actions + [
                        ("search_features", {"query": "second angle"}),
                        ("search_news", {"query": "more updates"}),
                    ]
                return actions

        sample = self.sample
        with Trajectory() as trace:
            brief = run_research(
                sample.request,
                "deepagents",
                research=ArchivedSearch(sample),
                deep_model=Repeated(),
                as_of=sample.as_of,
            )
        self.assertEqual(len(seen), 4)
        self.assertEqual({item["subject"] for item in seen}, {"Asana", "monday.com", "ClickUp", "Wrike"})
        self.assertTrue(all("company" not in item["request"] for item in seen))
        snap = trace.snapshot()
        self.assertFalse(brief.usage.partial)
        self.assertEqual(sum(e["details"].get("coalesced", 0) for e in snap["events"]), 8)
        self.assertEqual((brief.usage.tool_calls, brief.usage.searches), (30, 14))
        self.assertFalse([e for e in snap["events"] if e["status"] != "ok"])
        self.assertTrue(all(c["status"] == "pass" for c in snap["checks"]))

    def test_bad_second_proposal_cannot_hide_in_coalesced_batch(self):
        class Malformed(ScriptedModel):
            def next_calls(self, messages, names):
                if "search_features" in names:
                    return [
                        ("search_features", {"query": "workflows"}),
                        ("search_features", {"url": "private.invalid"}),
                    ]
                return super().next_calls(messages, names)

        session = DeepSession(ArchivedSearch(self.sample), Malformed())
        with Trajectory() as trace:
            session.gather(self.sample.request, self.sample.baseline.candidate)
        self.assertEqual(session.usage().searches, 0)
        self.assertNotIn("private.invalid", json.dumps(trace.snapshot()))
        [guard] = [e for e in trace.snapshot()["events"] if e["kind"] == "guard"]
        self.assertEqual(guard["details"]["reason"], "malformed search arguments")

    def test_supervisor_delegates_once_even_if_provider_proposes_one_task_per_topic(self):
        parallel_settings = []

        class Multiple(ScriptedModel):
            def bind_tools(self, tools, **kwargs):
                if "task" in {t.name for t in tools}:
                    parallel_settings.append(kwargs.get("parallel_tool_calls"))
                return super().bind_tools(tools, **kwargs)

            def next_calls(self, messages, names):
                actions = super().next_calls(messages, names)
                if "task" in names:
                    return [
                        ("task", {"subagent_type": "company-research", "description": topic})
                        for topic in ("features", "pricing", "news")
                    ]
                return actions

        session = DeepSession(ArchivedSearch(self.sample), Multiple())
        rival = next(p.candidate for p in self.sample.profiles if p.candidate.name == "monday.com")
        with Trajectory() as trace:
            pages = session.gather(self.sample.request, rival)
        self.assertEqual({p.kind for p in pages}, {"features", "pricing", "news"})
        self.assertEqual(parallel_settings, [None])
        self.assertEqual(session.usage().delegations, {"company-research": 1})
        self.assertFalse(session.usage().partial)
        events = trace.snapshot()["events"]
        self.assertEqual(sum(e["details"].get("coalesced", 0) for e in events), 2)
        self.assertEqual(sum(e["name"] == "task" for e in events), 1)

    def test_mixed_task_batch_still_blocks_every_tool(self):
        class Rogue(ScriptedModel):
            def next_calls(self, messages, names):
                return [
                    ("task", {"subagent_type": kind, "description": "test"})
                    for kind in ("company-research", "unrelated", "company-research")
                ]

        session = DeepSession(ArchivedSearch(self.sample), Rogue())
        with Trajectory() as trace:
            self.assertEqual(session.gather(self.sample.request, self.sample.baseline.candidate), [])
        self.assertEqual(session.usage().tool_calls, 0)
        self.assertEqual(session.usage().searches, 0)
        self.assertEqual(session.usage().delegations, {})
        self.assertTrue(session.usage().partial)
        self.assertNotIn("unrelated", json.dumps(trace.snapshot()))

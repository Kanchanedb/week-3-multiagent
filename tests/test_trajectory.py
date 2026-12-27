"""Whole-run trace boundaries, active snapshots and the Streamlit reader. Fully offline."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

import httpx
from streamlit.testing.v1 import AppTest

from benchmarks.cases import cases
from benchmarks.evaluate import replay
from marketlens.eval_store import briefing_id
from marketlens.models import ResearchRequest, RunPolicy
from marketlens.runtime import RunControl
from marketlens.search import ExaResearch
from marketlens.trajectory import Trajectory, active_details, span
from marketlens.trajectory_checks import evaluate
from marketlens.workflow import ResearchError, run_research
from tests.test_exa import KEY, reply

APP = Path(__file__).resolve().parents[1] / "app.py"


class RunTraceTests(TestCase):
    def test_polling_in_flight_and_immutable_snapshots(self):
        entered, release = Event(), Event()

        def provider(request):
            entered.set()
            if not release.wait(8):
                raise AssertionError("Timed out waiting for test")
            return reply(request)

        control = RunControl(RunPolicy(search_provider="exa"))
        adapter = ExaResearch(KEY)
        self.addCleanup(adapter.close)
        with (
            patch.object(httpx.HTTPTransport, "handle_request", side_effect=provider),
            ThreadPoolExecutor(1) as pool,
        ):
            future = pool.submit(run_research, ResearchRequest(), "tavily", control=control, research=adapter)
            try:
                self.assertTrue(entered.wait(5))
                live = control.trajectory.snapshot()
                self.assertEqual(live["status"], "running")
                self.assertTrue(
                    any(e["kind"] == "retrieval" and e["status"] == "running" for e in live["events"])
                )
                self.assertIn("lookups", control.trajectory.progress())
                live["events"].clear()
            finally:
                release.set()
            brief = future.result(timeout=10)
        finished = control.trajectory.snapshot()
        self.assertEqual(finished["retrieval"]["attempted"], brief.usage.searches)
        self.assertTrue(all(e["duration_ms"] is not None for e in finished["events"]))
        self.assertNotIn(KEY, json.dumps(finished))
        self.assertTrue(all(c["status"] != "fail" for c in finished["checks"]))
        finished["events"].clear()
        self.assertTrue(control.trajectory.snapshot()["events"])

    def test_parallel_traces_are_isolated_and_wrong_handoff_fails(self):
        def traced(case):
            with Trajectory() as trace:
                brief = replay(case, "auto")
            return brief, trace.snapshot()

        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(traced, cases()))
        self.assertEqual(len({s["run_id"] for b, s in results}), 3)
        for brief, snapshot in results:
            events = snapshot["events"]
            self.assertEqual(events[0]["details"]["request"]["company"], brief.request.company)
            analysis = next(e for e in events if e["kind"] == "node" and e["name"] == "analysis")
            analysis["details"]["inputs"] = ["wrong-company"]
            rows = evaluate(events, brief.request, "auto", brief)
            self.assertEqual(next(r["status"] for r in rows if r["name"] == "Evidence handoffs"), "fail")

    def test_rejected_input_records_no_text_or_provider_attempt(self):
        adapter = ExaResearch(KEY)
        self.addCleanup(adapter.close)
        with Trajectory() as trace, patch.object(adapter, "_search") as api, self.assertRaises(ResearchError):
            run_research(ResearchRequest(company="private@example.test"), "tavily", research=adapter)
        api.assert_not_called()
        data = trace.snapshot()
        self.assertEqual(data["status"], "failed")
        self.assertEqual(data["events"][0]["status"], "rejected")
        self.assertNotIn("example.test", json.dumps(data))
        self.assertEqual(data["retrieval"]["queries"], 0)

    def test_truncated_and_nested_observations_do_not_corrupt_other_spans(self):
        with Trajectory() as outer, span("node", "parent") as data:
            with Trajectory() as inner, span("node", "child"):
                self.assertIsNone(inner.snapshot()["events"][0]["parent"])
            with patch("marketlens.trajectory.MAX_EVENTS", 1), span("node", "dropped"):
                active_details()["private"] = "must not leak"
            self.assertFalse(data)
            self.assertTrue(outer.snapshot()["truncated"])

    def test_no_exception_or_extra_research_when_scoring_is_unavailable(self):
        with (
            patch("marketlens.retrieval.quality", side_effect=ValueError("private failure")),
            Trajectory() as t,
        ):
            brief = replay(cases()[0], "auto")
        self.assertEqual(brief.usage.searches, 14)
        self.assertEqual(t.snapshot()["checks"][-1]["status"], "warn")
        self.assertNotIn("private failure", json.dumps(t.snapshot()))


class ReaderTraceTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch("marketlens.workflow.dotenv_values", return_value={"EXA_API_KEY": KEY}))
        self.http = self.enterContext(patch.object(httpx.HTTPTransport, "handle_request", side_effect=reply))
        self.folder = Path(self.enterContext(TemporaryDirectory())) / "local" / "traces"
        self.enterContext(patch("marketlens.trace_store.TRACE_DIR", self.folder))
        self.app = AppTest.from_file(str(APP), default_timeout=15).run()
        self.assertFalse(self.app.exception)
        self.assertNotIn("Save new traces on this computer", [t.label for t in self.app.toggle])
        self.assertNotIn("Replay Deep Agents", [b.label for b in self.app.button])
        self.click("Developer workspace")

    def click(self, label):
        next(b for b in self.app.button if b.label == label).click().run()
        self.assertFalse(self.app.exception)

    def choose(self, label, option):
        next(w for w in self.app.selectbox if w.label == label).select(option).run()
        self.assertFalse(self.app.exception)

    def inspect(self, snapshot):
        self.app.session_state["trace_" + snapshot["run_id"]] = True
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertIn("Download trajectory", [b.label for b in self.app.download_button])

    def test_evaluations_are_visible_before_run_details_even_without_a_trace(self):
        self.assertEqual([s.value for s in self.app.subheader], ["Evaluations", "Run details"])
        group = self.app.container(key="evaluations")
        agent, judge = group.expander
        self.assertIn("Agent evals", agent.label)
        self.assertIn("No trace", agent.label)
        self.assertTrue(any("Replay Deep Agents" in c.value for c in agent.caption))
        self.assertIn("LLM as judge", judge.label)
        self.assertIn("Paid", judge.label)
        self.assertFalse(group.download_button)
        self.assertFalse(group.button)
        self.http.assert_not_called()

    def test_replay_reader_and_switch_to_sample(self):
        self.assertFalse(self.app.session_state.displayed_trace)
        self.click("Replay Deep Agents")
        snap = self.app.session_state.displayed_trace
        self.assertTrue(snap["simulated"])
        self.assertEqual(snap["briefing_id"], briefing_id(self.app.session_state.briefing))
        agent, judge = self.app.container(key="evaluations").expander
        self.assertIn("Agent evals", agent.label)
        self.assertIn(f"{len(snap['events'])} events", agent.label)
        self.assertIn("LLM as judge", judge.label)
        tabs = ["Trajectory checks", "Retrieval quality", "Event timeline"]
        for tab in tabs:
            self.assertIn(tab, agent.label)
        self.inspect(snap)
        self.assertEqual([t.label for t in self.app.container(key="evaluations").tabs], tabs)
        self.choose("Event type", "tool")
        rendered = " ".join(b.value for b in self.app.html)
        self.assertIn("workflow dependencies", rendered)
        self.assertIn("company-research", rendered)
        self.assertIn("Tool permissions", rendered)
        self.click("Back to briefing")
        self.assertEqual(self.app.session_state.displayed_trace["run_id"], snap["run_id"])
        self.assertNotIn("Download trajectory", [b.label for b in self.app.download_button])
        self.assertFalse(any("Agent evals" in e.label for e in self.app.expander))
        self.assertNotIn("Tool permissions", " ".join(b.value for b in self.app.html))
        self.click("View offline sample")
        self.assertFalse(self.app.session_state.displayed_trace)
        self.assertEqual(len(self.app.download_button), 2)
        self.http.assert_not_called()
        self.assertFalse(self.folder.exists())

    def test_real_ui_mocked_provider_archive_reuse_and_failed_scope(self):
        self.choose("Research depth", "tavily")
        self.choose("Search provider", "exa")
        for widget, value in zip(
            self.app.text_input,
            ("Asana", "project management software", "small teams", "United States"),
            strict=False,
        ):
            widget.set_value(value)
        next(t for t in self.app.toggle if t.label == "Save new traces on this computer").set_value(True)
        self.click("Run live research")
        self.assertFalse(self.app.error)
        snap = self.app.session_state.displayed_trace
        self.assertEqual(self.http.call_count, snap["retrieval"]["queries"])
        self.assertGreater(self.http.call_count, 0)
        path = self.folder / (snap["run_id"] + ".json")
        self.assertEqual(json.loads(path.read_text()), snap)
        self.inspect(snap)
        self.click("Run live research")
        self.assertTrue(self.app.session_state.reused)
        self.assertEqual(self.app.session_state.displayed_trace["run_id"], snap["run_id"])
        self.assertEqual(len(list(self.folder.glob("*.json"))), 1)
        self.app.text_input[0].set_value("private@example.test")
        self.click("Run live research")
        failure = self.app.session_state.failed_research
        self.assertEqual(failure.trace["status"], "failed")
        (agent,) = self.app.container(key="evaluations").expander
        self.assertIn("Agent evals", agent.label)
        self.assertIn("to review", agent.label)
        self.inspect(failure.trace)
        self.assertNotIn("private@example.test", json.dumps(failure.trace))
        self.assertEqual(self.http.call_count, snap["retrieval"]["queries"])
        self.click("Show previous briefing")
        self.assertEqual(self.app.session_state.displayed_trace["run_id"], snap["run_id"])

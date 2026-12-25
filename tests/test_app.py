"""UI contract with a stubbed pipeline. No keys or provider requests."""

import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

from marketlens.models import (
    DEEP_MODEL_LIMIT,
    DEEP_TOOL_LIMIT,
    DEEP_TURN_LIMIT,
    OBJECTIVES,
    QUESTIONS,
    AgentUsage,
    Briefing,
    Candidate,
    Claim,
    Profile,
    ResearchRequest,
    RouteInfo,
    Source,
    Terms,
    model_limit,
)
from marketlens.report import render_markdown

APP = Path(__file__).resolve().parents[1] / "app.py"


class ReaderTests(unittest.TestCase):
    def setUp(self):
        source = Source(
            id="s1",
            title='A "quoted" source',
            url="https://example.org/x?a=1&b=2",
            kind="news",
            published="2026-10-12",
        )
        profile = Profile(
            candidate=Candidate(name="A <script>test</script>", reason="Overlap", source_ids=["s1"]),
            news=[Claim(text="New plan", source_ids=["s1"])],
        )
        self.sample = Briefing(
            request=ResearchRequest(),
            as_of="2026-10-20",
            mode="sample",
            headline="Who competes with Asana?",
            summary="Check $9 and $18 plans.",
            action="Review",
            counterpoint="Costs vary",
            profiles=[profile],
            sources=[source],
        )
        self.enterContext(patch("marketlens.workflow.load_sample", return_value=self.sample))
        self.live = self.enterContext(patch("marketlens.workflow.run_research"))
        self.app = AppTest.from_file(str(APP), default_timeout=8).run()
        self.assertFalse(self.app.exception)

    def html(self):
        return "\n".join(item.value for item in self.app.html)

    def _choice(self, label):
        return next(field for field in self.app.selectbox if field.label == label)

    def _caption(self):
        return " ".join(item.value for item in self.app.caption)

    def _live_report(self, req, mode, progress, *, partial=False, control=None):
        executed = "tavily" if mode == "auto" else mode
        route = RouteInfo(
            requested=mode,
            ceiling=req.max_depth,
            executed=executed,
            suggested="tavily",
            score=0,
            reasons=["The current sources cover the requested comparison."],
        )
        usage = AgentUsage(
            searches=10,
            search_limit=18 if req.follow_up else 14,
            model_calls=0 if executed == "tavily" else 3,
            model_limit=model_limit(mode, route.ceiling),
            tool_calls=0,
            tool_limit=DEEP_TOOL_LIMIT if route.ceiling == "deepagents" else 0,
            notes=0,
            partial=partial,
        )
        return self.sample.model_copy(
            update={
                "mode": executed,
                "routing": route,
                "as_of": date.today(),
                "usage": usage,
                "request": req,
                "warnings": ["Provider unavailable." if partial else "Price unverified."],
            }
        )

    def _submit(self, *, refresh=False):
        label = "Refresh" if refresh else "Run live research"
        next(b for b in self.app.form_submit_button if b.label == label).click().run()
        self.assertFalse(self.app.exception)

    def test_matching_live_report_is_reused_across_saved_views_until_expiry(self):
        self.live.side_effect = self._live_report
        self.assertIn("10 minutes", " ".join(item.value for item in self.app.caption))
        self._submit()
        expiry, original = self.app.session_state.recent_live
        next(b for b in self.app.button if b.label == "View saved Tavily run").click().run()
        self.app.text_input[0].set_value("  ASANA ")
        self.app.text_input[2].set_value("small    Teams")
        self._submit()
        self.assertEqual(self.app.session_state.briefing, original)
        self.assertEqual(self.app.session_state.recent_live[0], expiry)
        self.assertIn("No new API calls", self.app.info[0].value)
        self.assertNotIn("Saved Tavily run", self.html())
        self.live.assert_called_once()
        self.app.session_state.recent_live = (0, original)
        self._submit()
        self.assertEqual(self.live.call_count, 2)
        self.assertFalse(self.app.info)
        self.app.session_state.recent_live = (
            expiry,
            original.model_copy(update={"as_of": date.today() - timedelta(days=1)}),
        )
        self._submit()
        self.assertEqual(self.live.call_count, 3)

    def test_refresh_is_one_shot_and_every_scope_control_affects_reuse(self):
        self.live.side_effect = self._live_report
        self._submit()
        self._submit(refresh=True)
        self._submit()
        self.assertEqual(self.live.call_count, 2)
        for i, change in enumerate(
            [
                lambda: self.app.text_input[0].set_value("Wrike"),
                lambda: self.app.text_input[1].set_value("planning"),
                lambda: self.app.text_input[2].set_value("large teams"),
                lambda: self.app.text_input[3].set_value("Canada"),
                lambda: self.app.text_input[4].set_value("Gantt"),
                lambda: self.app.number_input[0].set_value(12),
                lambda: self._choice("News window").select(90),
                lambda: self.app.toggle[0].set_value(True),
                lambda: self._choice("Research objective").select("strategy"),
                lambda: self.app.checkbox[0].check(),
                lambda: self.app.checkbox[1].check(),
                lambda: self.app.checkbox[2].check(),
                lambda: self.app.checkbox[3].check(),
                lambda: self._choice("Maximum depth").select("tavily"),
                # Same ceiling and executed mode as Auto, distinct manual request.
                lambda: self._choice("Research mode").select("tavily"),
                lambda: self._choice("Research mode").select("openai"),
                lambda: self._choice("Research mode").select("deepagents"),
            ],
            3,
        ):
            change()
            self._submit()
            self.assertEqual(self.live.call_count, i)

    def test_reuse_is_session_local_and_partial_or_failed_runs_allow_retry(self):
        self.live.side_effect = self._live_report
        self._submit()
        other = AppTest.from_file(str(APP), default_timeout=8).run()
        other.form_submit_button[0].click().run()
        self.assertFalse(other.exception)
        self.assertEqual(self.live.call_count, 2)
        self._submit()
        self.live.side_effect = RuntimeError("private failure")
        self._submit(refresh=True)
        self.assertTrue(self.app.error)
        self.assertFalse(self.app.info)
        self.live.side_effect = lambda *a, **kw: self._live_report(*a, **kw, partial=True)
        self._submit()
        self.assertIn("Partial results", self.app.warning[0].value)
        self.assertIn("Partial results", render_markdown(self.app.session_state.briefing))
        self.live.side_effect = self._live_report
        self._submit()
        self.assertEqual(self.live.call_count, 5)
        self.assertFalse(self.app.warning)

    def test_auto_discloses_escalation_and_respects_zero_model_choice(self):
        mode = self._choice("Research mode")
        self.assertEqual(mode.options, ["Auto", "Quick Scan", "Standard Research", "Deep Research"])
        self.assertEqual(mode.value, "auto")
        self.assertEqual(self._choice("Maximum depth").value, "openai")
        self.assertEqual(self._choice("Research objective").options, list(OBJECTIVES.values()))
        for text in (
            "14 basic searches",
            "18 with follow-up",
            "Standard Research",
            "OpenAI",
            "1 model call",
        ):
            self.assertIn(text, self._caption())
        self._choice("Maximum depth").select("deepagents").run()
        self.assertIn(f"{DEEP_MODEL_LIMIT} model calls", self._caption())
        self.assertIn(f"{DEEP_TOOL_LIMIT} tool calls", self._caption())
        self._choice("Maximum depth").select("tavily").run()
        self._choice("Research mode").select("openai").run()
        self.assertNotIn("Maximum depth", [field.label for field in self.app.selectbox])
        self.assertNotIn("Auto can escalate", self._caption())
        self.assertIn("5 model calls", self._caption())
        self._choice("Research mode").select("auto").run()
        self.assertIn("0 model calls", self._caption())
        self.assertIn("No data goes to OpenAI", self._caption())
        self.live.assert_not_called()
        self.live.side_effect = self._live_report
        self._choice("Research objective").select("market_entry")
        for field in self.app.checkbox:
            field.check()
        self._submit()
        request = self.live.call_args.args[0]
        self.assertEqual(self.live.call_args.kwargs["mode"], "auto")
        self.assertEqual(request.max_depth, "tavily")
        self.assertEqual(request.objective, "market_entry")
        self.assertTrue(request.emerging_market and request.multiple_markets)
        self.assertTrue(request.complex_pricing and request.detailed_recommendations)
        self.assertFalse(request.follow_up)
        report = self.app.session_state.briefing
        self.assertIn("| OpenAI model calls | 0 | 0 |", render_markdown(report))
        for output in (self.html(), render_markdown(report)):
            self.assertIn("Requested Auto · Maximum Quick Scan · Executed Quick Scan", output)
            self.assertIn("Market entry", output)
            self.assertIn(report.routing.reasons[0], output)

    def test_routing_explains_partial_fallback_and_escapes_evidence(self):
        self._choice("Maximum depth").select("deepagents").run()
        brief = self._live_report(ResearchRequest(max_depth="deepagents"), "auto", None, partial=True)
        brief.routing = RouteInfo(
            requested="auto",
            ceiling="deepagents",
            executed="tavily",
            score=8,
            suggested="deepagents",
            signals=["Strategic decision", "Complex pricing", "Insufficient evidence"],
            reasons=["Delegation stopped at quota.", "Retained verified evidence."],
            gaps=["Confirm annual fee <script> with vendor."],
        )
        brief.usage.model_calls = 2
        brief.usage.tool_calls = 1
        brief.usage.delegations = {"company-research": 1}
        self.live.return_value = brief
        self._submit()
        restored = Briefing.model_validate_json(brief.model_dump_json())
        self.assertEqual(restored.routing, brief.routing)
        for output in (self.html(), render_markdown(restored)):
            for text in (
                "Requested Auto · Maximum Deep Research · Executed Quick Scan",
                "8/14",
                "Suggested Deep Research",
                *brief.routing.reasons,
                *brief.routing.signals,
                "Remaining gaps",
                "annual fee &lt;script&gt;",
                "Company research × 1",
            ):
                self.assertIn(text, output)
            self.assertNotIn("<script>", output)
        self.assertIn("| OpenAI model calls | 2 | 36 |", render_markdown(restored))
        self.assertIn("| Tool calls | 1 | 48 |", render_markdown(restored))

    def test_conflicting_prices_link_both_offers_at_the_decision(self):
        brief = self._live_report(ResearchRequest(), "auto", None)
        brief.sources.extend(
            [
                Source(id="a", title="Plan A", kind="pricing", url="https://asana.com/pricing"),
                Source(id="b", title="Plan B", kind="pricing", url="https://asana.com/plans"),
            ]
        )
        brief.routing.gaps = ["Conflicting official rates."]
        brief.routing.conflict_ids = {"ASANA": ["a", "b"]}
        self.live.return_value = Briefing.model_validate_json(brief.model_dump_json())
        self._submit()
        page = self.html().split("Conflicting offers · Asana")[1].split("</sup>")[0]
        markdown = render_markdown(brief).split("Conflicting offers · Asana")[1].splitlines()[0]
        for output in (page, markdown):
            self.assertIn("Price withheld", output)
            for number, source in enumerate(brief.sources[1:], start=2):
                self.assertIn(source.url, output)
                self.assertIn(f"[{number}]", output)
        # A tampered reference, duplicate or unrelated source cannot stand in for the second offer.
        brief.routing.conflict_ids = {"Asana": ["a", "a", "s1", "missing"]}
        self.assertNotIn("Conflicting offers ·", render_markdown(brief))

    def test_non_agent_activity_shows_only_applicable_counters(self):
        self.live.side_effect = self._live_report
        for mode in ["tavily", "openai"]:
            self._choice("Research mode").select(mode)
            self._submit()
            for output in (self.html(), render_markdown(self.app.session_state.briefing)):
                self.assertIn("Tavily searches", output)
                self.assertEqual("OpenAI model calls" in output, mode != "tavily")
                self.assertNotIn("Tool calls", output)
                self.assertNotIn("Specialist assignments", output)

    def test_web_text_cannot_inject_headings_links_or_extra_columns(self):
        report = self.sample.model_copy(deep=True)
        report.summary = "## See [link](https://fake.test)\nwww.other.test"
        report.profiles[0].candidate.reason = "X | **emphasis** <script>"
        report.methodology = "~~~\ncode"
        report.sources[0].url = "https://example.org/a)b"
        markdown = render_markdown(report)
        self.assertIn(r"\## See \[link\]", markdown)
        self.assertIn(r"www&#46;other.test", markdown)
        self.assertNotIn("https://fake.test", markdown)
        self.assertIn(r"X \| \*\*emphasis\*\* &lt;script&gt;", markdown)
        self.assertIn(r"\~\~\~ code", markdown)
        self.assertIn("(https://example.org/a%29b)", markdown)

    def test_sample_is_offline_and_links_are_safe(self):
        self.app.run()
        self.live.assert_not_called()
        self.assertIn("Offline sample", self.html())
        self.assertIn("Check $9 and $18", self.html())
        self.assertIn("2026-10-12", self.html())
        self.assertIn('href="https://example.org/x?a=1&amp;b=2"', self.html())
        self.assertNotIn("<script>", self.html())
        self.assertIn("&lt;script&gt;", self.html())
        self.assertEqual(len(self.app.download_button), 2)
        for button in self.app.download_button:
            self.assertTrue(button.proto.ignore_rerun)

    def test_explicit_submit_runs_once_and_restore_is_local(self):
        def research(req, mode, progress, *, control):
            progress("Collecting evidence")
            return self.sample.model_copy(
                update={
                    "request": req,
                    "mode": "tavily",
                    "headline": "New findings",
                    "warnings": ["Partial data"],
                }
            )

        self.live.side_effect = research
        self.app.text_input[0].set_value("Test company")
        self.app.form_submit_button[0].click().run()
        self.assertFalse(self.app.exception)
        self.assertIn("Partial data", [item.value for item in self.app.text])
        self.app.run()
        self.assertIn("New findings", self.html())
        self.assertEqual(self.app.session_state.briefing.request.company, "Test company")
        self.assertEqual(self.app.session_state.briefing.mode, "tavily")
        next(b for b in self.app.button if b.label == "View offline sample").click().run()
        self.assertIn("Offline sample", self.html())
        self.live.assert_called_once()

    def test_deep_agents_is_explicit_and_offline_controls_stay_local(self):
        mode_field = self._choice("Research mode")
        mode_field.select("deepagents").run()
        self.assertIn(f"{DEEP_TURN_LIMIT} model turns", mode_field.proto.help)
        caption = " ".join(item.value for item in self.app.caption)
        self.assertIn(f"{DEEP_MODEL_LIMIT} model calls", caption)
        self.assertIn(f"{DEEP_TOOL_LIMIT} tool calls", caption)
        self.live.assert_not_called()
        self.assertIn("Offline sample", self.html())

        def research(req, mode, progress, *, control):
            progress("Reviewing evidence")
            return self.sample.model_copy(update={"request": req, "mode": mode})

        self.live.side_effect = research
        self.app.form_submit_button[0].click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.live.call_args.kwargs["mode"], "deepagents")
        self.assertIn("Reviewing evidence", [t.value for t in self.app.text])
        self.assertIn("Deep Agents", self.html())
        self.assertIn("Deep Agents", render_markdown(self.app.session_state.briefing))
        self.app.run()
        next(b for b in self.app.button if b.label == "View offline sample").click().run()
        self.assertIn("Offline sample", self.html())
        self.live.assert_called_once()

    def test_run_activity_is_separate_from_evidence_and_exports(self):
        usage = AgentUsage(
            model_calls=11,
            searches=6,
            search_limit=10,
            tool_calls=8,
            notes=3,
            delegations={"competitor-discovery": 1, "company-research": 2},
        )
        brief = self.sample.model_copy(update={"mode": "deepagents", "usage": usage})
        self.live.return_value = brief
        self._choice("Research mode").select("deepagents")
        self.app.form_submit_button[0].click().run()
        self.assertFalse(self.app.exception)
        self.assertTrue(any("6 searches · 11 model calls" in e.label for e in self.app.expander))
        self.assertIn("Tavily searches</th><td>6</td><td>10</td>", self.html())
        md = render_markdown(brief)
        self.assertIn("| Tavily searches | 6 | 10 |", md)
        self.assertIn(f"| OpenAI model calls | 11 | {DEEP_MODEL_LIMIT} |", md)
        self.assertIn(f"| Tool calls | 8 | {DEEP_TOOL_LIMIT} |", md)
        self.assertGreater(md.index("### Run activity"), md.index(QUESTIONS[-1]))
        for output in (self.html(), md):
            self.assertIn("Competitor discovery × 1", output)
            self.assertIn("Company research × 2", output)
            self.assertIn("Comparative analysis × 0", output)
            self.assertIn("Research notes recorded — 3", output)
        self.assertEqual(Briefing.model_validate_json(brief.model_dump_json()).usage, usage)
        self.assertNotIn("### Run activity", render_markdown(self.sample))
        next(b for b in self.app.button if b.label == "View offline sample").click().run()
        self.assertNotIn("Specialist assignments", self.html())
        self.live.assert_called_once()

    def test_replay_uses_archived_scope_and_labels_simulated_counts(self):
        usage = AgentUsage(
            model_calls=9,
            searches=7,
            search_limit=14,
            tool_calls=10,
            notes=2,
            simulated=True,
            delegations={"company-research": 1},
        )

        def replay(progress):
            progress("Reading archived evidence")
            return self.sample.model_copy(update={"mode": "deepagents", "usage": usage})

        demo = Mock(side_effect=replay)
        with patch.dict("sys.modules", {"marketlens.replay": SimpleNamespace(run_demo=demo)}):
            self.app.text_input[0].set_value("  ")
            self._choice("Research mode").select("deepagents")
            next(b for b in self.app.button if b.label == "Replay Deep Agents").click().run()
            self.assertFalse(self.app.exception)
            self.assertFalse(self.app.error)
            self.assertIn("Reading archived evidence", [item.value for item in self.app.text])
            self.assertTrue(any("Simulated activity" in e.label for e in self.app.expander))
            self.app.run()
            demo.assert_called_once()
        self.live.assert_not_called()
        self.assertTrue(self.app.session_state.briefing.usage.simulated)
        for text in (self.html(), render_markdown(self.app.session_state.briefing)):
            self.assertIn("Deep Agents replay · No API usage", text)
            self.assertIn("archived Asana evidence", text)
            self.assertIn("Simulated", text)
            self.assertNotIn("Deep Agents · Tavily + OpenAI", text)
        self.assertEqual(len(self.app.download_button), 2)

    def test_auto_replay_has_a_distinct_label_and_never_replaces_cached_live_result(self):
        self.live.side_effect = self._live_report
        self._submit()
        cached = self.app.session_state.recent_live
        archived = self._live_report(ResearchRequest(), "auto", None)
        archived.usage.simulated = True
        demo = Mock(return_value=archived)
        with patch.dict("sys.modules", {"marketlens.replay": SimpleNamespace(run_auto_demo=demo)}):
            self.app.text_input[0].set_value("")
            next(b for b in self.app.button if b.label == "Replay Auto").click().run()
            self.assertFalse(self.app.exception)
            self.assertFalse(self.app.error)
            demo.assert_called_once()
        self.live.assert_called_once()
        self.assertEqual(self.app.session_state.recent_live, cached)
        for text in (self.html(), render_markdown(self.app.session_state.briefing)):
            self.assertIn("Auto replay · No API usage", text)
            self.assertIn("Simulated", text)
            self.assertIn("Requested Auto", text)
            self.assertIn("No model was called", text)
            self.assertIn("Active path limit", text)
            self.assertNotIn("Deep Agents replay", text)

    def test_failed_replay_never_submits_live_research(self):
        demo = Mock(side_effect=RuntimeError("private-replay-exception"))
        with patch.dict("sys.modules", {"marketlens.replay": SimpleNamespace(run_demo=demo)}):
            next(b for b in self.app.button if b.label == "Replay Deep Agents").click().run()
        self.assertFalse(self.app.exception)
        self.assertTrue(self.app.error)
        self.assertIn("Offline sample", self.html())
        self.assertNotIn("private-replay-exception", str(self.app.main))
        self.live.assert_not_called()

    def test_optional_scope_and_search_budget(self):
        self.live.return_value = self.sample
        self.app.number_input[0].set_value(15)
        self.app.text_input[4].set_value("Calendar sync")
        self.app.toggle[0].set_value(True)
        self.live.assert_not_called()
        self.app.form_submit_button[0].click().run()
        self.assertFalse(self.app.exception)
        self.live.assert_called_once()
        req = self.live.call_args.args[0]
        self.assertEqual((req.seats, req.capability, req.follow_up), (15, "Calendar sync", True))
        caption = " ".join(item.value for item in self.app.caption)
        for value in ("14 basic", "18", "1 model call"):
            self.assertIn(value, caption)

    def test_v1_reader_and_export_agree(self):
        # The target has a plan and an update but receives no competitor rank.
        price = Source(
            id="p",
            title="Annual pricing",
            url="https://example.org/plans",
            kind="pricing",
            excerpt="Standard annual billing",
        )
        old = Source(
            id="old",
            title="Stale release",
            url="https://example.org/archive",
            kind="news",
            published="2024-01-01",
        )
        base = Profile(
            candidate=Candidate(name="Asana", reason="Target company"),
            pricing=Claim(text="Standard", source_ids=["p"]),
            terms=Terms(
                plan="Standard",
                currency="USD",
                unit="user",
                quantity="10 seats",
                region="US",
                cadence="Annual",
                promotion="Limited offer",
                capability="Calendar support",
            ),
            comparability="Partial parity",
            news=[
                Claim(text="Shared views launched", source_ids=["s1"]),
                Claim(text="Stale claim hidden", source_ids=["old"]),
            ],
        )
        b = self.sample.model_copy(deep=True)
        b.baseline = base
        b.sources += [price, old]
        b.profiles[0].candidate.confidence = "weak"
        b.profiles[0].advantage = Claim(text="Easier migration", source_ids=["s1"])
        b.profiles[0].limitation = Claim(text="Trial needed", source_ids=["p"])
        b.change_trigger = "If renewal terms change, rerun the comparison."
        b.change_ids = ["p"]
        b.methodology = "Review plan documents."
        b.assumptions = ["Annual billing only."]
        self.app.session_state.briefing = b
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertIn("weak evidence", " ".join(t.value for t in self.app.text))
        self.assertIn("weak evidence", render_markdown(b))
        for output in (self.html(), render_markdown(b)):
            for question in QUESTIONS:
                self.assertEqual(output.count(question), 1)
            self.assertLess(output.index(QUESTIONS[0]), output.index(QUESTIONS[1]))
            self.assertLess(output.index(QUESTIONS[1]), output.index(QUESTIONS[2]))
            comparison = output.split(QUESTIONS[1])[1].split(QUESTIONS[2])[0]
            self.assertLess(comparison.index("Asana"), comparison.index("A &lt;script&gt;"))
            self.assertIn("unranked baseline", comparison.lower())
            for text in (
                "USD",
                "Annual",
                "Limited offer",
                "Partial parity",
                "Calendar support",
                "Inferences",
                "Easier migration",
                "Trial needed",
                "2026-10-12",
                "Shared views launched",
                b.change_trigger,
                b.methodology,
                b.assumptions[0],
                price.url,
            ):
                self.assertIn(text, output)
            self.assertNotIn("Stale claim hidden", output)
            self.assertNotIn("<script>", output)

    def test_saved_tavily_run_is_offline(self):
        next(b for b in self.app.button if b.label == "View saved Tavily run").click().run()
        self.assertFalse(self.app.exception)
        self.assertIn("Saved Tavily run", self.html())
        brief = self.app.session_state.briefing
        self.assertEqual(brief.mode, "tavily")
        self.assertTrue(brief.profiles)
        for profile in brief.profiles:
            self.assertIn(profile.candidate.name, self.html())
        self.live.assert_not_called()

    def test_no_evidence_renders_target_without_any_inferred_winner(self):
        b = self.sample.model_copy(update={"profiles": [], "sources": [], "summary": "Insufficient data."})
        self.app.session_state.briefing = b
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertIn("No candidates", self.app.info[0].value)
        self.assertIn("No sources were verified.", render_markdown(b))
        self.assertIn("Unranked baseline", self.html())
        self.assertNotIn("Switching from", self.html())
        self.assertNotIn("Annual cost for", self.html())

    def test_empty_input_does_not_consume_credits(self):
        self.app.text_input[0].set_value("   ")
        self.app.form_submit_button[0].click().run()
        self.assertTrue(self.app.error)
        self.live.assert_not_called()

    def test_failure_keeps_last_report_and_hides_internal_errors(self):
        self.live.side_effect = RuntimeError("private-provider-error")
        self._choice("Research mode").select("openai")
        self.app.form_submit_button[0].click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.live.call_args.kwargs["mode"], "openai")
        self.assertTrue(self.app.error)
        self.assertIn("Offline sample", self.html())
        self.assertNotIn("private-provider-error", str(self.app.main))


class SampleTests(unittest.TestCase):
    def test_archived_auto_runs_the_graph_without_provider_access(self):
        with (
            patch("marketlens.workflow.dotenv_values") as dotenv,
            patch("marketlens.workflow.TavilyResearch") as tavily,
            patch("marketlens.workflow.ModelAnalyst") as analyst,
        ):
            app = AppTest.from_file(str(APP), default_timeout=20).run()
            next(b for b in app.button if b.label == "Replay Auto").click().run()
            self.assertFalse(app.exception)
            self.assertFalse(app.error)
            for dependency in (dotenv, tavily, analyst):
                dependency.assert_not_called()
        brief = app.session_state.briefing
        self.assertEqual(brief.routing.requested, "auto")
        self.assertEqual(brief.routing.executed, "tavily")
        self.assertTrue(brief.usage.simulated)
        self.assertEqual((brief.usage.searches, brief.usage.model_calls), (14, 0))
        self.assertEqual(len(brief.profiles), 3)
        self.assertIsNotNone(brief.baseline)
        self.assertNotIn("recent_live", app.session_state)
        self.assertIn("No model was called", render_markdown(brief))
        self.assertTrue(any("14 searches · 0 model calls" in expander.label for expander in app.expander))

    def test_real_sample_shows_cited_costs_without_api_calls(self):
        with patch("marketlens.workflow.run_research") as live:
            app = AppTest.from_file(str(APP), default_timeout=8).run()
        self.assertFalse(app.exception)
        live.assert_not_called()
        page = "\n".join(item.value for item in app.html)
        self.assertIn("Annual cost for 10 seats", page)
        self.assertIn("Difference from Asana", page)
        self.assertIn("$1,318.80", page)
        self.assertIn("−$238.80", page)
        self.assertNotIn("+$121.20", page)
        self.assertNotIn("−$118.80", page)
        self.assertIn("Required feature supported 2/4", page)
        self.assertIn("https://asana.com/pricing", page)
        self.assertEqual(len(app.session_state.briefing.profiles), 3)
        self.assertEqual(len(app.download_button), 2)

    def test_tampered_annual_costs_are_not_charted_or_exported_as_a_table(self):
        app = AppTest.from_file(str(APP), default_timeout=8).run()
        brief = app.session_state.briefing.model_copy(deep=True)
        brief.annual_costs[0].usd += 10
        app.session_state.briefing = brief
        app.run()
        self.assertFalse(app.exception)
        self.assertNotIn("Annual cost for", "\n".join(item.value for item in app.html))
        self.assertNotIn("Annual cost for", render_markdown(brief))

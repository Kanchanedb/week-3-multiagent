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
    QUESTIONS,
    SEARCH_LIMITS,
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
from marketlens.workflow import ResearchError
from tests.test_controls import save_billing_settings

APP = Path(__file__).resolve().parents[1] / "app.py"
ASANA = ResearchRequest(
    company="Asana", industry="project management software", audience="small teams", region="United States"
)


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
            request=ASANA.model_copy(),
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

    def _developer(self):
        self.app.button(key="switch_workspace").click().run()
        self.assertFalse(self.app.exception)

    def _choice(self, label):
        return next(field for field in self.app.selectbox if field.label == label)

    def _team_size(self):
        return next(field for field in self.app.number_input if field.label == "Team size (optional)")

    def _allow_follow_up(self):
        next(field for field in self.app.toggle if field.label == "Search once more for gaps").set_value(True)

    def _caption(self):
        return " ".join(item.value for item in self.app.caption)

    def _enter_sample_scope(self, app=None):
        form = self.app if app is None else app
        values = (ASANA.company, ASANA.industry, ASANA.audience, ASANA.region)
        for field, value in zip(form.text_input[:4], values, strict=True):
            field.set_value(value)

    def _live_report(self, req, mode, progress, *, partial=False, control=None):
        executed = "tavily" if mode == "auto" else mode
        limit = control.policy.search_limit if control else SEARCH_LIMITS[req.max_depth]
        route = RouteInfo(
            requested=mode,
            ceiling=req.max_depth,
            executed=executed,
            suggested="tavily",
            score=0,
            reasons=["The current sources cover the requested comparison."],
        )
        usage = AgentUsage(
            searches=min(10, limit),
            search_limit=limit,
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
                "headline": f"Who competes with {req.company}?",
                "warnings": ["Provider unavailable." if partial else "Price unverified."],
            }
        )

    def _submit(self, *, refresh=False):
        label = "Refresh" if refresh else "Run live research"
        next(b for b in self.app.button if b.label == label).click().run()
        self.assertFalse(self.app.exception)

    def test_company_only_keeps_the_sample_scope_out_of_research_and_reuse(self):
        fields = self.app.text_input[:4]
        self.assertEqual([f.value for f in fields], ["", "", "", ""])
        self.assertEqual([f.proto.required for f in fields], [True, False, False, False])
        self.assertEqual(self.app.text_input[4].value, "")
        self.assertEqual(self.app.text_input[4].proto.placeholder, "Optional feature or task")
        self.assertIn("product category or market", fields[0].proto.help)
        fields[0].set_value("Northwind")
        fields[2].set_value("   ")
        self.live.assert_not_called()

        def research(*args, **kwargs):
            brief = self._live_report(*args, **kwargs)
            brief.inferred_category = "Freight <script>"
            brief.discovery_notes = ["Category inferred from the vendor description."]
            return brief

        self.live.side_effect = research
        self._submit()
        submitted = self.live.call_args.args[0]
        self.assertEqual(submitted, ResearchRequest(company="Northwind", industry="", audience="", region=""))
        self.assertEqual(self.app.session_state.briefing.request, submitted)
        for output in (self.html(), render_markdown(self.app.session_state.briefing)):
            self.assertIn("Inferred category — Freight &lt;script&gt;", output)
        self.assertNotIn("Category inferred from the vendor description.", self.html())
        self.assertIn(
            "Category inferred from the vendor description.", render_markdown(self.app.session_state.briefing)
        )
        for output in (self.html(), render_markdown(self.app.session_state.briefing)):
            for stale in ("Asana", "project management software", "small teams", "United States", " ·  · "):
                self.assertNotIn(stale, output)
        self._submit()
        self.live.assert_called_once()
        self.assertTrue(self.app.session_state.reused)
        self.app.text_input[1].set_value("  Rail transport  ")
        self.app.text_input[3].set_value("  Canada  ")
        self._submit()
        self.assertEqual(self.live.call_count, 2)
        self.assertFalse(self.app.session_state.reused)
        for output in (self.html(), render_markdown(self.app.session_state.briefing)):
            self.assertIn("Canada · Rail transport", output)
            self.assertNotIn("Inferred category —", output)

    def test_empty_scope_has_no_orphan_separator_and_suggests_more_detail(self):
        request = ResearchRequest(company="Northwind", industry="", audience="", region="")
        report = self.sample.model_copy(
            update={"request": request, "headline": "Northwind research", "profiles": [], "sources": []}
        )
        self.app.session_state.briefing = report
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertNotIn('class="scope"', self.html())
        self.assertIn("product category or market", self.app.info[0].value)
        markdown = render_markdown(report)
        self.assertTrue(markdown.splitlines()[2].endswith(str(report.as_of)))
        self.assertIn("product category or market", markdown)
        self.live.assert_not_called()

    def test_matching_live_report_is_reused_across_saved_views_until_expiry(self):
        self._developer()
        self._enter_sample_scope()
        self.live.side_effect = self._live_report
        self.assertIn("10 minutes", self.app.button(key="run_research").proto.help)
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
        self._enter_sample_scope()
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
                lambda: self._team_size().set_value(12),
                lambda: self._choice("News window").select(90),
                self._allow_follow_up,
                lambda: self._choice("What would you like to understand?").select("strategy"),
                lambda: self.app.checkbox(key="scope_0_emerging_market").check(),
                lambda: self.app.checkbox(key="scope_0_complex_pricing").check(),
                lambda: self.app.checkbox(key="scope_0_multiple_markets").check(),
                lambda: self.app.checkbox(key="scope_0_detailed_recommendations").check(),
                lambda: self._choice("Maximum allowed depth").select("tavily"),
                # Same ceiling and executed mode as Auto, distinct manual request.
                lambda: self._choice("Research depth").select("tavily"),
                lambda: self._choice("Research depth").select("openai"),
                lambda: self._choice("Research depth").select("deepagents"),
            ],
            3,
        ):
            change()
            self._submit()
            self.assertEqual(self.live.call_count, i)

    def test_reuse_is_session_local_and_partial_or_failed_runs_allow_retry(self):
        self._enter_sample_scope()
        self.live.side_effect = self._live_report
        self._submit()
        other = AppTest.from_file(str(APP), default_timeout=8).run()
        self._enter_sample_scope(other)
        other.button(key="run_research").click().run()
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

    def test_baseline_only_result_stays_readable_and_retries_on_explicit_submit(self):
        self.app.text_input[0].set_value("CrowdStrike")
        request = ResearchRequest(company="CrowdStrike", industry="", audience="", region="")
        report = self._live_report(request, "auto", None, partial=True)
        report.baseline = Profile(candidate=Candidate(name=request.company, reason="Target"))
        report.profiles = []
        report.usage.model_calls = 1
        self.live.return_value = report
        self._submit()
        self.assertFalse(self.app.status)
        self.assertIn("add a product category", self.app.warning[0].value)
        self.assertNotIn("Auto chose", self.html())
        self.assertNotIn("recent_live", self.app.session_state)
        self.app.run()
        self.live.assert_called_once()
        self.assertIn("compare CrowdStrike with alternatives?", self.html())
        self.assertIn("Partial results", self.app.warning[0].value)
        self.assertEqual(len(self.app.download_button), 2)
        displayed = self.app.session_state.briefing
        self.assertEqual(displayed, report)
        self.assertEqual(displayed.usage.model_calls, 1)
        self.assertIn("Partial results", render_markdown(displayed))
        self.live.side_effect = self._live_report
        self._submit()
        self.assertFalse(self.app.status)
        self.assertTrue(self.app.session_state.briefing.profiles)
        self.assertFalse(self.app.warning)
        self._submit()
        self.assertEqual(self.live.call_count, 2)
        self.assertTrue(self.app.session_state.reused)

    def test_stale_empty_or_partial_cache_never_suppresses_new_research(self):
        self._enter_sample_scope()
        self.live.side_effect = self._live_report
        self._submit()
        expiry, complete = self.app.session_state.recent_live
        for stale in (
            complete.model_copy(update={"profiles": []}),
            self._live_report(ASANA, "auto", None, partial=True),
        ):
            self.app.session_state.recent_live = (expiry, stale)
            self._submit()
            self.assertFalse(self.app.session_state.reused)
            self.assertFalse(self.app.status)
            self.assertTrue(self.app.session_state.briefing.profiles)
        self.assertEqual(self.live.call_count, 3)

    def test_auto_discloses_escalation_and_respects_zero_model_choice(self):
        mode = self._choice("Research depth")
        self.assertEqual(mode.options, ["Auto", "Quick Scan", "Standard Research", "Deep Research"])
        self.assertEqual(mode.value, "auto")
        self.assertEqual(self._choice("Maximum allowed depth").value, "openai")
        self.assertEqual(
            self._choice("What would you like to understand?").options,
            [
                "Who are my competitors?",
                "How do products and prices compare?",
                "Should we enter this market?",
                "How should we respond to competitors?",
                "What has changed recently?",
            ],
        )
        for text in (
            "15 basic searches",
            "including optional follow-up",
            "model-assisted discovery",
            "Standard Research",
            "OpenAI",
            "2 model calls",
        ):
            self.assertIn(text, self._caption())
        self.assertNotIn("retry discovery", self._caption())
        self._choice("Maximum allowed depth").select("deepagents").run()
        self.assertEqual(self._choice("Research depth").value, "auto")
        self.assertIn("If no competitors are verified and enough budget remains", self._caption())
        self.assertIn("retry discovery even when “Search once more for gaps” is off", self._caption())
        self.assertIn("25 basic searches", self._caption())
        self.assertIn(f"{DEEP_MODEL_LIMIT} model calls", self._caption())
        self.assertIn(f"{DEEP_TOOL_LIMIT} tool calls", self._caption())
        self._choice("Maximum allowed depth").select("tavily").run()
        self._choice("Research depth").select("openai").run()
        self.assertNotIn("Maximum allowed depth", [field.label for field in self.app.selectbox])
        self.assertNotIn("Auto can escalate", self._caption())
        self.assertNotIn("retry discovery", self._caption())
        self.assertIn("6 model calls", self._caption())
        self._choice("Research depth").select("auto").run()
        self.assertIn("8 basic searches", self._caption())
        self.assertIn("prioritizes product evidence", self._caption())
        self.assertNotIn("model-assisted discovery", self._caption())
        self.assertIn("0 model calls", self._caption())
        self.assertIn("No data goes to OpenAI", self._caption())
        self._enter_sample_scope()
        self.live.assert_not_called()
        self.live.side_effect = self._live_report
        self._choice("What would you like to understand?").select("market_entry")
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
        self.assertIn("Who would Asana compete with in this market?", self.html())
        self.assertNotIn("Requested Auto", self.html())
        self._developer()
        for output in (self.html() + " ".join(item.value for item in self.app.text), render_markdown(report)):
            self.assertIn("Requested Auto · Maximum Quick Scan · Executed Quick Scan", output)
            self.assertIn("Market entry", output)
            self.assertIn(report.routing.reasons[0], output)

    def _metered_report(self, req, mode, progress, *, control):
        result = self._live_report(req, mode, progress, control=control)
        result.usage.metrics = control.metrics(set(), result.usage.searches, result.usage.model_calls)
        return result

    def test_search_provider_pins_requests_labels_and_report_reuse(self):
        self._developer()
        self.live.side_effect = self._metered_report
        self._choice("Maximum allowed depth").select("tavily").run()
        self._choice("Search provider").select("exa").run()
        self.assertIn("Exa receives search terms for up to 8 searches", self._caption())
        self.assertIn("0 model calls", self._caption())
        self.assertNotIn("Tavily", self._caption())
        self.assertEqual(self.app.slider[0].label, "Maximum Exa searches")
        self._enter_sample_scope()
        self.live.assert_not_called()
        with patch("streamlit.download_button") as download:
            self._submit()
            names = [call.args[2] for call in download.call_args_list]
            self.assertEqual(
                names, [f"marketlens-asana-auto-exa-{date.today()}.{ext}" for ext in ("md", "json")]
            )
        self._submit()
        self.live.assert_called_once()
        self.assertEqual(self.live.call_args.kwargs["control"].policy.search_provider, "exa")
        self.assertTrue(self.app.session_state.reused)
        self.assertIn("Exa · Source excerpts", self.html())
        self._choice("Search provider").select("tavily").run()
        self.assertIn("Exa searches", self.html())
        self._submit()
        self.assertEqual(self.live.call_count, 2)
        self.assertEqual(self.live.call_args.kwargs["control"].policy.search_provider, "tavily")
        self.assertIn("Tavily searches", self.html())

    def test_search_rate_does_not_transfer_to_another_provider(self):
        self._choice("Search provider").select("exa").run()
        self._choice("Research depth").select("deepagents").run()
        self.assertIn("Exa receives search terms for up to 25 searches", self._caption())
        self.assertIn("OpenAI", self._caption())
        self.assertNotIn("USD per Exa search", [f.label for f in self.app.number_input])
        with patch("marketlens.workflow.dotenv_values", return_value={}):
            save_billing_settings(self.app, {"USD per Exa search": 0.011})
        self._enter_sample_scope()
        self.live.side_effect = self._metered_report
        self._submit()
        self.assertIn("Deep Agents · Exa + OpenAI", self.html())
        policy = self.live.call_args.kwargs["control"].policy
        self.assertEqual(policy.search_provider, "exa")
        self.assertEqual(str(policy.search_usd), "0.011")
        self._choice("Search provider").select("tavily").run()
        self.assertNotIn("USD per basic search", [f.label for f in self.app.number_input])
        self.live.assert_called_once()
        self._submit()
        self.assertEqual(self.live.call_count, 2)
        self.assertIsNone(self.live.call_args.kwargs["control"].policy.search_usd)

    def test_search_limit_updates_before_submit_and_participates_in_reuse(self):
        self.live.side_effect = self._live_report
        slider = self.app.slider[0]
        self.assertEqual((slider.proto.min, slider.proto.max, slider.value), (3, 15, 15))
        slider.set_value(5).run()
        self.assertIn("5 basic searches", self._caption())
        self.assertIn("Standard Research maximum 15", self._caption())
        self._choice("Maximum allowed depth").select("tavily").run()
        self.assertEqual(self.app.slider[0].value, 8)
        self._choice("Maximum allowed depth").select("openai").run()
        self.assertEqual(self.app.slider[0].value, 5)
        self._enter_sample_scope()
        self.live.assert_not_called()
        self._submit()
        self._submit()
        self.live.assert_called_once()
        self.assertEqual(self.live.call_args.kwargs["control"].policy.search_limit, 5)
        self.app.slider[0].set_value(3).run()
        self._submit()
        self._submit(refresh=True)
        self.assertEqual(self.live.call_count, 3)
        self.assertEqual(self.live.call_args.kwargs["control"].policy.search_limit, 3)
        self.assertIn("| Tavily searches | 3 | 3 |", render_markdown(self.app.session_state.briefing))

    def test_routing_explains_partial_fallback_and_escapes_evidence(self):
        self._choice("Maximum allowed depth").select("deepagents").run()
        self._enter_sample_scope()
        brief = self._live_report(
            ASANA.model_copy(update={"max_depth": "deepagents"}), "auto", None, partial=True
        )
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
        self.assertNotIn("Provisional score", self.html())
        self.assertIn(brief.routing.gaps[0], [t.value for t in self.app.text])
        self._developer()
        for output in (self.html(), render_markdown(restored)):
            for text in (
                "Requested Auto · Maximum Deep Research · Executed Quick Scan",
                "2 OpenAI model requests",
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
        self._enter_sample_scope()
        brief = self._live_report(ASANA, "auto", None)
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
        self._developer()
        self._enter_sample_scope()
        self.live.side_effect = self._live_report
        for mode in ["tavily", "openai"]:
            self._choice("Research depth").select(mode)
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
        self.assertNotIn("Discovery notes", self.html())
        self.assertNotIn("Unclassified", render_markdown(self.sample))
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
        self.app.button(key="run_research").click().run()
        self.assertFalse(self.app.exception)
        self.assertNotIn("Collecting evidence", [item.value for item in self.app.text])
        self._developer()
        self.assertIn("Partial data", [item.value for item in self.app.text])
        self.app.button(key="switch_workspace").click().run()
        self.app.run()
        self.assertIn("New findings", self.html())
        self.assertEqual(self.app.session_state.briefing.request.company, "Test company")
        self.assertEqual(self.app.session_state.briefing.mode, "tavily")
        next(b for b in self.app.button if b.label == "View offline sample").click().run()
        self.assertIn("Offline sample", self.html())
        self.live.assert_called_once()

    def test_deep_agents_is_explicit_and_offline_controls_stay_local(self):
        mode_field = self._choice("Research depth")
        mode_field.select("deepagents").run()
        self._enter_sample_scope()
        self.assertIn("Deep Research can delegate to specialists", mode_field.proto.help)
        caption = " ".join(item.value for item in self.app.caption)
        self.assertIn(f"{DEEP_TURN_LIMIT} turns per agent loop", caption)
        self.assertIn(f"{DEEP_MODEL_LIMIT} model calls", caption)
        self.assertIn(f"{DEEP_TOOL_LIMIT} tool calls", caption)
        self.live.assert_not_called()
        self.assertIn("Offline sample", self.html())

        def research(req, mode, progress, *, control):
            progress("Reviewing evidence")
            return self.sample.model_copy(update={"request": req, "mode": mode})

        self.live.side_effect = research
        self.app.button(key="run_research").click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.live.call_args.kwargs["mode"], "deepagents")
        self.assertNotIn("Reviewing evidence", [t.value for t in self.app.text])
        self.assertIn("Deep Agents", self.html())
        self.assertIn("Deep Agents", render_markdown(self.app.session_state.briefing))
        self.app.run()
        next(b for b in self.app.button if b.label == "View offline sample").click().run()
        self.assertIn("Offline sample", self.html())
        self.live.assert_called_once()

    def test_run_activity_is_separate_from_evidence_and_exports(self):
        self._developer()
        self._enter_sample_scope()
        usage = AgentUsage(
            model_calls=11,
            searches=6,
            search_limit=10,
            tool_calls=8,
            notes=3,
            delegations={"competitor-discovery": 1, "company-research": 2},
        )
        brief = self.sample.model_copy(
            update={
                "mode": "deepagents",
                "usage": usage,
                "request": ASANA.model_copy(update={"max_depth": "deepagents"}),
            }
        )
        self.live.return_value = brief
        self._choice("Research depth").select("deepagents")
        self.app.button(key="run_research").click().run()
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
        self._developer()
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
            self._choice("Research depth").select("deepagents")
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
        self._developer()
        self._enter_sample_scope()
        self.live.side_effect = self._live_report
        self._submit()
        cached = self.app.session_state.recent_live
        archived = self._live_report(ASANA, "auto", None)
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
        self._developer()
        demo = Mock(side_effect=RuntimeError("private-replay-exception"))
        with patch.dict("sys.modules", {"marketlens.replay": SimpleNamespace(run_demo=demo)}):
            next(b for b in self.app.button if b.label == "Replay Deep Agents").click().run()
        self.assertFalse(self.app.exception)
        self.assertTrue(self.app.error)
        self.assertIn("Offline sample", self.html())
        self.assertNotIn("private-replay-exception", str(self.app.main))
        self.live.assert_not_called()

    def test_optional_scope_and_search_budget(self):
        self._enter_sample_scope()
        self.live.side_effect = self._live_report
        self._team_size().set_value(15)
        self.app.text_input[4].set_value("Calendar sync")
        self._allow_follow_up()
        self.live.assert_not_called()
        self.app.button(key="run_research").click().run()
        self.assertFalse(self.app.exception)
        self.live.assert_called_once()
        req = self.live.call_args.args[0]
        self.assertEqual((req.seats, req.capability, req.follow_up), (15, "Calendar sync", True))
        caption = " ".join(item.value for item in self.app.caption)
        for value in ("15 basic", "including optional follow-up", "2 model calls"):
            self.assertIn(value, caption)
        self.assertEqual(self.live.call_args.kwargs["control"].policy.search_limit, 15)

    def test_discovery_notes_and_competitor_types_match_the_export(self):
        report = self.sample.model_copy(deep=True)
        report.discovery_notes = ["Expanded search <script> | [fake](https://fake.test)"]
        report.profiles = [
            Profile(
                candidate=Candidate(
                    name=name,
                    reason="Relevant market",
                    relationship=relationship,
                    relationship_reason=f"{name} serves adjacent buyers <script>.",
                    source_ids=["s1"],
                )
            )
            for name, relationship in (("Apex", "direct"), ("Delta", "indirect"), ("Sprint", "emerging"))
        ]
        self.app.session_state.briefing = report
        self.app.run()
        self.assertFalse(self.app.exception)
        markdown = render_markdown(report)
        for output in (self.html(), markdown):
            for text in (
                "Direct competitor",
                "Indirect competitor",
                "Emerging competitor",
                "Verify buyer overlap",
                "Delta serves adjacent buyers &lt;script&gt;",
            ):
                self.assertIn(text, output)
            self.assertNotIn("<script>", output)
            self.assertNotIn("Switching from Asana", output)
        self.assertIn("Check where buyers consider Delta", self.html())
        self.assertIn("Check where buyers consider Sprint", self.html())
        self.assertNotIn("Discovery notes", self.html())
        self.assertNotIn("Expanded search", self.html())
        self.assertIn("Discovery notes", markdown)
        self.assertIn("Expanded search &lt;script&gt;", markdown)
        self._developer()
        self.assertIn("Discovery notes", [e.label for e in self.app.expander])
        self.assertIn(report.discovery_notes[0], [t.value for t in self.app.text])
        self.assertNotIn("<script>", self.html())
        self.assertNotIn("https://fake.test", markdown)
        self.assertIn(r"\| \[fake\]", markdown)
        self.live.assert_not_called()

    def test_potential_competitors_are_context_until_buyers_confirm_overlap(self):
        report = self.sample.model_copy(deep=True)
        report.profiles[0].candidate = Candidate(
            name="Northwind", relationship="potential", reason="Same category.", source_ids=["s1"]
        )
        self.app.session_state.briefing = report
        self.app.run()
        self.assertFalse(self.app.exception)
        for output in (self.html(), render_markdown(report)):
            self.assertIn("Potential competitor", output)
            self.assertIn("lack an explicit comparison", output)
            self.assertIn("Verify buyer overlap", output)
            self.assertNotIn("Switching from Asana", output)
        self.assertIn("Check where buyers consider Northwind", self.html())
        self.assertNotIn("Why teams might switch", self.html())

    def test_official_sites_use_separate_citations_for_the_target_and_each_rival(self):
        report = self.sample.model_copy(deep=True)
        report.baseline = Profile(candidate=Candidate(name="Asana", reason="Target"))
        report.profiles[0].candidate.name = "Apex"
        for profile, domain in ((report.baseline, "asana.test"), (report.profiles[0], "apex.test")):
            site = Source(
                id=f"d{len(report.sources)}", kind="discovery", title="Company", url=f"https://{domain}/"
            )
            report.sources.append(site)
            profile.candidate.domain = domain
            profile.candidate.domain_source_ids = [site.id]
        self.app.session_state.briefing = report
        self.app.run()
        self.assertFalse(self.app.exception)
        page = self.html()
        markdown = render_markdown(report)
        for n, domain in enumerate(("asana.test", "apex.test"), 2):
            self.assertIn(f"Official site</h3>{domain}", page)
            self.assertIn(f'{domain} <sup><a href="https://{domain}/"', page)
            self.assertIn(f"{domain} [{n}](https://{domain}/)", markdown)
        report.profiles[0].candidate.domain_source_ids.clear()
        self.assertNotIn("**Apex**", render_markdown(report).split("### Official sites")[1].split("##")[0])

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
            candidate=Candidate(name="Asana", domain="example.org", reason="Target company"),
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
        page, md = self.html(), render_markdown(b)
        self.assertIn("weak evidence", page.lower())
        self.assertIn("weak evidence", md)
        for question in QUESTIONS:
            self.assertEqual(md.count(question), 1)
        self.assertLess(md.index(QUESTIONS[0]), md.index(QUESTIONS[1]))
        self.assertLess(md.index(QUESTIONS[1]), md.index(QUESTIONS[2]))
        self.assertIn("Inferences", md)
        self.assertIn("unranked baseline", md.lower())
        comparison = page.split('aria-label="Side-by-side comparison"')[1].split("</table>")[0]
        self.assertLess(comparison.index("Asana"), comparison.index("A &lt;script&gt;"))
        self.assertIn("Baseline", comparison)
        self.assertIn("Plan terms · Original offers", page)
        self.assertIn("Why teams might switch", page)
        for output in (page, md):
            for text in (
                "USD",
                "Annual",
                "Limited offer",
                "Partial parity",
                "Calendar support",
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

    def test_saved_tavily_run_opens_the_briefing_in_one_click_offline(self):
        self._developer()
        next(b for b in self.app.button if b.label == "View saved Tavily run").click().run()
        self.assertFalse(self.app.exception)
        self.assertIn("Archive · Saved Tavily run · No API usage", self.html())
        self.assertIn('aria-label="Side-by-side comparison"', self.html())
        self.assertIn("Supporting evidence", self.html())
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
        self.assertIn("Target baseline unavailable", self.html())
        self.assertNotIn("Switching from", self.html())
        self.assertNotIn("Annual cost for", self.html())

    def test_empty_input_does_not_consume_credits(self):
        self.app.text_input[0].set_value("   ")
        self.app.button(key="run_research").click().run()
        self.assertTrue(self.app.error)
        self.live.assert_not_called()

    def test_empty_shortlist_guidance_depends_on_the_scope_rather_than_the_brand(self):
        for industry, suggestion in (("", "add a product category or market"), ("software", "task buyers")):
            messages = set()
            for company in ("EnterpriseDB", "Databricks", "Blitzy", "Northwind"):
                request = ResearchRequest(company=company, industry=industry)
                self.app.session_state.briefing = self.sample.model_copy(
                    update={"request": request, "profiles": [], "sources": []}
                )
                self.app.run()
                self.assertFalse(self.app.exception)
                messages.add(self.app.info[0].value)
            self.assertEqual(len(messages), 1)
            self.assertIn(suggestion, messages.pop())
        self.live.assert_not_called()

    def test_empty_shortlist_points_to_cited_category_evidence_as_inert_text(self):
        category = "Industrial pumps <script> [link](https://fake.test)"
        site = Source(
            id="target", title="Northwind", excerpt=category, url="https://northwind.test/", kind="discovery"
        )
        report = self.sample.model_copy(
            update={
                "request": ResearchRequest(company="Northwind"),
                "profiles": [],
                "baseline": Profile(
                    candidate=Candidate(name="Northwind", reason="Target", source_ids=[site.id])
                ),
                "sources": [site],
                "inferred_category": category,
            }
        )
        self.app.session_state.briefing = Briefing.model_validate_json(report.model_dump_json())
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertIn("Check the inferred category", self.app.info[0].value)
        self.assertNotIn("fake.test", self.app.info[0].value)
        evidence = self.html().split("Category evidence · ", 1)[1].split("</div>", 1)[0]
        self.assertIn("Industrial pumps &lt;script&gt;", evidence)
        self.assertIn('href="https://northwind.test/"', evidence)
        self.assertNotIn('href="https://fake.test', self.html())
        self.live.assert_not_called()

    def test_failure_preserves_last_report_for_explicit_restore_and_hides_internal_errors(self):
        self._enter_sample_scope()
        self.live.side_effect = RuntimeError("private-provider-error")
        self._choice("Research depth").select("openai")
        self.app.button(key="run_research").click().run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.live.call_args.kwargs["mode"], "openai")
        self.assertTrue(self.app.error)
        self.assertNotIn("Offline sample", self.html())
        self.assertFalse(self.app.download_button)
        self.assertNotIn("private-provider-error", str(self.app.main))
        next(b for b in self.app.button if b.label == "Show previous briefing").click().run()
        self.assertFalse(self.app.error)
        self.assertIn("Offline sample", self.html())
        self.assertEqual(len(self.app.download_button), 2)
        self.live.assert_called_once()

    def test_stopped_celonis_request_survives_reruns_and_only_retries_on_submit(self):
        scope = ["Celonis", "Process intelligence tool", "Enterprise Customers", "United States"]
        for field, value in zip(self.app.text_input, scope, strict=False):
            field.set_value(value)
        message = "Tavily denied access. Check the API key and project permissions."
        self.live.side_effect = ResearchError(message)
        self._submit()
        for _ in range(2):
            self.assertIn("No briefing for Celonis", self.html())
            self.assertNotIn("Asana", self.html())
            self.assertNotIn("Offline sample", self.html())
            self.assertEqual(self.app.error[0].value, message)
            self.assertIn("0 search attempts", self._caption())
            self.assertFalse(self.app.download_button)
            self.assertEqual([field.value for field in self.app.text_input][:4], scope)
            self.live.assert_called_once()
            self.app.run()
        self.assertTrue(next(b for b in self.app.button if b.label == "Use this scope").disabled)
        self.live.side_effect = self._live_report
        self._submit()
        self.assertEqual(self.live.call_count, 2)
        self.assertFalse(self.app.error)
        self.assertIn("Celonis vs. competitors", self.html())
        self.assertNotIn("Asana", self.html())
        self.assertEqual(len(self.app.download_button), 2)
        self.assertNotIn("failed_research", self.app.session_state)

    def test_wrong_company_result_is_never_published_or_cached(self):
        self.app.text_input[0].set_value("Celonis")
        self.live.return_value = self._live_report(ASANA, "auto", None)
        self._submit()
        self.assertIn("did not match", self.app.error[0].value)
        self.assertNotIn("Asana", self.html())
        self.assertFalse(self.app.download_button)
        self.assertNotIn("recent_live", self.app.session_state)
        next(b for b in self.app.button if b.label == "View offline sample").click().run()
        self.assertIn("Offline sample", self.html())
        self.assertFalse(self.app.error)
        self.live.assert_called_once()

    def test_rejected_private_input_is_not_echoed_in_failure_heading(self):
        self.app.text_input[0].set_value("sk-private-fake-key")
        self.live.side_effect = ResearchError("Use public company and market terms only.")
        self._submit()
        self.assertIn("No briefing available", self.html())
        self.assertNotIn("sk-private", self.html())


class SampleTests(unittest.TestCase):
    def test_reader_has_four_evidence_sections_then_optional_feedback(self):
        app = AppTest.from_file(str(APP), default_timeout=12).run()
        self.assertFalse(app.exception)
        self.assertEqual([p.proto.popover.label for p in app.get("popover")], ["Export", "New research"])
        self.assertEqual(
            [e.label for e in app.container(key="evidence").expander],
            [
                "Competitive landscape and ranking",
                "News from the last 30 days",
                "Methods and assumptions",
                "Source register · 14",
            ],
        )
        self.assertEqual(app.button(key="switch_workspace").label, "Developer workspace")
        self.assertFalse(any(t.key == "developer_workspace" for t in app.toggle))
        self.assertFalse(any(b.label.startswith("Replay") for b in app.button))
        self.assertEqual(
            [item.label for item in app.segmented_control], ["Did this help you decide what to do next?"]
        )
        page = " ".join(h.value for h in app.html)
        self.assertLess(page.index("How the plans compare"), page.index("Supporting evidence"))
        for stale in ("Evaluate this briefing", "Research details", "Original comparison, plan terms"):
            self.assertNotIn(stale, page)

    def test_both_workspaces_preserve_the_original_downloads(self):
        app = AppTest.from_file(str(APP), default_timeout=12).run()
        for filename, mode in (
            ("asana", "sample"),
            ("asana-tavily", "tavily"),
            ("asana-auto", "auto-replay"),
            ("asana-deep-replay", "deepagents-replay"),
        ):
            sample = APP.parent / "samples" / filename
            brief = Briefing.model_validate_json(sample.with_suffix(".json").read_bytes())
            original_json = brief.model_dump_json(indent=2)
            app.session_state.briefing = brief
            app.session_state.snapshot = filename == "asana-tavily"
            for developer in (True, False):
                with (
                    self.subTest(sample=filename, developer=developer),
                    patch("streamlit.download_button") as save,
                ):
                    app.button(key="switch_workspace").click().run()
                    self.assertFalse(app.exception)
                    self.assertEqual(
                        app.button(key="switch_workspace").label,
                        "Back to briefing" if developer else "Developer workspace",
                    )
                    stem = f"marketlens-asana-{mode}-{brief.as_of}"
                    self.assertEqual(
                        [call.args for call in save.call_args_list],
                        [
                            (
                                "Download briefing",
                                sample.with_suffix(".md").read_text(),
                                f"{stem}.md",
                                "text/markdown",
                            ),
                            (
                                "Download data",
                                original_json,
                                f"{stem}.json",
                                "application/json",
                            ),
                        ],
                    )
                    self.assertTrue(all(c.kwargs["on_click"] == "ignore" for c in save.call_args_list))
                    self.assertNotIn("Examples", [p.proto.popover.label for p in app.get("popover")])

    def test_archived_auto_runs_the_graph_without_provider_access(self):
        with (
            patch("marketlens.workflow.dotenv_values") as dotenv,
            patch("marketlens.workflow.TavilyResearch") as tavily,
            patch("marketlens.workflow.ModelAnalyst") as analyst,
        ):
            app = AppTest.from_file(str(APP), default_timeout=20).run()
            app.button(key="switch_workspace").click().run()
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

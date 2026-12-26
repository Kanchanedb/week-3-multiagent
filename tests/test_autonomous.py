"""Offline SDK integration. Every success here is scripted, never a live accuracy claim."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch

from langchain_core.messages import AIMessage, ToolMessage

from marketlens.autonomous import COMPARE, DISCOVER, RESEARCH, DeepSession, Job
from marketlens.guard import Halt, RunLimits, ScopedModel
from marketlens.models import (
    DEEP_MODEL_LIMIT,
    DEEP_TOOL_LIMIT,
    DEEP_TURN_LIMIT,
    QUESTIONS,
    Briefing,
    ResearchRequest,
)
from marketlens.replay import ArchivedSearch, ScriptedModel, run_demo
from marketlens.report import render_markdown
from marketlens.search import TavilyResearch
from marketlens.workflow import ResearchError, load_sample, run_research


class Adversary(ScriptedModel):
    behavior: str

    def next_calls(self, messages, names):
        if self.behavior in ("execute", "read_file", "write_file"):
            return [(self.behavior, {"file_path": "/.env", "command": "hidden"})]
        if self.behavior == "rogue":
            return [("task", {"subagent_type": "general-purpose", "description": "Unrelated work."})]
        if self.behavior == "loop":
            return [("write_todos", {"todos": [{"content": "Plan", "status": "pending"}]})]
        if self.behavior == "tool_limit":
            return [("write_todos", {"todos": []})] * (DEEP_TOOL_LIMIT + 1)
        if self.behavior == "repeat" and any(
            isinstance(m, ToolMessage) and "slot already used" in m.content for m in messages
        ):
            return []
        actions = super().next_calls(messages, names)
        if self.behavior == "repeat" and "search_features" in names and "read_source" in dict(actions):
            return [("search_features", {"query": "another angle"})]
        if self.behavior == "fabricate" and "submit_comparison" in dict(actions):
            pointers = dict(actions)["submit_comparison"]
            pointers["baseline_feature_id"] = pointers["rival_feature_id"]
            pointers["news_id"] = "injected"
        if self.behavior == "child_escape" and "search_features" in names:
            return [("read_file", {"file_path": "/.env"}), *actions]
        if (
            self.behavior == "gaps"
            and "suggest_follow_up" in names
            and not actions
            and not any(isinstance(m, ToolMessage) and m.name == "suggest_follow_up" for m in messages)
        ):
            return [("suggest_follow_up", {"kind": "pricing", "query": "renewal rate schedule"})]
        return actions


class DeepAgentTests(TestCase):
    def setUp(self):
        self.saved = load_sample()
        self.search = ArchivedSearch(self.saved)

    def execute(self, behavior):
        return run_research(
            self.saved.request,
            "deepagents",
            research=self.search,
            as_of=self.saved.as_of,
            deep_model=Adversary(behavior=behavior),
        )

    def test_replay_is_repeatable_real_delegation_offline_with_cited_exports(self):
        progress = []
        with (
            patch("marketlens.workflow.dotenv_values") as read_keys,
            patch("marketlens.search.TavilyClient") as web,
            patch("httpx.Client.send") as chat,
        ):
            result = run_demo(progress.append)
            self.assertEqual(result, run_demo())
        for external in (read_keys, web, chat):
            external.assert_not_called()
        self.assertTrue(result.usage.simulated)
        self.assertEqual(result.usage.delegations, {DISCOVER: 1, RESEARCH: 4, COMPARE: 1})
        self.assertEqual(
            (result.usage.searches, result.usage.model_calls, result.usage.tool_calls, result.usage.notes),
            (14, 17, 30, 4),
        )
        self.assertEqual(len(progress), 4)
        self.assertEqual(result.baseline.candidate.name, "Asana")
        self.assertEqual([p.candidate.name for p in result.profiles], ["ClickUp", "monday.com", "Wrike"])
        self.assertTrue(all(p.advantage and p.limitation for p in result.profiles))
        self.assertTrue(all(p.features and p.pricing for p in [result.baseline, *result.profiles]))
        self.assertEqual(result.baseline.terms.plan, "Starter")
        self.assertIn("comparison specialist selected", result.methodology)
        serialized = result.model_dump_json()
        self.assertEqual(Briefing.model_validate_json(serialized), result)
        self.assertNotIn("Check the buyer workflow.", serialized)
        markdown = render_markdown(result)
        self.assertIn("Simulated activity", markdown)
        for question in QUESTIONS:
            self.assertEqual(markdown.count(question), 1)
        self.assertIn("https://asana.com/pricing", markdown)

    def test_real_sdk_rejects_files_shell_rogue_specialists_and_excessive_batches(self):
        for behavior in ("read_file", "write_file", "execute", "rogue", "loop", "tool_limit"):
            with self.subTest(behavior=behavior):
                with self.assertRaises(ResearchError) as error:
                    self.execute(behavior)
                self.assertRegex(str(error.exception), r"unauthorized|delegation|6-turn limit|tool budget")
                self.assertNotIn(".env", str(error.exception))
        self.assertEqual(self.search.attempts, 0)

    def test_invalid_specialist_call_blocks_entire_batch_and_keeps_discovery(self):
        result = self.execute("child_escape")
        self.assertEqual(result.usage.searches, 2)
        self.assertTrue(all(s.kind == "discovery" for s in result.sources))
        self.assertIn("unauthorized", " ".join(result.warnings))
        self.assertNotIn(COMPARE, result.usage.delegations)

    def test_cannot_relabel_cross_company_evidence_or_make_up_news(self):
        result = self.execute("fabricate")
        self.assertIn("unsupported comparison", " ".join(result.warnings))
        self.assertIn("rules-based decision", " ".join(result.warnings))
        self.assertNotIn("injected", result.model_dump_json())

    def test_bootstrap_rejects_sensitive_inputs_before_dispatch(self):
        provider = TavilyResearch("sensitive-provider-value")
        with patch.object(ScriptedModel, "_generate") as model, self.assertRaises(ResearchError):
            run_research(
                ResearchRequest(company="sensitive-provider-value"),
                mode="deepagents",
                deep_model=ScriptedModel(),
                research=provider,
            )
        model.assert_not_called()
        self.assertEqual(provider.attempts, 0)

    def test_missing_openai_key_stops_before_tavily(self):
        with (
            patch.dict("os.environ", {}, clear=True),
            patch("marketlens.workflow.dotenv_values", return_value={}),
            self.assertRaisesRegex(ResearchError, "OPENAI_API_KEY"),
        ):
            run_research(self.saved.request, "deepagents", research=self.search)
        self.assertEqual(self.search.attempts, 0)

    def test_source_ids_and_notes_are_local_to_the_assignment(self):
        session = DeepSession(self.search, ScriptedModel())
        req = self.saved.request
        other = DeepSession(self.search, ScriptedModel())
        for run, company in [
            (session, self.saved.baseline),
            (session, self.saved.profiles[0]),
            (other, self.saved.baseline),
        ]:
            job = Job(run, RESEARCH, req, company.candidate)
            job.sources = {s.id: s for s in self.saved.sources if s.title.startswith(company.candidate.name)}
            read, save, note = job.common_tools()
            self.assertEqual(note.invoke({}), "null")
            self.assertIn("Unknown", read.invoke({"source_id": "file:///.env"}))
            if run is session and company is self.saved.baseline:
                self.assertIn("Gantt", read.invoke({"source_id": "asana-gantt"}))
                save.invoke({"source_id": "asana-gantt", "text": "private"})
                self.assertIn("private", note.invoke({}))
            if company is not self.saved.baseline:
                self.assertIn("Unknown", read.invoke({"source_id": "asana-gantt"}))
                save.invoke({"source_id": "asana-gantt", "text": "untrusted"})
                self.assertEqual(note.invoke({}), "null")

    def test_duplicate_queries_cannot_spend_follow_up_slots(self):
        result = self.execute("repeat")
        self.assertEqual(result.usage.searches, 14)
        self.assertIn("repeated search", " ".join(result.warnings))
        self.assertIn(COMPARE, result.usage.delegations)
        self.assertNotIn("model failure", " ".join(result.warnings))

    def test_delegated_gap_proposal_requires_opt_in_and_a_matching_gap(self):
        def replies(query, topic, **kwargs):
            if "competitor comparisons" in query:
                site = "buyer" if query.endswith("direct alternatives") else "guide"
                return {
                    "results": [
                        {
                            "url": f"https://{site}.test/{name}",
                            "title": f"Asana vs {name}",
                            "content": f"{name} supports project management for small teams in the United States.",
                        }
                        for name in ("ClickUp", "Trello", "Wrike")
                    ]
                }
            if query.endswith("annual billing"):
                raise TimeoutError("private diagnostic")
            if query.endswith("renewal rate schedule"):
                domain = kwargs["include_domains"][0]
                return {
                    "results": [
                        {
                            "url": f"https://{domain}/pricing",
                            "title": "Annual plan",
                            "content": "Annual USD 14 per user per month billed annually.",
                        }
                    ]
                }
            return {"results": []}

        for enabled in (False, True):
            req = ResearchRequest(follow_up=enabled)
            adapter = TavilyResearch("offline-test", follow_up=enabled)
            with patch("marketlens.search.TavilyClient.search", side_effect=replies) as requests:
                result = run_research(
                    req, "deepagents", research=adapter, deep_model=Adversary(behavior="gaps")
                )
            queries = [c.kwargs["query"] for c in requests.call_args_list]
            retries = [q for q in queries if q.endswith("renewal rate schedule")]
            self.assertEqual(len(set(retries)), 4 if enabled else 0)
            self.assertEqual(len(queries), 18 if enabled else 14)
            self.assertEqual(len(queries), adapter.attempts)
            self.assertEqual(result.usage.searches, len(queries))
            self.assertEqual(result.usage.search_limit, 25)
            self.assertTrue(all(bool(p.pricing) == enabled for p in [result.baseline, *result.profiles]))
            self.assertIn("search failed", " ".join(result.warnings))
            self.assertNotIn("private diagnostic", result.model_dump_json())

    def test_graph_selects_gap_even_when_model_requests_another_kind(self):
        session = DeepSession(self.search, ScriptedModel())
        company = self.saved.baseline.candidate
        session.suggestions[company.name] = ("pricing", "new price")
        req = self.saved.request.model_copy(update={"follow_up": True})
        with patch.object(self.search, "scoped_search", return_value=[]) as request:
            session.follow_up(req, company, "news")
            self.assertEqual(request.call_args.args[2], "news")
            self.assertNotIn("new price", request.call_args.args)
            with self.assertRaises(Halt):
                session.follow_up(req, company, "features")
            request.assert_called_once()

    def test_stale_news_and_vendor_blog_price_rejected_in_graph(self):
        for s in self.saved.sources:
            if s.kind == "news":
                s.published = self.saved.as_of - timedelta(days=45)
            if s.kind == "pricing":
                s.url = s.url.rsplit("/", 1)[0] + "/blog/pricing"
        result = self.execute("normal")
        self.assertTrue(all(not p.news and not p.pricing for p in [result.baseline, *result.profiles]))
        self.assertFalse(any(s.kind in {"news", "pricing"} for s in result.sources))
        self.assertEqual(result.annual_costs, [])


class SharedLimitsTests(TestCase):
    def test_parallel_model_and_tool_reservations_never_overspend(self):
        for kind, limit in (("model", DEEP_MODEL_LIMIT), ("tool", DEEP_TOOL_LIMIT)):
            limits = RunLimits()

            def attempt(_, kind=kind, limits=limits):
                agent = ScopedModel(ScriptedModel(), limits, "supervisor", RESEARCH, {"write_todos"})
                try:
                    if kind == "model":
                        limits.reserve_model(agent)
                    else:
                        message = AIMessage(
                            content="", tool_calls=[{"name": "write_todos", "id": "a", "args": {}}]
                        )
                        limits.authorize(agent, message)
                except Halt:
                    return False
                return True

            with ThreadPoolExecutor(max_workers=16) as pool:
                completed = list(pool.map(attempt, range(90)))
            self.assertEqual(sum(completed), limit)
            self.assertTrue(limits.blocked)

    def test_turn_limit_is_per_agent_and_cannot_reset_on_rebinding(self):
        limits = RunLimits()
        agent = ScopedModel(ScriptedModel(), limits, "supervisor", RESEARCH, {"task"})
        for _ in range(DEEP_TURN_LIMIT):
            limits.reserve_model(agent)
        with self.assertRaises(Halt):
            limits.reserve_model(agent)
        self.assertEqual(limits.calls, DEEP_TURN_LIMIT)
        self.assertFalse(limits.blocked)

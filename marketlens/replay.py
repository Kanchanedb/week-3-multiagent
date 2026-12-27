"""Exercise the real agent graphs with the curated Asana evidence, entirely offline."""

import json
from threading import Lock

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from .autonomous import COMPARE, DISCOVER, RESEARCH
from .retrieval import capture
from .search import _rank, _terms
from .trajectory import span
from .workflow import load_sample, run_research


class ArchivedSearch:
    """A closed set of saved sources. There is no provider client or network fallback."""

    offline_only = True

    def __init__(self, saved):
        self.saved = saved
        self.limit = 14
        self.attempts = 0
        self.lock = Lock()

    def validate_scope(self, req):
        if req != self.saved.request:
            raise ValueError("The offline example has a fixed scope.")

    def discover(self, req):
        pages = self.scoped_search(req, None, "discovery", "alternatives")
        pages += self.scoped_search(req, None, "discovery", "comparisons")
        return _rank(req, pages), pages

    def gather(self, req, candidate):
        return [
            page
            for kind in ("pricing", "features", "news")
            for page in self.scoped_search(req, candidate, kind, "")
        ]

    def scoped_search(self, req, candidate, kind, query):
        self.validate_scope(req)
        subject = candidate.name if candidate else req.company
        try:
            topic = _terms(query, "", model=True) if query else ""
        except ValueError:
            topic = "[redacted]"
        with span(
            "retrieval",
            kind,
            subject=subject,
            provider="archive",
            query=topic,
            cached=False,
            page_read=False,
            attempted=False,
        ) as data:
            with self.lock:
                if self.attempts >= self.limit:
                    data["status"] = "blocked"
                    raise RuntimeError("Replay limit")
                self.attempts += 1
            pages = [s for s in self.saved.sources if s.kind == kind]
            if kind == "discovery":
                pages = [pages[0 if "alternatives" in query else 1]]
            else:
                pages = [s for s in pages if s.title.startswith(candidate.name + " ·")]
            capture(data, subject, pages)
            return pages


class ScriptedModel(BaseChatModel):
    """Issue deterministic calls through normal tool binding. No stored agent state."""

    @property
    def _llm_type(self):
        return "marketlens-replay"

    def bind_tools(self, tools, **kwargs):
        return self.bind(names=[t.name for t in tools])

    def _generate(self, messages, stop=None, run_manager=None, names=(), **kwargs):
        calls = self.next_calls(messages, names)
        result = AIMessage(
            content="" if calls else "Assignment finished.",
            tool_calls=[
                {"id": f"call_{len(messages)}_{i}", "name": name, "args": args}
                for i, (name, args) in enumerate(calls)
            ],
        )
        return ChatResult(generations=[ChatGeneration(message=result)])

    def next_calls(self, messages, names):
        receipts = {m.name: m.text for m in messages if isinstance(m, ToolMessage)}
        if "task" in names:
            scope = next(m.text for m in messages if isinstance(m, HumanMessage))
            role = next(r for r in [DISCOVER, RESEARCH, COMPARE] if f"Assigned specialist: {r}." in scope)
            if "task" in receipts:
                return []
            if role == DISCOVER and "write_todos" not in receipts:
                return [
                    (
                        "write_todos",
                        {
                            "todos": [
                                {"content": "Compare direct substitutes", "status": "in_progress"},
                                {"content": "Research each company", "status": "pending"},
                                {"content": "Assess the verified trade-offs", "status": "pending"},
                            ]
                        },
                    )
                ]
            return [
                ("task", {"subagent_type": role, "description": "Investigate the assigned buyer question."})
            ]
        if receipts:
            if "search_features" in receipts and "read_source" not in receipts:
                pages = json.loads(receipts["search_features"])
                if pages:
                    ref = pages[0]["id"]
                    return [
                        ("read_source", {"source_id": ref}),
                        ("save_note", {"source_id": ref, "text": "Check the buyer workflow."}),
                    ]
            return []
        if "search_discovery" in names:
            return [
                ("search_discovery", {"query": q}) for q in ("direct alternatives", "workflow comparison")
            ]
        topics = {
            "search_pricing": ("annual billing", "renewal rate schedule"),
            "search_features": ("workflow dependencies", "workflow availability limits"),
            "search_news": ("product releases", "press release changelog"),
        }
        available = [name for name in topics if name in names]
        if available:
            # Auto promotion exposes only one verified gap. Use a new angle for it.
            angle = 1 if len(available) == 1 else 0
            return [(name, {"query": topics[name][angle]}) for name in available]
        if "submit_comparison" in names:
            assignment = next(
                m.text
                for m in messages
                if isinstance(m, HumanMessage) and m.text.startswith("Assignment data")
            )
            data = json.loads(assignment.split("\n", 1)[1])
            lead = next((r for r in data["rivals"] if r["product"] and r["confidence"] != "weak"), None)
            if lead and data["baseline"]["product"]:
                return [
                    (
                        "submit_comparison",
                        {
                            "lead": lead["company"],
                            "rival_feature_id": lead["product"][0]["source_ids"][0],
                            "baseline_feature_id": data["baseline"]["product"][0]["source_ids"][0],
                            "news_id": lead["news"][0]["source_ids"][0] if lead["news"] else None,
                        },
                    )
                ]
        return []


def run_demo(progress=None):
    sample = load_sample()
    brief = run_research(
        sample.request,
        mode="deepagents",
        progress=progress,
        as_of=sample.as_of,
        research=ArchivedSearch(sample),
        deep_model=ScriptedModel(),
    )
    if brief.usage is None:
        raise RuntimeError("Missing replay activity")
    brief.usage.simulated = True
    brief.methodology = (
        "Offline demonstration using scripted model responses and the curated Asana "
        "source summaries. All provider activity is simulated. " + brief.methodology
    )
    return brief


def run_auto_demo(progress=None):
    """Replay the default landscape request through the same graph with a closed evidence archive."""
    sample = load_sample()
    brief = run_research(
        sample.request, progress=progress, as_of=sample.as_of, research=ArchivedSearch(sample)
    )
    if brief.usage is None or brief.usage.model_calls:
        raise RuntimeError("Unexpected Auto replay activity")
    brief.usage.simulated = True
    brief.methodology = (
        "Auto replay using the curated Asana sources. Search activity is simulated. "
        "No model was called. " + brief.methodology
    )
    return brief

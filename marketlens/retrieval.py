"""Retrieval measurements from screened sources. No source text or URLs enter the trace."""

import json
from collections import defaultdict
from hashlib import sha256

from .models import Briefing, Source
from .products import product_pattern
from .trajectory import active_trace


def _passage(page: Source) -> str:
    # Source IDs change when workers hand off results. A page read can also replace
    # a search snippet while preserving its ID. Match the actual passage instead.
    fields = (page.kind, page.url, page.title, page.excerpt, page.published)
    return sha256(json.dumps(fields, default=str).encode()).hexdigest()[:24]


def capture(data: dict, subject: str, pages: list[Source]) -> None:
    """Record safe IDs in retrieval order before downstream evidence selection."""
    if not pages:
        data["status"] = "empty"
    try:
        data["source_ids"] = [p.id for p in pages]
        data["passage_ids"] = [_passage(p) for p in pages]
        if trace := active_trace():
            trace.remember_evidence(data["passage_ids"], pages)
        if subject:
            pattern = product_pattern(subject)
            data["subject_matches"] = sum(bool(pattern.search(f"{p.title} {p.excerpt}")) for p in pages)
    except Exception:
        # An optional measurement must never change which documents the graph receives.
        data["capture_error"] = True


def profile_origin(page: Source, quote: Source) -> dict[str, str]:
    """Trace a selected sentence back to the exact search passage without storing either text."""
    return {"original": _passage(page), "quote": _passage(quote)}


def _pct(hits: int, total: int) -> float | None:
    return round(100 * hits / total, 1) if total else None


def quality(events: list[dict], brief: Briefing | None) -> dict:
    """Summarize lookup outcomes, subject mentions, and exact passage retention.

    Mentions count each appearance. Retention counts a passage once within the
    requested group, wherever it appears in the final source register. Neither
    measure requires, or implies, judgments of document relevance.
    """
    register: dict[str, list[str]] = defaultdict(list)
    lookups = [event for event in events if event["kind"] == "retrieval"]
    indexed = {e["id"]: e for e in events}
    # A target product lookup can now be used in two roles. Credit the
    # original query for an exact passage used only as a category citation.
    previews = {
        ref
        for event in lookups
        if event["name"] == "features" and indexed.get(event.get("parent"), {}).get("name") == "discover"
        for ref in event["details"].get("passage_ids", [])
    }
    if brief:
        for page in brief.sources:
            register[_passage(page)].append(page.id)
            if previews and page.kind == "discovery":
                feature = _passage(page.model_copy(update={"kind": "features"}))
                if feature in previews:
                    register[feature].append(page.id)
        for event in events:
            origin = event["details"].get("profile_origin")
            if event["name"] == "screen" and origin and origin["quote"] in register:
                register[origin["original"]].extend(register[origin["quote"]])
    retained = set(register) if brief is not None else None

    def owner(event: dict) -> str:
        # A specialist may delegate this query to a tool. Local graph paths
        # including Context page reads and targeted follow-up call search directly.
        parent = indexed.get(event.get("parent"), {})
        if parent.get("kind") == "tool":
            return parent["details"]["actor"]
        return parent.get("name", "direct")

    # Credit only the first occurrence of a retained passage within each
    # subject/topic. A direct follow-up repeating its worker's evidence gets
    # no extra credit. Resolve ties by trace start order, including cache hits.
    contributing: set[int] = set()
    if retained is not None:
        seen: dict[tuple[str, str], set[str]] = defaultdict(set)
        for event in lookups:
            prior = seen[event["subject"], event["name"]]
            details = event["details"]
            hits = retained.intersection(details.get("passage_ids", []))
            if details.get("attempted") and hits - prior:
                contributing.add(event["id"])
            prior.update(hits)

    def summarize(group: list[dict]) -> dict:
        rows = [e["details"] for e in group]
        unique = {p for row in rows for p in row.get("passage_ids", [])}
        matches = sum(row.get("subject_matches", 0) for row in rows)
        assessed = sum(len(row["source_ids"]) for row in rows if "subject_matches" in row)
        used = len(unique & retained) if retained is not None else None
        attempted = sum(bool(r.get("attempted")) for r in rows)
        added = sum(e["id"] in contributing for e in group) if retained is not None else None
        return {
            "queries": len(group),
            "attempted": attempted,
            "contributing_attempts": added,
            "contribution_pct": _pct(added, attempted) if added is not None else None,
            "page_reads": sum(bool(r.get("page_read")) for r in rows),
            "cache_hits": sum(bool(r.get("cached")) for r in rows),
            "empty": sum(e["status"] == "empty" for e in group),
            "failed": sum(e["status"] == "failed" for e in group),
            "blocked": sum(e["status"] == "blocked" for e in group),
            "unfinished": sum(e["status"] == "unfinished" for e in group),
            "capture_errors": sum(bool(r.get("capture_error")) for r in rows),
            "returned": sum(len(row.get("source_ids", [])) for row in rows),
            "subject_assessed": assessed,
            "subject_matches": matches,
            "subject_match_pct": _pct(matches, assessed),
            "unique": len(unique),
            "used": used,
            "retention_pct": _pct(used, len(unique)) if used is not None else None,
        }

    subjects: dict[str, list[dict]] = defaultdict(list)
    agents: dict[str, list[dict]] = defaultdict(list)
    # Keep company workers visible even when no calls reached a provider.
    # Group agent-owned and direct follow-up lookups separately for the same subject.
    work: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for event in events:
        if event["kind"] == "node" and event["name"] == "research":
            subjects[event["subject"]] = []
        if event["kind"] == "assignment":
            work[(event["name"], event["subject"])] = []
        if event["kind"] == "model":
            subject = "" if event["name"] == "supervisor" else event["subject"]
            work[(event["name"], subject)] = []
    queries = []
    for event in lookups:
        subject = event["subject"]
        agent = owner(event)
        subjects[subject].append(event)
        agents[agent].append(event)
        work[(agent, subject)].append(event)
        queries.append(
            {
                "event_id": event["id"],
                "subject": subject,
                "agent": agent,
                "topic": event["name"],
                "briefing_source_ids": [
                    sid for key in event["details"].get("passage_ids", []) for sid in register.get(key, [])
                ],
                **summarize([event]),
            }
        )
    workers = []
    for (actor, subject), group in sorted(work.items()):
        owned = [e for e in events if not subject or e["subject"] == subject]
        tools = [e for e in owned if e["kind"] == "tool" and e["details"]["actor"] == actor]
        workers.append(
            {
                "actor": actor,
                "subject": subject,
                "model_calls": sum(e["kind"] == "model" and e["name"] == actor for e in owned),
                "tool_calls": len(tools),
                "coalesced": sum(
                    e["details"].get("coalesced", 0)
                    for e in owned
                    if e["kind"] == "model" and e["name"] == actor
                ),
                "rejected_tools": sum(e["status"] == "rejected" for e in tools),
                "failed_tools": sum(e["status"] == "failed" for e in tools),
                **summarize(group),
            }
        )
    return {
        **summarize(lookups),
        "workers": workers,
        "by_subject": {s: summarize(group) for s, group in sorted(subjects.items())},
        "by_agent": {a: summarize(group) for a, group in sorted(agents.items())},
        "by_query": queries,
    }

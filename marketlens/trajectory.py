"""Run-local observations. Only explicitly selected evidence metadata enters the trace."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from copy import deepcopy
from datetime import UTC, datetime
from functools import wraps
from threading import Lock
from time import perf_counter_ns
from typing import Any, Self
from uuid import uuid4

from .models import DEPTHS, Briefing, ResearchRequest, Source

_active: ContextVar["Trajectory | None"] = ContextVar("marketlens_run", default=None)
_parent: ContextVar[dict | None] = ContextVar("marketlens_parent", default=None)
_PRIVATE = re.compile(
    r"(?i)\b(?:sk-|tvly-|gh[pousr]_|AKIA|bearer\b|authorization\b|password\b|"
    r"(?:api|access|secret|private)[ _-]?(?:key|token)\b)|@|://|[\x00-\x1f]"
)
MAX_EVENTS = 800


def _public(value: Any) -> Any:
    """Defense in depth for approved fields. Never pass prompts, exceptions or raw replies."""
    if isinstance(value, str):
        return "[redacted]" if _PRIVATE.search(value) else value[:640]
    if isinstance(value, (tuple, list)):
        return [_public(x) for x in value]
    if isinstance(value, dict):
        return {_public(k): _public(v) for k, v in value.copy().items() if isinstance(k, str)}
    return value if isinstance(value, (bool, int, float)) else None


def current_subject() -> str:
    return (_parent.get() or {}).get("subject", "")


def active_details() -> dict[str, Any]:
    return (_parent.get() or {}).get("details", {})


def active_trace() -> "Trajectory | None":
    return _active.get()


class Trajectory:
    """One request, including parallel children. The UI can poll while the graph is running."""

    def __init__(self, *, retain_evidence: bool = False) -> None:
        self._lock = Lock()
        # Raw screened passages are private to an opted-in local benchmark.
        # Never put these in _meta, UI snapshots, or exported traces.
        self._evidence: dict[str, dict] | None = {} if retain_evidence else None
        self._events: list[dict] = []
        self._closed = False
        self._token: Token | None = None
        self._parent_token: Token | None = None
        self._start = perf_counter_ns()
        self._meta: dict[str, Any] = {
            "schema": 1,
            "run_id": uuid4().hex,
            "started_at": datetime.now(UTC).isoformat(),
            "status": "running",
            "truncated": False,
            "checks": [],
            "retrieval": {},
        }

    def __enter__(self) -> Self:
        if self._closed or self._token is not None:
            raise ValueError("Use a fresh trajectory for each run.")
        self._token = _active.set(self)
        self._parent_token = _parent.set(None)
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self._parent_token is not None:
            _parent.reset(self._parent_token)
            self._parent_token = None
        if self._token is not None:
            _active.reset(self._token)
            self._token = None

    def _now(self) -> float:
        return round((perf_counter_ns() - self._start) / 1_000_000, 3)

    def _begin(self, kind: str, name: str, subject: str, details: dict) -> dict | None:
        with self._lock:
            if self._closed:
                return None
            if len(self._events) >= MAX_EVENTS:
                self._meta["truncated"] = True
                return None
            event = {
                "id": len(self._events) + 1,
                "parent": (_parent.get() or {}).get("id"),
                "kind": kind,
                "name": name,
                "subject": subject or current_subject(),
                "start_ms": self._now(),
                "duration_ms": None,
                "status": "running",
                "details": details,
            }
            self._events.append(event)
            return event

    def _end(self, event: dict, status: str) -> None:
        with self._lock:
            if not self._closed:
                event.update(
                    duration_ms=round(self._now() - event["start_ms"], 3),
                    status=event["details"].pop("status", status),
                )

    def remember_evidence(self, ids: list[str], pages: list[Source]) -> None:
        if self._evidence is None:
            return
        with self._lock:
            if not self._closed:
                for key, page in zip(ids, pages, strict=True):
                    self._evidence.setdefault(key, page.model_dump(mode="json"))

    def evidence_snapshot(self) -> dict[str, dict]:
        with self._lock:
            return deepcopy(self._evidence or {})

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            if self._closed:
                return deepcopy(self._meta)
            return {**self._meta, "elapsed_ms": self._now(), "events": _public(self._events)}

    def progress(self) -> str:
        """The script thread only needs counts and current stage while workers run."""
        with self._lock:
            if not self._events:
                return ""
            running = [e for e in self._events if e["status"] == "running" and e["kind"] == "node"]
            phase = running[-1]["name"].capitalize() if running else "Research"
            tools = sum(e["kind"] == "tool" for e in self._events)
            lookups = sum(e["kind"] == "retrieval" for e in self._events)
            latest = self._events[-1]
            return (
                f"{phase} · {tools} tool calls · {lookups} lookups"
                f" · #{latest['id']} {_public(latest['name'])} ({_public(latest['status'])})"
            )

    def finish(self, req: ResearchRequest, mode: str, brief: Briefing | None, simulated: bool) -> None:
        # Timed-out provider calls can return after the graph. Freeze a detached copy at the cutoff.
        with self._lock:
            self._closed = True
            elapsed = self._now()
            events = _public(self._events)
            for e in events:
                if e["status"] == "running":
                    e.update(status="unfinished", duration_ms=round(elapsed - e["start_ms"], 3))
            self._meta.update(
                events=events,
                elapsed_ms=elapsed,
                requested=mode if mode in ("auto", *DEPTHS) else "invalid",
                simulated=simulated,
                status="failed"
                if not brief
                else "partial"
                if brief.usage and brief.usage.partial
                else "complete",
            )
            if brief:
                self._meta["executed"] = brief.mode
                if brief.usage:
                    self._meta["usage"] = brief.usage.model_dump(mode="json", exclude={"metrics"})
                    if brief.usage.metrics:
                        self._meta["metrics"] = brief.usage.metrics.model_dump(
                            mode="json", exclude={"policy", "stopped"}
                        )
            self._events.clear()
        # Observability must never retry a request, suppress a briefing or replace a provider error.
        try:
            from .retrieval import quality
            from .trajectory_checks import evaluate

            checks = evaluate(events, req, mode, brief, truncated=self._meta["truncated"])
            with self._lock:
                self._meta["checks"] = checks
            scores = quality(events, brief)
            with self._lock:
                self._meta["retrieval"] = scores
                if scores.get("capture_errors"):
                    self._meta["checks"].append(
                        {
                            "name": "Retrieval measurement",
                            "status": "warn",
                            "detail": "Some lookup metrics are unavailable. Counts cover only observed results.",
                        }
                    )
        except Exception:
            with self._lock:
                self._meta["checks"].append(
                    {
                        "name": "Trace analysis",
                        "status": "warn",
                        "detail": "Some evaluation results are unavailable. The research outcome is unchanged.",
                    }
                )


@contextmanager
def span(kind: str, name: str, *, subject: str = "", **details: Any) -> Iterator[dict[str, Any]]:
    trace = _active.get()
    event = trace._begin(kind, name, subject, details) if trace else None
    if trace is None or event is None:
        detached = _parent.set(None)
        try:
            yield details
        finally:
            _parent.reset(detached)
        return
    token = _parent.set(event)
    try:
        yield details
    except BaseException:
        trace._end(event, "failed")
        raise
    else:
        trace._end(event, "ok")
    finally:
        _parent.reset(token)


def observe_node(name: str):
    """Capture both sides of the graph's fan-out and joins without saving passages."""

    def decorate(fn):
        @wraps(fn)
        def observed(state):
            if _active.get() is None:
                return fn(state)
            packet = state.get("packet", state)
            candidate = packet.get("candidate")
            subject = candidate.name if candidate else state["request"].company
            with span("node", name, subject=subject) as data:
                if name in ("analysis", "investigate"):
                    data["inputs"] = [s.id for s in packet["sources"]]
                if name == "investigate":
                    data["topic"] = state["kind"]
                result = fn(state)
                if name == "discover":
                    data.update(
                        rivals=[c.name for c in result["candidates"]],
                        source_ids=[s.id for s in result["discovery"]],
                        inferred_category=bool(not state["request"].industry and result["request"].industry),
                    )
                elif name in ("research", "investigate"):
                    out = result["packets" if name == "research" else "additions"][0]
                    data.update(source_ids=[s.id for s in out["sources"]], issues=len(out["issues"]))
                elif name == "screen":
                    data["kept"] = {c: [s.id for s in p["sources"]] for c, p in result["evidence"].items()}
                elif name == "analysis":
                    entry = result["findings"][0]
                    data.update(profile=entry["profile"].candidate.name, fallback=entry["model_failed"])
                elif name in ("verify", "reconcile"):
                    data.update(
                        source_ids=[s.id for s in result["sources"]], gaps=len(result["assessment"].gaps)
                    )
                elif name == "route":
                    route = result["routing"]
                    data.update(
                        selected=route.executed,
                        ceiling=route.ceiling,
                        suggested=route.suggested,
                        targets=result["targets"],
                    )
                elif name == "compile":
                    report = result["report"]
                    data.update(
                        executed=report.mode,
                        summary_ids=report.summary_ids,
                        action_ids=report.action_ids,
                        source_ids=[s.id for s in report.sources],
                        warnings=len(report.warnings),
                    )
                return result

        return observed

    return decorate

"""A stateful orchestrator, discovery, parallel research and analysis, then deterministic checks."""

import operator
import os
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from threading import Event, Lock
from typing import Annotated, Any, TypedDict, cast

import httpx
from dotenv import dotenv_values
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from langsmith import tracing_context
from pydantic import SecretStr

from .analysis import ModelAnalyst, check_requirement, eligible, extract, verify
from .comparison import all_claims, comparisons, eligible_rival, product_claims, refs, validate_decision
from .dispatch import plan
from .models import (
    DEEP_OUTPUT_TOKENS,
    DEPTHS,
    STANDARD_OUTPUT_TOKENS,
    AgentUsage,
    Briefing,
    Candidate,
    Depth,
    Profile,
    RequestedMode,
    ResearchRequest,
    RouteInfo,
    Source,
    SourceKind,
    model_limit,
)
from .pricing import check_annual_costs, terms_for
from .routing import Assessment, assess, follow_up_target
from .runtime import RunControl
from .search import TavilyResearch, domain_for

ROOT = Path(__file__).resolve().parents[1]


class ResearchError(Exception):
    """User-visible error with no raw provider payload."""


class ModelBudget:
    """Count actual requests, including failures. Only the fixed OpenAI path uses this budget."""

    def __init__(self, limit: int = model_limit("openai", "openai")):
        self.limit = limit
        self.calls = 0
        self._lock = Lock()
        self.failure = ""

    def reserve(self, request: httpx.Request | None = None) -> None:
        with self._lock:
            if self.failure or self.calls >= self.limit:
                raise ResearchError("OpenAI request budget closed.")
            self.calls += 1

    def response(self, reply: httpx.Response) -> None:
        if reply.status_code in {401, 402, 403, 429}:
            with self._lock:
                self.failure = (
                    "OpenAI rate limit or quota reached. Check API billing and limits."
                    if reply.status_code in (402, 429)
                    else "OpenAI access denied. Check your model and API key."
                )


@dataclass
class ModelPath:
    """A run activates at most one paid path. No assignment gets a new allowance."""

    analyst: Any = None
    deep: Any = None
    meter: ModelBudget = field(default_factory=ModelBudget)
    metered_http: bool = False

    def before_standard(self):
        if not self.metered_http:
            self.meter.reserve()


class Packet(TypedDict):
    candidate: Candidate
    sources: list[Source]
    issues: list[str]


class Finding(TypedDict):
    profile: Profile
    model_failed: bool
    issues: list[str]


class State(TypedDict, total=False):
    request: ResearchRequest
    as_of: date
    target: Candidate
    candidates: list[Candidate]
    discovery: list[Source]
    packets: Annotated[list[Packet], operator.add]
    evidence: dict[str, Packet]
    findings: Annotated[list[Finding], operator.add]
    baseline: Profile
    profiles: list[Profile]
    sources: list[Source]
    warnings: list[str]
    assessment: Assessment
    routing: RouteInfo
    targets: dict[str, SourceKind]
    additions: Annotated[list[Packet], operator.add]
    report: Briefing


def load_sample() -> Briefing:
    sample = Briefing.model_validate_json((ROOT / "samples" / "asana.json").read_text())
    if sample.baseline:
        check_annual_costs(sample)
    return sample


def load_snapshot() -> Briefing:
    return Briefing.model_validate_json((ROOT / "samples" / "asana-tavily.json").read_text())


def _subjects(state: State) -> list[Candidate]:
    return [state["target"], *state["candidates"]]


def _gap(candidate: Candidate, sources: list[Source], req: ResearchRequest, today: date) -> str | None:
    # Select at most one gap for this worker. Never initiate a second retry.
    result, _ = verify(extract(candidate, sources, req, today), sources, req, today)
    return follow_up_target(req, result, sources, today)


def _verified_set(
    req: ResearchRequest,
    today: date,
    profiles: list[Profile],
    packets: dict[str, Packet],
    discovery: list[Source],
) -> State:
    """Publish only cited facts and conflicting primary sources, in subject order."""
    evidence = {name: packet["sources"] for name, packet in packets.items()}
    check = assess(req, profiles[0], profiles[1:], evidence, today)
    used: set[str] = set()
    sources = list(discovery)
    for profile in profiles:
        name = profile.candidate.name
        pages = evidence[name]
        sources.extend(pages)
        if name in check.conflicts:
            profile.pricing = None
            used.update(check.conflict_ids[name])
        profile.terms = terms_for(profile, req)
        used.update(profile.candidate.source_ids)
        used.update(refs(*all_claims(profile)))
    baseline = profiles[0]
    baseline.comparability = (
        "Reference offer. Verify eligibility and renewal terms."
        if baseline.pricing
        else "No verified reference price. Cost comparison unavailable."
    )
    return State(
        baseline=baseline,
        profiles=profiles[1:],
        assessment=check,
        sources=[s for s in sources if s.id in used],
    )


def _merge_gap(profile: Profile, extra: Packet, req: ResearchRequest, today: date) -> Profile:
    """Keep existing claims unless the checked addition fills the specific gap."""
    c = profile.candidate
    pages = extra["sources"]
    update, _ = verify(extract(c, pages, req, today), pages, req, today)
    if update.pricing:
        before, after = terms_for(profile, req), terms_for(update, req)
        # No splicing across offers. Prefer a more complete quote only for the same plan.
        if not profile.pricing or (
            before.plan
            and before.plan == after.plan
            and before.model_dump(exclude_defaults=True).items()
            < after.model_dump(exclude_defaults=True).items()
        ):
            profile.pricing = update.pricing
    if update.positioning and not profile.positioning:
        profile.positioning = update.positioning
    if update.features:
        seen = {c.text for c in profile.features}
        profile.features.extend(c for c in update.features if c.text not in seen)
    if update.news and not profile.news:
        profile.news = update.news
    return profile


def _coverage(profiles: list[Profile]) -> set[tuple[str, str]]:
    """A claim in a previously empty category counts once, irrespective of source count."""
    return {
        (p.candidate.name, kind)
        for p in profiles
        for kind, present in (
            ("pricing", p.pricing),
            ("features", product_claims(p)),
            ("positioning", p.positioning),
            ("news", p.news),
            ("requirement", p.requirement and p.requirement.status == "supported"),
        )
        if present
    }


def build_graph(
    provider,
    requested: RequestedMode,
    activate: Callable[[Depth], ModelPath],
    control: RunControl | None = None,
):
    """One graph per run. State contains evidence and decisions, never provider clients."""
    partial = Event()
    path = ModelPath() if requested == "auto" else activate(requested)
    research = path.deep or provider

    def stopped():
        return bool(control and control.stopped)

    def discover(state: State):
        req = state["request"]
        target = Candidate(
            name=req.company,
            domain=domain_for(req.company),
            reason="Unranked target specified in the research request.",
        )
        warnings = []
        try:
            candidates, evidence = research.discover(req)
        except Exception:
            partial.set()
            candidates, evidence = [], []
            warnings.append(
                "Discovery failed. Check Tavily access and limits. Showing available target evidence."
            )
        evidence = [s for s in evidence if s.kind == "discovery"]
        ids = {s.id for s in evidence}
        seen, domains, ranked = {req.company.casefold()}, {target.domain}, []
        for candidate in candidates:
            name = candidate.name.casefold()
            domain = candidate.domain.casefold().removeprefix("www.")
            links = [ref for ref in candidate.source_ids if ref in ids]
            if not links or name in seen or (domain and domain in domains):
                continue
            seen.add(name)
            domains.add(domain)
            ranked.append(candidate.model_copy(update={"source_ids": links}))
            if len(ranked) == 3:
                break
        if len(ranked) < 3:
            warnings.append("Fewer than three direct competitors had sufficient comparison evidence.")
        return {"target": target, "candidates": ranked, "discovery": evidence, "warnings": warnings}

    def dispatch(state):
        return [
            Send(
                "research", {"request": state["request"], "candidate": c, "as_of": state["as_of"], "index": i}
            )
            for i, c in enumerate(_subjects(state))
        ]

    def gather(job):
        candidate, req, today = job["candidate"], job["request"], job["as_of"]
        issues = []
        try:
            sources = [] if stopped() else research.gather(req, candidate)
        except Exception:
            partial.set()
            sources = []
            issues.append("Research failed. Check Tavily access and limits.")
        if (
            requested != "auto"
            and not stopped()
            and req.follow_up
            and not issues
            and not getattr(provider, "blocked", False)
            and (not path.deep or path.deep.can_follow_up(candidate))
        ):
            kind = _gap(candidate, sources, req, today)
            if kind:
                try:
                    sources = sources + research.follow_up(req, candidate, kind)
                    issues.append(f"Used one follow-up search for {kind}.")
                except Exception:
                    partial.set()
                    issues.append(f"The follow-up for {kind} failed. Initial evidence retained.")
        # Different queries can return different passages for the same URL.
        scoped = [s.model_copy(update={"id": f"c{job['index']}_{i}_{s.id}"}) for i, s in enumerate(sources)]
        return {"packets": [Packet(candidate=candidate, sources=scoped, issues=issues)]}

    def screen(state: State):
        packets = {}
        for packet in state["packets"]:
            c = packet["candidate"]
            usable, seen = [], set()
            for s in packet["sources"]:
                identity = (s.url, s.kind, s.excerpt)
                if identity in seen or not eligible(s.kind, s, c, state["request"], state["as_of"]):
                    continue
                seen.add(identity)
                usable.append(s)
            packets[c.name] = Packet(candidate=c, sources=usable, issues=packet["issues"])
        return {"evidence": packets}

    def assign(state):
        return [
            Send("analysis", dict(state["evidence"][c.name], request=state["request"], as_of=state["as_of"]))
            for c in _subjects(state)
        ]

    def analyze(job):
        c, sources, req = job["candidate"], job["sources"], job["request"]
        issues = list(job["issues"])
        profile = None
        model_failed = False
        if path.analyst is not None and sources and not stopped():
            try:
                path.before_standard()

                def select():
                    return path.analyst.analyze(c, sources, req)

                profile = Profile.model_validate(control.invoke(select) if control else select())
            except Exception:
                model_failed = True
                partial.set()
                issues.append(
                    "Model analysis failed. Showing source excerpts instead. "
                    + ((control and control.reason) or path.meter.failure or "Check OpenAI access.")
                )
        if profile is None:
            profile = extract(c, sources, req, job["as_of"])
        return {
            "findings": [
                Finding(
                    profile=profile.model_copy(update={"candidate": c}),
                    model_failed=model_failed,
                    issues=issues,
                )
            ]
        }

    def audit(state: State):
        answers = {entry["profile"].candidate.name: entry for entry in state["findings"]}
        req, today = state["request"], state["as_of"]
        profiles, warnings = [], list(state["warnings"])
        provider_warnings = list(getattr(provider, "warnings", ()))
        if getattr(provider, "had_failure", False):
            partial.set()
        for candidate in _subjects(state):
            name = candidate.name
            finding, packet = answers[name], state["evidence"][name]
            profile, rejected = verify(finding["profile"], packet["sources"], req, today)
            # A failed selection can hide valid facts. Recover only absent fields
            # from independently verified local passages, without any new request.
            if (
                path.analyst is not None
                and not finding["model_failed"]
                and packet["sources"]
                and (
                    not profile.pricing or not profile.features or not profile.positioning or not profile.news
                )
            ):
                fallback, _ = verify(
                    extract(candidate, packet["sources"], req, today), packet["sources"], req, today
                )
                recovered = []
                for section in ("pricing", "features", "positioning", "news"):
                    if not getattr(profile, section) and getattr(fallback, section):
                        setattr(profile, section, getattr(fallback, section))
                        recovered.append(section)
                if recovered:
                    warnings.append(f"{name} — local verification recovered {', '.join(recovered)}.")
            warnings.extend(f"{name} — {issue}" for issue in finding["issues"])
            if rejected:
                partial.set()
                warnings.append(f"{name} — removed {rejected} unsupported claim(s).")
            profiles.append(profile)
        snapshot = _verified_set(req, today, profiles, state["evidence"], state["discovery"])
        if not snapshot["sources"]:
            if control and control.reason:
                raise ResearchError(f"{control.reason} No usable evidence was collected.")
            if path.deep:
                reason = " ".join([*provider_warnings, *sorted(path.deep.limits.warnings)])
                raise ResearchError(
                    f"Deep Agents found no usable evidence. {reason} Check the scope or choose Quick Scan."
                )
            reason = " ".join(provider_warnings) or "Check Tavily access and the product category."
            raise ResearchError(f"No usable evidence for the target or rivals. {reason}")
        if control:
            models = (
                control.http_calls
                if control.tracks_http
                else (path.deep.limits.calls if path.deep else path.meter.calls)
            )
            control.baseline(_coverage(profiles), getattr(provider, "attempts", 0), models)
        snapshot["warnings"] = warnings
        return snapshot

    def enable(route: RouteInfo):
        nonlocal path
        try:
            path = activate(route.executed)
        except Exception as exc:
            partial.set()
            message = str(exc) if isinstance(exc, ResearchError) else "Check OpenAI configuration."
            route.reasons.append(f"{DEPTHS[route.executed]} unavailable. {message} Kept Quick Scan.")
            route.executed = "tavily"

    def route(state: State):
        req = state["request"]
        remaining = getattr(provider, "limit", 18 if req.follow_up else 14) - getattr(provider, "attempts", 0)
        selected, targets = plan(
            req,
            requested,
            state["assessment"],
            remaining=max(0, remaining),
            blocked=stopped() or getattr(provider, "blocked", False),
        )
        if stopped() and requested == "auto":
            selected.executed = "tavily"
        if requested == "auto" and selected.executed == "deepagents":
            enable(selected)
            if not path.deep:
                selected.reasons.append("Using the permitted fixed Tavily queries for the same gaps.")
        return {"routing": selected, "targets": targets}

    def dispatch_gaps(state: State):
        if not state["targets"]:
            return "compile"
        return [
            Send(
                "investigate",
                {
                    "packet": state["evidence"][name],
                    "request": state["request"],
                    "as_of": state["as_of"],
                    "index": i,
                    "kind": kind,
                    "reason": next((s for s in state["assessment"].gaps if s.startswith(name + " — ")), ""),
                },
            )
            for i, (name, kind) in enumerate(state["targets"].items())
        ]

    def investigate(job):
        packet, req, kind = job["packet"], job["request"], job["kind"]
        c = packet["candidate"]
        issues = []
        try:
            if path.deep:
                added = path.deep.investigate_gap(req, c, kind, packet["sources"], reason=job["reason"])
            else:
                added = provider.follow_up(req, c, kind)
            seen = {(s.url, s.kind, s.excerpt) for s in packet["sources"]}
            usable = []
            for i, s in enumerate(added):
                identity = (s.url, s.kind, s.excerpt)
                if identity not in seen and eligible(kind, s, c, req, job["as_of"]):
                    usable.append(s.model_copy(update={"id": f"gap{job['index']}_{i}_{s.id}"}))
                    seen.add(identity)
            if not usable:
                issues.append(f"No new eligible {kind} source from the follow-up.")
        except Exception:
            partial.set()
            usable = []
            issues.append(f"The follow-up for {kind} failed. Initial evidence retained.")
        return {"additions": [Packet(candidate=c, sources=usable, issues=issues)]}

    def reconcile(state: State):
        req, today = state["request"], state["as_of"]
        packets = dict(state["evidence"])
        added = {p["candidate"].name: p for p in state["additions"]}
        warnings = list(state["warnings"])
        profiles = [p.model_copy(deep=True) for p in [state["baseline"], *state["profiles"]]]
        for profile in profiles:
            name = profile.candidate.name
            if name not in added:
                continue
            extra = added[name]
            warnings.extend(f"{name} — {issue}" for issue in extra["issues"])
            if extra["sources"]:
                _merge_gap(profile, extra, req, today)
                packets[name] = Packet(
                    candidate=profile.candidate,
                    sources=packets[name]["sources"] + extra["sources"],
                    issues=packets[name]["issues"],
                )
                profile.requirement = check_requirement(
                    profile.candidate, packets[name]["sources"], req, today
                )
        result = _verified_set(req, today, profiles, packets, state["discovery"])
        selected = state["routing"].model_copy(deep=True)
        selected.gaps = result["assessment"].gaps
        selected.reasons.append(
            "Checked the follow-up against the original evidence. No more searches allowed."
        )
        if selected.executed == "openai" and not result["assessment"].can_interpret:
            selected.executed = "tavily"
            selected.reasons.append("The updated evidence no longer warrants a model comparison.")
        result.update(State(evidence=packets, routing=selected, warnings=warnings))
        return result

    def compile_briefing(state: State):
        req, baseline = state["request"], state["baseline"]
        profiles = [p.model_copy(deep=True) for p in state["profiles"]]
        warnings, decision = list(state["warnings"]), None
        selected = state["routing"].model_copy(deep=True)
        if requested == "auto" and selected.executed == "openai":
            if stopped():
                selected.executed = "tavily"
            else:
                enable(selected)
        analyst, deep, meter = path.analyst, path.deep, path.meter
        warnings.extend(getattr(provider, "warnings", ()))
        if getattr(provider, "had_failure", False):
            partial.set()
        for p in [baseline, *profiles]:
            missing = []
            for value, description in [
                (p.pricing, "canonical price or fee terms"),
                (p.features, "features"),
                (p.positioning, "positioning"),
                (p.news, f"dated news in the last {req.news_days} days"),
            ]:
                if not value:
                    missing.append(description)
            if missing:
                warnings.append(f"{p.candidate.name} — unverified: {', '.join(missing)}.")
        can_compare = not stopped() and product_claims(baseline) and any(eligible_rival(p) for p in profiles)
        if deep is not None:
            if requested == "auto" and not state["assessment"].can_interpret:
                selected.reasons.append(
                    "No useful model comparison remains. Skipped the comparison specialist."
                )
            elif can_compare:
                try:
                    selection = deep.conclude(req, baseline, profiles, state["sources"])
                    validate_decision(selection, baseline, profiles)
                    decision = selection
                except Exception:
                    partial.set()
                    warnings.append("No valid autonomous comparison. Showing a rules-based decision.")
            else:
                warnings.append("Insufficient verified product evidence for autonomous comparison.")
            warnings.extend(sorted(deep.limits.warnings))
        elif analyst is not None:
            failed = any(f["model_failed"] for f in state["findings"])
            if failed or not can_compare:
                warnings.append(
                    "Using rules for the decision because model access or product evidence was incomplete."
                )
            else:
                try:
                    path.before_standard()

                    def conclude():
                        return analyst.conclude(req, baseline, profiles)

                    selection = control.invoke(conclude) if control else conclude()
                    validate_decision(selection, baseline, profiles)
                    decision = selection
                except Exception:
                    partial.set()
                    warnings.append(
                        "Model synthesis unavailable or unsupported. Showing a rules-based decision."
                    )
                    if meter.failure:
                        warnings.append(meter.failure)
        if requested == "auto":
            if analyst and decision is None:
                selected.executed = "tavily"
                selected.reasons.append(
                    (control and control.reason)
                    or meter.failure
                    or "Standard comparison failed validation or was unavailable."
                )
                selected.reasons.append("Kept the checked Quick Scan findings without retrying.")
            if deep and deep.limits.warnings:
                selected.reasons.append(
                    "Deep Research was interrupted. Kept checked evidence and counted all attempts."
                )
                if not decision and not any(p["sources"] for p in state.get("additions", [])):
                    selected.executed = "tavily"
        for name, ids in state["assessment"].conflict_ids.items():
            selected.conflict_ids[name] = [s.id for s in state["sources"] if s.id in ids]
            if state["targets"].get(name) == "pricing":
                result = (
                    "A further disputed offer was found"
                    if any(i.startswith("gap") for i in ids)
                    else "No decisive new offer was found"
                )
                selected.reasons.append(
                    f"{name} — {result}. Confirm the rate with the vendor before comparing costs."
                )
        narrative = comparisons(req, baseline, profiles, decision)
        method = (
            "Ranked by direct use-case evidence, requested capabilities, buyer and market fit, "
            "then corroboration and head-to-head comparisons. Related hosts and identical excerpts count once. "
            "Known vendors and copies of their claims provide no independent corroboration. "
            "Confidence describes evidence coverage. A recommended replacement must have verified support "
            "for the required capability. Prices require an official pricing or fee page for the product. "
            "Disputed rates are withheld. News dates are "
            "publication metadata. The target is unranked. "
        )
        if deep and selected.executed == "deepagents":
            method += "Deep Research uses scoped searches and rules to select supporting passages. "
            method += (
                "The comparison specialist selected verified decision references."
                if decision
                else "The conclusion uses rules applied to the available evidence."
            )
        else:
            method += (
                "OpenAI selected decision references. Local rules checked passages and filled supported gaps."
                if decision
                else "The conclusion uses rules applied to verified evidence."
            )
        usage = None
        if deep:
            usage = deep.usage()
            usage.partial = usage.partial or partial.is_set()
        elif hasattr(provider, "attempts") and hasattr(provider, "limit"):
            usage = AgentUsage(
                searches=provider.attempts,
                search_limit=provider.limit,
                model_calls=meter.calls,
                model_limit=meter.limit if analyst else 0,
                tool_calls=0,
                tool_limit=0,
                notes=0,
                partial=partial.is_set(),
            )
        if control and usage:
            if control.tracks_http:
                usage.model_calls = control.http_calls
            control.mark("Briefing")
            usage.metrics = control.metrics(
                _coverage([baseline, *profiles]), usage.searches, usage.model_calls
            )
            if usage.metrics.stopped:
                usage.partial = True
                reason = usage.metrics.stopped + " Kept available verified evidence."
                warnings.append(reason)
                selected.reasons.append(reason)
        report = Briefing(
            request=req,
            as_of=state["as_of"],
            mode=selected.executed,
            routing=selected,
            usage=usage,
            headline=f"Which alternatives to {req.company} matter most to {req.audience}?",
            baseline=baseline,
            profiles=profiles,
            sources=state["sources"],
            warnings=warnings,
            methodology=method,
            assumptions=[
                "The requested buyer and market define the scope. A search match does not prove local availability.",
                "Switching arguments are hypotheses to test. A missing mention does not prove a feature is absent.",
                "No live totals or savings are inferred from partial plan terms.",
            ],
            **narrative,
        )
        return {"report": report, "profiles": profiles}

    graph = StateGraph(State)
    graph.add_node("discover", discover)
    graph.add_node("research", gather)
    graph.add_node("screen", screen)
    graph.add_node("analysis", analyze)
    graph.add_node("verify", audit)
    graph.add_node("route", route)
    graph.add_node("investigate", investigate)
    graph.add_node("reconcile", reconcile)
    graph.add_node("compile", compile_briefing)
    graph.add_edge(START, "discover")
    graph.add_conditional_edges("discover", dispatch, ["research"])
    graph.add_edge("research", "screen")
    graph.add_conditional_edges("screen", assign, ["analysis"])
    graph.add_edge("analysis", "verify")
    graph.add_edge("verify", "route")
    graph.add_conditional_edges("route", dispatch_gaps, ["investigate", "compile"])
    graph.add_edge("investigate", "reconcile")
    graph.add_edge("reconcile", "compile")
    graph.add_edge("compile", END)
    return graph.compile()


def run_research(
    req: ResearchRequest,
    mode: str = "auto",
    progress: Callable[[str], object] | None = None,
    *,
    research=None,
    analyst=None,
    as_of: date | None = None,
    deep_model=None,
    control: RunControl | None = None,
) -> Briefing:
    if mode not in ("auto", *DEPTHS):
        raise ResearchError("Choose Auto, Quick Scan, Standard Research or Deep Research.")
    requested = cast(RequestedMode, mode)
    if getattr(research, "keyless", False) is True and (
        mode != "tavily" or analyst is not None or deep_model is not None
    ):
        raise ResearchError("Keyless validation requires Quick Scan without model access.")
    # Injected offline providers never need to open a credential file.
    need_config = (
        research is None
        or (mode == "openai" and analyst is None)
        or (mode == "deepagents" and deep_model is None)
    )
    config = (
        dotenv_values(ROOT / ".env", interpolate=False)
        if need_config and not getattr(research, "offline_only", False)
        else {}
    )

    def key(name):
        if getattr(research, "offline_only", False):
            raise ResearchError(f"{name} is unavailable during offline replay.")
        value = (os.getenv(name) or config.get(name) or "").strip()
        if not value:
            raise ResearchError(f"Set {name} in the local .env file first.")
        return value

    model = os.getenv("OPENAI_MODEL") or config.get("OPENAI_MODEL") or "gpt-5.4-mini"
    # Real adapters share the same admission control across every path. Saved
    # replays remain deterministic and carry no wall time or billing metadata.
    live_adapter = research is None or (
        not getattr(research, "offline_only", False) and isinstance(research, TavilyResearch)
    )
    if control is None and live_adapter:
        control = RunControl()
    if (
        control
        and control.policy.limit_usd is not None
        and (not live_adapter or analyst is not None or deep_model is not None)
    ):
        raise ResearchError("A spending limit requires the metered provider adapters.")
    with ExitStack() as resources:
        resources.enter_context(tracing_context(enabled=False))
        clients = ExitStack()
        if control:
            resources.callback(control.close, clients.close)
            if control.stopped:
                raise ResearchError(control.reason)
        else:
            resources.callback(clients.close)
        if research is None:
            research = TavilyResearch(api_key=key("TAVILY_API_KEY"), follow_up=req.follow_up)
            resources.callback(research.close)
        if hasattr(research, "validate_scope"):
            try:
                research.validate_scope(req)
            except ValueError:
                raise ResearchError(
                    "Use public company and market terms only. Remove URLs, credentials "
                    "and search operators from the scope."
                ) from None

        if live_adapter and control:
            research.bind_run(control, req.company)

        def transport(timeout: int, output_limit: int, budget: ModelBudget | None = None) -> httpx.Client:
            if control:
                control.tracks_http = True

            def reserve(request):
                if budget:
                    budget.reserve(request)
                if control:
                    control.request(request, output_limit=output_limit)

            def account(reply):
                if budget:
                    budget.response(reply)
                if control:
                    control.response(reply)

            return clients.enter_context(
                httpx.Client(
                    timeout=timeout,
                    follow_redirects=False,
                    event_hooks={"request": [reserve], "response": [account]},
                )
            )

        def activate(depth: Depth) -> ModelPath:
            if depth == "tavily":
                return ModelPath()
            if depth == "openai":
                budget = ModelBudget(model_limit(requested, depth))
                if analyst is not None:
                    return ModelPath(analyst=analyst, meter=budget)
                credential = key("OPENAI_API_KEY")
                client = transport(50, STANDARD_OUTPUT_TOKENS, budget)
                return ModelPath(
                    analyst=ModelAnalyst(credential, model, http_client=client),
                    meter=budget,
                    metered_http=True,
                )
            worker = deep_model
            if worker is None:
                credential = key("OPENAI_API_KEY")
                from langchain_openai import ChatOpenAI

                client = transport(45, DEEP_OUTPUT_TOKENS)
                worker = ChatOpenAI(
                    api_key=SecretStr(credential),
                    model=model,
                    base_url="https://api.openai.com/v1",
                    http_client=client,
                    max_retries=0,
                    timeout=45,
                    store=False,
                    max_completion_tokens=DEEP_OUTPUT_TOKENS,
                    use_responses_api=True,
                    streaming=False,
                    cache=False,
                )
            from .autonomous import DeepSession

            return ModelPath(deep=DeepSession(research, worker))

        graph = build_graph(research, requested, activate, control)
        report = _execute(graph, req, progress or (lambda text: None), as_of, mode, control)
        if control:
            control.publish(report.sources)
        return report


def _execute(graph, req, notify, as_of, mode, control: RunControl | None = None):
    notify(
        "Planning and delegating competitor discovery…"
        if mode == "deepagents"
        else "Finding direct competitors in comparison sources…"
    )
    for update in graph.stream(
        {"request": req, "as_of": as_of or date.today()}, config={"max_concurrency": 4}, stream_mode="updates"
    ):
        if control:
            for node, label in (
                ("discover", "Discovery"),
                ("screen", "Research"),
                ("route", "Analysis and verification"),
                ("reconcile", "Follow-up"),
            ):
                if node in update:
                    control.mark(label)
        if "discover" in update:
            names = ", ".join(c.name for c in update["discover"]["candidates"])
            notify(f"Researching {req.company} as the baseline" + (f" alongside {names}…" if names else "…"))
        if "screen" in update:
            notify("Checking prices and dates, then analyzing each evidence set…")
        if "route" in update:
            selected = update["route"]["routing"]
            step = "checking selected gaps" if update["route"]["targets"] else "comparing verified findings"
            notify(f"Checked citations. {DEPTHS[selected.executed]} — {step}…")
        if "reconcile" in update:
            notify("Checked follow-up sources. Completing the comparison…")
        if "compile" in update:
            return update["compile"]["report"]
    raise ResearchError("The workflow ended without a briefing.")

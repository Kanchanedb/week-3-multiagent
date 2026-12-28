"""A stateful orchestrator, discovery, parallel research and analysis, then deterministic checks."""

import operator
import os
from collections.abc import Callable
from contextlib import ExitStack, nullcontext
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

from .analysis import ModelAnalyst, check_requirement, eligible, extract, verify
from .comparison import all_claims, comparisons, eligible_rival, product_claims, refs, validate_decision
from .context_pages import enrich_product
from .discovery import DiscoveryPlan, plan_discovery
from .dispatch import plan
from .entities import entity_key, issuer_aliases
from .evidence import EvidenceIndex
from .evidence import identity as passage_identity
from .intelligence import improve_discovery
from .models import (
    DEEP_OUTPUT_TOKENS,
    DEPTHS,
    SEARCH_LIMITS,
    STANDARD_OUTPUT_TOKENS,
    AgentUsage,
    Briefing,
    Candidate,
    Claim,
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
from .providers import SEARCH_KEYS, ModelRoute, chat_model, configured, configured_search
from .qualification import comparison_notes
from .retrieval import profile_origin
from .retrieval_plan import Need
from .routing import Assessment, assess, follow_up_need
from .runtime import RunControl
from .search import ContextResearch, ExaResearch, TavilyResearch, WebResearch, discovery_gap, domain_for
from .semantic import ReviewRequest, SemanticReview, review_competitors
from .target import AmbiguousCompany, company_profile_offer
from .trajectory import Trajectory, active_details, active_trace, observe_node, span

ROOT = Path(__file__).resolve().parents[1]


class ResearchError(Exception):
    """User-visible error with no raw provider payload."""

    def __init__(self, message: str, *, choices: tuple[tuple[str, str], ...] = ()):
        super().__init__(message)
        self.choices = choices


class ModelBudget:
    """Count actual requests, including failures. Standard Research uses this budget."""

    def __init__(self, limit: int = model_limit("openai", "openai"), label: str = "OpenAI"):
        self.label = label
        self.limit = limit
        self.calls = 0
        self._lock = Lock()
        self.failure = ""

    @property
    def available(self) -> bool:
        with self._lock:
            return not self.failure and self.calls < self.limit

    def close(self, reason: str) -> None:
        with self._lock:
            self.failure = self.failure or reason

    def reserve(self, request: httpx.Request | None = None) -> None:
        with self._lock:
            if self.failure or self.calls >= self.limit:
                raise ResearchError(f"{self.label} request budget closed.")
            self.calls += 1

    def response(self, reply: httpx.Response) -> None:
        if reply.status_code in {401, 402, 403, 429}:
            self.close(
                f"{self.label} rate limit or quota reached. Check API billing and limits."
                if reply.status_code in (402, 429)
                else f"{self.label} access denied. Check your model and API key."
            )


@dataclass
class ModelPath:
    """A model assignment shares its run's request allowance."""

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
    submitted: ResearchRequest
    as_of: date
    target: Candidate
    candidates: list[Candidate]
    discovery: list[Source]
    target_features: list[Source]
    discovery_notes: list[str]
    leads: list[Claim]
    discovery_reason: str
    deep_discovery: bool
    planner_note: str
    alias_evidence: dict[str, Source]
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


def _issuer_evidence(company: str, sources: list[Source]) -> dict[str, Source]:
    by_id = {s.id: s for s in sources}
    return {name: by_id[ref] for name, ref in issuer_aliases(company, sources).items()}


def _gap(candidate: Candidate, sources: list[Source], req: ResearchRequest, today: date) -> Need | None:
    # Select at most one gap for this worker. Never initiate a second retry.
    result, _ = verify(extract(candidate, sources, req, today), sources, req, today)
    return follow_up_need(req, result, sources, today)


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
        used.update(profile.candidate.domain_source_ids)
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
    *,
    allow_review: bool = True,
    progress: Callable[[str], object] | None = None,
):
    """One graph per run. State contains evidence and decisions, never provider clients."""
    partial = Event()
    index = EvidenceIndex()
    followups: dict[str, Need] = {}
    followup_lock = Lock()
    path = ModelPath() if requested == "auto" else activate(requested)
    research = path.deep or provider
    planner_path: ModelPath | None = None
    review_ready = False
    search_label = provider.label if isinstance(provider, WebResearch) else "search provider"
    adaptive = not getattr(provider, "offline_only", False) and isinstance(provider, WebResearch)

    def stopped():
        return bool(control and control.stopped)

    def propose(req: ResearchRequest, pages: list[Source]) -> DiscoveryPlan | None:
        """Discovery and synthesis share one meter. Auto keeps profile extraction local."""
        nonlocal planner_path, review_ready
        if stopped():
            return None
        if path.deep:
            if not path.deep.limits.reserve_planner():
                return None

            def run_deep():
                with span("model", "discovery-planner"):
                    return plan_discovery(path.deep.model, req, pages)

            try:
                proposal = control.invoke(run_deep) if control else run_deep()
            except Exception as exc:
                if getattr(exc, "status_code", None) in (401, 402, 403, 429):
                    path.deep.limits.unavailable(exc)
                raise
        else:
            planner_path = activate("openai") if requested == "auto" else path
            if not callable(getattr(type(planner_path.analyst), "discover", None)):
                return None
            planner_path.before_standard()
            discover_model = planner_path.analyst.discover

            def run_standard():
                with span("model", "discovery-planner"):
                    return discover_model(req, pages)

            proposal = control.invoke(run_standard) if control else run_standard()
        review_ready = proposal is not None
        return proposal

    def verify_competitors(review: ReviewRequest) -> SemanticReview | None:
        """Allow one review on the planner's existing path, including when the call fails."""
        nonlocal review_ready
        if not review_ready or stopped():
            return None
        review_ready = False
        if path.deep:
            if not path.deep.limits.reserve_planner():
                return None

            def run_deep():
                with span("model", "competitor-verification"):
                    return review_competitors(path.deep.model, review)

            try:
                return control.invoke(run_deep) if control else run_deep()
            except Exception as exc:
                path.deep.limits.unavailable(exc)
                raise
        if not planner_path or not planner_path.meter.available:
            return None
        assignment = planner_path

        def run_standard():
            assignment.before_standard()
            with span("model", "competitor-verification"):
                return assignment.analyst.verify_competitors(review)

        try:
            return control.invoke(run_standard) if control else run_standard()
        except Exception:
            # Auto must not open a fresh Deep client after an interrupted review.
            assignment.meter.close("Competitor verification was interrupted. Skipped further model calls.")
            raise

    def activate_auto(depth: Depth) -> str:
        """Reuse a prior path and count planning once, including on a discovery retry."""
        nonlocal path
        try:
            if planner_path and planner_path.meter.failure:
                raise ResearchError(planner_path.meter.failure)
            if planner_path and depth == "openai":
                path = planner_path
            elif not path.deep:
                path = activate(depth)
                if planner_path and path.deep:
                    path.deep.limits.calls += planner_path.meter.calls
            return ""
        except Exception as exc:
            partial.set()
            message = (
                str(exc)
                if isinstance(exc, ResearchError)
                else "Check the selected model provider configuration."
            )
            return f"{DEPTHS[depth]} unavailable. {message}"

    @observe_node("discover")
    def discover(state: State):
        req = state["request"]
        target = Candidate(
            name=req.company,
            domain=domain_for(req.company),
            reason="Unranked target specified in the research request.",
        )
        warnings = []
        notes: list[str] = []
        leads: list[Claim] = []
        planner_note = ""
        target_features: list[Source] | None = None
        try:
            candidates, evidence = research.discover(req)
        except Exception:
            partial.set()
            candidates, evidence = [], []
            warnings.append(
                f"Discovery failed. Check {search_label} access and limits. Showing available target evidence."
            )
        evidence = [s for s in evidence if s.kind == "discovery"]
        ceiling = req.max_depth if requested == "auto" else requested
        discovery_reason = ""
        deep_discovery = False

        def retry_discovery(scope: ResearchRequest, reserved: int, planner_failed: bool) -> list[Source]:
            nonlocal discovery_reason, deep_discovery
            remaining = provider.limit - provider.attempts
            # Two specialist queries plus one product slot per possible unresearched subject.
            required = 2 + reserved
            active_details().update(
                initial_rivals=0, searches_remaining=remaining, searches_required=required
            )
            if ceiling == "tavily":
                discovery_reason = "Your maximum allowed depth is Quick Scan."
            elif ceiling == "openai":
                discovery_reason = (
                    "Auto stayed within your Standard Research limit. Try a more specific product category "
                    "or buyer group. To let Auto retry the competitor search, set Maximum allowed depth "
                    "to Deep Research."
                )
            elif control and control.reason:
                discovery_reason = control.reason
            elif provider.blocked:
                discovery_reason = f"{search_label} stopped accepting searches."
            elif planner_failed:
                discovery_reason = (planner_path and planner_path.meter.failure) or (
                    "Discovery model unavailable. Further model calls were skipped."
                )
            elif remaining < required:
                discovery_reason = (
                    f"Deep Research needs {required} searches for discovery and products. "
                    f"Only {remaining} searches remain."
                )
            else:
                discovery_reason = activate_auto("deepagents")
            if discovery_reason:
                return []
            if progress:
                progress(
                    f"No competitors verified. Auto is escalating to Deep Research "
                    f"for another discovery pass with {remaining} searches remaining…"
                )
            extra: list[Source] = []
            try:
                deep_discovery, extra = path.deep.retry_discovery(scope)
            except Exception:
                path.deep.limits.warn("Deep discovery stopped. Earlier evidence was retained.")
            if deep_discovery:
                discovery_reason = "No competitors verified on the first pass."
                return extra
            partial.set()
            discovery_reason = "Deep Research could not complete a discovery search."
            return []

        if adaptive and not warnings and not stopped() and not (path.deep and path.deep.limits.blocked):
            try:
                result = improve_discovery(
                    provider,
                    req,
                    target,
                    candidates,
                    evidence,
                    ceiling,
                    propose if ceiling != "tavily" else None,
                    lambda: stopped() or bool(path.deep and path.deep.limits.blocked),
                    verifier=verify_competitors if allow_review and ceiling != "tavily" else None,
                    retry_discovery=retry_discovery if requested == "auto" else None,
                )
            except AmbiguousCompany as exc:
                raise ResearchError(str(exc), choices=exc.choices) from None
            req = result.scope
            leads = result.leads
            target_features = result.target_features
            target, candidates, evidence, notes = result.target, result.rivals, result.pages, result.notes
            planner_note = result.planner_note
            if result.planner_failed:
                partial.set()
                if planner_path and planner_path.meter.failure:
                    warnings.append(planner_path.meter.failure)
        if discovery_reason:
            notes.append(
                f"{discovery_reason} Auto retried discovery with Deep Research."
                if deep_discovery
                else discovery_reason
            )
            active_details().update(deep_discovery=deep_discovery)
        ids = {s.id for s in evidence}
        aliases = issuer_aliases(req.company, evidence)
        seen = {entity_key(req.company), *(entity_key(alias) for alias in aliases)}
        domains, ranked = {target.domain}, []
        for candidate in candidates:
            name = entity_key(candidate.name)
            domain = candidate.domain.casefold().removeprefix("www.")
            links = [ref for ref in candidate.source_ids if ref in ids]
            if not links or name in seen or (domain and domain in domains):
                active_details().setdefault("comparison_rejections", []).append(
                    {
                        "name": candidate.name,
                        "reason": "Duplicate name or domain" if links else "Missing discovery citations",
                        "source_ids": links,
                    }
                )
                continue
            seen.add(name)
            domains.add(domain)
            ranked.append(candidate.model_copy(update={"source_ids": links}))
            if len(ranked) == 3:
                break
        details = active_details()
        selected = {c.name for c in ranked}
        decisions = [
            {
                "name": c.name,
                "decision": "Selected",
                "reason": f"{c.relationship}, {c.confidence} confidence",
                "source_ids": c.source_ids,
            }
            for c in ranked
        ]
        for alias, ref in aliases.items():
            decisions.append(
                {
                    "name": alias,
                    "decision": "Rejected",
                    "reason": f"Ticker or issuer alias for {req.company}",
                    "source_ids": [ref],
                }
            )
        recorded = {entity_key(name) for name in selected.union(aliases)}
        for item in details.pop("comparison_rejections", []):
            key = entity_key(item["name"])
            if key not in recorded:
                decisions.append({**item, "decision": "Rejected"})
                recorded.add(key)
        details["candidate_decisions"] = decisions
        if not req.industry and not ranked:
            warnings.append(
                "Could not establish what this company offers. Add a product category or a market to narrow the search."
            )
        elif not ranked and (evidence or not warnings):
            warnings.append(discovery_gap(req, evidence))
        elif ranked and sum(c.relationship in ("direct", "unclassified") for c in ranked) < 3:
            warnings.append("Fewer than three direct competitors had sufficient comparison evidence.")
        if adaptive:
            omitted = provider.allocate(req, [target, *ranked], previewed=target_features is not None)
            if omitted:
                priority = "Dated news" if control and control.refresh == "news" else "Product features"
                notes.append(f"The search cap left {omitted} product searches out. {priority} took priority.")
        return {
            "submitted": state["request"],
            "request": req,
            "target": target,
            "candidates": ranked,
            "discovery": evidence,
            "target_features": target_features or [],
            "warnings": warnings,
            "discovery_notes": notes,
            "leads": leads,
            "discovery_reason": discovery_reason,
            "deep_discovery": deep_discovery,
            "planner_note": planner_note,
        }

    def dispatch(state):
        return [
            Send(
                "research",
                {
                    "request": state["request"],
                    "candidate": c,
                    "as_of": state["as_of"],
                    "index": i,
                    "features": state["target_features"] if i == 0 else [],
                },
            )
            for i, c in enumerate(_subjects(state))
        ]

    @observe_node("research")
    def gather(job):
        candidate, req, today = job["candidate"], job["request"], job["as_of"]
        issues = []
        try:
            sources = [] if stopped() else research.gather(req, candidate)
        except Exception:
            partial.set()
            sources = []
            issues.append(f"Research failed. Check {search_label} access and limits.")
        if job["features"]:
            # A company domain may have been confirmed since the product
            # search. Apply the final vendor restrictions to these pages too.
            features = WebResearch._filter(candidate, "features", job["features"], today, today, False)
            sources = features + sources
        if (
            requested != "auto"
            and not stopped()
            and req.follow_up
            and not issues
            and not getattr(provider, "blocked", False)
            and (not path.deep or path.deep.can_follow_up(candidate))
        ):
            need = _gap(candidate, sources, req, today)
            if need and (not adaptive or provider.reserve_follow_up()):
                kind = need.kind
                try:
                    if adaptive:
                        active_details().update(field=need.field, reason=need.reason)
                        added = research.follow_up(req, candidate, kind, need=need, prior=sources)
                        if provider.skipped_follow_up(candidate.name):
                            issues.append(f"Skipped a redundant follow-up for {need.field}.")
                        else:
                            with followup_lock:
                                followups[candidate.name] = need
                            issues.append(f"Used one follow-up search for {kind}.")
                        prior = {passage_identity(s) for s in sources if s.kind == kind}
                        active_details()["new_passages"] = sum(
                            passage_identity(s) not in prior for s in added
                        )
                    else:
                        added = research.follow_up(req, candidate, kind)
                        issues.append(f"Used one follow-up search for {kind}.")
                    sources = sources + added
                except Exception:
                    partial.set()
                    issues.append(f"The follow-up for {kind} failed. Initial evidence retained.")
        # Different queries can return different passages for the same URL.
        scoped = [s.model_copy(update={"id": f"c{job['index']}_{i}_{s.id}"}) for i, s in enumerate(sources)]
        return {"packets": [Packet(candidate=candidate, sources=scoped, issues=issues)]}

    @observe_node("screen")
    def screen(state: State):
        # Product research can be the first place an issuer is identified.
        # Remove aliases before analysis and keep their citations separate
        # from the evidence required to produce a usable briefing.
        gathered = state["packets"]
        if isinstance(provider, ContextResearch) and provider.can_read():
            # Wait for all assigned searches, then use spare slots in subject order.
            by_name = {p["candidate"].name: p for p in gathered}
            gathered = []
            for subject in _subjects(state):
                packet = by_name[subject.name]
                sources = enrich_product(
                    provider, state["request"], subject, packet["sources"], state["as_of"]
                )
                gathered.append(Packet(candidate=subject, sources=sources, issues=packet["issues"]))
        pages = [s for packet in gathered for s in packet["sources"]]
        aliases = _issuer_evidence(state["request"].company, [*state["discovery"], *pages])
        excluded = {entity_key(name) for name in aliases}
        rivals = [c for c in state["candidates"] if entity_key(c.name) not in excluded]
        packets = {}
        if adaptive:
            index.seed(state["target"].name, state["discovery"])
            order = {c.name: i for i, c in enumerate(_subjects(state))}
            gathered = sorted(gathered, key=lambda p: order[p["candidate"].name])
        for packet in gathered:
            c = packet["candidate"]
            if c.name != state["target"].name and c not in rivals:
                continue
            if adaptive:
                need = followups.get(c.name)
                pages, issues = packet["sources"], packet["issues"]
                req, today = state["submitted"], state["as_of"]
                # Only the unranked target can reuse its own profile, after discovery
                # and allocation. It cannot authorize a website, price or competitor.
                if (
                    not rivals
                    and c.name == req.company
                    and not (c.domain or c.source_ids)
                    and req.industry
                    and (offer := company_profile_offer(req, state["discovery"]))
                    and not all_claims(extract(c, pages, req, today))
                ):
                    original, quote = offer
                    if WebResearch._filter(c, "features", [quote], today, today, False):
                        pages = [*pages, quote]
                        issues = [
                            *issues,
                            "The offering is self-reported on the company’s LinkedIn profile.",
                        ]
                        active_details()["profile_origin"] = profile_origin(original, quote)
                        if control:
                            control.link_read(original, quote)
                usable = index.rank(c, pages, state["request"], today, need.field if need else "")
                packets[c.name] = Packet(candidate=c, sources=usable, issues=issues)
                continue
            usable, seen = [], set()
            for s in packet["sources"]:
                identity = (s.url, s.kind, s.excerpt)
                if identity in seen or not eligible(s.kind, s, c, state["request"], state["as_of"]):
                    continue
                seen.add(identity)
                usable.append(s)
            packets[c.name] = Packet(candidate=c, sources=usable, issues=packet["issues"])
        if adaptive:
            active_details().update(registry=index.summary(), scores=index.scores.copy())
        return {
            "evidence": packets,
            "candidates": rivals,
            "alias_evidence": aliases,
        }

    def assign(state):
        return [
            Send("analysis", dict(state["evidence"][c.name], request=state["request"], as_of=state["as_of"]))
            for c in _subjects(state)
        ]

    @observe_node("analysis")
    def analyze(job):
        c, sources, req = job["candidate"], job["sources"], job["request"]
        issues = list(job["issues"])
        profile = None
        model_failed = False
        if (
            sources
            and not stopped()
            and path.meter.available
            and callable(getattr(path.analyst, "analyze", None))
        ):
            try:
                path.before_standard()

                def select():
                    with span("model", "profile-analysis"):
                        return path.analyst.analyze(c, sources, req)

                profile = Profile.model_validate(control.invoke(select) if control else select())
            except Exception:
                model_failed = True
                partial.set()
                issues.append(
                    "Model analysis failed. Showing source excerpts instead. "
                    + (
                        (control and control.reason)
                        or path.meter.failure
                        or f"Check {path.meter.label} access."
                    )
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

    def record_outcomes(snapshot: State, needs: dict[str, Need]) -> None:
        index.mark_cited(snapshot["sources"])
        remaining = snapshot["assessment"].needs
        outcomes = {}
        for name, need in needs.items():
            unresolved = {n.field for n in remaining.get(name, [])}
            # A newly disputed price or a missing quote cannot count as a repair.
            failures = {need.field}
            if need.kind == "pricing":
                failures.update(("price", "conflict"))
            outcomes[name] = {
                "field": need.field,
                "resolved": name in remaining and failures.isdisjoint(unresolved),
            }
        active_details().update(registry=index.summary(), followups=outcomes)

    @observe_node("verify")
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
            with span("verification", "claims", subject=name) as checked:
                profile, rejected = verify(finding["profile"], packet["sources"], req, today)
                checked.update(rejected=rejected, accepted=len(all_claims(profile)))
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
        if adaptive:
            record_outcomes(snapshot, followups)
        if not snapshot["sources"]:
            if control and control.reason:
                note = f" {state['planner_note']}" if state["planner_note"] else ""
                raise ResearchError(f"{control.reason} No usable evidence was collected.{note}")
            # No briefing will be rendered, so keep the discovery explanation
            # alongside provider errors in the stopped-run message.
            reasons = list(state["warnings"])
            if state["discovery_reason"]:
                reasons.append(state["discovery_reason"])
            if state["planner_note"]:
                reasons.append(state["planner_note"])
            reasons.extend(provider_warnings)
            if path.deep:
                reason = " ".join([*reasons, *sorted(path.deep.limits.warnings)])
                raise ResearchError(
                    f"Deep Agents found no usable evidence. {reason} Check the scope or choose Quick Scan."
                )
            reason = " ".join(reasons) or f"Check {search_label} access and the product category."
            raise ResearchError(f"No usable evidence for the target or rivals. {reason}")
        if control:
            models = (
                control.http_calls
                if control.tracks_http
                else (path.deep.limits.calls if path.deep else (planner_path or path).meter.calls)
            )
            control.baseline(_coverage(profiles), getattr(provider, "attempts", 0), models)
        snapshot["warnings"] = warnings
        return snapshot

    def enable(route: RouteInfo):
        if message := activate_auto(route.executed):
            route.reasons.insert(0, f"{message} Kept Quick Scan.")
            route.executed = "tavily"

    @observe_node("route")
    def route(state: State):
        req = state["request"]
        remaining = getattr(provider, "limit", 18 if req.follow_up else 14) - getattr(provider, "attempts", 0)
        selected, targets = plan(
            req,
            requested,
            state["assessment"],
            remaining=max(0, remaining),
            blocked=stopped() or getattr(provider, "blocked", False),
            deep_discovery=state["deep_discovery"],
            discovery_reason=state["discovery_reason"],
        )
        if stopped() and requested == "auto" and not state["deep_discovery"]:
            if control:
                selected.reasons.insert(0, control.reason)
            selected.executed = "tavily"
        if (
            requested == "auto"
            and selected.executed == "openai"
            and planner_path
            and not planner_path.meter.available
        ):
            selected.executed = "tavily"
            selected.reasons.insert(
                0,
                planner_path.meter.failure
                or "Discovery used the Standard model allowance. Local rules will compare the verified evidence.",
            )
        if requested == "auto" and selected.executed == "deepagents" and not state["deep_discovery"]:
            enable(selected)
            if not path.deep:
                selected.reasons.append(
                    f"Using the permitted fixed {search_label} queries for the same gaps."
                )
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
                    "delegate": state["routing"].executed == "deepagents",
                    "need": state["assessment"].needs[name][0],
                    "reason": next((s for s in state["assessment"].gaps if s.startswith(name + " — ")), ""),
                },
            )
            for i, (name, kind) in enumerate(state["targets"].items())
        ]

    @observe_node("investigate")
    def investigate(job):
        packet, req, kind = job["packet"], job["request"], job["kind"]
        c = packet["candidate"]
        issues = []
        try:
            if job["delegate"] and path.deep:
                added = path.deep.investigate_gap(
                    req, c, kind, packet["sources"], reason=job["reason"], need=job["need"]
                )
            elif adaptive:
                added = provider.follow_up(req, c, kind, need=job["need"], prior=packet["sources"])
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

    @observe_node("reconcile")
    def reconcile(state: State):
        req, today = state["request"], state["as_of"]
        packets = dict(state["evidence"])
        added = {p["candidate"].name: p for p in state["additions"]}
        warnings = list(state["warnings"])
        pages = [s for packet in state["additions"] for s in packet["sources"]]
        aliases = _issuer_evidence(req.company, pages) | state["alias_evidence"]
        excluded = {entity_key(name) for name in aliases}
        rivals = [p for p in state["profiles"] if entity_key(p.candidate.name) not in excluded]
        profiles = [p.model_copy(deep=True) for p in [state["baseline"], *rivals]]
        pending = {name: state["assessment"].needs[name][0] for name in added}
        for profile in profiles:
            name = profile.candidate.name
            if name not in added:
                continue
            extra = added[name]
            warnings.extend(f"{name} — {issue}" for issue in extra["issues"])
            if adaptive:
                extra = Packet(
                    candidate=profile.candidate,
                    issues=extra["issues"],
                    sources=index.rank(profile.candidate, extra["sources"], req, today, pending[name].field),
                )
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
        if adaptive:
            record_outcomes(result, pending)
            active_details()["scores"] = {sid: v for sid, v in index.scores.items() if sid.startswith("gap")}
        selected = state["routing"].model_copy(deep=True)
        selected.gaps = result["assessment"].gaps
        selected.reasons.append(
            "Checked the follow-up against the original evidence. No more searches allowed."
        )
        if selected.executed == "openai" and not result["assessment"].can_interpret:
            selected.executed = "tavily"
            selected.reasons.insert(0, "The updated evidence no longer warrants a model comparison.")
        result.update(State(evidence=packets, routing=selected, warnings=warnings, alias_evidence=aliases))
        return result

    @observe_node("compile")
    def compile_briefing(state: State):
        req, baseline = state["request"], state["baseline"]
        profiles = [p.model_copy(deep=True) for p in state["profiles"]]
        warnings, decision = list(state["warnings"]), None
        selected = state["routing"].model_copy(deep=True)
        if requested == "auto" and selected.executed == "openai":
            if stopped():
                selected.executed = "tavily"
                if control:
                    selected.reasons.insert(0, control.reason)
            else:
                enable(selected)
        analyst, deep, meter = path.analyst, path.deep, path.meter
        if planner_path and not analyst and not deep:
            meter = planner_path.meter
        warnings.extend(getattr(provider, "warnings", ()))
        if getattr(provider, "had_failure", False) or (adaptive and not profiles):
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
            elif can_compare and not deep.limits.can_delegate():
                selected.reasons.append(
                    "No further delegation was available. Local rules compared the evidence."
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
            if failed or not can_compare or not callable(getattr(analyst, "conclude", None)):
                warnings.append(
                    "Using rules for the decision because model access or product evidence was incomplete."
                )
            elif not meter.available:
                selected.reasons.append(
                    meter.failure
                    or "Discovery and profile analysis used the Standard model allowance. "
                    "Local rules compared the verified evidence."
                )
            else:
                try:
                    path.before_standard()

                    def conclude():
                        with span("model", "comparison"):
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
                selected.reasons.insert(
                    0,
                    (control and control.reason)
                    or meter.failure
                    or "Standard comparison failed validation or was unavailable.",
                )
                selected.reasons.append("Kept the checked Quick Scan findings without retrying.")
            if deep and deep.limits.warnings:
                selected.reasons.append(
                    "Deep Research was interrupted. Kept checked evidence and counted all attempts."
                )
                if (
                    not state["deep_discovery"]
                    and not decision
                    and not any(p["sources"] for p in state.get("additions", []))
                ):
                    if selected.executed != "tavily":
                        selected.reasons.insert(0, "Deep Research stopped before it could add evidence.")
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
        if any(p.candidate.semantic_evidence for p in profiles):
            method += (
                "Semantic review inferred buyer overlap from the cited task phrases. "
                "It filled open shortlist slots after local ranking. Product claims require separate evidence. "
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
                f"{meter.label} selected decision references. Local rules checked passages and filled supported gaps."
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
                model_limit=meter.limit if analyst or planner_path else 0,
                tool_calls=0,
                tool_limit=0,
                notes=0,
                partial=partial.is_set(),
            )
        if control and usage:
            if control.tracks_http:
                # Auto may pair an injected planner with a metered Deep worker
                # or the reverse. HTTP receipts only cover the metered part.
                injected = 0
                if deep and planner_path:
                    if not planner_path.metered_http:
                        injected = planner_path.meter.calls
                    elif not path.metered_http:
                        injected = usage.model_calls - planner_path.meter.calls
                usage.model_calls = control.http_calls + injected
            control.mark("Briefing")
            usage.metrics = control.metrics(
                _coverage([baseline, *profiles]), usage.searches, usage.model_calls
            )
            if usage.metrics.stopped:
                usage.partial = True
                reason = usage.metrics.stopped + " Kept available verified evidence."
                warnings.append(reason)
                selected.reasons.append(reason)
        submitted = state["submitted"]
        notes = list(state.get("discovery_notes", []))
        sources = {s.id: s for s in state["sources"]}
        aliases = state["alias_evidence"]
        if aliases:
            notes.append(f"Excluded names linked to {req.company} in the sources — {', '.join(aliases)}.")
            sources.update((s.id, s) for s in aliases.values())
        findings = comparison_notes(req, baseline, profiles, sources)
        leads = state.get("leads", [])
        lead_ids = set(refs(*leads))
        sources.update((s.id, s) for s in state["discovery"] if s.id in lead_ids)
        report = Briefing(
            request=submitted,
            inferred_category=req.industry if not submitted.industry else "",
            as_of=state["as_of"],
            mode=selected.executed,
            routing=selected,
            usage=usage,
            headline=f"Which alternatives to {req.company} matter most to {req.audience or 'prospective customers'}?",
            baseline=baseline,
            profiles=profiles,
            sources=list(sources.values()),
            warnings=warnings,
            methodology=method,
            discovery_notes=notes,
            comparison_notes=[*findings, *leads],
            alias_refs=list(dict.fromkeys(s.id for s in aliases.values())),
            assumptions=[
                "The requested buyer and market define the scope. A search match does not prove local availability."
                if req.audience and req.region
                else "Unspecified buyer groups and markets remain open. Confirm fit and local availability.",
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
    """Trace each graph without changing the briefing, cache keys or research ledger."""
    current = active_trace()
    trace = current or (control.trajectory if control else Trajectory())
    result = None
    with nullcontext() if current else trace:
        try:
            result = _research(
                req,
                mode,
                progress,
                research=research,
                analyst=analyst,
                as_of=as_of,
                deep_model=deep_model,
                control=control,
            )
            return result
        finally:
            trace.finish(req, mode, result, simulated=bool(getattr(research, "offline_only", False)))


def _research(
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

    route = ModelRoute()
    allows_model = model_limit(requested, req.max_depth) > 0
    if allows_model and not getattr(research, "offline_only", False):
        try:
            route = (control and control.policy.model_route) or configured(config)
        except ValueError:
            raise ResearchError("Check LLM_PROVIDER and the selected model in .env.") from None
    # Real adapters share the same admission control across every path. Saved
    # replays remain deterministic and carry no wall time or billing metadata.
    live_adapter = research is None or (
        not getattr(research, "offline_only", False) and isinstance(research, WebResearch)
    )
    if control is None and live_adapter:
        control = RunControl()
    if control and live_adapter:
        ceiling = req.max_depth if requested == "auto" else requested
        maximum = SEARCH_LIMITS[ceiling]
        selected_limit = control.policy.search_limit or maximum
        if selected_limit > maximum:
            raise ResearchError(f"{DEPTHS[ceiling]} allows at most {maximum} searches.")
        control.policy = control.policy.model_copy(update={"search_limit": selected_limit})
    if control and live_adapter and allows_model:
        control.policy = control.policy.for_model(route)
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
            try:
                provider = (control and control.policy.search_provider) or configured_search(config)
            except ValueError:
                raise ResearchError("Set SEARCH_PROVIDER to exa, tavily or context in .env.") from None
            adapters: dict[str, type[WebResearch]] = {
                "exa": ExaResearch,
                "context": ContextResearch,
                "tavily": TavilyResearch,
            }
            research = adapters[provider](api_key=key(SEARCH_KEYS[provider]), follow_up=req.follow_up)
            resources.callback(research.close)
        with span("input", "scope") as scope:
            if hasattr(research, "validate_scope"):
                try:
                    research.validate_scope(req)
                except ValueError:
                    scope["status"] = "rejected"
                    raise ResearchError(
                        "Use public company and market terms only. Remove URLs, credentials "
                        "and search operators from the scope."
                    ) from None
                # Record public inputs only after the provider has accepted the scope.
                scope["request"] = req.model_dump(mode="json")
            else:
                scope["status"] = "unchecked"
            scope["mode"] = requested

        if live_adapter and control:
            if control.policy.search_provider and control.policy.search_provider != research.provider:
                raise ResearchError("The search adapter does not match the run policy.")
            research.bind_run(control, req.company)

        def transport(timeout: int, output_limit: int, budget: ModelBudget | None = None) -> httpx.Client:
            if control:
                control.tracks_http = True

            def reserve(request):
                if request.method != "POST" or str(request.url) != route.endpoint:
                    raise ResearchError("Unexpected model endpoint. No request sent.")
                if route.router:
                    # The compatible SDK can inherit OpenAI headers from its environment.
                    # Only this provider's authorization may cross this boundary.
                    if request.headers.get("authorization") != "Bearer " + key(route.key_name):
                        raise ResearchError("Unexpected model authorization. No request sent.")
                    for header in ("openai-organization", "openai-project"):
                        request.headers.pop(header, None)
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
                budget = ModelBudget(model_limit(requested, depth), route.label)
                if analyst is not None:
                    return ModelPath(analyst=analyst, meter=budget)
                credential = key(route.key_name)
                client = transport(50, STANDARD_OUTPUT_TOKENS, budget)
                return ModelPath(
                    analyst=ModelAnalyst(credential, route.model, http_client=client, route=route),
                    meter=budget,
                    metered_http=True,
                )
            worker = deep_model
            if worker is None:
                credential = key(route.key_name)
                client = transport(45, DEEP_OUTPUT_TOKENS)
                worker = chat_model(route, credential, client, timeout=45, output=DEEP_OUTPUT_TOKENS)
            from .autonomous import DeepSession

            return ModelPath(deep=DeepSession(research, worker), metered_http=deep_model is None)

        # An injected analyst may implement planning only. Do not infer support
        # from dynamic attributes or replace it with a configured client.
        allow_review = (
            requested == "deepagents"
            or analyst is None
            or callable(getattr(type(analyst), "verify_competitors", None))
        )
        graph = build_graph(
            research, requested, activate, control, allow_review=allow_review, progress=progress
        )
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
            if mode == "auto":
                notify(
                    f"Auto chose {DEPTHS[selected.executed]}. {selected.reasons[0]} Citations checked. {step.capitalize()}…"
                )
            else:
                notify(f"Checked citations. {DEPTHS[selected.executed]} — {step}…")
        if "reconcile" in update:
            notify("Checked follow-up sources. Completing the comparison…")
        if "compile" in update:
            report = update["compile"]["report"]
            if mode == "auto" and report.mode != selected.executed:
                notify(f"Auto finished with {DEPTHS[report.mode]}. {report.routing.reasons[0]}")
            return report
    raise ResearchError("The workflow ended without a briefing.")

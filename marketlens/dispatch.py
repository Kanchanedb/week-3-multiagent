"""Bind evidence recommendations to this run's permissions before any model can be used."""

from .models import DEPTHS, Depth, RequestedMode, ResearchRequest, RouteInfo, SourceKind
from .routing import Assessment


def plan(
    request: ResearchRequest,
    requested: RequestedMode,
    assessment: Assessment,
    *,
    remaining: int,
    blocked: bool,
    deep_discovery: bool = False,
    discovery_reason: str = "",
) -> tuple[RouteInfo, dict[str, SourceKind]]:
    """Select a single model path and a bounded, deterministic follow-up queue."""
    ceiling: Depth = request.max_depth if requested == "auto" else requested
    targets: dict[str, SourceKind] = {}
    depth: Depth
    if requested != "auto":
        depth = requested
        reasons = [f"Manual selection pinned {DEPTHS[depth]}. The score did not change the research path."]
    else:
        reasons = [discovery_reason] if discovery_reason else []
        reasons.extend(assessment.reasons)
        # This is work already performed before scoring, independent of product gap searches.
        depth = "deepagents" if deep_discovery and ceiling == "deepagents" else assessment.preferred
        if assessment.targets:
            if not request.follow_up:
                reasons.append("Additional product follow-ups were disabled. Unverified facts remain gaps.")
            elif blocked or remaining <= 0:
                reasons.append("Search access or budget was exhausted. Further searches were skipped.")
            else:
                # Assessment prioritizes capability conflicts, preserving subject order within each tier.
                targets = dict(list(assessment.targets.items())[:remaining])
                if len(targets) < len(assessment.targets):
                    reasons.append("The remaining search allowance covers only part of the follow-up list.")
        if ceiling == "tavily":
            if not discovery_reason:
                reasons.insert(0, "Your maximum allowed depth is Quick Scan.")
            depth = "tavily"
        elif depth == "deepagents" and (ceiling != "deepagents" or (not targets and not deep_discovery)):
            if ceiling != "deepagents":
                reasons.insert(0, f"Your maximum allowed depth is {DEPTHS[ceiling]}.")
            else:
                reasons.insert(0, "Deep Research needs a permitted, actionable search.")
            depth = "openai" if assessment.can_interpret else "tavily"
        if targets:
            name = "Delegate" if depth == "deepagents" else "Search"
            subjects = ", ".join(f"{company} ({topic})" for company, topic in targets.items())
            reasons.append(f"{name} only the selected gaps in one follow-up pass — {subjects}.")
        if depth == "openai":
            reasons.append("A model comparison of verified evidence could help if the budget allows it.")

    return RouteInfo(
        requested=requested,
        ceiling=ceiling,
        executed=depth,
        suggested=assessment.suggested,
        score=assessment.score,
        signals=assessment.signals,
        reasons=reasons,
        gaps=assessment.gaps,
    ), targets

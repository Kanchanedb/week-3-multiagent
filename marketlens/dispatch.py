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
) -> tuple[RouteInfo, dict[str, SourceKind]]:
    """Select a single model path and a bounded, deterministic follow-up queue."""
    ceiling: Depth = request.max_depth if requested == "auto" else requested
    targets: dict[str, SourceKind] = {}
    depth: Depth
    if requested != "auto":
        depth = requested
        reasons = [f"Manual selection pinned {DEPTHS[depth]}. The score did not change the research path."]
    else:
        reasons = list(assessment.reasons)
        depth = assessment.preferred
        if assessment.targets:
            if not request.follow_up:
                reasons.append("Additional searches were disabled. Unverified facts remain gaps.")
            elif blocked or remaining <= 0:
                reasons.append("Search access or budget was exhausted. Further searches were skipped.")
            else:
                # Subject order is always target first, then discovery rank.
                targets = dict(list(assessment.targets.items())[:remaining])
                if len(targets) < len(assessment.targets):
                    reasons.append("The remaining search allowance covers only part of the follow-up list.")
        if depth == "deepagents" and (ceiling != "deepagents" or not targets):
            if ceiling != "deepagents":
                reasons.append(f"The {DEPTHS[ceiling]} ceiling excludes Deep Research.")
            else:
                reasons.append("Deep Research needs a permitted, actionable search.")
            depth = "openai" if assessment.can_interpret else "tavily"
        if depth == "openai" and ceiling == "tavily":
            reasons.append("The Quick Scan ceiling disables all model calls.")
            depth = "tavily"
        if targets:
            name = "Delegate" if depth == "deepagents" else "Search"
            subjects = ", ".join(f"{company} ({topic})" for company, topic in targets.items())
            reasons.append(f"{name} only the selected gaps in one follow-up pass — {subjects}.")
        if depth == "openai":
            reasons.append(
                "Use one comparison of verified evidence. Skip model extraction and repeat searches."
            )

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
